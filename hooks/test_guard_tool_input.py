import json, os, subprocess, sys
sys.stdout.reconfigure(encoding="utf-8")
HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "guard_tool_input.py")

def run(payload, env=None):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    r = subprocess.run([sys.executable, "-I", HOOK], input=raw, capture_output=True,
                       env=dict(os.environ, **(env or {})))
    return r.returncode, r.stderr.decode("utf-8", "replace")

def run_all(jobs):
    """每個案例各開一個程序、互不相依，同時跑 4 個；結果照原本順序回來。"""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(lambda j: run(*j), jobs))

def edit(old, new):
    return {"tool_name": "Edit", "tool_input": {"file_path": "x.txt", "old_string": old, "new_string": new}}

def sh(cmd, tool="Bash"):
    return {"tool_name": tool, "tool_input": {"command": cmd}}

NOTION_UPDATE = "mcp__x__notion-update-page"
NOTION_CREATE = "mcp__x__notion-create-pages"

cases = [
    # L-240 Notion 寫入的簡體／轉義錯字
    ("Notion 更新：正常繁體", {"tool_name": NOTION_UPDATE, "tool_input": {"content_updates": [{"old_str": "a", "new_str": "連一個標點都瞞不過"}]}}, 0),
    ("Notion 更新：瞞寫成瞒", {"tool_name": NOTION_UPDATE, "tool_input": {"content_updates": [{"old_str": "a", "new_str": "連一個標點都瞒不過"}]}}, 2),
    ("Notion 更新：修正錯字時 old_str 含錯字", {"tool_name": NOTION_UPDATE, "tool_input": {"content_updates": [{"old_str": "B 路也跳脱", "new_str": "B 路也跳脫"}]}}, 0),
    ("Notion 建頁：內容有簡體", {"tool_name": NOTION_CREATE, "tool_input": {"pages": [{"properties": {"title": "測試"}, "content": "这是简体"}]}}, 2),
    ("Notion 建頁：正常", {"tool_name": NOTION_CREATE, "tool_input": {"pages": [{"properties": {"title": "測試"}, "content": "這是繁體，資料庫備份"}]}}, 0),
    ("Notion 讀取不檢查", {"tool_name": "mcp__x__notion-fetch", "tool_input": {"id": "这"}}, 0),
    ("Edit 一般", edit("abc", "def"), 0),
    ("Edit new 結尾空格", edit("abc", "abc "), 2),
    ("Edit old 結尾 Tab", edit("abc\t", "abc"), 2),
    ("Edit 結尾換行", edit("abc\n", "def\n"), 0),
    ("Edit 刪除（new 空字串）", edit("abc", ""), 0),
    ("Edit 結尾縮排", edit("a\n    ", "b\n    "), 2),
    ("python -c 無內層引號", sh('python -I -c "import bcrypt; print(bcrypt.__version__)" 2>&1 | tail -1'), 0),
    ("python -c 內層單引號", sh("python -I -c \"print('x')\""), 2),
    ("python -c 單引號包雙引號", sh("python -c 'print(\"x\")'"), 2),
    ("python -c 引號沒收尾", sh('python -c "print(1)'), 2),
    ("python 跑腳本", sh("python -I seed_local_member.py"), 0),
    ("cd 後跑腳本", sh('cd "/c/tmp" && python -I rec.py'), 0),
    ("python heredoc", sh("python - <<'EOF'\nprint(1)\nEOF"), 2),
    ("python3 heredoc 沒引號", sh("python3 <<EOF\nprint(1)\nEOF"), 2),
    ("python here-string", sh("python3 <<< 'print(1)'"), 2),
    ("heredoc 後面再接指令照擋", sh("python3 - <<'EOF' && echo ok\nprint(1)\nEOF"), 2),
    ("引號內多行的 python heredoc 照擋", sh("docker exec app sh -c \"python3 - <<EOF\nprint(1)\nEOF\""), 2),
    ("遠端指令字串裡的 python heredoc 照擋", sh("docker exec app sh -c 'cd /x && python3 - <<'\"'\"'EOF'\"'\"' import os'"), 2),
    ("python - 2>&1 <<EOF 照擋", sh("python - 2>&1 <<'PYEOF' | grep -v warn\nprint(1)\nPYEOF"), 2),
    ("echo 裡的命令替換 python -c 照擋", sh('echo "結果 $(python -c "import sys;print(\'x\')" a.txt)"'), 2),
    # 2026-12-09 誤擋：grep 樣式裡寫 python <<<、跑完腳本再 grep '<<<'
    ("grep 樣式裡有 python3 <<< 不擋", sh("grep -rn 'python3 <<<' docs/"), 0),
    ("grep 雙引號樣式裡有 python <<< 不擋", sh('grep -n "python <<< " README.md'), 0),
    ("跑完腳本再 grep <<< 不擋", sh("python -I scan.py && grep -n '<<<' out.txt"), 0),
    ("跑腳本參數裡有 << 不擋", sh("python -I scan.py --pattern '<<EOF'"), 0),
    ("含空白路徑的 python.exe", sh("\"/c/Program Files/Python/python.exe\" -c \"print('a')\""), 2),
    ("py -3 -c", sh("py -3 -c \"print('x')\""), 2),
    ("python3 -Ic 合併旗標", sh("python3 -Ic \"print('x')\""), 2),
    ("-X utf8 後面的 -c 也擋", sh("python -X utf8 -I -c \"print('x')\""), 2),
    ("-W ignore 後面的 -c 也擋", sh("python -W ignore -c \"print('x')\""), 2),
    ("-X utf8 跑腳本不擋", sh("python -X utf8 -I rec.py"), 0),
    ("-X utf8 -c 無內層引號不擋", sh("python -X utf8 -I -c \"print(1)\""), 0),
    ("python -m 帶引號參數", sh("python -m pytest -k \"a and 'b'\""), 0),
    ("grep 字串裡有 python -c", sh('grep -n "python -I -c\\|夾引號" lessons.md'), 0),
    ("psql -c 有引號", sh("psql -c \"select 'x'\""), 0),
    ("bash -c 有引號", sh("bash -c \"echo 'x'\""), 0),
    ("PowerShell python -c 有引號", sh("python -I -c \"print('x')\"", "PowerShell"), 2),
    # L-014 ssh
    ("ssh 遠端字串夾雙引號（10/28 事故原型）", sh("ssh.exe prodhost 'cat /etc/x | grep -v -E \"password|passwd\"'", "PowerShell"), 2),
    ("PowerShell ssh 遠端字串有管線", sh("ssh.exe prodhost 'ps aux | grep java'", "PowerShell"), 2),
    ("PowerShell ssh 雙引號字串有管線", sh('ssh.exe host "ls | wc -l"', "PowerShell"), 2),
    # 回放 30 個 session：Git Bash 的單引號原樣保留雙引號與管線，900 多次都正常 → Bash 不擋
    # （2026-10-29 起 Bash 一律要用 Windows ssh.exe，見下方 L-033；這兩條改用 Windows 路徑，照樣驗 L-014 不在 Bash 擋）
    ("Bash ssh 單引號夾雙引號不擋", sh("/c/Windows/System32/OpenSSH/ssh.exe webhost 'docker ps --format \"{{.Names}}\" | grep web'"), 0),
    ("Bash ssh 遠端管線不擋", sh("/c/Windows/System32/OpenSSH/ssh.exe prodhost 'ps aux | grep java'"), 0),
    ("PowerShell 字串裡寫 SSH 不算", sh("$t = @(@('203.0.113.10',22,'demo SSH (VPN)')); $t | % { $_[0] }", "PowerShell"), 0),
    ("PowerShell echo 字串裡有 ssh 不算", sh('"--- ssh key"; Get-Content $HOME\\.ssh\\id_ed25519.pub | Select-Object -First 1', "PowerShell"), 0),
    ("PowerShell 加引號的 ssh.exe 路徑照樣檢查", sh("& \"C:\\Windows\\System32\\OpenSSH\\ssh.exe\" host 'ls | wc -l'", "PowerShell"), 2),
    ("PowerShell Get-Content pipe 給 ssh", sh('Get-Content "$S\\prod_check.sql" -Raw | ssh apphost "docker exec -i pg psql"', "PowerShell"), 2),
    ("ssh 正規做法：跑上傳的腳本", sh("ssh.exe prodhost 'bash /tmp/x.sh; rm -f /tmp/x.sh'", "PowerShell"), 0),
    ("ssh 後面接本機管線", sh("/c/Windows/System32/OpenSSH/ssh.exe host 'uptime' | tail -1"), 0),
    ("ssh 帶 -o 選項", sh("/c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes -o ConnectTimeout=5 host 'hostname'"), 0),
    ("PowerShell pipe 給 ssh", sh("Get-Content x.sh | ssh.exe host bash", "PowerShell"), 2),
    ("scp 不檢查 L-014", sh("/c/Windows/System32/OpenSSH/scp.exe a.sh host:/tmp/a.sh"), 0),
    # L-033 Bash 裡不准用 Git Bash 的 ssh／scp（VPN 不穩會卡死；2026-10-29）
    ("Bash 用 Git Bash 的 ssh", sh("ssh apphost 'bash /tmp/x.sh; rm -f /tmp/x.sh'"), 2),
    ("Bash timeout 後接 scp", sh("timeout 40 scp -o BatchMode=yes a.sh apphost:/tmp/"), 2),
    ("Bash 不帶路徑的 ssh.exe（Git Bash 會解析成自己的）", sh("ssh.exe apphost 'echo ok'"), 2),
    ("Bash 不帶路徑的 scp.exe", sh("scp.exe a.sh host:/tmp/a.sh"), 2),
    ("Bash /usr/bin/ssh", sh("/usr/bin/ssh host 'uptime'"), 2),
    ("Bash cd 後接 ssh", sh("cd /tmp && ssh host 'uptime'"), 2),
    ("Bash Windows ssh.exe 可以", sh("/c/Windows/System32/OpenSSH/ssh.exe -o ConnectTimeout=10 apphost 'bash /tmp/x.sh; rm -f /tmp/x.sh'"), 0),
    # 2026-11-12：heredoc 寫部署文件，內文提到「ssh 別名」被誤擋
    ("heredoc 寫文件內文有 ssh 不擋", sh("cat >> docs.md <<'EOF'\n| 連線 | `ssh apphost`（帳號 x） |\nssh apphost 'uptime'\nEOF\necho done"), 0),
    ("heredoc 之後真的用 Git Bash ssh 照擋", sh("cat > a.md <<'EOF'\nssh apphost\nEOF\nssh apphost 'uptime'"), 2),
    ("heredoc 餵給 bash 的內文照樣檢查", sh("bash <<'EOF'\nssh apphost 'uptime'\nEOF"), 2),
    ("heredoc 那一行本身用 Git Bash ssh 照擋", sh("ssh apphost bash <<'EOF'\nuptime\nEOF"), 2),
    ("Bash timeout 接 Windows scp.exe 可以", sh("timeout 40 /c/Windows/System32/OpenSSH/scp.exe a.sh apphost:/tmp/a.sh"), 0),
    ("Bash C:/ 路徑的 ssh.exe 可以", sh("C:/Windows/System32/OpenSSH/ssh.exe host 'uptime'"), 0),
    ("Bash 加引號的 Windows ssh.exe 可以", sh('"C:\\Windows\\System32\\OpenSSH\\ssh.exe" host \'uptime\''), 0),
    ("Bash grep 字串裡的 ssh 不算", sh('grep -n "ssh apphost" notes.md'), 0),
    ("Bash ls ~/.ssh 不算", sh("ls ~/.ssh && cat ~/.ssh/config"), 0),
    ("PowerShell 的 ssh 不擋 L-033（本來就是 Windows 的）", sh("ssh apphost 'bash /tmp/x.sh; rm -f /tmp/x.sh'", "PowerShell"), 0),
    ("ssh-keygen 不算 ssh", sh('ssh-keygen -t ed25519 -C "a|b"'), 0),
    ("GIT_SSH_COMMAND 不算", sh('GIT_SSH_COMMAND="ssh -i k" git fetch'), 0),
    # L-033 第二次：手寫遠端背景啟動要擋，改用 remote_run.py（2026-11-11）
    ("手寫 ssh nohup & 背景啟動（11/11 原型）", sh("timeout 30 /c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes apphost 'chmod 700 ~/x.sh; setsid nohup bash ~/x.sh > ~/x.log 2>&1 < /dev/null & echo STARTED'"), 2),
    ("PowerShell 手寫 ssh nohup & 也擋", sh("ssh.exe host 'nohup bash x.sh > x.log 2>&1 &'", "PowerShell"), 2),
    ("ssh nohup 但只有 2>&1 和 && 不算背景", sh("/c/Windows/System32/OpenSSH/ssh.exe host 'nohup bash x.sh > x.log 2>&1 && echo ok'"), 0),
    ("ssh cat nohup.out 不算", sh("/c/Windows/System32/OpenSSH/ssh.exe host 'cat nohup.out & wait'"), 0),
    ("remote_run.py 本身不擋", sh("python -X utf8 -I -u ~/.claude/skills/agile-crew/scripts/remote_run.py apphost /srv/app x.log DONE \"bash x.sh\" x.sh"), 0),
    ("沒有 ssh 的本機 nohup & 不擋", sh("nohup python -I server.py > s.log 2>&1 &"), 0),
    # L-052／L-064 BOM
    ("Set-Content -Encoding UTF8", sh("Set-Content -Path a.java -Value $s -Encoding UTF8", "PowerShell"), 2),
    ("Out-File 寫 SQL -Encoding utf8", sh("$t | Out-File C:\\x\\fix.sql -Encoding utf8", "PowerShell"), 2),
    ("Out-File -Encoding utf8 在前、檔名在後", sh("Set-Content -Encoding UTF8 -Path app.ts -Value $s", "PowerShell"), 2),
    ("寫 log 到變數路徑不擋", sh("& mvn test 2>&1 | Out-File $log -Encoding utf8", "PowerShell"), 0),
    ("寫 txt 輸出不擋", sh("$r | Out-File out.txt -Encoding utf8", "PowerShell"), 0),
    ("pipe 給 git commit", sh("$msg | git commit -F -", "PowerShell"), 2),
    # 2026-11-04 再犯：先用 Set-Content utf8 寫 commit 訊息 .txt，同一行再 git commit -F → 標題被加 BOM
    ("Set-Content utf8 寫訊息檔後 git commit -F", sh("Set-Content -Encoding utf8 -Path $m -Value \"docs: x\"; git -C $p commit -q -F $m", "PowerShell"), 2),
    ("Out-File utf8 寫 msg.txt 後 git commit -F", sh("$t | Out-File msg.txt -Encoding utf8; git commit -F msg.txt", "PowerShell"), 2),
    ("Write 寫好訊息檔再 git commit -F 不擋", sh("git -C $p commit -q -F $m", "PowerShell"), 0),
    # L-052 第四次：PowerShell here-string 接在 git commit -F - 後面，被當成 pathspec，什麼都沒 commit
    ("here-string 給 git commit -F -", sh("cd $p; git commit -q -F - @'\nfix: x\n\nbody\n'@; git log -1", "PowerShell"), 2),
    ("git commit --file=- 也擋", sh("git commit --file=- @'\nfix: x\n'@", "PowerShell"), 2),
    ("訊息檔名以 - 開頭不擋", sh("git commit -F -msg.txt", "PowerShell"), 0),
    ("Bash 的 heredoc 給 git commit -F - 不擋", sh("git commit -F - <<'EOF'\nfix: x\nEOF"), 0),
    ("寫 txt 不 commit 不擋", sh("Set-Content -Encoding utf8 -Path notes.txt -Value $s; Get-Content notes.txt", "PowerShell"), 0),
    ("WriteAllText 無 BOM", sh("[IO.File]::WriteAllText($p, $t, (New-Object Text.UTF8Encoding $false))", "PowerShell"), 0),
    ("Set-Content 不指定 utf8（ASCII 內容）", sh("Set-Content a.txt 'x'", "PowerShell"), 0),
    ("Bash 的 Out-File 字串不檢查", sh('grep -n "Out-File -Encoding utf8" lessons.md'), 0),
    # L-046 grep -P
    ("grep -P", sh("grep -P '\\d+' a.txt"), 2),
    ("grep -oP", sh("grep -oP 'x' a"), 2),
    ("grep -E", sh("grep -E 'a|b' a"), 0),
    ("grep -n 內容含 -P", sh('grep -n "grep -P" lessons.md'), 0),
    # 印出祕密
    ("cat .env", sh("cat supabase/.env"), 2),
    ("Get-Content .env", sh("Get-Content C:\\x\\.env", "PowerShell"), 2),
    ("head .env.local", sh("head -5 .env.local"), 2),
    ("cat .env.example 可以", sh("cat .env.example"), 0),
    ("grep 單一值可以", sh("grep -c '^ANON_KEY=' .env"), 0),
    ("docker inspect 無 format", sh("docker inspect supabase-rest"), 2),
    ("docker inspect 接 grep 也擋", sh("docker inspect supabase-rest | grep KEY"), 2),
    ("docker inspect 有 format", sh("docker inspect x --format '{{.State.Status}}'"), 0),
    ("printenv", sh("printenv"), 2),
    ("docker exec env", sh("docker exec supabase-rest env"), 2),
    ("printenv 單一變數可以", sh("printenv PATH"), 0),
    ("cd env 不算", sh("cd env && ls"), 0),
    ("grep 樣式裡的 |env 不算", sh("sed -n 1,9p a.properties | grep -v -i \"secret\\|password\\|env\""), 0),
    ("Select-String 樣式裡的 |ENV| 不算", sh("Select-String -Path Dockerfile -Pattern 'ARG|ENV|ANON'", "PowerShell"), 0),
    ("env 接 grep 也擋", sh("command -v glab; env | grep -i GITLAB"), 2),
    ("cat 加引號的 .env 路徑", sh('cat "/c/x/app-test-login.env"'), 2),
    ("grep -P 寫在引號裡不算", sh("echo 'do not use grep -P here'"), 0),
    ("venv env 不算", sh("python -m venv env"), 0),
    ("Read 工具不檢查", {"tool_name": "Read", "tool_input": {"file_path": "a "}}, 0),
    ("壞掉的 JSON 放行", b"not json", 0),
]
fail = 0
# 上面的預期是照 Windows（Git Bash）寫的，一律模擬 Windows 跑：在 macOS／Linux 也能驗到這段判斷，
# 不會因為跑的機器不同而失敗（2026-11-24 Mac 跑出 11 項失敗，都是下面這幾條 Git Bash 專屬規則）。
for (name, payload, want), (code, err) in zip(cases, run_all([(p, {"AGILE_CREW_GUARD_OS": "nt"}) for _, p, _ in cases])):
    ok = code == want
    fail += not ok
    print(("PASS" if ok else "FAIL"), name, "exit", code, "(want", want, ")")
