# python 1140.py ПУТЬ_К_bsl-analyzer-app [номер случая ...]
# Собирает маленький проект во временной папке, запускает `mcp serve` и печатает итог по каждому случаю.
import json, shutil, subprocess, sys, tempfile, threading, time, uuid
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
NS = ('xmlns="http://v8.1c.ru/8.3/MDClasses" xmlns:v8="http://v8.1c.ru/8.1/data/core" xmlns:xs="http://www.w3.org/2001/XMLSchema" '
      'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xr="http://v8.1c.ru/8.3/xcf/readable" '
      'xmlns:cfg="http://v8.1c.ru/8.1/data/enterprise/current-config" version="2.17"')
SETTLE, LIMIT = 8, 60  # ответ не менялся столько секунд; ждать не дольше


class Project:
    def __init__(self, extension=False, root="cf"):
        self.box = Path(tempfile.mkdtemp(prefix="repro-"))
        self.root, self.ids, self.objects = root, {}, {"cf": [], "cfe": []}
        toml = f'[source]\nroot = "{root}"\n'
        if extension:
            toml += 'extensions = [{ name = "Расш", path = "cfe", scope = "InfoBase" }]\n'
        self.extension = extension
        self.put("bsl-analyzer.toml", toml + '[platform_help]\nsource = "bundled"\n')

    def path(self, name):
        return self.box / "project" / name

    def put(self, name, text):
        file = self.path(name)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode("utf-8"))

    def xml(self, name, kind, title, props="", inner=""):  # uuid постоянный: правка не должна его менять
        uid = self.ids.setdefault(name, uuid.uuid4())
        self.put(name, f'<?xml version="1.0" encoding="UTF-8"?>\n<MetaDataObject {NS}><{kind} uuid="{uid}"><Properties>'
                       f'<Name>{title}</Name>{props}</Properties>{inner}</{kind}></MetaDataObject>')

    def obj(self, folder, kind, title, props="", inner="", cf="cf"):
        entry = f"<{kind}>{title}</{kind}>"
        if entry not in self.objects[cf]:
            self.objects[cf].append(entry)
        self.xml(f"{cf}/{folder}/{title}.xml", kind, title, props, inner)

    def module(self, title, text, cf="cf"):
        self.obj("CommonModules", "CommonModule", title, "<Server>true</Server>", cf=cf)
        self.put(f"{cf}/CommonModules/{title}/Ext/Module.bsl", text)

    def catalog(self, title, *attributes):
        inner = "".join(f'<Attribute uuid="{uuid.uuid5(uuid.NAMESPACE_URL, title + a)}"><Properties><Name>{a}</Name>'
                        "<Type><v8:Type>xs:string</v8:Type></Type></Properties></Attribute>" for a in attributes)
        self.obj("Catalogs", "Catalog", title, "<CodeLength>9</CodeLength><DescriptionLength>25</DescriptionLength>",
                 f"<ChildObjects>{inner}</ChildObjects>")

    def configuration(self):
        for cf in ("cf", "cfe") if self.extension else ("cf",):
            extra = "<ObjectBelonging>Adopted</ObjectBelonging><NamePrefix>Расш_</NamePrefix>" if cf == "cfe" else ""
            self.xml(f"{cf}/Configuration.xml", "Configuration", "Демо" if cf == "cf" else "Расш",
                     extra + "<ScriptVariant>Russian</ScriptVariant>", f"<ChildObjects>{''.join(self.objects[cf])}</ChildObjects>")

    def close(self):
        shutil.rmtree(self.box, ignore_errors=True)


