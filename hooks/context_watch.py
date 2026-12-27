"""UserPromptSubmit hook：對話累積太長時提醒一次（L-229：對話越長，每一步都要把前面全部內容重帶一次）。

從工作階段紀錄檔的尾端找最後一則回覆的 context 大小（輸入＋寫快取＋讀快取）。
超過門檻（預設 25 萬）提醒一次，之後每再多一段（預設 10 萬）再提醒一次；摘要後掉回門檻以下就重新計。
另外（L-282）：對話超過 20 萬、而且距上一則回覆超過 1 小時，快取已經過期，這一句會把整段重新寫入——每次都提醒。
提醒同時給使用者（systemMessage）與 Claude（additionalContext：先講一句，換一件事就先寫交接單、
再由 Claude 用開新工作階段的工具開好；沒有那個工具才請使用者自己開。做法見 references/handoff.md）。

任何錯誤都安靜結束（exit 0），不能擋住使用者送出訊息。
設定：<本地>/config.json 的 "context_watch": {"warn": 250000, "step": 100000, "idle_ctx": 200000, "idle_secs": 3600}；設成 false 可關。
測試：python -X utf8 -I test_context_watch.py
"""
import calendar
import json
import os
import sys
import tempfile
import time

WARN = 250000
STEP = 100000
IDLE_CTX = 200000     # 對話超過這個數、又閒置超過 IDLE_SECS，提醒快取已過期
IDLE_SECS = 3600
TAIL_BYTES = 4 * 1024 * 1024


def last_context(path, tail_bytes=TAIL_BYTES):
    """紀錄檔最後一則主對話回覆的 context 大小；找不到回 0。只讀檔尾，大檔也快。"""
    return last_reply(path, tail_bytes)[0]


def last_reply(path, tail_bytes=TAIL_BYTES):
    """(最後一則主對話回覆的 context 大小, 那一則的時間戳秒數)；找不到回 (0, 0)。"""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        if size > tail_bytes:
            f.seek(size - tail_bytes)
            f.readline()  # 丟掉被切到一半的那一行
        lines = f.read().split(b"\n")
    for raw in reversed(lines):
        if b'"usage"' not in raw:
            continue
        try:
            o = json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            continue
        if o.get("type") != "assistant" or o.get("isSidechain"):
            continue
        u = (o.get("message") or {}).get("usage")
        if not isinstance(u, dict):
            continue
        try:      # 欄位是 null 或字串的那一則跳過，往前找上一則
            c = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        except (TypeError, ValueError):
            continue
        if c:
            return c, stamp(o.get("timestamp"))
    return 0, 0


