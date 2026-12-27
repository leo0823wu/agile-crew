"""改版紀錄裡「待驗證」的技能改動：之後有沒有碰到、問題有沒有再發生。用數的，不靠人記得回頭填（只讀不改）。

由來：每個改動都寫了「之後看什麼訊號判斷有效」，但驗證要靠開工時記得、回顧時回頭填，改得比驗得快，待驗證越堆越多。
做法：改版紀錄「預期效果」那一格最後寫〔觸發：…〕，寫的是腳本數得到的訊號，這支腳本去數。

〔觸發：…〕的寫法（用「、」分開，任一項對上就算碰到；不分大小寫；字串本身不能有「、」與逗號，
至少英數 4 個字或中文 2 個字，看不懂的項目報告最後會列出來）：
  L-123          踩坑編號（三位數）：hook 有沒有命中這一條（hooks/hitlog.py 記的），以及之後有沒有再犯
                 （踩坑表那一列寫「又一次（日期）」、回顧紀錄寫「L-123 又犯／再犯」）
  指令:字串      之後的工作階段有指令（Bash／PowerShell）含這串字
  檔案:字串      之後有讀寫路徑含這串字的檔（Read／Edit／Write；路徑分隔一律當成 /）
  工具:名稱      之後用過名稱含這串字的工具（例：工具:Agent、工具:notion）
  使用者:字串    使用者的訊息含這串字（例：使用者:現在是什麼狀況）
沒寫〔觸發〕的舊列：只看整列裡出現的踩坑編號有沒有再犯（能找出該填 ❌ 的），不算「碰到」。

用法：
  python -X utf8 -I verify_changes.py                        全部待驗證的列（掃最近 --days 天的工作階段紀錄，預設 30）
  python -X utf8 -I verify_changes.py --transcript <紀錄檔>   只看這個工作階段碰到哪幾列
                                                             （寫回顧紀錄時 hooks/tool_hints.py 用同一個函式提醒）
  --all        連「還沒碰到」的也逐列印出來（預設只印筆數）
  --today YYYY-MM-DD   測試用

判斷只是候選，填 ✅／❌ 之前自己看一眼證據：
  又犯 ≥ 1                    → 建議 ❌（換做法、升一級）
  碰到 ≥ 1 而且沒有又犯的紀錄  → 可以填 ✅
  都沒有                      → 還沒碰到（超過 30 天由 close_stale_changes.py 結案）
改動當天的事件不算：分不出是改之前還是改之後。
"""
import argparse
import datetime
import glob
import os
import re
import sys

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL, "scripts"))   # 用 -I 跑時不會自動加腳本所在資料夾
sys.path.insert(0, os.path.join(SKILL, "hooks"))
import hitlog as H  # noqa: E402
import transcript as T  # noqa: E402

