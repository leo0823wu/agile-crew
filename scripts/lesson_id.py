"""踩坑表的編號：加鎖取號（好幾個工作階段同時寫也不會撞號）、查一條的完整內容、檢查兩層對不對得起來。

新編號＝（技能規則層、本地 lessons-local.md 已用的編號，以及取號紀錄裡取過的編號）最大值 + 1。
取號的同時寫進取號紀錄，別的工作階段就拿不到同一號。鎖與紀錄放本地資料夾（見 references/shareable.md）。

用法（一律 python -I）：
  python -I lesson_id.py next [--note "一句話說明"]   取一個技能用的新編號並印出（例：L-093）
  python -I lesson_id.py next --local [--note ...]     取一個本地專屬的編號（P-001～），寫進 <本地>/lessons-local.md
  python -I lesson_id.py show L-014 [L-146 ...]        印出規則那一列＋細節原文＋本地細節（要查經過、完整步驟時用，不用讀整個檔）
  python -I lesson_id.py retire L-097 --note "原因"    取了號但不寫了：標成作廢（號碼不再用，check 不再提）
  python -I lesson_id.py check                         檢查重號、兩層對應（每條規則都要有細節、格式要對）；有問題 exit 1

兩組編號分開：技能的通用經驗用 L-，只適用本地的用 P-。這樣技能之後更新新增的 L- 編號，不會跟你本地的撞號。
"""
import argparse
import datetime
import os
import re
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lessonlib as LL  # noqa: E402

LOCAL = LL.LOCAL
LOCK = os.path.join(LOCAL, ".lesson_id.lock")
LOG = os.path.join(LOCAL, "lesson-ids.log")
RETIRED = "作廢："        # 取號紀錄裡 note 這樣開頭的：號碼不再用，也不再提醒


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def used_ids(prefix="L"):
    """{編號: [出現的檔名, ...]}，只算表格列；本地檔的〈本地細節〉是同編號的補充，不算。"""
    seen = {}
    for r in LL.rows():
        if r["id"].startswith(prefix + "-"):
            seen.setdefault(int(r["id"][2:]), []).append(r["file"])
    return seen


def local_detail_rows():
    """本地〈本地細節〉表的列：{編號: [整列, ...]}。"""
    out = {}
    if os.path.exists(LL.local_path()):
        for sec in re.findall(r"^## 本地細節.*?(?=^## |\Z)", read(LL.local_path()), re.M | re.S):
            for line in sec.splitlines():
                m = re.match(r"^\|\s*([LP]-\d{3,})\b", line)
                if m:
                    out.setdefault(m.group(1), []).append(line)
    return out


def reserved_ids(prefix="L"):
    if not os.path.exists(LOG):
        return set()
    return {int(m) for m in re.findall(r"^" + prefix + r"-(\d+)\t", read(LOG), re.M)}


def retired_ids(prefix="L"):
    if not os.path.exists(LOG):
        return set()
    return {int(m) for m in re.findall(r"^" + prefix + r"-(\d+)\t[^\t\n]*\t" + RETIRED, read(LOG), re.M)}


class Lock:
    def __enter__(self):
        os.makedirs(LOCAL, exist_ok=True)
        deadline = time.time() + 15
        while True:
            try:
                self.fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, str(os.getpid()).encode())
                return self
            except FileExistsError:
                try:  # 拿鎖的程式當掉留下的鎖，30 秒後視為過期
                    if time.time() - os.path.getmtime(LOCK) > 30:
                        os.unlink(LOCK)
                        continue
                except FileNotFoundError:
                    continue
                if time.time() > deadline:
                    sys.exit("拿不到鎖（另一個工作階段正在取號），稍後再試")
                time.sleep(0.2)

    def __exit__(self, *exc):
        os.close(self.fd)
        os.unlink(LOCK)


def cmd_next(note, prefix):
    with Lock():
        taken = set(used_ids(prefix)) | reserved_ids(prefix)
        n = max(taken or {0}) + 1
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        with open(LOG, "a", encoding="utf-8", newline="") as f:
            f.write(f"{prefix}-{n:03d}\t{stamp}\t{note or ''}\n")
    print(f"{prefix}-{n:03d}")


