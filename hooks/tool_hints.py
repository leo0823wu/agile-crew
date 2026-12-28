"""工具呼叫的提醒 hook（只提醒、不擋）：把已知會一再發生的坑，在發生當下告訴 Claude 怎麼處理。

掛在 PreToolUse、PostToolUse、PostToolUseFailure（matcher: Bash|PowerShell；PostToolUse 另加 mcp__terminal__run_in_terminal）。

L-036 Windows 主控台編碼：
  - 執行前：`python ... xxx.py` 的腳本會印非 ASCII 字、卻沒有 `reconfigure(` 也沒用 `-X utf8` → 提醒先加
  - 執行後：輸出出現 UnicodeEncodeError（cp1252／charmap／cp950）→ 告訴它怎麼修，不要原樣重跑
L-055 Git Bash 卡住：
  - 執行後：Bash 出現「Command timed out after」→ 記下這個工作階段，提醒簡單指令卡住代表 Bash 掛了，改用 PowerShell／Read／Grep
  - 執行前：同一個工作階段 30 分鐘內 Bash 逾時過，又要用 Bash 跑簡單指令 → 再提醒一次
L-105 舊 repo 搬到新主機：
  - 執行前：指令（或它執行的 .sh）用 `git push` 推 `refs/heads/*`，卻沒推 `refs/remotes/` → 提醒只存在遠端追蹤的分支會漏掉
L-161 遠端重啟／重建容器：
  - 執行前：指令有 ssh，指令本身或裡面出現的本機 .sh（含 PowerShell `$f="..."` 變數）有 docker restart／compose up／--force-recreate，
    卻沒有一起跑 restart_precheck → 提醒先檢查主機名稱解析、連線、docker diff、磁碟
L-234 證明測試會紅的對照組腳本：
  - 執行前：指令執行的 .py／.ps1／.sh 同時有替換檔案內容、跑測試（mvnw、pytest、npm test…）、還原（finally、Copy-Item、cp）
    → 提醒四點（先跑基準、逐檔退回、只看預期測試、XML 讀報告）；同一工作階段每支腳本只提醒一次
L-072 臨時資料庫容器用 socket 判斷好了：
  - 執行前：指令（或它執行的本機 .sh）`docker run` 開 mariadb／mysql，等好了用 `mysqladmin ping` 或 `select 1`，
    卻沒有 `--protocol=TCP`、也沒等第二次 `ready for connections` → 提醒改用 TCP 判斷
L-122 本機跑 Java 沒指定 JDK：
  - 執行前：指令直接跑 mvnw／mvn 的 test、verify、package、install、spring-boot:run，沒設 JAVA_HOME，
    而 pom.xml（指令裡 cd 過去的資料夾、-f 指的檔、或目前資料夾）寫 Java 1.8／8／11 → 提醒先設 JAVA_HOME；同一份 pom 每個工作階段一次
L-001 同一條規則只改一處：
  - 執行前：git commit（暫存區；同一段先 git add／commit -a 就看工作區）→ 跑 scripts/same_rule_check.py，
    列出「這次改掉的那一行／名稱／字串／數字／中文字」還留在哪些沒動到的地方；5 秒沒跑完就提醒 commit 後手動跑
（L-020 Python／PowerShell 叫到 WSL 的 bash：原本在這裡提醒，第二次沒跳出來，改成 guard_tool_input.py 規則 20 直接擋）
L-282 子代理沒指定模型：
  - 執行前：Agent 工具沒帶 `model`（fork 除外）→ 提醒照步驟做的工作指定較便宜的模型；同一工作階段只提醒一次
L-188 終端機分頁等使用者輸入：
  - 執行後：run_in_terminal 跑的指令（或它執行的 .sh／.ps1）會停下來等輸入（read -s／read -p／Read-Host／getpass、ssh、sudo）
    → 提醒馬上用 show_pane 把那個分頁打到前面、照抄最後一行提示（2026-11-10 背景分頁開了，使用者說「我沒看到輸入密碼的畫面」）
L-062 錯誤數到 0 就說修好：
  - 執行後：指令經 ssh 在主機的 log（docker logs、journalctl、*.log）裡數錯誤筆數，輸出有一行是 0
    → 提醒先寫明錯誤由什麼觸發、修改後再跑過一次才算；每個工作階段一次
踩坑表的格式（L-316）：
  - 執行前：Edit／Write 技能的 lessons-workflow.md／lessons-tech.md，新寫的列不是四欄（規則層）、寫成段落、規則太長
    → 提醒改成「規則一列＋細節一段」（還開著的工作階段、別的裝置會照舊的五欄寫法加）
待驗證的技能改動：
  - 執行前：Edit／Write 回顧紀錄 retro-log.md → 列出這個工作階段碰到的待驗證改動（改版紀錄〔觸發〕對上的，
    scripts/verify_changes.py），請 Claude 順手填成效；同一列每個工作階段只提一次
每提醒一次記一筆命中（hooks/hitlog.py → `<本地>/hook-hits.log`），verify_changes.py 用它數「這條規則之後命中幾次」。

登入前置（PreToolUse，內建瀏覽器 navigate／preview_start）：
  - 要開的網址符合本地 `login-hints.json` 的片段 → 提醒登入前要先做的事（例：先幫使用者打開帳密檔）

任何錯誤都安靜放行（exit 0、不輸出）。
"""
import json
import os
import re
import sys
import tempfile
import time

STATE_DIR = os.path.join(tempfile.gettempdir(), "claude-tool-hints")
HANG_WINDOW = 30 * 60
SIMPLE_CMD = re.compile(r"^\s*(?:cd\s+\S+\s*(?:&&|;)\s*)?(cat|sed|grep|head|tail|ls|cp|mv|wc|find|echo|docker\s+ps|git\s+(?:status|log|diff))\b")
PY_FILE = re.compile(r"(?:^|[\s;&|(\"'])(?:\S*[\\/])?(?:python(?:3)?(?:\.exe)?|py)[\"']?\s+((?:-\S+\s+)*)[\"']?([^\s\"']+\.py)\b", re.I)
RUNS_PY = re.compile(r"(?:^|[\s;&|(\"'/\\])(?:python(?:\d+(?:\.\d+)?)?|py)(?:\.exe)?[\"']?(?:\s|$)", re.I)
# 要像真的 traceback（`UnicodeEncodeError: 'charmap' codec`）；測試名稱、說明文字裡提到這個字不算（2026-11-06 跑 test_tool_hints 誤報）
ENCODE_ERR = re.compile(r"UnicodeEncodeError: '(cp1252|charmap|cp950|cp437)' codec")

FIX_036 = ("L-036：Windows 主控台的 Python 輸出編碼不是 UTF-8，`python -I` 又會忽略 PYTHONIOENCODING，印中文就當掉。"
           "修法（擇一）：腳本開頭加 `import sys; sys.stdout.reconfigure(encoding=\"utf-8\")`；或執行時加 `-X utf8`（`python -X utf8 -I x.py`，-I 不會擋 -X）。"
           "不要原樣重跑。")
HANG_055 = ("L-055：Bash 逾時了。如果剛才是簡單指令（cat／sed／grep／cp／ls／docker ps），代表 Git Bash 卡住了（電腦負載高或背景服務佔住），"
            "這個工作階段接下來讀檔改用 Read／Grep 工具、其他指令改用 PowerShell，**不要重試 Bash**；"
            "要清殘留程序可用 PowerShell `Get-Process bash | Stop-Process`（先確認沒有自己要的背景工作）。"
            "如果是本來就要跑很久的工作（上傳、建置、測試），改用 run_in_background。")
