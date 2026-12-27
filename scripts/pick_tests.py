"""照這次改到的檔，挑出要重跑的測試（修正後只重跑受影響的，不整組重跑），並列出「沒有測試會碰到」的改動。

由來：一次驗收裡，改兩句文案就把整組畫面測試再跑一輪，三輪抓到 0 個問題；真正的問題出在沒有測試碰到的地方。
所以這支同時做兩件事：①少跑沒關係的 ②把沒有測試的改動列出來，交給獨立驗收優先看。

用法：python -X utf8 -I pick_tests.py [repo] [--base <ref> | --commit <sha> | --files a b …] [--list]
  預設：還沒 commit 的改動；--base <ref>：<ref> 到目前工作區（例：上一輪驗收的 commit）；--list：連為什麼挑中一起列
怎麼挑（任一項對上就要跑）：
  - 測試檔自己有改；測試直接或間接 import 改到的檔（JS／TS 含 tsconfig 別名、Python、Java）
  - 流程測試打開的網址，會用到改到的檔（Next.js 的 app/、pages/；Java、Python 的路由字串）
  - 改到 SQL 時：函式、資料表（含直接改資料的表）的名稱出現在測試裡，或出現在程式裡、再從那支程式往外找
  - 測試裡寫著改到的檔的路徑（用讀檔方式檢查原始碼的測試）
  - 刪掉、改名的檔：還在 import 舊路徑的測試也要跑
什麼算「沒有測試碰到」（寧可多列）：
  - 會跑到它的測試都把它換成假的（vi.mock／jest.mock）；SQL 只有單元測試提到名稱，沒有真的連資料庫
  - 圖片、樣式：測試會跑到那一頁，但看不出畫面對不對
全部重跑的情況：改到套件清單、編譯或測試設定、全站都會經過的檔（middleware、最外層 layout）、測試共用的起始檔。
限制：靠字串組出來的 import、設定檔驅動的呼叫看不到。所以只用在「修正後的複驗」；要上線的最後一版，單元測試照樣整套跑一次。
exit：0 有挑出來（或沒有測試要跑）；2 不是 git repo、參數錯、--files 的檔不存在，或認不出任何測試檔（不能當成「不用跑」）。
"""
import argparse
import json
import os
import posixpath
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")
JS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte")
CODE = JS + (".py", ".java", ".kt")
TEST = re.compile(r"(^|/)(tests?|__tests__|e2e|cypress|specs?)/.*\.(test|spec|cy)\.[a-z]+$|\.(test|spec|cy)\.[a-z]+$"
                  r"|(^|/)test_[^/]+\.py$|_test\.py$|(Test|Tests|IT)\.(java|kt)$")
E2E = re.compile(r"(^|/)(e2e|cypress|playwright)/|\.cy\.[a-z]+$")
INTEGRATION = re.compile(r"integration|IT\.(java|kt)$", re.I)
# 改到這些就全部重跑：影響範圍沒辦法從 import 看出來
GLOBAL = re.compile(r"(^|/)(package(-lock)?\.json|pnpm-lock\.yaml|[^/]+\.lock|tsconfig[^/]*\.json|pom\.xml|build\.gradle(\.kts)?|requirements[^/]*\.txt|pyproject\.toml|"
                    r"(next|vite|vitest|jest|playwright|babel|webpack|tailwind|postcss)\.config\.[a-z]+|conftest\.py|middleware\.[jt]s|\.env[^/]*|application[^/]*\.(ya?ml|properties))$"
                    r"|^(src/)?app/layout\.[jt]sx?$|(^|/)tests?/(setup|global-setup|global-teardown)\.[jt]s$")
