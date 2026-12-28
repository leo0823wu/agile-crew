"""session_gate.py（交接脫離、對話長度收尾檢查，L-282）的情境測試。

python -X utf8 -I ~/.claude/skills/agile-crew/hooks/test_session_gate.py
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="sesg_test_")
LOCAL = os.path.join(TMP, "local")
os.makedirs(LOCAL)
os.environ["AGILE_CREW_LOCAL"] = LOCAL
os.environ["AGILE_CREW_NO_BG"] = "1"
sys.path.insert(0, HERE)
import session_gate as G  # noqa: E402
import transcript as T  # noqa: E402

T0 = datetime.datetime(2026, 12, 1, 1, 0, tzinfo=datetime.timezone.utc)
_n = [0]
fails = []


def cfg(d):
    with open(os.path.join(LOCAL, "config.json"), "w", encoding="utf-8") as f:
        json.dump({} if d is None else {"session_gate": d}, f)


def ev(**kw):
    _n[0] += 1
    d = {"uuid": "u%d" % _n[0], "sessionId": "s", "isSidechain": False, "cwd": TMP,
         "timestamp": (T0 + datetime.timedelta(minutes=_n[0])).isoformat().replace("+00:00", "Z")}
    d.update(kw)
    return d


def human(text="做這個"):
    return ev(type="user", origin={"kind": "human"}, message={"role": "user", "content": text})


def tool(name, inp, ctx=1000):
    return ev(type="assistant", message={"role": "assistant", "model": "claude-opus-5-5", "content": [
        {"type": "tool_use", "id": "t%d" % (_n[0] + 1), "name": name, "input": inp}],
        "usage": {"input_tokens": 10, "cache_creation_input_tokens": 0, "cache_read_input_tokens": ctx - 10}})


def reply(ctx):
    return ev(type="assistant", message={"role": "assistant", "model": "claude-opus-5-5",
                                         "content": [{"type": "text", "text": "好了"}],
                                         "usage": {"input_tokens": 10, "cache_creation_input_tokens": 0,
                                                   "cache_read_input_tokens": ctx - 10}})


def fb(text):
    return ev(type="user", message={"role": "user", "content": "Stop hook feedback:\n" + text})


START = "mcp__ccd_session__start_session"
DETACH = "mcp__ccd_session_mgmt__detach_session"
HANDOFF = {"title": "接手", "prompt": "交接單：C:/x/record.md\n下一步…", "initiation": "user_asked"}


def run(lines, name):
    p = os.path.join(TMP, name + ".jsonl")
    with open(p, "w", encoding="utf-8") as f:
        for d in lines:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    return p, G.check(T.session_events(p, results=False), p)


def expect(name, lines, has=(), hasnt=()):
    _, r = run(lines, name)
    r = r or ""
    ok = all(h in r for h in has) and not any(h in r for h in hasnt) and (bool(has) or not r)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  → " + r[:160]))
    if not ok:
        fails.append(name)


LONG1 = "（對話長度收尾檢查 1）"
LONG2 = "（對話長度收尾檢查 2）"
cfg(None)
expect("交接沒脫離 → 擋", [human(), tool(START, HANDOFF), reply(5000)], has=[G.MARK_DETACH])
expect("交接有脫離 → 放行", [human(), tool(START, HANDOFF), tool(DETACH, {"session_id": "x"}), reply(5000)])
expect("擋過一次 → 放行", [human(), tool(START, HANDOFF), reply(5000), fb(G.DETACH_282.format(mark=G.MARK_DETACH)), reply(5000)])
expect("非交接（分工）開的不管", [human(), tool(START, {"title": "a", "prompt": "幫我查 X"}), reply(5000)])
expect("脫離後又交接一次沒脫離 → 擋", [human(), tool(START, HANDOFF), tool(DETACH, {"session_id": "x"}), human(),
                                       tool(START, HANDOFF), reply(5000)], has=[G.MARK_DETACH])
expect("子代理裡的 start_session 不算", [human(), reply(5000)])
expect("29 萬 → 不擋", [human(), tool("Read", {"file_path": "a"}, 290000), reply(290000)])
expect("31 萬 → 擋第 1 段", [human(), tool("Read", {"file_path": "a"}, 310000), reply(310000)], has=[LONG1, "31 萬"])
expect("31 萬、第 1 段擋過 → 放行", [human(), reply(305000), fb("x" + LONG1), reply(310000)])
expect("41 萬、只擋過第 1 段 → 擋第 2 段", [human(), reply(305000), fb("x" + LONG1), reply(410000)], has=[LONG2], hasnt=[LONG1])
expect("31 萬、這一輪已交接並脫離 → 放行", [human(), tool(START, HANDOFF), tool(DETACH, {"session_id": "x"}), reply(310000)])
expect("31 萬、上一輪交接過、這一輪新的事 → 擋", [human(), tool(START, HANDOFF), tool(DETACH, {"session_id": "x"}),
                                                human("另一件"), reply(310000)], has=[LONG1])
expect("兩條一起擋，第二條標記在 4000 字後也讀得到", [human(), reply(305000), fb("甲" * 4500 + LONG1), reply(310000)])
cfg(False)
expect("設定 false → 全關", [human(), tool(START, HANDOFF), reply(310000)])
cfg({"long": False})
expect("只關長度 → 仍擋脫離", [human(), tool(START, HANDOFF), reply(310000)], has=[G.MARK_DETACH], hasnt=[LONG1])
cfg({"ctx": 400000})
expect("門檻改 40 萬 → 31 萬不擋", [human(), reply(310000)])
cfg({"ctx": "30萬"})
expect("設定值打錯 → 用預設、脫離檢查照樣有效", [human(), tool(START, HANDOFF), reply(5000)], has=[G.MARK_DETACH])
expect("設定值打錯 → 長度檢查用預設 30 萬", [human(), reply(310000)], has=[LONG1])
cfg(None)
expect("派工內文只是提到交接單 → 不算交接", [human(), tool(START, {"title": "a", "prompt": "查 X，做完把交接單更新一下，不用脫離"}), reply(5000)])
expect("「不要動交接單。回報格式：」不算交接", [human(), tool(START, {"title": "a", "prompt": "不要動交接單。回報格式：三行"}), reply(5000)])
expect("寫「交接單路徑：」也算交接", [human(), tool(START, {"title": "a", "prompt": "先讀交接單路徑：C:/x.md"}), reply(5000)], has=[G.MARK_DETACH])

# 子代理紀錄裡的 start_session 不算（side=True）
p, _ = run([human(), reply(5000)], "side")
os.makedirs(p[:-6] + "/subagents")
with open(p[:-6] + "/subagents/agent-1.jsonl", "w", encoding="utf-8") as f:
    f.write(json.dumps(tool(START, HANDOFF)) + "\n")
r = G.check(T.session_events(p, results=False), p)
print(("PASS " if not r else "FAIL ") + "子代理檔裡的交接不算")
if r:
    fails.append("side")

# 整條 Stop hook 跑一次：擋下時輸出 decision=block 且帶標記；續跑（帶回饋）時這條不再擋
p, _ = run([human(), tool(START, HANDOFF), reply(5000)], "e2e")
out = subprocess.run([sys.executable, "-X", "utf8", "-I", os.path.join(HERE, "stop_gate.py")],
                     input=json.dumps({"transcript_path": p, "session_id": "s"}).encode("utf-8"),
                     capture_output=True, env=dict(os.environ)).stdout.decode("utf-8")
ok = '"block"' in out and G.MARK_DETACH in out
print(("PASS " if ok else "FAIL ") + "stop_gate 整條：擋下帶標記")
if not ok:
    fails.append("e2e1 " + out[:200])
p, _ = run([human(), tool(START, HANDOFF), reply(5000), fb(G.DETACH_282.format(mark=G.MARK_DETACH)), reply(5000)], "e2e2")
out = subprocess.run([sys.executable, "-X", "utf8", "-I", os.path.join(HERE, "stop_gate.py")],
                     input=json.dumps({"transcript_path": p, "session_id": "s", "stop_hook_active": True}).encode("utf-8"),
                     capture_output=True, env=dict(os.environ)).stdout.decode("utf-8")
ok = G.MARK_DETACH not in out
print(("PASS " if ok else "FAIL ") + "stop_gate 整條：續跑不再擋")
if not ok:
    fails.append("e2e2 " + out[:200])

shutil.rmtree(TMP, ignore_errors=True)
print("問題 %d 項" % len(fails))
print("failures:", len(fails))      # run_tests.py 認這一行
sys.exit(1 if fails else 0)