SH_FILE = re.compile(r"(?:^|[\s;&|(\"'])(?:bash|sh)\s+[\"']?([^\s\"']+\.sh)\b")
GIT_PUSH = re.compile(r"\bgit\b(?:\s+-C\s+\S+)?(?:\s+-c\s+\S+)*\s+push\b(?![^\n;&|$`#\"'()]*\s(?:--dry-run|-n)(?=\s|$))")
# L-001：commit 前自動跑 scripts/same_rule_check.py，列出「這次改掉的寫法還留在哪些沒動到的地方」
GIT_COMMIT = re.compile(r"""\bgit\b(?:\s+-C\s+("[^"]+"|'[^']+'|\S+))?(?:\s+-c\s+\S+)*\s+commit(?![-\w])""")
CD_TO = re.compile(r"""(?:^|[;&|\n(])[ \t]*(?:cd|Set-Location|sl|pushd|Push-Location)\s+(?:-Path\s+|-LiteralPath\s+)?("[^"]+"|'[^']+'|[^\s;&|]+)""", re.I)
SAME_RULE_001 = ("L-001 同一條規則檢查（commit 前自動跑 `scripts/same_rule_check.py`）：\n{report}\n"
                 "逐一看：同一個價格／條件／文案／防護在另一處也要改的，先改再 commit；不用改的，交付報告寫一句為什麼。")
SAME_RULE_SLOW = ("L-001：這次改動太大，同一條規則檢查 {sec} 秒內沒跑完。commit 後手動跑 "
                  "`python -X utf8 -I ~/.claude/skills/agile-crew/scripts/same_rule_check.py <repo> --commit HEAD`，逐一看列出的地方。")
SAME_RULE_BUDGET = 5
PUSH_QA_028 = ("L-028：要推送了。中、大的需求推之前要有獨立驗收（QA 子代理看 diff、出對抗測試），自己跑的測試與回歸不算；"
               "還沒驗就先開 QA，驗完再推。小的需求忽略這則。")
DEPLOY_QA_028 = ("L-028：要在正式環境換版了。QA 上一輪如果是退回，修好的這一版要再請獨立 QA 看過才上線；"
                 "自己重跑測試不算。還沒驗就先開 QA；已經驗過或小的需求就忽略。")
# 用 remote_run.py 在主機上跑「<腳本>.sh go」才算（check、rollback、讀檔都不算）
DEPLOY_GO = re.compile(r"remote_run\.py\b.*\.sh\s+go\b", re.S)
MIGRATE_105 = ("L-105：這是在把 repo 整批推到新主機嗎？只推 `refs/heads/*` 會漏掉只存在遠端追蹤裡的分支（本機常只有 master）。"
               "要一起推 `refs/remotes/origin/<分支>:refs/heads/<分支>`（本機沒有同名分支的那些），加 tags；"
               "推之前查 shallow、LFS；推完 `ls-remote` 逐分支比對 SHA 才改本機遠端。")
RESTART_156 = ("L-161：這次要在遠端機器重啟／重建容器。先跑 `scripts/restart_precheck.sh <容器>`（傳上去用 bash 跑；"
               "查容器解析自己主機名稱的速度、設定裡的資料庫／外部主機連不連得到、docker diff 裡被直接改過的檔、磁碟），"
               "有 ⚠ 先處理再重啟。重建（換 image、--force-recreate）會丟掉容器裡手改的檔；連不到又沒設逾時的連線會拖垮整站。"
               "已經檢查過就忽略。")
READERS_159 = ("L-159：這支 SQL 會寫入 {tables}。寫之前要知道還有誰在讀這些表（同網站的別頁、別的系統、排程）——"
               "兩次都是使用者提醒或做完才發現（共用設定表被別的系統讀；另一頁也顯示同一份資料、而且讀法早就錯了）。"
               "跑 `python -X utf8 -I ~/.claude/skills/agile-crew/scripts/find_table_readers.py <工作區根目錄> {tables}`，"
               "把每個讀取處放進計畫逐一判斷這次會不會影響它。這個工作階段已經查過就忽略。")
SQL_FILE = re.compile(r"(?<![^\s\"'<>|;&])((?:[A-Za-z]:)?[^\s\"'<>|;&]+\.sql)\b", re.I)
# 真的在執行 SQL 檔(cat／Read 看內容不算):mysql、psql 這類用戶端,或專案自己的執行腳本(名稱含 db_local、run_sql、db_sql)
EXEC_SQL = re.compile(r"\b(?:mysql|mariadb|psql|sqlcmd|db_local|run_sql|db_sql)\w*|<\s*\S+\.sql", re.I)
SQL_WRITE = re.compile(r"\b(?:insert\s+(?:ignore\s+)?into|replace\s+into|update|delete\s+(?:\w+\s+)?from|alter\s+table|truncate(?:\s+table)?)"
                       r"\s+(?:`?\w+`?\.)?`?(\w+)`?", re.I)
# docker 後面（可夾 -f x.yml 這類選項）緊接 restart／up 才算；`$DC up -d`（變數存 docker compose）也算；grep restart 這類不算
RESTART_CMD = re.compile(r"\bdocker(?:-compose|\s+compose)?(?:\s+-[-\w]+(?:[ =][^\s;|&]+)?)*\s+(?:restart|up)\b"
                         r"|--force-recreate|^\s*\$\{?\w+\}?\s+(?:up|restart)\b", re.M)
# PowerShell `$f="..."`、Bash `S="..."`（指令裡用 "$f.lf"、"$S/x.sh" 指到本機的 .sh）
PS_VAR = re.compile(r"(?:\$|(?:^|(?<=[\s;&]))(?=\w+=))(\w+)\s*=\s*[\"']([^\"']+)[\"']")
LOCAL_SH = re.compile(r"((?:[A-Za-z]:)?[^\s\"';|&<>]*\.sh)(?:\.lf)?\b")


SED_INPLACE = re.compile(r"\bsed\s+(?:-[A-Za-z]*\s+)*-[A-Za-z]*i")
UI_FILE = re.compile(r"\.(html?|vue|css|scss|less|jsx|tsx|jsp|svelte)$", re.I)
UIUX_244 = ("L-244：要改畫面檔，但這個工作階段還沒載入 UI/UX 設計技能。只要跟畫面有關，不分大小都要用 UI/UX："
            "小的需求先載入 UI/UX 技能（例：ui-ux-pro-max）照它的層次、字級、對比做；中、大的需求另開 UI/UX 子代理驗收。"
            "品牌色、字型沿用該品牌既有的（從它的網站樣式取），不要自己配。")
MODEL_282 = ("L-282：這個子代理沒指定 `model`。照步驟做的工作（跑測試、照清單實測、查資料、讀頁面、掃描）指定較便宜的模型（例：sonnet）；"
             "要判斷取捨的（規格、設計方案、複查別人的結論）才用跟主對話一樣的。這個工作階段只提醒這一次。")