def stamp(ts):
    try:
        return calendar.timegm(time.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return 0


def level(ctx, warn=WARN, step=STEP):
    return 0 if ctx < warn else 1 + int((ctx - warn) // max(step, 1))


def settings():
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
        import projlib
        cfg = projlib.config().get("context_watch")
    except Exception:
        cfg = None
    if cfg is False:
        return None
    cfg = cfg if isinstance(cfg, dict) else {}
    return (int(cfg.get("warn") or WARN), int(cfg.get("step") or STEP),
            int(cfg.get("idle_ctx") or IDLE_CTX), int(cfg.get("idle_secs") or IDLE_SECS))


def idle_note(ctx, last_ts, now, idle_ctx=IDLE_CTX, idle_secs=IDLE_SECS):
    """對話夠大、又閒置夠久就回 (給使用者的話, 給 Claude 的話)，否則 None。"""
    if not last_ts or ctx < idle_ctx or now - last_ts <= idle_secs:
        return None
    wan, hours = ctx / 10000.0, (now - last_ts) / 3600.0
    user = ("這個對話約 %.0f 萬 token，距上一步已經 %.1f 小時，暫存過期了，這一句要把整段重新寫入（比平常一步貴很多）。"
            "之後隔了一小時以上才回來、又要換事情時，直接開新的工作階段比較省。" % (wan, hours))
    claude = ("【閒置提醒（hook 自動量，L-282）】這個工作階段約 %.0f 萬 token、距上一則回覆 %.1f 小時，快取已過期，這一輪整段重新寫入。"
              "使用者這句是換一件事或開新的一段工作 → 這一輪不要在這裡動手：只寫交接單（references/handoff.md）、開新的工作階段，讓新的去做。"
              "是接著同一件事 → 照常做，互不相依的工具呼叫併在同一則送，少來回。" % (wan, hours))
    if hours >= 24:
        # 閒置一天以上：使用者回的常是舊的問題或按鈕，期間別的工作階段可能已經改了決定（曾照兩週前的按鈕備好改正式資料的 SQL，
        # 動手後才在專案紀錄看到使用者已決定不改）
        claude += ("閒置超過一天：動手前先重讀專案紀錄的〈交接單〉與「待辦」，確認這件事沒有被別的工作階段做掉或改了決定；"
                   "跟使用者這句衝突就先問，不要照舊按鈕直接做。")
    return user, claude


def build(transcript_path, session_id, warn=WARN, step=STEP, state_dir=None, idle_ctx=IDLE_CTX, idle_secs=IDLE_SECS, now=None):
    """要提醒就回 (給使用者的話, 給 Claude 的話)，不用提醒回 None。"""
    if not transcript_path or not os.path.exists(transcript_path):
        return None
    ctx, last_ts = last_reply(transcript_path)
    idle = idle_note(ctx, last_ts, time.time() if now is None else now, idle_ctx, idle_secs)
    long_ = _long_note(ctx, session_id, warn, step, state_dir)
    got = [x for x in (long_, idle) if x]
    if not got:
        return None
    return "".join(x[0] for x in got), "\n".join(x[1] for x in got)


def _long_note(ctx, session_id, warn, step, state_dir):
    lv = level(ctx, warn, step)
    state_dir = state_dir or os.path.join(tempfile.gettempdir(), "agile-crew-context-watch")
    os.makedirs(state_dir, exist_ok=True)
    state = os.path.join(state_dir, "".join(ch for ch in (session_id or "nosession") if ch.isalnum() or ch in "-_")[:80] + ".txt")
    try:
        done = int(open(state, encoding="utf-8").read().strip() or 0) if os.path.exists(state) else 0
    except ValueError:
        done = 0
    if lv == done:
        return None
    with open(state, "w", encoding="utf-8") as f:
        f.write(str(lv))
    if lv < done:      # 摘要後變短：只把紀錄降回去，不提醒
        return None
    wan = ctx / 10000.0
    user = ("這個對話已經累積約 %.0f 萬 token，之後每問一句都要把這些重帶一次。"
            "換一件事或告一段落時，Claude 會先寫好交接單，再幫你把新的工作階段開好。" % wan)
    claude = ("【對話長度提醒（hook 自動量）】這個工作階段的 context 約 %.0f 萬 token，每一步都會重帶。"
              "回覆開頭先用一句話告訴使用者這件事。接著判斷使用者這句話：換一件不相關的事、或同一件事已經告一段落 → "
              "照技能 references/handoff.md：先把專案紀錄的〈交接單〉整段改寫（下一步的第一個動作、試過但沒用的方法、"
              "做到一半的狀態、使用者這次講過的偏好），專案紀錄照常更新；寫完由你開新的工作階段——"
              "有開新工作階段的工具（桌面 app 的 mcp__ccd_session__start_session，沒載入先用 ToolSearch 找）就用它，"
              "context 用 fresh，說明第一行寫「交接單：<專案紀錄路徑>」再貼交接單四項，開好就讓它脫離上層（detach_session）；沒有這個工具才請使用者自己開，"
              "並給他一句可以直接貼過去的話。"
              "同一件事還在來回修改 → 講完那一句就繼續做，不用停。讀大量內容的工作改交給子代理，主對話只收結論。" % wan)
    return user, claude


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
        st = settings()
        if st is None:
            return 0
        res = build(data.get("transcript_path") or "", data.get("session_id") or "", st[0], st[1], idle_ctx=st[2], idle_secs=st[3])
        if res:
            out = {"systemMessage": res[0],
                   "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": res[1]}}
            sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
