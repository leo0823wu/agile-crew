"""lang_gate.py（收尾語言檢查）的情境測試：用臨時的假本地資料夾跑，不碰真的設定。

python -I ~/.claude/skills/agile-crew/hooks/test_lang_gate.py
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
HOOK = os.path.join(HERE, "lang_gate.py")
STOP = os.path.join(HERE, "stop_gate.py")
TMP = tempfile.mkdtemp(prefix="lg_test_", dir=os.path.expanduser("~"))
LOCAL = os.path.join(TMP, "local")
OFF = os.path.join(TMP, "off")          # 沒設語言的本地資料夾
os.makedirs(LOCAL)
os.makedirs(OFF)
with open(os.path.join(LOCAL, "config.json"), "w", encoding="utf-8") as f:
    json.dump({"lang_gate": {"language": "zh-Hant", "language_name": "繁體中文",
                             "skip_if_asked": ["英文版", "in English"]}}, f, ensure_ascii=False)
with open(os.path.join(OFF, "config.json"), "w", encoding="utf-8") as f:
    json.dump({"record_gate": {"enabled": False}}, f)

T0 = datetime.datetime(2026, 12, 10, 1, 0, tzinfo=datetime.timezone.utc)
_n = [0]

# ---------------------------------------------------------------- 三則主要的回覆
EN = ("I've finished the language check. The stop hook now reads the last reply and blocks it when most of the "
      "text is English, so the next answer will be rewritten. Let me know if you want me to tune the thresholds.")
ZH = ("語言檢查做好了：收尾 hook 會讀這一輪最後一則回覆，英文比中文多就擋下來要求重寫。"
      "測試三種回覆都照預期，`check_shareable.py` 也是 0 行。")
ZH_CODE = """改好了，這是新的判斷函式（英文註解是程式碼的一部分）。

```python
def is_foreign(text, cfg):
    # Now we strip the code blocks and the paths, then we count the words that are left in the text.
    # If the ratio of the target script is lower than the threshold, we treat the reply as English.
    target, words, stop = measure(text, cfg)
    if words < cfg["min_words"] or stop < cfg["min_stop"]:
        return False  # too short to judge, so we let it pass
    return target / (target + words) < cfg["min_ratio"]
```

跑測試的指令在下面。

```powershell
python -X utf8 -I D:/tools/agile-crew/hooks/test_lang_gate.py --verbose --all-the-cases
```