WRITER_272 = ("L-272：這個子代理要寫或改文件／簡報／手冊，但簡報裡沒套〈文件寫手〉範本（`references/agent-briefs.md`）。"
              "只寫「讀習慣檔」不夠：要寫明照 `references/writing.md` 流程（先列標題、讀者子代理、check_doc_style／check_plain_doc）、"
              "有版面的載入 UI/UX 技能、「標題式＝每行一句完整的話」。已經寫了就忽略。")
# 要有「寫／改」的動作接著文件名詞才算：派 QA、開發子代理的提示本身也叫「簡報」（QA 簡報、照簡報實測），不能一看到就提醒（2026-12-10）
DOC_TASK = re.compile(r"(?:寫|改|更新|產出|製作|做|整理|草擬|撰寫|修訂|補)[^，。；：\n]{0,10}?(?:簡報|投影片|操作手冊|使用手冊|布達|報告書|說明文件)"
                      r"|\b(?:write|draft|update|create|build|revise)\s+(?:the\s+|a\s+|an\s+)?(?:\w+\s+)?(?:slides?|deck|manual)\b", re.I)
WRITER_OK = re.compile(r"文件寫手|writing\.md")
# L-072：臨時 MariaDB／MySQL 容器用 socket 判斷「好了」（mysqladmin ping、mysql -e 'select 1'）。映像檔初始化時先開一個
# 只收 socket 的暫時伺服器，ping 會先成功，接著它重啟，下一個指令就斷線（2026-12-14 再犯：CREATE DATABASE 撞到重啟空窗）
DOCKER_DB_RUN = re.compile(r"\bdocker\s+run\b[^\n]*\b(?:mariadb|mysql)(?::[\w.\-]+)?(?:\s|$)", re.I)
SOCKET_READY = re.compile(r"\bmysqladmin\b[^\n]*\bping\b|\b(?:mysql|mariadb)\b[^\n]*-e\s*[\"']?select\s+1\b", re.I)
DB_READY_072 = ("L-072：這支在開臨時 MariaDB／MySQL 容器，等它好了用的是 socket（`mysqladmin ping` 或不帶 `--protocol=TCP` 的 `select 1`）。"
                "映像檔初始化時會先開一個只收 socket 的暫時伺服器，ping 先成功、接著它重啟，下一個指令就斷線。"
                "改成用 TCP 判斷：`mysql --protocol=TCP -h127.0.0.1 -uroot -e 'select 1'`（暫時伺服器不收 TCP），"
                "或等 `docker logs` 出現第二次 `ready for connections`。")
CRLF_070 = ("L-070：{files} 是 CRLF 換行，在 Git Bash 用 `sed -i` 會把整個檔的換行改掉（diff 變成整檔都改）。"
            "改用位元組替換：`python -c \"b=open(p,'rb').read(); assert b.count(old)==1; open(p,'wb').write(b.replace(old,new))\"`（old／new 用 bytes），"
            "改完 `git diff --stat` 確認只動到那幾行。")


def crlf_sed_targets(cmd, cwd):
    """L-070：Bash 指令有 sed -i，且指令裡提到的既有檔案含 CRLF → 回傳檔名（for 迴圈的檔名也會掃到）。"""
    if not SED_INPLACE.search(cmd):
        return []
    base = cwd or os.getcwd()
    m = re.match(r"\s*cd\s+[\"']?([^\"'&;]+?)[\"']?\s*(?:&&|;)", cmd)
    if m:
        base = m.group(1).strip()
    def win(path):
        mm = re.match(r"^/([a-zA-Z])/(.*)$", path)
        return f"{mm.group(1)}:/{mm.group(2)}" if mm else path
    base = win(base)
    hits = []
    for tok in re.findall(r"[^\s\"';|&()<>]+", cmd):
        if "/" not in tok and "." not in tok:
            continue
        cand = win(tok)
        path = cand if os.path.isabs(cand) else os.path.join(base, cand)
        try:
            if os.path.isfile(path) and os.path.getsize(path) < 20_000_000:
                with open(path, "rb") as f:
                    if b"\r\n" in f.read(65536):
                        hits.append(os.path.basename(path))
        except OSError:
            pass
    return sorted(set(hits))


def remote_restart_unchecked(cmd, cwd):
    """經 ssh 在遠端重啟／重建容器（指令本身，或指令裡出現的本機 .sh），而且沒有一起跑 restart_precheck。"""
    if not re.search(r"\bssh(?:\.exe)?\b", cmd):
        return False
    expanded = cmd
    for name, value in PS_VAR.findall(cmd):  # 變數名稱要整個對上：$S 不能換掉 $SCP 的開頭
        expanded = re.sub(r"\$\{?" + re.escape(name) + r"\}?(?!\w)", lambda _m: value, expanded)
    texts = [cmd]
    for m in LOCAL_SH.finditer(expanded):
        for path in (m.group(0), m.group(1)):
            path = os.path.expanduser(os.path.expandvars(path))
            if not os.path.isabs(path):
                path = os.path.join(cwd or os.getcwd(), path)
            try:
                if os.path.isfile(path) and os.path.getsize(path) < 300_000:
                    texts.append(open(path, encoding="utf-8", errors="replace").read())
                    break
            except Exception:
                pass
    joined = "\n".join(texts)
    return bool(RESTART_CMD.search(joined)) and "restart_precheck" not in joined


def db_ready_by_socket(cmd, cwd):
    """開臨時 MariaDB／MySQL 容器（指令本身或它執行的本機 .sh），等好了卻用 socket 判斷（L-072）。"""
    texts = [cmd]
    for m in LOCAL_SH.finditer(expand_vars(cmd)):
        path = os.path.expanduser(os.path.expandvars(m.group(1).strip("\"'")))
        if not os.path.isabs(path):
            path = os.path.join(cwd or os.getcwd(), path)
        try:
            if os.path.isfile(path) and os.path.getsize(path) < 300_000:
                texts.append(open(path, encoding="utf-8", errors="replace").read())
        except Exception:
            pass
    joined = "\n".join(texts)
    if not DOCKER_DB_RUN.search(joined) or not SOCKET_READY.search(joined):
        return False
    return "--protocol=TCP" not in joined and "ready for connections" not in joined


# L-122：pom 指定 Java 8／11，指令卻沒設 JAVA_HOME，用到這台預設的 JDK 17：沙箱裡起內嵌 Tomcat loopback 失敗、
# 測試用到新版 API 也會過（2026-10-16、12-14 再犯；12-14 先懷疑是改動造成，對照組才排除，多花 4 次）
MVN_GOAL = re.compile(r"(?:^|[\s;&|(/\\])(?:mvnw(?:\.cmd)?|mvn(?:\.cmd)?)\s[^\n;&|]*?(?<=\s)(?:clean\s+)?(?:test|verify|package|install|spring-boot:run)\b", re.I)
JAVA_HOME_SET = re.compile(r"\bJAVA_HOME\s*=|\$env:JAVA_HOME\s*=|\btoolchains?\b", re.I)
POM_JAVA = re.compile(r"<(?:java\.version|maven\.compiler\.(?:source|target|release))>\s*(1\.8|8|11)\s*<", re.I)
CD_DIR = re.compile(r"(?:^|[;&|\n(])[ \t]*(?:cd|Set-Location|pushd)\s+(?:-Path\s+)?(\"[^\"]+\"|'[^']+'|[^\s;&|]+)", re.I)
POM_FLAG = re.compile(r"\s-f\s+(\"[^\"]+\"|'[^']+'|\S+)")
JDK_122 = ("L-122：{pom} 指定 Java {v}，這個指令卻沒設 JAVA_HOME，會用這台預設的 JDK（可能是 17）。"
           "JDK 17 在沙箱起內嵌 Tomcat 會 `Unable to establish loopback connection`，測試用到新版 API 也照樣會過，結果跟專案實際環境不同。"
           "指令前先指到 Java {v}：PowerShell `$env:JAVA_HOME='<JDK 資料夾>'; .\\mvnw.cmd …`，Bash `JAVA_HOME='<JDK 資料夾>' ./mvnw …`。"
           "專案本來就要 17 時，起站加 `-Djdk.net.unixdomain.tmpdir=<不存在的資料夾>`。")


