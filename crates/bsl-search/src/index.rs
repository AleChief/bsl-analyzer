use crate::error::SearchError;
use rayon::prelude::*;
use std::path::Path;
use usearch::ffi::{IndexOptions, MetricKind, ScalarKind};

/// Threads that insert vectors into a freshly built index. The build runs beside the graph
/// and diagnostics warm-up, so it takes a bounded share of the cores.
const BUILD_THREADS: usize = 8;

/// Below this many vectors a serial build finishes before a pool would pay off.
const PARALLEL_BUILD_MIN: usize = 1024;

pub struct VectorIndex {
    index: usearch::Index,
    dim: usize,
    count: usize,
    tombstones: usize,
}

#[derive(Debug, Clone)]
pub struct SearchResult {
    pub chunk_id: i64,
    pub score: f32,
}

impl VectorIndex {
    pub fn new(dim: usize) -> Result<Self, SearchError> {
        let options = IndexOptions {
            dimensions: dim,
            metric: MetricKind::Cos,
            quantization: ScalarKind::F32,
            connectivity: 16,
            expansion_add: 128,
            expansion_search: 64,
            multi: false,
        };
        let index = usearch::Index::new(&options)
            .map_err(|e| SearchError::Index(format!("failed to create index: {e}")))?;

        Ok(Self { index, dim, count: 0, tombstones: 0 })
    }

    pub fn build(dim: usize, data: &[(i64, Vec<f32>)]) -> Result<Self, SearchError> {
        let mut idx = Self::new(dim)?;
        if data.is_empty() {
            return Ok(idx);
        }

        let threads =
            std::thread::available_parallelism().map_or(1, |count| count.get()).min(BUILD_THREADS);
        // The pool lives for this build only: its workers must not steal queries or disk tasks.
        let pool = (threads > 1 && data.len() >= PARALLEL_BUILD_MIN)
            .then(|| {
                rayon::ThreadPoolBuilder::new()
                    .num_threads(threads)
                    .thread_name(|index| format!("bsl-search-hnsw-{index}"))
                    .build()
                    .map_err(|error| {
                        tracing::warn!("vector index is built on the calling thread: {error}")
                    })
                    .ok()
            })
            .flatten();

        // `reserve` also sets how many threads may add or search at once: every hardware thread,
        // which covers this pool. Reserving for the pool alone would cap later searches too.
        idx.index
            .reserve(data.len())
            .map_err(|e| SearchError::Index(format!("failed to reserve: {e}")))?;

        let index = &idx.index;
        let add = |(chunk_id, embedding): &(i64, Vec<f32>)| {
            index
                .add(*chunk_id as u64, embedding)
                .map_err(|e| SearchError::Index(format!("failed to add vector: {e}")))
        };
        match pool {
            Some(pool) => pool.install(|| data.par_iter().try_for_each(add))?,
            None => data.iter().try_for_each(add)?,
        }
        idx.count = data.len();

        Ok(idx)
    }

    pub fn add(&mut self, chunk_id: i64, embedding: &[f32]) -> Result<(), SearchError> {
        if self.count + 1 > self.index.capacity() {
            let new_cap = (self.count + 1).next_power_of_two().max(1024);
            self.index
                .reserve(new_cap)
                .map_err(|e| SearchError::Index(format!("failed to reserve: {e}")))?;
        }
        self.index
            .add(chunk_id as u64, embedding)
            .map_err(|e| SearchError::Index(format!("failed to add vector: {e}")))?;
        self.count += 1;
        Ok(())
    }

    pub fn remove(&mut self, chunk_id: i64) -> Result<(), SearchError> {
        self.index
            .remove(chunk_id as u64)
            .map_err(|e| SearchError::Index(format!("failed to remove vector: {e}")))?;
        self.tombstones += 1;
        Ok(())
    }

    pub fn search(&self, query: &[f32], limit: usize) -> Result<Vec<SearchResult>, SearchError> {
        if self.count == 0 {
            return Ok(Vec::new());
        }

        let results = self
            .index
            .search(query, limit)
            .map_err(|e| SearchError::Index(format!("search failed: {e}")))?;

        Ok(results
            .keys
            .iter()
            .zip(results.distances.iter())
            .map(|(&key, &distance)| SearchResult { chunk_id: key as i64, score: 1.0 - distance })
            .collect())
    }

    pub fn len(&self) -> usize {
        self.count
    }

    pub fn is_empty(&self) -> bool {
        self.count == 0
    }

    /// Stable signature of the HNSW build parameters. Folded into the persisted index's
    /// sidecar so an index built with different options (a future tuning change) is
    /// rejected and rebuilt rather than loaded under mismatched assumptions.
    pub fn options_signature(dim: usize) -> String {
        // Mirror `Self::new`'s IndexOptions; bump the leading tag if the field set changes.
        format!("v1:cos:f32:dim={dim}:conn=16:eadd=128:esearch=64:multi=0")
    }

