"""收尾時檢查工作階段的用量習慣（L-282 升級成機制；stop_gate.py 呼叫，也可單獨測）。

兩條，各自只擋一次，擋下的回饋裡帶標記，續跑時看到標記就放行，不會卡死：

1. 交接脫離（DETACH_282）：這一段用「交接單：」開了新的工作階段（start_session 的 prompt 有「交接單」），
   之後卻沒呼叫 detach_session → 擋一次，要先脫離再結束。不脫離的話，新的工作階段每做完一輪就把這裡叫醒，
   這裡閒置超過一小時的話每次都整段重寫（2026-12-07 那週 41 輪；規則只寫在 handoff.md 時一週開 71 個只脫離 9 個）。
   沒開成（使用者選在這裡做、被拒）、分工要等結果的，回一句就能結束。
2. 對話長度（LONG_282）：這一輪結束時 context 超過門檻（預設 30 萬，之後每多 10 萬再一次）→ 擋一次，
   先寫交接單、開新的工作階段，下一件事到新的那邊做。UserPromptSubmit 的長度提醒只在使用者送話時出現，
   Claude 自己連續做事中途量不到；收到提醒後只有一兩成真的交接，大多拖到約 36 萬被自動壓縮（同週 77 次）。
   這一輪已經用交接單開了新的工作階段就不擋。

設定：<本地>/config.json 的 "session_gate": {"ctx": 300000, "step": 100000}；設成 false 整個關掉，
{"detach": false} 或 {"long": false} 只關一條。任何錯誤一律放行（由 stop_gate.py 包住）。
測試：python -X utf8 -I test_session_gate.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import context_watch  # noqa: E402
import hitlog  # noqa: E402

CTX = 300000
STEP = 100000
MARK_DETACH = "（交接脫離檢查）"
MARK_LONG = "（對話長度收尾檢查 {lv}）"

DETACH_282 = ("{mark}L-282：這一段用交接單開了新的工作階段，還沒讓它脫離上層。"
              "開成功了 → 現在呼叫 `mcp__ccd_session_mgmt__detach_session`（session_id 填開好時回的 id；只列在延後載入清單就先用 ToolSearch 載入），再結束。"
              "不脫離的話，新的工作階段每做完一輪就把這裡叫醒，這裡閒置超過一小時每次都整段重寫。"
              "沒開成（使用者選在這裡做、被拒、只出了建議卡）、說明裡已寫「開工第一步：脫離上層」交給它自己脫離、或是分工要等它結果回來的 → 回一句原因就可以結束，不用脫離。")
LONG_282 = ("{mark}L-282：這個工作階段的對話已經約 {wan} 萬 token（約 36 萬會被自動壓縮），每一步都要重帶整段。結束這一輪前："
            "①照技能 references/handoff.md 把專案紀錄的〈交接單〉整段改寫（下一步的第一個動作、試過但沒用的方法、做到一半的狀態、使用者這次講過的偏好），專案紀錄照常更新；"
            "②這件事已告一段落、或接下來是另一件事 → 用 mcp__ccd_session__start_session 開新的工作階段（context 用 fresh，說明第一行寫「交接單：<專案紀錄路徑>」），開好就 detach_session，"
            "回覆最後一行告訴使用者之後到新的那邊繼續；"
            "③同一件事做到一半、正在等使用者回覆 → 交接單照樣寫好，回覆最後一行寫「對話已約 {wan} 萬，下一件事請到新的工作階段；這件要繼續請直接回覆」。"
            "這一輪不是交付或停下來等人（例如只是背景工作的中途回報）→ 回一句就可以結束。")


def settings():
    """本地設定（AGILE_CREW_LOCAL 指的資料夾）裡的 session_gate；false＝關掉回 None。"""
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
        import projlib
        cfg = projlib.config().get("session_gate")
    except Exception:
        cfg = None
    if cfg is False:
        return None
    return cfg if isinstance(cfg, dict) else {}


HANDOFF_LINE = re.compile(r"交接單[^\n：:。，；、]{0,12}[：:]")     # 「交接單：<路徑>」才是交接；內文只是提到交接單的派工不算


def _is_handoff_start(e):
    return (e.kind == "tool" and not e.side and (e.name or "").endswith("start_session")
            and bool(HANDOFF_LINE.search(str((e.inp or {}).get("prompt") or ""))))


def _num(cfg, key, default):
    """設定值打錯（例："30萬"）就用預設，不要讓整個檢查一起失效。"""
    try:
        return int(cfg.get(key) or default)
    except (TypeError, ValueError):
        return default


def _is_detach(e):
    return e.kind == "tool" and not e.side and (e.name or "").endswith("detach_session")


def check_detach(events):
    """最後一次用交接單開新工作階段之後，沒有 detach_session、也還沒被這條擋過 → 回理由。"""
    last = None
    for i, e in enumerate(events):
        if _is_handoff_start(e):
            last = i
    if last is None:
        return None
    for e in events[last + 1:]:
        if _is_detach(e) or (e.kind == "hookfb" and MARK_DETACH in (e.text or "")):
            return None
    return DETACH_282.format(mark=MARK_DETACH)


def _turn(events):
    """這一輪：最後一則真人訊息之後的事件。"""
    start = 0
    for i, e in enumerate(events):
        if e.kind == "human":
            start = i
    return events[start:]


def check_long(events, ctx, limit=CTX, step=STEP):
    if ctx < limit:
        return None
    lv = 1 + int((ctx - limit) // max(step, 1))
    mark = MARK_LONG.format(lv=lv)
    if any(e.kind == "hookfb" and mark in (e.text or "") for e in events):
        return None
    if any(_is_handoff_start(e) for e in _turn(events)):
        return None
    return LONG_282.format(mark=mark, wan="%.0f" % (ctx / 10000.0))


def check(events, path, data=None):
    cfg = settings()
    if cfg is None:
        return None
    out = []
    if cfg.get("detach", True) is not False:
        r = check_detach(events)
        if r:
            out.append(r)
    if cfg.get("long", True) is not False and path:
        r = check_long(events, context_watch.last_context(path), _num(cfg, "ctx", CTX), _num(cfg, "step", STEP))
        if r:
            out.append(r)
    if not out:
        return None
    text = "\n\n".join(out)
    try:
        hitlog.record("stop", text, data or {}, globals())
    except Exception:
        pass
    return text
