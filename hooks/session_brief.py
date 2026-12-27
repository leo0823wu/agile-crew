"""SessionStart hook：開工自動帶入上次留下的經驗。

帶這幾件事進對話（都從本地資料夾讀，見 references/shareable.md）：
1. `<本地>/retro-log.md`〈回顧紀錄〉最近 7 天還標 ⏳ 的改進（這個工作目錄對到的專案排前面、看到 30 天；其餘更早的只報筆數）
2. `<本地>/skill-changelog.md` 最近 14 天成效還沒有結論的技能改動（碰到同類問題要填有效／沒效；更早的只報筆數）
3. 踩坑表（技能規則層與 `<本地>/lessons-local.md`，scripts/lessonlib.py 讀）裡再犯 >= 2、還不是機制的列
4. 這個工作目錄對到的專案紀錄裡標 ⏳ 的待辦（要 `<本地>/config.json` 設 project_index，沒設就略過）
5. 技能裡有沒有個人／公司資料（scripts/check_shareable.py）
6. 對到的專案紀錄有〈交接單〉就整段帶入（上一個工作階段留給接手的人；格式見 references/handoff.md），放在最前面

`<本地>`：環境變數 AGILE_CREW_LOCAL，沒設就是 ~/.claude/agile-crew-local。
只讀不寫；任何錯誤都安靜放行（exit 0），不能擋住開工。
"""
import datetime
import json
import os
import re
import subprocess
import sys

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REF = os.path.join(SKILL, "references")
LOCAL = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(os.path.expanduser("~"), ".claude", "agile-crew-local")

RETRO_DAYS = 7      # 回顧行動項：最近幾天的回顧都看（以前是「最近 8 列」，一天十幾列回顧時隔天就看不到）
RETRO_PROJECT_DAYS = 30   # 這個工作目錄對到的專案：行動項列到幾天前；其他專案超過 RETRO_DAYS 的只報筆數
MAX_ITEMS = 8       # 每一類最多列幾項
CUT = 90            # 每項最多幾個字
HANDOFF_MAX = 1500  # 交接單最多帶幾個字進對話
GOAL_MAX = 800      # 〈核心目標〉最多帶幾個字進對話
OPTIMIZE_DAYS = 10  # 定期技能優化超過幾天沒做就提醒
PENDING_DAYS = 14   # 技能改版待驗證只帶最近幾天的；更早的留給定期優化結案（scripts/close_stale_changes.py）
RECORD_WARN = 6000  # 專案紀錄超過幾個字就提醒整理（只放現況，舊的搬到歷史檔）


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def config():
    path = os.path.join(LOCAL, "config.json")
    return json.loads(read(path)) if os.path.exists(path) else {}


def short(text, n=CUT):
    text = re.sub(r"\*\*|`", "", text).strip(" ；;，,。")
    return text if len(text) <= n else text[: n - 1] + "…"