    /// Serialize the HNSW index to `path` (usearch's own binary format). Pairs with
    /// [`Self::load`]; the caller persists atomically (temp + rename) in [`crate::vector_persist`].
    pub fn save(&self, path: &Path) -> Result<(), SearchError> {
        let p = path
            .to_str()
            .ok_or_else(|| SearchError::Index("non-utf8 vector index path".to_owned()))?;
        self.index
            .save(p)
            .map_err(|e| SearchError::Index(format!("failed to save vector index: {e}")))
    }

    /// Load a persisted HNSW index from `path` into RAM (not mmap — decoupled from the file
    /// so a later re-save can overwrite it safely). usearch reads dim/metric from the file
    /// header and rejects only a major-version mismatch, so the sidecar guards the rest.
    pub fn load(dim: usize, path: &Path) -> Result<Self, SearchError> {
        let p = path
            .to_str()
            .ok_or_else(|| SearchError::Index("non-utf8 vector index path".to_owned()))?;
        let mut idx = Self::new(dim)?;
        idx.index
            .load(p)
            .map_err(|e| SearchError::Index(format!("failed to load vector index: {e}")))?;
        idx.count = idx.index.size();
        Ok(idx)
    }

    pub fn needs_rebuild(&self) -> bool {
        self.count > 0 && self.tombstones * 20 > self.count
    }

    pub fn reset_tombstones(&mut self) {
        self.tombstones = 0;
    }

    pub fn dim(&self) -> usize {
        self.dim
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn random_vec(dim: usize, seed: u64) -> Vec<f32> {
        let mut v = Vec::with_capacity(dim);
        let mut x = seed;
        for _ in 0..dim {
            x = x.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            v.push((x as f32) / (u64::MAX as f32));
        }
        let norm: f32 = v.iter().map(|x| x * x).sum::<f32>().sqrt();
        for x in &mut v {
            *x /= norm;
        }
        v
    }

    #[test]
    fn build_and_search() {
        let dim = 64;
        let data: Vec<(i64, Vec<f32>)> =
            (1..=100).map(|i| (i, random_vec(dim, i as u64))).collect();

        let index = VectorIndex::build(dim, &data).unwrap();
        assert_eq!(index.len(), 100);

        let results = index.search(&data[0].1, 5).unwrap();
        assert!(!results.is_empty());
        assert_eq!(results[0].chunk_id, 1);
        assert!(results[0].score > 0.99);
    }

    #[test]
    fn parallel_build_keeps_every_vector_and_finds_it() {
        let dim = 32;
        let count = 2 * PARALLEL_BUILD_MIN as i64;
        let data: Vec<(i64, Vec<f32>)> =
            (1..=count).map(|i| (i, random_vec(dim, i as u64))).collect();

        let index = VectorIndex::build(dim, &data).unwrap();
        assert_eq!(index.len(), data.len());
        assert_eq!(index.index.size(), data.len());

        let found = data
            .iter()
            .step_by(16)
            .filter(|(id, vector)| {
                index.search(vector, 1).unwrap().first().is_some_and(|hit| hit.chunk_id == *id)
            })
            .count();
        assert!(found * 100 >= data.len().div_ceil(16) * 99, "found {found}");
    }

    #[test]
    fn parallel_build_reports_a_vector_of_another_dimension() {
        let mut data: Vec<(i64, Vec<f32>)> =
            (1..=2 * PARALLEL_BUILD_MIN as i64).map(|i| (i, random_vec(16, i as u64))).collect();
        data[PARALLEL_BUILD_MIN].1.truncate(8);
        assert!(VectorIndex::build(16, &data).is_err());
    }

    #[test]
    fn empty_index_search() {
        let index = VectorIndex::new(64).unwrap();
        let results = index.search(&random_vec(64, 42), 10).unwrap();
        assert!(results.is_empty());
    }

    #[test]
    fn incremental_add() {
        let dim = 32;
        let mut index = VectorIndex::new(dim).unwrap();

        for i in 1..=50 {
            index.add(i, &random_vec(dim, i as u64)).unwrap();
        }
        assert_eq!(index.len(), 50);

        let results = index.search(&random_vec(dim, 1), 3).unwrap();
        assert_eq!(results.len(), 3);
    }

    #[test]
    fn tombstone_tracking() {
        let dim = 16;
        let mut index = VectorIndex::build(
            dim,
            &(1..=10).map(|i| (i, random_vec(dim, i as u64))).collect::<Vec<_>>(),
        )
        .unwrap();

        assert!(!index.needs_rebuild());

        index.remove(1).unwrap();
        assert!(index.needs_rebuild());

        index.reset_tombstones();
        assert!(!index.needs_rebuild());
    }
}
