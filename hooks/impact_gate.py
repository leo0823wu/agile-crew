"""收尾提醒：回覆說「什麼會壞、會被擋、以後做不到」，前面卻沒先講現在的狀況（stop_gate.py 呼叫；L-222）。

為什麼要有：同一件事發生兩次，使用者把「還沒發生的事」讀成「線上現在已經壞了／已經擋了」：
- 「一部署，現有的圖片會壞掉約三分之一」→ 使用者：「會壞那要趕快修」。其實只在本機、沒 commit，這句寫在整則最後一行。
- 「之後如果要改成限時開放後台，也做不到」→ 使用者以為現在就已經限制了。其實還沒啟用，寫在後面幾段。
兩次現況都有寫，只是寫在那句話**後面**。所以看的是順序：講到會壞的那一段之前（含同一段）有沒有出現現況。

為什麼是 Stop hook：回覆是一般文字、不是工具呼叫，tool_hints.py 看不到；只有停下時看得到整則。
同一輪只提醒一次，Claude 補一兩句就結束，不用重寫整則。

判斷（只看這一輪最後一則回覆；程式碼區塊、引用行、引號裡的內容不看）：
- P1 會壞：句子裡有使用者看得到的東西（網站、後台、頁面、圖片、登入、同仁、學生…）＋會／就＋壞掉、打不開、被擋…，
  而且到這一段為止都沒有現況（「還沒部署」「正式站正常」「現在只記錄」「不受影響」…）
- P2 以後做不到：之後／以後／如果…＋（網站、後台、登入、內外網…）＋做不到、進不去、被擋，同一句與前一句都沒有現在／目前
- 句子在講否定、原因、已修好的事、條件（否則、不然）、自己的工具與檢查（hook、commit、指令…）就不算
詞表只有中文；別的語言不會對上。範圍拿 6,095 則真實回覆校準：最近五週 2,339 則提醒 10 則，逐則看過 6 則該補、1 則可補可不補、3 則誤報。

設定（`<本地>/config.json`，不寫就是開）："impact_gate": {"enabled": false} 關掉。
每提醒一次記一筆到 `<本地>/hook-hits.log`（hook 欄是 stop）。任何錯誤一律放行。
測試：python -I ~/.claude/skills/agile-crew/hooks/test_impact_gate.py
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hitlog  # noqa: E402
import lang_gate  # noqa: E402

MARK = "（收尾現況提醒）"     # 出現在 Stop hook feedback 裡＝這一輪已經提醒過

QUOTED = re.compile(r"「[^」\n]{1,200}」|『[^』\n]{1,200}』|\"[^\"\n]{1,200}\"|“[^”\n]{1,200}”")
PLACE = r"(?:線上|正式(?:機|站|環境|網站|區)?|測試(?:機|站|環境)|本機|網站|前台|後台|外網)"
STATUS = re.compile(
    r"(?:還|都|尚)?(?:沒|未|沒有)(?:有)?\s*(?:上線|部署|佈署|commit|推送|推上|換(?:版|上)|改動|動到?|套用|重啟|影響)|不(?:受|會)?影響|沒事|"
    r"(?:只|都|全)(?:在|是)(?:本機|測試)|"
    r"(?:現在|目前)[^，。；]{0,16}(?:正常|沒有|只記錄|不擋|沒擋|還是|都是|是)|"
    + PLACE + r"[^，。；]{0,12}(?:正常|(?:還|尚)沒換|沒動|沒有動|沒壞|沒有壞|不受影響|沒影響|沒事)|"
    r"已(?:經)?(?:上線|部署|修好|換版|恢復)|(?:現在|目前)" + PLACE + r"|" + PLACE + r"(?:現在|目前)", re.I)
LIVE = (r"(?:網站|整站|官網|前台|後台|現有|現在的|頁面|首頁|圖片|購物車|結帳|訂單|金流|登入|系統|功能|服務|上傳|報名|預約|掛號|"
        r"同仁|員工|使用者|學生|老師|家長|病患|住戶|客戶|店家|會員|消費者|所有人|每個人|大家|資料)")
BROKE = (r"(?:壞|掛掉|起不來|打不開|進不(?:去|來|了)|登不進|送不出|停擺|當掉|不能用|無法(?:登入|使用|進入|送出|開啟)|"
         r"被擋|擋掉|擋在外面|消失|不見|遺失)")
WILL = r"(?:會|就|一定|直接|將)"
BREAK = re.compile(LIVE + r"[^。；]{0,30}?" + WILL + r"[^，。；]{0,10}?" + BROKE + r"|"
                   + WILL + r"[^，。；]{0,10}?" + LIVE + r"[^，。；]{0,8}?" + BROKE)
LATER = re.compile(r"(?:之後|以後|哪天|將來|未來|如果|要是)[^。；]{0,40}(?:網站|外網|內網|公司網路|登入|後台|前台|官網|同仁|使用者|同事)"
                   r"[^。；]{0,20}(?:做不到|沒辦法|進不(?:去|來)|被擋|全擋|擋掉|擋在外面)")
NOW = re.compile(r"現在|目前|還沒|只記錄")
NOT = re.compile(r"不會|不再|不至於|沒被|為什麼|原本|原來|之前會|以前|修掉|修好|已修|已改|改成|避免|防止|以免|本來就|故意|短暫|重啟期間|規則|不然|否則|沒(?:有)?登入就|確認舊密碼|"      # 沒登入被擋、舊密碼不能用是本來就要的（2026-12-28 看六筆命中，三筆是這類誤報）
                 r"hook|commit|推送|指令|腳本|技能|工作階段|測試會|對照組|同步|掃描|檢查會|交件|驗收", re.I)

REMIND_222 = ("L-222 提醒{mark}：剛才的回覆寫了「{what}」，到這句為止都沒講現在的狀況，使用者可能讀成線上已經壞了、已經擋了。"
              "接著補 1～2 句就好，不用重寫整則：這是哪個環境（本機／測試／正式）、部署了沒、線上現在正不正常；"
              "還沒發生的寫成「如果…才會…」。沒查過線上就說還沒查，不要猜。")


def enabled(local=None):
    try:
        with open(os.path.join(local or lang_gate.LOCAL, "config.json"), encoding="utf-8") as f:
            raw = json.load(f).get("impact_gate")
    except (OSError, ValueError, AttributeError):
        return True
    return not (isinstance(raw, dict) and raw.get("enabled") is False)


def paragraphs(text):
    text = lang_gate.FENCE.sub("\n", text or "")
    return [QUOTED.sub("「」", p) for p in text.split("\n") if p.strip(" -*|#") and not p.lstrip().startswith(">")]


def find(text):
    """→（"P1"／"P2", 那一句）；不用提醒 → None。"""
    told = False                                     # 到目前為止講過現況了沒
    for p in paragraphs(text):
        here = bool(STATUS.search(p))
        ss = re.split(r"(?<=[。！？；])", p)
        for i, s in enumerate(ss):
            if not told and not here and BREAK.search(s) and not NOT.search(s):
                return "P1", s.strip(" -*|")
            if LATER.search(s) and not NOT.search(s.replace("改成", "")) and not NOW.search(s) and not (i and NOW.search(ss[i - 1])):
                return "P2", s.strip(" -*|")
        told = told or here
    return None


def check(events, data=None, local=None):
    """要提醒 → 回傳給 Claude 的話；不用 → None。"""
    if not enabled(local):
        return None
    turn, _, final = lang_gate.last_turn(events, data)
    if any(e.kind == "hookfb" and MARK in (e.text or "") for e in turn):
        return None                                  # 這一輪已經提醒過
    hit = find(final)
    if not hit:
        return None
    what = re.sub(r"\s+", " ", hit[1])
    msg = REMIND_222.format(mark=MARK, what=what if len(what) <= 60 else what[:60] + "…")
    hitlog.record("stop", msg, data or {}, globals())
    return msg
