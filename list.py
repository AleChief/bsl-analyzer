"""list.py <program> <corpus> - prints TypeMismatch findings with their source lines, grouped by message."""
import collections, json, os, re, subprocess, sys
from pathlib import Path
exe, src = sys.argv[1], Path(sys.argv[2]).resolve(); os.chmod(exe, 0o755)
env = {**os.environ, "BSL_PLATFORM_PATH": "/none", "BSL_PLATFORM_HELP_CACHE_DIR": str(Path("help").resolve())}
r = subprocess.run([exe, "analyze", "-s", str(src), "--format", "jsonl", "--only-diagnostic", "TypeMismatch"], capture_output=True, env=env)
rows = collections.defaultdict(list)
for x in r.stdout.decode("utf-8", "replace").splitlines():
    d = json.loads(x)
    for f in d.get("diagnostics") or []:
        if f["code"] != "TypeMismatch": continue
        p = Path(d["path"]); p = p if p.is_absolute() else src / p
        line = p.read_text(encoding="utf-8-sig").splitlines()[f["start_line"]].strip()
        rows[f["message"]].append(f"{p.relative_to(src).as_posix()}:{f['start_line'] + 1}  {line[:170]}")
print("exit", r.returncode, "messages", len(rows), "places", sum(map(len, rows.values())))
for m, v in sorted(rows.items(), key=lambda x: -len(x[1])):
    print(f"## {len(v)} {m}"); [print("   ", x) for x in v[:3]]
