# 踩過的坑：技術環境（規則層，依 `lessons.md` 的關鍵字索引只讀相關段落）

本機電腦（Windows＋Git Bash／PowerShell 環境）、工具、資料庫、框架、外部服務的坑。開工時看這次會碰到哪些技術，只讀那幾段。
一條一句：什麼情況、要做什麼。發生經過與完整步驟依編號查：`python -X utf8 -I scripts/lesson_id.py show L-xxx`。
新增、再犯 +1 怎麼寫：見 `lessons.md`〈新增一條、再犯 +1〉；沒有適合的段落就新增一段並更新 `lessons.md` 的索引。

## T1a Windows 本機：指令與引號

PowerShell、Bash 怎麼下指令：引號、參數、路徑、變數、逾時卡住

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-348 | 會改檔的腳本，「寫檔」和「執行」分兩步，寫成功才執行，不要放在同一則平行送（寫檔失敗時會跑到同名的舊腳本）；暫存區的腳本用這次工作的字首取名，不用 fix1 這種會撞名的；用完當下刪掉 | — | 0 |
| L-258 | 在 PowerShell 把路徑傳給 python、git 這類外部程式時，`~` 不會展開（會被當成目前資料夾底下的 `~`）：一律寫 `"$HOME/.claude/..."`；只有 Git Bash 才能用 `~`。說明文件裡的 `~/...` 指令照抄到 PowerShell 前要先改 | — | 0 |
| L-202 | 從 PowerShell（5.1）呼叫外部程式、參數有帶點的值（IP、版本號）時：①跟選項分開寫（`-h 127.0.0.1`），或用長選項加等號並整個加引號（`'--host=127.0.0.1'`）②要重複跑的寫成 Python，用 `subprocess` 傳清單參數③外部程式突然印出用法說明，先懷疑參數被 shell 改過 | — | 0 |
| L-042 | 含路徑、引號或超過 10 行的腳本，用 Write 寫成 `.py` 再 `python -I` 執行，不用 heredoc，路徑用 `os.sep` 組；搜尋用 Grep；SQL、多步驟、帶引號的先寫成檔；批次改檔工具先 `--dry-run`（還有清單含控制字元就拒絕，看細節） | 擋：guard_tool_input.py（`python -c` 含引號、heredoc 餵 python）；測試：test_guard_tool_input.py | 7 |
| L-100 | PowerShell 一行裡有字串處理或迴圈（`-replace`、`-f`、`foreach`）會被防毒（AMSI）擋：直接寫 `.py` 用 `python -X utf8 -I` 執行；被擋不要硬試同一段，拆成簡單指令或改 Python | — | 1 |
| L-162 | Git Bash 執行 Windows 程式時，斜線開頭的非檔案參數（網址路徑、設定值）會被改寫：改用 PowerShell，或指令前加 `MSYS_NO_PATHCONV=1`；產生設定檔的腳本要檢查（以 `/` 開頭、不含 `:`）；產生後先看差異再上傳 | 擋：guard_tool_input.py（規則 14，Bash 裡 docker 的 `-e`／`--env`／`--build-arg` 名稱=/值、或 `APP_BASE_PATH=/值` 這類子路徑環境變數，沒加 `MSYS_NO_PATHCONV=1`）；腳本：scripts/remote_run.py 參數裡有被改寫的 Git 安裝路徑就在連線前停下 | 3 |

## T1b Windows 本機：改檔與編碼

BOM、CRLF、中文輸出、空白被吃、用程式改檔

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-113 | 要改 JSON／YAML 這類可能有重複鍵名的結構化檔時：①先備份②用程式讀成物件、指定完整路徑只改那一層，再 dump 回去，不要用 sed 範圍位址（同名鍵會全部被改）③改完先各自格式化再 `diff`，確認只動了預期的地方 | — | 0 |
| L-032 | 用編輯工具改原始碼時，空白容易被吃掉：①每次改完跑 `git diff -U0`，刪除的行只能是預期那幾行，新增的行逐行看空白②Edit 的 old_string／new_string 不要以空白結尾，要改的字串後面多帶幾個字元③修空白用 Python bytes（注意 CRLF）④不進 git 的檔改完用 `grep`／`cat -A` 看實際內容 | 擋：guard_tool_input.py（Edit 字串以空格或 Tab 結尾就擋）；測試：test_guard_tool_input.py | 2 |
| L-036 | 本機 Python 腳本（含 `-c`）要印或讀中文時，第一行寫 `import sys; sys.stdout.reconfigure(encoding="utf-8")`，不靠環境變數（`-I` 會忽略它），或乾脆不印中文；當掉後用 `python -X utf8 -I` | 提醒：tool_hints.py | 5 |
| L-052 | PowerShell 5.1 不用 `Set-Content`／`Out-File -Encoding utf8` 寫檔、不 pipe 文字給外部程式（會加 BOM；`.ps1` 非接不可就先把 `[Console]::InputEncoding` 設成無 BOM）：原始碼用 Edit 或 Python bytes；commit 訊息先 Write 成檔再 `git commit -F <檔>`，不用 `-F -`；看測試結果先確認報告檔是這次跑的 | 擋：guard_tool_input.py（原始碼用 PowerShell 寫檔、同一行 utf8 寫檔加 `git commit -F`、`git commit -F -`）；提醒：tool_hints.py（.ps1 把變數接給外部程式沒設編碼）；測試：test_guard_tool_input.py | 4 |
| L-070 | 用 Python 改 CRLF 檔：以 bytes 改，先印 `data.count(b"\r\n")` 決定換行，取代前 `assert data.count(old) == 1`；不用 `sed -i`。repo 裡存的就是 CRLF 又開 autocrlf 時，從 `git show HEAD:<檔>` 取原檔改好寫回，`git diff --stat` 只剩預期行數；比兩版比 blob id。compose 等遠端檔的行尾看細節 | 擋：guard_tool_input.py（crlf_targets，Windows Bash 的 `sed -i` 對 CRLF 檔）；提醒：tool_hints.py（crlf_sed_targets）；腳本：restart_precheck.sh（第 3b 項報 compose 檔行尾） | 5 |
| L-294 | 改既有檔（尤其 CRLF）用 bytes 讀寫，新內容照原換行接；內容先組成變數、寫 `<檔>.tmp`、檢查長度後 `os.replace`，不要 `open(p, "wb").write(<運算式>)`；用 `b.count(b"\r\n")` 數換行，不用 `grep -c $'\r$'` | — | 0 |
| L-338 | 用 Python 腳本把程式碼寫進別的檔時，內容有反斜線（`\n`、regex）一律用 `r"""…"""`；寫完把那一行讀回來看，再跑一個會用到它的測試。跳脫被吃掉時語法還是對的，編譯和 lint 都不會報 | — | 0 |
| L-319 | 測試要比對樣板、原始檔裡跨行的文字時，先把 `\r\n` 統一成 `\n` 再比；交付前在乾淨 clone 跑一次全套測試，不只在工作區跑 | — | 0 |

## T1c Windows 本機：Git

commit、push、worktree、別人正在用的 repo、搬 repo

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-169 | 寫會解析 git 輸出的程式（例如推送前掃 `git diff --cached`）時：一律用 `git -c core.quotepath=false`（否則中文路徑被轉成跳脫碼加引號），路徑去引號再比對；自我測試放一個「中文路徑檔案 staged」的對照組 | — | 0 |
| L-041 | 只讀檢查別人可能正在用的 repo 時：①用 `git --no-optional-locks`（一般 `git status` 會更新 index、建 `index.lock`）②Bash 用完整路徑，不在指令開頭 `cd`③動手前先用 session 清單與 `docker ps` 看哪些資料夾有人在用 | — | 0 |
| L-054 | 要把改動拆成多個 commit 時：①先 `git status` 看已暫存清單（先前 `git rm` 的刪除會被一起帶進第一個 commit）②每個 commit 都在臨時 worktree（`git worktree add --detach`）單獨編譯＋跑測試，過了才算數③還沒推送的就重做 commit | — | 0 |
| L-087 | 開工（尤其是桌面版從 master 分出的 worktree）先對照專案文件記載的開發分支：`git rev-list --count HEAD..<開發分支>` 不是 0 就不對；worktree 自己沒有 commit、工作目錄乾淨時，`git reset --hard <開發分支>` 再做；交付報告寫明基於哪個分支 | — | 0 |
| L-098 | git 推送：用 Git for Windows 的 git（不用 WSL），加 `GIT_TERMINAL_PROMPT=0`，逾時至少 3 分鐘；`Failed to connect`＝網路／VPN，`Authentication failed` 才請使用者在 Git 視窗重登，不叫去瀏覽器。GitLab 開合併請求用 push option `merge_request.create`、`.target=`、`.title=`（完整指令、分支已推過的做法看細節） | — | 0 |
| L-105 | 舊 Git 主機掛了要轉新主機：先盤點每個 clone（分支、標籤、lfs、未 commit 改動；未 commit 的不順手 commit，先問）；推 `refs/remotes/origin/<分支>:refs/heads/<分支>`，master 先、加 `--tags`；`ls-remote` 比對 SHA 全一致才改 origin；先轉一個試；（還有 `http.postBuffer`，看細節） | 提醒：tool_hints.py（MIGRATE_105） | 1 |
| L-327 | 第一次推送到新的 GitLab 專案可能自動跑流水線（Auto DevOps）：不想跑就加 `-o ci.skip`；比對兩邊參照的工具要排除 `refs/pipelines/*`（它指到同一個 commit，會讓工具認錯分支） | — | 0 |

## T1d Windows 本機：工具與背景工作