def jdk_unpinned(cmd, cwd):
    """跑 mvnw／mvn 卻沒設 JAVA_HOME，且 pom 寫 Java 8／11 → 回傳 (pom 路徑, 版本)；否則 None（L-122）。"""
    if not MVN_GOAL.search(cmd) or JAVA_HOME_SET.search(cmd):
        return None
    base = cwd or os.getcwd()
    cands = []
    m = POM_FLAG.search(cmd)
    if m and m.group(1).strip("\"'").lower().endswith(".xml"):
        cands.append(m.group(1).strip("\"'"))
    for d in reversed(CD_DIR.findall(cmd)):
        cands.append(os.path.join(d.strip("\"'"), "pom.xml"))
    cands.append("pom.xml")
    for p in cands:
        p = os.path.expanduser(p)
        m = re.match(r"^/([a-zA-Z])/(.*)$", p)   # Git Bash 的 /c/work/... → C:/work/...，不然會退回目前資料夾的 pom、對錯專案
        if m and os.name == "nt":
            p = f"{m.group(1).upper()}:/{m.group(2)}"
        if not os.path.isabs(p):
            p = os.path.join(base, p)
        if os.path.isdir(p):
            p = os.path.join(p, "pom.xml")
        try:
            if os.path.isfile(p) and os.path.getsize(p) < 300_000:
                v = POM_JAVA.search(open(p, encoding="utf-8", errors="replace").read())
                return (os.path.normpath(p), v.group(1)) if v else None
        except Exception:
            continue
    return None


def pushes_heads_only(cmd, cwd):
    """git push 推 refs/heads/*，卻沒有推 refs/remotes/（看指令本身和它執行的 .sh）。"""
    texts = [cmd]
    for m in SH_FILE.finditer(cmd):
        path = os.path.expanduser(os.path.expandvars(m.group(1)))
        if not os.path.isabs(path):
            path = os.path.join(cwd or os.getcwd(), path)
        try:
            if os.path.getsize(path) < 300_000:
                texts.append(open(path, encoding="utf-8").read())
        except Exception:
            pass
    return any(re.search(r"git\b[^\n]*\bpush\b[^\n]*refs/heads/\*", t) and "refs/remotes/" not in t for t in texts)


SCRIPT_TOKEN = re.compile(r"[^\s\"'&;|()]+\.(?:sh|ps1)\b", re.I)
WAITS_INPUT = re.compile(r"\bread\s+-[A-Za-z]*[sp]|\bRead-Host\b|\bgetpass\b|\bpause\b")
CMD_WAITS = re.compile(r"(?:^|[\s;&|(\"'])(?:ssh|scp|sudo|Read-Host)\b", re.I)
TAB_ID = re.compile(r'tab_id\\?"\s*:\s*\\?"([\w-]+)|terminal tab \\?"([\w-]+)')
TERMINAL_188 = ("L-188：這個終端機分頁會停下來等使用者輸入（密碼／按 Enter），但 run_in_terminal 常在背景開分頁，使用者看不到提示。"
                "現在就用 `mcp__ccd_view__show_pane`（pane: terminal, tab_id: {tab}）把它打到前面，回覆裡附分頁連結；"
                "照抄它最後一行提示（先用 read_terminal 看），說明那是終端機裡的一行字、不是跳出視窗，點進去打完按 Enter。")


# 只算「被執行」的腳本：python x.py、bash x.sh、& x.ps1／-File x.ps1／.\x.ps1；cp、sed、cat 提到檔名不算
MUT_SCRIPT = re.compile(r"(?:\b(?:python(?:3)?(?:\.exe)?|py|bash|sh)[\"']?\s+(?:-[XW]\s+\S+\s+|-\S+\s+)*|(?:^|[;&|]\s*)&\s*|-File\s+|(?:^|[;&|]\s*)\.[\\/])"
                        r"[\"']?([^\s\"'&;|()<>]+\.(?:py|ps1|sh))\b", re.I | re.M)
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_RUNNER = re.compile(r"\bmvnw?\b|\bgradlew?\b|\bpytest\b|\bnpm\s+(?:run\s+)?test\b|\bjest\b|\bvitest\b|\bgo\s+test\b|\bdotnet\s+test\b", re.I)
RESTORE = re.compile(r"\bfinally\b|shutil\.copy|Copy-Item|\bcp\s|\btrap\b", re.I)
REPLACE = re.compile(r"\.replace\(|-replace\b|\bsed\s|write_text\(|Set-Content", re.I)
MUTATION_234 = ("L-234：{name} 看起來是「改壞檔案 → 跑測試 → 還原」的對照組腳本。跑之前確認四點："
                "①第一筆先跑不改任何檔的基準，必須通過、輸出裡真的有跑到測試（例：有 `Tests run:`），基準沒過後面的「紅」都不算；"
                "每次跑之前先刪掉舊的測試報告，測試指令沒跑起來（例：`mvnw.cmd` 少 `.\\`）時才不會讀到上一次的結果、全部看成沒紅；"
                "②每個改過的檔各自退回一次（工具函式、呼叫端、樣板都算）；"
                "③只看預期的那個測試有沒有紅，程式跑不起來（語法錯、匯入失敗）或別的測試紅都不算；"
                "④用 XML 解析器讀測試報告（surefire `TEST-*.xml`），不用單行 grep。還原後把修改時間設成現在（L-107）；"
                "⑤腳本若每組都重新複製工作目錄，跑完之前不要再改受測程式（會混到兩版、要整批重跑）：先 commit 或複製一份固定版本再跑；"
                "⑥不要在腳本外面包 `timeout`（被砍時 finally 不會跑，改壞的那行會留在主程式），腳本自己攔 SIGTERM 還原，跑完用 `git diff` 確認；"
                "⑦要換掉的字串先數出現次數，跟預期（通常 1 次）不同就報「改不到」、不算紅也不算沒紅（程式重寫後字串不見，默默不改會看錯）；"
                "需求改過（例：錯誤訊息統一）先逐項想「改回去行為還會不會不同」，不會的是等價改動，拿掉、改驗別的看得到的結果；"
                "⑧受測的是 Python 時跑測試加 `-B`（不寫 pyc）、複本不帶 `__pycache__`：同一個檔連續改壞兩處，大小一樣又在同一秒寫入時"
                "會沿用上一處的編譯結果，這一處其實沒被測到（L-303）。已經照做就忽略。")


