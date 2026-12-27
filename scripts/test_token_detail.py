"""token_detail.py 的測試：用暫存的假紀錄檔，不碰真實資料。
執行：python -X utf8 -I test_token_detail.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import token_detail as td  # noqa: E402

M = "claude-opus-5-5"
RECORD = td.RECORD_FILES[0] + ".md"


def asst(mid, ts, read=0, write=0, out=0, tools=(), model=M):
    content = [{"type": "tool_use", "id": tid, "name": name, "input": inp} for tid, name, inp in tools]
    return json.dumps({"type": "assistant", "timestamp": ts,
                       "message": {"id": mid, "model": model, "content": content,
                                   "usage": {"input_tokens": 0, "cache_read_input_tokens": read,
                                             "cache_creation_input_tokens": write, "output_tokens": out}}}, ensure_ascii=False)


def user(text, ts):
    return json.dumps({"type": "user", "timestamp": ts, "message": {"content": text}}, ensure_ascii=False)


def result(tid, text, ts):
    return json.dumps({"type": "user", "timestamp": ts,
                       "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}}, ensure_ascii=False)


def main():
    fails = []

    def check(name, cond, got=None):
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else "｜實際：%r" % (got,)))
        if not cond:
            fails.append(name)

    with tempfile.TemporaryDirectory() as root:
        proj = os.path.join(root, "proj")
        os.makedirs(os.path.join(proj, "s1", "subagents"))
        D = "2030-01-07T"
        lines = [
            user("幫我改一個功能", D + "01:00:00Z"),
            # 第一則：開場寫入 10 萬（不算整段重寫），載入技能
            asst("m1", D + "01:00:05Z", write=100000, tools=[("t1", "Skill", {"skill": "agile-crew"})]),
            result("t1", "ok", D + "01:00:06Z"),
            # 兩個動作併送：讀專案紀錄（技能與紀錄，1000 字）＋指令（工作本身，3000 字）
            asst("m2", D + "01:00:10Z", read=100000, tools=[("t2", "Read", {"file_path": "docs/" + RECORD}),
                                                            ("t3", "Bash", {"command": "git status"})]),
            result("t2", "紀" * 1000, D + "01:00:11Z"),
            result("t3", "x" * 3000, D + "01:00:11Z"),
            # 單一動作：改檔（動手了，從這一則起不再算動手前）；之後再讀的 5000 字不算
            asst("m3", D + "01:00:20Z", read=100000, tools=[("t4", "Edit", {"file_path": "src/a.java"})]),
            result("t4", "y" * 500, D + "01:00:21Z"),
            # 子工作階段回報把它叫醒，距上一步 2 小時，20 萬整段重寫
            user("<side-sessions-event>None of the sessions you started is working now</side-sessions-event>", D + "03:00:30Z"),
            asst("m4", D + "03:00:31Z", read=0, write=200000, out=100),
            # 自動壓縮後接續
            user("This session is being continued from a previous conversation that ran out of context.", D + "03:10:00Z"),
            asst("m5", D + "03:10:05Z", read=50000, write=1000, out=10),
            # 視窗外的不算
            user("隔週的事", "2030-01-20T01:00:00Z"),
            asst("m9", "2030-01-20T01:00:05Z", read=900000, tools=[("t9", "Bash", {"command": "ls"})]),
        ]
        with open(os.path.join(proj, "s1.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        with open(os.path.join(proj, "s1", "subagents", "a.jsonl"), "w", encoding="utf-8") as f:
            f.write(asst("s1", D + "02:00:00Z", write=1000000, model="claude-sonnet-5-5") + "\n")
        with open(os.path.join(proj, "s1", "subagents", "b.jsonl"), "w", encoding="utf-8") as f:
            f.write(asst("s2", D + "02:00:00Z", write=1000000, model=M) + "\n")

        lo, hi = "2030-01-06T16:00:00", "2030-01-13T16:00:00"
        future = td.epoch("2030-01-10T00:00:00")      # 紀錄檔的修改時間要落在那一週之後，不然會被當成舊檔略過
        touch = lambda: [os.utime(os.path.join(d, f), (future, future)) for d, _, fs in os.walk(root) for f in fs]
        touch()
        S = td.collect(lo, hi, root)
        check("主對話呼叫 5 次（視窗外的不算）", S["calls"] == 5, S["calls"])
        check("有用工具的呼叫 3 次、其中單一動作 2 次", (S["tool_calls"], S["single"]) == (3, 2), (S["tool_calls"], S["single"]))
        check("整段重寫 1 次（開場那次不算）、寫入費 1.6 美元（20 萬 × 8）",
              S["rewrite_n"] == 1 and abs(S["rewrite"] - 1.6) < 1e-6, (S["rewrite_n"], S["rewrite"]))
        check("被叫醒 1 輪、其中閒置超過 1 小時 1 輪", S["trig_n"][td.TRIGGER_NAMES["side-sessions-event"]] == 1 and S["wake_idle_n"] == 1,
              (dict(S["trig_n"]), S["wake_idle_n"]))
        check("自動壓縮 1 次", S["compact"] == 1, S["compact"])
        check("子代理 2 個：便宜模型 4 美元、同級模型 8 美元",
              S["sub_n"] == 2 and abs(S["sub"]["claude-sonnet-5-5"] - 4) < 1e-6 and abs(S["sub"][M] - 8) < 1e-6, dict(S["sub"]))
        check("動手前讀的：技能與紀錄 1002 字、工作本身 3000 字（改檔之後的不算）",
              (S["skill_over"], S["skill_work"]) == (1002, 3000), (S["skill_over"], S["skill_work"]))
        check("載入技能的回合 1 輪", len(S["skill_turns"]) == 1, S["skill_turns"])
        want = (100000 * 8 + 100000 * .2 * 2 + 200000 * 8 + 100 * 20 + 50000 * .2 + 1000 * 8 + 10 * 20) / 1e6
        check("主對話金額照牌價算", abs(S["main"] - want) < 1e-6, (S["main"], want))

        text = "\n".join(td.section(lo, hi, root))
        check("報表一節有七個重點", all(k in text for k in ("一次只做一個動作", "整段重寫", "被子工作階段回報叫醒", "自動壓縮", "子代理", "動手前讀進來的", "這一輪是誰觸發的")))
        check("單一動作占比 67%", "**67%**" in text, text[:400])

        # 對照組：把兩個動作併送的那一則拆成一則一個，單一動作要從 2 次變 4 次
        lines2 = [ln for ln in lines]
        lines2[3] = asst("m2", D + "01:00:10Z", read=100000, tools=[("t2", "Read", {"file_path": "docs/" + RECORD})])
        lines2.insert(4, asst("m2b", D + "01:00:10Z", read=100000, tools=[("t3", "Bash", {"command": "git status"})]))
        with open(os.path.join(proj, "s1.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines2) + "\n")
        touch()
        S2 = td.collect(lo, hi, root)
        check("對照組：拆開送之後單一動作 4 次、呼叫 6 次", (S2["single"], S2["calls"]) == (4, 6), (S2["single"], S2["calls"]))

        check("沒有紀錄的期間：不出錯", "沒有使用紀錄" in "\n".join(td.section("2031-01-01", "2031-01-02", root)))
        check("觸發來源：系統提醒後面接使用者的話算使用者打字",
              td.trigger("<system-reminder>x</system-reminder>\n幫我看一下") == "使用者打字")
        check("觸發來源：交接開場", td.trigger("交接單：docs/" + RECORD + "\n...") == "交接開場")
        check("觸發來源：使用者貼上的內容算使用者打字", td.trigger('<pasted_content id="a">x</pasted_content>') == "使用者打字")

    print("\n%s（%d 項失敗）" % ("全部通過" if not fails else "有失敗", len(fails)))
    print("failures:", len(fails))      # run_tests.py 認這一行
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