Java／Maven／pip 在本機的毛病、背景程式、排程、找檔

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-256 | 要排程的腳本交付前，在排程器實跑一次（預設低優先權會慢很多）：`New-ScheduledTaskSettingsSet -Priority 5`、時限給 10 倍以上、加 `-StartWhenAvailable`；`pythonw.exe` 下 `sys.stdout` 是 None。（還有 JSONL 位元組讀、改快前後 diff，看細節） | — | 0 |
| L-257 | 本機 `pip` 壞掉要用純 Python 函式庫時，不修 pip，改放 `vendor/`：下載前先問使用者；用 PyPI JSON API 查版本與 sha256，挑發布超過一個月的、驗雜湊；Grep 有無 `socket`／`urllib`／`subprocess`／`exec(`；連 LICENSE 放入，腳本 `sys.path.insert` | — | 0 |
| L-176 | Windows 背景執行程式用 `CREATE_NO_WINDOW`（0x08000000），不用 `DETACHED_PROCESS`；背景裡呼叫的每個主控台程式也加 `creationflags=CREATE_NO_WINDOW`；驗證查有無新開 `WindowsTerminal.exe`／`OpenConsole.exe`，舊旗標要能重現才算對照組 | — | 0 |
| L-148 | 停自己起的背景工作：用工具的停止功能（TaskStop、背景工作 ID），不依名稱或 PID 清單砍；真要 `taskkill`，先用 `Get-CimInstance Win32_Process` 確認命令列是自己的腳本；背景 Python 加 `-u` | — | 0 |
| L-037 | 要在放大量備份、截圖、node_modules 的大工作資料夾找檔時，不要對整個資料夾跑 Glob／`find`（會逾時）：用明確路徑，或 PowerShell `Get-ChildItem -Depth` 限制層數並排除 node_modules／.git／.next | — | 0 |
| L-055 | 本機長時間服務用 PowerShell `Start-Process` 或工具背景執行，不從 Bash 子殼開；Bash 一次逾時就整段改用 PowerShell／Read／Grep、不重試，並清掉殘留的 bash 程序；跑過 mvn 後讀檔用 Read／Grep | 提醒：tool_hints.py（Bash 逾時就提醒，30 分鐘內再用 Bash 跑簡單指令會再提醒） | 2 |
| L-073 | 給 `javac`／`java`／`javap`／Maven 的檔案若在中文路徑：先複製到英文路徑（`%TEMP%`）；比對腳本遇工具輸出為空或結束碼非 0 就中止；加對照組（舊 vs 新必須不同）；（還有 `javap` 正規化，看細節） | 擋：guard_tool_input.py（規則 12，Write 的腳本呼叫 javap／javac 卻沒複製到暫存路徑；規則 18 jdk-arg，javac／java／javap 參數有非 ASCII 字） | 3 |
| L-106 | Java／Maven 打包卡住：先 `jstack <pid>` 看卡哪；卡在 `NetworkInterface`／`SeedGenerator` 時，用 `-Djava.security.properties=<檔>` 把 `security.provider.1=SunMSCAPI` 排第一，並用小程式確認 1 秒內回來（指令看細節） | — | 0 |
| L-020 | 本機啟動測試服務：先看啟動日誌確認連哪個資料庫、背景工作開關；Windows 用 PowerShell 啟動（`bash` 會跑到 WSL）；Python `subprocess` 叫 bash 寫 Git Bash 完整路徑；確定在 Linux 跑就加註解 `# bare-bash: ok <理由>` | 擋：guard_tool_input.py（規則 20，只在 Windows：PowerShell 直接下 `bash`、要執行的 .py 用 subprocess 叫裸的 `"bash"`） | 2 |

## T1e Claude Code 的 hook 與工作階段紀錄

寫 hook、讀工作階段紀錄、第三方 hook 工具

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-172 | 把 Claude 記憶資料夾對回工作資料夾時，不要用資料夾名反推：讀頂層 `*.jsonl` 的 `cwd`（只讀檔頭 256KB），換算後等於資料夾名才收，收齊所有不同 cwd（多個標「共用」）；沒有 jsonl 才比對現有資料夾並標「推測」；記憶內文寫明專案 | — | 0 |
| L-099 | 裝第三方 hook 工具或 Windows 跑 npm／Electron：裝完實際送測試事件驗證；先量單次時間，超過 0.2 秒不准掛 PreToolUse／PostToolUse（async 也不行），只掛 SessionStart／SessionEnd／Stop／SubagentStart；（還有 npm 斷線重裝、winCodeSign 解壓、GUI 用 `explorer.exe`，看細節） | — | 0 |
| L-154 | 寫讀工作階段紀錄（jsonl）的 hook：用 `hooks/transcript.py` 讀；兩支以上 Stop hook 合成 `hooks/stop_gate.py`；測試資料照真實紀錄抄順序格式；路徑比對前過 `norm()`；測試失敗回非 0、故意改壞確認會紅；（還有分類關鍵字抽樣核對，看細節） | 腳本：hooks/transcript.py；腳本：hooks/stop_gate.py | 0 |
| L-261 | 寫碰路徑的 hook 與測試（跨 Windows／macOS）：平台常數集中一處（`IS_WIN`、`SEP`）、macOS 比對也轉小寫；他台文件的路徑只認名稱；測試用 `os.path.join`、環境變數模擬平台；（還有 patch 傳遞、Grep 呼叫端改共用 `record_gate.not_project_path`，看細節） | — | 0 |
| L-304 | 會被多個程序附加寫入的檔（hook 的命中紀錄、耗時紀錄）：①寫入前拿鎖（建鎖檔、已存在就建不起來；用完刪；超過 10 秒當殘留清掉；等不到就不鎖照寫，不能卡住 hook）②讀的一端略過壞行③鎖檔放系統暫存資料夾，不放會同步或進版控的資料夾④測試用多個程序、長短不一的行實際並行寫，行數與完整的行數都要數 | 腳本：hooks/hitlog.py（`locked`，共用做法） | 0 |

## T2a 部署：連線與遠端操作

ssh／scp、VPN、公鑰、網頁版遠端桌面、請使用者輸入密碼

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-249 | 要使用者自己跑、需要輸入密碼的腳本，指令裡有中文路徑時（沒有「執行」按鈕、`run_in_terminal` 只收 ASCII）：在 ASCII 路徑（例：scratchpad）放一支只轉呼叫的 `.sh`，用 `run_in_terminal` 開分頁啟動，使用者在分頁裡輸入密碼；跑完用 `read_terminal` 直接讀結果，不請使用者轉述 | — | 0 |
| L-322 | 請使用者自己輸入帳密：①先講這是什麼、給誰用、是既有的還是現在要訂一組新的 ②不用保密的先填好，只留密碼 ③打的時候看不到字，就回報收到幾個字，打錯自動重來 ④使用者說「好了」仍先看畫面或機器紀錄，確認成功才做下一步 | — | 0 |
| L-014 | 碰正式機下遠端指令：Write 寫 LF 的 `.sh`（要用管線、雙引號、regex 就寫在這支檔裡）、`scp.exe` 上傳、`ssh.exe 別名 'bash /tmp/x.sh; rm -f /tmp/x.sh'`，單引號裡不再放雙引號與管線；不用 PowerShell 管線或 `bash -s < 腳本` 餵 ssh；出事先確認副作用（`chage -l`）並告訴使用者 | 擋：guard_tool_input.py（PowerShell 的 ssh 字串含雙引號或管線、把腳本 pipe 或用 `<` 餵給 ssh） | 2 |
| L-216 | 在網頁版遠端桌面點畫面前：①先用 JS 查側邊選單是否開著（開著就關、確認關了再點），不要用快捷鍵「切換」盲送②點終端機改用選單關閉後重新截圖取座標③使用者說「同意／傳好了」時，先看上傳清單的進度與機器上的檔案大小，傳完才動手 | — | 0 |
| L-120 | 用瀏覽器面板操作遠端桌面終端機（canvas）：先在本機用小腳本把指令轉成按鍵序列，用 `key` 分段送：每字元一個 token、空白寫 `space`、符號送字元本身，每次 ≤ 90 個，最後一段才帶 `Return`，送出前 zoom 確認；grep 用英文關鍵字、加 `-a`；看到殘留編輯器畫面先別執行，先 `diff` 確認檔沒被動過 | — | 0 |
| L-033 | 對遠端傳大檔或跑長時間指令（VPN 不穩）：從第一個指令就用 `C:\Windows\System32\OpenSSH\scp.exe`／`ssh.exe`，不用 Git Bash 的；大檔用 `scripts/put_file_resume.py`；主機執行用 `scripts/remote_run.py`，不手寫 `ssh … nohup … &`；換版在主機 `setsid nohup`＋鎖＋自動回滾；逾時先唯讀查狀態再決定重試 | 擋：guard_tool_input.py（規則 7，Git Bash 的 ssh／scp；規則 13，同一行有 ssh＋`nohup`＋背景 `&`）；腳本：scripts/put_file_resume.py；腳本：scripts/remote_run.py | 2 |
| L-080 | 使用者給「IP＋port＋帳號」或要碰新遠端機器：先讀部署說明文件的新機器與連線總表，公鑰佈好前不自己 ssh 試；用 `scripts/pubkey_cmd.py <IP> <PORT> <帳號> [--bind <VPN 位址>]` 產生單行指令給使用者在本機 PowerShell 跑，不手寫 | 擋：guard_tool_input.py（規則 16，ssh／scp 連「帳號@IP」而 IP 不在 `~/.ssh/config`）；腳本：scripts/pubkey_cmd.py | 2 |
| L-196 | 新機器佈公鑰：`pubkey_cmd.py` 的 `--bind` 要是本機目前位址，能不綁就不綁；說明寫「開頭是 `PS C:\...>` 才對」；DONE 後立刻 `BatchMode=yes` 驗證，被拒請使用者跑 `ls -ldZ ~ ~/.ssh ~/.ssh/authorized_keys`；（還有家目錄權限處理、密碼流程與演練，看細節） | 腳本：scripts/pubkey_cmd.py（檢查 `--bind` 是不是目前位址） | 0 |
| L-188 | 開了要人輸入的終端機分頁，馬上 `mcp__ccd_view__show_pane`（pane: terminal、tab_id）打到前面、附連結、照抄最後一行提示；上線後列「最近一次啟動之後」每行 ERROR，與「重啟前 7 天」同種錯誤比次數再判斷是否新錯誤 | 提醒：tool_hints.py（run_in_terminal 的指令或 .sh／.ps1 有 read -s／read -p／Read-Host／ssh／sudo 就提醒，含分頁 id）；清單：edge-case-checklist.md §9 | 1 |

## T2b 部署：換版與重啟

