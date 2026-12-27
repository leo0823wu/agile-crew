"""同一條規則別處還有沒改到的（L-001）：看這次的改動「改掉了什麼寫法」，在 repo 裡找還留著同樣寫法、這次沒動到的地方。

起因：只改了列表卡片的折後價，活動內頁同一個價格沒改；只在一個查詢方法加了防護，另一個端點沒擋（各再犯一次）。
「Grep 找一次」寫在流程裡仍漏，改成腳本直接列出來；commit 前 tool_hints 會自動跑一次。

用法：python -X utf8 -I same_rule_check.py [repo] [--staged | --base <ref> | --commit <sha>] [--max N]
  預設：工作區＋暫存區對 HEAD（還沒 commit 的全部改動）
  --staged：只看暫存區（commit 前）；--base <ref>：<ref> 到工作區；--commit <sha>：那一個 commit 本身
輸出兩段：
  ①「整行一樣還在」：被改掉（刪掉或改寫）的那一行，原封不動還出現在別處 → 最可能漏改
  ②「改掉的名稱／字串／數字／中文字還在」：這次從某個檔拿掉的識別字、字串、數字、中文字，別處還有 → 逐一看要不要一起改
每一處都要能說出「改了」或「為什麼不用改」。測試檔、lock 檔、壓縮檔不看。
exit：0 沒找到、1 有找到、2 不是 git repo 或 git 出錯。
"""
import os
import re
import subprocess
import sys
import time

SKIP_FILE = re.compile(r"(^|/)(tests?|__tests__|spec|specs|testdata|fixtures?)/|(Test|Tests|IT|Spec)\.(java|kt|groovy)$|[._-](test|spec)\.[a-z]+$"
                       r"|(^|/)test_[^/]+\.py$|\.(min\.js|min\.css|map|lock|svg|png|jpe?g|gif|ico|pdf|zip|jar|war|class)$|(^|/)package-lock\.json$"
                       # 第三方套件：不是這個專案寫的，名稱碰巧一樣（例：database 命中 font-awesome.css）
                       # vendor／third_party 只認專案最上層或前端資料夾底下的（Java 套件 com/acme/vendor/ 是自己的程式）
                       r"|(^|/)(node_modules|bower_components|webjars)/|^(vendor|third[_-]?party)/"
                       r"|(^|/)(static|public|assets|webapp|www|resources|web)/(.+/)?(vendor|third[_-]?party)/|(^|/)(jquery|bootstrap|font-?awesome)[^/]*\.(js|css)$",
                       re.I)


class NothingToCheck(Exception):
    """這次沒有文字改動（沒暫存、commit 只動二進位檔…）：不是「檢查過、沒問題」。"""
TRIVIAL = re.compile(r"^[\s{}()\[\];,.<>/=*+\-|&!?:'\"`]*$")
COMMENT = re.compile(r"^\s*(//|#|\*|/\*|<!--|--\s|;)")
IMPORTISH = re.compile(r"^\s*(import|package|using|#include|from\s+\S+\s+import|require\(|<%@|@import)\b")
IDENT = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{4,}\b")
NUMBER = re.compile(r"(?<![\w.])\d+\.\d+(?![\w.])|(?<![\w.])\d{3,}(?![\w.])")
STRING = re.compile(r"\"([^\"\n\\]{3,80})\"|'([^'\n\\]{3,80})'")
CJK = re.compile(r"[一-鿿㐀-䶿]{3,}")
STOP = set("""return public private protected static final class function const string String Integer Boolean Object import
value length true false null None self this print println extends implements interface package throws throw catch finally
switch default break continue while double float boolean append equals toString length isEmpty size result response request
model param params value values index count total first after before update delete insert select where from order group limit
items item lists table column name names title label style class_name console error errors async await export module require
width height color display margin padding border solid block inline hidden center right bottom static assert expect""".split())
SPECIFIC = re.compile(r"[a-z][A-Z]|[A-Za-z]_[A-Za-z]")
MAX_HITS_PER_TOKEN = 15
MAX_SAME_LINE = 5    # 被改掉的那一行，別處超過 5 處都有 → 當成樣板略過
MAX_TOKENS = 60      # 一次刪掉整段功能時名稱很多，挑最長（最特定）的前 60 個


