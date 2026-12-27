"""收尾語言檢查：給使用者看的回覆要用使用者規定的語言（stop_gate.py 呼叫；也能單獨跑）。

為什麼是 Stop hook：對話被自動壓縮後，摘要是英文，接著的回覆就跟著用英文（L-114）。在開工 hook 帶提醒擋不住，
所以改成停下時直接看這一輪寫給使用者的文字。

判斷方法（只判「是不是在講英文」，不判文法）：
1. 先拿掉不算數的部分：程式碼區塊、反引號內容、引用（> 開頭的行）、網址、路徑、檔名與識別字（含 _ . @ : 數字
   或駝峰的字）、裡面沒有目標文字的引號內容，以及「：」結尾那行後面緊接的整段外文（例：「錯誤訊息：」後面貼的英文）。
2. 剩下的數三樣：目標語言的字數（中日韓文字一個字算一個；其他文字一個詞算一個）、英文單字數、英文虛詞數（the、to、let…）。
   中文夾技術名詞（docker、image tag）幾乎不會出現英文虛詞，英文句子一定有，所以虛詞是主要訊號。
3. 英文單字 ≥ min_words、虛詞 ≥ min_stop、而且目標文字佔比（目標 ÷（目標＋英文單字））< min_ratio → 判定是英文。
   預設值是拿 309 個真實工作階段、3 萬多則回覆校準的：英文句子夾中文名詞（「Now the UI — rename 資料夾名稱…」）佔比 0.2～0.6，
   中文回覆夾技術名詞在 0.7 以上，而且中文回覆的英文虛詞很少到 4 個。

擋什麼（同一輪＝最後一則真人或通知訊息之後，只擋一次，不會卡死）：
- 這一輪最後一則回覆是英文 → 要用規定語言重寫。
- 這一輪的過程說明（工具呼叫之間的文字）有 ≥ narration_min 則是英文、而且過半 → 要用規定語言補一段說明。
使用者這一輪自己要英文內容（訊息裡有 skip_if_asked 的字）就不擋。任何錯誤一律放行。

設定（`<本地>/config.json`；沒設 language 就不檢查，技能本身不寫死語言）：
  "lang_gate": {"language": "zh-Hant", "language_name": "繁體中文",
                "min_ratio": 0.6, "min_words": 12, "min_stop": 4, "narration_min": 3, "skip_if_asked": ["英文版", ...]}
  skip_if_asked 只放「要英文內容」的說法；「用英文」會比對到「你怎麼又改用英文回覆」這種抱怨，那一輪反而不檢查。
擋下時記一行到 `<本地>/lang-gate.log`（之後看有沒有誤擋）。
測試：python -I ~/.claude/skills/agile-crew/hooks/test_lang_gate.py
"""
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transcript as T  # noqa: E402

LOCAL = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(
    os.path.expanduser("~"), ".claude", "agile-crew-local")
MARK = "（收尾語言檢查）"     # 出現在 Stop hook feedback 裡＝這一輪已經擋過

_CJK = "㐀-䶿一-鿿豈-﫿"
# 語言代碼（取 - 前面）→（字元範圍、是否一個字算一個單位）
SCRIPTS = {
    "zh": (_CJK, True), "ja": (_CJK + "぀-ヿ", True), "ko": (_CJK + "가-힯ᄀ-ᇿ", True),
    "th": ("฀-๿", True),
    "ru": ("Ѐ-ӿ", False), "uk": ("Ѐ-ӿ", False), "bg": ("Ѐ-ӿ", False),
    "el": ("Ͱ-Ͽ", False), "ar": ("؀-ۿ", False), "fa": ("؀-ۿ", False),
    "he": ("֐-׿", False), "hi": ("ऀ-ॿ", False),
}
DEFAULTS = {"min_ratio": 0.6, "min_words": 12, "min_stop": 4, "narration_min": 3,
            "narration_min_words": 6, "narration_min_stop": 3,
            "skip_if_asked": ["in English", "into English"]}   # 只放「要英文內容」的說法；「又用英文」這種抱怨不能算