打包、上線腳本、回退、重建容器、環境變數、上線後驗收、清理

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-313 | 換版前後的唯讀檢查：①要拿掉的舊 API 換版前不打，先讀程式確定沒有對外寫入；換版後才打（應 404）②比對新 image 裡的檔要排除主機掛載的路徑，並先拿舊 image 做對照組 ③log 沒權限讀時 grep 會靜默算 0：進容器讀，用舊容器的關機訊息確認讀得到，才算「0 行錯誤」 | — | 0 |
| L-224 | 在 Windows 打包並建映像檔時：①用 PowerShell `.\mvnw.cmd`（Git Bash 的 `./mvnw` 會找不到 MavenWrapperMain）②打包和 `docker build` 用 `&&` 或 `if ($LASTEXITCODE -eq 0)` 串，失敗就停，不要用 `;` 接③驗收前看 jar 的時間，確認不是舊的 | — | 0 |
| L-146 | 腳本開了 `pipefail` 就不要接 `grep -q`、`head` 這種提前結束的指令（上游收到 SIGPIPE 會被判失敗）：先整份讀完存成變數或檔案（例：用 `grep -o` 取出存進變數），再對變數比對。每道防呆上正式站前，拿真實輸出和故意不成立的對照組各測一次 | — | 0 |
| L-298 | 寫上線腳本的驗證：重啟後 log 只取最後一次啟動標記後再找錯誤（Tomcat 是 `Starting Servlet Engine`），`--since` 時間帶 `Z`；檔名清單直接當參數給指令，不組成字串過 shell；先拿現網站跑一遍驗證條件當基準；log 比對抓 ASCII 部分 | — | 1 |
| L-330 | 上線、回退腳本的「失敗自動放回」：開頭用 `set -Eeuo pipefail`（少了 `-E`，函式裡的指令失敗不會觸發 `trap … ERR`）；同時攔 `INT TERM HUP`（Ctrl+C、斷線），放回過程先忽略這些訊號，資料開始轉換後全部解除；回退腳本要能重跑，備份不在就停。演練逐步各失敗一次，含停站後第一步、斷線、回退到一半 | 清單：`edge-case-checklist.md` §9 | 1 |
| L-295 | 用 compose 環境變數給 Spring 設定，名稱一律大寫底線（`.`、`-` 換 `_`，帶點或橫線的名稱會被 `sh -c` 丟掉）；驗證用 `docker exec <容器> sh -c 'grep -l <關鍵字> /proc/[0-9]*/environ'` 看 Java 程序，不只看 `docker inspect` | — | 0 |
| L-328 | 換密碼／金鑰：①先列出這個值在哪些方向用（誰加密、誰解密、哪些站共用），一邊換不了就拆成兩把；測試用「舊程式產生的權杖」確認該通的還通 ②腳本產生新密碼先存檔再生效；重跑時看到上次的檔就停，不覆蓋；回退逐份試 ③演練要有「改到一半失敗 → 重跑 → 回退」 | — | 0 |
| L-336 | 遠端重啟常駐程式：不用 `ssh -t 主機 重啟腳本`（腳本一結束連線就關，剛啟動的程式會收到斷線訊號一起結束，畫面照樣寫 started）。要輸入 sudo 密碼時用 `ssh -t 主機 'sudo -v && nohup 腳本'`；跑完從另一條連線確認程序還在、網址有回應才算重啟好。演練時重啟也要真的起一個程式再斷線 | — | 0 |
| L-287 | 寫部署、回退腳本：重要步驟不用 `&&` 串（中途失敗 `set -e` 不會停），一行一個指令，要串就加 `\|\| exit 1`；curl 加 `--max-time`；用假的 docker／curl 實跑失敗路徑。測腳本的某一段時另開 `bash -eu 段落` 跑，不寫成 `( set -e; … ) \|\| echo 中斷`（`set -e` 會失效），附「故意讓一行失敗必須顯示中斷」的對照組 | — | 1 |
| L-247 | 正式機跑遠端腳本、連資料庫時：①帶密碼的遠端腳本，密碼走 stdin（不寫檔、不進指令列）；真要暫存用 `mktemp`＋`chmod 700`＋`trap` 刪除；收工前 `ls /tmp` 確認沒留下自己的檔②連資料庫先不帶 `-h` 用 socket，失敗再改用 `@@bind_address`③資安檢測時順便盤點跳板機與各機的暫存檔、家目錄匯出檔 | — | 0 |
| L-251 | 同一案子要上正式站的多項變更：除了外網可直接利用的漏洞要先止血，其餘同批修改全部做完、驗收完再合成一次上線；檢查與上線放同一支、同一次執行（檢查不過自動停、過了按一次 Enter），密碼只問一次；唯讀稽核合成一支。用 ASCII 路徑轉呼叫＋`run_in_terminal` 啟動、`read_terminal` 自己讀結果（見 L-249） | — | 0 |
| L-248 | 寫正式環境的驗證清單（尤其想先在舊程式上跑當對照組）時：①逐項標「在舊程式上會不會寫資料、寄信、登入」；有副作用的只准在新程式確定生效後才打，不跟真實使用者有任何互動（含寄信）②清單第一行先用無副作用的網址確認新程式在跑，不是就整份不跑③對照組改在本機或測試環境做 | — | 0 |
| L-213 | 背景打包中途停掉重打：先確認子程序都結束（`Get-CimInstance Win32_Process`）；每輪新 log 檔名、結尾印 `exit $?`；打完核對 tar 的 `manifest.json` Config 編號＝image Id、image 是這次 commit、md5；目標機 Id 不同以 md5 為準 | 清單：edge-case-checklist.md §9 | 0 |
| L-206 | 寫逐檔換版／回退腳本：還原設定檔用 `cat 備份 > 原檔`，不用 `cp -p`／`mv`；以 `[ -s 檔 ]` 判斷備份有內容，每步失敗就 `exit 1`；換完比 sha256 才重啟；回退最後判斷成功；驗證用「舊版會失敗、新版會成功」的請求，換版前先對舊版打一次。（還有模擬測試的情境，看細節） | — | 0 |
| L-156 | 部署後清理伺服器、列刪除候選前：①先搜專案紀錄與交接文件的「保留、不要刪、唯一」②這類項目在問使用者時單獨列、附原因，不跟一般暫存檔混成一類③資料庫先整庫匯出並 `gzip -t` 驗過再 DROP | 清單：edge-case-checklist.md §9 | 0 |
| L-157 | 列檔名給刪除指令用時，不要用 `ls -l` 接 awk 取欄位（檔名有空白會被截斷）：用 `ls -lA` 或 `find -maxdepth 1 -printf '%f\n'`；刪完再列一次確認 | — | 0 |
| L-155 | 打包 image 時：①打包腳本第一步先 `docker info`，daemon 沒起來就先啟動 Docker Desktop、等到 `docker info` 有版本號才開始編譯②兩個以上 image 的 build＋save 一開始就放背景跑，用 Monitor 等 `BUILD_DONE`，不要前景等 | — | 0 |
| L-147 | 要改排程（或任何「每天跑一次」的工作）前：①先列出所有部署這個應用的機器（網頁機、排程機、備援機）②逐台看部署檔裡的排程字串（用 `strings <class>` 再 grep，指令看細節）、md5／日期、執行紀錄最近幾次開始／結束時間與耗時③跟使用者說明「哪一台在真正做事」再改④部署檔跟版控對不上的，記進專案說明文件 | — | 0 |
| L-129 | 改版先放「測試路徑」：先列正式頁實際讀的檔（grep 線上模板，不看 repo）；靜態檔放新子資料夾、只覆蓋測試頁模板；上機前抓線上模板跟 repo 比，有差異先改 repo；部署後驗測試頁新版、正式頁仍舊版；遠端腳本分「放檔」「驗證」兩支 | — | 0 |
| L-121 | 在正式機設 SMTP 密碼：AI 不讀出、不輸入密碼，比對只用長度＋sha256 前 8 碼；使用者用 `read -rs` 寫進權限 600 的 `.env`，compose 用 `${VAR:-}`；上線前用 `curl --ssl-reqd --url smtp://<主機>:587` 只登入測試（`235` 通、`535` 失效） | — | 0 |
| L-018 | 要設計部署前，先讀組織的部署總表，把組織慣例當成需求，不要自己假設：例如經過反向代理的子路徑要保留前綴、遠端桌面跳板上的帳號沒有 sudo、專案要放組織指定的目錄 | — | 0 |
| L-092 | 寫正式機升級腳本時：①升級後的檢查碰到剛重建的服務，先等就緒（重試到不是 502／503，最多 60 秒）再判斷②中止後的補驗步驟照 `apply.sh` 最後那段手動查，寫進部署說明文件③新增的部署流程（例：第一次產生金鑰）單獨拿出來，在演練資料庫實跑「第一次／重跑／關掉後重跑／還原」，不能只做 `bash -n` | — | 0 |
| L-137 | 差異包換版前：除 git diff，跟上次差異包逐項比，內容變的要對得上這次 commit；用 `scripts/class_diff.py <舊> <新>`；打包指定專案 JDK（`JAVA_HOME=…`）；換外部類別時 `$1.class`、`$2.class` 一起換；新增內部類別要列「換／新增」清單；別分支有修正要加閘門 `grep -a`；（還有 ECJ 重編、javac 小版本假差異、判斷 commit 的雜湊計分，看細節） | 腳本：scripts/class_diff.py | 2 |
| L-138 | 寫換版腳本的「檢查不過自動回退」時：每個檢查網址先從程式路由（`@GetMapping`／路由表）對過，並寫明「未登入時期望回什麼」；新功能的檢查盡量用不需登入就能分辨新舊版的東西（例：靜態樣式檔裡的新字串、新端點回 200 而舊版回 404） | — | 0 |
| L-124 | 要讓系統多寫一種資料時，不要在既有 API 加「類型」參數（舊版會默默忽略不認得的參數，部署順序錯就寫進舊表）：一律另開新端點（舊版只回 404、不寫任何東西）；兩邊再各加防呆（舊端點拒收新類型的值、新端點只收白名單），並寫「只有舊類型的批次不會呼叫新端點」的測試，讓呼叫端先上線時舊功能照常可用 | — | 0 |
| L-161 | 重啟／重建容器前，在主機跑 `scripts/restart_precheck.sh <容器>`（名稱解析、外部連線、`docker diff` 手改檔、磁碟），有 ⚠ 先處理；手改要保留的設定改進 image、compose 或掛載；無 docker 的主機服務跑 `scripts/host_restart_precheck.sh` | 腳本：scripts/restart_precheck.sh；腳本：scripts/host_restart_precheck.sh；提醒：tool_hints.py（經 ssh 重啟／重建卻沒跑檢查） | 0 |
| L-185 | 用 compose 重建容器換版前，log 沒掛到主機的容器要先把 `logs/` 與 `docker logs` 存到主機（`docker cp <c>:/usr/local/tomcat/logs <備份>`、把 `docker logs <c>` 導出到檔案），否則存取紀錄隨舊容器刪除；長期做法是 compose 把 log 目錄掛到主機 | 腳本：restart_precheck.sh（第 3a 項，用 `docker diff` 找只寫在容器裡的 log 並給 `docker cp` 指令）；測試：scripts/test_restart_precheck.sh | 1 |
| L-264 | 上線後驗收：寫清楚「在後台按 X 核對」誰按、要不要登入；沒人能按就在正式容器用 `PropertiesLauncher` 跑只讀的 runner（指令看細節），跑完刪個資輸入檔；用舊版 image 當對照組；中文檔名改英文名；VPN 主機的 `scp`／`ssh` 包逾時＋重試，長指令 `setsid nohup` | — | 0 |
| L-290 | 要上線的 jar 一律 `clean package`（沒 clean 時 `target/classes` 會留著被刪的檔一起進 jar）；打完比一次：jar 裡被刪的路徑 0 筆、靜態檔數＝git 的檔數 | 提醒：本地 command-hints（package 沒 clean 時提醒） | 0 |
| L-324 | 複用上一站／上一版的部署腳本前，先把它當新腳本驗：①清單檔格式（md5 的 `*`／兩空白／`./` 前綴）先在目標主機用 dry 模式解析一次 ②grep 自己新設的變數，後面有沒有被原腳本蓋掉 ③寫死的基準 md5、版本、路徑先跟主機現況比 ④「要 404／要 200」這類斷言先看回應內容；證明「線上＝基準」先讀上次部署包的編譯器紀錄（`BUILD_INFO`、`Build-Jdk-Spec`、class 版本）再試各 JDK | 清單：`edge-case-checklist.md` §9 | 0 |