# macOS／Linux：Git Bash 專屬的兩條（L-046 grep -P、L-033 ssh）不擋，其他照擋
GITBASH_ONLY = {
    "Bash 用 Git Bash 的 ssh", "Bash timeout 後接 scp", "Bash 不帶路徑的 ssh.exe（Git Bash 會解析成自己的）",
    "Bash 不帶路徑的 scp.exe", "Bash /usr/bin/ssh", "Bash cd 後接 ssh", "heredoc 之後真的用 Git Bash ssh 照擋",
    "heredoc 餵給 bash 的內文照樣檢查", "heredoc 那一行本身用 Git Bash ssh 照擋", "grep -P", "grep -oP",
}
picked = [(n, pl) for n, pl, _ in cases if n in GITBASH_ONLY]
if len(picked) != len(GITBASH_ONLY):
    fail += 1
    print("FAIL GITBASH_ONLY 名單對不到案例：", sorted(GITBASH_ONLY - {n for n, _ in picked}))
posix_cases = [("非 Windows 不擋：" + n, pl, 0) for n, pl in picked] + [
    ("非 Windows：python -c 夾引號照擋", sh("python -I -c \"print('x')\""), 2),
]
# 其餘案例在非 Windows 的結果要跟 Windows 一樣（證明只有 Git Bash 專屬規則放行，其他不會誤擋或漏擋）
posix_cases += [("非 Windows 同 Windows：" + n, pl, w) for n, pl, w in cases if n not in GITBASH_ONLY]
for (name, payload, want), (got, _) in zip(posix_cases, run_all([(p, {"AGILE_CREW_GUARD_OS": "posix"}) for _, p, _ in posix_cases])):
    ok = got == want
    fail += not ok
    print("PASS" if ok else "FAIL", name, got)
