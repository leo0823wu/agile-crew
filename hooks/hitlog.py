"""hook 命中紀錄：guard_tool_input.py 每擋一次、tool_hints.py 每提醒一次，就在 `<本地>/hook-hits.log` 記一行。

用途：技能改版裡「加了一條 hook 規則」這類改動，之後有沒有用可以直接數（scripts/verify_changes.py 讀這份），
不用靠人記得回頭填成效。
格式（Tab 分隔，一行一筆）：時間（本地時間，秒）、hook（guard／hint／stop）、規則（踩坑編號，逗號分隔，可能空白）、
工作階段 id 前 8 碼、對上的訊息常數名稱（逗號分隔）。**不記訊息內容**：擋下的訊息會引用指令片段，可能帶到路徑或機密。
規則編號怎麼來：訊息裡寫到的 L-／P- 編號，加上訊息常數名稱結尾的三位數（FIX_036 → L-036）。
只在真的工作階段記：payload 要有存在的 transcript_path（測試、回放直接呼叫 hook 時沒有，就不記）。
任何錯誤都安靜略過，不能影響 hook 本身。
好幾個工作階段的 hook 會同時寫：接到檔尾前先拿鎖（locked），不然 Windows 上會掉行、行會斷成兩半。
"""
import datetime
import os
import re
import time
import zlib

LOCAL = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(os.path.expanduser("~"), ".claude", "agile-crew-local")
NAME = "hook-hits.log"
MAX_BYTES = 1_000_000     # 超過就只留後半（一行約 80 位元組，大約一萬多筆）
ID = re.compile(r"(?<![A-Za-z0-9])([LP]-\d{3})(?!\d)")     # 不用 \b：中文字緊接編號（「見L-042」）時 \b 不成立
CONST = re.compile(r"^[A-Z][A-Z0-9_]*$")


def path():
    return os.path.join(LOCAL, NAME)


def matched_consts(text, namespace):
    """text 對上了 namespace 裡哪幾個訊息常數（全大寫名稱的字串）：拿常數裡最長的那段固定文字（變數之間的）來比。
    不拿開頭比：好幾條訊息的開頭一樣（「已擋下（自動檢查）：{why}…」），拿開頭比會把別條規則也算進來。
    最長的那段不到 8 個字的不比，避免什麼都對上。"""
    out = []
    for name, tpl in (namespace or {}).items():
        if not isinstance(tpl, str) or not CONST.match(name):
            continue
        seg = _longest_literal(tpl)
        if len(seg) >= 8 and seg in text:
            out.append(name)
    return sorted(out)


def _longest_literal(tpl):
    """範本裡最長的一段固定文字。照 str.format 的規則拆：{name} 是變數；{{ }} 是大括號本身，印出來只剩一個，
    所以不能自己用正規式切（有一條訊息的範例指令裡有 {{{{…}}}}，切錯就只剩大家都一樣的開頭可以比）。"""
    try:
        import string
        parts = [lit for lit, _, _, _ in string.Formatter().parse(tpl) if lit]
    except ValueError:      # 大括號不成對的字串：不是範本，整串拿來比
        parts = [tpl]
    return max(parts, key=len, default="")[:80]


def rule_ids(text, consts):
    ids = set(ID.findall(text or ""))
    for name in consts:
        m = re.search(r"_(\d{3})$", name)
        if m:
            ids.add("L-" + m.group(1))
    return sorted(ids)


def sid(session):
    """工作階段 id 只留前 8 碼：夠分辨是哪個工作階段；整串 id 偶爾會有一段長得像電話號碼，
    本地資料夾有同步、推送前會掃個資的環境，會因為這樣整次同步被擋。"""
    return re.sub(r"[^\w-]", "_", str(session or ""))[:8]


