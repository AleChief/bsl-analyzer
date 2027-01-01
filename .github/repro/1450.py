# python 1450.py ПУТЬ_К_bsl-analyzer-app [каталог БСП]: поиск по имени объектов всех видов, выгрузка Конфигуратора и EDT.
from pathlib import Path

listing = (Path(__file__).parent / "issues.py").read_text(encoding="utf-8")
exec(listing[:listing.index("\ndef extension_form(")].replace("\ndef kinds():", "\ndef kinds(edt=False):"))
K = eval(listing[listing.index("K = [") + 4:listing.index("    p = Project(); p.catalog(\"Товары\")\n    for i, (folder, en, _)")])


def row(c):
    a = c.get("address", {}); place = a.get("location") or {}
    return f"{c.get('category')} graph_id={a.get('graph_id')} файл={place.get('path') if isinstance(place, dict) else place}"


def ask(w, query):
    return body(w.call("graph", action="resolve", query=query, top=100))


print("-- выгрузка Конфигуратора: по одному объекту каждого вида")
kinds()

print("-- одно имя у объектов всех видов: сколько строк в ответе")
p = Project(); p.catalog("Проба")
for folder, en, _ in K: p.obj(folder, en, "Проба")
p.put("cf/CommonForms/Проба/Ext/Form.xml", FORM := '<?xml version="1.0" encoding="UTF-8"?>\n<Form xmlns="http://v8.1c.ru/8.3/xcf/logform" version="2.17"><ChildItems><InputField name="Период" id="1"/></ChildItems></Form>')
p.put("cf/CommonForms/Проба/Ext/Form/Module.bsl", "&НаКлиенте\nПроцедура Готово(Команда)\n\tПоказать();\nКонецПроцедуры\n\n&НаКлиенте\nПроцедура Показать()\n\tПериод = 1;\nКонецПроцедуры\n")
p.module("Обмен", "Процедура Обновить() Экспорт\n\tТаблица = ВнешниеИсточникиДанных.Проба.Таблицы;\n\tВнешниеИсточникиДанных.Проба.УстановитьСоединение();\nКонецПроцедуры\n")
p.configuration(); w = Wire(p, "c"); w.ready(); x = ask(w, "Проба")
print(f"   видов {len(K) + 1}, найдено {x.get('total')} точно={x.get('total_exact')}")
for q in ("ОбщаяФорма.Проба", "CommonForm.Проба", "ВнешнийИсточникДанных.Проба", "ОбщаяКартинка.проба", "StyleItem.Проба"):
    x = ask(w, q); print(f"   {q}: {x.get('total')}", [row(c) for c in x.get("candidates", [])])
print("   строки с graph_id:", [row(c) for c in ask(w, "Проба").get("candidates", []) if c.get("address", {}).get("graph_id")])
print("   symbol_info ОбщаяКартинка.Проба:", short(w.call("symbol_info", symbol="ОбщаяКартинка.Проба"), 500))
p.obj("CommonPictures", "CommonPicture", "Новая"); p.obj("StyleItems", "StyleItem", "Новый"); p.configuration(); time.sleep(12)
for q in ("ОбщаяКартинка.Новая", "ЭлементСтиля.Новый"): print(f"   добавлено на ходу, {q}:", ask(w, q).get("total"))
p.path("cf/StyleItems/Проба.xml").unlink(); time.sleep(12); print("   удалено на ходу, ЭлементСтиля.Проба:", ask(w, "ЭлементСтиля.Проба").get("total"))
w.close(); p.close()

print("-- проект EDT")
p = Project(root="src"); MD = 'xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass"'
p.put("src/Configuration/Configuration.mdo", f'<?xml version="1.0" encoding="UTF-8"?>\n<mdclass:Configuration {MD} uuid="{uuid.uuid4()}"><name>Демо</name></mdclass:Configuration>')
for i, (folder, en, _) in enumerate(K):
    p.put(f"src/{folder}/Проба{i}Х/Проба{i}Х.mdo", f'<?xml version="1.0" encoding="UTF-8"?>\n<mdclass:{en} {MD} uuid="{uuid.uuid4()}"><name>Проба{i}Х</name></mdclass:{en}>')
w = Wire(p, "c"); w.ready()
lost = [ru for i, (_, _, ru) in enumerate(K) if ask(w, f"{ru}.Проба{i}Х").get("total") != 1]
print("   не находятся:", len(lost), ", ".join(lost)); w.close(); p.close()

if len(sys.argv) > 2:
    root = Path(sys.argv[2]); p = Project(); shutil.rmtree(p.box / "project"); (p.box / "project").symlink_to(root)
    t = time.time(); w = Wire(p, "c"); w.ready(900); print(f"-- БСП: готово через {time.time() - t:.0f} с")
    for q in ("ОбщаяКартинка.Информация", "ПараметрСеанса.ТекущийПользователь", "ЭлементСтиля.ПоясняющийТекст", "Язык.Русский", "ОбщаяФорма.Вопрос", "Информация"):
        t = time.time(); x = ask(w, q); print(f"   {q}: {x.get('total')} за {(time.time() - t) * 1000:.0f} мс", [row(c) for c in x.get("candidates", [])[:3]])
    w.close(); p.close()