# L-047 Playwright:沒裝自帶瀏覽器時沒指定 channel 要擋;裝了就不擋;預覽版 Python 的同步 API 要擋
def wpy(content, path="shot.py"):
    return {"tool_name": "Write", "tool_input": {"file_path": path, "content": content}}
NO_BROWSERS = {"PLAYWRIGHT_BROWSERS_PATH": os.path.join(os.path.dirname(HOOK), "__no_such_dir__")}
HAS_BROWSERS = {"PLAYWRIGHT_BROWSERS_PATH": os.path.dirname(HOOK)}
ASYNC = "from playwright.async_api import async_playwright\n"
SYNC_EXPECT = 0 if sys.version_info.releaselevel == "final" else 2
pw_cases = [
    ("沒裝瀏覽器、launch 沒 channel", wpy(ASYNC + "b = await p.chromium.launch(args=['--disable-gpu'])"), NO_BROWSERS, 2),
    ("沒裝瀏覽器、launch 有 channel", wpy(ASYNC + "b = await p.chromium.launch(channel='msedge', args=['--disable-gpu'])"), NO_BROWSERS, 0),
    ("沒裝瀏覽器、多行參數有 channel", wpy(ASYNC + "b = await p.chromium.launch(\n    headless=True,\n    channel='msedge')"), NO_BROWSERS, 0),
    ("沒裝瀏覽器、指定 executable_path", wpy(ASYNC + "b = await p.chromium.launch(executable_path=r'C:\\e.exe')"), NO_BROWSERS, 0),
    ("裝了瀏覽器、launch 沒 channel 不擋", wpy(ASYNC + "b = await p.chromium.launch()"), HAS_BROWSERS, 0),
    ("不是 .py 不檢查", wpy(ASYNC + "p.chromium.launch()", "notes.md"), NO_BROWSERS, 0),
    ("沒用 Playwright 不檢查", wpy("print('chromium.launch(')"), NO_BROWSERS, 0),
    ("同步 API(預覽版 Python 才擋)", wpy("from playwright.sync_api import sync_playwright\np.chromium.launch(channel='msedge')"), HAS_BROWSERS, SYNC_EXPECT),
]
# L-122 mvnw.cmd 沒加 .\（只在 Windows 擋）
def wfile(content, path):
    return {"tool_name": "Write", "tool_input": {"file_path": path, "content": content}}