def cells(line):
    # 跳脫的 \| 是格子裡的字（例：指令裡的管線），不是欄位分隔；否則後面的欄位會錯位（L-014、L-080 曾被誤報成還不是機制）
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def section(text, title_re):
    """回傳某個 ## 段落的內容（到下一個同級標題為止）。"""
    m = re.search(r"^## " + title_re + r".*$", text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    n = re.search(r"^## ", rest, re.M)
    return rest[: n.start()] if n else rest


def project_names(records):
    """對到的專案紀錄 → 回顧列「專案／這輪」可能寫的名稱：紀錄資料夾的名稱，以及去掉「官網／系統／平台」字尾的簡稱。"""
    names = set()
    for path in records or []:
        name = os.path.basename(os.path.dirname(path))
        names.add(name)
        names.add(re.sub(r"(官網|系統|平台)$", "", name))
    return {n.casefold() for n in names if len(n) >= 2}


def retro_open_items(now=None, names=()):
    """回顧紀錄裡還標 ⏳ 的行動項 → (要列出來的, 更早還沒做完的筆數)。

    看日期、不看列數：一天十幾列回顧時，「最近 8 列」不到一天就滑出去，行動項再也沒人看到。
    最近 RETRO_DAYS 天的都列；這個工作目錄對到的專案（names）放最前面，而且列到 RETRO_PROJECT_DAYS 天；
    其餘 RETRO_PROJECT_DAYS 天內的只算筆數，再更早的不算（定期技能優化時處理）。"""
    path = os.path.join(LOCAL, "retro-log.md")
    if not os.path.exists(path):
        return [], 0
    today = now or datetime.date.today()
    mine, recent, older = [], [], 0
    for row in section(read(path), "回顧紀錄").splitlines():
        m = re.match(r"^\| (\d{4}-\d{2}-\d{2}) ", row)
        if not m:
            continue
        try:
            age = (today - datetime.date.fromisoformat(m.group(1))).days
        except ValueError:      # 日期打錯的那一列跳過：不能因為一列壞掉，整段行動項（連標題）都不見
            continue
        if age > RETRO_PROJECT_DAYS:
            continue
        c = cells(row)
        if len(c) < 5:
            continue
        date, proj = c[0], short(c[1], 18)
        own = any(n in c[1].casefold() for n in names)
        for cell in c[4:]:
            for frag in re.findall(r"⏳\s*([^；|✅⏳]+)", cell):
                if not frag.strip():        # 「⏳ ；」後面沒有字，不算一項
                    continue
                item = f"{date[5:]} {proj}：{short(frag, 70)}"
                if own:
                    mine.append(item)
                elif age <= RETRO_DAYS:
                    recent.append(item)
                else:
                    older += 1
    return mine + recent, older


def changes_pending(now=None):
    """skill-changelog.md 成效還沒有結論的改動：這次工作碰到它要解決的問題，就要填有效／沒效。

    只帶最近 PENDING_DAYS 天的（一百多項全列等於沒人看）；更早的回傳筆數，定期優化時驗證或結案。
    沒有結論＝成效欄不是 ✅／❌／➖／部分有效 開頭（空白、⏳、待驗證都算），跟 close_stale_changes.py 同一個判斷。
    回傳 (最近的清單, 更早還沒結論的筆數)。
    """
    path = os.path.join(LOCAL, "skill-changelog.md")
    if not os.path.exists(path):
        return [], 0
    today = now or datetime.date.today()
    out, older = [], 0
    for line in section(read(path), "改版紀錄").splitlines():
        m = re.match(r"^\| (\d{4}-\d{2}-\d{2}) ", line)
        if not m:
            continue
        c = cells(line)
        if len(c) < 5 or re.match(r"^(✅|❌|➖|部分有效)", c[4]):
            continue
        if (today - datetime.date.fromisoformat(m.group(1))).days > PENDING_DAYS:
            older += 1
            continue
        out.append(f"{c[0][5:]} 問題：{short(c[2], 45)} → 看：{short(c[3], 45)}")
    return out, older


def lessons_unmechanized():
    sys.path.insert(0, os.path.join(SKILL, "scripts"))
    import lessonlib
    return [f"{r['id']}（再犯 {r['rep']}）{short(r['what'], 60)}" for r in lessonlib.rows()
            if r["rep"] >= 2 and not lessonlib.is_mechanized(r)]


def project_records(cwd, cfg):
    """用工作目錄對到專案紀錄：目錄在紀錄的資料夾裡，或 repo 名稱出現在紀錄的「基本資料」。"""
    index = cfg.get("project_index")
    if not index or not os.path.exists(index):
        return None
    work = cfg.get("work_root") or os.path.dirname(index)
    links = re.findall(r"\]\(([^)]*\.md)\)", read(index))
    cwd_n = os.path.normcase(os.path.abspath(cwd)) if cwd else ""
    # 只有在程式碼根目錄或文件根目錄底下才用名稱比對，避免「Desktop」這種字到處對到
    name = ""
    code = os.path.normcase(cfg.get("code_root") or "\0") + os.sep
    work_n = os.path.normcase(work) + os.sep
    if cwd_n.startswith(code):
        name = cwd_n[len(code):].split(os.sep)[0]
    elif cwd_n.startswith(work_n):
        name = os.path.basename(cwd_n)
    pat = re.compile(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])", re.I) if name else None
    inside, by_code, by_basic = [], [], []
    for rel in links:
        path = os.path.join(work, rel.replace("/", os.sep))
        if not os.path.exists(path):
            continue
        folder = os.path.normcase(os.path.dirname(path))
        if cwd_n == folder or cwd_n.startswith(folder + os.sep):
            inside.append(path)
            continue
        if not pat:
            continue
        basic = section(read(path), "基本資料")
        code_row = "\n".join(l for l in basic.splitlines() if l.startswith("| 程式碼"))
        if pat.search(code_row):
            by_code.append(path)
        elif pat.search(basic):
            by_basic.append(path)
    # 優先順序：目錄就在紀錄資料夾裡 > 「程式碼」那列寫的 repo > 基本資料其他地方提到
    return (inside or by_code or by_basic)[:2]


