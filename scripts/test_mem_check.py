"""mem_check.py 的測試。用法：python -X utf8 -I test_mem_check.py（全部通過 exit 0）"""
import importlib.util
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "mem_check.py")
spec = importlib.util.spec_from_file_location("src", SCRIPT)
src = importlib.util.module_from_spec(spec)
spec.loader.exec_module(src)
fail = 0


def check(name, ok, info=""):
    global fail
    fail += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"　{info}"))


def cli(*a):
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", SCRIPT, *a], capture_output=True)
    return r.returncode, r.stdout.decode("utf-8", "replace")


m = src.memory()
check("讀得到這台的記憶體，數字合理", bool(m) and 0 < m[0] < m[1] < 4096, m)
one = src.NEED["開發站"]
check("剛好夠", src.judge(one + src.KEEP, ["開發站"]) == (True, one))
check("差一點就不夠", not src.judge(one + src.KEEP - 0.01, ["開發站"])[0])
check("好幾件會加總，也可以直接給數字", src.judge(99, ["資料庫", "1.5"])[1] == src.NEED["資料庫"] + 1.5)
top = src.biggest()
check("列得出吃最多的程式，而且由大到小", bool(top) and [t[2] for t in top] == sorted((t[2] for t in top), reverse=True), top)
rc, out = cli("9999")
check("不夠 → 結束碼 1，印出吃最多的", rc == 1 and "不夠" in out and "現在吃最多的" in out, out)
rc, out = cli("打包", "亂寫")
check("不認得的名稱 → 結束碼 2，列出可以用的", rc == 2 and "開發站" in out, out)
print(f"failures: {fail}")
sys.exit(1 if fail else 0)