WIN = {"AGILE_CREW_GUARD_OS": "nt"}
POSIX = {"AGILE_CREW_GUARD_OS": "posix"}
import tempfile
_cfg = os.path.join(tempfile.mkdtemp(), "config")
with open(_cfg, "w", encoding="utf-8") as _f:
    _f.write("Host known\n    HostName 198.51.100.5\n    Port 2201\n\nHost 198.51.100.9\n    Port 22\n")
CFG = dict(WIN, AGILE_CREW_SSH_CONFIG=_cfg)
pw_cases += [
    # L-014 再犯：ssh 讀本機檔當 stdin（11/19 事故原型）
    ("ssh-stdin：bash -s < 腳本", sh("/c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes host 'bash -s' < \"$S/x.sh\" > out.txt"), WIN, 2),
    ("ssh-stdin：< 緊接檔名", sh("/c/Windows/System32/OpenSSH/ssh.exe host bash <x.sh"), WIN, 2),
    ("ssh-stdin：只導出 stdout 不擋", sh("/c/Windows/System32/OpenSSH/ssh.exe host 'mysqldump db' > \"$R/a.sql\""), WIN, 0),
    ("ssh-stdin：2>&1 不擋", sh("/c/Windows/System32/OpenSSH/ssh.exe host 'ls' 2>&1"), WIN, 0),
    ("ssh-stdin：遠端字串裡的 < 不擋", sh("/c/Windows/System32/OpenSSH/ssh.exe host 'mysql db < /tmp/a.sql'"), WIN, 0),
    ("ssh-stdin：本機 docker exec -i < 檔不擋", sh("docker exec -i apptest-db mysql -uroot appdb < \"$S/schema.sql\""), WIN, 0),
    ("ssh-stdin：PowerShell 不檢查", sh("ssh host 'ls'", "PowerShell"), WIN, 0),
    # L-080 第三次：新機器先 ssh 試（11/19 事故原型）
    ("new-host：config 沒有的 IP 用 Windows ssh 試連", sh("/c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes -p 2105 u\x40203.0.113.7 'hostname'"), CFG, 2),
    ("new-host：PowerShell 也擋", sh("ssh -p 2105 u\x40203.0.113.7 hostname", "PowerShell"), CFG, 2),
    ("new-host：scp 也擋", sh("/c/Windows/System32/OpenSSH/scp.exe -P 2105 a.txt u\x40203.0.113.7:/tmp/"), CFG, 2),
    ("new-host：config 的 HostName 不擋", sh("/c/Windows/System32/OpenSSH/ssh.exe -p 2201 u\x40198.51.100.5 hostname"), CFG, 0),
    ("new-host：config 的 Host 是 IP 不擋", sh("ssh u\x40198.51.100.9 hostname", "PowerShell"), CFG, 0),
    ("new-host：用別名不擋", sh("/c/Windows/System32/OpenSSH/ssh.exe known hostname"), CFG, 0),
    ("new-host：遠端字串裡的 帳號@IP 不擋", sh("/c/Windows/System32/OpenSSH/ssh.exe known 'grep u\x40203.0.113.7 /var/log/x'"), CFG, 0),
    ("new-host：沒有 ssh 的指令不擋", sh("git log --author=u\x40203.0.113.7"), CFG, 0),
    ("new-host：config 讀不到放行", sh("ssh -p 2105 u\x40203.0.113.7 hostname", "PowerShell"), dict(WIN, AGILE_CREW_SSH_CONFIG=_cfg + ".none"), 0),
    ("msys-path：docker run -e APP_BASE_PATH=/app（11/12 事故原型）", sh('docker run -d --name t -p 1:2 -e APP_BASE_PATH=/app -e X="$U" img:v1'), WIN, 2),
    ("msys-path：--build-arg BASE=/app", sh("docker build --build-arg BASE=/app -t a ."), WIN, 2),
    ("msys-path：加 MSYS_NO_PATHCONV 不擋", sh("MSYS_NO_PATHCONV=1 docker run -e APP_BASE_PATH=/app img"), WIN, 0),
    ("msys-path：export APP_BASE_PATH=/app 起站（12/17 事故原型）", sh("cd x; export APP_BASE_PATH=/app; bash run_jar.sh a.jar"), WIN, 2),
    ("msys-path：APP_BASE_PATH=/app java", sh("APP_BASE_PATH=/app java -jar a.jar"), WIN, 2),
    ("msys-path：環境變數加 MSYS2_ENV_CONV_EXCL 不擋", sh("export MSYS2_ENV_CONV_EXCL='*' APP_BASE_PATH=/app; java -jar a.jar"), WIN, 0),
    ("msys-path：JAVA_HOME 是檔案路徑不擋", sh('export JAVA_HOME="/c/Program Files/jdk"; ./mvnw -q test'), WIN, 0),
    ("msys-path：BASE_PATH 是磁碟路徑不擋", sh("BASE_PATH=/c/work/x python a.py"), WIN, 0),
    ("msys-path：送到遠端的字串不擋", sh("/c/Windows/System32/OpenSSH/ssh.exe known 'cd /x && APP_BASE_PATH=/app ./run.sh'"), WIN, 0),
    ("msys-path：值不是斜線開頭不擋", sh("docker run -e SERVER_PORT=8080 -e U='jdbc:mysql://db/x' img"), WIN, 0),
    ("msys-path：// 開頭不擋", sh("docker run -e P=//server/share img"), WIN, 0),
    ("msys-path：-v 掛載路徑不擋", sh("docker run -v /c/data:/data img"), WIN, 0),
    ("msys-path：雙引號的 commit 訊息提到不擋", sh('git commit -m "修正 APP_BASE_PATH=/app 沒帶到"'), WIN, 0),
    ("msys-path：雙引號的 grep 樣式不擋", sh('grep -rn "export APP_BASE_PATH=/app" docs'), WIN, 0),
    ("msys-path：註解提到不擋", sh("ls # 之前 APP_BASE_PATH=/app 會被改寫"), WIN, 0),
    ("msys-path：值用雙引號包照擋", sh('APP_BASE_PATH="/app" java -jar a.jar'), WIN, 2),
    ("msys-path：前面有別的引號字串照擋", sh('echo "a b" && APP_BASE_PATH=/app java -jar "c d.jar"'), WIN, 2),
    ("msys-path：值有空白、用雙引號包照擋", sh('APP_BASE_PATH="/my app" java -jar a.jar'), WIN, 2),
    ("msys-path：$( ) 裡照擋", sh('out="$(APP_BASE_PATH=/app node s.js)"'), WIN, 2),
    ("push：沒寫驗收要擋", sh("git push origin main"), WIN, 2),
    ("push：寫了驗收放行", sh("git push origin main # 驗收：QA 子代理 1 輪通過"), WIN, 0),
    ("push：試推 --dry-run 不擋", sh("git push --dry-run origin main"), WIN, 0),
    ("push：先試推再真的推要擋", sh("git push --dry-run origin main && git push origin main"), WIN, 2),
    ("push：grep 樣式裡提到不擋（12-28 誤擋）", sh('grep -n "推送\\|git push" a.py b.py'), WIN, 0),
    ("push：commit 訊息裡提到不擋", sh('git commit -m "說明 git push 前要驗收"'), WIN, 0),
    ("push：bash -c 裡真的推要擋", sh('bash -c "cd /x && git push"'), WIN, 2),
    ("push：bash -lc 裡真的推要擋", sh('bash -lc "cd /x && git push"'), WIN, 2),
    ("push：cmd /c 裡真的推要擋", sh('cmd /c "cd x && git push"', "PowerShell"), WIN, 2),
    ("push：eval 裡真的推要擋", sh('eval "git push origin main"'), WIN, 2),
    ("push：命令替換裡真的推要擋", sh('r="$(git push 2>&1)"; echo "$r"'), WIN, 2),
    ("push：commit 訊息裡的命令替換照擋", sh('git commit -m "x $(git push)"'), WIN, 2),
    ("push：跳脫的撇號之後真的推要擋", sh("echo it\\'s; git push; echo 'x'"), WIN, 2),
    ("push：grep 之後真的推要擋", sh('grep -q "a b" f && git push origin main'), WIN, 2),
    ("push：$'…' 裡有跳脫撇號、之後真的推要擋", sh("grep $'it\\'s' f; git push; echo 'y'"), WIN, 2),
    ("push：PowerShell 路徑結尾反斜線、之後真的推要擋", sh('Select-String "a b" "C:\\x\\"; git push; echo "z"', "PowerShell"), WIN, 2),
    ("push：-n 是命令替換裡別的指令的，要擋", sh("git push origin $(git log -n 1 --format=%H):main"), WIN, 2),
    ("push：註解裡提到 -n，要擋", sh("git push origin main # 不加 -n"), WIN, 2),
    ("push：ssh 到別台推要擋", sh("/c/Windows/System32/OpenSSH/ssh.exe known 'cd /x && git push'"), WIN, 2),
    ("msys-path：PowerShell 不擋", sh("docker run -e APP_BASE_PATH=/app img", "PowerShell"), WIN, 0),
    ("msys-path：非 Windows 不擋", sh("docker run -e APP_BASE_PATH=/app img"), POSIX, 0),
    ("docker-rm-db：rm -f 測試庫沒帶 -v（11/13 事故原型）", sh("docker rm -f apptest-web apptest-ai apptest-db 2>&1 | tr x y"), WIN, 2),
    ("docker-rm-db：PowerShell 也擋", sh("docker rm -f app-mariadb-local", "PowerShell"), WIN, 2),
    ("docker-rm-db：postgres 容器", sh("docker container rm shop-pg"), POSIX, 2),
    ("docker-rm-db：-fv 不擋", sh("docker rm -fv apptest-db"), WIN, 0),
    ("docker-rm-db：--volumes 不擋", sh("docker rm -f --volumes apptest-db"), WIN, 0),
    ("docker-rm-db：非資料庫容器不擋", sh("docker rm -f apptest-web apptest-ai"), WIN, 0),
    ("docker-rm-db：rmi 映像檔不擋", sh("docker rmi mariadb:10.3"), WIN, 0),
    ("docker-rm-db：volume rm 不擋", sh("docker volume rm abc123"), WIN, 0),
    ("docker-rm-db：dashboard 名稱不誤擋", sh("docker rm -f dashboard-web"), WIN, 0),
    ("docker-rm-db：字串裡的指令不擋（11/13 改測試檔誤擋）", sh("$t=$t.Replace('docker rm -f a-db','x')", "PowerShell"), WIN, 0),
    ("mvnw：cmd //c \"mvnw.cmd ...\"（11/04 事故原型）", sh('(cd "$1" && cmd //c "mvnw.cmd -q -o test -Dtest=$2" > x.log)'), WIN, 2),
    ("mvnw：PowerShell 行首 mvnw.cmd", sh("mvnw.cmd -q test", "PowerShell"), WIN, 2),
    ("mvnw：PowerShell & mvnw.cmd", sh("& mvnw.cmd -q test", "PowerShell"), WIN, 2),
    ("mvnw：cmd /c mvnw.cmd", sh("cmd /c mvnw.cmd -q package", "PowerShell"), WIN, 2),
    ("mvnw：& .\\mvnw.cmd 不擋", sh("Set-Location $r; & .\\mvnw.cmd -q -o test", "PowerShell"), WIN, 0),
    ("mvnw：完整路徑不擋", sh('& "C:\\code\\x\\mvnw.cmd" -q test', "PowerShell"), WIN, 0),
    ("mvnw：./mvnw.cmd 不擋", sh("cd /c/x && ./mvnw.cmd -q test"), WIN, 0),
    ("mvnw：只是 ls 這個檔不擋", sh("ls /c/code/x/mvnw.cmd"), WIN, 0),
    ("mvnw：grep 正規式裡的 |mvnw.cmd 不擋（回放誤擋）", sh('grep -n -E "ISO-8859|mvnw.cmd|cmd //c" lessons-tech.md'), WIN, 0),
    ("mvnw：cd x && mvnw.cmd 要擋", sh("cd /c/x && mvnw.cmd -q test"), WIN, 2),
    ("mvnw：寫 .sh 裡有 cmd //c \"mvnw.cmd\"", wfile('cmd //c "mvnw.cmd -q test"\n', "t.sh"), WIN, 2),
    ("mvnw：寫 .cmd 用 .\\mvnw.cmd 不擋", wfile("cd /d C:\\x\r\n.\\mvnw.cmd -q package\r\n", "b.cmd"), WIN, 0),
    ("mvnw：寫 .md 文件提到 mvnw.cmd 不擋", wfile('"mvnw.cmd" 要加 .\\\n', "notes.md"), WIN, 0),
    ("grep-P：寫 .sh 裡有 grep -qP（11/05 正式站防呆失效原型）", wfile("set -uo pipefail\ngrep -qP '^years\\t2026\\t' f && stop x\n", "prod.sh"), WIN, 2),
    ("grep-P：.sh 註解提到 grep -P 不擋", wfile("# 不用 grep -P(會失效)\nawk -F'\\t' '$1==\"x\"' f\n", "prod.sh"), WIN, 0),
    ("grep-P：寫 .md 文件提到 grep -P 不擋", wfile("不要用 grep -qP\n", "notes.md"), WIN, 0),
    ("mvnw：非 Windows 不擋", sh("mvnw.cmd -q test", "PowerShell"), POSIX, 0),
    ("ps-case：$G 路徑、$g 內容（11/05 事故原型）", sh('$G="C:\\a\\x.md"; $g=[IO.File]::ReadAllText($G); [IO.File]::WriteAllText($G,$g)', "PowerShell"), WIN, 2),
    ("ps-case：$D／$d", sh('$D="C:\\work\\notes.md"; $d=[IO.File]::ReadAllText($D)', "PowerShell"), WIN, 2),
    ("ps-case：同名重複賦值不擋", sh('$t=[IO.File]::ReadAllText($F); $t=$t.Replace("a","b")', "PowerShell"), WIN, 0),
    ("ps-case：只比較不賦值不擋", sh("if ($x -eq $X) { }; $b == 2", "PowerShell"), WIN, 0),
    ("ps-case：字串裡的 $G=1 不擋", sh('Write-Host "$G=1 and $g=2"', "PowerShell"), WIN, 0),
    ("ps-case：Bash 工具不擋", sh("G=1; g=2; echo $G $g"), WIN, 0),
    ("ps1：中文標籤沒 BOM（11/05 事故原型）", wfile("$muts = @(\n  @('拿掉比對', 'a', 'b')\n)\n", "mutate.ps1"), WIN, 2),
    ("ps1：全 ASCII 不擋", wfile("Set-Location C:\\x\n& .\\mvnw.cmd -q test\n", "mutate.ps1"), WIN, 0),
    ("ps1：有 BOM 的中文不擋", wfile("\ufeff# 中文註解\nWrite-Host 'ok'\n", "a.ps1"), WIN, 0),
    ("ps1：.py 有中文不擋", wfile("print('中文')\n", "a.py"), WIN, 0),
    ("ps1：.sh 有中文不擋", wfile("echo '中文'\n", "a.sh"), WIN, 0),
    ("ps1：非 Windows 不擋", wfile("Write-Host '中文'\n", "a.ps1"), POSIX, 0),
    ("jdk：.py 直接 javap 原路徑（11/06 事故原型）", wfile("import subprocess\nJAVAP = r'C:\\jdk\\bin\\javap.exe'\nsubprocess.run([JAVAP, '-c', '-p', path])\n", "cmp.py"), WIN, 2),
    ("jdk：.py 先複製到 tempfile 不擋", wfile("import subprocess, tempfile, shutil\nd = tempfile.mkdtemp()\nsubprocess.run(['javap', '-c', d + '/X.class'])\n", "cmp.py"), WIN, 0),
    ("jdk：.sh 用 /tmp 不擋", wfile("cp \"$1\" /tmp/x.class && javap -c /tmp/x.class\n", "a.sh"), WIN, 0),
    ("jdk：.sh 直接 javac 原路徑", wfile("javac -d out \"$SRC\"/*.java\n", "b.sh"), WIN, 2),
    ("jdk：註解提到 javap 不擋", wfile("# 不要直接 javap 中文路徑\nprint(1)\n", "c.py"), WIN, 0),
    ("jdk：java 不算（只看 javap／javac）", wfile("subprocess.run(['java', '-version'])\n", "d.py"), WIN, 0),
    ("jdk：非 Windows 不擋", wfile("subprocess.run(['javap', path])\n", "e.py"), POSIX, 0),
    # L-073 第四次：指令直接給 JDK 中文路徑
    ("jdk-arg：javac 中文路徑（11/27 事故原型）", sh('cd /c/T && javac -encoding UTF-8 -d adm "/d/work/專案/部署/AdmRunner.java" 2>&1 | head'), WIN, 2),
    ("jdk-arg：java 參數中文資料夾", sh("java -cp out BaseDump 甄試名單 out.txt"), WIN, 2),
    ("jdk-arg：PowerShell & 帶路徑 javap", sh('& "C:\\Program Files\\Java\\bin\\javap.exe" -c "C:\\工作\\X.class"', "PowerShell"), WIN, 2),
    ("jdk-arg：全 ASCII 不擋", sh("java -Dfile.encoding=UTF-8 -cp outN BaseDump b115 new.txt"), WIN, 0),
    ("jdk-arg：中文在別段指令不擋", sh('cp "/c/專案/A.java" ./A.java && javac -d out A.java'), WIN, 0),
    ("jdk-arg：git commit 訊息提到 javac 不擋", sh('git commit -m "修正 javac 中文路徑"'), WIN, 0),
    ("jdk-arg：javadoc／javaw 以外的字不擋", sh("echo java 中文"), WIN, 0),
    ("jdk-arg：非 Windows 不擋", sh("java -cp out BaseDump 甄試名單 out.txt"), POSIX, 0),
]
# 規則 20（L-020）：叫到 WSL 的 bash。腳本放在暫存資料夾（技能資料夾裡的不檢查）
_bb = tempfile.mkdtemp()
_BB = {
    "bare_list.py": "import subprocess\np = subprocess.run([\"bash\", \"-c\", 'export X=1; ./mvnw -q test'])\n",
    "assign_list.py": "import subprocess\ncmd = [\"bash\", \"-c\", \"echo hi\"]\nsubprocess.run(cmd)\n",
    "const.py": "import subprocess\nBASH = 'bash'\nsubprocess.run([BASH, 'run.sh'])\n",
    "kwarg.py": "import subprocess\nsubprocess.run('x.sh', executable='bash.exe')\n",
    "string_cmd.py": "import os\nos.system(\"bash run_tests.sh > out.txt\")\n",
    "git_full.py": "import subprocess\nsubprocess.run([r\"C:\\Program Files\\Git\\bin\\bash.exe\", \"x.sh\"])\n",
    "remote.py": "import subprocess\nsubprocess.run([\"ssh.exe\", \"host\", \"bash /tmp/x.sh; rm -f /tmp/x.sh\"])\n",
    "compare.py": "import os, subprocess\nif os.environ.get('SHELL') == 'bash':\n    subprocess.run(['git', 'status'])\n",
    "comment.py": "import subprocess\n# 不要寫 subprocess.run([\"bash\", ...])，會跑到 WSL\nsubprocess.run([\"git\", \"status\"])\n",
    "marker.py": "import subprocess\n# bare-bash: ok 這支上傳到 Linux 主機跑\nsubprocess.run([\"bash\", \"x.sh\"])\n",
    "no_subprocess.py": "print(['bash', 'x'])\n",
    "has space.py": "import subprocess\nsubprocess.run(['bash', 'x.sh'])\n",
    "in_list.py": "import subprocess, sys\nif sys.argv[1] in [\"bash\", \"sh\"]:\n    subprocess.run(['git', 'status'])\n",
    "argparse_default.py": "import argparse, subprocess\nap = argparse.ArgumentParser()\nap.add_argument('--shell', default=\"bash\", help='用哪個 shell')\n",
    "docstring.py": "\"\"\"用法範例：\n    subprocess.run([\"bash\", \"x.sh\"])  # 不要這樣寫\n\"\"\"\nimport subprocess\nsubprocess.run(['git', 'status'])\n",
    "comment_then_real.py": "import subprocess\n# 一\n# 二\n# 三\nsubprocess.run([\"bash\", \"x.sh\"])\n",
    "docstring_then_real.py": "\"\"\"說明\n多行\n\"\"\"\nimport subprocess\nx = 1\nsubprocess.run([\"bash\", \"x.sh\"])\n",
}
for _n, _t in _BB.items():
    with open(os.path.join(_bb, _n), "w", encoding="utf-8") as _f:
        _f.write(_t)
