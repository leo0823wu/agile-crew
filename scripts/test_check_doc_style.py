# -*- coding: utf-8 -*-
"""check_doc_style.py 的測試:每條規則各一份「該過」與「該擋」的文件。
用法:python -X utf8 -I test_check_doc_style.py   (最後印 failures: N,有失敗結束碼 1)
"""
import os
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "check_doc_style.py")

PROFILE = """# 寫作習慣
## common｜所有文件
```check
forbid: 自我檢討
```
## report｜給主管的報告
說明文字不算規則。
```check
no_table
no_semicolon
no_colon
no_duplicate_heading
max_items: 3
max_item_chars: 30
heading_order: 摘要 > 現況 > 計畫
require: 請您
```
## memo｜布達
```check
no_bullets
```
## broken｜寫錯規則
```check
no_such_rule
```
"""
GOOD = """# 報告
## 一、摘要
請您知悉。
## 二、現況
1. 第一項
   1. 小點不算最外層
2. 第二項
## 三、計畫
1. 做法
```
| 程式碼區塊裡的表格不算 |
```
"""
failures = 0


def run(doc, kind, extra=()):
    with tempfile.TemporaryDirectory() as d:
        p, f = os.path.join(d, "profile.md"), os.path.join(d, "doc.md")
        open(p, "w", encoding="utf-8").write(PROFILE)
        open(f, "w", encoding="utf-8").write(doc)
        r = subprocess.run([sys.executable, "-X", "utf8", "-I", SCRIPT, f, "--type", kind, "--profile", p, *extra], capture_output=True)
        return r.returncode, r.stdout.decode("utf-8", "replace")


def expect(name, doc, kind, code, must=None):
    global failures
    rc, out = run(doc, kind)
    ok = rc == code and (must is None or must in out)
    if not ok:
        failures += 1
    print(f"{'ok  ' if ok else 'FAIL'} {name}(結束碼 {rc},預期 {code})" + ("" if ok else "\n" + out))


expect("基準:合格的文件要通過", GOOD, "report", 0, "通過")
expect("表格要擋", GOOD + "\n| a | b |\n|---|---|\n", "report", 1, "有表格")
expect("全形分號要擋", GOOD.replace("第一項", "第一項；還有"), "report", 1, "分號")
expect("正文有全形冒號要擋", GOOD.replace("第一項", "第一項：說明"), "report", 1, "冒號")
expect("章節標題裡的冒號也要擋", GOOD.replace("## 三、計畫", "## 三、計畫：分階段"), "report", 1, "冒號")
expect("大標題的冒號也要擋", GOOD.replace("# 報告", "# 事件：報告"), "report", 1, "冒號")
expect("表頭的冒號也要擋", GOOD.replace("# 報告", "# 報告\n提報單位：某部門"), "report", 1, "冒號")
expect("引用區塊的備註不算", GOOD.replace("# 報告", "# 報告\n> 備註：給自己看的"), "report", 0, "通過")
expect("標題重複要擋(編號不同也算)", GOOD + "\n### （一）現況\n", "report", 1, "標題重複")
expect("同一標題底下超過 3 項要擋", GOOD.replace("2. 第二項", "2. 第二項\n3. 三\n4. 四"), "report", 1, "超過 3 項")
expect("縮排的小點不算最外層(小點再多也不擋)", GOOD.replace("   1. 小點不算最外層", "   1. 小點\n   2. 小點\n   3. 小點\n   4. 小點"), "report", 0, "通過")
expect("「1、」「(1)」這種編號也算項目", GOOD.replace("2. 第二項", "2、第二項\n(3) 三\n④ 四"), "report", 1, "超過 3 項")
expect("檔案開頭有 BOM 也讀得到第一個標題", "﻿## 一、摘要\n請您。\n## 二、現況\n## 三、現況\n## 四、計畫\n", "report", 1, "標題重複")
expect("條列項目太長要擋", GOOD.replace("第二項", "字" * 31), "report", 1, "超過 30 字")
expect("標題順序不對要擋", GOOD.replace("二、現況", "二、暫存").replace("三、計畫", "三、現況").replace("二、暫存", "二、計畫"), "report", 1, "順序")
expect("大標題剛好含後面的關鍵字不算順序錯", GOOD.replace("# 報告", "# 處理現況與改善計畫"), "report", 0, "通過")
expect("少一個固定標題要擋", GOOD.replace("## 三、計畫", "## 三、其他"), "report", 1, "沒有含「計畫」")
expect("缺少必要字詞要擋", GOOD.replace("請您知悉。", "知悉。"), "report", 1, "沒有出現")
expect("common 的禁用詞套到每一類", GOOD + "\n這段是自我檢討。\n", "report", 1, "自我檢討")
expect("項目符號:布達要擋", "# 布達\n- 一\n", "memo", 1, "項目符號")
expect("項目符號:報告沒設就不擋", GOOD + "\n- 補充\n", "report", 0)
expect("不認得的規則要講出來", GOOD, "broken", 1, "不認得")
expect("沒有這個類型:結束碼 2", GOOD, "nope", 2, "沒有類型")
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "profile.md")
    open(p, "w", encoding="utf-8").write(PROFILE)
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", SCRIPT, os.path.join(d, "沒有這個檔.md"), "--type", "report", "--profile", p], capture_output=True)
    ok = r.returncode == 2 and "讀不到" in r.stdout.decode("utf-8", "replace") and b"Traceback" not in r.stderr
    failures += 0 if ok else 1
    print(f"{'ok  ' if ok else 'FAIL'} 檔案不存在:講清楚、結束碼 2、不噴錯誤堆疊(結束碼 {r.returncode})")
print(f"failures: {failures}")
sys.exit(1 if failures else 0)
