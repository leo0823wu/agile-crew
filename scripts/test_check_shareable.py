"""check_shareable.py 主檔與步驟檔檢查（日期、長度上限）的測試：用臨時的假技能資料夾，不碰真的技能。"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "check_shareable.py")
src_text = open(SRC, encoding="utf-8").read()
MAIN_LIMIT = int(re.search(r"^MAIN_LIMIT = ([\d_]+)", src_text, re.M).group(1).replace("_", ""))
STEPS_LIMIT = int(re.search(r"^STEPS_LIMIT = ([\d_]+)", src_text, re.M).group(1).replace("_", ""))

tmp = tempfile.mkdtemp(prefix="check_shareable_")
skill = os.path.join(tmp, "skill")
local = os.path.join(tmp, "local")          # 空的本地資料夾：沒有 private-terms.txt，只檢查通用樣式
os.makedirs(os.path.join(skill, "scripts"))
os.makedirs(os.path.join(skill, "references"))
os.makedirs(local)
shutil.copy(SRC, os.path.join(skill, "scripts", "check_shareable.py"))
shutil.copy(os.path.join(HERE, "lessonlib.py"), os.path.join(skill, "scripts", "lessonlib.py"))
MAIN = os.path.join(skill, "SKILL.md")
STEPS = os.path.join(skill, "references", "steps.md")
DAY = "2026" + "-01-02"                      # 拆開寫，測試檔本身不留完整日期字串


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def run():
    env = dict(os.environ, AGILE_CREW_LOCAL=local)
    env.pop("DEV_TEAM_LOCAL", None)
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", os.path.join(skill, "scripts", "check_shareable.py")],
                       capture_output=True, env=env)
    return r.returncode, r.stdout.decode("utf-8", "replace")


fail = 0


def check(name, ok, out=""):
    global fail
    if not ok:
        fail += 1
        print(f"FAIL {name}\n{out[:400]}")
    else:
        print(f"ok   {name}")


write(MAIN, "# 主檔\n\n- 規則一 L-001\n")
write(STEPS, "# 步驟檔\n\n- 中、大的需求多做的事\n")
rc, out = run()
check("基準：兩份都乾淨 → 0 項、結束碼 0", rc == 0 and "主檔精簡檢查：0 項" in out, out)

write(STEPS, f"# 步驟檔\n\n- {DAY} 那次發生的經過\n")
rc, out = run()
check("步驟檔寫了日期 → 報出檔名與行號", rc == 1 and "references/steps.md:3" in out and "步驟檔寫了日期" in out, out)

write(STEPS, "# 步驟檔\n\n" + "字" * (STEPS_LIMIT // 3 + 10) + "\n")
rc, out = run()
check("步驟檔超過上限 → 報超過上限", rc == 1 and "references/steps.md  " in out and f"超過上限 {STEPS_LIMIT}" in out, out)

write(STEPS, "# 步驟檔\n\n" + "a" * (STEPS_LIMIT - 20) + "\n")
rc, out = run()
check("步驟檔剛好在上限內 → 不報", rc == 0 and "超過上限" not in out, out)

write(STEPS, "# 步驟檔\n\n- 中、大的需求多做的事\n")
write(MAIN, f"# 主檔\n\n- {DAY} 的事\n")
rc, out = run()
check("主檔寫了日期 → 照舊報", rc == 1 and "SKILL.md:3" in out and "主檔寫了日期" in out, out)

write(MAIN, "# 主檔\n\n" + "字" * (MAIN_LIMIT // 3 + 10) + "\n")
rc, out = run()
check("主檔超過上限 → 照舊報", rc == 1 and f"超過上限 {MAIN_LIMIT}" in out, out)

write(MAIN, "# 主檔\n\n- 規則一 L-001\n")
os.remove(STEPS)
rc, out = run()
check("沒有步驟檔（舊安裝）→ 不算問題", rc == 0 and "主檔精簡檢查：0 項" in out, out)

# 踩坑表兩層：細節在 test_lessonlib.py，這裡只確認會一起檢查、有問題結束碼不是 0
RULES = "## T1a 指令\n\n| 編號 | 規則 | 機制 | 再犯 |\n|---|---|---|---|\n| L-001 | 規則一 | — | 0 |\n"
write(os.path.join(skill, "references", "lessons-tech.md"), RULES)
write(os.path.join(skill, "references", "lesson-details.md"), "# 細節\n\n### L-001\n\n- **發生過的事**：x\n")
rc, out = run()
check("踩坑表兩層對得起來 → 0 項", rc == 0 and "踩坑表兩層檢查：0 項" in out, out)
write(os.path.join(skill, "references", "lessons-tech.md"), RULES + "| L-002 | 事 | — | 做法 | 0 |\n")
rc, out = run()
check("照舊的五欄加一列 → 報出檔名行號、結束碼 1", rc == 1 and "lessons-tech.md:6" in out and "L-002 有 5 欄" in out, out)

shutil.rmtree(tmp, ignore_errors=True)
print(f"failures: {fail}")
sys.exit(1 if fail else 0)