def cmd_retire(ids, note):
    if not ids or not note:
        sys.exit("用法：lesson_id.py retire L-097 --note \"原因\"")
    with Lock():
        for lid in ids:
            prefix, n = lid[0].upper(), int(lid[2:])
            if n in used_ids(prefix):
                sys.exit(f"{lid} 已經寫在踩坑表裡，不能作廢")
            if n not in reserved_ids(prefix):
                sys.exit(f"{lid} 沒有取過號")
            stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            with open(LOG, "a", encoding="utf-8", newline="") as f:
                f.write(f"{prefix}-{n:03d}\t{stamp}\t{RETIRED}{note}\n")
            print(f"{prefix}-{n:03d} 作廢")


def cmd_show(ids):
    """一條的完整內容：規則那一列、細節原文、本地的列與本地細節。"""
    rules = {r["id"]: r for r in LL.rows()}
    detail, local = LL.details(), local_detail_rows()
    missing = 0
    for lid in [i.upper() for i in ids]:
        r = rules.get(lid)
        if not r and lid not in detail and lid not in local:
            print(f"## {lid}\n找不到（沒有這個編號，或已作廢）\n")
            missing = 1
            continue
        print(f"## {lid}" + (f"（{r['file']}:{r['line']}｜{r['sec']}｜再犯 {r['rep']}）" if r else "（沒有規則列）"))
        if r:
            print(f"規則：{r['how']}")
            if r["cols"] >= 5:
                print(f"經過：{r['what']}")
            elif r["mech"]:
                print(f"機制：{r['mech']}")
        if detail.get(lid):
            print("\n" + detail[lid])
        for line in local.get(lid, []):
            print("\n本地細節：" + line)
        print()
    sys.exit(missing)


def cmd_check():
    problems = list(LL.check_layers())
    only_local = local_detail_rows()
    for prefix in ("L", "P"):
        seen = used_ids(prefix)
        for i, where in sorted(seen.items()):
            if len(where) > 1:
                problems.append(f"{prefix}-{i:03d} 重號：出現在 {', '.join(where)}")
        top = max(set(seen) | reserved_ids(prefix) or {0})
        unused = sorted(reserved_ids(prefix) - set(seen) - retired_ids(prefix))
        lone = [i for i in unused if f"{prefix}-{i:03d}" in only_local]
        unused = [i for i in unused if i not in lone]
        label = "技能" if prefix == "L" else "本地專屬"
        print(f"{label}（{prefix}-）已用 {len(seen)} 個，最大 {prefix}-{top:03d}；下一個 {prefix}-{top + 1:03d}")
        if unused:
            print("  取了號但還沒寫進 lessons（可能寫一半或放棄；確定不寫就 retire）：" + "、".join(f"{prefix}-{i:03d}" for i in unused))
        if lone:
            print("  只有本地細節、技能沒有通用規則（通用的做法要補一列規則）：" + "、".join(f"{prefix}-{i:03d}" for i in lone))
    for p in problems:
        print("問題：" + p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["next", "check", "show", "retire"])
    ap.add_argument("ids", nargs="*", help="show／retire 的編號（L-014 …）")
    ap.add_argument("--note", default="")
    ap.add_argument("--local", action="store_true", help="取本地專屬編號（P-）")
    a = ap.parse_args()
    bad = [i for i in a.ids if not re.fullmatch(r"[LP]-\d{3,}", i.upper())]
    if bad or (a.action == "show" and not a.ids):
        sys.exit("編號要寫成 L-014 這種格式：" + "、".join(bad or ["（沒有給編號）"]))
    if a.action == "next":
        cmd_next(a.note, "P" if a.local else "L")
    elif a.action == "show":
        cmd_show(a.ids)
    elif a.action == "retire":
        cmd_retire(a.ids, a.note)
    else:
        cmd_check()