_bbu = _bb.replace("\\", "/")
def shcwd(cmd, tool="Bash", cwd=None):
    return {"tool_name": tool, "tool_input": {"command": cmd}, "cwd": cwd or tempfile.gettempdir()}
pw_cases += [
    ("bare-bash：12-09 事故原型（路徑是指令裡設的變數 $SP、輸出導向）",
     shcwd(f'SP="{_bbu}"; python -X utf8 -I "$SP/bare_list.py" > "$SP/x.log" 2>&1; echo "exit=$?" >> "$SP/x.log"'), WIN, 2),
    ("bare-bash：-X utf8＋導向直接寫路徑", shcwd(f'python -X utf8 -I "{_bbu}/bare_list.py" > out.log 2>&1'), WIN, 2),
    ("bare-bash：${SP} 寫法", shcwd(f'SP={_bbu}; python -I "${{SP}}/bare_list.py"'), WIN, 2),
    ("bare-bash：cd 之後跑相對路徑", shcwd(f'cd "{_bbu}" && python -I bare_list.py'), WIN, 2),
    ("bare-bash：清單先指定給變數 cmd = [\"bash\"", shcwd(f'python -I "{_bbu}/assign_list.py"'), WIN, 2),
    ("bare-bash：BASH = 'bash' 常數", shcwd(f'python -I "{_bbu}/const.py"'), WIN, 2),
    ("bare-bash：executable='bash.exe'", shcwd(f'python -I "{_bbu}/kwarg.py"'), WIN, 2),
    ("bare-bash：os.system(\"bash x.sh\")", shcwd(f'python -I "{_bbu}/string_cmd.py"'), WIN, 2),
    ("bare-bash：檔名有空白", shcwd(f'python -I "{_bbu}/has space.py"'), WIN, 2),
    ("bare-bash：PowerShell 跑也擋", shcwd(f'python -X utf8 -I "{_bb}\\bare_list.py"', "PowerShell"), WIN, 2),
    ("bare-bash：PowerShell 變數 $SP = ...", shcwd(f'$SP = "{_bb}"; python -I "$SP\\bare_list.py"', "PowerShell"), WIN, 2),
    ("bare-bash：Git Bash 完整路徑不擋", shcwd(f'python -I "{_bbu}/git_full.py"'), WIN, 0),
    ("bare-bash：ssh 的遠端指令字串不擋", shcwd(f'python -I "{_bbu}/remote.py"'), WIN, 0),
    ("bare-bash：== 'bash' 比較不擋", shcwd(f'python -I "{_bbu}/compare.py"'), WIN, 0),
    ("bare-bash：註解裡寫的不擋", shcwd(f'python -I "{_bbu}/comment.py"'), WIN, 0),
    ("bare-bash：加 bare-bash: ok 註解不擋", shcwd(f'python -I "{_bbu}/marker.py"'), WIN, 0),
    ("bare-bash：沒用 subprocess 不擋", shcwd(f'python -I "{_bbu}/no_subprocess.py"'), WIN, 0),
    ("bare-bash：只是 cat 腳本不擋", shcwd(f'cat "{_bbu}/bare_list.py"'), WIN, 0),
    ("bare-bash：非 Windows 不擋", shcwd(f'python -I "{_bbu}/bare_list.py"'), POSIX, 0),
    ("ps-bash：PowerShell 直接下 bash -c", sh('bash -c "echo hi"', "PowerShell"), WIN, 2),
    ("ps-bash：cd 之後 bash run.sh", sh("Set-Location C:\\x; bash run.sh", "PowerShell"), WIN, 2),
    ("ps-bash：& bash.exe", sh("& bash.exe x.sh", "PowerShell"), WIN, 2),
    ("ps-bash：Start-Process bash", sh("Start-Process bash -ArgumentList 'x.sh'", "PowerShell"), WIN, 2),
    ("ps-bash：Git Bash 完整路徑不擋", sh("& 'C:\\Program Files\\Git\\bin\\bash.exe' x.sh", "PowerShell"), WIN, 0),
    ("ps-bash：ssh 遠端 'bash /tmp/x.sh' 不擋", sh("ssh.exe host 'bash /tmp/x.sh; rm -f /tmp/x.sh'", "PowerShell"), WIN, 0),
    ("ps-bash：ssh 遠端 'cd /srv; bash run.sh' 不擋", sh("ssh.exe host 'cd /srv; bash run.sh'", "PowerShell"), WIN, 0),
    ("ps-bash：Get-Process bash 不擋", sh("Get-Process bash | Stop-Process", "PowerShell"), WIN, 0),
    ("ps-bash：Get-Command bash 不擋", sh("(Get-Command bash -All).Source", "PowerShell"), WIN, 0),
    ("ps-bash：wsl bash 明寫 WSL 不擋", sh("wsl bash -c ls", "PowerShell"), WIN, 0),
    ("ps-bash：Bash 工具的 bash 是 Git Bash 不擋", sh("bash x.sh"), WIN, 0),
    ("ps-bash：非 Windows 不擋", sh("bash x.sh", "PowerShell"), POSIX, 0),
    ("ps-bash：start（Start-Process 別名）", sh("start bash x.sh", "PowerShell"), WIN, 2),
    ("ps-bash：Start-Process -Wait -FilePath bash", sh("Start-Process -Wait -FilePath bash -ArgumentList 'x.sh'", "PowerShell"), WIN, 2),
    ("ps-bash：Start-Process -NoNewWindow bash", sh("Start-Process -NoNewWindow bash x.sh", "PowerShell"), WIN, 2),
    ("ps-bash：& \"bash\" 引號包起來", sh('& "bash" x.sh', "PowerShell"), WIN, 2),
    ("ps-bash：Start-Process -FilePath 'bash.exe'", sh("Start-Process -FilePath 'bash.exe' -ArgumentList 'x.sh'", "PowerShell"), WIN, 2),
    ("ps-bash：here-string 提交訊息裡 It's＋bash 開頭的行不擋",
     sh("git commit -m @'\nIt's done\nbash scripts now run in Git Bash\n'@", "PowerShell"), WIN, 0),
    ("ps-bash：here-string 之後真的下 bash 照擋", sh("$m = @'\nIt's fine\n'@\nbash x.sh", "PowerShell"), WIN, 2),
    ("ps-bash：Start-Process 開別的程式不擋", sh("Start-Process -Wait notepad.exe 'bash.txt'", "PowerShell"), WIN, 0),
    ("ps-bash：-ArgumentList 'bash' 開別的程式不擋", sh("Start-Process -ArgumentList 'bash' code", "PowerShell"), WIN, 0),
    ("ps-bash：-WorkingDirectory bash 開別的程式不擋", sh("Start-Process -WorkingDirectory bash notepad", "PowerShell"), WIN, 0),
    ("bare-bash：x in [\"bash\", \"sh\"] 不擋", shcwd(f'python -I "{_bbu}/in_list.py"'), WIN, 0),
    ("bare-bash：argparse default=\"bash\" 不擋", shcwd(f'python -I "{_bbu}/argparse_default.py"'), WIN, 0),
    ("bare-bash：docstring 裡的範例不擋", shcwd(f'python -I "{_bbu}/docstring.py"'), WIN, 0),
    ("bare-bash：docstring 之後真的叫照擋", shcwd(f'python -I "{_bbu}/docstring_then_real.py"'), WIN, 2),
]
# 反斜線路徑、$變數路徑只有 Windows 找得到檔；Mac／Linux 找不到檔本來就不擋，跳過（2026-12-28 Mac 回報）
WINDOWS_ONLY = {"bare-bash：PowerShell 跑也擋", "bare-bash：PowerShell 變數 $SP = ..."}
_missing = WINDOWS_ONLY - {c[0] for c in pw_cases}
if _missing:
    fail += 1
    print("FAIL WINDOWS_ONLY 名單對不到案例：", sorted(_missing))
