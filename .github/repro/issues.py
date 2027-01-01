# python issues.py ПУТЬ_К_bsl-analyzer-app: шесть случаев подряд, каждый печатает свои ответы.
import json, os, queue, re, subprocess, sys, tempfile, threading, time, traceback
from pathlib import Path

source = (Path(__file__).parent / "1140.py").read_text(encoding="utf-8")
exec(source[:source.index("\ndef drift(")])
APP = sys.argv[1]


class Wire:
    """Сервер без ожидания готовности: ответы разбирает отдельный поток, запросы можно слать пачкой."""
    def __init__(self, project, cache):
        self.start = time.time()
        self.p = subprocess.Popen([APP, "mcp", "serve", "--profile", "workspace", "--mode", "stdio", "-s", str(project.box / "project"),
                                   "--cache-dir", str(project.box / cache)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.guard = threading.Timer(200, self.p.kill); self.guard.start()
        self.n, self.got, self.more = 0, {}, threading.Condition()
        threading.Thread(target=self.read, daemon=True).start()
        self.first = self.wait(self.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "repro", "version": "1"}}), 120)
        self.hello = time.time() - self.start
        if "error" in self.first: return
        self.p.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'); self.p.stdin.flush()

    def read(self):
        for line in self.p.stdout:
            a = json.loads(line)
            with self.more:
                self.got[a.get("id")] = a; self.more.notify_all()

    def send(self, method, params):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}).encode() + b"\n"); self.p.stdin.flush()
        return self.n

    def wait(self, n, limit=60):
        with self.more:
            assert self.more.wait_for(lambda: n in self.got, limit), "нет ответа"
            return self.got.pop(n)

    def post(self, tool, **args):
        return self.send("tools/call", {"name": tool, "arguments": args})

    def take(self, n):
        a = self.wait(n); r = a.get("result") or {}
        return "\n".join(c.get("text", "") for c in r.get("content", [])) or json.dumps(a.get("error"), ensure_ascii=False), r.get("structuredContent") or {}

    def call(self, tool, **args):
        return self.take(self.post(tool, **args))

    def ready(self, limit=60):
        end = time.time() + limit
        while time.time() < end:
            s = {t: self.call(t, action="status")[1].get("state") for t in ("metadata", "graph", "search")}
            if set(s.values()) == {"ready"}: return True
            time.sleep(.3)
        print("   ВНИМАНИЕ, готовность:", s); return False

    def close(self):
        self.guard.cancel(); self.p.stdin.close()
        try: self.p.wait(20)
        except subprocess.TimeoutExpired: self.p.kill(); self.p.wait()


def short(a, size=330):
    return re.sub(r"\s+", " ", a[0] + " || " + json.dumps(a[1], ensure_ascii=False))[:size]


