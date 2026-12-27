"""驗收花了多久、花在哪：從工作階段紀錄算開發與驗收各幾分鐘，照種類加總，列出重複跑的，對照這一級的時間上限。

由來：一個中級需求開發 29 分、驗收 70 分，使用者反映驗收比開發久太多。
主控重複跑的那些一個問題都沒抓到，抓到問題的是獨立驗收自己想的情境——要先看得到時間花在哪，才知道該拿掉什麼。

用法：python -X utf8 -I acceptance_time.py [紀錄檔.jsonl] [--level 小|中|大] [--since HH:MM] [--dev-end HH:MM] [--until HH:MM] [--date YYYY-MM-DD]
  不給紀錄檔：用目前資料夾那個專案最新的一份（就是正在跑的這個工作階段）
  --since    開始算的時間；預設＝載入 agile-crew 技能（沒有就第一次改檔）。載入過好幾次、中間又有改檔 → 不猜，列出時間請你指定
  --dev-end  開發結束的時間；預設＝第一次派獨立驗收之前的最後一次 git commit；之前沒 commit 就用派獨立驗收的時間；沒派過就是最後一次 commit，都沒有就是最後一次改檔
  --until    結束的時間；預設＝最後一個動作
  三個都可以寫 HH:MM，跨日寫 YYYY-MM-DDTHH:MM
什麼時候跑：①派獨立驗收前 ②獨立驗收回來時 ③交付前（數字寫進交付報告「驗收」那一行）。
exit：0 沒超過上限；1 超過（停下來告訴使用者花在哪、還差什麼，不要自己接著跑）；2 讀不到資料、分不出開發和驗收、或量到的驗收是 0 分（不能當成沒超過）。

怎麼算：
- 驗收上限＝「開發時間」和「這一級的分鐘數」取大的那個（小 10、中 30、大 60）。開發很短的需求，驗收至少有這些時間可用。
- 開發結束之前就在跑的測試、打包，連續 3 分鐘以上（中間沒有改檔）也算驗收；不到 3 分鐘的當成邊寫邊試。
- 同時跑的只算一次（算牆上時鐘的時間，不是把每個指令加起來）；背景工作算到完成通知，子代理算到它回報。
- 等使用者回覆的空檔（Claude 停下到下一則訊息）不算進開發，也不算進驗收。
- 「等待」是只在等別的東西跑完的指令（sleep、until 迴圈）；等的那件事另外有算，這裡看的是白等多久。
"""
import argparse
import datetime
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
LIMIT = {"小": 10, "中": 30, "大": 60}
PROJECTS = os.environ.get("AGILE_CREW_TRANSCRIPTS") or os.path.join(os.path.expanduser("~"), ".claude", "projects")
TESTS = ("打包", "升級／回退演練", "畫面／流程測試", "資料庫整合測試", "單元測試")
EDITS = ("Edit", "MultiEdit", "Write", "NotebookEdit")
QA_AGENT = re.compile(r"驗收|複驗|複查|\bQA\b|\bverify|acceptance|\breview", re.I)
UI_AGENT = re.compile(r"UI|UX|設計|畫面", re.I)
COMMIT = re.compile(r"\bgit\b[^\n|;&]*\scommit(?![-\w])")
# 由上往下，第一個對上的就算那一類（看指令本身，再看說明文字）
KINDS = [
    ("打包", r"docker\s+(buildx\s+)?build\b|docker\s+save|make_package|next\s+build|npm\s+run\s+build|vite\s+build|mvnw?\b.*\bpackage|gradlew?\b.*\bbuild|build (the )?.*(image|package)|打包"),
    ("升級／回退演練", r"\bsim_|rehears|rollback|migrat\w*\s+(test|drill)|演練|模擬升級|upgrade script|interruption cases"),
    ("畫面／流程測試", r"playwright|cypress|selenium|puppeteer|e2e|end-to-end|run_flow|screens?hots?\b|on screen|the screens?\b|route protection|截圖"),
    ("資料庫整合測試", r"tests?/integration|integration (suite|test)|整合測試"),
    ("單元測試", r"vitest|jest|pytest|\bmvnw?\b.*\btest|gradlew?\b.*\btest|npm\s+(run\s+)?test|run_tests|unit (test|suite)|單元測試"),
    ("型別與格式檢查", r"\btsc\b|typecheck|\blint\b|type.check|security_scan|prettier"),
    ("起測試環境", r"testenv|docker\s+compose|compose up|dev (site|server)|next\s+dev|npm\s+run\s+(dev|start)|docker\s+run\b"),
]
KINDS = [(k, re.compile(p, re.I)) for k, p in KINDS]
WAIT = re.compile(r"\bsleep\s+\d|Start-Sleep|\buntil\b.+\bdo\b", re.S)
WAIT_DESC = re.compile(r"^(wait|check (again|the .* run)|等)", re.I)
SERVICE = re.compile(r"next\s+dev|npm\s+run\s+(dev|start)|vite\b(?!\s+build)|spring-boot:run|runserver|uvicorn|http\.server", re.I)
NOTIF = re.compile(r"<task-notification>.*?</task-notification>", re.S)


