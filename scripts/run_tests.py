"""一次跑技能裡所有的測試（hooks/test_*.py、scripts/test_*.py），並檢查「印出的 failures」跟結束碼對得上。

由來（L-046）：有一支測試失敗時只印 `failures: N`、結束碼還是 0，自動化流程（例：故意改壞檔案、看測試會不會紅）就看不到失敗。
用法：python -I ~/.claude/skills/agile-crew/scripts/run_tests.py
"""
import glob
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.stdout.reconfigure(encoding="utf-8")
SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKERS = max(1, min(4, (os.cpu_count() or 2) // 2))      # 最多同時 4 支，留一半的核心給別的工作


def has_exit(path):
    """測試檔有沒有設結束碼。現在全綠也要查：等到有失敗才發現結束碼是 0 就太晚了（L-046 又一次）。"""
    with open(path, encoding="utf-8", errors="replace") as f:
        return "sys.exit(" in f.read()


def run_one(path):
    """跑一支測試，回傳 (結果, 秒數)。每支各開自己的程序與暫存資料夾，可以同時跑。"""
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", "-I", path], capture_output=True, timeout=900)
    except subprocess.TimeoutExpired:      # 一支逾時不影響其他支的結果
        r = subprocess.CompletedProcess(path, 124, b"", "超過 900 秒沒跑完".encode("utf-8"))
    return r, time.time() - t0


def main():
    tests = sorted(glob.glob(os.path.join(SKILL, "hooks", "test_*.py")) + glob.glob(os.path.join(SKILL, "scripts", "test_*.py")))
    bad = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(run_one, tests))      # 照檔名順序印，跟一支一支跑的輸出一樣
    for t, (r, sec) in zip(tests, results):
        out = r.stdout.decode("utf-8", "replace")
        m = re.findall(r"failures:\s*(\d+)", out)
        printed = int(m[-1]) if m else None
        fails_in_text = len(re.findall(r"^FAIL\b", out, re.M))
        if printed is None:
            status = "沒印 failures（看不出結果）"
            bad += 1
        elif (printed > 0 or fails_in_text > 0) and r.returncode == 0:
            status = f"失敗 {max(printed, fails_in_text)} 項，但結束碼是 0（無聲失效，要補 sys.exit）"
            bad += 1
        elif printed == 0 and r.returncode != 0:
            status = f"印 0 失敗，但結束碼 {r.returncode}（看 stderr）"
            bad += 1
        elif printed > 0:
            status = f"失敗 {printed} 項"
            bad += 1
        elif not has_exit(t):
            status = "沒有 sys.exit（之後有失敗時結束碼也會是 0，直接跑這一支的流程看不到；檔尾補 sys.exit(1 if fail else 0)）"
            bad += 1
        else:
            status = "0 失敗"
        print(f"{'OK ' if status == '0 失敗' else 'NG '} {os.path.relpath(t, SKILL)}：{status}（{sec:.0f} 秒）")
        if r.returncode != 0 and r.stderr.strip():
            print("    " + r.stderr.decode("utf-8", "replace").strip().splitlines()[-1][:200])
    print(f"共 {len(tests)} 支，有問題 {bad} 支")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