# L-019：`指令 | tail; echo $?` 讀到的是 tail 的結束碼，前面失敗也看起來成功（Bash 指令，或寫進 .sh）
PIPE_EXIT = re.compile(r"(?<!\|)\|\s*(?:tail|head|grep(?!\s+-\w*q)|sed|awk|tee|cut|sort)\b[^\n;|&]*(?:;|\n)\s*(?:echo\b[^\n;|]*\$\?|\w+=\$\?|(?:if\s+)?\[+\s*\"?\$\?)")
PIPE_OK = re.compile(r"pipefail|PIPESTATUS")
PIPE_019 = ("L-019：`指令 | tail; echo $?` 印出來的是最後一段（tail／grep）的結束碼，前面的指令失敗也會是 0。"
            "要判斷成功與否：先把輸出導到檔案、馬上取 `$?`，再看檔案；或用 `set -o pipefail`、`${PIPESTATUS[0]}`。")
# L-052：.ps1 裡把變數接給外部程式，PowerShell 5.1 會照主控台編碼加 BOM 或把中文變問號
PS_PIPE = re.compile(r"(?m)^(?!\s*#)[^\n]*\$\w+\s*\|\s*&?\s*[\"']?(?:ssh|scp|docker|mysql|mariadb|psql|python|git|plink)\b", re.I)
PS_ENC_OK = re.compile(r"\$OutputEncoding|InputEncoding", re.I)
PS_PIPE_052 = ("L-052：這支 .ps1 把變數用管線接給外部程式，卻沒設輸入編碼：PowerShell 5.1 可能在最前面多送 BOM、中文變問號，"
               "金鑰、密碼、SQL 收到的第一個字就是錯的。開頭加 "
               "`[Console]::InputEncoding = $OutputEncoding = New-Object System.Text.UTF8Encoding($false)`，收的那一端先檢查長度或格式再動手。")


# L-062：log 裡數錯誤數到 0，就回報「修好了」「停了」；錯誤其實要等某個排程或動作才會觸發
LOG_SRC = re.compile(r"\bdocker(?:-compose|\s+compose)?\s+logs\b|\bjournalctl\b|\.log\b|\bcatalina\b|access_log", re.I)
_ERR = r"(?:error|exception|fail|denied|refused|timed?\s?out|錯誤|失敗)"
GREP_SEG = re.compile(r"\b[efz]?grep\b((?:[^;&|\n'\"]|'[^'\n]*'|\"[^\"\n]*\")*)", re.I)      # 一個 grep 和它的參數；引號裡的 | 是樣式
GREP_COUNT = re.compile(r"\s-[a-z]*c[a-z]*\b|\s--count\b", re.I)
ERR_WORD = re.compile(_ERR, re.I)
LOG_COUNT = re.compile(_ERR + r"[^\n;&]*\|\s*wc\s+-l\b|log_daily_count", re.I)
REMOTE = re.compile(r"\bssh(?:\.exe)?\b|run_remote", re.I)      # 只看遠端主機：本機測試、建置的 log 數到 0 很平常（回放 24 個工作階段有 17 個是這種）
ZERO_LINE = re.compile(r"(?mi)^(?![^\n]*\b(?:rc|exit|exitcode|ret|status)\s*[:=])[ \t]*(?:[^\n]*[:=：][ \t]*)?0[ \t\r]*$")
ZERO_062 = ("L-062：log 裡這個錯誤是 0 筆，不等於修好了。回報「修好／停了」之前先寫清楚兩件事：①這個錯誤由什麼觸發（排程幾點跑、誰按了什麼）"
            "②修改之後那件事已經再發生過至少一次。還沒再跑過就回報「還沒驗到，等 <什麼時候> 再看」。"
            "影響多大（漏幾筆、壞多久）也要線上紀錄的數字，沒查到就寫「不知道」，不用程式版本推算。只是在盤點、不下結論就忽略。")


def counts_errors(cmd):
    return bool(LOG_COUNT.search(cmd)) or any(GREP_COUNT.search(s) and ERR_WORD.search(s) for s in GREP_SEG.findall(cmd))


def log_zero_count(cmd, out):
    """在遠端主機的 log 裡數錯誤，而且輸出有一行是 0。"""
    return bool(REMOTE.search(cmd) and LOG_SRC.search(cmd) and counts_errors(cmd) and ZERO_LINE.search(out))


def piped_exit_code(text):
    """接了管線才讀 $?，而且沒有 pipefail／PIPESTATUS。"""
    return bool(PIPE_EXIT.search(text)) and not PIPE_OK.search(text)


# 用腳本把回顧列寫進 retro-log：收尾檢查與耗時紀錄只認 Edit／Write 工具，認不到就沒有耗時、也不會列出待驗證的改動
RETRO_ROW_TEXT = re.compile(r"\|\s*20\d\d-\d\d-\d\d\s*\|")
RETRO_SCRIPT = ("回顧紀錄（retro-log.md）的新列不要用腳本寫：收尾檢查與耗時紀錄只認編輯工具，用腳本寫的那一列沒有耗時、還會再被擋一次。"
                "做法：Grep `^\\|---` 拿到〈回顧紀錄〉分隔線的行號，Read 那一行（limit 1），再用 Edit 把新列插在它下面；其他檔照樣可以用腳本。")


def written_script_hint(tin):
    """寫 .sh／.ps1／.py 時看內容。回傳提醒或空字串。"""
    path = (tin.get("file_path") or "").lower()
    text = tin.get("content") or tin.get("new_string") or ""
    if path.endswith((".py", ".ps1", ".sh")) and "retro-log.md" in text and RETRO_ROW_TEXT.search(text) \
            and not re.search(r"[\\/](?:hooks|scripts)[\\/][^\\/]+$", path):
        return RETRO_SCRIPT
    if path.endswith(".sh") and piped_exit_code(text):
        return PIPE_019
    if path.endswith(".ps1") and tin.get("content") and PS_PIPE.search(text) and not PS_ENC_OK.search(text):
        return PS_PIPE_052
    return ""


SCRATCH_174 = ("L-174：要刪的暫存資料夾裡有腳本（{names}）。之後還會重跑的（打包、比對、本機啟動、驗證）先搬到專案的文件資料夾"
               "（例：`<專案>\\部署\\工具\\`），附一行用法；不會再用的才刪。曾發生：隔天要重做上線包，得從對話紀錄撈回打包與啟動腳本。")
RM_RECURSIVE = re.compile(r"\brm\s+(?:-\w*\s+)*-\w*[rR]\w*\b|\bRemove-Item\b[^;|&]*-Recurse", re.I)
SH_ASSIGN = re.compile(r"(?:^|[\s;&])\$?(\w+)\s*=\s*[\"']([^\"']+)[\"']")
SCRIPT_EXT = (".py", ".sh", ".ps1")


def scratch_scripts_removed(cmd):
    """遞迴刪除含 scratchpad 的資料夾、裡面有腳本 → 回傳腳本檔名（最多 5 個）"""
    if not RM_RECURSIVE.search(cmd) or "scratchpad" not in cmd.lower():
        return []
    expanded = cmd
    for var, val in SH_ASSIGN.findall(cmd):
        expanded = re.sub(r"\$\{?" + var + r"\b\}?", lambda _m, v=val: v, expanded)
    names = []
    for seg in re.split(r"&&|\|\||;|\n", expanded):
        if not RM_RECURSIVE.search(seg):
            continue
        for tok in re.findall(r"[\"']([^\"']+)[\"']|(\S+)", seg):
            p = (tok[0] or tok[1]).rstrip("/\\")
            if "scratchpad" not in p.lower() or not os.path.isdir(p):
                continue
            for root, _dirs, files in os.walk(p):
                names += [f for f in files if f.lower().endswith(SCRIPT_EXT)]
    return sorted(set(names))[:5]