STOP = set("""a an the and or but nor so if then than that this these those there here it its it's i i'm i'll i've i'd
me my we we're we'll our us you you're your he she they them their what which who whom whose when where why how
is are was were be been being am do does did doing done have has had having will would shall should can could may
might must not no yes to of in on at by for with from into onto about above below over under after before again
further once all any both each few more most other some such only own same too very just also now let let's
because while until up down out off as per via""".split())

WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
FENCE = re.compile(r"(?ms)^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?(?:^[ \t]*\1[ \t]*$|\Z)")
INLINE = re.compile(r"``[^`]*``|`[^`\n]*`")
LINK = re.compile(r"!?\[([^\]\n]*)\]\([^)\n]*\)")
URL = re.compile(r"(?:https?|ftp|file)://\S+|www\.\S+")
HTML = re.compile(r"</?[A-Za-z][^>\n]*>")
QUOTED = re.compile(r'"[^"\n]{1,300}"|“[^”\n]{1,300}”|「[^」\n]{1,300}」|『[^』\n]{1,300}』')
SYSTEM_MSG = re.compile(r"\s*(?:API Error|Request timed out|Prompt is too long|Credit balance is too low)")
IDENT = re.compile(r"\d|[A-Za-z0-9][_.@:=#$%][A-Za-z0-9]|[a-z][A-Z]|[/\\]")


def load_cfg(local=None):
    """回傳合併好預設值的設定；沒設 language 或語言不支援 → None（不檢查）。"""
    try:
        with open(os.path.join(local or LOCAL, "config.json"), encoding="utf-8") as f:
            raw = json.load(f).get("lang_gate")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(raw, dict) or raw.get("enabled") is False:
        return None
    lang = str(raw.get("language") or "").strip()
    script = SCRIPTS.get(lang.split("-")[0].lower())
    if not script:
        return None
    cfg = dict(DEFAULTS, **raw)
    cfg["name"] = raw.get("language_name") or lang
    cfg["chars"], cfg["per_char"] = script
    return cfg


def visible(text, chars):
    """拿掉程式碼、路徑、識別字、網址、引用等不算數的部分，回傳剩下的文字。"""
    has_target = re.compile(f"[{chars}]")
    text = FENCE.sub("\n", text or "")
    text = INLINE.sub(" ", text)
    text = LINK.sub(r"\1", text)
    text = URL.sub(" ", text)
    text = HTML.sub(" ", text)
    text = QUOTED.sub(lambda m: m.group(0) if has_target.search(m.group(0)) else " ", text)
    out, after_colon = [], False
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith(">"):
            continue
        if has_target.search(s):
            out.append(line)
            after_colon = s.endswith(("：", ":"))
        elif not after_colon:      # 「：」結尾那行後面的外文（貼錯誤訊息、英文草稿）到下一行目標文字前都不算
            out.append(line)
    text = "\n".join(out)
    # 非目標文字、非空白、非全形標點的連續字：含數字、內部 _ . @ :、駝峰、斜線的是識別字／路徑／版本，拿掉
    nt = re.compile(f"[^\\s{chars}　-〿＀-￯]+")
    return nt.sub(lambda m: " " if IDENT.search(m.group(0)) else m.group(0), text)


def measure(text, cfg):
    """回傳（目標文字單位數, 英文單字數, 英文虛詞數）。"""
    v = visible(text, cfg["chars"])
    if cfg["per_char"]:
        target = len(re.findall(f"[{cfg['chars']}]", v))
    else:
        target = len(re.findall(f"[{cfg['chars']}]+", v))
    words = WORD.findall(v)
    stop = sum(1 for w in words if w.lower() in STOP or w.lower().split("'")[0] in STOP)
    return target, len(words), stop


def is_foreign(text, cfg, min_words=None, min_stop=None):
    target, words, stop = measure(text, cfg)
    if words < (min_words or cfg["min_words"]) or stop < (min_stop or cfg["min_stop"]):
        return False, (target, words, stop)
    return target / (target + words) < float(cfg["min_ratio"]), (target, words, stop)