def git(repo, *args, timeout=20):
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True, timeout=timeout)
    if p.returncode not in (0, 1):
        err = p.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError((err[0] if err else f"git {args[0]} 失敗")[:200])
    return p.stdout.decode("utf-8", "replace")


def parse_diff(text):
    """回傳 {檔名: {"del": [(舊行號, 內容)], "add": [(新行號, 內容)]}}；刪掉的檔、二進位檔不算。"""
    files, cur, old_no, new_no = {}, None, 0, 0
    for line in text.splitlines():
        if line.startswith("diff --git"):
            cur = None
        elif line.startswith("+++ "):
            path = line[4:].strip()
            cur = None if path == "/dev/null" else re.sub(r"^b/", "", path)
            if cur is not None:
                files.setdefault(cur, {"del": [], "add": []})
        elif line.startswith("--- "):
            continue
        elif line.startswith("@@"):
            m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            if m:
                old_no, new_no = int(m.group(1)), int(m.group(2))
        elif cur is None:
            continue
        elif line.startswith("-"):
            files[cur]["del"].append((old_no, line[1:]))
            old_no += 1
        elif line.startswith("+"):
            files[cur]["add"].append((new_no, line[1:]))
            new_no += 1
        elif line.startswith(" "):
            old_no += 1
            new_no += 1
    return {f: v for f, v in files.items() if not SKIP_FILE.search(f)}


def norm(s):
    return re.sub(r"\s+", " ", s.strip())


def tokens(lines):
    out = set()
    for s in lines:
        if COMMENT.match(s) or IMPORTISH.match(s):
            continue
        for m in STRING.finditer(s):
            t = (m.group(1) or m.group(2)).strip()
            if len(t) >= 3 and not TRIVIAL.match(t):
                out.add(("s", t))
        bare = STRING.sub(" ", s)
        # 只留夠特定的名稱（駝峰、底線、8 個字以上）：status、close 這種到處都有，列出來沒意義又拖慢 git grep
        out.update(("w", t) for t in IDENT.findall(bare)
                   if t not in STOP and t.lower() not in STOP and (SPECIFIC.search(t) or len(t) >= 8))
        out.update(("w", t) for t in NUMBER.findall(bare))
        out.update(("s", t) for t in CJK.findall(s))
    return out


def grep(repo, mode, ref, patterns, deadline=None):
    """一次 git grep 查多個字串（-F，不用 -w：多字串加 -w 很慢，字界由呼叫端判斷），回傳 [(檔, 行號, 內容)]。"""
    if not patterns:
        return []
    args = ["grep", "-n", "-I", "-F", "--no-color"]
    if mode == "staged":
        args.append("--cached")
    for p in patterns:
        args += ["-e", p]
    if mode == "commit":
        args.append(ref)
    left = (deadline - time.monotonic()) if deadline else 60
    if left <= 0:
        raise TimeoutError("超過時間")
    out = []
    for line in git(repo, *args, timeout=left).splitlines():
        if mode == "commit" and line.startswith(ref + ":"):
            line = line[len(ref) + 1:]
        m = re.match(r"^(.*?):(\d+):(.*)$", line)
        if m and not SKIP_FILE.search(m.group(1)):
            out.append((m.group(1), int(m.group(2)), m.group(3)))
    return out