# 指令裡自己設的變數（SP="C:/x"; python $SP/red.py）：同 guard_tool_input.py 的 SH_VAR
SH_VAR = re.compile(r"""(?:^|[\s;&|(])(?:export\s+)?\$?([A-Za-z_]\w*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s;&|"']+))""")


def expand_vars(cmd):
    out = cmd
    for name, a, b, c in SH_VAR.findall(cmd):
        val = a or b or c
        out = re.sub(r"\$(?:\{" + name + r"\}|env:" + name + r"\b|" + name + r"\b)", lambda _m, v=val: v.replace("\\", "/"), out)
    return out


def mutation_script(cmd, cwd):
    """指令執行的腳本同時有「替換檔案內容」「跑測試」「還原」→ 回傳腳本檔名。
    腳本路徑寫成指令裡自己設的變數（`$SP/red_check.py`）也要展開，不然看不到（L-020 同一個盲點，2026-12-10）。"""
    for tok in MUT_SCRIPT.findall(expand_vars(cmd)):
        path = os.path.expanduser(os.path.expandvars(tok.strip("\"'")))
        if not os.path.isabs(path):
            path = os.path.join(cwd or os.getcwd(), path)
        if os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(SKILL_DIR) + os.sep):
            continue  # 技能自己的腳本與測試（測試檔裡寫著範例對照組腳本）
        try:
            if os.path.getsize(path) > 300_000:
                continue
            src = open(path, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if TEST_RUNNER.search(src) and RESTORE.search(src) and REPLACE.search(src):
            return os.path.basename(path)
    return None


def _native(p, base):
    p = os.path.expanduser(p.strip().strip("\"'"))
    m = re.match(r"^/([a-zA-Z])(/.*)?$", p)
    if os.name == "nt" and m:
        p = m.group(1).upper() + ":" + (m.group(2) or "/")
    return p if os.path.isabs(p) else os.path.join(base, p)


def same_rule_hint(cmd, cwd):
    """git commit 指令 → 跑 same_rule_check（暫存區；同一段先 git add／commit -a 就看工作區），有找到回傳提醒字串。"""
    m = GIT_COMMIT.search(cmd)
    if not m or not cwd:
        return None
    repo = cwd
    for cm in CD_TO.finditer(cmd[:m.start()]):
        repo = _native(cm.group(1), repo)
    if m.group(1):
        repo = _native(m.group(1), repo)
    if not os.path.isdir(repo):
        return None
    worktree = bool(re.search(r"\bgit\b[^;&|\n]*\s(add|rm)\b", cmd[:m.start()])
                    or re.search(r"^[^;&|\n]*\s(-[b-zA-Z]*a[a-zA-Z]*|--all)\b", cmd[m.end():]))
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("agile_crew_same_rule", os.path.join(SKILL_DIR, "scripts", "same_rule_check.py"))
        sr = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sr)
        budget = float(os.environ.get("AGILE_CREW_SAME_RULE_SECONDS") or SAME_RULE_BUDGET)
        same, left, common = sr.check(repo, "worktree" if worktree else "staged", deadline=time.monotonic() + budget)
    except TimeoutError:
        return SAME_RULE_SLOW.format(sec=budget)
    except Exception:
        return None
    if not same and not left:
        return None
    return SAME_RULE_001.format(report=sr.report(same, left, common, limit=8))


def terminal_waits_input(cmd, cwd):
    """終端機指令本身或它執行的 .sh／.ps1 會停下來等使用者輸入。"""
    if CMD_WAITS.search(cmd):
        return True
    for tok in SCRIPT_TOKEN.findall(cmd):
        path = os.path.expanduser(tok.strip("\"'"))
        if not os.path.isabs(path):
            path = os.path.join(cwd or os.getcwd(), path)
        try:
            if os.path.getsize(path) > 300_000:
                continue
            if WAITS_INPUT.search(open(path, encoding="utf-8", errors="replace").read()):
                return True
        except Exception:
            continue
    return False


_PAYLOAD = {}        # main() 收到的 JSON（命中紀錄要用 transcript_path、session_id）
RETRO_LOG = re.compile(r"retro-log\.md$", re.I)
VERIFY_MAX = 5
VERIFY_HINT = ("這個工作階段碰到 {n} 列待驗證的技能改動（改版紀錄〔觸發〕對上了）。寫完回顧，順手到本地資料夾的 skill-changelog.md "
               "把這幾列的成效填掉：問題沒再發生或被擋下填「✅ 有效（日期：…）」，還是發生填「❌ 沒效（日期：…）」並換做法；"
               "這個工作階段判斷不出來的那一列先不填：")
RETRO_ROW = re.compile(r"(?m)^\|[ \t]*([^|\n]*?)[ \t]*\|[^\n]*\|[^\n]*\|")      # 表格的一列，第一格是日期
RETRO_DATE_HINT = ("回顧紀錄這一列第一格的日期寫成「{got}」。要寫完整的年-月-日（例：{today}）：少了年份或不存在的日期，"
                   "開工提醒的行動項、每週指標、每輪耗時都數不到這一列。現在就把第一格改成完整日期。")


def retro_date_hint(tin):
    """要寫進回顧紀錄的新列，第一格是「月-日」或不存在的日期就提醒。原本就在檔案裡的列、區間（趨勢表）不管。"""
    import datetime     # 只有寫回顧紀錄才走到這裡，不放檔頭（每次工具呼叫都會載入這支 hook）
    for ed in (tin.get("edits") or [tin]):
        old, new = ed.get("old_string") or "", ed.get("new_string") or ed.get("content") or ""
        for m in RETRO_ROW.finditer(new):
            cell = m.group(1)
            if m.group(0) in old:
                continue
            bad = bool(re.fullmatch(r"\d{1,2}[-/]\d{1,2}", cell))
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cell):
                try:
                    datetime.date.fromisoformat(cell)
                except ValueError:
                    bad = True
            if bad:
                return RETRO_DATE_HINT.format(got=cell, today=datetime.date.today().isoformat())
    return ""


LESSON_FILE = re.compile(r"(?:agile-crew|dev-team)/references/lessons-(?:workflow|tech)\.md$", re.I)
LESSON_FORMAT_316 = ("L-316：踩坑表分兩層，這次要寫進 {name} 的格式不對：{why}。\n"
                     "規則層一列四欄 `| 編號 | 規則 | 機制 | 再犯 |`（規則＝什麼情況、要做什麼，一句話；機制沒有就寫「—」）；"
                     "發生經過、反應、完整做法寫進同資料夾 lesson-details.md 檔尾的 `### L-xxx` 段。寫完跑 `lesson_id.py check`。")


def lesson_format_hint(tin):
    """要寫進規則層的新列格式不對就提醒。原本就在檔案裡的列不管。"""
    path = (tin.get("file_path") or "").replace("\\", "/")
    if not LESSON_FILE.search(path):
        return ""
    sys.path.insert(0, os.path.join(SKILL_DIR, "scripts"))
    import lessonlib
    for e in (tin.get("edits") or [tin]):
        old = set((e.get("old_string") or "").splitlines())
        for line in (e.get("new_string") or e.get("content") or "").splitlines():
            why = "" if line in old else lessonlib.row_problem(line)
            if why:
                return LESSON_FORMAT_316.format(name=path.rsplit("/", 1)[-1], why=why)
    return ""


