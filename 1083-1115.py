# python 1083-1115.py ПУТЬ_К_bsl-analyzer-app [номер случая ...]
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



def with_table(p, title, table, *columns):
    cols = "".join(f'<Attribute uuid="{uuid.uuid5(uuid.NAMESPACE_URL, title + table + c)}"><Properties><Name>{c}</Name>'
                   "<Type><v8:Type>xs:string</v8:Type></Type></Properties></Attribute>" for c in columns)
    p.obj("Catalogs", "Catalog", title, "<CodeLength>9</CodeLength><DescriptionLength>25</DescriptionLength>",
          f'<ChildObjects><TabularSection uuid="{uuid.uuid5(uuid.NAMESPACE_URL, title + table)}"><Properties><Name>{table}</Name></Properties>'
          f"<ChildObjects>{cols}</ChildObjects></TabularSection></ChildObjects>")


p = Project()
p.catalog("Причины"), with_table(p, "Товары", "Цены", "Приоритет")
q = lambda name, text: f'Процедура {name}() Экспорт\n\tЗапрос = Новый Запрос("{text}");\nКонецПроцедуры\n'
p.module("Запросы",
         q("Колонка", "ВЫБРАТЬ Цены.Приоритет КАК Приоритет ИЗ Справочник.Товары.Цены КАК Цены")
         + q("Вложенная", "ВЫБРАТЬ Т.Цены.(Приоритет, ЗНАЧЕНИЕ(Справочник.Причины.ПустаяСсылка) КАК Пусто) ИЗ Справочник.Товары КАК Т"))
p.configuration()
s = Server(p)
out = {n: edges(s.call("graph", action="neighbors", id=f"method/common/Запросы/{n}", dir="out")) for n in ("Колонка", "Вложенная")}
check("#1083 колонка табличной части не стала реквизитом объекта", not any("attribute/" in e and "Товары/Приоритет" in e for e in out["Колонка"]), *out["Колонка"])
fake = body(s.call("graph", action="resolve", query="Приоритет"))
print("   resolve:", json.dumps(fake, ensure_ascii=False)[:400])
check("#1115 ЗНАЧЕНИЕ во вложенной таблице даёт query_ref", any("Причины" in e for e in out["Вложенная"]), *out["Вложенная"])
s.close(), p.close()