def project_todos(path):
    text = read(path)
    out = []
    for title in ("待辦", "資安檢測"):
        for line in section(text, title).splitlines():
            m = re.match(r"^\s*[-*]\s*⏳\s*(.+)", line)
            if m:
                out.append(short(m.group(1)))
    return out


def project_handoff(path):
    """專案紀錄的〈交接單〉（references/handoff.md）：有內容就整段回傳（最多 HANDOFF_MAX 字），
    沒有這一段、只有範本的空欄位、或每項都寫「無」就回空字串。"""
    body = section(read(path), "交接單").strip()
    filled = 0
    for line in body.splitlines():
        if not line.strip() or line.lstrip().startswith(">"):
            continue
        value = re.sub(r"^\s*[-*]?\s*(\*\*[^*]*\*\*)?[：:\s]*", "", line).strip(" 。")
        if value and not re.match(r"^(<[^>]*>|[（(]?無[）)]?|無（.*）|N/?A|none|-+|—+)$", value, re.I):
            filled += 1
    if not filled:
        return ""
    return body if len(body) <= HANDOFF_MAX else body[:HANDOFF_MAX] + "…（太長，其餘看專案紀錄）"


def project_goal(path):
    """專案紀錄的〈核心目標〉（為誰、要完成什麼、使用流程、目前的前提；L-280）：每次開工帶入，
    讓功能改動時對照前提有沒有跟著變。沒有這一段回傳 None（提醒補寫），有就回傳內容（最多 GOAL_MAX 字）。"""
    text = read(path)
    if not re.search(r"^##+\s*核心目標", text, re.M):
        return None
    body = section(text, "核心目標").strip()
    return body if len(body) <= GOAL_MAX else body[:GOAL_MAX] + "…（太長，其餘看專案紀錄）"


def optimize_stale(now=None):
    """定期技能優化（references/retro.md）多久沒做：看 retro-log.md〈趨勢〉最後一列的結束日期，
    超過 OPTIMIZE_DAYS 天回傳一句提醒；讀不到或還在期限內回傳空字串。"""
    import datetime
    text = read(os.path.join(LOCAL, "retro-log.md"))
    dates = re.findall(r"^\|\s*\d{4}-\d{2}-\d{2}\s*～\s*(\d{4}-\d{2}-\d{2})", section(text, "趨勢"), re.M)
    if not dates:
        return ""
    last = max(datetime.date.fromisoformat(d) for d in dates)
    today = (now or datetime.date.today())
    days = (today - last).days
    if days <= OPTIMIZE_DAYS:
        return ""
    return (f"定期技能優化上次做到 {last}（{days} 天前）。只修被點到的地方、沒有跨回顧看共同模式，"
            f"跟「使用者講什麼才改什麼」是同一個問題；這次工作告一段落時問使用者要不要跑一次（references/retro.md〈定期技能優化〉）")