## T2c 部署：查線上狀況

log、DNS、IP、入侵檢查、從哪天開始壞

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-200 | 要做 IP 限制、登入來源稽核這類需求，開工前先查：①代理有沒有帶 `X-Forwarded-For`（看代理設定，或統計登入紀錄 IP 的種類數：只有 1～2 個就是代理位址）②代理能不能依網址擋 IP，能就優先在代理擋；要在程式擋，只信任代理位址送來的 `X-Forwarded-For`③確認要放行的路徑（App API、前台）不在被擋的網址底下 | — | 0 |
| L-191 | 查名稱解析用 `getent ahostsv4`；決定改主機 `/etc/hosts` 或 compose `extra_hosts` 前，在容器 `docker exec <c> getent ahostsv4 <名稱>` 實測：讀得到才改主機 hosts，否則改 `extra_hosts`；要加的 IP 先用 `curl --resolve` 實測 | — | 0 |
| L-192 | 查「某功能從哪天壞」時：①先統計該功能每天的執行次數與全部錯誤種類（不是只 grep 預期的那種錯誤），找出第一個失敗點與它的錯誤種類②開修法前確認「修好這個原因之後，下一個會出現的錯誤是什麼」，寫進驗證步驟③對方換憑證後 `curl` 正常、Java 失敗，是 Java 自帶憑證庫缺新根憑證 | — | 0 |
| L-164 | 在正式機查可疑檔、蒐證、掃描：確認可疑 jsp 只用檔案系統（`find`、`docker exec ls`），不發 HTTP（`curl -I` 也會執行）；蒐證前先 `df`，用串流傳回本機、不在正式機複製大檔；跨機腳本只用 POSIX 選項、`grep -E`，先小樣本試跑 | — | 0 |
| L-184 | 找惡意 jsp 看內容特徵不看位置：WEB-INF 以外全部 jsp grep `URLClassLoader`、`defineClass`、`javax.crypto`、`Cipher.getInstance`、`Runtime.getRuntime`、`unGzip`、`getReader()`，同大小、同雜湊的一起看，命中的逐支讀；防護放行資料夾前先掃過；舊 log 的 `grep` 加 `-a` | — | 0 |
| L-279 | 唯讀入侵檢查：登入結論寫「限互動式登入」（`last` 不記非互動 ssh，先拿一次已知的非互動登入對照），完整看 `auth.log`／`journalctl -u ssh` 的 `Accepted`；網站檔案對 `git ls-tree` 所有分支加 `git log --all --diff-filter=A` 比，拿掉 2 個檔當對照組；讀不到的紀錄列「看不到的部分」表 | — | 0 |
| L-190 | 查疑似連線問題：腳本每個解析／連線指令包 `timeout`（≤ 10 秒），分辨 `getent ahosts`、`curl --resolve`、`timeout 5 bash -c '</dev/tcp/<上游DNS>/53'`；找根因後掃 log 同種錯誤所有來源與起始日一併回報；重啟前先講能否修好、停多久、要不要重登 | — | 0 |

## T3 資料庫

PostgreSQL／Supabase、MariaDB、修資料 SQL、交易

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-289 | 資料庫（如 PostgreSQL）靠 id 先後排隊的寫入要擋同時送：用一句 SQL 把 `pg_advisory_xact_lock` 接在 `INSERT … RETURNING id` 前，自動提交、持鎖不含往返（完整 SQL 看細節）。測試要有「另一連線拿鎖時要等、流水號不動」這種一定重現的；多輪同時送只當輔助；記憶體版 DAO 測不到 | 清單：edge-case-checklist.md §4 | 0 |
| L-253 | 改程式「讀哪張表／哪個欄位」時，用 `scripts/find_table_readers.py` 列出舊來源的所有寫入處（後台表單、匯入、排程），逐一改成寫新來源或明講停用。交付報告要寫「舊欄位誰還在寫」 | 腳本：scripts/find_table_readers.py | 0 |
| L-209 | SQL 用 `UNION ALL` 串多段時，`LIMIT`／`ORDER BY` 寫在最後一段會套到整個結果；只要限制某一段，就把那一段包括號：`(select … limit 8)`。檢查結果筆數跟預期不同時，先懷疑檢查 SQL | — | 0 |
| L-210 | 寫修資料的 SQL（接回被切開的項目、去重複這類）時：①在演練裡連跑兩次，第二次要 0 變動；②加「套用前完整的項目套用後沒少」的檢查；③最後跑回退，跟套用前逐欄比，要 0 差異。規則設計成做過一次就沒東西可做：只接「後面確實是右半邊」的、收尾字元一次去乾淨（演練腳本範例看細節） | — | 0 |
| L-204 | 清正式表機敏欄位的 SQL：①先上新版程式再清，加防呆「最新一筆機敏欄位必須已是空的」；②不備份機敏欄（只記主鍵）；③欄位留著只清值；④筆數防呆照 L-076，NULL 也要擋；⑤清完 `OPTIMIZE TABLE`、查 `log_bin`；⑥連線讀設定檔、權限 600 暫存檔、跑完刪、不印密碼（還有 binlog 處理、特殊字元密碼，看細節） | — | 0 |
| L-198 | 新舊兩邊並行期間都會配號的東西（流水號、附件檔名），最後同步要資料列和檔案一起比：同一個檔名、兩邊內容雜湊不同就是撞號。已知會讓前台顯示錯內容的單點問題，排在換版之前或長批次的最前面處理，不要跟著批次順序。換檔前打開兩份比內容、全庫查引用，原檔改名留存，不刪 | — | 0 |
| L-189 | 兩個系統對帳找「漏開的帳號、漏處理」時：①先用不會被改的鍵（訂單號＋會員編號＋明細項次）判斷處理過沒，再比 email、電話這類可改的欄位；②鍵對得上但 email 不同的，另列「已處理但資料不一致，人工確認」，不要自動新建；③撈處理紀錄要同時用 email 和訂單號撈，只用 email 會漏舊紀錄 | 腳本：對帳試算腳本內建這一類（範例看細節） | 0 |
| L-030 | 外層交易裡寫附屬紀錄（PostgreSQL）時，附屬寫入一律用 savepoint（巢狀交易），免得出錯把主要結果一起回滾；並寫「故意觸發資料庫錯誤」的整合測試驗證（例：專門驗證附屬紀錄用 savepoint 的整合測試） | 測試：驗證附屬紀錄用 savepoint 的整合測試 | 1 |
| L-159 | 改共用資料表的意思（多存一種資料、加類別欄）或匯入新一年資料前：①用 `scripts/find_table_readers.py <工作區> <表>` 查所有 repo 誰在讀，並查另一個會顯示這份資料的頁面；②改不了的舊程式要讓新資料對它們看不見（例：新列日期放新欄位）；③正式站 SQL 加防呆「舊查法看到的列數，寫入前後一樣」 | 腳本：scripts/find_table_readers.py；提醒：hooks/tool_hints.py（執行會寫表的 .sql 而這張表本工作階段沒跑過 find_table_readers 時提醒）；清單：edge-case-checklist.md §3「匯入、修資料之前」 | 1 |
| L-053 | 搬移 SQL 的演練版（結尾 ROLLBACK）不能有會自動提交的語法（`ALTER TABLE`、`CREATE TABLE`、`DROP`、`TRUNCATE`）；暫存表用 `CREATE TEMPORARY TABLE ... AS SELECT`。產生 SQL 的程式內建檢查、出現就拒絕；演練後查各表筆數等於演練前才算成功 | 腳本：產生搬移 SQL 的腳本內建檢查（範例看細節） | 1 |
| L-072 | 等臨時 MariaDB 容器好了再載入 schema，用 TCP 判斷：`mariadb --protocol=TCP -h127.0.0.1 -uroot -e 'select 1'`（初始化的暫時伺服器不收 TCP）；10.3 以前沒有 `mariadb`，改 `mysql`。也可等 log 第二次 `ready for connections` | 提醒：hooks/tool_hints.py（執行前提醒） | 1 |
| L-075 | 對調兩欄（存反的 A_ID／B_ID）不要寫單表 `UPDATE t SET a = b, b = a`（MariaDB／MySQL 依序指定，兩欄會變同值）。先備份成另一張表，對調時 JOIN 備份表取值；WHERE 加「目前值＝備份值」讓腳本可重跑（範例看細節） | — | 0 |
| L-197 | 清重複資料時，第一輪盤點就逐欄比對（只輸出相同／不同的計數，不印個資的值），所有差異一次列給使用者決定；另外：找「同一分鐘建立很多列」的批次並查 access log 找觸發來源；查修改紀錄看重複後有沒有人改過新列。完整步驟看 `edge-case-checklist.md` §3「清重複資料」 | 清單：edge-case-checklist.md §3「清重複資料」 | 0 |
| L-076 | 給人在正式庫執行的修資料 SQL 要兩道防呆：①UPDATE 的 WHERE 帶「符合筆數＝演練筆數」；②`SET @guard = (SELECT 1 FROM (SELECT 1 UNION ALL SELECT 2) t WHERE NOT (條件))` 讓不成立時出錯回滾。只用命令列批次；演練測填錯筆數被擋。目標表有人在寫時改以主鍵清單為準 | — | 0 |
| L-078 | 資料庫函式要擋「別人剛改過」這類給使用者看的業務錯誤時，錯誤碼用 `23514`（或不指定＝P0001），不要用 40001／40P01 這類暫時性代碼（PostgREST 會當可重試自動重送）。寫「擋下」的整合測試，測完後要再查一次資料庫值，確認真的沒寫進去 | — | 0 |
| L-139 | 演練或測試連本機 MariaDB，JDBC URL 一律加 `useUnicode=true&characterEncoding=utf8`（本機 latin1 會讓中文變「?」）；Spring Boot 可用環境變數覆寫 URL。開工先查 `SHOW VARIABLES LIKE 'character_set%'`；逐欄比對預期值與資料庫值 | — | 0 |
| L-123 | Oracle 字串串接（兩條直線）改寫成 MariaDB `CONCAT` 時：每個可能 NULL 的參數包 `IFNULL(x,'')`（或 `CONCAT_WS`），SELECT、GROUP BY、JOIN 一致；先查 `sql_mode`。寫讀 DAO 原始碼的測試，有沒包 `IFNULL` 的 `CONCAT(` 欄位就失敗，附對照組 | 測試：讀 DAO 原始碼檢查 CONCAT 都包 IFNULL 的測試（含對照組） | 0 |
| L-182 | 交易式匯入 SQL 用暫存表比對正式表：①暫存表寫明 `DEFAULT CHARSET = utf8mb4 COLLATE = <跟目標表一樣>`，檢查時 `utf8`、`utf8mb3` 都認；②演練用 `utf8mb4_unicode_ci` 預設的暫存庫，舊版重現錯誤、新版通過才算；③正式站腳本先印 `@@collation_database` | — | 0 |
| L-177 | 頁面要顯示同一個項目跨年度的資料時，一律用自己的穩定識別碼去找；外部單位每年重編的代碼只用在當年度。發現某種代碼會重編時，搜程式裡「代碼加年份減一」的查法（`year - 1` 與代碼同時出現處）。驗證要用全部項目模擬舊寫法對新寫法，以「名稱前幾字相同」當獨立判準，不要只看一兩個例子 | — | 0 |
| L-178 | 建主表衍生出的對照表（多對多 rel、快取）時，同時寫下「重建 SQL」與「什麼時候要重跑」（改鍵、修連結、匯入新一年），修主表的 SOP 加一步「重建衍生表」。重建規則別只抄主表（主表連結也可能有錯），用獨立護欄（例：兩邊名稱前 3 字相同）擋掉再寫入 | — | 0 |
| L-180 | 正式站交易式 SQL 的防呆查詢，演練時要記每一段耗時，超過幾秒就看 `SHOW INDEX`。「每列 EXISTS 查另一張沒索引的大表」會很慢：改成先把要比的鍵抽成有索引的暫存表（`CREATE TEMPORARY TABLE t (KEY (a,b)) AS SELECT ...`）再 JOIN／EXISTS；暫存表不會自動提交，可放在交易裡 | — | 0 |
| L-193 | 補資料或規劃回退時，對會被持續扣加的欄位（餘額、點數、庫存）：①回退用相對值（`欄 = 欄 − 差額 WHERE 欄仍是補後值`）；②列出會以絕對值整欄寫回的畫面與排程，補資料時段避開，隔天比對變回原值要 0；③查變更時間看 `*_log` 表；④備份表 `CREATE TABLE … AS SELECT` 放交易外（同 L-053） | 清單：edge-case-checklist.md §9 | 0 |
| L-308 | 上線前唯讀檢查要加 `SHOW GRANTS`（用網站自己的帳號），對照這次 SQL 需要的權限（CREATE、ALTER、INDEX、DROP）；不夠就在排上線時間前先講好誰用哪個帳號跑 | — | 0 |
| L-329 | 資料庫測試的連線要跟程式實際走的連線有同樣的限制。Supabase 的資料 API 連線會載入 `safeupdate`，沒有 `WHERE` 的 `UPDATE`／`DELETE` 一律被擋；用最高權限跑的資料庫測試不會擋，函式裡漏寫 `WHERE` 測試照樣全綠。測試開頭 `load 'safeupdate'`（要最高權限載入，載完 `set session authorization` 換回一般身分），並且每支新函式至少從資料 API 實際呼叫一次 | — | 0 |

