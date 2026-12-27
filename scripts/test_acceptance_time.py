"""acceptance_time.py 的測試：造假的工作階段紀錄，時間都是算得出來的整數分鐘。
用法：python -X utf8 -I test_acceptance_time.py（全部通過 exit 0）"""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.environ.get("ACCEPTANCE_TIME_SCRIPT") or os.path.join(HERE, "acceptance_time.py")
T0 = datetime.datetime(2026, 3, 2, 9, 0)
fail, n = 0, 0


def check(name, ok, info=""):
    global fail
    fail += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n{info}"))


def ts(m):
    return (T0 + datetime.timedelta(minutes=m)).astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def use(m, name, tid, **inp):
    return {"type": "assistant", "timestamp": ts(m), "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def result(m, tid, text="ok"):
    return {"type": "user", "timestamp": ts(m), "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}}


def done(m, task):
    return {"type": "queue-operation", "timestamp": ts(m), "content": f"<task-notification>\n<task-id>{task}</task-id>\n<status>completed</status></task-notification>"}


def call(a, b, name, tid, **inp):
    return [use(a, name, tid, **inp), result(b, tid)]


def run(rows, *args):
    global n
    n += 1
    p = os.path.join(tempfile.gettempdir(), f"acc_time_{os.getpid()}_{n}.jsonl")
    with open(p, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in sorted(rows, key=lambda r: r["timestamp"]))
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", SCRIPT, p, *args], capture_output=True)
    os.remove(p)
    return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")


def minutes(out, kind):
    m = re.search(r"([\d.]+) 分  " + re.escape(kind) + "（", out)
    return float(m.group(1)) if m else None


DEV = [use(0, "Skill", "s", skill="agile-crew"), result(0, "s"), *call(1, 2, "Edit", "e1", file_path="a.ts"),
       *call(19, 20, "Bash", "c1", command="git add -A && git commit -m x", description="Commit")]

# 開發 20 分；20～40 兩件同時跑（10 分重疊）；25 派獨立驗收、35 回來
rows = DEV + [
    *call(20, 30, "Bash", "p1", command="npx playwright test a.spec.ts", description="Run flows"),
    use(25, "Agent", "q", description="QA 獨立驗收", prompt="x"), result(25, "q", "launched. agentId: abcdef123456"), done(35, "abcdef123456"),
    *call(36, 40, "Bash", "p2", command="npx playwright test a.spec.ts", description="Run flows again"),
]
rc, out = run(rows)
check("開發、驗收各幾分鐘", "：20 分｜驗收" in out and "：20 分（開發的 1.0 倍）" in out, out)
check("沒超過上限 → 結束碼 0", rc == 0 and "還在上限 30 分內" in out, out)
check("獨立驗收等多久才開始、花多久（算到回報）", "5 分才開始，共派 1 次、10 分" in out and minutes(out, "獨立驗收") == 10, out)
check("同一支測試跑兩次會列出來", "a.spec.ts × 2" in out and minutes(out, "畫面／流程測試") == 14, out)

rc, out = run(rows + call(40, 55, "Bash", "p3", command="docker build -t x .", description="Build"))
check("超過上限 → 結束碼 1，叫人停下來", rc == 1 and "🔴 超過上限 30 分" in out, out)
rc, out = run(rows + call(40, 55, "Bash", "p3", command="docker build -t x .", description="Build"), "--level", "大")
check("級別不同、上限不同", rc == 0 and "還在上限 60 分內" in out, out)

# 背景工作算到完成通知；開發站一直開著不算；「等它跑完」另外列
rows = DEV + [
    use(20, "Bash", "b1", command="npx next dev -p 3000", description="Start dev site", run_in_background=True), result(20, "b1", "running in background with ID: devdevdev1"),
    use(20, "Bash", "b2", command="python make_package.py", description="Package", run_in_background=True), result(20, "b2", "running in background with ID: packpack1"), done(26, "packpack1"),
    *call(21, 25, "Bash", "w", command="tail out.log", description="Wait for the build"),
]
rc, out = run(rows)
check("背景打包算到完成通知", minutes(out, "打包") == 6, out)
check("開發站不列進花費", "起測試環境" not in out and "常駐" not in out, out)
check("等待另外列", minutes(out, "等待") == 4, out)

# 複驗：同一個子代理第二次派工，算到它第二次回報
rows = DEV + [
    use(20, "Agent", "q", description="QA 驗收", prompt="x"), result(20, "q", "agentId: abcdef123456"), done(28, "abcdef123456"),
    use(30, "SendMessage", "m", to="abcdef123456", summary="看差異", message="x"), result(30, "m"), done(33, "abcdef123456"),
]
rc, out = run(rows)
check("複驗也算獨立驗收，兩段分開算（8＋3）", minutes(out, "獨立驗收") == 11 and "共派 2 次" in out, out)

# 等使用者回覆的空檔不算
rows = DEV + [
    *call(20, 25, "Bash", "p1", command="npx vitest run", description="Unit tests"),
    {"type": "system", "subtype": "stop_hook_summary", "timestamp": ts(25)},
    {"type": "user", "timestamp": ts(85), "origin": {"kind": "human"}, "message": {"content": "好"}},
    *call(85, 90, "Bash", "p2", command="npx vitest run x.test.ts", description="Unit tests"),
]
rc, out = run(rows)
check("等使用者一小時不算進驗收", "：10 分（開發的 0.5 倍）" in out, out)

# ── 獨立驗收找到的：會把驗收量成 0 分、給 ✅ 的情況 ──
START = [use(0, "Skill", "s", skill="agile-crew"), result(0, "s"), *call(1, 60, "Edit", "e1", file_path="a.ts")]
rc, out = run(START + [
    use(60, "Agent", "q", description="QA 獨立驗收", prompt="x"), result(60, "q", "agentId: abcdef123456"), done(75, "abcdef123456"),
    *call(76, 100, "Bash", "p", command="bash sim_apply.sh", description="Drill"), *call(100, 101, "Bash", "c", command="git commit -m x", description="Commit"),
    *call(170, 180, "Write", "w", file_path="紀錄.md")])
check("commit 之前就派獨立驗收、最後才寫紀錄：驗收 120 分，不是 0", rc == 1 and "：60 分｜驗收" in out and "：120 分（" in out, out)
rc, out = run([START[0], START[1], *call(1, 10, "Edit", "e1", file_path="a.ts"), *call(10, 50, "Bash", "p1", command="npx playwright test", description="Flows"),
               *call(52, 95, "Bash", "p2", command="npx playwright test", description="Flows"), *call(95, 96, "Bash", "c", command="git commit -m x", description="Commit")], "--level", "小")
check("不派獨立驗收、測完才 commit：測的 85 分算驗收", rc == 1 and "：85 分（" in out and "算進驗收" in out and minutes(out, "畫面／流程測試") == 83, out)
again = START + [*call(60, 61, "Bash", "c", command="git commit -m x", description="Commit"), use(118, "Skill", "s2", skill="agile-crew"), result(118, "s2"),
                 *call(119, 120, "Edit", "e2", file_path="b.ts"), *call(120, 128, "Bash", "p", command="npx vitest run", description="Unit tests")]
rc, out = run(again)
check("中途又載入一次技能：不猜，列出兩個時間", rc == 2 and "09:00、10:58" in out, out)
rc, out = run(again, "--since", "09:00")
check("指定開始時間就算得出來", rc in (0, 1) and "09:00～" in out, out)
rc, out = run(again, "--since", "2026-03-02T09:00")
check("跨日的寫法也收", rc in (0, 1) and "09:00～" in out, out)
rc, out = run(START[:1] + [use(0.5, "Skill", "s3", skill="agile-crew"), result(0.5, "s3")] + START[1:] + call(60, 90, "Bash", "p", command="npx vitest run", description="Unit tests"))
check("兩次載入之間沒改檔 → 當成同一次", rc == 0 and "：30 分（" in out, out)
rc, out = run(DEV)
check("量到 0 分 → 結束碼 2，不給 ✅", rc == 2 and "✅" not in out and "0 分" in out, out)
rc, out = run([DEV[0], DEV[1], *call(1, 5, "Edit", "e1", file_path="a.ts"), *call(5, 7, "Bash", "u", command="npx vitest run", description="Unit tests"),
               *call(7, 19, "Edit", "e2", file_path="a.ts"), *DEV[4:], *call(20, 30, "Bash", "p", command="npx vitest run", description="Unit tests")])
check("邊寫邊跑的短測試（不到 3 分）還是開發", "：20 分｜驗收" in out and "：10 分（" in out, out)

rc, out = run(DEV[:2])
check("分不出開發和驗收 → 結束碼 2，不印假的數字", rc == 2 and "分不出" in out, out)
rc, out = run(rows, "--dev-end", "09:10")
check("可以自己指定開發結束時間", "09:00～09:10" in out, out)
print(f"failures: {fail}")
sys.exit(1 if fail else 0)
