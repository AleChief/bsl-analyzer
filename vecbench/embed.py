"""Real vectors of BSL procedures: embed.py <sources> <model> <limit> <tokens> <shard> <shards> <out.f32>"""
import pathlib, re, sys, time
import numpy as np
from sentence_transformers import SentenceTransformer

src, model, limit, tokens, shard, shards, out = sys.argv[1], sys.argv[2], *map(int, sys.argv[3:7]), sys.argv[7]
head = re.compile(r"^\s*(?:Асинх\s+)?(Процедура|Функция)\s", re.I | re.M)
chunks = []
for p in sorted(pathlib.Path(src).rglob("*.bsl")):
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    at = [m.start() for m in head.finditer(text)] + [len(text)]
    chunks += [text[a:b].strip()[:4000] for a, b in zip(at, at[1:])]
step = max(1, len(chunks) // limit) if limit else 1
mine = chunks[::step][:limit or None][shard::shards]
print("procedures", len(chunks), "mine", len(mine), "distinct", len(set(mine)), flush=True)
m = SentenceTransformer(model, device="cpu")
m.max_seq_length = tokens
order = sorted(range(len(mine)), key=lambda i: len(mine[i]))
start = time.time()
got = m.encode([mine[i] for i in order], batch_size=32, normalize_embeddings=True, show_progress_bar=False)
back = np.empty_like(got)
back[order] = got
back.astype("<f4").tofile(out)
print(back.shape, f"{time.time() - start:.0f} s", flush=True)
