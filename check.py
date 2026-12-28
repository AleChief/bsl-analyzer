"""check.py <findings|server|refs|upgrade> <corpus> <bin dir> <base> <candidate>... - compares builds of bsl-analyzer on one machine."""
import collections, json, os, queue, re, shutil, subprocess, sys, threading, time
from pathlib import Path

MODE, SRC, BIN, REFS = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve(), sys.argv[4:]
WORK = Path("work").resolve(); WORK.mkdir(exist_ok=True)
ENV = {**os.environ, "BSL_PLATFORM_PATH": str(WORK / "none"), "BSL_PLATFORM_HELP_CACHE_DIR": str(WORK / "help"), "RUST_LOG": "warn,mcp_server=info"}
S1, S2 = "ОбщегоНазначения.ОбщийМодуль", "ОбщегоНазначения.ЗначениеРеквизитаОбъекта"
QUERIES = ["ЗначениеРеквизитаОбъекта", "ОбщегоНазначения"]


def exe(ref):
    found = list(BIN.glob(f"bin-*-{ref}/bsl-analyzer-app*"))
    return found[0] if found else None


def cpu(p):
    if os.name == "nt":
        import ctypes
        t = [ctypes.c_ulonglong() for _ in range(4)]; k = ctypes.windll.kernel32
        k.GetProcessTimes.argtypes = [ctypes.c_void_p] * 5; k.GetProcessTimes(int(p._handle), *map(ctypes.byref, t)); return round((t[2].value + t[3].value) / 1e7, 1)
    try: f = Path(f"/proc/{p.pid}/stat").read_text().rsplit(")", 1)[1].split()
    except OSError: return 0.0
    return round((int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK"), 1)


class Server:
    def __init__(self, ref, ws, cache, log):
        self.log = WORK / log; Path(cache).mkdir(parents=True, exist_ok=True); self.t0 = time.perf_counter(); self.n = 0; self.q = queue.Queue(); self.code = None
        self.p = subprocess.Popen([str(exe(ref)), "mcp", "serve", "--profile", "workspace", "--mode", "stdio", "--source-dir", str(ws), "--enable-tool", "references"], cwd=ws,
                                  env={**ENV, "BSL_CACHE_DIR": str(cache)}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(self.log, "wb"))
        threading.Thread(target=lambda: [self.q.put(x) for x in self.p.stdout] + [self.q.put(b"")], daemon=True).start()

    def __enter__(self):
        self.ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "check", "version": "1"}})
        self.p.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'); self.p.stdin.flush(); return self

    def ask(self, method, params, wait=900):
        self.n += 1; self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}, ensure_ascii=False).encode() + b"\n"); self.p.stdin.flush()
        while True:
            x = self.q.get(timeout=wait)
            if not x: raise RuntimeError(f"server closed, code {self.p.poll()}: " + self.log.read_text("utf-8", "replace")[-1500:])
            m = json.loads(x)
            if m.get("id") == self.n: return m.get("result") if "result" in m else {"error": m["error"]}

    def tool(self, name, **a):
        r = self.ask("tools/call", {"name": name, "arguments": a})
        if "error" in r: return r
        if r.get("structuredContent"): return r["structuredContent"]
        try: return json.loads(r["content"][0]["text"])
        except Exception: return r

    def ready(self, limit=1200):
        at = {}
        while True:
            for n in ("metadata", "graph", "search", "diagnostics"):
                v = self.tool(n, action="status"); good = str(v.get("status") or v.get("state")) == "ready" and not v.get("stale") and v.get("reload") in (None, "none")
                if good: at.setdefault(n, round(time.perf_counter() - self.t0, 1))
                else: at.pop(n, None); last = v
            if len(at) == 4: return at
            if time.perf_counter() - self.t0 > limit: raise RuntimeError("not ready: " + json.dumps(last, ensure_ascii=False)[:900])
            time.sleep(0.5)

    def __exit__(self, *e):
        try: self.p.stdin.close(); self.p.wait(30); self.code = self.p.returncode
        except subprocess.TimeoutExpired: self.p.kill(); self.code = "killed after 30 s"


def workspace(name):
    ws = WORK / name; shutil.copytree(SRC, ws / "src" / "cf"); (ws / "bsl-analyzer.toml").write_text('[source]\nroot = "src/cf"\nextensions = []\n', "utf-8"); return ws


def flat(x, at=""):
    if isinstance(x, dict): return [y for k, v in x.items() if k not in ("freshness", "elapsed_ms", "revision") for y in flat(v, f"{at}.{k}")]
    if isinstance(x, list): return [y for v in x for y in flat(v, at + "[]")]
    return [(at, json.dumps(x, ensure_ascii=False))]


def equal(a, b): return flat(a) == flat(b)


def differ(a, b, limit=14):
    A, B = collections.defaultdict(list), collections.defaultdict(list)
    for k, v in flat(a): A[k].append(v)
    for k, v in flat(b): B[k].append(v)
    rows = [(k, A.get(k), B.get(k)) for k in sorted({*A, *B}) if A.get(k) != B.get(k)]
    for k, x, y in rows[:limit * 3]:
        kind = "new field" if x is None else "gone" if y is None else "changed"
        print(f"      {kind} {k}: {str((x or [])[:2])[:170]} -> {str((y or [])[:2])[:170]} ({len(x or [])}/{len(y or [])})")
    return len(rows)


