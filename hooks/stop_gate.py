"""Stop hook 入口：讀一次工作階段紀錄，跑四個收尾檢查，要擋就合成一個理由。

- 回覆語言（lang_gate.py）：這一輪給使用者看的文字是英文、不是本地設定規定的語言 → 要重寫（同一輪只擋一次）
- 現況提醒（impact_gate.py，L-222）：最後回覆說「會壞、會被擋、以後做不到」，前面卻沒先講現在的狀況 → 補一兩句（同一輪只提醒一次）
- 團隊回顧（retro_gate.py）：最後一次 git push 之後沒改過回顧紀錄 → 要先做回顧
- 專案紀錄（record_gate.py）：交付的這一輪改了專案、紀錄卻沒更新 → 要先更新紀錄
- 用量習慣（session_gate.py，L-282）：用交接單開了新工作階段卻沒脫離上層、對話超過 30 萬還沒交接 → 各擋一次

合成一個入口的原因：兩支 hook 各讀一次紀錄（最大的紀錄檔 190 MB）會讓每次停下慢好幾秒；
而且兩支同時擋時，兩個理由是否都會送到 Claude 沒有把握，合成一個理由最保險。
兩支也都還能單獨執行（各自的測試照舊）。續跑（stop_hook_active）時回顧檢查放行；紀錄檢查只在這一段還沒被它擋過時才判斷
（被回顧檢查逼出來補寫的回顧，寫了哪個專案、紀錄沒更新，也要擋得到），所以不會卡死。任何錯誤一律放行。
另外順手做一件不擋人的事：這個工作階段有新寫的回顧列，就在背景把那一輪的耗時記進 `<本地>/round-times.tsv`
（scripts/round_time.py --log-session；不改回顧紀錄本身）。
測試：python -I ~/.claude/skills/agile-crew/hooks/test_stop_gate.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import impact_gate  # noqa: E402
import lang_gate  # noqa: E402
import record_gate  # noqa: E402
import retro_gate  # noqa: E402
import session_gate  # noqa: E402
import transcript as T  # noqa: E402

RETRO_ALSO = "回顧那一列「專案／這輪」開頭寫專案名稱；那個專案的專案紀錄也要一起更新（「工作進度」加一列、這次的發現補進「遇到的問題」）。"
LOCAL = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(os.path.expanduser("~"), ".claude", "agile-crew-local")
ROUND_TIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "round_time.py")


def round_time_pending(events, logged):
    """這個工作階段編輯回顧紀錄的 tool id 裡，還沒記過耗時的（logged＝round-times.tsv 的全文）。"""
    out = []
    for e in events:
        if e.kind == "tool" and not e.side and e.name in ("Edit", "MultiEdit") and e.tid and \
                retro_gate.RETRO.search((e.inp or {}).get("file_path") or "") and ("\t" + e.tid + "\n") not in logged:
            out.append(e.tid)
    return out


def log_round_time(events, path):
    """有新寫的回顧列還沒記耗時 → 背景跑 round_time.py --log-session（不等它；耗時欄以前要手動跑 --fill，沒人跑）。
    AGILE_CREW_NO_BG=1 時不跑（測試用）。回傳有沒有啟動。"""
    if os.environ.get("AGILE_CREW_NO_BG"):
        return False
    try:
        with open(os.path.join(LOCAL, "round-times.tsv"), encoding="utf-8") as f:
            logged = f.read()
    except OSError:
        logged = ""
    if not round_time_pending(events, logged):
        return False
    import subprocess
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if os.name == "nt":
        kw["creationflags"] = 0x08000000 | 0x00000200      # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP：不跳視窗、不跟著 hook 結束
    else:
        kw["start_new_session"] = True
    subprocess.Popen([sys.executable, "-X", "utf8", "-I", ROUND_TIME, "--log-session", path], **kw)
    return True


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        return 0
    active = bool(data.get("stop_hook_active"))
    path = data.get("transcript_path")
    if not path or not os.path.exists(path):
        return 0
    events = T.session_events(path, results=False)
    try:
        log_round_time(events, path)
    except Exception:
        pass
    reasons = []
    try:                # 語言檢查續跑時也跑：靠 feedback 裡的標記保證同一輪只擋一次
        text = lang_gate.check(events, data)
        if text:
            reasons.append(text)
    except Exception:
        pass
    try:                # 現況提醒：同樣靠 feedback 裡的標記保證同一輪只提醒一次
        text = impact_gate.check(events, data)
        if text:
            reasons.append(text)
    except Exception:
        pass
    if not active:      # 回顧檢查照舊：被擋過一次（續跑）就放行
        try:
            mine = ((e.name, e.inp) for e in events if e.kind == "tool" and not e.side)
            if retro_gate.needs_retro_from(mine):
                reasons.append(retro_gate.REASON + RETRO_ALSO)
        except Exception:
            pass
    try:                # 交接脫離、對話長度（L-282）：靠 feedback 裡的標記保證各只擋一次
        text = session_gate.check(events, path, data)
        if text:
            reasons.append(text)
    except Exception:
        pass
    try:
        # 紀錄檢查在續跑時也跑一次（這一段還沒被它擋過才會擋），補寫的回顧寫了哪個專案、紀錄沒更新也擋得到
        text = record_gate.check(events, path, active=active)
        if text:
            reasons.append(text)
    except Exception:
        if os.environ.get("RECORD_GATE_DEBUG"):
            import traceback
            traceback.print_exc()
    if reasons:
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps({"decision": "block", "reason": "\n\n".join(reasons)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)
