# python rest.py ПУТЬ_К_bsl-analyzer-app: имена типов-шаблонов, формы критериев отбора и хранилищ настроек, подсказки debug.
from pathlib import Path

source = (Path(__file__).parent / "issues.py").read_text(encoding="utf-8")
exec(source[:source.index("\ndef short(")])
FORM = ('<?xml version="1.0" encoding="UTF-8"?>\n<Form xmlns="http://v8.1c.ru/8.3/xcf/logform" version="2.17">'
        '<ChildItems><InputField name="Период" id="1"/></ChildItems></Form>')

p = Project(); p.module("Цены", "Процедура Пересчитать() Экспорт\nКонецПроцедуры\n")
for folder, kind, name in (("FilterCriteria", "FilterCriterion", "Отбор"), ("SettingsStorages", "SettingsStorage", "Хран"), ("Roles", "Role", "Админ")):
    p.obj(folder, kind, name)
    if kind != "Role":
        p.xml(f"cf/{folder}/{name}/Forms/Форма.xml", "Form", "Форма", "<FormType>Managed</FormType>")
        p.put(f"cf/{folder}/{name}/Forms/Форма/Ext/Form.xml", FORM)
p.configuration(); w = Wire(p, "c"); w.ready()


def text(answer):
    t, d = answer
    return (t if isinstance(t, str) else json.dumps(t, ensure_ascii=False)) + json.dumps(d, ensure_ascii=False)


for n, tool, args in (("list_platform", "search", {"action": "list_platform", "name": "Имя", "max_output_tokens": 50000}),
                      ("graph resolve", "graph", {"action": "resolve", "query": "РегистрБухгалтерииМенеджер"}),
                      ("symbol_info", "symbol_info", {"symbol": "РегистрБухгалтерииМенеджер"})):
    t = text(w.call(tool, **args)); print(f"   {n}: «&lt;» {t.count('&lt;')}, «<» {t.count('<')}, знаков {len(t)} | {t[:120]!r}")
for args in ({"object_type": "FilterCriterion", "object_name": "Отбор"}, {"object_type": "КритерийОтбора", "object_name": "Отбор", "form_name": "Форма"},
             {"object_type": "ХранилищеНастроек", "object_name": "Хран", "form_name": "Форма"}, {"object_type": "SettingsStorage", "object_name": "НетТакого"},
             {"object_type": "Роль", "object_name": "Админ"}):
    for action in ("form", "template"):
        a = {k: v for k, v in args.items() if k != "form_name" or action == "form"}
        print("  ", action, a, "|", " ".join(text(w.call("metadata", action=action, **a)).split())[:260])
print("   debug:", text(w.call("debug", action="set_breakpoint", module="Цены", line=1))[:200])
w.close(); p.close()
