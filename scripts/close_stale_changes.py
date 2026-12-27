"""把改版紀錄裡「改了很久、一直沒驗證」的列結案，讓待驗證清單只剩還追得到的。

由來（L-280）：每次回顧都往改版紀錄加列，但「回頭看有沒有效」沒人做，待驗證累積到一百多處，
開工提醒每次列一長串，等於沒有人會看。超過期限還沒碰到同類工作的，標「未驗證結案」：
不算有效、也不算沒效；之後又碰到同一個問題，另開新列處理。

用法：
  python -X utf8 -I close_stale_changes.py              只列出會結案的列（不改檔）
  python -X utf8 -I close_stale_changes.py --apply      寫回；先備份到 <本地>/_archive/
  --days N     超過幾天算過期（預設 30）
  --today YYYY-MM-DD   測試用

只動 `<本地>/skill-changelog.md`〈改版紀錄〉第 5 欄「成效」。已經填 ✅／❌／➖／部分有效 的不動。
欄位數不是 5 的列（內容裡有直線符號）不動，印出來請人看。
"""
import argparse
import datetime
import os
import re
import shutil
import sys

LOCAL = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(os.path.expanduser("~"), ".claude", "agile-crew-local")
DONE = re.compile(r"^(✅|❌|➖|部分有效)")
ROW = re.compile(r"^\| (\d{4}-\d{2}-\d{2}) ")


def is_pending(mark):
    """成效欄還沒有結論：空白、⏳、待驗證、待觀察都算。session_brief.py 用同一個判斷。"""
    return not DONE.match(mark.strip())


def plan(text, today, days):
    """回傳 (新的全文, 要結案的列, 格式不合沒動的列)。只看〈改版紀錄〉段落。"""
    lines = text.split("\n")
    in_sec, closed, odd = False, [], []
    for i, line in enumerate(lines):
        if line.startswith("## "):
            in_sec = line.startswith("## 改版紀錄")
            continue
        m = ROW.match(line) if in_sec else None
        if not m:
            continue
        date = datetime.date.fromisoformat(m.group(1))
        if (today - date).days <= days:
            continue
        body = line.rstrip()
        if not body.endswith("|"):
            odd.append((i + 1, line[:80]))
            continue
        cut = body[:-1].rfind("|")
        mark = body[cut + 1:-1].strip()
        if not is_pending(mark):
            continue
        if len(body.strip("|").split("|")) != 5:
            odd.append((i + 1, line[:80]))
            continue
        note = re.sub(r"^(⏳\s*)?(待驗證|待觀察)?\s*", "", mark).strip(" ；;，,。")
        new = f"➖ 未驗證結案（{today.isoformat()}：超過 {days} 天沒碰到同類工作）"
        if note:
            new += f"；原註記：{note}"
        lines[i] = body[:cut + 1] + " " + new + " |"
        closed.append((i + 1, m.group(1), line[:80]))
    return "\n".join(lines), closed, odd


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--today")
    a = ap.parse_args()
    today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
    path = os.path.join(LOCAL, "skill-changelog.md")
    if not os.path.exists(path):
        print("找不到改版紀錄：" + path)
        return 2
    with open(path, encoding="utf-8", newline="") as f:
        raw = f.read()
    eol = "\r\n" if "\r\n" in raw else "\n"
    new, closed, odd = plan(raw.replace("\r\n", "\n"), today, a.days)
    for n, date, head in closed[:10]:
        print(f"結案 第 {n} 行 {date} {head}")
    if len(closed) > 10:
        print(f"…另有 {len(closed) - 10} 列")
    for n, head in odd:
        print(f"格式不合沒動 第 {n} 行 {head}")
    print(f"超過 {a.days} 天還沒驗證：{len(closed)} 列；格式不合 {len(odd)} 列；" + ("已寫回" if a.apply and closed else "沒改檔"))
    if a.apply and closed:
        arch = os.path.join(LOCAL, "_archive")
        os.makedirs(arch, exist_ok=True)
        shutil.copy2(path, os.path.join(arch, f"skill-changelog-before-close-{today.isoformat()}.md"))
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(new.replace("\n", eol))
    return 0


if __name__ == "__main__":
    sys.exit(main())