class Step:
    __slots__ = ("start", "end", "kind", "text", "cmd", "bg", "name", "tid")

    def __init__(self, start, kind, text, cmd, bg, name, tid):
        self.start, self.end, self.kind, self.text, self.cmd, self.bg, self.name, self.tid = start, start, kind, text, cmd, bg, name, tid


def local(ts):
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)


def classify(name, inp):
    if name in ("Agent", "Task", "SendMessage"):
        t = f"{inp.get('description') or ''} {inp.get('summary') or ''}"
        if UI_AGENT.search(t) and not re.search(r"\bQA\b|驗收", t):
            return "UI/UX 審查"
        return "獨立驗收" if QA_AGENT.search(t) else "其他子代理"
    if name in EDITS:
        return "改檔"
    if name not in ("Bash", "PowerShell"):
        return "讀檔與其他"
    cmd, desc = inp.get("command") or "", inp.get("description") or ""
    if inp.get("run_in_background") and SERVICE.search(cmd):
        return "常駐服務"                                   # 開發站一直開著不是花時間，不列進加總
    if WAIT_DESC.search(desc) and not inp.get("run_in_background"):
        return "等待"                                       # 「等一下／再看一次跑完沒」：等的那件事另外有算
    for text in (cmd, desc):
        for kind, rx in KINDS:
            if rx.search(text):
                # 只是等它跑完（指令裡沒有真的去跑）→ 等待
                if text is desc and WAIT.search(cmd):
                    return "等待"
                return kind
    return "等待" if WAIT.search(cmd) else "讀檔與其他"


def read(path):
    """→ (steps, humans, stops, skills)。steps 的結束時間：一般＝結果回來；背景與子代理＝完成通知。"""
    steps, byid, bytask, agent_name = [], {}, {}, {}
    humans, stops, skills = [], [], []
    seen = set()
    for raw in open(path, encoding="utf-8", errors="replace"):
        if not raw.startswith("{") or '"timestamp"' not in raw or raw.startswith('{"type":"api-request'):
            continue
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if d.get("isSidechain") or not d.get("timestamp"):
            continue
        t = local(d["timestamp"])
        if d.get("subtype") == "stop_hook_summary":
            stops.append(t)
        content = (d.get("message") or {}).get("content")
        if "<task-notification>" in raw:
            text = content if isinstance(content, str) else json.dumps(d, ensure_ascii=False)
            for n in NOTIF.findall(text.replace("\\n", "\n")):
                task = re.search(r"<task-id>([^<]+)", n)
                use = re.search(r"<tool-use-id>([^<]+)", n)
                mine = list(bytask.get(task.group(1), [])) if task else []
                if not mine and use and use.group(1) in byid:
                    mine = [byid[use.group(1)]]
                for s in mine:                              # 同一個子代理：這次回報之前派的、還沒結束的都算到這裡
                    if s.bg and s.end == s.start and t > s.start:
                        s.end = t
            continue
        if isinstance(content, str) or (isinstance(content, list) and not any(isinstance(b, dict) and b.get("type") in ("tool_result", "tool_use") for b in content)):
            if d.get("type") == "user" and (d.get("origin") or {}).get("kind") == "human":
                humans.append(t)
        if not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b["id"] not in seen:
                seen.add(b["id"])
                inp = b.get("input") or {}
                bg = bool(inp.get("run_in_background")) or b["name"] in ("Agent", "Task", "SendMessage")
                text = str(inp.get("description") or inp.get("summary") or os.path.basename(str(inp.get("file_path") or "")) or b["name"]).replace("\n", " ")[:60]
                kind = classify(b["name"], inp)
                if b["name"] == "SendMessage" and inp.get("to") in agent_name:
                    kind = agent_name[inp["to"]]
                s = Step(t, kind, text, " ".join(str(inp.get("command") or "").split()), bg, b["name"], b["id"])
                steps.append(s)
                byid[b["id"]] = s
                if b["name"] == "SendMessage":
                    bytask.setdefault(inp.get("to"), []).append(s)
                if b["name"] == "Skill" and "agile-crew" in str(inp.get("skill")):
                    skills.append(t)
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in byid:
                s = byid[b["tool_use_id"]]
                body = json.dumps(b.get("content"), ensure_ascii=False)
                m = re.search(r"(?:with ID: |agentId: |agent_id\W+)([A-Za-z0-9]{8,})", body)
                if s.bg and m:
                    bytask.setdefault(m.group(1), []).append(s)
                    if s.name in ("Agent", "Task"):
                        agent_name[m.group(1)] = s.kind
                elif not (s.bg and s.name == "SendMessage"):
                    s.bg, s.end = False, max(t, s.start)     # 沒有真的進背景：結果回來就是做完
    last = max([s.start for s in steps] + [s.end for s in steps], default=None)
    for s in steps:
        if s.bg and s.end == s.start:
            s.end = last                                     # 還在跑、或沒等到通知
    return steps, humans, stops, skills


