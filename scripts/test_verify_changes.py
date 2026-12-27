"""verify_changes.py（待驗證改動的自動比對）與 hooks/hitlog.py（hook 命中紀錄）的測試。用臨時資料夾，不碰真的資料。

python -X utf8 -I ~/.claude/skills/agile-crew/scripts/test_verify_changes.py
"""
import datetime
import io
import json
import os
import shutil
import sys
import tempfile
from contextlib import redirect_stdout

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="vc_test_")
LOCAL = os.path.join(TMP, "local")
PROJ = os.path.join(TMP, "projects")
os.makedirs(LOCAL)
os.environ["AGILE_CREW_LOCAL"] = LOCAL
os.environ["AGILE_CREW_TRANSCRIPTS"] = PROJ
sys.path.insert(0, HERE)
import verify_changes as V  # noqa: E402

H = V.H
fail = 0
_n = [0]
TODAY = datetime.date.today()
NOON = datetime.datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0)


def D(days_ago):
    return (TODAY - datetime.timedelta(days=days_ago)).isoformat()


def check(name, ok, detail=""):
    global fail
    fail += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else detail)


def ev(days_ago, **kw):
    _n[0] += 1
    d = {"uuid": f"u{_n[0]}", "sessionId": "s1", "isSidechain": False, "cwd": "C:/repo",
         "timestamp": (NOON - datetime.timedelta(days=days_ago)).isoformat()}
    d.update(kw)
    return d


def human(days_ago, text):
    return ev(days_ago, type="user", origin={"kind": "human"}, message={"role": "user", "content": text})


def tool(days_ago, name, inp):
    return ev(days_ago, type="assistant", message={"role": "assistant", "content": [
        {"type": "tool_use", "id": f"t{_n[0] + 1}", "name": name, "input": inp}]})