class Server:
    count = 0

    def __init__(self, project):
        Server.count += 1
        self.p = subprocess.Popen(
            [sys.argv[1], "mcp", "serve", "--profile", "workspace", "--mode", "stdio", "-s", str(project.box / "project"),
             "--cache-dir", str(project.box / f"cache{Server.count}")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.guard = threading.Timer(240, self.p.kill)
        self.guard.start()
        self.n = 0
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "repro", "version": "1"}})
        self.p.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        end, self.states = time.time() + LIMIT, {}
        while time.time() < end:
            self.states = {t: self.call(t, action="status")[1].get("state") for t in ("metadata", "graph", "search")}
            if all(s in ("ready", "failed") for s in self.states.values()):
                break
            time.sleep(0.3)
        if set(self.states.values()) != {"ready"}:
            print("   ВНИМАНИЕ, готовность:", self.states)

    def rpc(self, method, params):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}).encode() + b"\n")
        self.p.stdin.flush()
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError("сервер закрылся")
            answer = json.loads(line)
            if answer.get("id") == self.n:
                return answer

    def call(self, tool, **args):  # текст ответа и structuredContent
        answer = self.rpc("tools/call", {"name": tool, "arguments": args})
        if "error" in answer:
            return json.dumps(answer["error"], ensure_ascii=False), {}
        result = answer["result"]
        return "\n".join(c.get("text", "") for c in result["content"]), result.get("structuredContent") or {}

    def close(self):
        self.guard.cancel()
        self.p.stdin.close()
        try:
            self.p.wait(20)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()


def body(answer):  # содержательная часть ответа: без свежести и времени
    text, data = answer
    return data.get("result", data) if data else {"text": text}


def freshness(answer):
    fresh = answer[1].get("freshness") or {}
    return {k: fresh.get(k) for k in ("stale", "reload", "revision") if k in fresh}


def completeness(answer):
    found = answer[1].get("completeness") or (answer[1].get("freshness") or {}).get("completeness") or body(answer).get("completeness") or {}
    return found.get("status"), [r.get("code", r) if isinstance(r, dict) else r for r in found.get("reasons", [])]


def edges(answer):  # рёбра списком строк: по ним и сравниваем
    data = body(answer)
    if "edges" not in data or not isinstance(data["edges"], list):
        return ["ответ без рёбер: " + json.dumps(data, ensure_ascii=False)[:160]]
    return sorted(f"{e.get('kind')}: {e.get('from', '')} -> {e.get('to', '')}" for e in data["edges"])


def settled(server, ask, view, before):
    """Спрашивает дважды в секунду, пока ответ не простоит SETTLE секунд, но не дольше LIMIT."""
    start = changed = time.time()
    answer, path = ask(server), []
    while time.time() - start < LIMIT:
        time.sleep(0.5)
        now = ask(server)
        if view(now) != view(answer) or freshness(now) != freshness(answer):
            changed = time.time()
            path.append(f"{changed - start:.0f} с {json.dumps(freshness(now))}")
        answer = now
        moved = freshness(now) != freshness(before) or view(now) != view(before)
        busy = freshness(now).get("stale") or freshness(now).get("reload") not in (None, "idle")
        if moved and not busy and time.time() - changed >= SETTLE:
            break
    return answer, f"ждали {time.time() - start:.0f} с, переходы: {'; '.join(path) or 'нет'}"


def drift(label, project, edit, ask, view=edges):
    """Ответ работающего сервера после правки против ответа нового сервера с пустым кэшем на тех же файлах."""
    project.configuration()
    server = Server(project)
    try:
        before = ask(server)
        edit()
        project.configuration()
        live, waited = settled(server, ask, view, before)
    finally:
        server.close()
    server = Server(project)
    try:
        cold = ask(server)
    finally:
        server.close()
    same = view(live) == view(cold)
    print(f"{label}: {'РАСХОЖДЕНИЯ НЕТ' if same else 'ОШИБКА ЕСТЬ'}")
    print("   до правки:   ", view(before), freshness(before))
    print("   после правки:", view(live), freshness(live), waited)
    print("   с нуля:      ", view(cold), freshness(cold), flush=True)
    project.close()


def check(label, ok, *details):
    print(f"{label}: {'ОШИБКИ НЕТ' if ok else 'ОШИБКА ЕСТЬ'}")
    for line in details:
        print("  ", line)
    sys.stdout.flush()


def graph(**args):
    return lambda server: server.call("graph", **args)


def wanted(number):  # какие случаи запускать: все или названные в командной строке
    return not sys.argv[2:] or str(number) in sys.argv[2:]


