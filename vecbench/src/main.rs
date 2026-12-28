//! Serial against parallel insertion with the options of VectorIndex, on vectors read from files.
//! vecbench <dim> <repeats> <copies> <file.f32>...   copies > 1 adds noisy copies of the real vectors.
use rayon::prelude::*;
use std::time::Instant;
use usearch::ffi::{IndexOptions, MetricKind, ScalarKind};
use usearch::Index;

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        self.0
    }
    fn unit(&mut self) -> f32 {
        (self.next() >> 40) as f32 / (1u64 << 24) as f32
    }
}

fn options(dim: usize) -> IndexOptions {
    IndexOptions {
        dimensions: dim,
        metric: MetricKind::Cos,
        quantization: ScalarKind::F32,
        connectivity: 16,
        expansion_add: 128,
        expansion_search: 64,
        multi: false,
    }
}

fn normal(v: &mut [f32]) {
    let l = v.iter().map(|x| x * x).sum::<f32>().sqrt().max(1e-12);
    v.iter_mut().for_each(|x| *x /= l);
}

fn dot(a: &[f32], b: &[f32]) -> f32 {
    a.iter().zip(b).map(|(x, y)| x * y).sum()
}

fn build(dim: usize, data: &[(u64, Vec<f32>)], threads: usize) -> (Index, f64) {
    let index = Index::new(&options(dim)).unwrap();
    let start = Instant::now();
    let pool = (threads > 1).then(|| rayon::ThreadPoolBuilder::new().num_threads(threads).build().unwrap());
    index.reserve(data.len()).unwrap();
    let add = |(id, v): &(u64, Vec<f32>)| index.add(*id, v).map_err(|e| e.to_string());
    match pool {
        Some(p) => p.install(|| data.par_iter().try_for_each(add)).unwrap(),
        None => data.iter().try_for_each(add).unwrap(),
    }
    let took = start.elapsed().as_secs_f64();
    (index, took)
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let (dim, repeats, copies): (usize, usize, usize) = (args[0].parse().unwrap(), args[1].parse().unwrap(), args[2].parse().unwrap());
    let mut all: Vec<Vec<f32>> = Vec::new();
    for file in &args[3..] {
        let bytes = std::fs::read(file).unwrap();
        assert_eq!(bytes.len() % (4 * dim), 0, "{file}");
        for row in bytes.chunks_exact(4 * dim) {
            let mut v: Vec<f32> = row.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect();
            normal(&mut v);
            all.push(v);
        }
    }
    let real = all.len();
    let distinct = all.iter().map(|v| v.iter().map(|x| x.to_bits()).collect::<Vec<_>>()).collect::<std::collections::HashSet<_>>().len();
    // Every 97th vector is a question and is kept out of the index.
    let questions: Vec<Vec<f32>> = all.iter().step_by(97).take(500).cloned().collect();
    let mut data: Vec<(u64, Vec<f32>)> = all.iter().enumerate().filter(|(i, _)| i % 97 != 0 || i / 97 >= 500).map(|(i, v)| (i as u64, v.clone())).collect();
    let base = data.len();
    for copy in 1..copies {
        let extra: Vec<(u64, Vec<f32>)> = data[..base].par_iter().map(|(id, v)| {
            let mut rng = Rng((id + 1).wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ copy as u64);
            for _ in 0..8 { rng.next(); }
            let spread = 0.6 / (dim as f32).sqrt();
            let mut n: Vec<f32> = v.iter().map(|x| x + spread * (rng.unit() - 0.5) * 3.46).collect();
            normal(&mut n);
            (id + (copy * real) as u64, n)
        }).collect();
        data.extend(extra);
    }
    let by_id: std::collections::HashMap<u64, usize> = data.iter().enumerate().map(|(i, (id, _))| (*id, i)).collect();
    // The tenth best similarity: equal vectors are common in code, so ids alone would be unfair.
    let floor: Vec<f32> = questions.par_iter().map(|q| {
        let mut s: Vec<f32> = data.iter().map(|(_, v)| -dot(q, v)).collect();
        s.select_nth_unstable_by(9, |a, b| a.partial_cmp(b).unwrap());
        -s[9]
    }).collect();
    println!("vectors {} (real {real}, distinct {distinct}), dim {dim}, questions {}, cpu {}", data.len(), questions.len(), std::thread::available_parallelism().unwrap());
    let answers = |index: &Index| -> Vec<Vec<u64>> { questions.iter().map(|q| index.search(q, 10).unwrap().keys).collect() };
    let mut first: std::collections::BTreeMap<usize, Vec<Vec<u64>>> = Default::default();
    let mut times: std::collections::BTreeMap<usize, Vec<f64>> = Default::default();
    for round in 0..repeats {
        // `reserve` gives one slot per hardware thread; more threads than slots is undefined behaviour in usearch.
        let cores = std::thread::available_parallelism().unwrap().get();
        let mut order: Vec<usize> = [1usize, 2, 4, 8].into_iter().filter(|t| *t <= cores).collect();
        if round % 2 == 1 { order.reverse(); }
        for threads in order {
            let (index, took) = build(dim, &data, threads);
            let found = answers(&index);
            let per: Vec<usize> = found.iter().zip(&questions).zip(&floor).map(|((keys, q), f)| {
                keys.iter().filter(|k| dot(q, &data[by_id[k]].1) >= f - 1e-5).count()
            }).collect();
            let recall = per.iter().sum::<usize>() as f64 / (10 * per.len()) as f64;
            let lost = data.par_iter().step_by(23).filter(|(_, v)| {
                let r = index.search(v, 1).unwrap();
                r.keys.is_empty() || dot(v, &data[by_id[&r.keys[0]]].1) < 1.0 - 1e-4
            }).count();
            let same = |other: &Vec<Vec<u64>>| found.iter().zip(other).map(|(a, b)| a.iter().filter(|k| b.contains(k)).count()).sum::<usize>() as f64 / (10 * found.len()) as f64;
            let against = first.get(&1).map(&same).unwrap_or(1.0);
            let own = first.get(&threads).map(&same).unwrap_or(1.0);
            println!("round {round} threads {threads}: {took:.2} s, recall {recall:.4}, worst question {} of 10, below 8 of 10: {}, not finding itself {lost}, size {}, same answers as serial {against:.4}, as own first {own:.4}",
                per.iter().min().unwrap(), per.iter().filter(|c| **c < 8).count(), index.size());
            times.entry(threads).or_default().push(took);
            first.entry(threads).or_insert(found);
        }
    }
    let median = |v: &Vec<f64>| { let mut v = v.clone(); v.sort_by(|a, b| a.partial_cmp(b).unwrap()); v[v.len() / 2] };
    let serial = median(&times[&1]);
    for (t, v) in &times { println!("SUM dim {dim} n {} threads {t}: median {:.2} s, x{:.2}", data.len(), median(v), serial / median(v)); }
}