def findings():
    result = {}
    for turn in (1, 2):
        for ref in REFS if turn == 1 else REFS[::-1]:
            if not exe(ref): print("no build", ref); continue
            out = WORK / f"{ref}.jsonl"; t = time.perf_counter()
            with open(out, "wb") as f, open(WORK / f"{ref}.err", "wb") as e:
                p = subprocess.Popen([str(exe(ref)), "analyze", "-s", str(SRC), "--format", "jsonl", "--workers", "4"], env={**ENV, "BSL_CACHE_DIR": str(WORK / f"cache-{ref}-{turn}")}, stdout=f, stderr=e); used = 0
                while p.poll() is None: used = cpu(p) or used; time.sleep(0.3)
            print(f"{ref} run {turn}: code {p.returncode}, {time.perf_counter() - t:.0f} s, cpu {used:.0f} s", flush=True); found = {}
            for line in out.read_text("utf-8", "replace").splitlines():
                o = json.loads(line)
                if o.get("type") == "done": print("   ", {k: o.get(k) for k in ("total_files", "total_diagnostics", "failed_files", "elapsed_secs")})
                for d in o.get("diagnostics") or []: found[(d["code"], re.split(r"[\\/]cf[\\/]", o["path"])[-1].replace("\\", "/"), d.get("start_line"), d["message"])] = d.get("severity")
            result[ref] = found
    base = result[REFS[0]]
    for ref in REFS[1:]:
        if ref not in result: continue
        new, gone = [k for k in result[ref] if k not in base], [k for k in base if k not in result[ref]]; c, g = collections.Counter(k[0] for k in new), collections.Counter(k[0] for k in gone)
        print(f"== {REFS[0]} -> {ref}: new {len(new)}, gone {len(gone)}")
        for code in sorted({*c, *g}, key=lambda x: -c[x]): print(f"   {code} +{c[code]} -{g[code]}")
        places = {k[:3] for k in base}; pairs = collections.Counter(" <- ".join(re.findall(r"'([^']*)'", k[3])[:2]) for k in new if k[0] == "TypeMismatch" and k[:3] not in places)
        print("   TypeMismatch at new places:", sum(pairs.values())); [print("     ", n, s[:200]) for s, n in pairs.most_common(40)]
        for code in ("UnionFieldCountMismatch", "UnknownPredefinedValueInQuery", "QueryToMissingMetadata", "UnknownFieldInQuery", "MismatchedArgCount", "UnresolvedMethodCall"):
            for k in [k for k in new if k[0] == code][:6]: print("   ", code, k[1], k[2], k[3][:200])


        for code in ("UnresolvedBareCall", "UnresolvedName"):
            some = [k for k in new if k[0] == code]; names = collections.Counter(re.sub(r".*?['«\"]([^'»\"]+)['»\"].*", r"\1", k[3]) for k in some)
            print(f"   {code}: {len(some)} new, {len({k[1] for k in some})} files, names {names.most_common(40)}")
            for k in some[:: max(1, len(some) // 25)][:25]: print("      ", k[1], k[2] + 1, k[3][:220])


def refs():
    """the same questions about references to two builds: the answers must be equal"""
    asked = []
    for m in sorted((SRC / "CommonModules").glob("*/Ext/Module.bsl")):
        name = m.parts[-3]; found = re.findall(r"^\s*(?:Функция|Процедура)\s+([А-Яа-яЁё\w]+)\s*\([^)]*\)\s*Экспорт", m.read_text("utf-8-sig", "replace"), re.M | re.I)
        asked += [f"{name}.{x}" for x in found[:: max(1, len(found) // 2)][:2]]
    asked = asked[:: max(1, len(asked) // 260)][:260] + ["ОбщегоНазначения", "Пользователи", "ОбщегоНазначенияКлиент", "Справочник.Пользователи", "Справочники.Пользователи", "Перечисление.ДаНет", "РегистрСведений.СведенияОПользователях"]
    ws, got = workspace("ws"), {}
    for ref in REFS[1:3]:
        with Server(ref, ws, WORK / f"c-{ref}", f"{ref}.err") as s:
            print(ref, "ready", s.ready(), flush=True); t = time.perf_counter(); got[ref] = {q: s.tool("references", symbol=q) for q in asked}
            print(f"{ref}: {len(asked)} questions, {time.perf_counter() - t:.0f} s", flush=True)
    a, b = got[REFS[1]], got[REFS[2]]; bad = [q for q in asked if not equal(a[q], b[q])]
    size = sorted(len(flat(a[q])) for q in asked); print(f"answers: {len(asked)}, different {len(bad)}; values in an answer: least {size[0]}, middle {size[len(size) // 2]}, most {size[-1]}; errors {sum('error' in a[q] for q in asked)}/{sum('error' in b[q] for q in asked)}")
    for q in bad[:25]: print("==", q); differ(a[q], b[q], 5)


def server():
    ws = workspace("ws"); keep = {}
    for turn in (1, 2):
        for ref in REFS if turn == 1 else REFS[::-1]:
            if not exe(ref): continue
            try:
                with Server(ref, ws, WORK / f"c-{ref}-{turn}", f"{ref}-{turn}.err") as s:
                    at = s.ready(); used = cpu(s.p); line = [f"{ref} run {turn}: ready {at}, cpu {used:.0f}"]; time.sleep(3)
                    for name, sym in (("ref1", S1), ("ref2", S1), ("ref3", S2), ("ref4", S2)):
                        t = time.perf_counter(); r = s.tool("references", symbol=sym); line.append(f"{name} {time.perf_counter() - t:.1f}"); keep[(ref, name)] = r
                    for q in QUERIES: keep[(ref, q)] = s.tool("graph", action="resolve", query=q, top=50)
                print(", ".join(line), "exit", s.code, flush=True)
            except Exception as e: print(f"{ref} run {turn}: FAILED {str(e)[:1500]}", flush=True)
    for ref in REFS[1:]:
        for name in ("ref1", "ref3", *QUERIES):
            a, b = keep.get((REFS[0], name)), keep.get((ref, name))
            print(f"== {name}: {REFS[0]} -> {ref}", "the same" if equal(a, b) else "DIFFERENT"); equal(a, b) or differ(a, b)
    if len(REFS) > 2:
        for name in ("ref1", "ref3", *QUERIES):
            a, b = keep.get((REFS[1], name)), keep.get((REFS[2], name)); print(f"== {name}: {REFS[1]} -> {REFS[2]}", "the same" if equal(a, b) else "DIFFERENT"); equal(a, b) or differ(a, b)


def upgrade():
    ws = workspace("ws"); old, new = REFS[0], REFS[1]; mod = max((ws / "src/cf/CommonModules").glob("*/Ext/Module.bsl"), key=lambda p: p.stat().st_size); name = mod.parts[-3]; word = "НовыйМетодПроверки"
    print("edited module", name, mod.stat().st_size)

    def look(s):
        return {"module": s.tool("graph", action="resolve", query=name, top=50), "method": s.tool("graph", action="resolve", query=word, top=50), "search": s.tool("search", action="search_code", query=word), "tree": s.tool("metadata", action="tree")}

    def seen(r): return {k: str(v).count(word) for k, v in r.items() if k in ("method", "search")}

    def shown(s):
        g = (s.tool("graph", action="resolve", query=word, top=50).get("result") or {}).get("candidates") or []
        return bool(g), str(s.tool("search", action="search_code", query=word)).count(word) > 1

    def edit(s):
        b = mod.read_bytes()
        for step, data, want in (("edit", b + f"\r\nФункция {word}() Экспорт\r\n\tВозврат 1;\r\nКонецФункции\r\n".encode(), True), ("undo", b, False)):
            mod.write_bytes(data); t = time.perf_counter(); at = {}
            while time.perf_counter() - t < 180 and len(at) < 2:
                for n, v in zip(("graph", "search"), shown(s)):
                    if v == want: at.setdefault(n, round(time.perf_counter() - t, 1))
                    else: at.pop(n, None)
                time.sleep(0.3)
            print(f"   {step} seen after", at or "NOT SEEN in 180 s", "" if len(at) == 2 else "INCOMPLETE", flush=True); s.ready()

    def go(ref, cache, tag, act=None):
        try:
            with Server(ref, ws, WORK / cache, f"{tag}.err") as s:
                at = s.ready(); r = look(s); print(f"{tag}: ready {at}, {seen(r)}", flush=True)
                if act: act(s)
            errors = [x[:300] for x in s.log.read_text("utf-8", "replace").splitlines() if " ERROR " in x or "panicked" in x]; print("   exit", s.code, "errors in the log", len(errors), errors[:3], flush=True); return r
        except Exception as e: print(f"{tag}: FAILED {str(e)[:1500]}", flush=True); return None

    fresh = go(new, "c-new", "candidate-fresh", edit); go(old, "c-old", "base-fresh", edit); up = go(new, "c-old", "candidate-on-base-cache", edit); again = go(new, "c-old", "candidate-again")
    for tag, r in (("after the upgrade", up), ("second start", again)):
        for k in fresh or {}:
            if r: print(f"== {tag}, {k}:", "the same" if equal(fresh[k], r[k]) else "DIFFERENT"); equal(fresh[k], r[k]) or differ(fresh[k], r[k])
    try:
        with Server(new, ws, WORK / "c-old", "two-a.err") as a, Server(new, ws, WORK / "c-old", "two-b.err") as b: print("two sessions: ready", a.ready(), b.ready(), seen(look(a)), seen(look(b)))
        print("   exit", a.code, b.code)
    except Exception as e: print("two sessions: FAILED", str(e)[:1500])
    go(old, "c-old", "base-on-candidate-cache")


{"findings": findings, "server": server, "refs": refs, "upgrade": upgrade}[MODE]()
