"""踩坑表兩層（規則層＋細節檔）的測試：lessonlib.py、lesson_id.py，以及靠它讀踩坑表的 verify_changes.py、team_metrics.py、session_brief.py。

用臨時的假技能資料夾（複製這支技能的 scripts、hooks，自己寫 references），不碰真的踩坑表與取號紀錄。
執行：python -X utf8 -I test_lessonlib.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
REAL = os.path.dirname(HERE)
tmp = tempfile.mkdtemp(prefix="lessonlib_")
SKILL, LOCAL = os.path.join(tmp, "skill"), os.path.join(tmp, "local")
for d in ("scripts", "hooks"):
    shutil.copytree(os.path.join(REAL, d), os.path.join(SKILL, d), ignore=shutil.ignore_patterns("__pycache__"))
os.makedirs(os.path.join(SKILL, "references"))
os.makedirs(LOCAL)
os.environ["AGILE_CREW_LOCAL"] = LOCAL
os.environ.pop("DEV_TEAM_LOCAL", None)
sys.path.insert(0, os.path.join(SKILL, "scripts"))
import lessonlib as LL  # noqa: E402

fail = 0


def check(name, ok, detail=""):
    global fail
    fail += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"\n   → {detail!r}"[:900]))


def write(name, text, base=None):
    with open(os.path.join(base or os.path.join(SKILL, "references"), name), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def run(*args, script="scripts/lesson_id.py"):
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", os.path.join(SKILL, *script.split("/")), *args],
                       capture_output=True, env=dict(os.environ))
    return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")


HEAD = "| 編號 | 規則 | 機制 | 再犯 |\n|---|---|---|---|\n"
WF = ("# 流程\n\n## W1 需求\n\n說明\n\n" + HEAD + "| L-001 | 改一處要改全部 | 腳本：same_rule_check.py | 3 |\n| L-002 | 先問清楚 | — | 2 |\n"
      "\n## W5a 檢查工具\n\n" + HEAD + "| L-003 | 管線寫成 `a \\| b` 要跳脫 | ⏳ 還沒做成提醒 | 2 |\n")
TE = ("# 技術\n\n## T1a 指令\n\n" + HEAD + "| L-004 | 變數取不同名字 | — | 0 |\n"
      "\n## 已機制化（hook 會擋，平常不用讀）\n\n" + HEAD + "| L-005 | 不用 heredoc 餵程式 | 擋：guard_tool_input.py | 6 |\n")
DET = ("# 細節\n\n說明\n\n### L-001\n\n- **發生過的事**：只改一處\n- **以後的做法**：一起改。又一次（2026-03-04）：又漏；**第三次**（2026-03-09）\n\n"
       "### L-002\n\n- **發生過的事**：猜錯\n\n### L-003\n\n- **以後的做法**：寫 `a | b`\n\n### L-004\n\n- **發生過的事**：被蓋掉\n\n### L-005\n\n- **發生過的事**：解析錯\n")
LOC = ("## 只適用本地的經驗\n\n| 編號 | 事 | 反應 | 做法 | 再犯 |\n|---|---|---|---|---|\n| P-001 | 本地的坑 | — | 下次注意。又一次（2026-03-05） | 2 |\n"
       "| P-002 | 另一個 | — | 機制：hook 擋 | 2 |\n\n## 本地細節\n\n| 編號 | 本地細節 |\n|---|---|\n| L-001 | 某專案的設定檔 |\n| L-009 | 只有本地寫了 |\n")


def reset():
    write("lessons-workflow.md", WF)
    write("lessons-tech.md", TE)
    write("lesson-details.md", DET)
    write("lessons-local.md", LOC, LOCAL)


# ---- 讀欄位
reset()
rows = {r["id"]: r for r in LL.rows()}
check("讀得到規則層兩份＋本地，〈本地細節〉不算一條", sorted(rows) == ["L-001", "L-002", "L-003", "L-004", "L-005", "P-001", "P-002"], sorted(rows))
check("四欄：跳脫的 \\| 不切欄、再犯讀得到", rows["L-003"]["rep"] == 2 and rows["L-003"]["cols"] == 4 and "a \\| b" in rows["L-003"]["how"], rows["L-003"])
check("段落代號讀得到（W5a、已機制化）", rows["L-003"]["sec"] == "W5a" and rows["L-005"]["sec"].startswith(LL.MECHANIZED), (rows["L-003"]["sec"], rows["L-005"]["sec"]))
check("是不是機制：有寫＝是、— ＝不是、⏳ ＝不是；本地五欄照做法的字判斷",
      [LL.is_mechanized(rows[i]) for i in ("L-001", "L-002", "L-003", "P-001", "P-002")] == [True, False, False, False, True],
      {i: LL.is_mechanized(rows[i]) for i in rows})
check("再犯欄開頭是數字就讀得到（1→機制、空白）", [LL.count(x) for x in ("3", "1→機制", "1（2026-01-02 再犯）", "", "—")] == [3, 1, 1, 0, 0])
old5 = LL.parse_row("| L-010 | 發生的事 | — | 做法有測試 | 1 |")
check("規則層的五欄舊列也讀得到（別的裝置照舊寫法加的）", old5["how"] == "做法有測試" and old5["rep"] == 1 and LL.is_mechanized(old5), old5)

# ---- 兩層對應
check("乾淨的兩層 → 0 項", LL.check_layers() == [], LL.check_layers())


def broken(name, want, **files):
    reset()
    for k, v in files.items():
        write({"wf": "lessons-workflow.md", "te": "lessons-tech.md", "det": "lesson-details.md"}[k], v)
    got = LL.check_layers()
    check("兩層檢查：" + name, len(got) >= 1 and any(want in g for g in got), got)


broken("照舊的五欄加一列 → 報欄數", "L-010 有 5 欄", te=TE + "| L-010 | 事 | — | 做法 | 0 |\n", det=DET + "\n### L-010\n\n- x\n")
broken("沒跳脫的 | 把欄位切錯 → 報欄數", "L-010 有 5 欄", te=TE + "| L-010 | 用 `a | b` | — | 0 |\n", det=DET + "\n### L-010\n\n- x\n")
broken("寫成段落（程式讀不到的那一種）→ 報", "寫成段落", te=TE + "\n（L-010）要排程的腳本先實跑一次\n")
broken("規則太長（把經過寫進來）→ 報字數", "只留什麼情況", te=TE + f"| L-010 | {'字' * (LL.RULE_MAX + 1)} | — | 0 |\n", det=DET + "\n### L-010\n\n- x\n")
broken("再犯欄不是數字 → 報", "要是數字", te=TE + "| L-010 | 規則 | — | 1→機制 |\n", det=DET + "\n### L-010\n\n- x\n")
broken("規則是空的 → 報", "規則是空的", te=TE + "| L-010 |  | — | 0 |\n", det=DET + "\n### L-010\n\n- x\n")
broken("有規則沒細節 → 報", "L-004 在 lesson-details.md 沒有細節", det=DET.replace("### L-004\n\n- **發生過的事**：被蓋掉\n\n", ""))
broken("有標題但細節是空的 → 報", "L-004 在 lesson-details.md 沒有細節", det=DET.replace("- **發生過的事**：被蓋掉\n\n", ""))
broken("有細節沒規則 → 報", "L-011 沒有對應的規則列", det=DET + "\n### L-011\n\n- x\n")
broken("同一個編號兩段細節 → 報", "L-001 有兩段", det=DET + "\n### L-001\n\n- x\n")
reset()
write("lessons-workflow.md", WF.replace("| L-004", "| L-004"))
os.remove(os.path.join(SKILL, "references", "lesson-details.md"))
check("兩層檢查：規則檔在、細節檔不見 → 報", any("沒有細節檔" in g for g in LL.check_layers()), LL.check_layers())
for n in LL.RULE_FILES:
    os.remove(os.path.join(SKILL, "references", n))
check("兩層檢查：完全沒有踩坑表 → 0 項（不當掉）", LL.check_layers() == [], LL.check_layers())

# ---- lesson_id.py
reset()
rc, out = run("check")
check("check：乾淨 → 結束碼 0", rc == 0 and "下一個 L-006" in out, out)
rc, out = run("next", "--note", "測試")
check("next：接在最大號後面", rc == 0 and out.strip() == "L-006", out)
rc, out = run("next", "--note", "只寫本地")
rc, out = run("next", "--note", "x")
rc, out = run("next", "--note", "本地細節用的")       # L-009
rc, out = run("check")
check("check：取了號沒寫的列出來；只有本地細節的另外列", rc == 0 and any("取了號" in x and "L-006、L-007、L-008" in x and "L-009" not in x for x in out.splitlines())
      and any("只有本地細節" in x and "L-009" in x for x in out.splitlines()), out)
rc, out = run("retire", "L-006", "L-007", "--note", "沒寫")
check("retire：標成作廢", rc == 0 and "L-006 作廢" in out, out)
rc, out = run("check")
check("retire 之後 check 不再提、號碼也不重用", "L-006" not in out and "L-008" in out and "下一個 L-010" in out, out)
rc, out = run("retire", "L-001", "--note", "x")
check("retire：已經寫在踩坑表裡的不能作廢", rc != 0 and "不能作廢" in out, out)
rc, out = run("retire", "L-008")
check("retire：沒寫原因不做", rc != 0, out)
rc, out = run("show", "l-001")
check("show：規則＋機制＋細節原文＋本地細節一起印（小寫也收）", rc == 0 and all(s in out for s in ("規則：改一處要改全部", "機制：腳本", "又漏", "某專案的設定檔")), out)
rc, out = run("show", "L-004")
check("show：只印那一條（對照組）", rc == 0 and "被蓋掉" in out and "改一處" not in out and "機制：" not in out, out)
rc, out = run("show", "L-777")
check("show：沒有這個編號 → 結束碼 1", rc == 1 and "找不到" in out, out)
rc, out = run("show", "L014")
check("show：編號格式不對 → 說明格式", rc != 0 and "L-014" in out, out)
write("lessons-tech.md", TE + "| L-001 | 又寫一次 | — | 0 |\n")
rc, out = run("check")
check("check：兩份規則檔重號 → 結束碼 1", rc == 1 and "L-001 重號" in out, out)

# ---- 靠它讀踩坑表的程式
reset()
probe = os.path.join(tmp, "probe.py")
with open(probe, "w", encoding="utf-8") as f:
    f.write("import sys, json\n"
            f"sys.path[:0] = [{os.path.join(SKILL, 'scripts')!r}, {os.path.join(SKILL, 'hooks')!r}]\n"
            "import verify_changes as V, team_metrics as T, session_brief as S\n"
            "ls = T.lessons()\n"
            "print(json.dumps({'rec': sorted((i, str(d)) for i, d, s in V.recurrences()), 'um': [r['id'] for r in T.unmechanized(ls)],\n"
            "                  'brief': S.lessons_unmechanized(), 'full': {r['id']: r['full'] for r in ls}}, ensure_ascii=False))\n")
r = subprocess.run([sys.executable, "-X", "utf8", "-I", probe], capture_output=True, env=dict(os.environ))
got = json.loads(r.stdout.decode("utf-8").splitlines()[-1]) if r.returncode == 0 else {}
check("verify_changes：細節檔寫的「又一次（日期）」「第三次（日期）」與本地列都數得到",
      got.get("rec") == [["L-001", "2026-03-04"], ["L-001", "2026-03-09"], ["P-001", "2026-03-05"]], got or r.stderr.decode("utf-8", "replace")[-600:])
check("team_metrics：再犯 ≥ 2 還不是機制的（— 與 ⏳）", got.get("um") == ["L-002", "L-003", "P-001"], got.get("um"))
check("session_brief：同一份清單", [x[:5] for x in got.get("brief", [])] == ["L-002", "L-003", "P-001"], got.get("brief"))
check("team_metrics：找重複、看日期用細節原文", "第三次" in got.get("full", {}).get("L-001", "") and "本地的坑" in got.get("full", {}).get("P-001", ""), got.get("full"))

shutil.rmtree(tmp, ignore_errors=True)
print(f"failures: {fail}")
sys.exit(1 if fail else 0)
