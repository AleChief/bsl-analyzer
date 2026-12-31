# python funcs.py ПУТЬ_К_bsl-analyzer-app [каталог БСП]: функции отключения защиты от опасных действий (8.3.27).
source = open(__file__.replace("funcs.py", "dates.py"), encoding="utf-8").read()
exec(source[:source.index("\np = Project()")].replace('__file__.replace("dates.py", "1140.py")', '__file__.replace("funcs.py", "1140.py")'))
RULES = ("UnresolvedBareCall", "UnresolvedName", "PlatformMemberNewerThanMinVersion", "UnavailableInEnvironment")


def seen(root, minimum, cf, out):
    got = run(root, minimum, cf, out, only=False)
    return got, sorted(f"{r.rsplit('/', 1)[-1]}: {t}" for r, t in got if r.endswith(RULES))


p = Project()
p.module("Проба", 'Процедура Проба() Экспорт\n\tОтключена = ПолучитьОтключениеЗащитыОтОпасныхДействий();\n\tУстановитьОтключениеЗащитыОтОпасныхДействий(Истина);\n'
                  '\tSetUnsafeActionProtectionDisabled(GetUnsafeActionProtectionDisabled());\n\tУстановитьОтключениеЗащитыОтОпасногоДействия(Отключена);\nКонецПроцедуры\n')
p.obj("CommonForms", "CommonForm", "Ф", "<FormType>Managed</FormType>"); p.put("cf/CommonForms/Ф/Ext/Form.xml", FORM)
p.put("cf/CommonForms/Ф/Ext/Form/Module.bsl", "&НаКлиенте\nПроцедура Готово(Команда)\n\tУстановитьОтключениеЗащитыОтОпасныхДействий(Истина);\nКонецПроцедуры\n")
p.configuration()
for m in (None, "8.3.24", "8.3.27", "8.5.1"):
    print("   минимум", m)
    for line in seen(p.path("."), m, "cf", p.box / "out")[1]: print("     ", line)
p.close()
if len(sys.argv) > 2:
    root = Path(sys.argv[2])
    for m in (None, "8.3.24"):
        got, ours = seen(root, m, "src/cf", root.parent / "out")
        print(f"   БСП, минимум {m}: всего {len(got)}, по правилам", {r: sum(x.startswith(r) for x in ours) for r in RULES}, [x for x in ours if "ЗащитыОтОпасн" in x or "UnsafeAction" in x])