def union(spans):
    """重疊的只算一次 → 分鐘。"""
    total, cur = datetime.timedelta(), None
    for a, b in sorted(spans):
        if cur is None or a > cur[1]:
            if cur:
                total += cur[1] - cur[0]
            cur = [a, b]
        else:
            cur[1] = max(cur[1], b)
    return (total + (cur[1] - cur[0] if cur else datetime.timedelta())).total_seconds() / 60


def clip(a, b, lo, hi):
    a, b = max(a, lo), min(b, hi)
    return (a, b) if b > a else None


def waiting_user(steps, humans, stops, lo, hi):
    """Claude 停下 → 下一則真人訊息，中間沒有背景工作在跑的空檔。"""
    out = []
    for h in humans:
        prev = [s for s in stops if s < h]
        if not prev:
            continue
        a = max(prev)
        busy = [clip(s.start, s.end, a, h) for s in steps if s.bg]
        c = clip(a, h, lo, hi)
        if c:
            out.append((c, [x for x in busy if x]))
    return sum(max(0.0, union([c]) - union([x for x in (clip(*b, *c) for b in busy) if x])) for c, busy in out)


def early_tests(steps, lo, hi):
    """開發結束前就在跑的測試：中間沒有改檔、相隔不到 10 分鐘的接成一段，3 分鐘以上才算 → [(開始, 結束)]。"""
    out, cur = [], None
    for s in sorted((s for s in steps if s.kind in TESTS or s.kind == "改檔"), key=lambda s: s.start):
        c = clip(s.start, s.end, lo, hi)
        if s.kind == "改檔":
            if cur and s.start >= cur[1]:                    # 測試還在跑的時候改別的檔，不切斷
                out.append(cur)
                cur = None
        elif c:
            if cur and (c[0] - cur[1]).total_seconds() < 600:
                cur = (cur[0], max(cur[1], c[1]))
            else:
                out += [cur] if cur else []
                cur = c
    return [c for c in out + ([cur] if cur else []) if (c[1] - c[0]).total_seconds() >= 180]


def starts(skills, steps):
    """載入技能的時間；兩次之間沒有改檔的算同一次。"""
    out = []
    for t in sorted(skills):
        if not out or any(s.kind == "改檔" and out[-1] < s.start < t for s in steps):
            out.append(t)
    return out


def same_work(s):
    """重複跑的判斷：同一類、同一個測試檔或腳本。"""
    names = re.findall(r"[\w.-]+\.(?:spec|test)\.\w+|[\w-]+\.(?:sh|py|ps1|mjs)\b", s.cmd)
    names = [n for n in names if n != "testenv.py"]
    return (s.kind, names[0]) if names else (s.kind, "整套")