def emit(event, text, log=True, log_text=None):
    out = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    if log:      # 每提醒一次記一筆命中（hooks/hitlog.py；只記規則編號與訊息常數名稱，不記訊息內容）
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import hitlog
            hitlog.record("hint", log_text or text, _PAYLOAD, globals())
        except Exception:
            pass


def verify_hint(data, session, state):
    """寫回顧紀錄的那一刻：列出這個工作階段碰到的待驗證技能改動（scripts/verify_changes.py），請 Claude 順手填成效。
    同一列在同一個工作階段只提一次。這則提醒本身不記命中（裡面引用的踩坑編號不是它的規則）。"""
    tp = data.get("transcript_path")
    if not tp or not os.path.exists(tp):
        return ""
    sys.path.insert(0, os.path.join(SKILL_DIR, "scripts"))
    import verify_changes as V
    done = state.get("verify_hinted", [])
    rows = [r for r in V.session_candidates(tp, session) if r["key"] not in done]
    if not rows:
        return ""
    state["verify_hinted"] = done + [r["key"] for r in rows]
    save_state(session, state)
    lines = [VERIFY_HINT.format(n=len(rows))]
    lines += [f"- {r['date'][5:]} {r['what']}｜{r['evidence']}" for r in rows[:VERIFY_MAX]]
    if len(rows) > VERIFY_MAX:
        lines.append(f"- …另有 {len(rows) - VERIFY_MAX} 列：跑 scripts/verify_changes.py --transcript <這個工作階段的紀錄檔>")
    return "\n".join(lines)


def state_path(session):
    return os.path.join(STATE_DIR, re.sub(r"[^\w-]", "_", session or "unknown") + ".json")


