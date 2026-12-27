"""token 花費細項：照牌價估算，找出「可以省的地方」。唯讀，不經過模型。每週報表（token_weekly.py）會附上這一節。

用法：python -X utf8 -I token_detail.py --since 2026-01-05 --until 2026-01-12      （UTC，可給到秒；--until 不含）

看這幾個數字（L-282）：
  - 一次只做一個動作的呼叫占比：每來回一次都要重帶整段對話，互不相依的指令、讀檔、改檔要併在同一則送
  - 快取過期、整段重寫的次數與花費：閒置超過 1 小時再回到大對話，整段要重新寫入
  - 被子工作階段回報叫醒的輪數：交接後沒脫離上層，下層每做完一輪上層就被叫醒一次
  - 自動壓縮次數：對話拖到容量上限才被迫摘要
  - 子代理用哪個模型
  - 載入團隊技能後、動手前讀進來的內容：分「技能與專案紀錄」（可以砍）與「工作本身」（查問題、讀要改的檔）

金額用下面的牌價表估（每百萬 token 美元：輸入、輸出、讀快取、寫快取 5 分鐘、寫快取 1 小時）。
訂閱方案不是照這個金額收費，只用來看比例；牌價會變，改 PRICES 即可。
紀錄裡沒有拆「5 分鐘／1 小時」的寫入一律當 1 小時價，會略為高估。
"""
import collections
import datetime
import glob
import io
import json
import os
import re
import statistics
import sys

ROOT = os.path.join(os.path.expanduser("~"), ".claude", "projects")
PRICES = [("opus-5-6", (4, 20, .2, 5, 8)), ("opus-5-5", (4, 20, .2, 5, 8)), ("fable", (8, 40, .2, 10, 16)), ("sonnet", (2, 10, .1, 2.5, 4)),
          ("haiku", (1, 5, .1, 1.25, 2)), ("opus", (5, 25, .5, 6.25, 10))]
DEFAULT_PRICE = PRICES[0][1]
CHEAP = ("sonnet", "haiku")
BIG = 100000          # context 超過這個數、而且一半以上是新寫入的，算「整段重寫」
IDLE = 3600           # 距上一步超過這麼久算閒置（快取最長保留 1 小時）
EDIT = {"Edit", "Write", "NotebookEdit"}
SKILL_NAMES = ("agile-crew", "dev-team")
RECORD_FILES = ("專案紀錄", "專案知識", "CLAUDE.md")
SR = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
TAG = re.compile(r"<([a-zA-Z][\w\-]*)")
TRIGGER_NAMES = {"side-sessions-event": "子工作階段回報（叫醒上層）", "task-notification": "背景工作完成",
                 "scheduled-task": "排程任務"}


def price(model, u):
    p = next((v for k, v in PRICES if k in (model or "")), DEFAULT_PRICE)
    cc = u.get("cache_creation") or {}
    w1h, w5 = cc.get("ephemeral_1h_input_tokens", 0), cc.get("ephemeral_5m_input_tokens", 0)
    if not (w1h + w5):
        w1h = u.get("cache_creation_input_tokens", 0)
    return {"in": u.get("input_tokens", 0) * p[0] / 1e6, "out": u.get("output_tokens", 0) * p[1] / 1e6,
            "read": u.get("cache_read_input_tokens", 0) * p[2] / 1e6, "write": (w5 * p[3] + w1h * p[4]) / 1e6}


def ctx(u):
    return u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)


def epoch(ts):
    try:
        ts = ts if len(ts) > 10 else ts + "T00:00:00"      # 只給日期
        return datetime.datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp()
    except (ValueError, TypeError):
        return 0


def trigger(text):
    """這一輪是誰觸發的。"""
    r = SR.sub("", text).strip()
    if not r:
        return "只有系統提醒"
    if r.startswith("This session is being continued") or "continued from a previous conversation" in r[:200]:
        return "自動壓縮後接續"
    if r.startswith("Background (from") or r.startswith("交接單："):
        return "交接開場"
    m = TAG.match(r)
    if m and m.group(1) == "pasted_content":      # 使用者貼上的內容
        return "使用者打字"
    if m:
        return TRIGGER_NAMES.get(m.group(1), "其他自動（<%s>）" % m.group(1))
    return "使用者打字"


def overhead(name, inp):
    """這次工具呼叫讀進來的是不是「技能與專案紀錄」（True），還是工作本身（False）。"""
    if name == "Skill":
        return True
    if name == "Read":
        fp = str(inp.get("file_path", ""))
        return any(k in fp for k in SKILL_NAMES) or any(k in os.path.basename(fp.replace("\\", "/")) for k in RECORD_FILES)
    if name in ("Bash", "PowerShell"):
        return any(k in str(inp.get("command", "")) for k in SKILL_NAMES)
    return False