## T4 Java／Spring／Thymeleaf

舊專案編譯、交易與外部呼叫、樣板、測試設定

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-341 | 替既有網站加「參數只能這樣送」的過濾器／攔截器：上線前用**真的畫面**把正常流程送一次，看實際送出的欄位（同名欄位送兩次、空值、樣板變數是 null 都可能是既有行為）；規則寫成「每個值都合格」，不寫「只准一個」。自己寫的測試照自己的想像組請求，抓不到 | 無 | 0 |
| L-331 | 密碼改存 bcrypt 後，「密碼是不是手機／帳號／預設值」要用**跟登入同一個比對函式**判斷，不要拿輸入字串自己比；比對函式先拒收含 NUL（`\0`）的輸入（bcrypt 會把「密碼＋NUL＋密碼」當成同一個）。驗收用轉換後的資料，直接送 `%00` 試 | — | 0 |
| L-314 | 網站有大檔上傳、登入可能過期時：送檔前先用 `fetch` 問輕量的「還在登入中嗎」網址（登入中回 204），不在就換到登入頁、不送檔；JavaScript 停用或網路錯照原本送。不要只調大 `max-swallow-size`。測試用接近上限的大小加限速，有代理的正式環境上線後再測一次 | — | 0 |
| L-317 | 有「記錄對外連線／請求內容」的功能時：共用的連線元件每多一種用途（尤其是登入），就拿那種請求**與回應**的假資料測一次遮蔽（對方回整列時可能有 `PASSW` 這類縮寫欄名）；遮蔽的正規式加一個長內容限時測試。盤點密碼會不會被存，除了登入程式，也要追到送出去的連線那一層 | — | 0 |
| L-315 | 登入失敗紀錄的帳號欄不能照原文存（使用者可能把密碼打在帳號欄）：帳號固定的登入，輸入不等於那個帳號就寫固定字樣；一般登入，格式不像帳號的也寫固定字樣。存的地方不只登入紀錄，計次表、log、存整包參數的請求紀錄一起改。驗證：密碼打在帳號欄測一次、log 在送完登入之後才匯出、資料表與 log 都查 | — | 0 |
| L-311 | 驗回應標頭（如 `Cache-Control: no-store`）的測試，先 Grep `setHeader`／`addHeader` 列出正式網站會經過的過濾器，測試用 `addFilters` 掛同樣行為的過濾器（`standaloneSetup` 不掛），或直接打起起來的網站量。對照組沒紅時先懷疑測試少了正式環境的元件，不要直接刪程式 | — | 0 |
| L-323 | 換版有改 js、css 時：①先看靜態檔網址有沒有版本號、回應有沒有 `Cache-Control`；都沒有的話，換版前用過的瀏覽器會繼續跑暫存的舊檔（HTML 是新的、js 是舊的＝按鈕看得到、按了沒反應）。改成網址帶內容雜湊 ②上線驗證不能只看按鈕在不在，要用「換版前就開過這個網站」的瀏覽器確認事件有接上 | — | 0 |
| L-293 | 改靜態檔（網站地圖、robots、js、css）前，先查 `static-locations`／`addResourceHandlers` 確認線上讀哪一份；讀磁碟的就改主機上的檔（先備份、整塊替換、寫完比對），不是改 war。本機結果跟檔案內容對不上先懷疑讀的不是這份。`grep -c` 這類計數同時印 HTTP 狀態碼或總數，讓 0 分得出沒有和沒查到 | — | 0 |
| L-288 | 要證明某組資料庫連線已拿掉時：看設定鍵比對（打包前後的設定檔）、程式裡沒有引用、執行中的 log 沒出現那個位址；不要用連線池建立行數（Druid 是第一次用到才建立）。用任何「少了一行」當證據前，先確認舊版那一行真的存在 | — | 0 |
| L-254 | Spring Boot 舊專案本機起網站或測試：①連線網址帶 `characterEncoding=utf8`、加 `-Dfile.encoding=UTF-8`；②MockMvc 關掉 Druid `web-stat-filter`；③出錯加 `-DtrimStackTrace=false`；④年度不對先查設定表 | — | 0 |
| L-246 | 審查或交付 Spring Boot 舊專案的登入防護前：①用腳本列出全部網址加有沒有登入檢查，不靠讀過濾器設定判斷（Security 全放行時容易漏）；②過濾器網址樣式從 context-path 之後寫，並實測一支該擋的網址真的被擋；③第三方登入、金流回呼一律在伺服器端驗對方的憑證或簽章；④「未綁定」用 NULL，查詢遇到空值、0 一律拒絕 | 清單：edge-case-checklist.md §8 | 0 |
| L-220 | 做「上傳 HTML 套殼成 JSP」這類執行上傳內容的功能：①檢查實際寫出的最終內容，除系統自己產生的段落外不得有伺服器端語法；②page 指令放最前面、最後才加（`isELIgnored="true"`），並擋 JSP XML 命名空間；③EL、include、標籤庫、`&lt;%` 還原每種都測；④每層防護單獨關掉各驗一次 | 清單：edge-case-checklist.md §8「會執行上傳內容的功能」 | 0 |
| L-203 | Spring 專案盤點查 Druid starter：版本 ≤ 1.1.9 或沒關監控頁的，從外面實測 `<網站路徑>/druid/basic.json` 只看狀態碼，200 就是對外開著。修法：設定關掉 `stat-view-servlet` 與 `web-stat-filter`（鍵名看細節）。actuator、swagger 等一起查 | 機制：scripts/security_scan.py（舊版 starter 沒寫關閉就報 🔴）＋清單 edge-case-checklist.md §8 | 1 |
| L-194 | 修法用到整個程式共用的狀態（SSL 信任、預設時區／語系、系統屬性、靜態快取）時，要搜尋所有依賴它的呼叫點各自設好，不要靠別的流程先跑過。驗證要模擬「剛重啟、還沒有人登入」：重啟後先看排程與開機工作的 log，再去登入。在專案寫原始碼掃描測試：每個用 HTTP 客戶端呼叫的方法都要先呼叫信任設定，拿掉一行會紅（範例看細節） | 測試：專案內的原始碼掃描測試（每個 HTTP 呼叫方法須先呼叫信任設定） | 0 |
| L-150 | 舊 Struts2 後台送出後空白頁、catalina.out 沒 log：①看存取紀錄那次請求的回應大小，跟各結果頁大小比，判斷走哪個分支；②找對到 primitive 數字型別的表單欄位，用專案自己的 `ognl` jar 實測千分位、單位、全形會不會轉型失敗；③修法：數字欄改包裝型別或字串自己驗證，`input` 結果頁要顯示 field error | — | 0 |
| L-119 | 寄信、推播、呼叫外部 API 等副作用不要在 `@Transactional` 內 commit 前做：用 `registerSynchronization(...afterCommit...)` 在 commit 後交背景執行緒（關閉時 `shutdown`，排不進去只記 log），SMTP 設 timeout（值放字串）（還有寫檔副作用規則，看細節） | — | 0 |
| L-122 | 本機跑 Java 測試或起網站：①用專案指定的 JDK（`JAVA_HOME` 寫在啟動腳本；JDK 17 在沙箱會 loopback 失敗）；②腳本呼叫目前目錄執行檔加 `.\`（如 `.\mvnw.cmd`）；③MockMvc 改參數用 `RequestPostProcessor`，不要再 `.param`（會變兩個值） | 擋：guard_tool_input.py 規則 9（把 mvnw.cmd 當指令卻沒加 .\ 或 ./ 直接擋）；提醒：tool_hints.py（跑 mvnw／mvn 的 test、package、spring-boot:run 沒設 JAVA_HOME，pom 寫 Java 8／11 → 提醒，2026-12-21） | 2 |
| L-131 | Spring Boot 2 的 `.properties` 裡中文一律寫成 `\uXXXX`（直接寫會被當 ISO-8859-1 讀成亂碼）；本機只想覆寫某中文值，另寫只有 ASCII 的小設定檔，用 `--spring.config.additional-location=file:<路徑>` 帶入。本機比對不到、正式機可以時先懷疑編碼 | — | 0 |
| L-013 | 樣板（頁面）裡給開發看的說明，用伺服器端註解（例：Thymeleaf `<!--/* */-->`），不要用一般 HTML 註解（會跟著頁面輸出） | — | 0 |
| L-048 | 會呼叫外部系統（內部 ERP、LINE Pay）的方法不准加 `@Transactional`，搶單、標狀態用獨立交易立刻 commit；用反射寫測試擋「呼叫外部系統的方法有 @Transactional」，再用卡住的假外部服務驗證只送一次。防重複的測試要經過真正的 service 入口，不能直接呼叫 DAO（自動 commit 會讓測試假通過） | 測試：用反射寫的測試（呼叫外部系統的方法不准有 @Transactional） | 1 |
| L-056 | 寫表單與按鈕時：表單欄位不取跟瀏覽器全域函式同名（confirm、alert、submit、close、name…）；確認視窗一律用 `addEventListener` 加 `window.confirm`，不寫 inline onclick。QA 驗「有確認才寫入」要按「取消」並用資料庫筆數證明沒寫 | — | 0 |
| L-058 | 舊資料的名稱類欄位在回給畫面前：只解數字實體碼（如 `&#63972;`），跳過 `<` `&` 等 HTML 特殊字，再做 NFC。比對「有沒有改」也用解碼後的字，否則沒改內容也會被記成修改（例：共用的名稱清理函式 `cleanName`） | — | 0 |
| L-069 | 舊 Spring Boot 專案（pom 的 `java.version` 是 1.8）跑 `mvn -o` 前，先把 `JAVA_HOME` 指到 JDK 8（否則 Java 17 讓 Lombok 報 `IllegalAccessError`）；需要 Java 11 的另外指到 JDK 11 | — | 0 |
| L-081 | Thymeleaf 同一個標籤不要同時寫 `th:unless`（或 `th:if`）和 `th:replace`（`th:replace` 先套用，條件等於沒寫）：條件包一層 `<th:block th:if/unless>`，`th:replace`／`th:insert` 放在裡面；畫面測試寫「不含」那個標籤的斷言 | — | 0 |
| L-082 | 跑測試前要確認外部位址（內部 ERP、LINE Pay、寄信）已被蓋掉：pom 的 surefire `systemPropertyVariables` 把這些都指到 `127.0.0.1:9`，所以只能用 `./mvnw test` 跑（IDE 直接跑 JUnit 不會套這段）；新專案也照做，測試用的外部位址一律指到連不上的位址 | — | 0 |
| L-088 | 用 Java 正規表示式掃中英混寫的字串時，不要用 `\b`（把中文當字母，緊貼中文的英文抓不到），改用 `(?<![A-Za-z])[a-z]{3,}(?![A-Za-z])` 這種明確前後判斷；對照組放一個「英文緊貼中文」的例子 | — | 0 |
| L-274 | 用正規表示式遮東西時（自由文字裡的個資，**以及 JSON、log、連線紀錄裡的密碼**），照 `edge-case-checklist.md` §8「用正規表示式遮自由文字裡的個資」做：寫法案例表加一般內容案例表（測漏遮與誤遮）、所有重複次數加上限、會往回找的規則先檢查關鍵字元、用整份上限長度的惡意字串每筆限時；電話類「沒有區碼的數字」只遮像電話的長度與開頭，不用「湊滿 8 碼就遮」 | 腳本：`scripts/security_scan.py`（關鍵字前後都沒上限的寫法報 🟡）；清單：edge-case-checklist.md §8「用正規表示式遮自由文字裡的個資」 | 1 |
| L-275 | 要讓新程式蓋過容器裡的同名套件（`docker cp` 新程式加 `PYTHONPATH`）時，不要用 `python - < 腳本` 或 `-c`（`sys.path[0]` 是目前目錄，會載到舊的）：腳本存成檔案再執行，或工作目錄換到不含舊套件的地方；最穩是直接用新映像檔跑。結果跟前一個方法對不上時，先印 `模組.__file__` 確認載入哪一份 | — | 0 |
| L-276 | 比對未追蹤檔跟某個 commit 的內容（例如用暫時索引 commit 到別的分支後），不要用 `git diff <分支> -- <檔>`（新檔會全顯示成刪除）：用 `git hash-object <檔>` 對 `git rev-parse <分支>:<檔>`，逐檔印 SAME／DIFF。部署包從工作目錄打的，交付前用這個方法證明跟推上去的分支一致 | — | 0 |
| L-163 | 每個對外連線（共用資料 API、別台資料庫）都設連線與讀取逾時（秒級）、連線池等待時間（幾秒）；首頁這類共用頁面上的非核心區塊，外部失敗只記 log、那一塊不顯示，整頁照常回應。設定能用環境變數蓋過的（例：Spring Boot 的 `SPRING_DATASOURCE_..._URL`），先用 compose 環境變數加逾時止血，再改程式 | 清單：edge-case-checklist.md §8 | 0 |
| L-165 | 會讀請求參數的過濾器：讀之前先設編碼（`req.setCharacterEncoding("UTF-8")`，沒設過才設），或排在編碼過濾器之後；先查有沒有頁面用 `getBytes("ISO-8859-1")` 重解碼。驗收從伺服器送不帶 charset 的中文 POST 看回顯；上線後掃資料庫亂碼（看細節） | 清單：edge-case-checklist.md §8 | 0 |
| L-166 | 在 Tomcat 舊站加存取過濾器前，看 catalina log 的「Deploying web application directory」列出實際有哪些網站；子網站也要管就掛全域 `conf/web.xml`。上線後從外面逐類打：正常頁、各資料夾靜態檔、要擋的路徑、繞路（`%2e%2e`）、攻擊參數。啟動判斷看容器實際寫 log 處加首頁 HTTP | — | 0 |
| L-285 | 拿掉設定與 bean 後確認 Spring 起得來：用 `scripts/make_ctx_test.py <測試目錄> <主程式套件>` 產暫時測試，只跑它，驗完刪掉不 commit；原本會卡的測試用 `-Dtest=!<類別>` 排除。拿掉設定鍵前後跑 `scripts/check_placeholders.py`，對照組要報出被拿掉的鍵 | 腳本：scripts/make_ctx_test.py；腳本：scripts/check_placeholders.py | 0 |
| L-179 | 樣板不要用寫死的年份判斷是否顯示標籤：改看資料本身（有沒有分數：非 null、非空、非 0），用 `th:with` 算一次給同一列共用（避免印出「（null）」）。換年度的 SOP 加一步：搜樣板與程式裡寫死的年份（`!= 20[0-9][0-9]`、`'20[0-9][0-9]'`） | — | 0 |
| L-301 | 做依來源位址的防護（只准內網、白名單、臨時開放）時：規格與驗收都要寫「設定缺漏或錯時是全擋還是全放行」，一律選擋；過濾器在擋的模式下沒設可信代理又收到轉送標頭就擋；改成擋之後，從外網用不在名單的位址實測要回 403，不能只看 log 或內網測（清單見 `edge-case-checklist.md` §8 加防護那條） | 清單：edge-case-checklist.md §8 | 0 |
| L-309 | 換舊站（war）log 套件前：①把正式機 `WEB-INF/lib` 整包抓回本機，用同一組 jar 起小 Spring Boot，印 `LoggingSystem`、slf4j 綁定、log4j context 類別，並排幾種載入順序各跑一次；②用不到又互搶的綁定（slf4j-impl 與 logback 二擇一）不放；③重啟前查 `ls -U` 順序 | — | 0 |