def shareable_hits():
    r = subprocess.run([sys.executable, "-I", os.path.join(SKILL, "scripts", "check_shareable.py"), "--quiet"],
                       capture_output=True, timeout=8)
    return r.returncode, r.stdout.decode("utf-8", "replace").strip().splitlines()[-1:]


def block(title, items, more_hint):
    if not items:
        return [f"### {title}：無"]
    lines = [f"### {title}（{len(items)} 項）"]
    lines += [f"- {i}" for i in items[:MAX_ITEMS]]
    if len(items) > MAX_ITEMS:
        lines.append(f"- …另有 {len(items) - MAX_ITEMS} 項，{more_hint}")
    return lines


def sync_stale(cfg, now=None):
    """跨裝置同步（本地設定 sync_state_file，JSON 裡的 last_push 是上次成功推送的時間）超過
    sync_stale_hours（預設 24）沒成功推送就回傳一句說明；沒設定或正常就回傳空字串。
    sync_log_file 有設定時，附上最後一次執行記錄裡「不同步／失敗」那一行。"""
    import time
    path = cfg.get("sync_state_file")
    if not path or not os.path.exists(os.path.expanduser(path)):
        return ""
    st = json.loads(read(os.path.expanduser(path)))
    last = float(st.get("last_push") or 0)
    hours = float(cfg.get("sync_stale_hours") or 24)
    age = ((now or time.time()) - last) / 3600
    if age < hours:
        return ""
    msg = "上次成功推送是 %d 小時前" % age if last else "從沒成功推送過"
    log = cfg.get("sync_log_file")
    if log and os.path.exists(os.path.expanduser(log)):
        bad = [l.strip() for l in read(os.path.expanduser(log)).splitlines() if re.search(r"不同步|失敗|錯誤|error", l, re.I)]
        if bad:
            msg += "；最後的記錄：" + short(bad[-1], 120)
    return msg


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except Exception:
        data = {}
    cwd = data.get("cwd") or os.getcwd()

    parts = ["## 開工提醒（agile-crew SessionStart hook 自動帶入：上次留下、還沒做完的經驗）",
             f"跟這次工作有關的先處理或先跟使用者講；無關的不用提。本地資料夾：{LOCAL}"]
    if data.get("source") == "compact":
        parts.append("### 對話剛被壓縮：之後每一句給使用者看的文字（含工具呼叫之間的過程說明）都用使用者規定的語言；"
                     "摘要、工具輸出、子代理報告是英文，不代表要改用英文（L-114）")
    if not os.path.isdir(LOCAL):
        parts.append("### 還沒有本地資料夾：照 references/shareable.md「第一次用」建立（至少 local-rules.md、private-terms.txt）")
    retro, pending, lessons = [], [], []
    records, handoffs = None, 0
    try:
        records = project_records(cwd, config())
        for path in records or []:
            try:
                goal = project_goal(path)
            except Exception:
                goal = ""
            name = os.path.basename(os.path.dirname(path))
            if goal is None:
                parts.append(f"### 核心目標（{name}）：專案紀錄還沒有〈核心目標〉這一段。這次有改到功能就先補寫"
                             f"（為誰、要完成什麼、使用流程每一步誰做、目前的前提），請使用者確認一句（L-280）")
            elif goal:
                parts += [f"### 核心目標（{name}；需求改到流程前提時先改這一段，再查建立在舊前提上的畫面、指標、文件，L-280）", goal]
            try:
                text = project_handoff(path)
            except Exception:       # 一份讀不到不影響下一份
                text = ""
            if text:
                handoffs += 1
                parts += [f"### 交接單（{os.path.basename(os.path.dirname(path))}；上一個工作階段留給接手的人）",
                          f"這次是接著做這件事的話：先照「下一步的第一個動作」開始，交接單寫明做過、試過的不重做；"
                          f"不夠用（要回頭問使用者、要重讀一批檔）就記下缺哪一項，回顧時填 `接手問 N`、`接手重做 N`。來源：{path}",
                          text]
    except Exception:
        pass
    try:
        retro, retro_older = retro_open_items(names=project_names(records))
        parts += block(f"回顧行動項還沒做完（retro-log.md 最近 {RETRO_DAYS} 天；這個目錄對到的專案排前面、看到 {RETRO_PROJECT_DAYS} 天）",
                       retro, "Grep retro-log.md 的 ⏳")
        if retro_older:
            parts.append(f"- 其他專案更早（{RETRO_DAYS}～{RETRO_PROJECT_DAYS} 天前）還有 {retro_older} 項沒做完：不用逐項看，定期技能優化時處理")
    except Exception:
        pass
    try:
        pending, older = changes_pending()
        parts += block(f"技能改版待驗證成效（skill-changelog.md 最近 {PENDING_DAYS} 天；這次碰到同類問題就填 ✅ 有效／❌ 沒效）",
                       pending, "看 skill-changelog.md")
        if older:
            parts.append(f"- 更早還有 {older} 項沒驗證：不用逐項看，定期技能優化時驗證或結案（scripts/close_stale_changes.py）")
        if pending or older:
            parts.append("- 有寫〔觸發〕的列：寫回顧紀錄時 hook 會列出這個工作階段碰到的；全部的候選跑 `scripts/verify_changes.py`")
    except Exception:
        pass
    try:
        lessons = lessons_unmechanized()
        parts += block("再犯 ≥ 2 但還不是機制（這次碰到就要做成機制）", lessons,
                       "看 lessons-*.md 的機制欄")
    except Exception:
        pass
    todo_count = 0
    try:
        if records == []:
            parts.append("### 專案待辦：這個工作目錄沒對到專案紀錄，有在做專案就先照本地規則找到它")
        for path in records or []:
            todos = project_todos(path)
            todo_count += len(todos)
            parts += block(f"專案待辦 ⏳（{os.path.basename(os.path.dirname(path))}）", todos, f"看 {path}")
            try:
                size = len(read(path))
                if size > RECORD_WARN:
                    parts.append(f"### 這份專案紀錄偏長（{size} 字）：這次有在這個專案做事的話，收尾時把「目前狀況」改寫成現況（不是往下加），"
                                 f"並跑 `python -X utf8 -I scripts/split_record.py \"{path}\" --apply` 把舊的搬到歷史檔")
            except Exception:
                pass
    except Exception:
        pass
    share_note = ""
    try:
        rc, last = shareable_hits()
        if rc == 1 and last:
            share_note = "、技能裡有私人資料"
            parts.append(f"### 技能可分享檢查沒過：{last[0]}。跑 `python -I scripts/check_shareable.py` 看是哪幾行，移到本地（見 shareable.md）")
    except Exception:
        pass
    try:
        stale = sync_stale(config())
        if stale:
            share_note += "、跨裝置同步卡住"
            parts.append("### 跨裝置同步卡住：" + stale + "。先跑設定裡的同步指令看原因、修好再開工，不要等收尾")
    except Exception:
        pass
    try:
        opt = optimize_stale()
        if opt:
            share_note += "、定期優化逾期"
            parts.append("### " + opt)
    except Exception:
        pass
    parts.append("新增 lessons 列要編號：`python -I ~/.claude/skills/agile-crew/scripts/lesson_id.py next`（加鎖取號；規則一列＋細節一段，格式見 references/lessons.md），查細節：`lesson_id.py show L-xxx`。"
                 "通用的寫進技能、個人／公司的寫進本地（references/shareable.md）。")

    if handoffs:
        share_note = "、有交接單" + share_note
    summary = (f"開工提醒：回顧未完成 {len(retro)} 項、技能改版待驗證 {len(pending)} 項、"
               f"再犯未成機制 {len(lessons)} 條、專案待辦 {todo_count} 項{share_note}（已帶入對話）")
    out = {
        "systemMessage": summary,
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "\n".join(parts)},
    }
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