class locked:
    """跨程序的短鎖：「讀檔 → 接到檔尾」這段一次只讓一個程序做（scripts/round_time.py 記耗時也用）。

    做法：建一個鎖檔（已存在就建不起來），做完刪掉。等超過 wait 秒還拿不到就不鎖、照做：這些紀錄是輔助的，不能讓 hook 卡住。
    鎖檔超過 STALE 秒沒刪，當成程序中途死掉留下的，清掉重拿。
    鎖檔放系統暫存資料夾、不放本地資料夾：本地資料夾有同步的環境，鎖檔剛好被同步走，另一台的 hook 會白等。
    （各工作階段的暫存資料夾不一樣的環境，鎖只在同一個工作階段裡有效；那時偶爾掉一行，讀的那一端會略過壞行。）"""
    STALE = 10

    def __init__(self, target, wait=3.0):
        # 不用 tempfile、hashlib：hook 擋下的那一次才會走到這裡，光載入這兩個模組就多幾十毫秒
        tmp = next((v for v in (os.environ.get(k) for k in ("TMPDIR", "TEMP", "TMP")) if v and os.path.isdir(v)), None)
        tmp = tmp or ("/tmp" if os.path.isdir("/tmp") else os.path.dirname(os.path.abspath(target)))
        key = zlib.crc32(os.path.normcase(os.path.abspath(target)).encode("utf-8", "replace")) & 0xFFFFFFFF
        self.lock = os.path.join(tmp, "agile-crew-%08x.lock" % key)
        self.wait = wait
        self.held = False

    def __enter__(self):
        end = time.time() + self.wait
        ghost = 0
        while True:
            try:
                os.close(os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                self.held = True
                return self
            except OSError:         # 別人拿著（Windows 上對方正在刪的那一瞬間是 PermissionError）、或資料夾不能寫
                try:
                    if time.time() - os.path.getmtime(self.lock) > self.STALE:
                        os.unlink(self.lock)
                        continue
                    ghost = 0
                except OSError:
                    ghost += 1      # 建不起來、鎖檔又不在：對方剛好刪掉，或資料夾根本不能寫
                    if ghost > 20:  # 連續這麼多次就是不能寫，不要白等到逾時
                        return self
                if time.time() >= end:
                    return self
                time.sleep(0.002 + (os.getpid() % 7) * 0.001)      # 每個程序等的時間不一樣，避免一起醒來又一起撞

    def __exit__(self, *exc):
        for _ in range(5 if self.held else 0):      # 刪不掉（防毒剛好開著它）就再試幾次：留下來會讓別人白等到 STALE
            try:
                os.unlink(self.lock)
                break
            except FileNotFoundError:
                break
            except OSError:
                time.sleep(0.005)
        return False


def append(p, text):
    """把 text 接到 p 的檔尾。呼叫端要先拿 locked(p)（record 與 round_time 都是）。"""
    with open(p, "ab") as f:
        f.write(text.encode("utf-8"))


def record(hook, text, payload, namespace=None):
    """記一筆命中。hook＝guard／hint／stop；text＝給 Claude 看的訊息；payload＝hook 收到的 JSON；namespace＝呼叫端的 globals()。"""
    try:
        tp = (payload or {}).get("transcript_path")
        if not text or not tp or not os.path.exists(tp):
            return False
        consts = matched_consts(text, namespace)
        line = "\t".join([
            datetime.datetime.now().isoformat(timespec="seconds"),
            hook,
            ",".join(rule_ids(text, consts)),
            sid(payload.get("session_id")),
            ",".join(consts),
        ]) + "\n"
        p = path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with locked(p, wait=1.0):       # hook 在使用者等的路上，最多等 1 秒
            if os.path.exists(p) and os.path.getsize(p) > MAX_BYTES:
                with open(p, "rb") as f:
                    tail = f.read()[-MAX_BYTES // 2:]
                with open(p, "wb") as f:
                    f.write(tail[tail.find(b"\n") + 1:])
            append(p, line)
        return True
    except Exception:
        return False


def read(since=None):
    """→ [dict(ts, hook, ids, session, consts)]；since（datetime.date）之後（不含當天）的才要。讀不到回空清單。"""
    out = []
    try:
        with open(path(), encoding="utf-8", errors="replace") as f:     # 檔案裡有壞掉的位元組也照讀，那一行多半欄位不對會被略過
            for line in f:
                c = line.rstrip("\r\n").split("\t")
                if len(c) < 5:
                    continue
                try:
                    ts = datetime.datetime.fromisoformat(c[0])
                except ValueError:
                    continue
                if since and ts.date() <= since:
                    continue
                out.append({"ts": ts, "hook": c[1], "ids": [x for x in c[2].split(",") if x],
                            "session": c[3], "consts": [x for x in c[4].split(",") if x]})
    except OSError:
        pass
    return out