def parse(path):
    """依序回傳：['u', 文字, 時間]、['a', 訊息編號, usage, [(工具, id, 是否技能與紀錄, 是否改檔)], 時間, 模型]、['r', id, 字數, 時間]"""
    out, idx = [], {}
    try:
        f = io.open(path, "rb")
    except OSError:
        return out
    for line in f:
        if b'"assistant"' not in line and b'"user"' not in line:
            continue
        try:
            o = json.loads(line.decode("utf-8", errors="replace"))
        except ValueError:
            continue
        m = o.get("message") or {}
        t = o.get("timestamp") or ""
        c = m.get("content")
        if o.get("type") == "assistant":
            mid = m.get("id") or o.get("uuid")
            tools = []
            for b in c or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    nm, inp = b.get("name") or "", b.get("input") or {}
                    fp = str(inp.get("file_path", ""))
                    real_edit = nm in EDIT and "scratchpad" not in fp and (os.sep + "memory" + os.sep) not in fp
                    tools.append((nm, b.get("id"), overhead(nm, inp), real_edit,
                                  nm == "Skill" and any(k in str(inp.get("skill", "")) for k in SKILL_NAMES)))
            if mid in idx:
                e = out[idx[mid]]
                e[2] = m.get("usage") or e[2]
                e[3].extend(tools)
            else:
                idx[mid] = len(out)
                out.append(["a", mid, m.get("usage") or {}, tools, t, m.get("model", "")])
        elif o.get("type") == "user":
            if isinstance(c, str):
                if not o.get("isMeta") and c.strip():
                    out.append(["u", c, t])
                continue
            parts = [b for b in (c or []) if isinstance(b, dict)]
            results = [b for b in parts if b.get("type") == "tool_result"]
            if results:
                for b in results:
                    cc = b.get("content")
                    n = len(cc) if isinstance(cc, str) else sum(
                        len(x.get("text", "")) for x in (cc or []) if isinstance(x, dict) and x.get("type") == "text")
                    out.append(["r", b.get("tool_use_id"), n, t])
            elif not o.get("isMeta"):
                txt = " ".join(b.get("text", "") for b in parts if b.get("type") == "text")
                if txt.strip():
                    out.append(["u", txt, t])
    return out


def collect(lo, hi, root=None):
    root = root or ROOT
    C = collections.Counter
    S = {"main": 0.0, "parts": C(), "calls": 0, "tool_calls": 0, "single": 0, "single_cost": 0.0,
         "rewrite_n": 0, "rewrite": 0.0, "rewrite_idle": 0.0, "trig": C(), "trig_n": C(),
         "wake_idle_n": 0, "wake_idle": 0.0, "compact": 0, "sub": C(), "sub_n": 0,
         "skill_turns": [], "skill_over": 0, "skill_work": 0}
    floor = epoch(lo) - 86400
    seen = set()
    for p in glob.glob(os.path.join(root, "*", "*.jsonl")):
        try:
            if os.path.getmtime(p) < floor:
                continue
        except OSError:
            continue
        cur, prev_t, first_call, first_in_turn = "接續", 0, True, False
        over_ids, pre = {}, None      # pre：載入技能後、動手前累計的字數 [技能與紀錄, 工作本身]
        for e in parse(p):
            if e[0] == "u":
                if pre is not None:
                    S["skill_turns"].append(sum(pre))
                    pre = None
                cur, first_in_turn = trigger(e[1]), True
                if lo <= e[2] < hi:
                    S["trig_n"][cur] += 1
                    if cur == "自動壓縮後接續":
                        S["compact"] += 1
                continue
            if e[0] == "r":
                if pre is not None and lo <= e[3] < hi:
                    k = 0 if over_ids.get(e[1]) else 1
                    pre[k] += e[2]
                    S["skill_over" if k == 0 else "skill_work"] += e[2]
                continue
            t = epoch(e[4])
            gap = t - prev_t if prev_t else 0
            prev_t = t or prev_t
            inwin = lo <= e[4] < hi
            for nm, tid, ov, real_edit, is_skill in e[3]:
                over_ids[tid] = ov
                if inwin and is_skill and pre is None:
                    pre = [0, 0]
                if real_edit and pre is not None:
                    S["skill_turns"].append(sum(pre))
                    pre = None
            if not inwin or e[1] in seen:
                first_call = first_in_turn = False
                continue
            seen.add(e[1])
            u = e[2]
            c = ctx(u)
            if not c:
                continue
            pr = price(e[5], u)
            w = sum(pr.values())
            S["main"] += w
            S["calls"] += 1
            for k, v in pr.items():
                S["parts"][k] += v
            S["trig"][cur] += w
            if e[3]:
                S["tool_calls"] += 1
                if len(e[3]) == 1:
                    S["single"] += 1
                    S["single_cost"] += w
            if not first_call and c > BIG and u.get("cache_creation_input_tokens", 0) > 0.5 * c:
                S["rewrite_n"] += 1
                S["rewrite"] += pr["write"]
                if gap > IDLE:
                    S["rewrite_idle"] += pr["write"]
                    if first_in_turn and cur == TRIGGER_NAMES["side-sessions-event"]:
                        S["wake_idle_n"] += 1
                        S["wake_idle"] += pr["write"]
            first_call = first_in_turn = False
        if pre is not None:
            S["skill_turns"].append(sum(pre))
        for sp in glob.glob(os.path.join(p[:-6], "subagents", "*.jsonl")):
            w, mdl = 0.0, ""
            for e in parse(sp):
                if e[0] != "a" or not (lo <= e[4] < hi) or e[1] in seen:
                    continue
                seen.add(e[1])
                w += sum(price(e[5], e[2]).values())
                mdl = e[5] or mdl
            if w:
                S["sub"][mdl or "?"] += w
                S["sub_n"] += 1
    return S


