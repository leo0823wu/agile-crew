"""impact_gate.py（收尾現況提醒，L-222）的情境測試：用臨時的假本地資料夾跑，不碰真的設定。

python -I ~/.claude/skills/agile-crew/hooks/test_impact_gate.py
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
STOP = os.path.join(HERE, "stop_gate.py")
TMP = tempfile.mkdtemp(prefix="ig_test_", dir=os.path.expanduser("~"))
LOCAL, OFF = os.path.join(TMP, "local"), os.path.join(TMP, "off")
os.makedirs(LOCAL)
os.makedirs(OFF)
with open(os.path.join(OFF, "config.json"), "w", encoding="utf-8") as f:
    json.dump({"impact_gate": {"enabled": False}}, f)
os.environ["AGILE_CREW_LOCAL"] = LOCAL
sys.path.insert(0, HERE)
import impact_gate as G  # noqa: E402

fail = 0


def check(name, ok, got=""):
    global fail
    fail += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else f"→ {got}")


# ---------------------------------------------------------------- 真實發生過的兩則（改寫成通用內容，句子的順序照原樣）
LATE = """**QA 第二輪：還是沒通過，已修，第三輪複驗中**

- **嚴重，是我上一輪加的東西造成的**：這層保護會讓資料夾底下的檔案都被當成程式執行。而且一部署，現有活動頁的圖片會壞掉約三分之一。
- 拖慢的寫法都改掉了。

**目前測試結果**
- 單元測試 23 項全過。

目前修正都在本機，還沒 commit。"""
LATER = """新版設定還沒改，正式機什麼都沒動。

- 不改的話，報表記到的都是系統自己的代號。之後如果要改成依部門開放後台，也做不到，因為每一筆看起來都一樣。