HOME = os.path.expanduser("~")
LOCAL = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(HOME, ".claude", "agile-crew-local")
PROJECTS = os.environ.get("AGILE_CREW_TRANSCRIPTS") or os.path.join(HOME, ".claude", "projects")   # 測試時換成假資料夾
DONE = re.compile(r"^(✅|❌|➖|部分有效)")       # 跟 close_stale_changes.py、session_brief.py 同一個判斷
TRIGGER = re.compile(r"〔觸發\s*[:：]?\s*([^〕]*)〕")      # 冒號漏寫也認；同一格寫了好幾組就全部合起來看
LID = re.compile(r"(?<![A-Za-z0-9])([LP]-\d{3})(?!\d)")    # 不用 \b：中文字緊接編號（「見L-042」）時 \b 不成立
MIN_BYTES = 4       # 觸發字串至少這麼長（英數 4 個字、中文 2 個字）：「指令:a」會對上幾乎所有指令，等於每次都「碰到」
KINDS = {"指令": "cmd", "檔案": "file", "工具": "tool", "使用者": "user"}
LABEL = {v: k for k, v in KINDS.items()}
SHELLS = ("Bash", "PowerShell")
AGAIN = r"(?:又一次|又犯|再犯一次|再犯|第[二三四五六七八九十]次)"
# 踩坑表：「又一次（2026-11-05…」「第三次**（2026-11-05」
LESSON_AGAIN = re.compile(AGAIN + r"\**[（(]\s*(\d{4}-\d{2}-\d{2})")
# 回顧紀錄：「L-019／L-114 再犯」「L-020（再犯」「又犯 L-183」
RETRO_AGAIN = re.compile(r"((?:[LP]-\d{3}[／/、,，\s]*)+)[^|；。，]{0,10}?" + AGAIN + r"|" + AGAIN + r"[^|；。，]{0,10}?((?:[LP]-\d{3}[／/、,，\s]*)+)")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def cells(line):
    # 跳脫的 \| 是格子裡的字，不是欄位分隔（同 hooks/session_brief.py）
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def section(text, title):
    m = re.search(r"^## " + title + r".*$", text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    n = re.search(r"^## ", rest, re.M)
    return rest[: n.start()] if n else rest


def short(text, n=48):
    text = re.sub(r"\*\*|`", "", text).strip(" ；;，,。")
    return text if len(text) <= n else text[: n - 1] + "…"


def parse_trigger(body, bad=None):
    """「L-020、指令:docker compose、檔案:retro-log.md」→ ([(種類, 小寫字串)], {編號})。
    看不懂的項目略過；bad 有給（list）就把它們收進去，報告會列出來（不然寫錯的列永遠顯示「還沒碰到」，沒人知道）。
    項目用「、」或逗號分開，所以字串本身不能有這三種符號。"""
    terms, ids = [], set()
    body = re.sub(r"無\s*[（(][^（()）]*[）)]", "無", body)      # 「無（誰、什麼時候看）」括號裡的「、」不是分隔，先整段收掉
    for item in re.split(r"[、,，]", body):
        item = item.strip().strip("`").strip()
        if not item or item.startswith("無"):       # 「無（…）」：腳本數不到、靠人看的改動，不算寫錯
            continue
        if LID.fullmatch(item.upper()):
            ids.add(item.upper())
            continue
        m = re.match(r"^(指令|檔案|工具|使用者)\s*[:：]\s*(.*)$", item)
        needle = m.group(2).strip().strip("`").strip().casefold() if m else ""
        if m and m.group(1) == "檔案":
            needle = needle.replace("\\", "/")
        if m and len(needle.encode("utf-8")) >= MIN_BYTES:
            terms.append((KINDS[m.group(1)], needle))
        elif bad is not None:
            bad.append(item)
    return terms, ids


def pending_rows(text):
    """改版紀錄裡成效還沒有結論的列。"""
    rows = []
    for line in section(text, "改版紀錄").splitlines():
        m = re.match(r"^\| (\d{4}-\d{2}-\d{2}) ", line)
        if not m:
            continue
        c = cells(line)
        if len(c) < 5 or DONE.match(c[4]):
            continue
        try:
            day = datetime.date.fromisoformat(m.group(1))
        except ValueError:      # 日期打錯的列（2026-13-45）跳過，不能讓整份報告、寫回顧時的提示都出不來
            continue
        trig = TRIGGER.findall(c[3])
        bad = []
        terms, ids = parse_trigger("、".join(trig), bad) if trig else ([], set())
        rows.append({
            "date": day,
            "what": short(c[1]),
            "key": c[0] + "|" + c[1][:40],
            "has_trigger": bool(trig),
            "bad": bad,                                                     # 〔觸發〕裡看不懂、太短的項目
            "terms": terms,
            "ids": sorted(ids),                                             # 〔觸發〕裡寫的編號：看 hook 命中與再犯
            "seen_ids": sorted(set(LID.findall(" ".join(c[1:4])))),         # 整列提到的編號：只看再犯
        })
    return rows


def recurrences():
    """→ [(編號, 日期, 來源)]：踩坑表寫的「又一次（日期）」與回顧紀錄寫的「L-xxx 又犯」。"""
    out = []
    # 「又一次（日期）」寫在細節檔那一段；規則層的列與本地表也一起看（舊格式、本地的寫在列裡）
    import lessonlib as LL
    texts = list(LL.details().items())
    for path in LL.rule_paths() + [LL.local_path()]:
        if os.path.exists(path):
            for line in read(path).splitlines():
                m = re.match(r"^\| ([LP]-\d{3}) ", line)
                if m:
                    texts.append((m.group(1), line))
    for lid, body in texts:
        for d in LESSON_AGAIN.findall(body):
            try:
                out.append((lid, datetime.date.fromisoformat(d), "踩坑表"))
            except ValueError:
                pass
    path = os.path.join(LOCAL, "retro-log.md")
    if os.path.exists(path):
        for line in section(read(path), "回顧紀錄").splitlines():
            m = re.match(r"^\| (\d{4}-\d{2}-\d{2}) ", line)
            if not m:
                continue
            try:
                day = datetime.date.fromisoformat(m.group(1))
            except ValueError:
                continue
            ids = set()
            for a, b in RETRO_AGAIN.findall(line):
                ids.update(LID.findall(a or b))
            out += [(i, day, "回顧") for i in ids]
    return out


def recur_count(row, recs):
    """這一列提到的編號，在改動之後又犯幾次（踩坑表與回顧常記同一件事，取兩邊較大的那個，不相加）。"""
    ids = set(row["ids"]) | set(row["seen_ids"])
    n = {"踩坑表": 0, "回顧": 0}
    for i, day, src in recs:
        if i in ids and day > row["date"]:
            n[src] += 1
    return max(n.values())


def recur_which(row, recs):
    """又犯的是哪幾個編號（整列提到好幾個編號時，報告只列真的又犯的）。"""
    ids = set(row["ids"]) | set(row["seen_ids"])
    return sorted({i for i, day, _ in recs if i in ids and day > row["date"]})


def _event_fields(e):
    """事件 → {種類: 小寫字串}，只放這個事件有的。"""
    if e.kind == "human":
        return {"user": (e.text or "").casefold()}
    if e.kind != "tool":
        return {}
    inp = e.inp if isinstance(e.inp, dict) else {}
    out = {"tool": (e.name or "").casefold()}
    if e.name in SHELLS:
        out["cmd"] = str(inp.get("command") or "").casefold()
    fp = inp.get("file_path") or inp.get("notebook_path") or inp.get("path")
    if fp:
        out["file"] = str(fp).replace("\\", "/").casefold()
    return out


def count_events(events, rows, session, tally):
    """把一個工作階段的事件記進 tally[列的 key] = {"n": 次數, "sessions": {…}, "why": {說明: 次數}}。"""
    rows = [r for r in rows if r["terms"]]
    if not rows:
        return
    for e in events:
        if not e.ts:
            continue
        fields = _event_fields(e)
        if not fields:
            continue
        day = e.ts.astimezone().date()
        for r in rows:
            if day <= r["date"]:
                continue
            for kind, needle in r["terms"]:
                if needle in fields.get(kind, ""):
                    t = tally.setdefault(r["key"], {"n": 0, "sessions": set(), "why": {}})
                    t["n"] += 1
                    t["sessions"].add(H.sid(session))
                    label = f"{LABEL[kind]}「{needle}」"
                    t["why"][label] = t["why"].get(label, 0) + 1
                    break


def count_hook_hits(rows, tally, session=None):
    """〔觸發〕寫了踩坑編號的列：hook 在改動之後命中幾次（session 有給就只算那個工作階段）。"""
    rows = [r for r in rows if r["ids"]]
    if not rows:
        return
    sid = H.sid(session) if session else None       # 命中紀錄只記工作階段 id 的前 8 碼
    for h in H.read():
        if sid and h["session"] != sid:
            continue
        for r in rows:
            hit = [i for i in r["ids"] if i in h["ids"]]
            if hit and h["ts"].date() > r["date"]:
                t = tally.setdefault(r["key"], {"n": 0, "sessions": set(), "why": {}})
                t["n"] += 1
                t["sessions"].add(h["session"])
                label = f"hook 命中 {hit[0]}"
                t["why"][label] = t["why"].get(label, 0) + 1


def evidence(t):
    return "、".join(f"{k} {v} 次" for k, v in sorted(t["why"].items(), key=lambda kv: -kv[1]))


def session_candidates(transcript, session=None, text=None):
    """這個工作階段碰到哪幾列待驗證的改動（只看有寫〔觸發〕的列）→ [dict(key, date, what, evidence)]。"""
    if text is None:
        path = os.path.join(LOCAL, "skill-changelog.md")
        if not os.path.exists(path):
            return []
        text = read(path)
    rows = [r for r in pending_rows(text) if r["has_trigger"]]
    if not rows:
        return []
    sid = session or os.path.basename(transcript)[:-6]
    tally = {}
    if any(r["terms"] for r in rows):
        count_events(T.session_events(transcript, results=False), rows, sid, tally)
    count_hook_hits(rows, tally, sid)
    return [{"key": r["key"], "date": r["date"].isoformat(), "what": r["what"], "evidence": evidence(tally[r["key"]])}
            for r in rows if r["key"] in tally]


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--transcript")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--today")
    a = ap.parse_args()
    path = os.path.join(LOCAL, "skill-changelog.md")
    if not os.path.exists(path):
        print("找不到改版紀錄：" + path)
        return 2
    text = read(path)
    if a.transcript:
        got = session_candidates(a.transcript, text=text)
        for r in got:
            print(f"- {r['date']}｜{r['what']}｜{r['evidence']}")
        print(f"這個工作階段碰到 {len(got)} 列待驗證的改動" + ("：沒再發生填 ✅、還是發生填 ❌" if got else ""))
        return 0
    today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
    rows = pending_rows(text)
    recs = recurrences()
    tally = {}
    with_terms = [r for r in rows if r["terms"]]
    scanned = 0
    if with_terms:
        since = max(min(r["date"] for r in with_terms), today - datetime.timedelta(days=a.days))
        floor = datetime.datetime.combine(since, datetime.time()).timestamp()
        for f in glob.glob(os.path.join(PROJECTS, "*", "*.jsonl")):
            if os.path.getmtime(f) < floor:
                continue
            scanned += 1
            try:
                count_events(T.session_events(f, results=False), with_terms, os.path.basename(f)[:-6], tally)
            except Exception:
                continue
    count_hook_hits(rows, tally)
    bad, good, idle, blind = [], [], [], []
    for r in rows:
        again = recur_count(r, recs)
        t = tally.get(r["key"])
        head = f"{r['date']}｜{r['what']}"
        if again:
            which = recur_which(r, recs)
            # 沒寫在〔觸發〕裡的編號是從整列文字抓的（可能只是順帶提到、或「L-234～L-238」的範圍端點）：標出來，填 ❌ 前先確認
            loose = "" if set(which) <= set(r["ids"]) else "；編號是從整列文字抓的，先確認跟這次改動有關"
            bad.append(f"- {head}｜又犯 {again} 次（{'、'.join(which)}）{loose}"
                       + (f"；碰到：{evidence(t)}" if t else ""))
        elif r["bad"]:      # 〔觸發〕有寫錯的項目：只列在最後一段。剩下的半截字串對上了也不能當成「可以填 ✅」
            pass
        elif t:
            good.append(f"- {head}｜{evidence(t)}（{len(t['sessions'])} 個工作階段）")
        elif r["terms"] or r["ids"]:
            idle.append(f"- {head}")
        else:       # 沒寫〔觸發〕或寫「無」
            blind.append(f"- {head}")
    print(f"待驗證 {len(rows)} 列（掃了 {scanned} 個工作階段紀錄）")
    print(f"\n## 建議 ❌：改動之後又犯（{len(bad)} 列）")
    print("\n".join(bad) or "無")
    print(f"\n## 可以填 ✅：碰到了，而且沒有又犯的紀錄（{len(good)} 列）")
    print("\n".join(good) or "無")
    print(f"\n## 還沒碰到（有寫〔觸發〕）：{len(idle)} 列")
    if a.all:
        print("\n".join(idle) or "無")
    print(f"\n## 腳本驗不了（沒寫〔觸發〕或寫「無」，提到的編號也沒有又犯）：{len(blind)} 列"
          "——定期優化時補〔觸發〕、用證據填成效，或讓 close_stale_changes.py 到期結案")
    if a.all:
        print("\n".join(blind) or "無")
    wrong = [f"- {r['date']}｜{r['what']}｜{'、'.join(r['bad'])}"
             + (f"（其餘的項目碰到：{evidence(tally[r['key']])}，改對了再判斷）" if r["key"] in tally else "")
             for r in rows if r["bad"]]
    if wrong:
        print(f"\n## 〔觸發〕有看不懂或太短的項目（{len(wrong)} 列）：這幾項不會被數到，先改成寫法說明裡的五種之一"
              f"（編號要三位數；字串至少英數 {MIN_BYTES} 個字或中文 2 個字，裡面不能有「、」與逗號）")
        print("\n".join(wrong))
    return 0


if __name__ == "__main__":
    sys.exit(main())
