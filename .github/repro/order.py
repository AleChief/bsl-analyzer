# python order.py ПУТЬ_К_bsl-analyzer-app: порядок находок до правки, после неё (когда сервер уже видит правку) и с пустым кэшем.
import re
from pathlib import Path

source = (Path(__file__).parent / "issues.py").read_text(encoding="utf-8")
exec(source[:source.index("\ndef busy(")])
BODY = {"Короткий": "Процедура К() Экспорт\n\tА = Остаток;\nКонецПроцедуры\n", "Средний": "Процедура С() Экспорт\n\tА = Остаток;\n\tБ = Остаток;\nКонецПроцедуры\n",
        "Длинный": "Процедура Д() Экспорт\n\tА = Остаток;\n" + "".join(f"\tСтрока{i} = Значение{i} + {i};\n" for i in range(58)) + "\tБ = Остаток;\nКонецПроцедуры\n"}


def found(s, word):
    text, card = s.call("search", action="search_code", query=word, limit=50)
    return list(dict.fromkeys(re.findall(r"CommonModules/([А-Яа-я]+)/", json.dumps(card, ensure_ascii=False).replace("\\\\", "/")))), text


for edit in ("заметка внутри метода", "заметка в конце файла"):
    p = Project()
    for k, v in BODY.items(): p.module(k, v)
    p.configuration(); s = Wire(p, "c"); s.ready(); print("  ", edit, "| до правки:", found(s, "Остаток")[0])
    old = BODY["Длинный"]; new = old.replace("КонецПроцедуры", "\t// Пометочка\nКонецПроцедуры") if "внутри" in edit else old + "// Пометочка\n"
    p.put("cf/CommonModules/Длинный/Ext/Module.bsl", new); start = time.time(); seen = None
    while time.time() - start < (60 if "внутри" in edit else 12) and not seen:
        time.sleep(.5); seen = found(s, "Пометочка")[0]
    names, text = found(s, "Остаток")
    print("   правка видна:", seen, f"через {time.time() - start:.1f} с | после правки:", names)
    print("   ответ:", re.sub(r"\s+", " ", text)[:700]); time.sleep(8); print("   ещё через 8 с:", found(s, "Остаток")[0]); s.close()
    s = Wire(p, "c2"); s.ready(); print("   с нуля:", found(s, "Остаток")[0]); s.close(); p.close()