## T5 前端、瀏覽器、截圖

Playwright、截圖、樣式快取、換色工具

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-346 | 手機 APP 用網頁版驗收只能驗流程：至少一輪在模擬器或實機走完每一頁的「打字→送出→收鍵盤→離開」；自動測試要有「鍵盤打開」的狀態，檢查輸入框在鍵盤上面、點得到；鍵盤高度在最外層問（外框元件裡面問會永遠得到 0）；模擬器點完等鍵盤出來再截圖 | 清單：`edge-case-checklist.md` §6、`agent-briefs.md` QA 2a | 0 |
| L-349 | 自訂過外觀的元件（例：Flutter 下拉選單的 `selectedItemBuilder`）讀屏可能念不出它是按鈕：共用元件外面包 `Semantics(button: true)` 並寫測試；驗收要讀一次語意樹，截圖和點擊測試看不出來 | — | 0 |
| L-352 | 用 `adb shell input` 模擬的點擊會繞過讀屏，看起來像「讀屏開著也按得到」：驗讀屏的順序與操作要從模擬器的觸控送（或在實機用手），再對照元件樹 | — | 0 |
| L-337 | 會被存成 PDF 或列印的頁面：交件前真的輸出一次、每一頁都轉成圖看過，不能只看螢幕。列印樣式拿掉外框、底色、直線，每列留底線；短範例整塊不拆、長的才准拆，標題不單獨留頁尾 | — | 0 |
| L-333 | 驗「存檔後畫面有沒有更新」：等待上限照使用者能接受的時間訂（約 1.5 秒），讓提示訊息停著不消失，每次重新進頁；並用同一測法量舊寫法，量不出問題就是測法不夠嚴。Next.js 的 server action 已 revalidate 就不要再 `router.refresh()`，存檔後持續觸發小重畫到新資料套用 | — | 0 |
| L-332 | 金額、數量這類會自動濾字元的輸入欄，測試除了逐字打，還要貼上帶千分位和小數的值（`21,500.00`）、負數、超過上限的數字，並核對送出去的值；只留數字的寫法會把小數點也濾掉，金額變 100 倍 | — | 0 |
| L-245 | 在桌面 app 內建瀏覽器窗格開本機 HTML：多檔案或超過約 100KB 的，用 `.claude/launch.json` 設本機靜態伺服器（`python -m http.server`）加 `preview_start`；單一小檔才直接 navigate。開完用 JS 檢查 `naturalWidth` 確認圖有載到 | — | 0 |
| L-243 | 手寫單檔頁面時：全域樣式第一行放 `[hidden]{display:none!important}`；輸入框樣式寫成 `input:not([type=checkbox]):not([type=radio])`（別讓勾選框被拉滿寬）；有表單、勾選框、對話框的頁面，交 QA 前自己在手機寬截一張表單圖看，不能只靠 JS 量值 | — | 0 |
| L-211 | 共用演練環境資料庫起不來又要驗前端時，做畫面測試台：repo 旁放只在本機的入口頁（加進 `.git/info/exclude`），用 Vite alias 把資料存取、使用紀錄換成假的（記在 `window.__qaCalls`），外部資料攔 `fetch` 回假資料。「存檔中不能重按」靠讀程式或加延遲開關驗 | — | 0 |
| L-135 | 做給使用者看的新舊對照截圖：一律等 `document.fonts.ready` 再多等 2～3 秒才截，原版與新版用同一套等待。看到「同一段沒改的文字新舊不一樣」先查實際字型（DevTools `CSS.getPlatformFontsForNode`），確認是截圖時機就重拍整份，不要只用口頭解釋 | — | 0 |
| L-133 | 在小字點陣圖上補字：一律原生大小排字（GDI `AntiAliasGridFit`，不先放大再縮）；字型、字重、字級拿同圖已有的字逐字比寬、高、墨量（alpha 總和）挑最接近的；同圖已有的字直接取原圖字形。驗收量「離實心筆畫 2px 以上的淡像素」，新圖要跟原圖同級（做法見 `haze.py`） | 腳本：haze.py | 0 |
| L-126 | 換任何圖（logo、橫幅）都量實際顯示長寬比：`getBoundingClientRect` 寬高比對 `naturalWidth/naturalHeight`，差超過 2% 就是變形，列 QA 必測。比例不同的新圖用「高度維持、寬度依比例」（`img{height:100%;width:auto}`），蓋在圖上的透明連結以圖寬重算（掃描法看細節） | — | 0 |
| L-127 | 架簡化版預覽前：①先 grep 模板所有 include／replace／fragment 與後端注入點，預覽要能組進來（或明講缺哪些）；②交 QA 前用同一套腳本比預覽與正式頁的區塊數；③預覽拿掉追蹤碼（GA／Ads／FB／Yahoo、IP 查詢）並擋 POST；拿追蹤碼直接刪除，不要插註解 | — | 0 |
| L-128 | 沒原始設計檔、用程式改圖：①補背景用每一欄上下邊界內插加同幅雜訊，範圍外擴（右側多 30px）、左右 10px 柔化；②照片上的舊字逐筆畫遮罩修補，結構區保留原圖；③有漸層或照片的調色盤 PNG 改存全彩；④改字只換有變的，相同字取原圖字形，新字先逐像素比字重、字高、字距；⑤修完對比加強 3 倍看補背景範圍、漸層取樣比對 | — | 0 |
| L-025 | 做配色預覽的換色或比對工具時，先做對照組（找一個帶透明度的元件確認有換到；瀏覽器會把帶透明度色碼改寫成 `rgba(r, g, b, a)`，只換 `rgb(…)` 會漏）才拿截圖給使用者看 | — | 0 |
| L-038 | 主區是自己捲動的容器（如 `main` overflow-auto）時，Playwright 截圖一律用視窗截圖（`page.screenshot`）並先把主區捲到位，不用 `locator.screenshot`（元素截圖會先捲動，黏住的頁籤列會蓋上來） | — | 0 |
| L-047 | 本機截圖或量測一律用 Playwright async API 加 `channel="msedge"`（用本機 Edge，不下載瀏覽器；預覽版 Python 3.12.0a5 跑同步 API 會當掉），啟動參數加 `--no-proxy-server --disable-gpu`（開 VPN 時啟動會慢到數分鐘）。寫給子代理的簡報直接附這句 | 擋：guard_tool_input.py 第 8 條（Write 寫 .py 時沒裝 Playwright 自帶瀏覽器卻沒指定 channel、或預覽版 Python 用同步 API 就擋） | 2 |
| L-089 | 可能含帳密、金鑰的檔案不印內容，只看結構（`wc -l`、每行欄位數、`grep -c` 某個鍵）；要用值就只取單一值放進變數。自己寫的遮罩 regex 不能當保護；要知道設定檔有哪些項目只印鍵名（`cut -d= -f1`），一個值都不印。印 `.env`、`docker inspect`、`env` 已由 hook 擋，其他檔名靠這條 | 擋：guard_tool_input.py（印 .env、docker inspect、env 會擋，見 lessons.md） | 2 |
| L-102 | 量後台手機／平板版時：①檢查 `innerWidth` 等於設定寬，不等於就算撐破（手機模式下內容太寬，瀏覽器會把版面視窗撐大，只比 `scrollWidth` 會誤判）；②同時量每格 td 右緣與省略號截斷欄的實際寬度（`max-width:0` 的欄在窄表格會被壓到兩個字）；③量測前先跑對照組：拿掉 viewport 要量到 980 | 清單：edge-case-checklist.md §6 | 0 |
| L-103 | 桌機回歸不要用截圖像素比對（同一份頁面拍兩次也會不同），改比元素位置與大小：同一份 HTML 分別套改前／改後 CSS（攔截樣式檔請求換成舊版），改前再載一次當雜訊基準，用「手機寬一定有差」當對照組；編輯器（TinyMCE）這類非同步元件排除或單頁重跑。本機靜態伺服器把 `request_queue_size` 調大（例 256），goto 失敗重試 2 次 | — | 0 |
| L-104 | 頁面樣式要蓋共用元件樣式：①選擇器前綴跟共用的一樣，或疊上頁面已有類別（`.舊類別.新類別`）；②用 `getComputedStyle` 確認生效，量測值寫進交 QA 簡報；③flex 要換行的項目不用 `flex-basis:0`，給實際寬度，獨佔一行用 `100%`；④改特異度後截圖看 | — | 1 |
| L-068 | 自家樣式檔、程式檔網址一律帶版本號（每次換版都不同，例：`app.css?v=<啟動時間>`，由共用的 `ASSET_VERSION` 常數帶入所有頁面）；驗收新版面時看網頁原始碼確認有版本號 | — | 0 |
| L-109 | 經前端開發伺服器（如 Nuxt dev）轉發測 API 遇到時好時壞、空內容 4xx，用三組對照：curl 預設、curl 加 `-H 'Connection: close'`、正式打包版（另開 port 跑 `.output/server/index.mjs`）。只有開發模式重現的不列產品問題。驗 API 優先用 curl 或保持連線的客戶端 | — | 0 |
| L-353 | 瀏覽器自動測試：①為了安全擋外部網址時，先記下哪些檔沒載到；出現「某函式未定義」先看那份清單，頁面必要的公開函式庫要放行 ②日期時間選擇器用畫面上的下拉、滑桿選，不要直接填字或按 Esc（按完成、離開時會寫回控制項裡的舊值） ③結果跟預期不同，先印出瀏覽器實際送出的內容，再判斷是程式還是測試的問題 | — | 0 |