def load_state(session):
    try:
        with open(state_path(session), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(session, state):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(state_path(session), "w", encoding="utf-8") as f:
        json.dump(state, f)


def sql_written_tables(cmd, cwd):
    """指令執行的 .sql 檔會寫入哪些表（暫存表 tmp_* 與 SQL 關鍵字不算）。"""
    tables = []
    for m in SQL_FILE.finditer(cmd):
        path = os.path.expanduser(os.path.expandvars(m.group(1)))
        if not os.path.isabs(path):
            path = os.path.join(cwd or os.getcwd(), path)
        try:
            if os.path.getsize(path) > 20_000_000:
                continue
            src = open(path, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        for t in SQL_WRITE.findall(src):
            t = t.lower()
            if t.startswith(("tmp", "temp")) or t in ("set", "table", "from", "into", "ignore") or t in tables:
                continue
            tables.append(t)
    return tables


def script_needs_utf8(cmd, cwd):
    """執行的 .py 會印非 ASCII 字、卻沒處理輸出編碼（每一個 python 呼叫各自看有沒有 -X utf8）。"""
    for m in PY_FILE.finditer(cmd):
        if re.search(r"-X\s*utf8", m.group(1) or "", re.I):
            continue
        path = m.group(2).strip("\"'")
        path = re.sub(r"\$env:(\w+)", lambda v: os.environ.get(v.group(1), v.group(0)), path, flags=re.I)  # PowerShell
        path = os.path.expanduser(os.path.expandvars(path))  # $HOME、%TEMP%、~
        if not os.path.isabs(path):
            path = os.path.join(cwd or os.getcwd(), path)
        try:
            if os.path.getsize(path) > 300_000:
                continue
            src = open(path, encoding="utf-8").read()
        except Exception:
            continue
        if "reconfigure(" in src or "print(" not in src:
            continue
        if any(ord(ch) > 127 for ch in src):
            return os.path.basename(path)
    return None


def login_hint(url):
    """要開的網址在本地 login-hints.json 裡（例：要使用者登入的跳板），回傳事先要做的提醒。
    檔案格式：[{"match": "網址片段", "hint": "登入前要做的事"}]；公司網址只放本地，不放技能。"""
    local = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(os.path.expanduser("~"), ".claude", "agile-crew-local")
    try:
        with open(os.path.join(local, "login-hints.json"), encoding="utf-8") as f:
            rules = json.load(f)
    except Exception:
        return None
    for rule in rules:
        if rule.get("match") and rule["match"].lower() in (url or "").lower():
            return "提醒（本地規則）：要開的頁面需要使用者登入。" + rule.get("hint", "")
    return None


def local_command_hints(cmd, session):
    """本地 command-hints.json 的提醒：這台電腦／公司專屬、再犯過的指令坑，在下指令當下提醒（內容不放技能）。
    格式：[{"id": "代號", "match": "正規式", "unless": "正規式（選填）", "hint": "提醒文字"}]；
    指令符合 match、不符合 unless 才提醒，同一個工作階段每個 id 只提醒一次。"""
    local = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(os.path.expanduser("~"), ".claude", "agile-crew-local")
    try:
        with open(os.path.join(local, "command-hints.json"), encoding="utf-8") as f:
            rules = json.load(f)
    except Exception:
        return []
    out, state, changed = [], None, False
    for rule in rules if isinstance(rules, list) else []:
        try:
            if not re.search(rule["match"], cmd) or (rule.get("unless") and re.search(rule["unless"], cmd)):
                continue
        except (KeyError, TypeError, re.error):
            continue
        rid = str(rule.get("id") or rule["match"])
        if state is None:
            state = load_state(session)
        if rid in state.get("local_hinted", []):
            continue
        state["local_hinted"] = state.get("local_hinted", []) + [rid]
        changed = True
        out.append("提醒（本地規則）：" + rule.get("hint", ""))
    if changed:
        save_state(session, state)
    return out


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    event = data.get("hook_event_name", "")
    tool = data.get("tool_name", "")
    try:
        _PAYLOAD.update(data)   # 命中紀錄要用；出錯不能讓下面的提醒整個不跑
    except Exception:
        pass
    if event == "PreToolUse" and "Browser" in tool:  # 內建瀏覽器開網址（navigate／preview_start）
        hint = login_hint((data.get("tool_input") or {}).get("url"))
        if hint:
            emit(event, hint)
        return
    if tool == "mcp__terminal__run_in_terminal":
        tin = data.get("tool_input") or {}
        if event == "PostToolUse" and terminal_waits_input(tin.get("command") or "", tin.get("cwd") or data.get("cwd")):
            m = TAB_ID.search(json.dumps(data.get("tool_response"), ensure_ascii=False))
            emit(event, TERMINAL_188.format(tab=(m.group(1) or m.group(2)) if m else "剛開的分頁"))
        return
    # L-272：派子代理寫文件／簡報，簡報裡沒套文件寫手範本 → 提醒（每次派工都看，不記狀態）
    if event == "PreToolUse" and tool in ("Agent", "Task"):
        tin = data.get("tool_input") or {}
        prompt = tin.get("prompt") or ""
        hints = []
        if DOC_TASK.search(prompt) and not WRITER_OK.search(prompt):
            hints.append(WRITER_272)
        # L-282：沒指定模型的子代理會用跟主對話一樣的（最貴的）；每個工作階段提醒一次。fork 一定跟主對話同模型，不提醒
        if not tin.get("model") and tin.get("subagent_type") != "fork":
            session = data.get("session_id", "")
            state = load_state(session)
            if not state.get("model_hinted"):
                state["model_hinted"] = True
                save_state(session, state)
                hints.append(MODEL_282)
        if hints:
            emit(event, "\n".join(hints))
        return
    # L-244：碰到畫面檔一定要用 UI/UX；載入過 UI/UX 技能就不提醒，否則每個工作階段提醒一次
    if event == "PreToolUse" and tool in ("Skill", "Write", "Edit"):
        tin = data.get("tool_input") or {}
        session = data.get("session_id", "")
        state = load_state(session)
        if tool == "Skill":
            if re.search(r"ui-?ux|design", tin.get("skill") or "", re.I):
                state["uiux_loaded"] = True
                save_state(session, state)
        elif UI_FILE.search(tin.get("file_path") or "") and not state.get("uiux_loaded") and not state.get("uiux_hinted"):
            state["uiux_hinted"] = True
            save_state(session, state)
            emit(event, UIUX_244)
        elif written_script_hint(tin):
            emit(event, written_script_hint(tin))
        elif lesson_format_hint(tin):
            emit(event, lesson_format_hint(tin))
        elif RETRO_LOG.search(tin.get("file_path") or ""):
            # 改得比驗得快：寫回顧的當下把「這個工作階段碰到的待驗證改動」列出來，不靠開工時記得
            # 日期少了年份的列，行動項與指標都數不到：寫的當下就提醒（命中只記日期那一則，待驗證清單裡的編號不是它的規則）
            day = retro_date_hint(tin)
            hint = verify_hint(data, session, state)
            if day or hint:
                emit(event, "\n\n".join(t for t in (day, hint) if t), log=bool(day), log_text=day)
        return
    if tool not in ("Bash", "PowerShell"):
        return
    cmd = (data.get("tool_input") or {}).get("command") or ""
    session = data.get("session_id", "")

    if event == "PreToolUse":
        hints = []
        name = script_needs_utf8(cmd, data.get("cwd"))
        if name:
            hints.append(f"提醒：{name} 會印中文等非 ASCII 字，但沒有設定 UTF-8 輸出，Windows 上可能 UnicodeEncodeError。" + FIX_036)
        if tool == "Bash" and SIMPLE_CMD.search(cmd):
            hang = load_state(session).get("bash_timeout_at", 0)
            if hang and time.time() - hang < HANG_WINDOW:
                hints.append("提醒：這個工作階段的 Bash 不久前逾時過。" + HANG_055)
        if tool == "Bash" and piped_exit_code(cmd):
            st = load_state(session)
            if not st.get("pipe_exit_hinted"):
                st["pipe_exit_hinted"] = True
                save_state(session, st)
                hints.append(PIPE_019)
        if tool == "Bash":
            crlf = crlf_sed_targets(cmd, data.get("cwd"))
            if crlf:
                hints.append(CRLF_070.format(files="、".join(crlf)))
        if pushes_heads_only(cmd, data.get("cwd")):
            hints.append(MIGRATE_105)
        if GIT_PUSH.search(cmd):
            st = load_state(session)
            if not st.get("push_qa_hinted"):
                st["push_qa_hinted"] = True
                save_state(session, st)
                hints.append(PUSH_QA_028)
        if DEPLOY_GO.search(cmd):
            st = load_state(session)
            if not st.get("deploy_qa_hinted"):
                st["deploy_qa_hinted"] = True
                save_state(session, st)
                hints.append(DEPLOY_QA_028)
        if remote_restart_unchecked(cmd, data.get("cwd")):
            hints.append(RESTART_156)
        if db_ready_by_socket(cmd, data.get("cwd")):
            hints.append(DB_READY_072)
        jdk = jdk_unpinned(cmd, data.get("cwd"))
        if jdk:
            state = load_state(session)
            if jdk[0] not in state.get("jdk_hinted", []):
                state["jdk_hinted"] = state.get("jdk_hinted", []) + [jdk[0]]
                save_state(session, state)
                hints.append(JDK_122.format(pom=os.path.basename(os.path.dirname(jdk[0])) + "/pom.xml", v=jdk[1]))
        same_rule = same_rule_hint(cmd, data.get("cwd"))
        if same_rule:
            hints.append(same_rule)
        kept = scratch_scripts_removed(cmd)
        if kept:
            hints.append(SCRATCH_174.format(names="、".join(kept)))
        # L-234：對照組腳本，同一個工作階段每支腳本只提醒一次
        mut = mutation_script(cmd, data.get("cwd"))
        if mut:
            state = load_state(session)
            if mut not in state.get("mutation_hinted", []):
                hints.append(MUTATION_234.format(name=mut))
                state["mutation_hinted"] = state.get("mutation_hinted", []) + [mut]
                save_state(session, state)
        # L-159：跑 find_table_readers 的表記為已查；跑會寫表的 .sql、而那些表這個工作階段還沒查過也還沒提醒過 → 提醒一次
        if "find_table_readers" in cmd or (SQL_FILE.search(cmd) and EXEC_SQL.search(cmd)):
            state = load_state(session)
            changed = False
            if "find_table_readers" in cmd:
                after = cmd.split("find_table_readers", 1)[1]
                state["readers_checked"] = sorted(set(state.get("readers_checked", [])) | {w.lower() for w in re.findall(r"\b[A-Za-z_]\w{2,}\b", after)})
                changed = True
            else:
                tables = sql_written_tables(cmd, data.get("cwd"))
                seen = set(state.get("readers_checked", [])) | set(state.get("readers_hinted", []))
                new = [t for t in tables if t not in seen]
                if new:
                    hints.append(READERS_159.format(tables=" ".join(new)))
                    state["readers_hinted"] = sorted(set(state.get("readers_hinted", [])) | set(new))
                    changed = True
            if changed:
                save_state(session, state)
        hints += local_command_hints(cmd, session)
        if hints:
            emit(event, "\n".join(hints))
        return

    if event in ("PostToolUse", "PostToolUseFailure"):
        blob = json.dumps({k: v for k, v in data.items() if k not in ("tool_input", "transcript_path")}, ensure_ascii=False)
        hints = []
        # 只在這個指令有跑 Python 時才算（避免只是讀到含這串字的檔案就誤報）
        if ENCODE_ERR.search(blob) and RUNS_PY.search(cmd):
            hints.append(FIX_036)
        # 逾時只看工具本身的錯誤欄位：指令輸出裡剛好有這串字（例：grep 踩坑表）不算（2026-11-04 誤報兩次）
        if tool == "Bash" and "Command timed out after" in str(data.get("error") or ""):
            state = load_state(session)
            state["bash_timeout_at"] = time.time()
            state["bash_timeouts"] = state.get("bash_timeouts", 0) + 1
            save_state(session, state)
            hints.append(HANG_055)
        resp = data.get("tool_response")
        out = str(resp.get("stdout") or "") if isinstance(resp, dict) else str(resp or "")
        if log_zero_count(cmd, out[:20000]):
            state = load_state(session)
            if not state.get("log_zero_hinted"):
                state["log_zero_hinted"] = True
                save_state(session, state)
                hints.append(ZERO_062)
        if hints:
            emit(event, "\n".join(hints))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
