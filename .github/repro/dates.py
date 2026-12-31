# python dates.py ПУТЬ_К_bsl-analyzer-app [каталог БСП]: PlatformMemberNewerThanMinVersion при старой минимальной платформе.
import collections, re, subprocess
from concurrent.futures import ThreadPoolExecutor
source = (Path(__file__).parent / "1140.py").read_text(encoding="utf-8") if "Path" in globals() else open(__file__.replace("dates.py", "1140.py"), encoding="utf-8").read()
exec(source[:source.index("\ndef drift(")])
FORM = '<?xml version="1.0" encoding="UTF-8"?>\n<Form xmlns="http://v8.1c.ru/8.3/xcf/logform" version="2.17"><AutoCommandBar name="ФормаКоманднаяПанель" id="-1"/></Form>'


def run(root, minimum, source_root, out, only=True):
    (root / "bsl-analyzer.toml").write_text((f'min_platform_version = "{minimum}"\n' if minimum else "") + f'[source]\nroot = "{source_root}"\n[platform_help]\nsource = "bundled"\n', encoding="utf-8")
    out.mkdir(exist_ok=True)
    r = subprocess.run([sys.argv[1], "analyze", "-s", str(root), "-o", str(out), "-r", "sarif", *(["--only-diagnostic", "PlatformMemberNewerThanMinVersion"] if only else [])], capture_output=True)
    files = [f for f in out.iterdir() if "sarif" in f.name]
    if not files: print("   код", r.returncode, r.stderr.decode("utf-8", "replace")[-400:]); return []
    data = json.loads(files[0].read_text(encoding="utf-8")); files[0].unlink()
    return [(x["ruleId"], x["message"]["text"]) for x in data["runs"][0]["results"]]


p = Project()
p.module("Проба", 'Процедура Проба() Экспорт\n\tСтроки = Новый Массив;\n\tСтроки.Добавить(ТекущаяДата());\n\tЗапрос = Новый Запрос("ВЫБРАТЬ 1");\n\tЗапрос.Выполнить();\n\tСообщить(СтрДлина("текст"));\n\tЧасти = СтрРазделить("а,б", ",");\nКонецПроцедуры\n')
p.obj("CommonForms", "CommonForm", "Ф", "<FormType>Managed</FormType>"); p.put("cf/CommonForms/Ф/Ext/Form.xml", FORM)
p.put("cf/CommonForms/Ф/Ext/Form/Module.bsl", "&НаКлиенте\nПроцедура Готово(Команда)\n\tЗакрыть();\n\tЭтаФорма.Закрыть();\n\tЭтотОбъект.Активизировать();\nКонецПроцедуры\n")
p.configuration()
for m in ("8.3.5", "8.3.6", "8.3.10", "8.3.14"):
    print("  ", m, sorted(re.sub(r" доступен с версии платформы ([\d.]+),.*", r" \1", t) for _, t in run(p.path("."), m, "cf", p.box / "out")))
p.close()
if len(sys.argv) > 2:
    root = Path(sys.argv[2])
    for m in ("8.3.17", "8.3.10", None):
        got = run(root, m, "src/cf", root.parent / "out", only=bool(m)); c = collections.Counter(r for r, _ in got)
        names = collections.Counter(re.sub(r" доступен с версии платформы ([\d.]+),.*", r" \1", t) for r, t in got if r.endswith("PlatformMemberNewerThanMinVersion"))
        print(f"   БСП, минимум {m}: всего {len(got)}, правил {len(c)}, разных имён {len(names)}", sorted(names.items(), key=lambda x: (-x[1], x[0]))[:200] if m else sorted(c.items()))