# #1140: после правки файла граф расходится с построением с нуля, шесть случаев
def subscription(p, *types):
    source = "".join(f"<v8:Type>cfg:CatalogObject.{t}</v8:Type>" for t in types)
    p.obj("EventSubscriptions", "EventSubscription", "ЗаписьТовара",
          f"<Source>{source}</Source><Event>OnWrite</Event><Handler>CommonModule.Обмен.ПриЗаписи</Handler>")


def role(p, *objects):
    p.obj("Roles", "Role", "Чтение")
    rights = "".join(f"<object><name>{o}</name><right><name>Read</name><value>true</value></right></object>" for o in objects)
    p.put("cf/Roles/Чтение/Ext/Rights.xml", '<?xml version="1.0" encoding="UTF-8"?>\n'
          f'<Rights xmlns="http://v8.1c.ru/8.2/roles">{rights}</Rights>')


def subsystem(p, title, *content):
    items = "".join(f'<xr:Item xsi:type="xr:MDObjectRef">{c}</xr:Item>' for c in content)
    p.obj("Subsystems", "Subsystem", title, f"<Content>{items}</Content>", "<ChildObjects/>")


def form(p, base, item, text="Процедура П()\nКонецПроцедуры\n"):
    p.put(f"{base}/Ext/Form.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<Form xmlns="http://v8.1c.ru/8.3/xcf/logform">'
          f'<ChildItems><InputField name="{item}" id="1"/></ChildItems></Form>')
    p.put(f"{base}/Ext/Form/Module.bsl", text)


HANDLER = "Процедура ПриЗаписи(Источник, Отказ) Экспорт\nКонецПроцедуры\n"
OTHER = "Процедура Другая() Экспорт\nКонецПроцедуры\n"

if wanted(1):
    p = Project()
    p.catalog("Товары"), p.catalog("Цены"), p.module("Обмен", HANDLER)
    subscription(p, "Товары")
    drift("1. правка XML подписки", p, lambda: subscription(p, "Товары", "Цены"),
          graph(action="callers", id="method/common/Обмен/ПриЗаписи"))

if wanted(2):
    p = Project()
    p.catalog("Товары"), p.module("Обмен", OTHER)
    subscription(p, "Товары")
    drift("2. обработчик появился после подписки", p, lambda: p.module("Обмен", OTHER + HANDLER),
          graph(action="callers", id="method/common/Обмен/ПриЗаписи"))

if wanted(3):
    p = Project()
    p.catalog("Товары", "Артикул"), p.catalog("Цены"), p.module("Обмен", OTHER)
    p.xml("cf/Catalogs/Товары/Forms/Карточка.xml", "Form", "Карточка", "<FormType>Managed</FormType>")
    form(p, "cf/Catalogs/Товары/Forms/Карточка", "Поле")
    role(p, "Catalog.Товары")

    def both():
        p.catalog("Товары", "Артикул", "Вес")
        role(p, "Catalog.Товары", "Catalog.Цены")

    drift("3. права роли вместе с объектом, у которого есть форма", p, both, graph(action="neighbors", id="mdo/Catalog/Цены"))

if wanted(4):
    p = Project(extension=True)
    p.module("Обмен", OTHER)
    for cf, item in (("cf", "Артикул"), ("cfe", "Расш_Вес")):
        p.obj("CommonForms", "CommonForm", "Карточка", "<FormType>Managed</FormType>", cf=cf)
        form(p, f"{cf}/CommonForms/Карточка", item)
    drift("4. правка модуля одноимённой формы расширения", p,
          lambda: form(p, "cfe/CommonForms/Карточка", "Расш_Вес", "Процедура П()\n\tА = 1;\nКонецПроцедуры\n"),
          graph(action="neighbors", id="form/common/Карточка", dir="out"))