def save(name, events):
    d = os.path.join(PROJ, "C--repo")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name + ".jsonl")
    with open(p, "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
    return p


def write(name, text):
    with open(os.path.join(LOCAL, name), "w", encoding="utf-8") as f:
        f.write(text)


# ---- 〔觸發〕的寫法
terms, ids = V.parse_trigger("L-020、指令:Docker Compose、檔案：a\\b\\retro-log.md、工具:Agent、使用者:現在是什麼狀況、看不懂的、")
check("觸發：編號、四種字串都認得，字串轉小寫、路徑分隔換成 /、看不懂的略過",
      ids == {"L-020"} and terms == [("cmd", "docker compose"), ("file", "a/b/retro-log.md"), ("tool", "agent"),
                                      ("user", "現在是什麼狀況")], (terms, ids))

HEAD = "# 改版\n\n## 改版紀錄（最新在最上面）\n\n| 日期 | 改了什麼 | 問題 | 訊號 | 成效 |\n|---|---|---|---|---|\n"
LOG = (HEAD +
       f"| {D(5)} | 部署前檢查加一項 | 重啟後才掛 | 不再發生〔觸發：指令:sampledeploy-cli、P-901〕 | ⏳ 待驗證 |\n"
       f"| {D(5)} | 清單加一條 | 交接沒寫驗收 | 交接單都有一句〔觸發：檔案:handoff-note、使用者:做到哪了〕 | |\n"
       f"| {D(5)} | 已經有結論的 | x | y〔觸發：指令:sampledeploy-cli〕 | ✅ 有效 |\n"
       f"| {D(5)} | 觸發對不上的 | x | y〔觸發：指令:never-run-this、工具:NoSuchTool〕 | ⏳ 待驗證 |\n"
       f"| {D(5)} | 沒寫觸發的舊列 P-902 | 指令 `a \\| b` 出錯（做法參考 P-905） | 不再出錯 | ⏳ 待驗證 |\n"
       f"| {D(5)} | 沒寫觸發也沒編號 | x | y | ⏳ 待驗證 |\n"
       f"| {D(0)} | 今天才改的 | x | y〔觸發：指令:sampledeploy-cli〕 | ⏳ 待驗證 |\n")
write("skill-changelog.md", LOG)
rows = V.pending_rows(LOG)
check("待驗證的列：有結論的不算；格子裡跳脫的 \\| 不會切錯欄", len(rows) == 6 and all("已經有結論" not in r["what"] for r in rows),
      [r["what"] for r in rows])
old = next(r for r in rows if "舊列" in r["what"])
check("沒寫〔觸發〕的舊列：編號只拿來看再犯，不算碰到", old["ids"] == [] and old["seen_ids"] == ["P-902", "P-905"] and not old["has_trigger"], old)

# ---- 這個工作階段碰到哪幾列（寫回顧時 hook 用）
p1 = save("s1", [
    human(1, "請幫我部署，做到哪了？"),
    tool(1, "Bash", {"command": "SampleDeploy-CLI up web"}),
    tool(1, "PowerShell", {"command": "sampledeploy-cli status"}),
    tool(1, "Edit", {"file_path": "C:\\work\\Handoff-Note.md", "old_string": "a", "new_string": "b"}),
    tool(1, "Read", {"file_path": "C:/repo/never-run-this.txt"}),          # 檔名裡有那串字，但那一列要的是「指令」：不算
])
got = {r["what"]: r["evidence"] for r in V.session_candidates(p1, "s1")}
check("工作階段：指令對上（不分大小寫，Bash 與 PowerShell 各一次）", got.get("部署前檢查加一項") == "指令「sampledeploy-cli」 2 次", got)
check("工作階段：檔案與使用者的話對上", "檔案「handoff-note」 1 次" in got.get("清單加一條", "") and
      "使用者「做到哪了」 1 次" in got.get("清單加一條", ""), got)
check("工作階段：對不上的、已有結論的、沒寫觸發的、改動當天的都不列（對照組）", sorted(got) == ["清單加一條", "部署前檢查加一項"], got)
p0 = save("s0", [tool(0, "Bash", {"command": "sampledeploy-cli up"})])
got0 = [r["what"] for r in V.session_candidates(p0, "s0")]
check("工作階段：事件要在改動日之後——今天的事件對 5 天前的列算、對今天才改的列不算",
      got0 == ["部署前檢查加一項"], got0)
p_old = save("s9", [tool(6, "Bash", {"command": "sampledeploy-cli up"})])
check("工作階段：改動之前的事件不算（對照組）", V.session_candidates(p_old, "s9") == [])

# ---- hook 命中紀錄
NS = {"FIX_901": "提醒：這是 P-901 的固定提醒文字，後面沒有變數", "MSG_SAMPLE": "已擋下（自動檢查）：{why}。後面是說明", "short": "x"}
check("命中紀錄：沒有工作階段紀錄檔（測試、回放）就不記", H.record("hint", NS["FIX_901"], {"session_id": "s1"}, NS) is False and
      not os.path.exists(H.path()))
secret = "已擋下（自動檢查）：指令裡印出 SECRET_VALUE_123。後面是說明"
check("命中紀錄：真的工作階段就記", H.record("guard", secret, {"session_id": "s1", "transcript_path": p1}, NS) is True and
      H.record("hint", NS["FIX_901"], {"session_id": "s1", "transcript_path": p1}, NS) is True)
with open(H.path(), encoding="utf-8") as f:
    raw = f.read()
check("命中紀錄：只記常數名稱與編號，不記訊息內容", "SECRET_VALUE_123" not in raw and "MSG_SAMPLE" in raw and "FIX_901" in raw, raw)
hits = H.read()
check("命中紀錄：編號從訊息裡的編號與常數名稱結尾來（FIX_901 → P-901 訊息裡寫的、L-901 名稱推的）",
      len(hits) == 2 and hits[0]["hook"] == "guard" and hits[0]["ids"] == [] and hits[1]["ids"] == ["L-901", "P-901"], hits)
got = {r["what"]: r["evidence"] for r in V.session_candidates(p1, "s1")}
check("工作階段：〔觸發〕寫的編號被 hook 命中也算碰到", "hook 命中 P-901 1 次" in got.get("部署前檢查加一項", ""), got)
LONG = "0a1b2c3d-0912-3456-7890-091234567801"
H.record("hint", NS["FIX_901"], {"session_id": LONG, "transcript_path": p1}, NS)
check("命中紀錄：工作階段 id 只記前 8 碼（整串偶爾長得像電話號碼，同步前的個資掃描會擋）",
      H.read()[-1]["session"] == "0a1b2c3d" and "0912345678" not in open(H.path(), encoding="utf-8").read())
got = {r["what"]: r["evidence"] for r in V.session_candidates(p1, LONG)}
check("工作階段：用完整的 id 查，對得上只記前 8 碼的命中", "hook 命中 P-901 1 次" in got.get("部署前檢查加一項", ""), got)
got = {r["what"]: r["evidence"] for r in V.session_candidates(p0, "s0")}
check("工作階段：別的工作階段的 hook 命中不算（對照組）", "hook 命中" not in got.get("部署前檢查加一項", ""), got)

# ---- 又犯：踩坑表寫「又一次（日期）」、回顧紀錄寫「L-xxx 又犯」
write("lessons-local.md", "## 只適用本地的經驗\n\n| 編號 | 事 | 反應 | 做法 | 再犯 |\n|---|---|---|---|---|\n"
      f"| P-902 | 本地的坑 | — | 下次注意。又一次（{D(2)}，還是發生）；第三次**（{D(9)}）舊的 | 2 |\n"
      f"| P-903 | 別的坑 | — | 又一次（{D(1)}） | 1 |\n")
write("retro-log.md", "# 回顧\n\n## 回顧紀錄（最新在最上面）\n\n| 日期 | 專案 | 指標 | 發現 | 已改 | 狀態 |\n|---|---|---|---|---|---|\n"
      f"| {D(1)} | 甲 | 糾正 1 | P-901／P-904 再犯：重啟後才掛 | x | ✅ |\n"
      f"| {D(8)} | 乙 | 糾正 1 | P-901 又犯（改動之前的） | x | ✅ |\n"
      f"| {D(1)} | 丙 | 糾正 0 | 照 P-902 的做法做，沒問題 | x | ✅ |\n")
recs = V.recurrences()
mine = sorted((i, str(d), s) for i, d, s in recs if i.startswith("P-9"))
check("又犯：踩坑表兩種寫法、回顧「A／B 再犯」兩個編號都算；只是提到編號不算",
      mine == sorted([("P-902", D(2), "踩坑表"), ("P-902", D(9), "踩坑表"), ("P-903", D(1), "踩坑表"),
                      ("P-901", D(1), "回顧"), ("P-904", D(1), "回顧"), ("P-901", D(8), "回顧")]), mine)
by = {r["what"]: V.recur_count(r, recs) for r in rows}
check("又犯：只算改動日之後的（P-901 改動前那次、P-902 九天前那次不算）",
      by["部署前檢查加一項"] == 1 and by["沒寫觸發的舊列 P-902"] == 1 and by["清單加一條"] == 0, by)

# ---- 整份報告
buf = io.StringIO()
sys.argv = ["verify_changes.py", "--all"]
with redirect_stdout(buf):
    rc = V.main()
out = buf.getvalue()
sec = {t.split("\n", 1)[0]: t for t in out.split("\n## ")}
bad = next(v for k, v in sec.items() if k.startswith("建議 ❌"))
good = next(v for k, v in sec.items() if k.startswith("可以填 ✅"))
idle = next(v for k, v in sec.items() if k.startswith("還沒碰到"))
blind = next(v for k, v in sec.items() if k.startswith("腳本驗不了"))
check("報告：又犯的列進「建議 ❌」（有寫觸發的、沒寫觸發的舊列都抓得到）",
      rc == 0 and "部署前檢查加一項" in bad and "沒寫觸發的舊列" in bad and "（2 列）" in bad, bad)
check("報告：只列真的又犯的編號（同一列提到的 P-905 沒有又犯，不列）", "又犯 1 次（P-901）" in bad and "又犯 1 次（P-902）" in bad
      and "P-905" not in bad, bad)
check("報告：碰到而且沒有又犯的進「可以填 ✅」", "清單加一條" in good and "今天才改的" not in good and "（1 列）" in good, good)
check("報告：有觸發但還沒碰到的、驗不了的分開列", "觸發對不上的" in idle and "今天才改的" in idle and "沒寫觸發也沒編號" in blind
      and "已經有結論的" not in out, out)
line_901 = next((x for x in bad.splitlines() if "P-901" in x), "")
line_902 = next((x for x in bad.splitlines() if "P-902" in x), "")
check("報告：從整列文字抓到的編號要標出來請人確認（寫在〔觸發〕裡的不標）",
      "從整列文字抓的" in line_902 and "從整列文字抓的" not in line_901, bad)
check("報告：〔觸發〕都看得懂時沒有「看不懂」那一段", "看不懂或太短" not in out, out)

# ---- 〔觸發〕寫法寬一點、寫錯的要講出來
wrong = []
terms, ids = V.parse_trigger("l-901、指令:`Docker Compose`、指令:a、L-12、L-1234、無（每週一人工看）、指令:docker,compose", wrong)
check("觸發：小寫編號、冒號後面包反引號都認；太短的、編號位數不對的、被逗號切開的收進「看不懂」，「無（…）」不算寫錯",
      ids == {"L-901"} and terms == [("cmd", "docker compose"), ("cmd", "docker")] and
      wrong == ["指令:a", "L-12", "L-1234", "compose"], (terms, ids, wrong))
LOG2 = (HEAD +
        f"| {D(5)} | 兩組觸發 | x | y〔觸發：指令:first-cmd〕另外〔觸發 工具:SecondTool〕 | ⏳ 待驗證 |\n"
        "| 2026-13-45 | 日期打錯的列 | x | y〔觸發：指令:first-cmd〕 | ⏳ 待驗證 |\n"
        f"| {D(5)} | 靠人看的 | x | y〔觸發：無（每週一看指標）〕 | ⏳ 待驗證 |\n"
        f"| {D(5)} | 寫錯的 | x | y〔觸發：指令:a、L-12〕 | ⏳ 待驗證 |\n")
rows2 = {r["what"]: r for r in V.pending_rows(LOG2)}
check("待驗證的列：同一格兩組〔觸發〕都認、冒號漏寫也認；日期打錯的列跳過不當掉",
      sorted(rows2) == sorted(["兩組觸發", "寫錯的", "靠人看的"]) and
      rows2["兩組觸發"]["terms"] == [("cmd", "first-cmd"), ("tool", "secondtool")], rows2)
write("skill-changelog.md", LOG2)
with open(os.path.join(LOCAL, "retro-log.md"), "a", encoding="utf-8") as f:
    f.write("| 2026-13-45 | 丁 | 糾正 0 | P-901 再犯（這一列日期打錯） | x | ✅ |\n")
buf = io.StringIO()
with redirect_stdout(buf):
    rc = V.main()
out2 = buf.getvalue()
sec2 = {t.split("\n", 1)[0]: t for t in out2.split("\n## ")}
blind2 = next(v for k, v in sec2.items() if k.startswith("腳本驗不了"))
wrong2 = next((v for k, v in sec2.items() if k.startswith("〔觸發〕有看不懂")), "")
check("報告：寫「無」的算「腳本驗不了」，不算「還沒碰到」；項目都寫錯的只列在最後一段",
      rc == 0 and "靠人看的" in blind2 and "寫錯的" not in blind2 and "：1 列" in blind2.split("\n", 1)[0]
      and "靠人看的" not in next(v for k, v in sec2.items() if k.startswith("還沒碰到")), out2)
check("報告：看不懂的項目列出來（寫「無」的不算寫錯）", "寫錯的｜指令:a、L-12" in wrong2 and "靠人看的" not in wrong2, out2)

# ---- 命中紀錄：壞掉的位元組不當掉、好幾個程序同時寫不掉行
with open(H.path(), "ab") as f:
    f.write(b"\xff\xfe\x00broken line\n")
check("命中紀錄：檔案裡有壞掉的位元組，其他行照樣讀得到", len(H.read()) == len(hits) + 1, H.read())
WORKER = os.path.join(TMP, "append_worker.py")
with open(WORKER, "w", encoding="utf-8") as f:
    f.write("import sys\nsys.path.insert(0, sys.argv[1])\nimport hitlog as H\n"
            "for i in range(40):\n"
            "    with H.locked(sys.argv[2]):\n"
            "        H.append(sys.argv[2], sys.argv[3] + '\\t' + str(i) + '\\t' + 'x' * (i * 7 % 61) + '\\tEND\\n')\n")
import subprocess  # noqa: E402
SHARED = os.path.join(LOCAL, "shared.log")
procs = [subprocess.Popen([sys.executable, "-I", WORKER, os.path.join(os.path.dirname(HERE), "hooks"), SHARED, f"w{k}"]) for k in range(8)]
codes = [p.wait(timeout=120) for p in procs]
with open(SHARED, encoding="utf-8", errors="replace") as f:
    lines = f.read().split("\n")[:-1]
whole = {(c[0], c[1]) for c in (x.split("\t") for x in lines) if len(c) == 4 and c[3] == "END" and set(c[2]) <= {"x"}}
check("命中紀錄：8 個程序同時各寫 40 行，320 行都在、沒有斷掉的行、鎖檔有刪掉",
      codes == [0] * 8 and len(lines) == 320 and len(whole) == 320 and not os.path.exists(H.locked(SHARED).lock)
      and not [n for n in os.listdir(LOCAL) if n.endswith(".lock")], (codes, len(lines), len(whole)))
NS2 = {"MSG_A": "已擋下（自動檢查）：{why}。這是甲規則才有的一段說明，例：`--format '{{{{range .Env}}}}'` 後面還有字",
       "MSG_B": "已擋下（自動檢查）：乙規則專用的說明（{why}）"}
check("命中紀錄：開頭一樣的訊息不會互相算進去（拿最長的那段固定文字比；範本裡跳脫的大括號照 format 的規則拆）",
      H.matched_consts(NS2["MSG_B"].format(why="x"), NS2) == ["MSG_B"] and H.matched_consts(NS2["MSG_A"].format(why="y"), NS2) == ["MSG_A"],
      (H.matched_consts(NS2["MSG_B"].format(why="x"), NS2), H.matched_consts(NS2["MSG_A"].format(why="y"), NS2)))

# ---- 文件裡教的寫法，原文丟給解析都要看得懂（範例自己被判成寫錯過一次）
wrong = []
check("觸發：「無（誰、什麼時候看）」括號裡的頓號不是分隔，不算寫錯", V.parse_trigger("無（誰、什麼時候看）、L-901", wrong) == ([], {"L-901"}) and wrong == [],
      wrong)
examples = []
for doc in ("templates/skill-changelog.md", "references/retro.md"):
    with open(os.path.join(os.path.dirname(HERE), *doc.split("/")), encoding="utf-8") as f:
        for body in V.TRIGGER.findall(f.read()):
            if body.strip() not in ("", "…"):
                w = []
                V.parse_trigger(body, w)
                examples.append((doc, body, w))
check("觸發：範本與回顧做法裡的每個範例都看得懂", len(examples) >= 3 and all(not w for _, _, w in examples), examples)
LOG3 = (HEAD + f"| {D(5)} | 逗號切開的 | x | y〔觸發：指令:sampledeploy-cli,status〕 | ⏳ 待驗證 |\n")
write("skill-changelog.md", LOG3)
buf = io.StringIO()
with redirect_stdout(buf):
    V.main()
out3 = buf.getvalue()
sec3 = {t.split("\n", 1)[0]: t for t in out3.split("\n## ")}
good3 = next(v for k, v in sec3.items() if k.startswith("可以填 ✅"))
wrong3 = next((v for k, v in sec3.items() if k.startswith("〔觸發〕有看不懂")), "")
check("報告：〔觸發〕有寫錯項目的列不進「可以填 ✅」，只列在最後一段（附其餘項目碰到的證據）",
      "逗號切開的" not in good3 and "逗號切開的｜status（其餘的項目碰到：指令「sampledeploy-cli」" in wrong3, out3)

shutil.rmtree(TMP, ignore_errors=True)
print("failures:", fail)
sys.exit(1 if fail else 0)