for (name, payload, env, want), (got, _) in zip(pw_cases, run_all([(p, e) for _, p, e, _ in pw_cases])):
    if os.name != "nt" and name in WINDOWS_ONLY:
        print("SKIP", name, "（只在 Windows 適用）")
        continue
    ok = got == want
    fail += not ok
    print("PASS" if ok else "FAIL", name, got)
# 規則 20 擋下訊息的行號：前面有註解行時要照原檔算
_rc, _err = run(shcwd(f'python -I "{_bbu}/comment_then_real.py"'), WIN)
_ok = _rc == 2 and "第 5 行" in _err
fail += not _ok
print("PASS" if _ok else "FAIL", "bare-bash：前面有註解行，回報的行號照原檔（第 5 行）", _rc)
# 規則 19：git commit 前擋機密（真的建一個 git repo）
import shutil
_repo_root = tempfile.mkdtemp(prefix="guard_commit_")
_local = tempfile.mkdtemp(prefix="guard_local_")
_FAKE = "Abc" + "12345xyz"   # 假密碼，拼起來避免這支測試自己被擋


def _git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


def _fresh_repo(name):
    repo = os.path.join(_repo_root, name)
    os.makedirs(repo)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    open(os.path.join(repo, "README.md"), "w", encoding="utf-8").write("x\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def _w(repo, rel, text):
    p = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(text)


def shc(cmd, cwd, tool="Bash"):
    return {"tool_name": tool, "tool_input": {"command": cmd}, "cwd": cwd}


try:
    staged = _fresh_repo("staged")
    _w(staged, "src/application.properties", f"spring.datasource.password={_FAKE}\n")
    _git(staged, "add", ".")
    clean = _fresh_repo("clean")
    _w(clean, "src/App.java", "class App {}\n")
    _git(clean, "add", ".")
    unstaged = _fresh_repo("unstaged")     # 機密還沒 add，指令裡才 add
    _w(unstaged, "config/.env", "X=1\n")
    ignored = _fresh_repo("ignored")
    _w(ignored, "src/A.java", f'String password = "{_FAKE}"; // security-scan: ignore 測試假值\n')
    _git(ignored, "add", ".")
    other = tempfile.mkdtemp(prefix="guard_nogit_")
    # 別人沒追蹤的檔有假密碼，這次只 add 指定的乾淨檔（2026-12-03 第二次被誤擋）
    partial = _fresh_repo("partial")
    _w(partial, "src/App.java", "class App {}\n")
    _w(partial, "other/SecretTest.java", f'String password = "{_FAKE}";\n')  # security-scan: ignore 測試假值（_FAKE）
    partial_staged = _fresh_repo("partial_staged")   # 機密已在暫存區，再 add 別的檔也要擋
    _w(partial_staged, "conf/app.properties", f"spring.datasource.password={_FAKE}\n")
    _git(partial_staged, "add", ".")
    _w(partial_staged, "src/App.java", "class App {}\n")
    LOCAL_ENV = {"AGILE_CREW_LOCAL": _local}
    commit_cases = [
        ("機密：暫存區有明碼密碼擋", shc('git commit -m "加設定"', staged), 2),
        ("機密：PowerShell 一樣擋", shc('git commit -m "加設定"', staged, "PowerShell"), 2),
        ("機密：-C 指定 repo 擋", shc(f'git -C "{staged}" commit -m "x"', other), 2),
        ("機密：cd 進 repo 再 commit 擋", shc(f'cd "{staged}" && git commit -m "x"', other), 2),
        ("機密：寫了 # 機密檢查 理由放行", shc('git commit -m "x" # 機密檢查：第三方檔的假值', staged), 0),
        ("機密：# 機密檢查 沒寫理由照擋", shc('git commit -m "x" # 機密檢查：', staged), 2),
        ("機密：乾淨的暫存區不擋", shc('git commit -m "x"', clean), 0),
        ("機密：同一段先 git add 再 commit 擋（.env）", shc('git add -A && git commit -m "x"', unstaged), 2),
        ("機密：只 commit 沒 add 不看工作區", shc('git commit -m "x"', unstaged), 0),
        ("機密：commit -am 連工作區一起看", shc('git commit -am "x"', unstaged), 2),
        ("機密：--amend 不算 -a", shc('git commit --amend --no-edit', unstaged), 0),
        ("機密：那一行標了 ignore 不擋", shc('git commit -m "x"', ignored), 0),
        ("機密：不是 git repo 放行", shc('git commit -m "x"', other), 0),
        ("機密：沒給 cwd 放行", sh('git commit -m "x"'), 0),
        ("機密：git log 不檢查", shc("git log --oneline -3", staged), 0),
        # QA 第一輪找到的繞過（2026-12-01）
        ("機密：cwd 在 repo 子資料夾也擋", shc('git commit -m "x"', os.path.join(staged, "src")), 2),
        ("機密：-c 值有引號與空白也擋", shc('git -c user.name="A B" commit -m "x"', staged), 2),
        ("機密：--no-pager 也擋", shc('git --no-pager commit -m "x"', staged), 2),
        ("機密：Push-Location 也擋", shc(f'Push-Location "{staged}"; git commit -m "x"', other, "PowerShell"), 2),
        ("機密：cd 不在最前面也擋", shc(f'export A=1 && cd "{staged}" && git commit -m "x"', other), 2),
        ("機密：放行註解藏在 commit 訊息裡不算", shc('git commit -m "x # 機密檢查：y"', staged), 2),
        ("機密：commit-tree 不檢查", shc("git commit-tree HEAD^{tree} -m x", staged), 0),
        # git add 明確列出檔名：只看那些檔＋原本就在暫存區的
        ("機密：add 指定乾淨檔，別人沒追蹤的機密檔不算", shc('git add -- src/App.java 2>/dev/null && git commit -m "x"', partial), 0),
        ("機密：add 指定的檔裡有機密照擋", shc('git add src/App.java other/SecretTest.java && git commit -m "x"', partial), 2),
        ("機密：add 資料夾包到機密檔照擋", shc('git add other && git commit -m "x"', partial), 2),
        ("機密：add . 照舊全看", shc('git add . && git commit -m "x"', partial), 2),
        ("機密：add 萬用字元照舊全看", shc('git add "*.java" && git commit -m "x"', partial), 2),
        ("機密：add -u 照舊全看", shc('git add -u src/App.java && git commit -m "x"', partial), 2),
        ("機密：暫存區已有機密、再 add 別的檔照擋", shc('git add src/App.java && git commit -m "x"', partial_staged), 2),
    ]
    for name, payload, want in commit_cases:
        got, err = run(payload, LOCAL_ENV)
        ok = got == want and (want == 0 or "機密檢查" in err)
        fail += not ok
        print("PASS" if ok else "FAIL", name, got)
    got, err = run(shc('git commit -m "x"', clean), dict(LOCAL_ENV, AGILE_CREW_COMMIT_SCAN_SECONDS="0"))
    ok = got == 2 and "掃完" in err
    fail += not ok
    print("PASS" if ok else "FAIL", "機密：掃描超過時間上限照擋（不放行）", got)
    got, err = run(shc('git commit -m "x"', staged), dict(LOCAL_ENV, AGILE_CREW_COMMIT_SCAN_MAX_FILES="0"))
    ok = got == 2 and "上限" in err
    fail += not ok
    print("PASS" if ok else "FAIL", "機密：檔數超過上限照擋（不放行）", got)
    _, err = run(shc('git commit -m "x"', staged), LOCAL_ENV)
    ok = "application.properties:1" in err and _FAKE not in err
    fail += not ok
    print("PASS" if ok else "FAIL", "機密：訊息列出檔案:行號、不印值")
finally:
    shutil.rmtree(_repo_root, ignore_errors=True)
    shutil.rmtree(_local, ignore_errors=True)

# 命中紀錄（hooks/hitlog.py）：擋下一次記一筆；只在有工作階段紀錄檔時記；不記訊息內容；擋下的訊息照樣原樣印出
_hit_local = tempfile.mkdtemp()
_trans = os.path.join(_hit_local, "s.jsonl")
open(_trans, "w").close()
_hits = os.path.join(_hit_local, "hook-hits.log")
_env = dict(WIN, AGILE_CREW_LOCAL=_hit_local)
code, err = run(dict(sh("grep -P 'a\\d' secret-name.txt"), transcript_path=_trans, session_id="sess-1"), _env)
_lines = open(_hits, encoding="utf-8").read().splitlines() if os.path.exists(_hits) else []
ok = code == 2 and "L-046" in err and len(_lines) == 1 and _lines[0].split("\t")[1:] == ["guard", "L-046", "sess-1", "MSG_GREP_P"] \
    and "secret-name" not in _lines[0]
fail += not ok
print("PASS" if ok else "FAIL", "命中紀錄：擋下一次記一筆（編號、工作階段、常數名稱），訊息照樣印出", _lines or err[:80])
code, err = run(sh("grep -P 'a\\d' x.txt"), _env)
ok = code == 2 and len(open(_hits, encoding="utf-8").read().splitlines()) == 1
fail += not ok
print("PASS" if ok else "FAIL", "命中紀錄：沒有工作階段紀錄檔（測試、回放）不記，照樣擋")
code, err = run(dict(sh("git status"), transcript_path=_trans, session_id="sess-1"), _env)
ok = code == 0 and len(open(_hits, encoding="utf-8").read().splitlines()) == 1
fail += not ok
print("PASS" if ok else "FAIL", "命中紀錄：沒擋下的指令不記（對照組）")
shutil.rmtree(_hit_local, ignore_errors=True)

print("sample message:", run(sh("python -I -c \"print('x')\""))[1].splitlines()[0])
print("sample message:", run(edit("abc", "abc "))[1].splitlines()[0])
print("failures:", fail)
sys.exit(1 if fail else 0)