## T6 匯入匯出

Excel 原樣匯回、控制字元、跨年配對

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-181 | 新一年項目配回去年識別碼（外部代碼每年重編）時，除了名稱一定要比內容屬性的相似度：屬性完全相同加名稱有點像加一對一，視為改名；拆組由屬性最像原項目的那組沿用；同一來源舊組數等於新組數時依屬性最像一對一配。配完列出「去年有、今年沒延續」與「今年新編」兩份清單互相對照，QA 用獨立來源（官方文件）核對 | — | 0 |
| L-168 | 跨裝置雙向同步，每個檔記一個基準（上次同步完成時的內容雜湊）：本機不等於基準才匯出；等於基準（且同步期間沒變）才覆蓋或刪除；兩邊都不等就停下讓人選。另：根資料夾不存在的類別不同步；一次刪太多（超過 5 個且 3 成）先停下確認；設定類單一檔不同步刪除；git rebase／merge 中跳過（驗收法看細節） | — | 0 |
| L-060 | 驗「原樣匯回」一律上傳系統匯出的原始檔，不經任何程式重存（openpyxl 存回會把 `\r\n` 變 `\r\r\n`，匯入預覽會冒出大量假更新）；要做對照組就只改指定的幾格，並先證明沒改的列仍是沒有變動。結果異常先懷疑自己的檔案處理 | — | 0 |
| L-140 | 舊系統後台 Excel 匯入（逐列寫、無交易、例外被吞）要驗：①匯入前把解析邏輯抄成腳本算每列應寫成什麼，擋掉會丟例外的資料（空值、非數字、超長）；②演練用 MockMvc 帶 session 屬性呼叫同一支 controller（在專案複本跑）；③匯入後逐欄比對預期值與原始資料；④有寫入順序依賴的先查 B 的鍵在 A 裡一字不差（範例看細節） | — | 0 |
| L-158 | 讀匯入程式時問：對位用的鍵在同一範圍裡唯一嗎？不唯一就加第二個鍵（例：倍率）或照列順序指派，並寫測試「同鍵兩列要寫到兩個位置」。已匯入的資料用腳本掃「同鍵多筆、後面全是空值」的模式。改完程式，拿上一年原始匯入檔整份重匯本機，跟正確值逐筆比：新程式要 0 差異、舊程式要能重現錯誤才算驗完（腳本看細節） | — | 0 |
| L-061 | Excel 匯出時去掉看不見的控制字元（如 `\x01`；換行、Tab 保留），比對「有沒有改」時也忽略控制字元，否則原樣匯回會被判成更新、確認寫入會把資料改成「?」（例：匯入匯出服務裡共用的正規化函式與控制字元常數） | — | 0 |

## T7 外部服務與測試工具