def busy():
    p = Project(); p.module("Цены", "Процедура Пересчитать() Экспорт\nКонецПроцедуры\n"); p.configuration()
    a = Wire(p, "c"); a.ready(); b = Wire(p, "c"); time.sleep(8)
    for tool, args in (("graph", {"action": "status"}), ("graph", {"action": "callers", "id": "method/common/Цены/Пересчитать"}), ("search", {"action": "search_code", "query": "Пересчитать"}),
                       ("graph", {"action": "resolve", "query": "Цены"}), ("symbol_info", {"symbol": "Цены.Пересчитать"}), ("search", {"action": "status"})):
        x = b.call(tool, **args); t = x[0] + json.dumps(x[1], ensure_ascii=False)
        print(f"   {tool} {args.get('action', '')}: занят={'used by another live process' in t} строится={'index_building' in t or 'still building' in t or 'still indexing' in t} | {short(x)}")
    b.close(); a.close()
    for f in (p.box / "c").rglob("bsl-search.db*"):
        if f.name == "bsl-search.db": f.write_bytes(f.read_bytes()[:f.stat().st_size // 2]); print("   обрезан", f.name)
        else: f.unlink()
    a = Wire(p, "c"); time.sleep(6); x = a.call("search", action="search_code", query="Пересчитать"); print("   сломанный индекс:", "путь назван" if "bsl-search.db" in x[0] + json.dumps(x[1]) else "путь НЕ назван", "|", short(x)); a.close(); p.close()


def kinds():
    K = [("DocumentJournals", "DocumentJournal", "ЖурналДокументов"), ("FilterCriteria", "FilterCriterion", "КритерийОтбора"), ("SettingsStorages", "SettingsStorage", "ХранилищеНастроек"), ("Sequences", "Sequence", "Последовательность"),
         ("DocumentNumerators", "DocumentNumerator", "НумераторДокументов"), ("ExternalDataSources", "ExternalDataSource", "ВнешнийИсточникДанных"), ("CommonPictures", "CommonPicture", "ОбщаяКартинка"), ("CommonTemplates", "CommonTemplate", "ОбщийМакет"),
         ("CommonAttributes", "CommonAttribute", "ОбщийРеквизит"), ("CommonCommands", "CommonCommand", "ОбщаяКоманда"), ("CommandGroups", "CommandGroup", "ГруппаКоманд"), ("FunctionalOptions", "FunctionalOption", "ФункциональнаяОпция"),
         ("FunctionalOptionsParameters", "FunctionalOptionsParameter", "ПараметрФункциональныхОпций"), ("SessionParameters", "SessionParameter", "ПараметрСеанса"), ("XDTOPackages", "XDTOPackage", "ПакетXDTO"), ("WSReferences", "WSReference", "WSСсылка"),
         ("Bots", "Bot", "Бот"), ("Languages", "Language", "Язык"), ("Styles", "Style", "Стиль"), ("StyleItems", "StyleItem", "ЭлементСтиля"), ("Interfaces", "Interface", "Интерфейс"), ("CommonForms", "CommonForm", "ОбщаяФорма"),
         ("Roles", "Role", "Роль"), ("DefinedTypes", "DefinedType", "ОпределяемыйТип"), ("Constants", "Constant", "Константа")]
    p = Project(); p.catalog("Товары")
    for i, (folder, en, _) in enumerate(K): p.obj(folder, en, f"Проба{i}Х")
    p.configuration(); s = Wire(p, "c"); s.ready(); lost = []
    for i, (_, en, ru) in enumerate(K):
        r = [body(s.call("graph", action="resolve", query=q)) for q in (f"{ru}.Проба{i}Х", f"Проба{i}Х")]; y = body(s.call("symbol_info", symbol=f"{ru}.Проба{i}Х"))
        m = short(s.call("metadata", action="object", object_type=en, object_name=f"Проба{i}Х"), 90) if i == 6 else ""
        print(f"   {ru}: resolve полное {r[0].get('total')} точно={r[0].get('total_exact')}, короткое {r[1].get('total')}; symbol_info {y.get('status', y.get('outcome'))} {y.get('total')} {m}")
        if not r[0].get("total") and not r[1].get("total"): lost.append(ru)
    print("   не находятся:", len(lost), ", ".join(lost)); s.close(); p.close()


def extension_form():
    p = Project(extension=True); p.obj("Catalogs", "Catalog", "Товары", inner="<ChildObjects><Form>ФормаЭлемента</Form></ChildObjects>")
    p.obj("Catalogs", "Catalog", "Товары", "<ObjectBelonging>Adopted</ObjectBelonging>", "<ChildObjects><Form>Расш_Форма</Form></ChildObjects>", cf="cfe")
    for cf, f in (("cf", "ФормаЭлемента"), ("cfe", "Расш_Форма")):
        p.xml(f"{cf}/Catalogs/Товары/Forms/{f}.xml", "Form", f, "<FormType>Managed</FormType>")
        p.put(f"{cf}/Catalogs/Товары/Forms/{f}/Ext/Form.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<Form xmlns="http://v8.1c.ru/8.3/xcf/logform" version="2.17"><Attributes/></Form>')
    p.xml("cfe/Catalogs/Товары/Templates/Расш_Макет.xml", "Template", "Расш_Макет", "<TemplateType>TextDocument</TemplateType>")
    p.configuration(); s = Wire(p, "c"); s.ready(); base = dict(action="form", object_type="Catalog", object_name="Товары")
    for extra in ({}, {"root_id": "Расш"}, {"root_id": ""}, {"form_name": "Расш_Форма"}):
        x = s.call("metadata", **base, **extra); t = x[0] + json.dumps(x[1], ensure_ascii=False)
        print(f"   {extra}: ФормаЭлемента={'ФормаЭлемента' in t} Расш_Форма={'Расш_Форма' in t} полнота={completeness(x)} | {short(x, 260)}")
    for extra in ({}, {"root_id": ""}, {"template_name": "Расш_Макет"}): print(f"   template {extra}:", short(s.call("metadata", **{**base, "action": "template"}, **extra), 260))
    s.close(); p.close()


def order():
    p = Project(); m = {"Короткий": "Процедура К() Экспорт\n\tА = Остаток;\nКонецПроцедуры\n", "Средний": "Процедура С() Экспорт\n\tА = Остаток;\n\tБ = Остаток;\nКонецПроцедуры\n",
                        "Длинный": "Процедура Д() Экспорт\n\tА = Остаток;\n" + "".join(f"\tСтрока{i} = Значение{i} + {i};\n" for i in range(58)) + "\tБ = Остаток;\nКонецПроцедуры\n"}
    for k, v in m.items(): p.module(k, v)
    p.configuration()
    found = lambda s, limit: re.findall(r"CommonModules/([А-Яа-я]+)/", json.dumps(s.call("search", action="search_code", query="Остаток", limit=limit)[1], ensure_ascii=False))
    uniq = lambda x: list(dict.fromkeys(x)); ask = lambda s: uniq(found(s, 50)) + ["limit 2:"] + uniq(found(s, 2)); s = Wire(p, "c"); s.ready(); print("   до правки:", ask(s))
    p.put("cf/CommonModules/Длинный/Ext/Module.bsl", m["Длинный"] + "// заметка\n"); t = time.time(); seen = {}
    while time.time() - t < 25:
        seen.setdefault(" ".join(ask(s)), round(time.time() - t, 1)); time.sleep(.4)
    print("   после правки, ответ и секунда, когда он появился:"); [print("     ", at, k) for k, at in seen.items()]; s.close()
    s = Wire(p, "c2"); s.ready(); print("   с нуля:", ask(s)); s.close(); p.close()


def parallel():
    p = Project()
    for i in range(40): p.module(f"М{i}", "".join(f"Процедура П{i}_{j}() Экспорт\n\tЦена = Остаток + {j};\nКонецПроцедуры\n" for j in range(20)))
    p.configuration(); s = Wire(p, "c"); s.ready()
    for width in (1, 2, 4, 8):
        unknown = total = both = 0
        for i in range(0, 120, width):
            ids = [s.post("search", **({"action": "status"} if (i + k) % 2 else {"action": "search_code", "query": f"Остаток П{i}"})) for k in range(width)]
            for n in ids:
                t, d = s.take(n); j = json.dumps(d, ensure_ascii=False); total += 1
                bad = "snapshot_unavailable" in j or "Indexing lexical: unknown" in t; unknown += bad; both += bad and d.get("state") == "ready"
        print(f"   одновременно {width}: unknown {unknown} из {total}, из них при state=ready {both}")
    s.close(); p.close()


def pause():
    p = Project(); p.module("Цены", "Процедура П() Экспорт\nКонецПроцедуры\n"); p.configuration()
    signal = lambda seconds: p.put(".bsl-analyzer/watch-paused", str(int(time.time()) + seconds))
    def start(title):
        s = Wire(p, "c"); refused = (s.first.get("error") or {})
        print(f"   {title}: initialize через {s.hello:.1f} с, " + (f"отказ: {json.dumps(refused, ensure_ascii=False)}" if refused else "сервер отвечает"), flush=True)
        return s, not refused
    s, _ = start("без паузы"); s.ready(); s.close()
    for seconds in (3, 25, 90):
        signal(seconds); s, served = start(f"пауза {seconds} с, кэш готов")
        if served: s.close()
        else: print("   процесс завершился сам, код", s.p.wait(20)); s.guard.cancel()
    signal(-5); s, _ = start("после паузы"); s.ready(); signal(25); t = time.time(); s.wait(s.send("tools/list", {})); print(f"   работающий сервер в паузе: tools/list через {time.time() - t:.1f} с"); s.close(); p.close()


for name, case in (("Б. занятый кэш", busy), ("В. виды", kinds), ("Г. форма расширения", extension_form), ("Д. порядок", order), ("Е. unknown", parallel), ("Ж. пауза", pause)):
    if len(sys.argv) > 2 and case.__name__ not in sys.argv[2:]: continue
    print("#####", name, flush=True)
    try: case()
    except Exception: traceback.print_exc(file=sys.stdout)
    sys.stdout.flush()
