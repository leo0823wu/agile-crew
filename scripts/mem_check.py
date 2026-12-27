"""開工、驗收前看記憶體夠不夠：可以同時跑幾件重的事，不夠就說誰吃最多、請使用者關什麼。

由來：驗收時可用記憶體只剩 0.7～2 GB，還把開發站、資料庫、打包疊著跑，每一步都變慢，流程測試撞到時間上限、紅了又花時間查原因。

用法：python -X utf8 -I mem_check.py [要跑的事 …] [--json]
  要跑的事（可給好幾個，會加總）：資料庫、映像站、開發站、瀏覽器、打包、單元測試；也可以直接給 GB 數（例：1.5）
  例：mem_check.py 開發站 瀏覽器　→ 看現在能不能開發站＋瀏覽器測試一起跑
  不給就只報現況與建議。
exit：0 夠；1 不夠（照印出來的建議做：改用吃得少的跑法、排隊跑、或請使用者關程式）；2 讀不到。
只讀，不會關任何程式。請使用者關程式時，照印出來的名稱講，不要自己關別人的。
"""
import json
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")
# 一件事大概吃多少（GB）。開發站、映像站、資料庫是實測值（Next.js 15、Supabase 精簡版一套），其他是抓寬一點的估計
NEED = {"資料庫": 0.5, "映像站": 0.2, "開發站": 2.0, "瀏覽器": 0.5, "打包": 2.5, "單元測試": 1.0}
KEEP = 0.5          # 留給系統和 Claude 的；低於這個，整台會開始用硬碟當記憶體，全部一起變慢。
                    # 實測：可用 1.5 GB 時跑 1.0 GB 的流程測試，跟記憶體夠的時候一樣快（88 秒對 98 秒），留 0.8 太嚴
LIGHTER = {"開發站": "改測打包好的映像或正式建置（少約 1.8 GB，也不用等編譯）",
           "打包": "先把開發站、瀏覽器關掉再打包",
           "單元測試": "只跑受影響的（pick_tests.py），或分兩半跑"}


def run(args):
    try:
        return subprocess.run(args, capture_output=True, timeout=20).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return ""


def memory():
    """→ (可用 GB, 全部 GB)。"""
    if os.name == "nt":
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in (
                "total", "avail", "total_page", "avail_page", "total_virtual", "avail_virtual", "avail_ext")]
        s = Status()
        s.length = ctypes.sizeof(Status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
            return None
        return s.avail / 2**30, s.total / 2**30
    if os.path.exists("/proc/meminfo"):
        kv = dict(re.findall(r"^(\w+):\s+(\d+) kB", open("/proc/meminfo").read(), re.M))
        return int(kv["MemAvailable"]) / 2**20, int(kv["MemTotal"]) / 2**20
    out = run(["vm_stat"])                      # macOS
    page = re.search(r"page size of (\d+)", out)
    total = run(["sysctl", "-n", "hw.memsize"]).strip()
    if not page or not total.isdigit():
        return None
    free = sum(int(n) for n in re.findall(r"Pages (?:free|inactive|speculative|purgeable):\s+(\d+)", out))
    return free * int(page.group(1)) / 2**30, int(total) / 2**30


def biggest(n=5):
    """同名的程式加總，最大的幾個 → [(名稱, 個數, GB)]。"""
    group = {}
    if os.name == "nt":
        # 不用 tasklist：記憶體不夠時它要 30 秒以上才回（2026-12-26 實測 37 秒，同時間 Get-Process 0.3 秒），剛好在最需要時列不出來
        for line in run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                         "Get-Process | ForEach-Object { '{0}|{1}' -f $_.Name, [int64]($_.WorkingSet64 / 1KB) }"]).splitlines():
            name, _, kb = line.strip().rpartition("|")
            if name and kb.isdigit():
                k = group.setdefault(name, [0, 0])
                k[0] += 1
                k[1] += int(kb)
    else:
        for line in run(["ps", "-axo", "rss=,comm="]).splitlines():
            m = re.match(r"\s*(\d+)\s+(.+)", line)
            if m:
                k = group.setdefault(os.path.basename(m.group(2).strip()), [0, 0])
                k[0] += 1
                k[1] += int(m.group(1))
    top = sorted(((k, c, kb / 2**20) for k, (c, kb) in group.items()), key=lambda x: -x[2])
    return [t for t in top if t[2] >= 0.3 and t[0] not in ("Memory Compression", "System", "Registry")][:n]


def judge(avail, wants):
    """→ (夠不夠, 需要幾 GB)。"""
    need = sum(NEED[w] if w in NEED else float(w) for w in wants)
    return avail + 1e-9 >= need + KEEP, need


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if "-h" in sys.argv or "--help" in sys.argv:
        print(__doc__)
        return 0
    bad = [a for a in args if a not in NEED and not re.fullmatch(r"\d+(\.\d+)?", a)]
    if bad:
        print(f"不認得：{'、'.join(bad)}。可以用：{'、'.join(NEED)}，或直接給 GB 數")
        return 2
    m = memory()
    if not m:
        print("讀不到記憶體")
        return 2
    avail, total = m
    ok, need = judge(avail, args)
    if "--json" in sys.argv:
        print(json.dumps({"available_gb": round(avail, 2), "total_gb": round(total, 1), "need_gb": need, "ok": ok}))
        return 0 if ok else 1
    print(f"可用 {avail:.1f} GB（全部 {total:.1f} GB）")
    if args:
        print(f"要跑 {'＋'.join(args)}：約 {need:.1f} GB，另外留 {KEEP} GB 給系統 → {'✅ 可以一起跑' if ok else '🔴 不夠，不要一起開'}")
    else:
        fit = [k for k in NEED if judge(avail, [k])[0]]
        print("一次跑一件，現在跑得動的：" + ("、".join(fit) or "都不行"))
        ok = bool(fit)
    if not ok:
        for a in args:
            if a in LIGHTER:
                print(f"  {a}：{LIGHTER[a]}")
        if len(args) > 1:
            print("  或排隊跑，一次一件")
        top = biggest()
        if top:
            print("現在吃最多的：" + "、".join(f"{n} {g:.1f} GB（{c} 個）" for n, c, g in top))
            print("還是不夠，就請使用者關掉不用的程式或分頁，講清楚關哪個、會多出多少")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
