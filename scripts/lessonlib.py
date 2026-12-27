"""踩坑表的共用讀取：規則層（lessons-workflow.md、lessons-tech.md）＋細節檔（lesson-details.md）＋本地（lessons-local.md）。

兩層：規則層一列四欄 `| 編號 | 規則 | 機制 | 再犯 |`，平常只讀這一層；發生經過、使用者的反應、完整做法
在細節檔的 `### L-xxx` 那一段，要查才讀（`lesson_id.py show L-xxx`）。
本地檔維持五欄 `| 編號 | 發生過的事 | 使用者的反應 | 以後的做法 | 再犯 |`。
規則層還有五欄的舊列（別的裝置、還開著的工作階段照舊寫法加的）也讀得到，`check_layers()` 會列出來要人拆。

lesson_id.py、team_metrics.py、verify_changes.py、check_shareable.py、hooks/session_brief.py、hooks/tool_hints.py 共用，
欄位怎麼切只寫在這裡（以前每支各寫一份，有一支切錯、別支不知道）。
"""
import os
import re

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REF = os.path.join(SKILL, "references")
LOCAL = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(os.path.expanduser("~"), ".claude", "agile-crew-local")

RULE_FILES = ("lessons-workflow.md", "lessons-tech.md")
DETAIL_FILE = "lesson-details.md"
LOCAL_FILE = "lessons-local.md"
MECHANIZED = "已機制化"          # 規則層最後一段：hook 會直接擋下的，平常不用讀

ROW = re.compile(r"^\|\s*([LP]-\d{3,})\s*\|")
LOOSE = re.compile(r"^（([LP]-\d{3,})）")      # 寫成段落、不在表格裡的：程式看不到，曾經有四條這樣寫
HEAD = re.compile(r"^### ([LP]-\d{3,})\b")
MECH_WORD = re.compile(r"機制|hook|Test|測試|腳本")    # 五欄舊格式：從「以後的做法」的字判斷是不是機制
RULE_MAX = 240                                       # 規則一句的字數上限（動作很多的也放得下；再長就是把經過寫進來了）


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def cells(line):
    """表格一列 → 欄位。跳脫的 \\| 是格子裡的字（例：指令裡的管線），不是分隔（L-014、L-080 曾因此被誤報）。"""
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def rule_paths():
    return [os.path.join(REF, n) for n in RULE_FILES]


def detail_path():
    return os.path.join(REF, DETAIL_FILE)


def local_path():
    return os.path.join(LOCAL, LOCAL_FILE)


def count(cell):
    """再犯欄 → 次數（「2」「1→機制」「1（2026-…）」都讀得到開頭的數字；空白算 0）。"""
    m = re.match(r"\d+", cell)
    return int(m.group(0)) if m else 0


def parse_row(line):
    """一列 → {id, what, how, mech, rep, cols}；不是踩坑列回傳 None。

    四欄（規則層）：what、how 都是規則那一句，mech 是機制欄（「—」算空的）。
    五欄（本地、舊格式）：what＝發生過的事、how＝以後的做法，mech＝做法裡有提到機制就整段、沒有就空的。"""
    if not ROW.match(line):
        return None
    c = cells(line)
    if len(c) == 4:
        mech = "" if c[2] in ("", "—", "-", "無") else c[2]
        return {"id": c[0], "what": c[1], "how": c[1], "mech": mech, "rep": count(c[3]), "cols": 4}
    if len(c) >= 5:
        return {"id": c[0], "what": c[1], "how": c[3], "mech": c[3] if MECH_WORD.search(c[3]) else "", "rep": count(c[-1]), "cols": len(c)}
    return {"id": c[0], "what": c[1] if len(c) > 1 else "", "how": "", "mech": "", "rep": 0, "cols": len(c)}


def rows(local=True):
    """全部的踩坑列：規則層兩份＋本地〈只適用本地的經驗〉（〈本地細節〉是同編號的補充，不算一條）。"""
    out = []
    for path in rule_paths() + ([local_path()] if local else []):
        if not os.path.exists(path):
            continue
        sec, skip = "", False
        for no, line in enumerate(read(path).splitlines(), 1):
            if line.startswith("## "):
                title = line[3:].strip()
                sec, skip = (title.split() or [""])[0], title.startswith("本地細節")
                continue
            r = None if skip else parse_row(line)
            if r:
                r.update(file=os.path.basename(path), sec=sec, line=no)
                out.append(r)
    return out


def is_mechanized(r):
    """這一條是不是已經有機制（測試、腳本、hook、清單）；標 ⏳ 的是還沒做完。"""
    return bool(r["mech"]) and "⏳" not in r["mech"] and not (r["cols"] >= 5 and "⏳" in r["how"])


def details():
    """細節檔 → {編號: 那一段的原文}（不含標題行）。"""
    path = detail_path()
    if not os.path.exists(path):
        return {}
    out, cur = {}, None
    for line in read(path).splitlines():
        m = HEAD.match(line)
        if m:
            cur = m.group(1)
            out.setdefault(cur, [])
        elif line.startswith("## "):
            cur = None
        elif cur:
            out[cur].append(line)
    return {k: "\n".join(v).strip() for k, v in out.items()}


def row_problem(line):
    """規則層的一列寫得對不對；對就回傳空字串。寫的當下（hook）與事後（check_layers）用同一個判斷。"""
    m = LOOSE.match(line)
    if m:
        return f"{m.group(1)} 寫成段落，程式讀不到：改成表格列 `| {m.group(1)} | 規則 | 機制 | 再犯 |`"
    r = parse_row(line)
    if not r:
        return ""
    c = cells(line)
    if r["cols"] != 4:
        return (f"{r['id']} 有 {r['cols']} 欄，規則層要四欄 `| 編號 | 規則 | 機制 | 再犯 |`"
                f"（發生經過、反應、完整做法寫進 {DETAIL_FILE} 的 `### {r['id']}`；格子裡的管線寫成 `\\|`）")
    if not c[1]:
        return f"{r['id']} 的規則是空的"
    if len(c[1]) > RULE_MAX:
        return f"{r['id']} 的規則 {len(c[1])} 字，超過 {RULE_MAX}：只留什麼情況、要做什麼，經過搬到 {DETAIL_FILE}"
    if not re.fullmatch(r"\d+", c[3]):
        return f"{r['id']} 的再犯欄要是數字（現在是「{c[3]}」），說明寫進 {DETAIL_FILE}"
    return ""


def check_layers():
    """兩層對不對得起來 → 問題清單。"""
    problems, seen = [], {}
    for path in rule_paths():
        if not os.path.exists(path):
            continue
        name = os.path.basename(path)
        for no, line in enumerate(read(path).splitlines(), 1):
            p = row_problem(line)
            if p:
                problems.append(f"{name}:{no}  {p}")
            m = ROW.match(line)
            if m:
                seen[m.group(1)] = f"{name}:{no}"
    path = detail_path()
    if not os.path.exists(path):
        return problems + ([f"沒有細節檔 {DETAIL_FILE}"] if seen else [])
    heads = [m.group(1) for m in map(HEAD.match, read(path).splitlines()) if m]
    body = details()
    for lid in sorted({h for h in heads if heads.count(h) > 1}):
        problems.append(f"{DETAIL_FILE}  {lid} 有兩段，合成一段")
    for lid, where in seen.items():
        if not body.get(lid):
            problems.append(f"{where}  {lid} 在 {DETAIL_FILE} 沒有細節（加 `### {lid}`）")
    for lid in heads:
        if lid not in seen:
            problems.append(f"{DETAIL_FILE}  {lid} 沒有對應的規則列，平常沒有人看得到")
    return problems