def check(repo, mode="worktree", ref=None, deadline=None):
    """回傳 (整行一樣還在 [(檔:行, 內容, 來源檔)], 名稱還在 [(token, 來源檔, [檔:行…])], 太常見略過 [token])。"""
    if mode == "staged":
        diff = git(repo, "diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "-M")
    elif mode == "commit":
        diff = git(repo, "show", ref, "-U0", "--no-color", "--no-ext-diff", "-M", "--format=")
    else:
        diff = git(repo, "diff", ref or "HEAD", "-U0", "--no-color", "--no-ext-diff", "-M")
    files = parse_diff(diff)
    if not any(v["del"] for v in files.values()):
        raise NothingToCheck({"staged": "暫存區沒有可比對的文字改動（還沒 git add？）", "commit": f"{ref} 沒有可比對的文字改動"}.get(mode, "工作區沒有可比對的文字改動"))
    touched = {(f, n) for f, v in files.items() for n, _ in v["add"]}
    added_all = {norm(s) for v in files.values() for _, s in v["add"]}

    # ① 整行一樣還在
    lines = {}
    for f, v in files.items():
        for _, s in v["del"]:
            t = norm(s)
            if (len(t) < 12 or TRIVIAL.match(t) or COMMENT.match(t) or IMPORTISH.match(t) or t in added_all
                    or len(re.findall(r"[A-Za-z0-9一-鿿]", t)) < 6):
                continue
            lines.setdefault(s.strip(), f)
    same, per = [], {}
    pats = list(lines)[:300]
    for hf, hn, content in grep(repo, mode, ref, pats, deadline):
        if (hf, hn) in touched:
            continue
        for p in pats:
            if p in content:
                per.setdefault(p, []).append((f"{hf}:{hn}", content.strip(), lines[p]))
                break
    common_lines = []
    for p, hits in per.items():
        # 同一行到處都有（<dependency>、return "admin/toPath";）是樣板，不是「同一條規則漏改一處」
        if len(hits) > MAX_SAME_LINE:
            common_lines.append(f"整行「{p[:30]}」（{len(hits)} 處）")
        else:
            same += hits
    if deadline and time.monotonic() > deadline:
        raise TimeoutError("整行比對就超過時間")

    # ② 改掉的名稱／字串／數字／中文字還在
    src = {}
    for f, v in files.items():
        gone = tokens(s for _, s in v["del"]) - tokens(s for _, s in v["add"])
        for tok in gone:
            src.setdefault(tok, f)
    left, common = [], []
    for word in (True, False):
        toks = sorted((t for k, t in src if (k == "w") == word), key=lambda t: (-len(t), t))[:MAX_TOKENS]
        hits = {}
        for hf, hn, content in grep(repo, mode, ref, toks, deadline):
            if (hf, hn) in touched:
                continue
            for t in toks:
                if (re.search(r"(?<![\w])" + re.escape(t) + r"(?![\w])", content) if word else t in content):
                    hits.setdefault(t, []).append(f"{hf}:{hn}")
        for t, locs in hits.items():
            if len(locs) > MAX_HITS_PER_TOKEN:
                common.append(f"{t}（{len(locs)} 處）")
            else:
                left.append((t, src[("w" if word else "s", t)], locs))
        if deadline and time.monotonic() > deadline:
            raise TimeoutError("名稱比對超過時間")
    left.sort(key=lambda x: (len(x[2]), x[0]))
    return same, left, common_lines + sorted(common)


def report(same, left, common, limit=20):
    out = []
    if same:
        out.append("① 被改掉的那一行，別處原封不動還在（最可能漏改）：")
        out += [f"   {loc}　{c[:100]}（這次改了 {src} 的同一行）" for loc, c, src in same[:limit]]
        if len(same) > limit:
            out.append(f"   …另外 {len(same) - limit} 處")
    if left:
        out.append("② 這次從某個檔拿掉的名稱／字串／數字／中文字，別處還有：")
        for t, src, locs in left[:limit]:
            more = f" 等 {len(locs)} 處" if len(locs) > 4 else ""
            out.append(f"   `{t[:40]}`（改自 {src}）→ {'、'.join(locs[:4])}{more}")
        if len(left) > limit:
            out.append(f"   …另外 {len(left) - limit} 個")
    if common:
        out.append("（出現太多處、略過不列：" + "、".join(common[:10]) + (" …" if len(common) > 10 else "") + "）")
    return "\n".join(out)


def main(argv):
    repo, mode, ref, limit = ".", "worktree", None, 20
    it = iter(argv)
    for a in it:
        if a == "--staged":
            mode = "staged"
        elif a == "--base":
            mode, ref = "worktree", next(it)
        elif a == "--commit":
            mode, ref = "commit", next(it)
        elif a == "--max":
            limit = int(next(it))
        else:
            repo = a
    try:
        same, left, common = check(repo, mode, ref)
    except NothingToCheck as e:
        print(f"同一條規則檢查（L-001）：{e}（只新增檔、只改測試檔或第三方套件、整檔刪除都不比對）")
        return 0
    except Exception as e:
        print(f"沒辦法檢查：{e}")
        return 2
    if not same and not left:
        print("同一條規則檢查（L-001）：沒找到這次改掉的寫法還留在別處" + ("（" + "、".join(common[:5]) + " 太常見略過）" if common else ""))
        return 0
    print("同一條規則檢查（L-001）：這次改掉的寫法，下面這些地方還有。每一處說明「一起改了」或「為什麼不用改」：")
    print(report(same, left, common, limit))
    return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
