"""close_stale_changes.py 的測試：用臨時的假本地資料夾，不碰真的改版紀錄。"""
import os
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "close_stale_changes.py")
local = tempfile.mkdtemp()
path = os.path.join(local, "skill-changelog.md")
HEAD = "# 改版\n\n## 怎麼寫\n\n| 2026-01-01 | 說明段落裡的例子 | x | y | ⏳ 待驗證 |\n\n## 改版紀錄（最新在最上面）\n\n| 日期 | 改了什麼 | 問題 | 訊號 | 成效 |\n|---|---|---|---|---|\n"
ROWS = [
    "| 2026-06-25 | 新的改動 | 問題甲 | 訊號甲 | ⏳ 待驗證 |",              # 5 天：不動
    "| 2026-05-31 | 剛好三十天 | 問題乙 | 訊號乙 | ⏳ 待驗證 |",            # 30 天：不動（超過才結）
    "| 2026-05-30 | 舊的待驗證 | 問題丙 | 訊號丙 | ⏳ 待驗證 |",            # 31 天：結案
    "| 2026-05-01 | 舊的空白 | 問題丁 | 訊號丁 | |",                         # 空白：結案
    "| 2026-05-01 | 舊的帶註記 | 問題戊 | 訊號戊 | ⏳ 待驗證（下次部署時看） |",  # 結案並保留註記
    "| 2026-05-01 | 舊的有效 | 問題己 | 訊號己 | ✅ 有效（某次：沒再發生） |",  # 不動
    "| 2026-05-01 | 舊的沒效 | 問題庚 | 訊號庚 | ❌ 沒效 |",                 # 不動
    "| 2026-05-01 | 舊的部分有效 | 問題辛 | 訊號辛 | 部分有效（某次） |",     # 不動
    "| 2026-05-01 | 內容有 a|b 直線 | 問題壬 | 訊號壬 | ⏳ 待驗證 |",         # 欄位數不對：不動、列出來
    "| 2026-04-01 | 已結案 | 問題癸 | 訊號癸 | ➖ 未驗證結案（2026-05-05：超過 30 天沒碰到同類工作） |",  # 不動
]


def reset():
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write((HEAD + "\n".join(ROWS) + "\n").replace("\n", "\r\n"))


def run(*args):
    env = dict(os.environ, AGILE_CREW_LOCAL=local)
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", SCRIPT, "--today", "2026-06-30", *args], capture_output=True, env=env)
    with open(path, encoding="utf-8", newline="") as f:
        return r.returncode, r.stdout.decode("utf-8", "replace"), f.read()


fail = 0


def check(name, ok):
    global fail
    fail += not ok
    print("PASS" if ok else "FAIL", name)


reset()
before = open(path, encoding="utf-8", newline="").read()
rc, out, after = run()
check("不加 --apply 不改檔", rc == 0 and after == before and "沒改檔" in out)
check("列出 3 列要結案、1 列格式不合", "還沒驗證：3 列" in out and "格式不合 1 列" in out)

rc, out, after = run("--apply")
rows = after.replace("\r\n", "\n").split("\n")
get = lambda key: next(r for r in rows if key in r)  # noqa: E731
check("--apply 寫回並保留 CRLF", rc == 0 and "已寫回" in out and "\r\n" in after and "\n" not in after.replace("\r\n", ""))
check("31 天的待驗證結案", get("舊的待驗證").endswith("| ➖ 未驗證結案（2026-06-30：超過 30 天沒碰到同類工作） |"))
check("空白成效結案", "➖ 未驗證結案" in get("舊的空白"))
check("原本的註記保留", "原註記：（下次部署時看）" in get("舊的帶註記"))
check("5 天、剛好 30 天的不動", get("新的改動") == ROWS[0] and get("剛好三十天") == ROWS[1])
check("有效／沒效／部分有效／已結案不動", all(get(k) == ROWS[i] for k, i in (("舊的有效", 5), ("舊的沒效", 6), ("舊的部分有效", 7), ("已結案", 9))))
check("欄位數不對的不動", get("a|b") == ROWS[8])
check("其他段落裡長得像列的不動", get("說明段落裡的例子").endswith("| ⏳ 待驗證 |"))
check("備份有留", any(n.startswith("skill-changelog-before-close-") for n in os.listdir(os.path.join(local, "_archive"))))

rc, out, again = run("--apply")
check("再跑一次不會重複結案", again == after and "還沒驗證：0 列" in out)

print(f"failures: {fail}")
sys.exit(1 if fail else 0)
