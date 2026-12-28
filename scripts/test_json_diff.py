"""json_diff.py 的情境測試：畫面看不出來的差別要抓到，一樣的不能誤報，比不了的不能說一樣。

python -X utf8 -I ~/.claude/skills/agile-crew/scripts/test_json_diff.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "json_diff.py")
TMP = tempfile.mkdtemp(prefix="json_diff_")
fail = 0


def write(rel, value):
    p = os.path.join(TMP, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
    return p


def run(*args):
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", SCRIPT, *args], capture_output=True, timeout=60)
    return r.returncode, r.stdout.decode("utf-8", "replace")


def check(name, old, new, code, has="", *flags):
    global fail
    rc, out = run(write("a.json", old), write("b.json", new), *flags)
    ok = rc == code and has in out
    fail += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else f"→ {rc} {out[:200]}")


ROW = {"id": 1, "Name": "甲", "day": "2026-01-02 08:00:00", "ok": True, "note": None}
S = "--shape"
check("一樣 → 0", [ROW], [ROW], 0, "不同 0")
check("鍵的順序不同不算", {"a": 1, "b": 2}, {"b": 2, "a": 1}, 0)
check("日期差 8 小時", [ROW], [dict(ROW, day="2026-01-02 00:00:00")], 1, "$[0].day")
check("數字變字串", [ROW], [dict(ROW, id="1")], 1, "數字字串")
check("1 變 true", {"v": 1}, {"v": True}, 1, "$.v")
check("null 變空字串", [ROW], [dict(ROW, note="")], 1, "$[0].note")
check("少一筆", [ROW, ROW], [ROW], 1, "筆數不同")
check("欄位名大小寫：兩邊都列", {"Name": 1}, {"name": 1}, 1, "$.name：新多出來的")
check("--shape：值不同、樣子一樣不算", [ROW], [dict(ROW, id=9, Name="乙", day="2025-12-31 23:59:59")], 0, "沒比值", S)
check("--shape：日期格式不同", [ROW], [dict(ROW, day="2026-01-02T08:00:00")], 1, "9999-99-99T99:99:99", S)
check("--shape：數字變字串", [ROW], [dict(ROW, id="1")], 1, "$[].id", S)
check("--shape：新的是空陣列要講沒比到", {"list": [ROW]}, {"list": []}, 1, "沒比到", S)
check("不是 JSON → 2，不能說一樣", [ROW], "<html>錯誤頁</html>", 2, "比不了")
check("重複欄位 → 比不了", '{"a":1,"a":2}', '{"a":2}', 2, "欄位重複")
check("位數很多的小數不同", '{"v":12345678901234567.0}', '{"v":12345678901234568.0}', 1, "$.v")
check("小數印出來不加引號", '{"v":1.5}', '{"v":2.5}', 1, "舊 1.5｜新 2.5")
check("NaN → 比不了", '{"v":NaN}', '{"v":NaN}', 2, "不是標準 JSON")
check("巢狀太深 → 比不了，不當掉", "[" * 200000 + "]" * 200000, "[]", 2, "比不了")
check("--shape：有些列少一欄", [ROW, ROW], [ROW, {k: v for k, v in ROW.items() if k != "ok"}], 1, "有些列沒有這欄", S)

for d, files in {"old": ["x", "only_old"], "new": ["x"]}.items():
    for f in files:
        write(f"{d}/{f}.json", [ROW])
rc, out = run(os.path.join(TMP, "old"), os.path.join(TMP, "new"))
ok = rc == 2 and "only_old.json：只有舊的有" in out and "比了 1 對" in out
fail += not ok
print("PASS" if ok else "FAIL", "資料夾：只有一邊有的列出來，不算全過", "" if ok else out[:200])
write("o2/same.json", [1]); write("n2/same.json", [1]); write("o2/sub/y.json", [1]); write("n2/sub/y.json", [2])
rc, out = run(os.path.join(TMP, "o2"), os.path.join(TMP, "n2"))
ok = rc == 1 and "sub/y.json" in out and "比了 2 對" in out
fail += not ok
print("PASS" if ok else "FAIL", "資料夾：子資料夾裡的不同也要抓到", "" if ok else out[:200])
os.makedirs(os.path.join(TMP, "empty"))
rc, out = run(os.path.join(TMP, "empty"), os.path.join(TMP, "new"))
ok = rc == 2 and "沒有可以比的檔" in out
fail += not ok
print("PASS" if ok else "FAIL", "資料夾：一對都沒有 → 2", "" if ok else out[:200])

shutil.rmtree(TMP, ignore_errors=True)
print("failures:", fail)
sys.exit(1 if fail else 0)
