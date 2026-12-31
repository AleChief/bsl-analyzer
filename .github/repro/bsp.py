# python bsp.py ПУТЬ_К_bsl-analyzer-app КАТАЛОГ_БСП: все замечания в found.json рядом с каталогом БСП.
# python bsp.py --compare ДО.json ПОСЛЕ.json: что ушло и что появилось.
import collections, json, subprocess, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
if sys.argv[1] == "--compare":
    a, b = (collections.Counter(tuple(x) for x in json.loads(Path(f).read_text(encoding="utf-8"))) for f in sys.argv[2:4])
    gone, new = a - b, b - a
    print(f"   было {sum(a.values())}, стало {sum(b.values())}, ушло {sum(gone.values())}, появилось {sum(new.values())}")
    for sign, part in (("-", gone), ("+", new)):
        print("  ", sign, dict(collections.Counter(k[0] for k in part.elements())))
        for k in sorted(part)[:60]: print("    ", sign, k[0], k[1], k[2], k[3][:200])
    sys.exit()
root = Path(sys.argv[2]); out = root.parent / "out-bsp"; out.mkdir(exist_ok=True)
(root / "bsl-analyzer.toml").write_text('[source]\nroot = "src/cf"\n[platform_help]\nsource = "bundled"\n', encoding="utf-8")
subprocess.run([sys.argv[1], "analyze", "-s", str(root), "-o", str(out), "-r", "sarif"], capture_output=True)
rows = []
for x in json.loads(next(f for f in out.iterdir() if "sarif" in f.name).read_text(encoding="utf-8"))["runs"][0]["results"]:
    place = x["locations"][0]["physicalLocation"]
    rows.append([x["ruleId"], place["artifactLocation"]["uri"].split("src/cf/")[-1], place["region"]["startLine"], x["message"]["text"]])
(root.parent / "found.json").write_text(json.dumps(sorted(rows), ensure_ascii=False), encoding="utf-8")
print("   всего", len(rows), "правил", len({r[0] for r in rows}))