Notion、行事曆、演練環境、滲透測試、測試能不能拉下來就跑

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-296 | 串外部驗證／查詢 API：①先查清楚對方成功、各業務錯誤、系統錯誤各回什麼狀態碼與內容（看原始碼或實打），寫進規格與 QA 簡報，不要假設錯誤是 4xx；②「失敗不計次／不擋」的保護分支，用本機假 HTTP 服務測 200／204／4xx／5xx／連不上各一，再拿掉判斷確認會紅；③只替換 service 的測試證明不了真實回應 | — | 0 |
| L-240 | 用 Notion 工具寫中文：直接打字、不手寫 `\uXXXX`。①寫完抓回來跑 `scripts/compare_notion_text.py <底稿.md> <抓回來的檔>`；②子代理寫完，主控跑 `scripts/check_notion_pages.py <底稿資料夾> <jsonl…>`，簡報要求每建一頁 fetch，「無異常」不算驗收 | 擋：guard_tool_input.py 的 notion_chars_problem（寫入內容有簡體專用字或已知錯字就擋，old_str 不檢查）；腳本：scripts/compare_notion_text.py；腳本：scripts/check_notion_pages.py | 2 |
| L-250 | 要寫進 Notion 的粗體，內容以全形引號、括號這類標點開頭或結尾時，直接寫成 `<b>…</b>` 標籤；寫完抓回來搜「反斜線加星號」，有就是粗體沒生效（`scripts/check_notion_pages.py` 會列出） | 腳本：scripts/check_notion_pages.py | 0 |
| L-239 | 查證標準組織規定（憑證時程、演算法淘汰年份）時，子代理讀不到的 PDF 會存在 `tool-results\`：用 `pdftotext -raw <檔> -` 轉文字再 `grep -n -A` 找表格條文；`-layout` 會讓多欄表格列錯位，年份、數字一律用 `-raw` 再對一次。數字只用原文，搜尋摘要只拿來找原文在哪 | — | 0 |
| L-227 | 換背景工作的設定（假服務換真服務、測試換正式）：先停舊的工作者、確認沒在跑，再起新的，最後才排入工作；排入後看 log 確認每筆是新的那個工作者處理的（例：回應耗時、呼叫的網址）。結果「每筆都一樣」時先懷疑是假服務的固定回應 | — | 0 |
| L-171 | 要讓 Codex CLI 讀知識庫，先實測它從哪讀說明檔：`codex debug prompt-input`（不呼叫模型）在暫存區各位置放標記字串，`CODEX_HOME` 指假資料夾。任何資料夾都讀到只能放全域 `$CODEX_HOME/AGENTS.md`（只放指標）。驗收用 `codex exec -s read-only --ephemeral` | — | 0 |
| L-152 | 用 `move_sessions` 批次搬桌面版側邊欄 session 前，先排除三種：①排程任務的執行紀錄（不能分組）；②從別的 session 開出來的（要搬就搬上層）；③有釘選的（搬進分組會取消釘選，先問使用者）。搬完用 `list_sessions` 的 `group` 欄逐一核對 | — | 0 |
| L-149 | 跨多個 GitLab repo 搜程式碼，不要逐一打 blob search API（慢、並行會被 429）：每個 repo 下載一次預設分支壓縮檔（`/projects/:id/repository/archive.zip?sha=<預設分支>`，循序、間隔幾秒、失敗重試），在本機搜，只當資料讀不執行。API 搜尋只用在單一 repo 少量關鍵字 | — | 0 |
| L-027 | 要記行程但 Notion 行事曆新增被擋（連線沒有寫入權限，403）時：直接設一次性提醒（scheduled task，提前 10 分鐘），並告訴使用者行事曆要手動加，或到 Notion 連線設定開寫入權限 | — | 0 |
| L-039 | 對演練環境做滲透測試時，gateway 有兩個 server block／兩個對外埠（每個系統各一個）：測哪個系統的路徑就打那個系統的埠，開工前先把「系統對埠」對照寫下來。測到非預期的 404 先確認埠與 server_name 對不對，再下結論 | — | 0 |
| L-040 | 對自己的 app 做授權滲透測試：用公開 anon key 直打 PostgREST（`<前綴>/rest/v1/<表>`）繞過畫面；逐表測 anon→401、低權限帳號→只在自己範圍、未分派→0；財務看 RLS 政策是否在 DB 層擋；暴力登入看鎖定是否 fail-closed。只記筆數不印個資、金鑰只進環境變數、測試資料加前綴測後清。建議做成 CI 測試 | — | 0 |
| L-228 | 畫要貼進 Notion 的 Mermaid 流程圖（Notion 渲染跟本機不同）：①兩條以上的線指向同一個框時，線上不放文字標籤（改用實線／虛線加圖例，或把說明寫進框裡）；②每個框的字自己用 `<br/>` 斷成短行；③不要多包沒必要的外框（subgraph）；④本機預覽把寬度縮到約 900px、線型設成直角（`curve: "step"`）再看 | — | 0 |
| L-230 | Figma `generate_diagram` 產 FigJam 圖後中文會不顯示（Inter 字型）：用 `use_figma` 列節點，`loadFontAsync` 原字型與 `Noto Sans TC`，每個 `text.fontName` 換成 `Noto Sans TC`；`await node.screenshot()` 確認中文出來才回報 | — | 0 |
| L-226 | 在 Notion 找資訊或處理明碼：①說「Notion 上沒有」前，先列候選頁逐頁讀過，不只看搜尋結果；資料庫用欄位查詢；②刪明碼不算處理完：同則回報就把「換掉那組密碼」記進資安待辦，搜密碼另搜 `MYSQL_ROOT_PASSWORD`、`--password=`、`#密碼`；③被自動化讀寫的資料庫不改欄位名、不搬頁，要連就建單向關聯 | — | 0 |
| L-043 | 產生要寫進 Notion 的段落時，每行之間一律插空行（否則相鄰兩行會被併成一段，清單後的說明被併進最後一項）；寫回後檢查每行是否各自成段（此檢查步驟要寫進負責寫回的技能文件） | — | 0 |
| L-044 | 寫 Notion 時，插新段落與搬子頁（`<page>` 標籤）分兩次呼叫（同次做新標題會跑進別的清單）；寫回後的檢查程式要比對位置，不只比文字（此檢查步驟要寫進負責寫回的技能文件） | — | 1 |
| L-063 | 本機要繞過才能跑的東西，當下就修進 repo，不准只寫在筆記。推送後從 GitLab 全新 clone 到短路徑（Windows 路徑上限 260 字元），跑 install → typecheck → lint → test → build → 一鍵本機環境，全過才說「可以拉下來就跑」 | — | 0 |
| L-091 | 改完本機 n8n workflow 後從容器確認有存進去：`n8n export:workflow --id=<id> --output=/tmp/x.json` 再讀值；瀏覽器不穩就匯出、改 JSON、`import:workflow`（先備份）。Git Bash 的 `docker exec` 路徑要加 `MSYS_NO_PATHCONV=1` | — | 0 |
| L-093 | 用 `n8n execute --id` CLI 跑大批次（如數百筆帶 PDF 附件）時放背景，以流程自己的輸出檔筆數判斷完成（程序可能不結束），齊全後 `docker exec n8n kill -9 <pid>`；測試先用 3 筆的小名單 | — | 0 |
| L-094 | 本機容器連外異常（如 `queryA ETIMEOUT`）：先在容器內用 node 的 `dns.promises.resolve4` 查，查不到再用 `docker run --rm --dns <組織 DNS>` 對照。修法：備份 compose、確認映像 ID 與掛載跟執行中一致，再加 `dns: [<本機 DNS>]`、`docker compose up -d`。憑證畫面的「連線測試成功」可能是舊結果，不算 | — | 0 |
| L-095 | n8n 實寄或測試寄送前，從容器讀憑證實際值、只印非機密欄位（不信畫面）：`n8n export:credentials --id=<id> --decrypted --output=/tmp/c.json`，用 node 只印 host/port/secure/user，立刻刪檔。同一台郵件主機換別名，TLS 憑證不一定涵蓋 | — | 0 |
| L-115 | 使用者說本機網站「卡」，先量再猜：①逐頁量回應時間（逾時與慢是兩件事）；②看 log 有沒有連不上依賴服務；③`docker ps -a` 看依賴容器是否被停、`docker logs --tail` 看原因；④看記憶體與分頁檔。容器被停就重開並說明是別的程序關的；不要自己關共用容器；長期要用的考慮設重啟策略 | — | 0 |
| L-101 | 用 n8n CLI 實寄帶 PDF 附件的批次，每批 ≤ 100 筆，迴圈腳本：每批前查待寄筆數 → 匯入 send → 執行 → 結果檔 10 分鐘沒長就停 → 還原 preview → 依 SENT 標 Done → 下一批（範本看細節）。中斷時比對 previews 最後一檔與結果最後一列，列出「可能重複」的收件人回報 | — | 0 |

## 已機制化（hook 會擋，平常不用讀）

做錯的當下 hook 會直接擋下並說明怎麼改，平常不用讀。沒裝 hook 的環境（安裝見 `README.md`）、或被擋下想知道原因時才讀這一段。

| 編號 | 規則 | 機制 | 再犯 |
|---|---|---|---|
| L-143 | 寫 PowerShell 時，變數要取語意不同的名字（`$path`／`$text`），不要靠大小寫區分（PowerShell 變數不分大小寫，後面的會蓋掉前面的，例如路徑被內容蓋掉） | 擋：guard_tool_input.py（ps-case 規則，同一段指令賦值兩個只差大小寫的變數就擋） | 1 |
| L-064 | 要寫給 git 或程式讀的檔，不用 PowerShell 的 `-Encoding utf8`（會加 BOM）：用 `[IO.File]::WriteAllText(path, text, (New-Object Text.UTF8Encoding $false))`；commit 前 `git diff --cached` 看第一行 | — | 0 |
| L-134 | 用 Write 寫含非 ASCII 的 `.ps1` 要加 BOM（只有 `.ps1` 要）：用 `[IO.File]::WriteAllText(p, t, (New-Object Text.UTF8Encoding $true))` 存，或改寫成 Python（`python -I -X utf8`）；會改檔的腳本一律 `try/finally` 還原 | 擋：guard_tool_input.py（規則 11，Write 寫 `.ps1` 有非 ASCII 字又沒 BOM 就擋） | 1 |
| L-223 | 刪本機測試用的資料庫容器（如 mariadb）一律用 `docker rm -fv`（只 `-f` 匿名磁碟區的資料還在）；測完用 `docker volume ls -qf dangling=true` 對一次有沒有留下 | 擋：guard_tool_input.py 規則 15（刪資料庫名稱的容器沒帶 -v 會擋） | 1 |