`D:\\tools\\agile-crew-local\\config.json` 的 `lang_gate` 要設 `language`。"""


def ev(m, **kw):
    _n[0] += 1
    d = {"uuid": f"u{_n[0]}", "sessionId": "s", "isSidechain": False, "cwd": TMP,
         "timestamp": (T0 + datetime.timedelta(minutes=m)).isoformat().replace("+00:00", "Z")}
    d.update(kw)
    return d


def ask(m, text="幫我改一下"):
    return ev(m, type="user", origin={"kind": "human"}, message={"role": "user", "content": text})


def say(m, text, model="claude-opus-5-5"):
    return ev(m, type="assistant", message={"role": "assistant", "model": model,
                                            "content": [{"type": "text", "text": text}]})


def tool(m):
    return ev(m, type="assistant", message={"role": "assistant", "content": [
        {"type": "tool_use", "id": f"t{_n[0] + 1}", "name": "Bash", "input": {"command": "ls"}}]})


def fb(m, text):
    return ev(m, type="user", message={"role": "user", "content": "Stop hook feedback:\n" + text})


def run(events, hook=HOOK, local=LOCAL, last=None, active=False):
    p = os.path.join(TMP, "s.jsonl")
    with open(p, "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
    data = {"transcript_path": p, "stop_hook_active": active}
    if last is not None:
        data["last_assistant_message"] = last
    r = subprocess.run([sys.executable, "-I", hook], capture_output=True, input=json.dumps(data).encode(),
                       env=dict(os.environ, AGILE_CREW_LOCAL=local))
    if r.stderr.strip():
        print("   stderr:", r.stderr.decode("utf-8", "replace")[-400:])
    out = r.stdout.decode("utf-8", "replace").strip()
    return json.loads(out).get("reason", "") if out else None


REWRITE = "回覆要用繁體中文，請重寫"
NARR = "則過程說明是英文"
QUOTE_ERR = ("推送失敗，錯誤訊息：\n\nremote: The project you were looking for could not be found or you don't have "
             "permission to view it.\nfatal: repository not found and the connection to the server was closed by "
             "the remote end.\n\n要先確認 VPN 有連上公司網段再推。")
BLOCKQUOTE = ("Claude Code 文件的原文是這樣寫的。\n> The Stop hook runs when the main agent has finished responding and "
              "it can block the stop so that the agent keeps working on the task.\n所以擋下來之後 Claude 會接著回覆。")
MIXED_EN = ("Now the list template: merge 分類 into the 名稱 column, wrap 商品名稱 in a div, pin the 操作 column, "
            "move 「複製這一筆」 to the edit page, and give 刪除 the danger style.")
ZH_TECH = ("測試機的 docker compose 已經換成新的 image tag，container 是 Up (healthy)，"
           "HTTP 回 200、登入頁正常。舊 image 刪掉了，磁碟從 91% 降到 84%。")
DRAFT = "以下是英文版：\n\nDear Mr. Chen,\n\nThank you for your patience. We have fixed the issue and the site is back online.\n\nBest regards"
cases = [
    # 名稱, 事件, 預期理由含哪段文字（None＝放行）, 其他參數
    ("英文回覆：擋", [ask(0), tool(1), say(2, EN)], REWRITE, {}),
    ("中文回覆：放行", [ask(0), tool(1), say(2, ZH)], None, {}),
    ("中文夾大量程式碼（英文註解、指令、路徑）：放行", [ask(0), tool(1), say(2, ZH_CODE)], None, {}),
    ("只有程式碼區塊：放行", [ask(0), tool(1), say(2, "```bash\ngit push origin main && echo the push is done and we can now deploy it to the server\n```")], None, {}),
    ("只有一個網址：放行", [ask(0), tool(1), say(2, "https://gitlab.example.com/group/project/-/merge_requests/12")], None, {}),
    ("很短的英文（Done.）：放行", [ask(0), tool(1), say(2, "Done. All tests pass.")], None, {}),
    ("中文回覆引用英文錯誤訊息（「：」後面）：放行", [ask(0), tool(1), say(2, QUOTE_ERR)], None, {}),
    ("中文回覆引用英文（> 引用）：放行", [ask(0), tool(1), say(2, BLOCKQUOTE)], None, {}),
    ("中文夾技術名詞：放行", [ask(0), tool(1), say(2, ZH_TECH)], None, {}),
    ("英文句子夾中文名詞：擋", [ask(0), tool(1), say(2, MIXED_EN)], REWRITE, {}),
    ("中文帶出英文草稿（「：」後面整段）：放行", [ask(0), tool(1), say(2, DRAFT)], None, {}),
    ("使用者要英文版、整則英文：放行", [ask(0, "這段說明幫我寫英文版"), tool(1), say(2, EN)], None, {}),
    ("使用者抱怨「又改用英文回覆」、回覆還是英文：擋", [ask(0, "你怎麼又改用英文回覆 用中文說"), tool(1), say(2, EN)],
     REWRITE, {}),
    ("最後回覆以 last_assistant_message 為準（transcript 還沒寫進最後一則）",
     [ask(0), tool(1), say(2, ZH)], REWRITE, {"last": EN}),
    ("last_assistant_message 是中文：放行", [ask(0), tool(1), say(2, EN)], None, {"last": ZH}),
    ("沒有 last_assistant_message、前面是長程式碼後面英文：擋（transcript 要留夠長）",
     [ask(0), tool(1), say(2, "```\n" + "x = compute_value(alpha, beta)\n" * 15 + "```\n\n" + EN)], REWRITE, {}),
    ("Claude Code 自己產生的訊息（model=<synthetic>）：放行",
     [ask(0), tool(1), say(2, "The response was interrupted because the connection was closed by the server and we "
                              "could not finish it. You can retry the request in a moment.", model="<synthetic>")],
     None, {}),
    ("Claude Code 自己產生的 API Error：放行",
     [ask(0), tool(1), say(2, "API Error: 502 Bad Gateway. This is a server-side issue, usually temporary — try again "
                              "in a moment. If it persists, check the status page.", model="<synthetic>")], None, {}),
    ("過程說明 3 則英文、最後回覆中文：擋（補中文說明）",
     [ask(0), say(1, "Now let me read the stop hook and the tests to see how they work."), tool(2),
      say(3, "The transcript helper only keeps the first part of the text, so I need to change it."), tool(4),
      say(5, "Next I will add the check to the stop gate and run all of the tests."), tool(6), say(7, ZH)], NARR, {}),
    ("過程說明 1 則英文、其他中文：放行",
     [ask(0), say(1, "Now let me read the stop hook and the tests to see how they work."), tool(2),
      say(3, "先讀 transcript 的共用工具，看文字留多長。"), tool(4), say(5, "接著把檢查接進收尾 hook，跑全部測試。"), tool(6),
      say(7, ZH)], None, {}),
    ("這一輪已經擋過一次（續跑還是英文）：放行，不卡死",
     [ask(0), tool(1), say(2, EN), fb(3, REWRITE + "（收尾語言檢查）：…"), say(4, EN)], None, {"active": True}),
    ("擋過之後使用者又問一輪、還是英文：再擋",
     [ask(0), tool(1), say(2, EN), fb(3, REWRITE + "（收尾語言檢查）：…"), say(4, ZH), ask(5, "再改一下"), tool(6),
      say(7, EN)], REWRITE, {}),
    ("別的檢查擋過（回顧）、續跑寫英文：擋",
     [ask(0), tool(1), say(2, ZH), fb(3, "這個工作階段在最後一次 git push 之後還沒做團隊回顧"), tool(4), say(5, EN)],
     REWRITE, {"active": True}),
    ("本地沒設語言：不檢查", [ask(0), tool(1), say(2, EN)], None, {"local": OFF}),
    ("整合：stop_gate 擋英文", [ask(0), tool(1), say(2, EN)], REWRITE, {"hook": STOP}),
    ("整合：stop_gate 放行中文", [ask(0), tool(1), say(2, ZH)], None, {"hook": STOP}),
    ("整合：stop_gate 放行中文夾程式碼", [ask(0), tool(1), say(2, ZH_CODE)], None, {"hook": STOP}),
]
fail = 0
for name, events, want, kw in cases:
    got = run(events, **kw)
    ok = got is None if want is None else (got is not None and want in got)
    fail += not ok
    print("PASS" if ok else "FAIL", name, "→", "放行" if got is None else got[:70].replace("\n", " "))
for hook in (HOOK, STOP):
    bad = subprocess.run([sys.executable, "-I", hook], input=b"oops", capture_output=True)
    ok = bad.returncode == 0 and not bad.stdout.strip()
    fail += not ok
    print("PASS" if ok else "FAIL", "壞掉的輸入放行：", os.path.basename(hook))
log = os.path.join(LOCAL, "lang-gate.log")
ok = os.path.exists(log) and "擋" in open(log, encoding="utf-8").read()
fail += not ok
print("PASS" if ok else "FAIL", "擋下時有記 lang-gate.log")
shutil.rmtree(TMP, ignore_errors=True)
print("failures:", fail)
sys.exit(1 if fail else 0)