- 這個欄位現在只記錄、不顯示，改了不會影響畫面。"""
for name, text, want in (
    ("現況寫在最後一行（第一次發生的寫法）→ 提醒", LATE, "P1"),
    ("開頭講了別的現況，「以後做不到」那句沒講現在（第二次的寫法）→ 提醒", LATER, "P2"),
    ("直接說後台會壞 → 提醒", "- **銷售後台會直接壞。** 手機一收走，整頁出錯。", "P1"),
    ("會把所有人擋掉 → 提醒", "上一版在真資料庫會把所有人都擋掉。", "P1"),
    ("部署後網站起不來 → 提醒", "刪掉那個容器後網站會起不來。", "P1"),
    # 不該提醒
    ("同一則把現況移到最前面 → 不提醒（對照組）", "目前修正都在本機，還沒 commit，線上正常。\n\n" + LATE, None),
    ("同一段後面就有現況 → 不提醒", "- 一部署，現有活動頁的圖片會壞掉。這段還沒部署，線上正常。", None),
    ("第二次發生後的更正寫法 → 不提醒", "**所有清單頁都沒有限制筆數。**\n\n- 假如哪天你決定要限制，得先有這個設定；不是現在要限制。", None),
    ("同一句有講現在 → 不提醒", "之後如果要擋夜間連線，同仁在晚上就進不去後台，現在不擋。", None),
    ("前一句有講現在 → 不提醒", "現在不擋。之後如果要擋夜間連線，同仁在晚上就進不去後台。", None),
    ("不會壞 → 不提醒", "改了以後登入不會壞掉，圖片也不會不見。", None),
    ("講已經修好的 → 不提醒", "原本刪掉商品後，會員的購物車會打不開，已修好。", None),
    ("問原因 → 不提醒", "還不知道登入為什麼會壞，可能性由高到低：", None),
    ("講自己的檢查 → 不提醒", "以後推送時，登入相關的指令沒寫說明就會被擋掉。", None),
    ("條件句（否則、不然）→ 不提醒", "這行要一起拿掉，否則刪掉容器後網站會起不來。", None),
    ("重啟期間短暫打不開 → 不提醒", "重啟期間網站會短暫打不開。", None),
    ("開頭講了正式機還沒換 → 不提醒", "**換版包準備好了，正式機還沒換，等你同意。**\n\n網站會中斷約 15 秒，後台已登入的人要重新登入，沒存的內容會不見。", None),
    ("沒登入被擋是設計好的 → 不提醒", "沒登入就按刪除會被擋下，表示新的刪除功能在線上。", None),
    ("舊密碼不能用是本來就要的 → 不提醒", "這要管理者自己到後台改，改完它會確認舊密碼已經不能用。", None),
    ("登入會壞、提到舊密碼 → 照樣提醒", "部署後舊密碼會失效，使用者登入會壞掉。", "P1"),
    ("「檔名沒換」不是現況 → 照樣提醒", "檔名沒換。\n\n一部署，網站的圖片會壞掉。", "P1"),
    ("現在換會出事、沒講線上狀況 → 照樣提醒", "- 直接換上去，舊的頁面會消失，資料也會不見。", "P1"),
    ("程式碼區塊裡的字 → 不提醒", "改好了。\n\n```\n# 一部署，網站的圖片會壞掉\n```\n", None),
    ("引用行、引號裡的字 → 不提醒", "> 一部署，網站的圖片會壞掉\n\n我前面寫「一部署，網站的圖片會壞掉」講得不清楚。", None),
    ("別的語言 → 不提醒", "Once deployed, the images on the site will break.", None),
    ("空的 → 不提醒", "", None),
):
    got = G.find(text)
    check(name, (got and got[0]) == want, got)

# ---------------------------------------------------------------- 一整輪（transcript → 收尾檢查）
T0 = datetime.datetime(2026, 12, 15, 1, 0, tzinfo=datetime.timezone.utc)
_n = [0]


def ev(**kw):
    _n[0] += 1
    return dict({"uuid": f"u{_n[0]}", "sessionId": "s", "isSidechain": False, "cwd": TMP,
                 "timestamp": (T0 + datetime.timedelta(minutes=_n[0])).isoformat().replace("+00:00", "Z")}, **kw)


def ask(t="結果怎樣"):
    return ev(type="user", origin={"kind": "human"}, message={"role": "user", "content": t})


def say(t):
    return ev(type="assistant", message={"role": "assistant", "content": [{"type": "text", "text": t}]})


def tool():
    return ev(type="assistant", message={"role": "assistant", "content": [
        {"type": "tool_use", "id": f"t{_n[0]}", "name": "Read", "input": {"file_path": "x"}}]})


def fb(t):
    return ev(type="user", message={"role": "user", "content": "Stop hook feedback:\n" + t})


def stop():
    return ev(type="system", subtype="stop_hook_summary")


def run(events, local=LOCAL, active=False, **extra):
    p = os.path.join(TMP, "s.jsonl")
    with open(p, "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
    r = subprocess.run([sys.executable, "-I", STOP], capture_output=True, env=dict(os.environ, AGILE_CREW_LOCAL=local, AGILE_CREW_NO_BG="1"),
                       input=json.dumps(dict({"transcript_path": p, "session_id": "s", "stop_hook_active": active}, **extra)).encode())
    out = r.stdout.decode("utf-8", "replace").strip()
    return json.loads(out)["reason"] if out else ""


HITS = os.path.join(LOCAL, "hook-hits.log")
got = run([ask(), tool(), say(LATE)])
check("停下時提醒：帶編號、引出那一句、說補一兩句就好", all(w in got for w in (G.MARK, "L-222", "圖片會壞掉約三分之一", "不用重寫整則")), got)
hits = open(HITS, encoding="utf-8").read() if os.path.exists(HITS) else ""
check("記一筆命中：hook＝stop、L-222、常數名稱", hits.count("\n") == 1 and hits.split("\t")[1:3] == ["stop", "L-222"] and "REMIND_222" in hits, hits)
got2 = run([ask(), tool(), say(LATE), fb(got), stop(), say(LATE)], active=True)
check("同一輪提醒過就不再提醒（不會卡死）", got2 == "", got2)
check("下一輪又這樣寫 → 再提醒", G.MARK in run([ask(), say(LATE), fb(got), stop(), say("補充：只在本機。"), ask("再說一次"), say(LATE)]))
check("只看最後一則：過程說明寫過、最後一則講清楚 → 不提醒", run([ask(), say(LATE), tool(), say("線上正常，這次的改動還沒部署。")]) == "")
check("用 hook 給的 last_assistant_message（紀錄還沒寫到的時候）", G.MARK in run([ask(), tool()], last_assistant_message=LATE))
check("設定關掉 → 不提醒", run([ask(), say(LATE)], local=OFF) == "")
check("設定檔壞掉 → 照預設開著", G.enabled(os.path.join(TMP, "none")) and not G.enabled(OFF))
shutil.rmtree(TMP, ignore_errors=True)
print("failures:", fail)
sys.exit(1 if fail else 0)
