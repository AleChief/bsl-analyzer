"""look.py - prints the places of UnusedLocalVariable that the develop build adds, with the code around them"""
import json, os, re, subprocess
from pathlib import Path
SRC = Path("ssl/src/cf").resolve(); got = {}
def run(ref):
    out = Path(f"{ref}.jsonl"); env = {**os.environ, "BSL_PLATFORM_PATH": "/none", "BSL_PLATFORM_HELP_CACHE_DIR": str(Path("help").resolve()), "BSL_CACHE_DIR": str(Path(f"c-{ref}").resolve())}
    exe = next(Path("bin").glob(f"bin-*-{ref}/bsl-analyzer-app")).resolve()
    with open(out, "wb") as f: subprocess.run([str(exe), "analyze", "-s", str(SRC), "--format", "jsonl", "--workers", "4"], stdout=f, stderr=subprocess.DEVNULL, env=env)
    found = {}
    for line in out.read_text("utf-8", "replace").splitlines():
        o = json.loads(line)
        for d in o.get("diagnostics") or []: found[(d["code"], o["path"], d["start_line"], d["message"])] = d.get("severity")
    return found
a, b = run("e30d061e0"), run("eecefd2f6")
for k in [k for k in b if k not in a and k[0] == "UnusedLocalVariable"]:
    p = Path(k[1]); p = p if p.is_absolute() else SRC / re.split(r"[\\/]cf[\\/]", k[1])[-1]; lines = p.read_text("utf-8-sig").splitlines(); n = k[2]; name = (re.findall(r"['«\"](\w+)['»\"]", k[3]) or ["?"])[0]
    print("=====", b[k], str(p).split("/cf/")[-1], n + 1, k[3])
    s = next((i for i in range(n, -1, -1) if re.match(r"\s*(Асинх\s+)?(Процедура|Функция)\b", lines[i], re.I)), 0); e = next((i for i in range(n, len(lines)) if re.match(r"\s*Конец(Процедуры|Функции)\b", lines[i], re.I)), len(lines) - 1)
    print("   ", lines[s].strip()[:150]); print("    places of the name in the method:")
    for i in range(s, e + 1):
        if re.search(rf"\b{name}\b", lines[i], re.I): print(f"      {i + 1}: {lines[i].strip()[:170]}")
    xml = p.parent.parent / "Form.xml"
    if xml.exists():
        x = xml.read_text("utf-8-sig"); print("    form attribute with this name:", bool(re.search(rf'<Attribute name="{name}"', x)), "| element:", bool(re.search(rf'<(?!Attribute)\w+ name="{name}"', x)))