if wanted(5):
    p = Project()
    p.catalog("Виды")
    create = "Процедура Создать() Экспорт\n\tА = Справочники.Виды.СоздатьЭлемент();\nКонецПроцедуры\n"
    p.module("Первый", create), p.module("Второй", create)
    drift("5а. граф остаётся устаревшим", p, lambda: p.module("Первый", "Процедура Создать() Экспорт\nКонецПроцедуры\n"),
          graph(action="callees", id="method/common/Первый/Создать"))

    # В файле не осталось методов: поиску не нужен контекст графа, и он не просит полную сборку
    p = Project()
    p.catalog("Виды")
    p.module("Первый", create), p.module("Второй", create)
    drift("5б. то же, в модуле не осталось методов", p, lambda: p.module("Первый", "// пусто\n"),
          graph(action="neighbors", id="mdo/Catalog/Виды", dir="in"))

if wanted(6):
    def register(p, dimension):
        p.obj("InformationRegisters", "InformationRegister", "Остатки", "", f'<ChildObjects><Dimension uuid="{uuid.uuid4()}"><Properties>'
              f"<Name>{dimension}</Name><Type><v8:Type>xs:string</v8:Type></Type></Properties></Dimension></ChildObjects>")

    def counts(answer):  # число рёбер всего графа
        return body(answer).get("edges", answer[0][:200])

    p = Project()
    p.catalog("Товары"), p.module("Обмен", OTHER)
    subsystem(p, "Продажи", "Catalog.Товары")
    drift("6а. правка XML объекта из подсистемы, всего рёбер", p, lambda: p.catalog("Товары", "Вес"), graph(action="overview"), counts)

    p = Project()
    p.catalog("Товары"), p.module("Обмен", OTHER), role(p, "Catalog.Товары")
    register(p, "Товар")
    p.obj("Documents", "Document", "Заказ", '<RegisterRecords><xr:Item xsi:type="xr:MDObjectRef">InformationRegister.Остатки</xr:Item>'
          "</RegisterRecords>", "<ChildObjects/>")

    def objects():
        p.catalog("Товары", "Вес")
        register(p, "Склад")

    drift("6б. то же для роли и движений документа", p, objects, graph(action="overview"), counts)

# Рядом, в самой issue этих случаев нет
if wanted(7):
    p = Project(root=".")
    p.put("CommonForms/Карточка/Ext/Form/Module.bsl", "Процедура П() Экспорт\nКонецПроцедуры\n")
    p.xml("Configuration.xml", "Configuration", "Демо", "<ScriptVariant>Russian</ScriptVariant>",
          "<ChildObjects><CommonForm>Карточка</CommonForm></ChildObjects>")
    p.xml("CommonForms/Карточка.xml", "CommonForm", "Карточка", "<FormType>Managed</FormType>")
    s = Server(p)
    ids = [f"method/file/{dot}CommonForms/Карточка/Ext/Form/Module.bsl::П" for dot in ("", "./")]
    found = [json.dumps(body(s.call("graph", action="neighbors", id=i, dir="both")), ensure_ascii=False)[:200] for i in ids]
    check('7. (вне issue) root = ".": граф знает метод формы по id без "./"', "not_found" not in found[0] and "error" not in found[0],
          *(f"{i}: {f}" for i, f in zip(ids, found)))
    s.close(), p.close()

if wanted(8):
    p = Project()
    p.catalog("Товары"), p.catalog("Склады"), p.catalog("Цены")
    query = "ВЫБРАТЬ Т.Ссылка КАК Ссылка ИЗ Справочник.Товары КАК Т ГДЕ {}"
    p.module("Запросы", "".join(
        f'Процедура {name}() Экспорт\n\tЗапрос = Новый Запрос("{query.format(where)}");\nКонецПроцедуры\n'
        for name, where in (("ЧерезСсылка", "Т.Ссылка ССЫЛКА Справочник.Склады"),
                            ("ЧерезТип", "ТИПЗНАЧЕНИЯ(Т.Ссылка) = ТИП(Справочник.Цены)"))))
    p.configuration()
    s = Server(p)
    for name, target in (("ЧерезСсылка", "Склады"), ("ЧерезТип", "Цены")):
        found = edges(s.call("graph", action="neighbors", id=f"method/common/Запросы/{name}", dir="out", edge_kinds=["query_ref"]))
        check(f"8. (вне issue) query_ref {name}", any(target in e for e in found), found)
    s.close(), p.close()