DOC = re.compile(r"\.(mdx?|txt|pdf|docx?|xlsx?|pptx?)$", re.I)
SITE = re.compile(r"(^|/)(public|static|app|pages|src|content|resources|templates|webapp)/")      # 放在這些底下的，使用者看得到
ASSET = re.compile(r"\.(png|jpe?g|gif|svg|ico|webp|avif|woff2?|ttf|otf|mp4|css|s[ac]ss|less)$", re.I)
JS_IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(\s*|\brequire\s*\(\s*|\bimport\s+|\bnew\s+URL\s*\(\s*|\bmock\s*\(\s*)['"]([^'"\n]+)['"]""")
PY_IMPORT = re.compile(r"^\s*(?:from\s+([.\w]+)\s+import\s+\(?([\w ,*]+)|import\s+([\w., ]+))", re.M)
SQL_NAME = re.compile(r"(?:create\s+(?:or\s+replace\s+)?(?:materialized\s+)?|alter\s+|drop\s+)(?:function|procedure|table|view|type)\s+(?:if\s+(?:not\s+)?exists\s+)?"
                      r"[\"`]?(?:(\w+)[\"`]?\.[\"`]?)?(\w+)|\bon\s+(?:public\.)?(\w+)\s+for\s+(?:select|insert|update|delete|all)", re.I)
SQL_DATA = re.compile(r"\b(?:insert\s+into|update|delete\s+from|truncate(?:\s+table)?)\s+(?:only\s+)?(?:[\"`]?\w+[\"`]?\.)?[\"`]?(\w+)[\"`]?(?=\s*(?:\(|\bset\b|\bwhere\b|\busing\b|\bas\b|\bselect\b|\bvalues\b|\bdefault\b|;|\w+\s+set\b))", re.I)
SQL_BODY = re.compile(r"\bas\s+(\$\w*\$).*?\1", re.I | re.S)          # 函式內容：裡面的 insert 不是這次改的資料
MOCK = re.compile(r"""\b(?:vi|jest)\.(?:do)?[mM]ock\s*\(\s*(?:import\s*\(\s*)?['"]([^'"\n]+)['"]""")
ACTUAL = re.compile(r"""\b(?:importActual|requireActual)\s*(?:<[^()]*>)?\s*\(\s*['"]([^'"\n]+)['"]""")
# 真的會打開網址或打 API 的測試才比對網址；單元測試裡只是寫到 '/students' 這個字不算
OPENS_URL = re.compile(r"@playwright/test|\bcy\.visit|supertest|MockMvc|TestRestTemplate|WebTestClient|TestClient|requests\.(?:get|post)|test_client\(|selenium|puppeteer|\bfetch\(")
ROUTE_STR = re.compile(r"""@(?:Request|Get|Post|Put|Delete|Patch)Mapping\s*\(\s*(?:value\s*=\s*)?\{?\s*"([^"]+)"|@\w+\.(?:route|get|post|put|delete|patch)\(\s*['"]([^'"]+)['"]""")


def git(repo, *a):
    r = subprocess.run(["git", "-C", repo, "-c", "core.quotepath=off", *a], capture_output=True)
    if r.returncode != 0:
        raise SystemExit2(r.stderr.decode("utf-8", "replace").strip()[:300])
    return r.stdout.decode("utf-8", "replace")


class SystemExit2(Exception):
    pass


def is_doc(f):
    """純文件，沒有測試是正常的。只認最外層的 docs/：網站自己也可能有一頁叫 docs。"""
    if f.endswith(CODE) or f.endswith(".sql"):
        return False
    return bool(re.match(r"(docs?|\.github)/", f)) or bool(DOC.search(f)) and not SITE.search(f)


def changed(repo, o, start="."):
    """repo 是最外層；start 是使用者給的位置（--files 可以相對於它）。改名一律拆成「刪舊的＋加新的」，舊路徑才不會不見。"""
    if o.files:
        known = set(git(repo, "ls-files", "--cached", "--others").splitlines()) | set(git(repo, "ls-tree", "-r", "--name-only", "HEAD").splitlines())
        out = []
        for f in o.files:
            f = f.replace("\\", "/")
            near = os.path.relpath(os.path.realpath(os.path.join(start, f)), os.path.realpath(repo)).replace("\\", "/")
            hit = next((c for c in (posixpath.normpath(f), near) if c in known), None)
            if not hit:
                raise SystemExit2(f"--files 找不到 {f}（要給檔案，相對於 repo 最外層）")
            out.append(hit)
        return out
    if o.commit:
        out = git(repo, "diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", "-m", "--root", o.commit).splitlines()
    else:
        out = git(repo, "diff", "--name-only", "--no-renames", o.base or "HEAD").splitlines() + git(repo, "ls-files", "--others", "--exclude-standard").splitlines()
    return sorted(set(out) - {""})


def aliases(repo, files):
    """tsconfig／jsconfig 的 paths：[(前綴, 目標資料夾)]。"""
    out = []
    for f in files:
        if re.search(r"(^|/)[jt]sconfig\.json$", f):
            try:
                raw = open(os.path.join(repo, f), encoding="utf-8").read()
                conf = json.loads(re.sub(r"(?m)^\s*//.*$|,(?=\s*[}\]])", "", raw)).get("compilerOptions") or {}
            except (OSError, ValueError):
                continue
            base = posixpath.normpath(posixpath.join(posixpath.dirname(f), conf.get("baseUrl") or "."))
            for k, v in (conf.get("paths") or {}).items():
                for target in v:
                    out.append((k.rstrip("*"), posixpath.normpath(posixpath.join(base, target.rstrip("*") or ".")), k.endswith("*")))
    return out


class Graph:
    def __init__(self, repo, files=()):
        self.repo = repo
        # 刪掉的檔也放進來：還在 import 它的測試一定會紅，要挑得到
        self.gone = {f for f in files if not os.path.exists(os.path.join(repo, f))}
        self.files = sorted({f for f in git(repo, "ls-files", "--cached", "--others", "--exclude-standard").splitlines() if f} | self.gone)
        self.set = set(self.files)
        self.alias = aliases(repo, self.files)
        self.text, self.users, self.uses, self.seen = {}, {}, {}, {}
        java = {}
        for f in self.files:
            if f.endswith(CODE) and "node_modules/" not in f:
                if f.endswith((".java", ".kt")):
                    java.setdefault(posixpath.basename(f).rsplit(".", 1)[0], []).append(f)
                try:
                    self.text[f] = open(os.path.join(repo, f), encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
        for f, t in self.text.items():
            for dep in self.deps(f, t, java):
                if dep != f:
                    self.users.setdefault(dep, set()).add(f)
                    self.uses.setdefault(f, set()).add(dep)

    def find_js(self, base):
        """→ 對到的檔：現在有的第一個，加上剛刪掉、原本會對到的。"""
        base = posixpath.normpath(base)
        names = [base] + [base + e for e in JS] + [posixpath.join(base, "index" + e) for e in JS]
        if base.endswith((".js", ".mjs", ".jsx")):              # import './x.js' 實際是 x.ts
            names += [base.rsplit(".", 1)[0] + e for e in JS]
        hits = [c for c in names if c in self.set]
        return [c for c in hits if c not in self.gone][:1] + [c for c in hits if c in self.gone]

    def js_spec(self, f, spec):
        """import 的字串 → 檔。"""
        spec = spec.split("?")[0]
        if spec.startswith("."):
            return self.find_js(posixpath.join(posixpath.dirname(f), spec))
        for pre, target, wild in self.alias:
            if spec.startswith(pre) if wild else spec == pre:
                hits = self.find_js(posixpath.join(target, spec[len(pre):]))
                if hits:
                    return hits
        return []

    def runs(self, t):
        """測試真的會跑到的檔：從它的 import 往下找，被它換成假的就不進去。"""
        if t not in self.seen:
            text, fake = self.text.get(t, ""), set()
            if t.endswith(JS):
                marks = list(MOCK.finditer(text))
                real = set(ACTUAL.findall(text))
                for i, m in enumerate(marks):
                    body = text[m.end():marks[i + 1].start() if i + 1 < len(marks) else m.end() + 600]
                    if m.group(1) not in real and not re.search(r"importOriginal|spy:\s*true", body):      # 只換掉一部分的，算有跑到
                        fake.update(self.js_spec(t, m.group(1)))
            got, todo = {t}, [t]
            while todo:
                for d in self.uses.get(todo.pop(), ()):
                    if d not in got and d not in fake:
                        got.add(d)
                        todo.append(d)
            self.seen[t] = got
        return self.seen[t]

    def deps(self, f, t, java):
        if f.endswith(JS):
            for spec in JS_IMPORT.findall(t):
                yield from self.js_spec(f, spec)
        elif f.endswith(".py"):
            for frm, names, imp in PY_IMPORT.findall(t):
                mods = [frm + ("." if frm.strip(".") else "") + n.strip().split(" ")[0] for n in names.split(",")] + [frm] if frm else [m.strip().split(" ")[0] for m in imp.split(",")]
                for m in mods:
                    dots = len(m) - len(m.lstrip("."))
                    rel = m.lstrip(".").replace(".", "/")
                    here = posixpath.dirname(f)
                    for _ in range(dots - 1):
                        here = posixpath.dirname(here)
                    for root in ([here] if dots else [here, "", "src"]):
                        for c in (posixpath.join(root, rel + ".py"), posixpath.join(root, rel, "__init__.py")):
                            if c in self.set:
                                yield c
        else:
            pkg = posixpath.dirname(f)
            for w in set(re.findall(r"\b[A-Z]\w+\b", t)) & java.keys():
                for g in java[w]:
                    dotted = posixpath.dirname(g).split("/java/")[-1].split("/kotlin/")[-1].replace("/", ".")
                    if posixpath.dirname(g).split("/java/")[-1] == pkg.split("/java/")[-1] or f"{dotted}.{w}" in t or f"{dotted}.*" in t:
                        yield g

    def reach(self, starts):
        """→ {檔: 是誰帶進來的}：從改到的檔往「用到它的檔」一路找。"""
        via, todo = {s: None for s in starts}, list(starts)
        while todo:
            f = todo.pop()
            for u in self.users.get(f, ()):
                if u not in via:
                    via[u] = f
                    todo.append(u)
        return via


def next_route(f):
    """app/(群組)/students/[id]/page.tsx → 網址樣式；layout、loading 影響底下每一頁。不是頁面回 None。"""
    m = re.search(r"(?:^|/)app/(.*?)([^/]+)\.[jt]sx?$", f)
    if m and m.group(2) in ("page", "route", "layout", "loading", "template", "error", "not-found"):
        parts, under = m.group(1), m.group(2) not in ("page", "route")
    else:
        m = re.search(r"(?:^|/)pages/(.*?)(\w[\w\[\].-]*)\.[jt]sx?$", f)
        if not m or m.group(2).startswith("_"):
            return None
        parts, under = m.group(1) + ("" if m.group(2) == "index" else m.group(2) + "/"), False
    rx = ""
    for p in parts.strip("/").split("/"):
        if not p or re.fullmatch(r"\(.*\)|@.*", p):
            continue
        rx += "/" + (r".+" if p.startswith("[...") or p.startswith("[[") else r"(?:\$\{[^}]*\}|[^/'\"`?#$]+)" if p.startswith("[") else re.escape(p))
    if under:
        return rx + r"(?:/[^'\"`]*)?" if rx else None        # 最外層的 layout 在 GLOBAL
    return rx or "/"


def opens(rx, text):
    return re.search(r"""['"`](?:\$\{[^}]*\}|\.)?""" + rx + r"""/?(?:[?#][^'"`]*)?['"`]""", text) is not None


def sql_names(sql):
    """這支 SQL 動到的函式、資料表，加上直接改資料的表。"""
    names = {b or c for _, b, c in SQL_NAME.findall(sql)}
    return sorted((names | set(SQL_DATA.findall(SQL_BODY.sub(" ", re.sub(r"--[^\n]*", " ", sql))))) - {""})


def hits(g, tests, f, starts):
    """從 starts 往外找 → {測試: (原因, 真的有跑到嗎)}。"""
    via, out = g.reach(starts), {}
    routes = [(p, r) for p, r in ((p, next_route(p)) for p in via) if r]
    for p in via:
        for a, b in ROUTE_STR.findall(g.text.get(p, "")):
            routes.append((p, re.sub(r"\\\{[^}]*\\\}|<[^>]*>", r"[^/]+", re.escape(a or b))))
    for t in tests:
        text = g.text[t]
        if t == f:
            out[t] = ("測試檔有改", True)
        elif f in text or (re.search(r"readFile|open\(", text) and posixpath.basename(f) in text):
            out[t] = (f"讀 {f} 的內容", True)
        elif (E2E.search(t) or OPENS_URL.search(text)) and any(opens(rx, text) for _, rx in routes):
            out[t] = (f"打開的網址用到 {f}", not ASSET.search(f))
        elif t in via:
            hop = via[t]
            real = bool(starts & g.runs(t)) and not ASSET.search(f)
            if f.endswith(".sql") and t.endswith(JS) and level(t) == "單元測試":
                real = False                                 # 單元測試裡的資料庫是假的，SQL 沒有真的跑
            out[t] = (f"用到 {f}" if hop in (None, f) else f"經過 {hop} 用到 {f}", real)
    return out


def pick(repo, files):
    """→ (要跑的 {測試: 原因}, 全部的測試, 全部重跑的原因, 沒有測試真的跑到的改動)。"""
    g = Graph(repo, files)
    tests = sorted(f for f in g.text if TEST.search(f))
    whole = [f for f in files if GLOBAL.search(f)]
    why, bare = {}, []
    for f in files:
        starts = {f}
        m = re.search(r"(?:^|/)(?:public|static)(/.+)$", f)
        if m and not f.endswith(CODE):                       # 公開的素材：畫面用網址引用，不是 import
            starts |= {p for p, t in g.text.items() if m.group(1) in t}
        found, lost = hits(g, tests, f, starts), []
        if f.endswith(".sql") and f not in g.gone:
            # 名稱出現在哪些程式，就從那些程式往外找；一個名稱一個名稱看，才知道哪個沒有測試
            for n in sql_names(open(os.path.join(repo, f), encoding="utf-8", errors="replace").read()):
                rx = re.compile((r"\b" if len(n) >= 5 else r"['\"`.]") + re.escape(n) + r"\b")      # 短的名稱要有引號或點才算，不然到處都是
                # 型別定義檔列著全部的表，從那裡往外找等於全選
                use = {p for p, t in g.text.items() if n in t and rx.search(t) and not re.search(r"(^|/)types/|\.d\.ts$", p)}
                got = hits(g, tests, f, use) if use else {}
                if not any(real for _, real in got.values()):
                    lost.append(n)
                for t, r in got.items():
                    if t not in found or r[1]:
                        found[t] = r
        for t, (r, _) in found.items():
            why.setdefault(t, r)
        if TEST.search(f) or is_doc(f) or GLOBAL.search(f):
            continue
        if not any(real for _, real in found.values()):
            bare.append(f + ("（有測試經過，但它被換成假的、或測試看不出對不對）" if found else ""))
        elif lost:
            bare.append(f"{f}（這幾個名稱沒有：{'、'.join(lost)}）")
    return why, tests, whole, bare


def level(t):
    return "流程測試" if E2E.search(t) else "整合測試" if INTEGRATION.search(t) else "單元測試"


def command(repo, kind, ts):
    if kind == "流程測試" and ts[0].endswith(JS):
        ts = [re.sub(r"([()\[\]{}+$^|?*])", r"\\\1", t) for t in ts]        # playwright 把參數當成比對規則
    if not ts[0].endswith((".java", ".kt")):
        ts = [t if re.fullmatch(r"[\w./@=-]+", t) else f"'{t}'" for t in ts]
    if ts[0].endswith((".java", ".kt")):
        return "mvnw test -Dtest=" + ",".join(posixpath.basename(t).rsplit(".", 1)[0] for t in ts)
    if ts[0].endswith(".py"):
        return "python -m pytest " + " ".join(ts)
    if kind == "流程測試":
        return "npx playwright test " + " ".join(ts)
    try:
        jest = "vitest" not in open(os.path.join(repo, "package.json"), encoding="utf-8").read()
    except OSError:
        jest = False
    return ("npx jest " if jest else "npx vitest run ") + " ".join(ts)


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--base")
    ap.add_argument("--commit")
    ap.add_argument("--files", nargs="+")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    o = ap.parse_args()
    if o.help:
        print(__doc__)
        return 0
    try:
        # 從子資料夾跑也要用最外層：git 有的指令給相對於最外層的路徑、有的給相對於目前資料夾的
        repo = git(o.repo, "rev-parse", "--show-toplevel").strip()
        files = changed(repo, o, o.repo)
        if not files:
            print("沒有改動")
            return 0
        why, tests, whole, bare = pick(repo, files)
    except SystemExit2 as e:
        print(f"git 出錯：{e}")
        return 2
    print(f"改到 {len(files)} 個檔，全部 {len(tests)} 支測試檔")
    if whole:
        print(f"🔴 全部重跑：改到 {'、'.join(whole[:4])}（影響範圍看不出來）")
        why = {t: why.get(t, "全部重跑") for t in tests}
    for kind in ("單元測試", "整合測試", "流程測試"):
        ts = [t for t in tests if t in why and level(t) == kind]
        total = sum(level(t) == kind for t in tests)
        if not total:
            continue
        print(f"\n{kind}：要跑 {len(ts)}／{total} 支" + ("" if ts else "（這次的改動碰不到）"))
        if ts and o.list:
            for t in ts:
                print(f"  {t}　← {why[t]}")
        if ts:
            print("  " + command(repo, kind, ts))
    if bare:
        print(f"\n⚠️ 沒有測試真的跑到的改動（{len(bare)} 個檔）：寫進獨立驗收的簡報，請它優先看")
        for f in bare[:20]:
            print(f"  {f}")
        if len(bare) > 20:
            print(f"  …另有 {len(bare) - 20} 個")
    if not tests:
        print("\n🔴 認不出任何測試檔：沒有測試，或檔名規則不同。不能當成「不用跑」")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
