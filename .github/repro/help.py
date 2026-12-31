# python help.py ПУТЬ_К_bsl-analyzer-app [platform_facts.json]: syntax_help по каждому типу и по членам типов с «<…>» в имени.
import html, json, sys, time
from pathlib import Path

source = (Path(__file__).parent / "issues.py").read_text(encoding="utf-8")
exec(source[:source.index("\ndef short(")])
FACTS = json.loads(Path(sys.argv[2] if len(sys.argv) > 2 else Path(APP).parents[2] / "crates/bsl-platform/data/platform_facts.json").read_text(encoding="utf-8"))

p = Project(); p.module("Цены", "Процедура Пересчитать() Экспорт\nКонецПроцедуры\n"); p.configuration()
w = Wire(p, "c")
names = sorted({t["name"] for t in FACTS["types"]})


def many(calls, step=40):
    out = []
    for i in range(0, len(calls), step):
        ids = [w.post("syntax_help", **c) for c in calls[i:i + step]]
        out += [w.take(n) for n in ids]
    return out


def table(name, budget=None):
    a = w.call("syntax_help", name=name, **({"max_output_tokens": budget} if budget else {}))
    t, c = a
    print(f"   {name} (бюджет {budget or 'обычный'}): «Методов нет.»={'Методов нет.' in t} раздел={'## Свойства' in t} знаков={len(t)} "
          f"свойств в карточке={len(c.get('properties') or [])} методов={len(c.get('methods') or [])} усечён={c.get('text_truncated')}/{c.get('budget_exhausted')} | {t.strip().splitlines()[-1][:150]}")


for n in ("ВидСравнения", "ТаблицаЗначений", "Запрос", "ОписаниеОповещения"): table(n)
for b in (None, 50000): table("БиблиотекаКартинок", b)
for budget in (None, 50000):
    extra = {"max_output_tokens": budget} if budget else {}
    s = dict.fromkeys(("нет ответа", "Методов нет", "из них есть свойства в карточке", "обрезано", "карточка без единого свойства, хотя они есть", "свойства карточки нет в тексте",
                       "свойство в тексте дважды", "&lt; в ответе", "bsl_syntax_help"), 0)
    owners = {}
    for x in FACTS["properties"]: owners.setdefault(x["type_name"], []).append(x["name"])
    english = {t["name"]: t["english_name"] for t in FACTS["types"]}
    for n, (t, c) in zip(names, many([{"name": n, **extra} for n in names])):
        if c.get("kind") != "type": s["нет ответа"] += 1; continue
        card = c.get("properties") or []; own = owners.get(n) or owners.get(english[n]) or []
        s["Методов нет"] += "Методов нет." in t
        s["из них есть свойства в карточке"] += "Методов нет." in t and bool(card)
        s["обрезано"] += bool(c.get("budget_exhausted") or c.get("text_truncated"))
        s["карточка без единого свойства, хотя они есть"] += bool(own) and not card
        rows = [f"| {x['name']} | {x['english_name']} |" for x in card]
        part = t[t.find("## Свойства"):] if "## Свойства" in t else ""
        if budget: s["свойства карточки нет в тексте"] += any(r not in part for r in rows)
        s["свойство в тексте дважды"] += any(part.count(r) > rows.count(r) for r in set(rows))
        s["&lt; в ответе"] += "&lt;" in t + json.dumps(c, ensure_ascii=False)
        s["bsl_syntax_help"] += "bsl_syntax_help" in t
    print(f"   всего типов {len(names)}, бюджет {budget or 'обычный'}:", "; ".join(f"{k} {v}" for k, v in s.items()))

odd = [x for x in names if "&lt;" in x]
print("   типов с «<…>»:", len(odd), "пример:", odd[0] if odd else "")
for kind in ("methods", "properties"):
    m = [(x["type_name"], x["name"]) for x in FACTS[kind] if "&lt;" in x["type_name"]]
    for how, f in (("как в данных", lambda v: v), ("раскрытое", html.unescape)):
        got = many([{"name": f(n), "type_name": f(t)} for t, n in m])
        bad = [f"{f(t)}.{f(n)}" for (t, n), (_, c) in zip(m, got) if c.get("kind") not in ("type_method", "type_property", "method", "property", "member")]
        print(f"   {kind}, имя {how}: всего {len(m)}, не открылось {len(bad)}", bad[:3], "виды:", sorted({str(c.get('kind') or c.get('status')) for _, c in got}))
r = w.call("search", action="list_platform", name="РегистрБухгалтерииМенеджер"); print("   list_platform:", re.sub(r"\s+", " ", r[0])[:250])
w.close(); p.close()