def last_turn(events, data=None):
    """這一輪（最後一則真人或通知訊息之後）→（事件清單, 那則訊息的文字, 最後一則回覆）。impact_gate.py 也用。"""
    data = data or {}
    path = data.get("transcript_path") or ""
    sid = os.path.basename(path)[:-6] if path.endswith(".jsonl") else ""
    main = [e for e in events if not e.side and (not sid or not e.sid or e.sid == sid)]
    start = max((i + 1 for i, e in enumerate(main) if e.kind in ("human", "notify")), default=0)
    turn = main[start:]
    last_tool = max((i for i, e in enumerate(turn) if e.kind == "tool"), default=-1)
    final = data.get("last_assistant_message")
    if not isinstance(final, str) or not final.strip():
        final = "\n".join(e.text or "" for e in turn[last_tool + 1:] if e.kind == "text")
    if SYSTEM_MSG.match(final):
        final = ""                                    # Claude Code 自己產生的錯誤訊息，不是 Claude 寫的
    return turn, (main[start - 1].text or "") if start else "", final


def check(events, data=None, local=None):
    """events：transcript.session_events(...)；data：Stop hook 的輸入（用 last_assistant_message）。
    要擋 → 回傳理由；不用擋 → None。"""
    cfg = load_cfg(local)
    if not cfg:
        return None
    path = (data or {}).get("transcript_path") or ""
    sid = os.path.basename(path)[:-6] if path.endswith(".jsonl") else ""
    turn, asked, final = last_turn(events, data)
    if any(e.kind == "hookfb" and MARK in (e.text or "") for e in turn):
        return None                                   # 這一輪已經擋過一次
    if any(k and k.lower() in asked.lower() for k in cfg.get("skip_if_asked") or []):
        return None
    last_tool = max((i for i, e in enumerate(turn) if e.kind == "tool"), default=-1)
    narration = [e.text or "" for e in turn[:last_tool + 1] if e.kind == "text"]
    name = cfg["name"]
    bad, stats = is_foreign(final, cfg)
    if bad:
        reason = (f"回覆要用{name}，請重寫{MARK}：剛才最後一則回覆主要是英文（{name} {stats[0]} 字、英文單字 {stats[1]} 個）。"
                  f"使用者規定給他看的文字一律用{name}：把剛才的回覆用{name}完整重寫一次（程式碼、指令、檔名、錯誤訊息原文維持原樣），"
                  f"之後每一句過程說明也用{name}。對話被壓縮過的話，摘要的語言不算數。")
        _log(local, sid, "最後回覆", stats)
        return reason
    judged = []                                       # 有內容的過程說明（全是程式碼、路徑的不算）
    for t in narration:
        st = measure(t, cfg)
        if st[0] or st[1]:
            judged.append((t, is_foreign(t, cfg, cfg["narration_min_words"], cfg["narration_min_stop"])[0]))
    foreign = [t for t, b in judged if b]
    if len(foreign) >= int(cfg["narration_min"]) and len(foreign) * 2 >= len(judged):
        sample = re.sub(r"\s+", " ", foreign[-1]).strip()[:60]
        reason = (f"回覆要用{name}{MARK}：這一輪有 {len(foreign)} 則過程說明是英文（例：「{sample}」）。"
                  f"使用者看不懂英文說明在做什麼：用{name}補一段 3 行內的說明（剛才做了什麼、結果），之後的過程說明都用{name}。"
                  "對話被壓縮過的話，摘要的語言不算數。")
        _log(local, sid, f"過程說明 {len(foreign)}/{len(judged)}", None)
        return reason
    return None


def _log(local, sid, what, stats):
    try:
        with open(os.path.join(local or LOCAL, "lang-gate.log"), "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')}\t{sid}\t擋\t{what}"
                    f"{'' if not stats else '（目標 %d、英文 %d、虛詞 %d）' % stats}\n")
    except OSError:
        pass


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        return 0
    path = data.get("transcript_path")
    if not path or not os.path.exists(path):
        return 0
    text = check(T.session_events(path, with_subagents=False, results=False), data)
    if text:
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps({"decision": "block", "reason": text}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)
