"""stop_gate.py（回顧＋專案紀錄合成一個 Stop 入口）的情境測試。

python -I ~/.claude/skills/agile-crew/hooks/test_stop_gate.py
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stop_gate.py")
TMP = tempfile.mkdtemp(prefix="sg_test_", dir=os.path.expanduser("~"))   # hook 不看 AppData 底下的改檔
WORK, CODE, LOCAL = (os.path.join(TMP, x) for x in ("work", "code", "local"))
OLD = datetime.datetime(2020, 1, 1).timestamp()
REC = os.path.join(WORK, "G", "甲官網", "record.md")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


write(os.path.join(WORK, "index.md"), "| G | 甲官網 | [紀錄](G/甲官網/record.md) |\n")
write(REC, f"# 甲\n\n## 基本資料\n\n| 項目 | 內容 |\n|---|---|\n| 程式碼 | `{os.path.join(CODE, 'alpha')}` |\n")
os.makedirs(os.path.join(CODE, "alpha", ".git"))
write(os.path.join(LOCAL, "config.json"), json.dumps(
    {"project_index": os.path.join(WORK, "index.md"), "work_root": WORK, "code_root": CODE}))
T0 = datetime.datetime(2026, 11, 1, 1, 0, tzinfo=datetime.timezone.utc)
A = os.path.join(CODE, "alpha", "App.java")
_n = [0]


def ev(m, **kw):
    _n[0] += 1
    d = {"uuid": f"u{_n[0]}", "sessionId": "s", "isSidechain": False, "cwd": os.path.join(CODE, "alpha"),
         "timestamp": (T0 + datetime.timedelta(minutes=m)).isoformat().replace("+00:00", "Z")}
    d.update(kw)
    return d


def ask(m):
    return ev(m, type="user", origin={"kind": "human"}, message={"role": "user", "content": "改一下"})


def tool(m, name, inp):
    return ev(m, type="assistant", message={"role": "assistant", "content": [
        {"type": "tool_use", "id": f"t{_n[0] + 1}", "name": name, "input": inp}]})


def edit(m, p):
    return tool(m, "Edit", {"file_path": p, "old_string": "a", "new_string": "b"})


def retro(m, cell):
    return tool(m, "Edit", {"file_path": os.path.join(LOCAL, "retro-log.md"), "old_string": "| 日期 |\n",
                            "new_string": f"| 日期 |\n| 2026-11-01 | {cell} | 糾正 0 |\n"})


def push(m):
    return tool(m, "Bash", {"command": "git push origin main"})


def stop(m):
    return ev(m, type="system", subtype="stop_hook_summary")


def fb(m, text):   # 真實順序：Stop hook feedback 在 stop_hook_summary 前面
    return ev(m, type="user", message={"role": "user", "content": "Stop hook feedback:\n" + text})


def run(events, active=False, bg=False):
    p = os.path.join(TMP, "s.jsonl")
    with open(p, "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
    os.utime(REC, (OLD, OLD))
    env = dict(os.environ, AGILE_CREW_LOCAL=LOCAL, RECORD_GATE_DEBUG="1")
    env.pop("AGILE_CREW_NO_BG", None)
    if not bg:
        env["AGILE_CREW_NO_BG"] = "1"      # 背景記耗時只在專門的案例才真的跑
    r = subprocess.run([sys.executable, "-I", HOOK], capture_output=True,
                       input=json.dumps({"transcript_path": p, "stop_hook_active": active}).encode(), env=env)
    if r.stderr.strip():
        print("   stderr:", r.stderr.decode("utf-8", "replace")[-500:])
    out = r.stdout.decode("utf-8", "replace").strip()
    return json.loads(out).get("reason", "") if out else None


RETRO_MARK = "團隊回顧"
REC_MARK = "專案紀錄還沒更新"
cases = [
    ("沒交付：放行", [ask(0), edit(1, A)], None, None),
    ("push＋紀錄有更新、沒回顧：只要回顧", [ask(0), edit(1, A), edit(2, REC), push(3)], [RETRO_MARK], [REC_MARK]),
    ("回顧寫甲官網、紀錄沒更新、沒有 push：只要紀錄", [ask(0), retro(1, "甲官網 修正")], [REC_MARK], [RETRO_MARK]),
    ("push、沒回顧、沒紀錄：兩個都要（合成一個理由）", [ask(0), edit(1, A), push(2)], [RETRO_MARK, REC_MARK], []),
    ("push＋紀錄＋回顧：放行", [ask(0), edit(1, A), edit(2, REC), push(3), retro(4, "甲官網 修正")], None, None),
    ("續跑、這一段已被兩個檢查擋過：放行（不會卡死）",
     [ask(0), edit(1, A), push(2), fb(3, "還沒做團隊回顧…專案紀錄還沒更新"), stop(3), retro(4, "甲官網 修正")], "active", None),
    ("續跑：回顧 hook 逼出來的補寫回顧寫甲官網、紀錄沒更新 → 只擋紀錄一次",
     [ask(0), fb(1, "這個工作階段在最後一次 git push 之後還沒做團隊回顧"), stop(1), retro(2, "甲官網 補寫")],
     "active-block", [REC_MARK]),
    ("api-request-blob 重放的舊 push 不會逼出回顧", [ask(0), edit(1, A), edit(2, REC), push(3), retro(4, "甲官網 修正"),
                                             {"type": "api-request-blob", "message": {"role": "assistant", "content": [
                                                 {"type": "tool_use", "name": "Bash", "input": {"command": "git push"}}]}}],
     None, None),
]
fail = 0
for name, events, want, not_want in cases:
    act = want in ("active", "active-block")
    if want == "active-block":
        want, not_want = not_want, [RETRO_MARK]
    got = run(events, active=act)
    if want in (None, "active"):
        ok = got is None
    else:
        ok = got is not None and all(w in got for w in want) and not any(w in got for w in not_want or [])
    fail += not ok
    print("PASS" if ok else "FAIL", name, "→", "放行" if got is None else got[:80].replace("\n", " "))
bad = subprocess.run([sys.executable, "-I", HOOK], input=b"oops", capture_output=True)
ok = bad.returncode == 0 and not bad.stdout.strip()
fail += not ok
print("PASS" if ok else "FAIL", "壞掉的輸入放行")

# 收尾順手在背景記這一輪的耗時（round_time.py --log-session）：真的跑一次，等它把結果寫進 round-times.tsv
import time  # noqa: E402
SIDE = os.path.join(LOCAL, "round-times.tsv")
write(os.path.join(LOCAL, "retro-log.md"), "# 回顧\n\n## 回顧紀錄（最新在最上面）\n\n| 日期 | 專案／這輪 | 指標摘要 |\n|---|---|---|\n"
      "| 2026-11-01 | 甲官網 修正 | 糾正 0 |\n")
done = [ask(0), edit(1, A), edit(2, REC), push(3), retro(4, "甲官網 修正")]
tid = done[-1]["message"]["content"][0]["id"]
got = run(done, bg=True)
line = ""
for _ in range(60):
    if os.path.exists(SIDE):
        with open(SIDE, encoding="utf-8") as f:
            line = next((l for l in f if l.rstrip("\n").endswith("\t" + tid)), "")
        if line:
            break
    time.sleep(0.5)
ok = got is None and line.startswith("2026-11-01\t甲官網 修正\t開發 ")
fail += not ok
print("PASS" if ok else "FAIL", "寫了回顧列 → 背景記下這一輪的耗時、不影響放行 →", line.strip() or "(沒寫出來)")
before = os.path.getsize(SIDE) if os.path.exists(SIDE) else -1
run(done, bg=True)
time.sleep(3)
ok = os.path.exists(SIDE) and os.path.getsize(SIDE) == before
fail += not ok
print("PASS" if ok else "FAIL", "已經記過的回顧列：再停一次不重跑、不重複記")
os.remove(SIDE)
run([ask(0), edit(1, A), edit(2, REC)], bg=True)
time.sleep(3)
ok = not os.path.exists(SIDE)
fail += not ok
print("PASS" if ok else "FAIL", "沒寫回顧列的工作階段：不啟動背景程序（對照組）")

# 要不要啟動背景程序的判斷本身（上面三項看的是結果：多啟動一次結果也一樣，所以判斷另外驗）
os.environ["AGILE_CREW_LOCAL"] = LOCAL
os.environ.pop("AGILE_CREW_NO_BG", None)
sys.path.insert(0, os.path.dirname(HOOK))
import stop_gate as SG  # noqa: E402
import transcript as TR  # noqa: E402


def events_of(evs):
    p = os.path.join(TMP, "u.jsonl")
    with open(p, "w", encoding="utf-8") as f:
        for e in evs:
            f.write(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
    return TR.session_events(p, results=False), p


evs, p = events_of(done)
ok = SG.round_time_pending(evs, "") == [tid] and SG.round_time_pending(evs, f"2026-11-01\t甲官網 修正\t開發 0.1h\t{tid}\n") == [] \
    and SG.round_time_pending(evs, f"-\t\tskip\t{tid}\n") == []
fail += not ok
print("PASS" if ok else "FAIL", "判斷：回顧列還沒記過才算待記；記過（含只是改字的標記）就不算", SG.round_time_pending(evs, ""))
evs, p = events_of([ask(0), edit(1, A), edit(2, REC)])
ok = SG.round_time_pending(evs, "") == [] and SG.log_round_time(evs, p) is False
fail += not ok
print("PASS" if ok else "FAIL", "判斷：沒寫回顧列 → 沒有待記的、不啟動背景程序")
os.environ["AGILE_CREW_NO_BG"] = "1"
evs, p = events_of(done)
ok = SG.log_round_time(evs, p) is False
fail += not ok
print("PASS" if ok else "FAIL", "判斷：設了 AGILE_CREW_NO_BG 就不啟動（測試、回放用）")
shutil.rmtree(TMP, ignore_errors=True)
print("failures:", fail)
sys.exit(1 if fail else 0)