def pct(a, b):
    return "%.0f%%" % (100.0 * a / b) if b else "—"


def section(lo, hi, root=None):
    """報表的一節（Markdown 行的清單）。"""
    S = collect(lo, hi, root)
    sub = sum(S["sub"].values())
    tot = S["main"] + sub
    L = ["## 照牌價估的花費與可以省的地方", ""]
    if not tot:
        return L + ["- 這段期間沒有使用紀錄。"]
    wake = TRIGGER_NAMES["side-sessions-event"]
    cheap = sum(v for k, v in S["sub"].items() if any(c in k for c in CHEAP))
    L += ["- 照牌價約 **%.0f 美元**（主對話 %.0f、子代理 %.0f）。訂閱方案不是照這個金額收費，只用來看比例。" % (tot, S["main"], sub),
          "- 主對話組成：每一步重帶舊內容 %s、新寫入 %s、輸出 %s" % (
              pct(S["parts"]["read"], S["main"]), pct(S["parts"]["write"], S["main"]), pct(S["parts"]["out"], S["main"])),
          "- **一次只做一個動作的呼叫**：%d 次，占有用工具的呼叫 **%s**（花費 %.0f 美元）——互不相依的指令、讀檔、改檔併在同一則送，這個數字要往下。"
          % (S["single"], pct(S["single"], S["tool_calls"]), S["single_cost"]),
          "- **快取過期、整段重寫**：%d 次、%.0f 美元（%s）；其中距上一步超過 1 小時的 %.0f 美元。"
          % (S["rewrite_n"], S["rewrite"], pct(S["rewrite"], tot), S["rewrite_idle"]),
          "- **被子工作階段回報叫醒**：%d 輪、%.0f 美元；其中上層已閒置超過 1 小時、整段重寫的 %d 輪、%.0f 美元——交接後脫離上層，這個數字要是 0。"
          % (S["trig_n"][wake], S["trig"][wake], S["wake_idle_n"], S["wake_idle"]),
          "- **自動壓縮**：%d 次（對話拖到容量上限才被迫摘要；該更早交接）。" % S["compact"],
          "- **子代理**：%d 個；用較便宜模型的占子代理花費 %s（%s）。" % (
              S["sub_n"], pct(cheap, sub), "、".join("%s %.0f 美元" % (k, v) for k, v in S["sub"].most_common(5)) or "無")]
    st = S["skill_turns"]
    if st:
        both = S["skill_over"] + S["skill_work"]
        L.append("- **載入團隊技能後、動手前讀進來的**（%d 輪，每輪中位數 %.1f 萬字）：技能與專案紀錄 %.0f 萬字（%s，這一塊可以砍）、"
                 "工作本身 %.0f 萬字（查問題的指令、要改的檔）。" % (
                     len(st), statistics.median(st) / 1e4, S["skill_over"] / 1e4, pct(S["skill_over"], both), S["skill_work"] / 1e4))
    L += ["", "| 這一輪是誰觸發的 | 花費 | 占主對話 | 輪數 |", "|---|---|---|---|"]
    for k, v in S["trig"].most_common():
        L.append("| %s | %.0f 美元 | %s | %d |" % (k, v, pct(v, S["main"]), S["trig_n"][k]))
    return L


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    a = sys.argv[1:]
    if "--since" not in a:
        print(__doc__)
        return 1
    lo = a[a.index("--since") + 1]
    hi = a[a.index("--until") + 1] if "--until" in a else "9999"
    print("\n".join(section(lo, hi)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