def newest():
    slug = re.sub(r"[^A-Za-z0-9]", "-", os.getcwd())
    files = glob.glob(os.path.join(PROJECTS, slug, "*.jsonl")) or glob.glob(os.path.join(PROJECTS, "*", "*.jsonl"))
    return max(files, key=os.path.getmtime) if files else None


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("path", nargs="?")
    ap.add_argument("--level", choices=LIMIT, default="中")
    for a in ("--since", "--dev-end", "--until", "--date"):
        ap.add_argument(a)
    ap.add_argument("-h", "--help", action="store_true")
    o = ap.parse_args()
    if o.help:
        print(__doc__)
        return 0
    path = o.path or newest()
    if not path or not os.path.exists(path):
        print("找不到工作階段紀錄")
        return 2
    steps, humans, stops, skills = read(path)
    if not steps:
        print("這份紀錄沒有工具呼叫")
        return 2
    day = datetime.date.fromisoformat(o.date) if o.date else max(s.start for s in steps).date()

    def at(v):
        if not v:
            return None
        return datetime.datetime.fromisoformat(v) if "-" in v else datetime.datetime.combine(day, datetime.time.fromisoformat(v))

    def show(x):
        return f"{x:%H:%M}" if x.date() == day else f"{x:%Y-%m-%dT%H:%M}"
    until = at(o.until) or max(s.end for s in steps)
    since = at(o.since)
    if not since:
        loads = starts([t for t in skills if t < until], steps)
        if len(loads) > 1:
            print(f"這份紀錄載入過 {len(loads)} 次技能，中間都有改檔，分不出是同一個需求還是好幾個。用 --since 指定這個需求開始的時間：" + "、".join(map(show, loads)))
            return 2
        edits = [s for s in steps if s.kind == "改檔"]
        since = loads[0] if loads else edits[0].start if edits else steps[0].start
    steps = [s for s in steps if s.end >= since and s.start <= until]
    qa = [s for s in steps if s.kind == "獨立驗收"]
    commits = [s for s in steps if s.name in ("Bash", "PowerShell") and COMMIT.search(s.cmd) and (not qa or s.start < qa[0].start)]
    edits = [s for s in steps if s.kind == "改檔"]
    if o.dev_end:
        dev_end, how = at(o.dev_end), "你指定的"
    elif commits:
        dev_end, how = commits[-1].end, "派獨立驗收前最後一次 commit" if qa else "最後一次 commit"
    elif qa:
        dev_end, how = qa[0].start, "第一次派獨立驗收，之前沒有 commit"
    else:
        dev_end, how = edits[-1].end if edits else None, "最後一次改檔，沒有 commit 也沒派獨立驗收"
    if not dev_end or not since < dev_end <= until:
        print(f"分不出開發和驗收（開始 {show(since)}、結束 {show(until)}）：用 --since、--dev-end 指定")
        return 2

    early = early_tests(steps, since, dev_end)
    before = union(early) - sum(waiting_user(steps, humans, stops, *c) for c in early)
    dev = union([(since, dev_end)]) - waiting_user(steps, humans, stops, since, dev_end) - before
    acc = union([(dev_end, until)]) - waiting_user(steps, humans, stops, dev_end, until) + before
    if acc < 0.5:
        print(f"量到的驗收是 0 分（開發結束＝{how}，{show(dev_end)}）：還沒開始驗收就不用管；已經測過的話是切點不對，用 --dev-end 指定，不能當成沒超過")
        return 2
    limit = max(LIMIT[o.level], dev)
    print(f"開發 {since:%H:%M}～{dev_end:%H:%M}：{dev:.0f} 分｜驗收 {dev_end:%H:%M}～{until:%H:%M}：{acc:.0f} 分（開發的 {acc / max(dev, 1):.1f} 倍）")
    print(f"開發結束＝{how}；不對就用 --dev-end 指定" + (f"。之前就在跑的測試 {before:.0f} 分算進驗收" if before >= 0.5 else ""))
    if qa:
        gap = union([(dev_end, max(qa[0].start, dev_end))])
        print(f"獨立驗收：開發結束後 {gap:.0f} 分才開始，共派 {len(qa)} 次、{union([(s.start, s.end) for s in qa]):.0f} 分")
    else:
        print("獨立驗收：還沒派")
    after = [(s, clip(s.start, s.end, *w)) for w in early + [(dev_end, until)] for s in steps]
    after = [(s, c) for s, c in after if c]
    kinds = {}
    for s, c in after:
        if s.kind != "常駐服務":
            kinds.setdefault(s.kind, {}).setdefault(id(s), []).append(c)
    print("驗收時間花在哪（同時跑的會重疊，加起來會超過總時間）：")
    for k, m in sorted(((k, union([c for v in m.values() for c in v])) for k, m in kinds.items()), key=lambda x: -x[1]):
        if m >= 0.5:
            print(f"  {m:5.1f} 分  {k}（{len(kinds[k])} 次）")
    again = {}
    for s, c in after:
        if s.kind in ("畫面／流程測試", "資料庫整合測試", "升級／回退演練", "打包") and union([c]) >= 0.3:
            again.setdefault(same_work(s), []).append((s, c))
    again = [(k, v) for k, v in again.items() if len({id(s) for s, _ in v}) > 1]
    if again:
        print("跑了不只一次的：")
        for (kind, name), v in sorted(again, key=lambda x: -union([c for _, c in x[1]])):
            print(f"  {union([c for _, c in v]):5.1f} 分  {kind}：{name} × {len({id(s) for s, _ in v})}（{'、'.join(sorted({format(s.start, '%H:%M') for s, _ in v}))}）")
    if acc > limit:
        print(f"🔴 超過上限 {limit:.0f} 分（{o.level}的需求：{LIMIT[o.level]} 分或開發時間，取大的）。先停下來告訴使用者：花在哪、還差什麼、要不要繼續。")
        return 1
    print(f"✅ 還在上限 {limit:.0f} 分內（剩 {limit - acc:.0f} 分）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
