"""tool_hints.py 的情境測試：該提醒的有提醒、不該提醒的安靜。"""
import json
import os
import subprocess
import sys
import tempfile
import uuid

sys.stdout.reconfigure(encoding="utf-8")
HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool_hints.py")
tmp = tempfile.mkdtemp()
with open(os.path.join(tmp, "login-hints.json"), "w", encoding="utf-8") as f:
    json.dump([{"match": "login.example.test", "hint": "先開帳密檔再請使用者登入"}], f, ensure_ascii=False)
with open(os.path.join(tmp, "command-hints.json"), "w", encoding="utf-8") as f:
    json.dump([{"id": "db-port", "match": r"sampledb-cli", "unless": "--no-defaults", "hint": "本機有兩個資料庫，加 --no-defaults"},
               {"id": "bad-regex", "match": "([", "hint": "壞的正規式要被略過"}], f, ensure_ascii=False)


def script(name, body):
    p = os.path.join(tmp, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(body)
    return p


bad = script("bad.py", 'print("中文")\n')
good = script("good.py", 'import sys\nsys.stdout.reconfigure(encoding="utf-8")\nprint("中文")\n')
ascii_only = script("ascii.py", 'print("hello")\n')
no_print = script("noprint.py", 'x = "中文"\n')
restart_sh = script("patch.sh", "#!/bin/bash\ncp a b\ndocker restart web\n")
recreate_sh = script("up.sh", "#!/bin/bash\ndocker compose up -d --force-recreate web\n")
checked_sh = script("checked.sh", "#!/bin/bash\nbash /tmp/restart_precheck.sh web || exit 1\ndocker restart web\n")
dc_sh = script("dc.sh", 'DC="docker compose"\n$DC config -q\n$DC up -d web\n')
readonly_sh = script("look.sh", "#!/bin/bash\ndocker ps\ndocker logs --since 5m web | grep -c restart\n")
db_ping_sh = script("db_ping.sh", "#!/bin/bash\ndocker run -d --name it -e MYSQL_ROOT_PASSWORD=x -p 127.0.0.1:53317:3306 mariadb:10.3\n"
                    "for i in $(seq 1 60); do docker exec it mysqladmin -uroot -px ping && break; sleep 2; done\n")
db_tcp_sh = script("db_tcp.sh", "#!/bin/bash\ndocker run -d --name it -e MYSQL_ROOT_PASSWORD=x mariadb:10.3\n"
                   "until docker exec it mysql --protocol=TCP -h127.0.0.1 -uroot -px -e 'select 1'; do sleep 2; done\n")
db_logs_sh = script("db_logs.sh", "#!/bin/bash\ndocker run -d --name it -e MYSQL_ROOT_PASSWORD=x mariadb:10.3\n"
                    "until [ \"$(docker logs it 2>&1 | grep -c 'ready for connections')\" -ge 2 ]; do sleep 2; done\n"
                    "docker exec it mysqladmin -uroot -px ping\n")


def run(event, tool, cmd, session, **extra):
    env_extra = extra.pop("_env", {})
    payload = {"hook_event_name": event, "tool_name": tool, "tool_input": {"command": cmd},
               "session_id": session, "cwd": tmp, **extra}
    r = subprocess.run([sys.executable, "-I", HOOK], input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                       capture_output=True, env=dict(os.environ, HINT_TMP=tmp, AGILE_CREW_LOCAL=tmp, **env_extra))
    out = r.stdout.decode("utf-8")
    return r.returncode, (json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else "")


S1, S2, S3 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
S4, S5, S6 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
P1, P2, P3, P4 = (str(uuid.uuid4()) for _ in range(4))
Z1, Z2 = str(uuid.uuid4()), str(uuid.uuid4())
write_sql = script("w.sql", "START TRANSACTION;\nINSERT INTO appdb.sample_table (A) SELECT 1;\n"
                   "DELETE r FROM sample_table_result r WHERE 1=0;\nCOMMIT;\n")
read_sql = script("r.sql", "SELECT COUNT(*) FROM sample_table WHERE YEAR = '2026';\n")
tmp_sql = script("t.sql", "CREATE TEMPORARY TABLE tmp_x (a INT);\nINSERT INTO tmp_x VALUES (1);\nUPDATE tmp_x SET a = 2;\n")
TIMEOUT = {"error": "Command timed out after 2m 0s\n"}
ENC = {"tool_response": {"stdout": "Traceback...\nUnicodeEncodeError: 'charmap' codec can't encode characters (cp1252.py)"}}
pw_sh = script("prod.sh", '#!/bin/bash\nread -rsp "DB 密碼: " PW; echo\n')
plain_sh = script("plain.sh", "#!/bin/bash\necho hi\n")
TERM = "mcp__terminal__run_in_terminal"
TAB_RESP = {"tool_response": [{"type": "text", "text": '{"tab_id":"c23","cwd":"x"}\nStarted in new terminal tab "c23"'}]}
S7 = str(uuid.uuid4())
S8, S9 = str(uuid.uuid4()), str(uuid.uuid4())
S10, S11, S12 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
mut_py = script("mutate.py", "import subprocess, shutil\nfor f, old, new in CASES:\n    shutil.copy(f, f + '.bak')\n"
                "    try:\n        open(f, 'w').write(open(f).read().replace(old, new))\n"
                "        subprocess.run(['cmd', '/c', 'mvnw.cmd', 'test'])\n    finally:\n        shutil.copy(f + '.bak', f)\n")
mut_ps1 = script("mutate.ps1", "Copy-Item a.java a.bak\n(Get-Content a.java) -replace 'x','y' | Set-Content a.java\n.\\mvnw.cmd test\nCopy-Item a.bak a.java\n")
mut_sh = script("mutate.sh", "#!/bin/bash\ncp a.py a.bak\ntrap 'cp a.bak a.py' EXIT\nsed -i s/x/y/ a.py\npytest -q\n")
test_only = script("runtests.py", "import subprocess\nsubprocess.run(['pytest', '-q'])\n")
bare_bash_py = script("runbash.py", "import subprocess\nsubprocess.run(['bash', 'run_tests.sh'])\n")
S20 = str(uuid.uuid4())
scratch = os.path.join(tmp, "scratchpad")
os.makedirs(os.path.join(scratch, "app_local"), exist_ok=True)
os.makedirs(os.path.join(scratch, "only_data"), exist_ok=True)
script(os.path.join("scratchpad", "app_local", "run.sh"), "#!/bin/bash\njava -jar x.jar\n")
script(os.path.join("scratchpad", "only_data", "dump.sql"), "SELECT 1;\n")
SP = scratch.replace("\\", "/")
S282, S282B = str(uuid.uuid4()), str(uuid.uuid4())
# L-122：pom 寫 Java 8／17 的兩個專案
for _d, _v in (("j8app", "<java.version>1.8</java.version>"), ("j17app", "<java.version>17</java.version>"),
               ("j11app", "<maven.compiler.release>11</maven.compiler.release>")):
    os.makedirs(os.path.join(tmp, _d), exist_ok=True)
    script(os.path.join(_d, "pom.xml"), f"<project><properties>{_v}</properties></project>\n")
J1, J2, J3, J4, J5, J6 = (str(uuid.uuid4()) for _ in range(6))


# L-001 commit 前跑同一條規則檢查：列表改了折後價、內頁同一行沒改
def git_repo(name, change_detail=False, stage=True):
    d = os.path.join(tmp, "git_" + name)
    os.makedirs(os.path.join(d, "web"), exist_ok=True)
    g = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
    g("init", "-q"); g("config", "user.email", "t@example.com"); g("config", "user.name", "t"); g("config", "core.autocrlf", "false")
    line = '  <span class="price">{{ item.price * 0.9 }}</span>\n'
    for f in ("list.html", "detail.html"):
        with open(os.path.join(d, "web", f), "w", encoding="utf-8", newline="") as fh:
            fh.write("<div>\n" + line + "</div>\n")
    g("add", "-A"); g("commit", "-q", "-m", "init")
    for f in ("list.html",) + (("detail.html",) if change_detail else ()):
        with open(os.path.join(d, "web", f), "w", encoding="utf-8", newline="") as fh:
            fh.write("<div>\n" + line.replace("0.9", "0.85") + "</div>\n")
    if stage:
        g("add", "-A")
    return d


R_ONE, R_BOTH, R_UNSTAGED = git_repo("one"), git_repo("both", change_detail=True), git_repo("unstaged", stage=False)
S001 = str(uuid.uuid4())
S028 = str(uuid.uuid4())
cases = [
    # L-001 commit 前自動跑同一條規則檢查
    ("L-001：只改列表就 commit → 列出內頁那行", "PreToolUse", "Bash", 'git commit -m "改折後價"', S001, {"cwd": R_ONE}, "web/detail.html:2"),
    ("L-001：PowerShell 一樣跑", "PreToolUse", "PowerShell", 'git commit -m "改折後價"', S001, {"cwd": R_ONE}, "L-001 同一條規則檢查"),
    ("L-001：git -C 指定 repo", "PreToolUse", "Bash", f'git -C "{R_ONE}" commit -m x', S001, {}, "web/detail.html:2"),
    ("L-001：cd 到 repo 再 commit", "PreToolUse", "Bash", f'cd "{R_ONE}" && git commit -m x', S001, {}, "web/detail.html:2"),
    ("L-001：同一段先 git add 再 commit（暫存區還沒更新）→ 看工作區", "PreToolUse", "Bash", "git add -A && git commit -m x", S001,
     {"cwd": R_UNSTAGED}, "web/detail.html:2"),
    ("L-001：還沒 add 就 commit → 暫存區沒東西、安靜", "PreToolUse", "Bash", "git commit -m x", S001, {"cwd": R_UNSTAGED}, None),
    ("L-001：列表、內頁一起改 → 安靜", "PreToolUse", "Bash", "git commit -m x", S001, {"cwd": R_BOTH}, None),
    ("L-001：git commit-tree 不算 → 安靜", "PreToolUse", "Bash", "git commit-tree abc -m x", S001, {"cwd": R_ONE}, None),
    ("L-001：git log 不算 → 安靜", "PreToolUse", "Bash", "git log --oneline", S001, {"cwd": R_ONE}, None),
    ("L-001：不是 git repo → 安靜", "PreToolUse", "Bash", "git commit -m x", S001, {}, None),
    ("L-001：時間不夠 → 提醒 commit 後手動跑", "PreToolUse", "Bash", "git commit -m x", S001,
     {"cwd": R_ONE, "_env": {"AGILE_CREW_SAME_RULE_SECONDS": "0"}}, "--commit HEAD"),
    # L-272 派子代理寫文件／簡報
    ("L-272：派子代理改簡報、沒套文件寫手 → 提醒", "PreToolUse", "Agent", "", S12,
     {"tool_input": {"prompt": "依新畫面更新說明簡報與操作手冊，先讀習慣檔"}}, "L-272"),
    ("L-272：簡報裡有寫照 writing.md 流程 → 安靜", "PreToolUse", "Agent", "", S12,
     {"tool_input": {"prompt": "更新簡報，照 references/writing.md 第一節做，文件寫手範本"}}, None),
    ("L-272：一般程式工作的子代理 → 安靜", "PreToolUse", "Agent", "", S12,
     {"tool_input": {"prompt": "你是 QA，依驗收條件實測儀表板"}}, None),
    ("L-272：QA 簡報只做測試（提示裡有「簡報」但不寫文件）→ 安靜", "PreToolUse", "Agent", "", S12,
     {"tool_input": {"prompt": "你是 QA。這份簡報列了驗收條件，照簡報逐條實測，結果寫進回報"}}, None),
    ("L-272：英文 update the user manual → 提醒", "PreToolUse", "Agent", "", S12,
     {"tool_input": {"prompt": "Update the user manual for the new screen"}}, "L-272"),
    ("L-272：寫布達 → 提醒", "PreToolUse", "Agent", "", S12,
     {"tool_input": {"prompt": "幫忙寫一份給全公司的布達"}}, "L-272"),
    # L-282 子代理沒指定模型
    ("L-282：子代理沒指定 model → 提醒", "PreToolUse", "Agent", "", S282,
     {"tool_input": {"prompt": "你是 QA，依驗收條件實測"}}, "L-282"),
    ("L-282：同一工作階段第二次 → 安靜", "PreToolUse", "Agent", "", S282,
     {"tool_input": {"prompt": "你是 QA，依驗收條件實測"}}, None),
    ("L-282：有指定 model → 安靜", "PreToolUse", "Agent", "", S282B,
     {"tool_input": {"prompt": "你是 QA，依驗收條件實測", "model": "sonnet"}}, None),
    ("L-282：fork → 安靜", "PreToolUse", "Agent", "", S282B,
     {"tool_input": {"prompt": "接著查", "subagent_type": "fork"}}, None),
    # L-174 刪暫存區裡的腳本
    ("L-174：rm -rf 暫存區資料夾、裡面有腳本 → 提醒", "PreToolUse", "Bash", f'rm -rf "{SP}/app_local"', S9, {}, "L-174"),
    ("L-174：用變數寫路徑也抓得到 → 提醒", "PreToolUse", "Bash", f'S="{SP}"; docker rm -f x; rm -rf "$S/app_local" "$S/only_data"', S9, {}, "run.sh"),
    ("L-174：PowerShell Remove-Item -Recurse → 提醒", "PreToolUse", "PowerShell", f'Remove-Item -Recurse -Force "{SP}/app_local"', S9, {}, "L-174"),
    ("L-174：資料夾裡只有資料、沒有腳本 → 安靜", "PreToolUse", "Bash", f'rm -rf "{SP}/only_data"', S9, {}, None),
    ("L-174：只刪單一檔（沒有 -r）→ 安靜", "PreToolUse", "Bash", f'rm -f "{SP}/app_local/run.sh.bak"', S9, {}, None),
    # L-234 對照組腳本
    ("對照組：Python 腳本替換＋mvnw＋finally 還原 → 提醒", "PreToolUse", "PowerShell", f'python -X utf8 -I "{mut_py}"', S8, {}, "L-234"),
    ("對照組：同一支腳本第二次 → 安靜（只提醒一次）", "PreToolUse", "PowerShell", f'python -X utf8 -I "{mut_py}"', S8, {}, None),
    ("對照組：PowerShell 腳本 -replace＋mvnw＋Copy-Item → 提醒", "PreToolUse", "PowerShell", f'& "{mut_ps1}"', S8, {}, "L-234"),
    ("對照組：只跑測試、沒替換也沒還原 → 安靜", "PreToolUse", "Bash", f'python -X utf8 -I "{test_only}"', S9, {}, None),
    ("對照組：直接跑 mvnw test（沒有腳本）→ 安靜", "PreToolUse", "PowerShell", ".\\mvnw.cmd test", S9, {}, None),
    ("對照組：只是 cp／cat 這支腳本（沒執行）→ 安靜", "PreToolUse", "Bash", f'cp "{mut_py}" /tmp/x.py && cat "{mut_py}"', S9, {}, None),
    ("對照組：Bash 用 bash 跑含替換＋pytest＋trap 的 .sh → 提醒", "PreToolUse", "Bash", f'bash "{mut_sh}"', S9, {}, "L-234"),
    ("對照組：腳本路徑寫成指令裡的變數 $D/mutate.py → 提醒", "PreToolUse", "Bash",
     f'D="{tmp}"; python -X utf8 -I "$D/mutate.py" > log.txt 2>&1', str(uuid.uuid4()), {}, "L-234"),
    ("對照組：PowerShell 變數 $d\\mutate.ps1 → 提醒", "PreToolUse", "PowerShell",
     f'$d = "{tmp}"; & "$d\\mutate.ps1"', str(uuid.uuid4()), {}, "L-234"),
    ("對照組：跑技能自己的測試檔 → 安靜", "PreToolUse", "PowerShell", f'python -X utf8 -I "{os.path.abspath(__file__)}"', S9, {}, None),
    # L-020 Python 叫裸的 bash：改由 guard_tool_input.py 規則 20 擋（測試在 test_guard_tool_input.py），這裡不再重複提醒
    ("裸 bash：改由 guard 擋，這裡安靜", "PreToolUse", "Bash", f'python -X utf8 -I "{bare_bash_py}"', S20, {}, None),
    ("終端機：腳本等密碼 → 提醒並帶分頁", "PostToolUse", TERM, f"bash {pw_sh}", S7, TAB_RESP, "tab_id: c23"),
    ("終端機：PowerShell 呼叫 bash.exe 跑相對路徑腳本 → 提醒", "PostToolUse", TERM, "& 'C:\\Program Files\\Git\\bin\\bash.exe' prod.sh sql x.sql", S7, TAB_RESP, "L-188"),
    ("終端機：指令本身 ssh → 提醒", "PostToolUse", TERM, "ssh example-host", S7, {}, "L-188"),
    ("終端機：不等輸入 → 安靜", "PostToolUse", TERM, f"bash {plain_sh}", S7, TAB_RESP, None),
    ("終端機：執行前不提醒", "PreToolUse", TERM, f"bash {pw_sh}", S7, {}, None),
    ("Bash 工具跑等密碼腳本 → 不是這條", "PostToolUse", "Bash", f"bash {pw_sh}", S7, {}, None),
    # (說明, event, tool, cmd, session, extra, 要出現的字 or None 表示要安靜)
    ("執行前：腳本印中文沒 reconfigure → 提醒", "PreToolUse", "PowerShell", f'& "C:/x/python.exe" -I "{bad}"', S1, {}, "L-036"),
    ("執行前：相對路徑 python -I bad.py → 提醒", "PreToolUse", "Bash", "python -I bad.py", S1, {}, "L-036"),
    ("執行前：有 reconfigure → 安靜", "PreToolUse", "PowerShell", f'python -I "{good}"', S1, {}, None),
    ("執行前：只印英文 → 安靜", "PreToolUse", "PowerShell", f'python -I "{ascii_only}"', S1, {}, None),
    ("執行前：沒有 print → 安靜", "PreToolUse", "PowerShell", f'python -I "{no_print}"', S1, {}, None),
    ("執行前：已加 -X utf8 → 安靜", "PreToolUse", "PowerShell", f'python -X utf8 -I "{bad}"', S1, {}, None),
    ("執行前：同一行先跑有 -X utf8、再跑沒有的 → 提醒", "PreToolUse", "PowerShell",
     f'python -X utf8 -I "{bad}"; python -I "{bad}"', S1, {}, "L-036"),
    ("執行前：PowerShell $env: 路徑 → 提醒", "PreToolUse", "PowerShell",
     'python -I "$env:HINT_TMP\\bad.py"', S1, {}, "L-036"),
    ("執行前：腳本不存在 → 安靜", "PreToolUse", "PowerShell", "python -I nope.py", S1, {}, None),
    ("執行後：UnicodeEncodeError cp1252 → 提醒修法", "PostToolUseFailure", "PowerShell", "python -I x.py", S1, ENC, "L-036"),
    ("執行後：只是讀到含 UnicodeEncodeError 字樣的檔案 → 安靜", "PostToolUse", "PowerShell",
     "Get-Content test_tool_hints.py", S1, ENC, None),
    ("執行後：正常輸出 → 安靜", "PostToolUse", "PowerShell", "python -I x.py", S1, {"tool_response": {"stdout": "ok"}}, None),
    ("逾時前：Bash 還沒逾時過、跑 cat → 安靜", "PreToolUse", "Bash", "cat a.txt", S2, {}, None),
    ("執行後：Bash 逾時 → 提醒 L-055", "PostToolUseFailure", "Bash", "sed -n 1,5p a.txt", S2, TIMEOUT, "L-055"),
    ("逾時後：同工作階段又用 Bash cat → 再提醒", "PreToolUse", "Bash", "cat a.txt", S2, {}, "不久前逾時過"),
    ("逾時後：Bash 跑非簡單指令（npm test）→ 安靜", "PreToolUse", "Bash", "npm test", S2, {}, None),
    ("逾時後：別的工作階段用 Bash cat → 安靜", "PreToolUse", "Bash", "cat a.txt", S1, {}, None),
    ("PowerShell 逾時不算 Bash 卡住 → 安靜", "PostToolUseFailure", "PowerShell", "Get-Content x", S1, TIMEOUT, None),
    ("Bash 正常跑完、輸出裡剛好有逾時字樣（grep 踩坑表）→ 安靜", "PostToolUse", "Bash", "grep -n timed lessons.md", S3,
     {"tool_response": {"stdout": "22:| L-055 | Bash 出現「Command timed out after」…"}}, None),
    ("上面那次不算逾時：同工作階段再用 Bash cat → 安靜", "PreToolUse", "Bash", "cat a.txt", S3, {}, None),
    ("別的工具（Edit）→ 安靜", "PreToolUse", "Edit", "", S1, {}, None),
    ("瀏覽器開要登入的網址 → 提醒登入前置", "PreToolUse", "mcp__Claude_Browser__navigate", "", S1,
     {"tool_input": {"url": "https://login.example.test/#/"}}, "先開帳密檔"),
    ("瀏覽器開一般網址 → 安靜", "PreToolUse", "mcp__Claude_Browser__navigate", "", S1,
     {"tool_input": {"url": "https://docs.example.com/"}}, None),
    # 本地 command-hints.json：符合 match 提醒、符合 unless 安靜、同工作階段同 id 只提醒一次、壞正規式不出錯
    ("本地指令提醒：符合 → 提醒", "PreToolUse", "Bash", "sampledb-cli -uroot appdb -e 'SELECT 1'", S8, {}, "本機有兩個資料庫"),
    ("本地指令提醒：同工作階段第二次 → 安靜", "PreToolUse", "Bash", "sampledb-cli -uroot appdb", S8, {}, None),
    ("本地指令提醒：有 unless → 安靜", "PreToolUse", "PowerShell", "sampledb-cli --no-defaults -P3306", S9, {}, None),
    ("本地指令提醒：PowerShell 也會提醒", "PreToolUse", "PowerShell", "sampledb-cli -uroot", S9, {}, "本機有兩個資料庫"),
    ("本地指令提醒：不符合 → 安靜", "PreToolUse", "Bash", "ls -la", S9, {}, None),
    # L-161 遠端重啟／重建容器前檢查
    ("遠端：ssh 直接 docker restart → 提醒", "PreToolUse", "PowerShell", "ssh.exe prod 'docker restart web'", S1, {}, "L-161"),
    ("遠端：scp 上傳含 docker restart 的 .sh 再 ssh 跑 → 提醒", "PreToolUse", "PowerShell",
     f"scp.exe \"{restart_sh}\" prod:/tmp/p.sh; ssh.exe prod 'bash /tmp/p.sh'", S1, {}, "L-161"),
    ("遠端：PowerShell 變數指到 .sh、上傳 .lf → 提醒", "PreToolUse", "PowerShell",
     f"$f=\"{recreate_sh}\"; scp.exe \"$f.lf\" prod:/tmp/u.sh; ssh.exe prod 'bash /tmp/u.sh'", S1, {}, "L-161"),
    ("遠端：腳本裡先跑 restart_precheck → 安靜", "PreToolUse", "PowerShell",
     f"scp.exe \"{checked_sh}\" prod:/tmp/c.sh; ssh.exe prod 'bash /tmp/c.sh'", S1, {}, None),
    ("遠端：只看 log（字串裡有 restart）→ 安靜", "PreToolUse", "PowerShell",
     f"scp.exe \"{readonly_sh}\" prod:/tmp/l.sh; ssh.exe prod 'bash /tmp/l.sh'", S1, {}, None),
    ("遠端：compose -f 夾選項再 up → 提醒", "PreToolUse", "PowerShell",
     "ssh.exe prod 'cd /opt/p && docker compose -f docker-compose.yml up -d web'", S1, {}, "L-161"),
    ("遠端：腳本用 $DC up -d（變數存 docker compose）→ 提醒", "PreToolUse", "PowerShell",
     f"scp.exe \"{dc_sh}\" prod:/tmp/d.sh; ssh.exe prod 'bash /tmp/d.sh'", S1, {}, "L-161"),
    ("執行後：測試輸出裡只是提到 UnicodeEncodeError cp1252 → 安靜", "PostToolUse", "PowerShell", "python -I t.py", S1,
     {"tool_response": {"stdout": "PASS 執行後：UnicodeEncodeError cp1252 → 提醒修法"}}, None),
    ("遠端：Bash 變數 S= 指到資料夾、\"$S/x.sh\" 上傳（$SCP 不能被 $S 換掉）→ 提醒", "PreToolUse", "Bash",
     f"S=\"{tmp}\"; SCP=/c/scp.exe; $SCP \"$S/dc.sh\" prod:/tmp/; /c/ssh.exe prod 'bash /tmp/dc.sh'", S1, {}, "L-161"),
    ("本機 docker compose up（沒有 ssh）→ 安靜", "PreToolUse", "PowerShell", "docker compose up -d db", S1, {}, None),
    ("本機 Bash 跑 docker restart（沒有 ssh）→ 安靜", "PreToolUse", "Bash", "docker restart n8n", S1, {}, None),
    # L-159 寫資料表前先列讀取者
    ("SQL：跑會寫表的 .sql、沒查過讀取者 → 提醒（列出表名）", "PreToolUse", "Bash", f"python -I db_local.py \"{write_sql}\"", S4, {}, "find_table_readers"),
    ("SQL：同一張表第二次 → 安靜（只提醒一次）", "PreToolUse", "Bash", f"python -I db_local.py \"{write_sql}\"", S4, {}, None),
    ("SQL：只有 SELECT 的 .sql → 安靜", "PreToolUse", "Bash", f"mysql appdb < \"{read_sql}\"", S5, {}, None),
    ("SQL：cat 看 .sql 內容（沒執行）→ 安靜", "PreToolUse", "Bash", f"cat \"{write_sql}\"", S5, {}, None),
    ("SQL：先跑 find_table_readers 查過 → 安靜", "PreToolUse", "Bash",
     "python -X utf8 -I find_table_readers.py C:/ws sample_table sample_table_result", S5, {}, None),
    ("SQL：查過的表再跑寫入 .sql → 安靜", "PreToolUse", "Bash", f"python -I db_local.py \"{write_sql}\"", S5, {}, None),
    ("SQL：暫存表 tmp_* 不算 → 安靜", "PreToolUse", "Bash", f"python -I db_local.py \"{tmp_sql}\"", S6, {}, None),
    # L-028 推送前提醒獨立驗收（每個工作階段只提醒一次）
    ("推送：git push → 提醒", "PreToolUse", "PowerShell", "git push origin main", S10, {}, "L-028"),
    ("推送：同工作階段第二次 → 安靜", "PreToolUse", "Bash", "git -C /x/repo push", S10, {}, None),
    ("推送：別的工作階段 git -C 路徑 push → 提醒", "PreToolUse", "Bash", "git -C /x/repo push -u origin dev", S11, {}, "L-028"),
    ("推送：git pull、git log 不算 → 安靜", "PreToolUse", "Bash", "git pull; git log --oneline pushed", S12, {}, None),
    # L-028 正式機換版前提醒：QA 退回後修好的版本要再驗（每個工作階段只提醒一次）
    ("換版：只跑 check → 安靜", "PreToolUse", "Bash", "python -I remote_run.py web /srv/d deploy.log '== 結果' 'bash deploy_x.sh check'", S028, {}, None),
    ("換版：退回舊版 → 安靜", "PreToolUse", "Bash", "python -I remote_run.py web /srv/d deploy.log '== 結果' 'bash deploy_x.sh rollback'", S028, {}, None),
    ("換版：只是看工具用法 → 安靜", "PreToolUse", "Bash", "sed -n 1,30p remote_run.py", S028, {}, None),
    ("換版：跑 go → 提醒", "PreToolUse", "Bash", "python -I remote_run.py web /srv/d deploy.log '== 結果' 'bash deploy_x.sh go'", S028, {}, "L-028"),
    ("換版：同工作階段第二次 → 安靜", "PreToolUse", "Bash", "python -I remote_run.py web /srv/d deploy.log '== 結果' 'bash deploy_x.sh go'", S028, {}, None),
    # L-072 臨時資料庫容器用 socket 判斷好了
    ("資料庫容器：腳本 mysqladmin ping 等好了 → 提醒", "PreToolUse", "Bash", f'bash "{db_ping_sh}"', S12, {}, "L-072"),
    ("資料庫容器：指令裡 select 1 沒帶 TCP → 提醒", "PreToolUse", "Bash",
     "docker run -d --name t -e MYSQL_ROOT_PASSWORD=x mariadb:10.3; until docker exec t mysql -uroot -px -e 'select 1'; do sleep 2; done",
     S12, {}, "L-072"),
    ("資料庫容器：用 --protocol=TCP → 安靜", "PreToolUse", "Bash", f'bash "{db_tcp_sh}"', S12, {}, None),
    ("資料庫容器：等第二次 ready for connections → 安靜", "PreToolUse", "Bash", f'bash "{db_logs_sh}"', S12, {}, None),
    ("資料庫容器：只有 mysqladmin ping、沒開容器 → 安靜", "PreToolUse", "Bash", "docker exec prod-db mysqladmin ping", S12, {}, None),
    # L-019 接管線後讀 $?（每個工作階段一次）
    ("管線結束碼：跑測試 | tail; echo $? → 提醒", "PreToolUse", "Bash", "npm run check 2>&1 | tail -5; echo \"exit $?\"", P1, {}, "L-019"),
    ("管線結束碼：同工作階段第二次 → 安靜", "PreToolUse", "Bash", "npm run check | tail -5; echo $?", P1, {}, None),
    ("管線結束碼：換行後 rc=$? → 提醒", "PreToolUse", "Bash", "node t.mjs | grep tests\nrc=$?", P2, {}, "L-019"),
    ("管線結束碼：有 pipefail → 安靜", "PreToolUse", "Bash", "set -o pipefail; npm run check | tail -5; echo $?", P3, {}, None),
    ("管線結束碼：先導到檔案再取 → 安靜", "PreToolUse", "Bash", "npm run check > out.txt 2>&1; echo $?; tail -5 out.txt", P3, {}, None),
    ("管線結束碼：管線後用 && 接別的指令才讀 → 安靜", "PreToolUse", "Bash", "git log | tail -2 && bash run.sh > o.txt; echo $?", P3, {}, None),
    ("管線結束碼：grep -q 本來就要看它的結束碼 → 安靜", "PreToolUse", "Bash", "git log | grep -q abc; echo $?", P3, {}, None),
    ("管線結束碼：管線後沒讀 $? → 安靜", "PreToolUse", "Bash", "git log | head -5; echo done", P3, {}, None),
    ("管線結束碼：寫進 .sh → 提醒", "PreToolUse", "Write", "", P4,
     {"tool_input": {"file_path": "C:/x/all.sh", "content": "node t.mjs | tail -3\necho $?\n"}}, "L-019"),
    # L-052 .ps1 把變數接給外部程式
    (".ps1：變數接 ssh 沒設編碼 → 提醒", "PreToolUse", "Write", "", P4,
     {"tool_input": {"file_path": "C:/x/a.ps1", "content": "$k = Read-Host\n$k | ssh box 'cat > k'\n"}}, "L-052"),
    (".ps1：開頭設了編碼 → 安靜", "PreToolUse", "Write", "", P4,
     {"tool_input": {"file_path": "C:/x/b.ps1", "content": "$OutputEncoding = New-Object System.Text.UTF8Encoding($false)\n$k | ssh box 'cat > k'\n"}}, None),
    (".ps1：變數接 cmdlet → 安靜", "PreToolUse", "Write", "", P4,
     {"tool_input": {"file_path": "C:/x/c.ps1", "content": "$rows | Select-Object -First 3\n# $k | ssh box\n"}}, None),
    # 用腳本寫回顧列
    ("回顧：.py 裡有 retro-log.md 和一列 → 提醒", "PreToolUse", "Write", "", P4,
     {"tool_input": {"file_path": "C:/tmp/add_row.py", "content": "p = 'x/retro-log.md'\nrow = '| 2026-01-05 | 甲 | 糾正 0 |'\n"}}, "不要用腳本寫"),
    ("回顧：.py 只讀 retro-log、沒有新列 → 安靜", "PreToolUse", "Write", "", P4,
     {"tool_input": {"file_path": "C:/tmp/count.py", "content": "print(open('x/retro-log.md').read().count('|'))\n"}}, None),
    ("回顧：.py 寫別的檔的列 → 安靜", "PreToolUse", "Write", "", P4,
     {"tool_input": {"file_path": "C:/tmp/add2.py", "content": "p = 'x/record.md'\nrow = '| 2026-01-05 | 甲 |'\n"}}, None),
    ("回顧：技能自己的測試腳本 → 安靜", "PreToolUse", "Write", "", P4,
     {"tool_input": {"file_path": "C:/s/scripts/test_x.py", "content": "f = 'retro-log.md'\nrow = '| 2026-01-05 | 甲 |'\n"}}, None),
    # L-122 pom 指定 Java 8／11，跑 mvnw 沒設 JAVA_HOME
    ("JDK：cd 到 Java 8 專案跑 mvnw test 沒設 JAVA_HOME → 提醒", "PreToolUse", "PowerShell", "cd j8app; .\\mvnw.cmd -q test", J1, {}, "L-122"),
    ("JDK：同一份 pom 第二次 → 安靜", "PreToolUse", "PowerShell", "cd j8app; .\\mvnw.cmd -q test", J1, {}, None),
    ("JDK：Bash -f 指 Java 11 的 pom、spring-boot:run → 提醒", "PreToolUse", "Bash", "./mvnw -f j11app/pom.xml spring-boot:run", J2, {}, "L-122"),
    ("JDK：有設 JAVA_HOME → 安靜", "PreToolUse", "PowerShell", "$env:JAVA_HOME='C:\\jdk8'; cd j8app; .\\mvnw.cmd test", J3, {}, None),
    ("JDK：Bash 指令前帶 JAVA_HOME= → 安靜", "PreToolUse", "Bash", "cd j8app && JAVA_HOME=/c/jdk8 ./mvnw test", J4, {}, None),
    ("JDK：專案本來就是 17 → 安靜", "PreToolUse", "PowerShell", "cd j17app; .\\mvnw.cmd test", J5, {}, None),
    ("JDK：mvnw 只是 dependency:tree → 安靜", "PreToolUse", "PowerShell", "cd j8app; .\\mvnw.cmd dependency:tree", J6, {}, None),
    ("推送：試推 --dry-run → 安靜", "PreToolUse", "Bash", "git push --dry-run origin main", str(uuid.uuid4()), {}, None),
    ("log 歸零：主機上 docker logs 數錯誤是 0 → 提醒", "PostToolUse", "Bash", "ssh.exe h \"docker logs --since 3h web 2>&1 | grep -c 'Access denied'\"", Z1,
     {"tool_response": {"stdout": "0\n", "stderr": ""}}, "L-062"),
    ("log 歸零：同一工作階段第二次 → 安靜", "PostToolUse", "Bash", "ssh.exe h 'docker logs web 2>&1 | grep -c Exception'", Z1,
     {"tool_response": {"stdout": "0\n", "stderr": ""}}, None),
    ("log 歸零：主機上 grep 再 wc -l → 提醒", "PostToolUse", "Bash", "ssh.exe h 'grep -i exception /x/catalina.out | wc -l'", str(uuid.uuid4()),
     {"tool_response": {"stdout": "0\n", "stderr": ""}}, "L-062"),
    ("log 歸零：本機測試的 log → 安靜", "PostToolUse", "Bash", "docker logs web 2>&1 | grep -c Exception", Z2,
     {"tool_response": {"stdout": "0\n", "stderr": ""}}, None),
    ("log 歸零：一行「標籤: 0」→ 提醒", "PostToolUse", "PowerShell", "ssh h 'echo err: $(grep -ci error /x/app.log)'", str(uuid.uuid4()),
     {"tool_response": {"stdout": "err: 0\n", "stderr": ""}}, "L-062"),
    ("log 歸零：樣式裡有 | → 提醒", "PostToolUse", "Bash", "ssh.exe h 'grep -cE \"WARN|ERROR\" /x/app.log'", str(uuid.uuid4()),
     {"tool_response": {"stdout": "  0\n", "stderr": ""}}, "L-062"),
    ("log 歸零：--count、zgrep → 提醒", "PostToolUse", "Bash", "ssh.exe h 'zgrep --count error /x/app.log.gz'", str(uuid.uuid4()),
     {"tool_response": {"stdout": "0\n", "stderr": ""}}, "L-062"),
    ("log 歸零：0 是結束碼 → 安靜", "PostToolUse", "Bash", "ssh.exe h 'grep -c error /x/app.log; echo rc=$?'", Z2,
     {"tool_response": {"stdout": "5\nrc=0\n", "stderr": ""}}, None),
    ("log 歸零：數到 10 → 安靜", "PostToolUse", "Bash", "ssh.exe h 'docker logs web 2>&1 | grep -c Exception'", Z2,
     {"tool_response": {"stdout": "10\n", "stderr": ""}}, None),
    ("log 歸零：數的不是 log → 安靜", "PostToolUse", "Bash", "ssh.exe h 'grep -c error /x/Main.java'", Z2,
     {"tool_response": {"stdout": "0\n", "stderr": ""}}, None),
    ("log 歸零：數的不是錯誤 → 安靜", "PostToolUse", "Bash", "ssh.exe h 'grep -c login /x/app.log; grep error /x/app.log'", Z2,
     {"tool_response": {"stdout": "0\n", "stderr": ""}}, None),
]
# 只在 Windows 成立的案例（PowerShell 反斜線路徑：macOS／Linux 的反斜線不是路徑分隔，找不到檔本來就不提醒）
WINDOWS_ONLY = {"執行前：PowerShell $env: 路徑 → 提醒", "對照組：PowerShell 變數 $d\\mutate.ps1 → 提醒"}
missing = WINDOWS_ONLY - {c[0] for c in cases}
fail = 1 if missing else 0
if missing:
    print("FAIL WINDOWS_ONLY 名單對不到案例：", sorted(missing))
skipped = 0
for name, ev, tool, cmd, sess, extra, want in cases:
    if os.name != "nt" and name in WINDOWS_ONLY:
        skipped += 1
        print("SKIP", name, "（只在 Windows 適用）")
        continue
    rc, ctx = run(ev, tool, cmd, sess, **extra)
    ok = rc == 0 and ((want is None and not ctx) or (want is not None and want in ctx))
    fail += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else f"→ {ctx[:120]!r}")
# ---- 寫回顧紀錄的當下：列出這個工作階段碰到的待驗證技能改動；每提醒一次記一筆命中（hook-hits.log）
import datetime  # noqa: E402


def _day(n):
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat()


with open(os.path.join(tmp, "skill-changelog.md"), "w", encoding="utf-8") as f:
    f.write("# 改版\n\n## 改版紀錄（最新在最上面）\n\n| 日期 | 改了什麼 | 問題 | 訊號 | 成效 |\n|---|---|---|---|---|\n"
            f"| {_day(4)} | 部署前檢查加一項 | 重啟後才掛 | 不再發生〔觸發：指令:sampledeploy-cli、L-036〕 | ⏳ 待驗證 |\n"
            f"| {_day(4)} | 已經有結論的那一列 | x | y〔觸發：指令:sampledeploy-cli〕 | ✅ 有效 |\n"
            f"| {_day(4)} | 沒寫觸發的那一列 | x | y | ⏳ 待驗證 |\n")
SV, SW = str(uuid.uuid4()), str(uuid.uuid4())
trans = os.path.join(tmp, "sess.jsonl")
with open(trans, "w", encoding="utf-8") as f:
    f.write(json.dumps({"uuid": "u1", "sessionId": SV, "isSidechain": False, "cwd": tmp, "type": "assistant",
                        "timestamp": datetime.datetime.now().astimezone().isoformat(),
                        "message": {"role": "assistant", "content": [
                            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "sampledeploy-cli up web"}}]}},
                       ensure_ascii=False, separators=(",", ":")) + "\n")
RETRO_EDIT = {"file_path": os.path.join(tmp, "retro-log.md"), "old_string": "a", "new_string": "b"}
HITS = os.path.join(tmp, "hook-hits.log")


def hit_lines():
    if not os.path.exists(HITS):
        return []
    with open(HITS, encoding="utf-8") as f:
        return f.read().splitlines()


extra_checks = []
rc, ctx = run("PreToolUse", "Edit", "", SV, tool_input=RETRO_EDIT, transcript_path=trans)
extra_checks.append(("寫回顧：這個工作階段碰到的待驗證改動 → 列出來",
                     rc == 0 and "1 列待驗證的技能改動" in ctx and "部署前檢查加一項" in ctx and "指令「sampledeploy-cli」 1 次" in ctx, ctx))
extra_checks.append(("寫回顧：已有結論的、沒寫觸發的不列", "已經有結論的那一列" not in ctx and "沒寫觸發的那一列" not in ctx, ctx))
extra_checks.append(("寫回顧：這則提醒本身不記命中（裡面的編號不是它的規則）", hit_lines() == [], hit_lines()))
rc, ctx = run("PreToolUse", "Edit", "", SV, tool_input=RETRO_EDIT, transcript_path=trans)
extra_checks.append(("寫回顧：同一列同一個工作階段只提一次", rc == 0 and not ctx, ctx))
rc, ctx = run("PreToolUse", "Edit", "", SW, tool_input=dict(RETRO_EDIT, file_path=os.path.join(tmp, "notes.md")), transcript_path=trans)
extra_checks.append(("改別的 .md → 安靜（對照組）", rc == 0 and not ctx, ctx))
rc, ctx = run("PreToolUse", "Edit", "", SW, tool_input=RETRO_EDIT)
extra_checks.append(("寫回顧但沒有工作階段紀錄檔 → 安靜", rc == 0 and not ctx, ctx))
# 命中紀錄：有工作階段紀錄檔才記；只記編號與常數名稱
rc, ctx = run("PreToolUse", "PowerShell", f'python "{bad}"', SW)
extra_checks.append(("命中紀錄：沒有工作階段紀錄檔（測試、回放）不記", "UTF-8" in ctx and hit_lines() == [], (ctx[:60], hit_lines())))
rc, ctx = run("PreToolUse", "PowerShell", f'python "{bad}"', SW, transcript_path=trans)
lines = hit_lines()
extra_checks.append(("命中紀錄：提醒一次記一筆（hook、編號 L-036、工作階段、常數名稱），不記訊息內容",
                     len(lines) == 1 and lines[0].split("\t")[1:4] == ["hint", "L-036", SW[:8]] and "FIX_036" in lines[0]
                     and "bad.py" not in lines[0], lines))
rc, ctx = run("PreToolUse", "Edit", "", SW, tool_input=RETRO_EDIT, transcript_path=trans)
extra_checks.append(("寫回顧：〔觸發〕寫的編號在這個工作階段被 hook 命中 → 也列出來", "hook 命中 L-036 1 次" in ctx, ctx))
# 寫回顧：新列的日期少了年份／不存在 → 提醒（這種列行動項與指標都數不到）；完整日期、趨勢表的區間、原本就有的列 → 不提醒
SD = str(uuid.uuid4())      # 每次跑都換：固定的代號第二次跑會吃到上一次留下的「這一列提過了」
ROW = "| {d} | 假專案／這一輪（小） | 糾正 0 | 無 | — | 完成 | |"
OLD_ROW = "| 2026-12-01 | 舊的一列 | x | y | z | 完成 | |"


def retro_new(d):
    return dict(RETRO_EDIT, old_string=OLD_ROW, new_string=ROW.format(d=d) + "\n" + OLD_ROW)


n0 = len(hit_lines())
rc, ctx = run("PreToolUse", "Edit", "", SD, tool_input=retro_new("12-13"), transcript_path=trans)
extra_checks.append(("寫回顧：新列的日期少了年份 → 提醒改成完整日期，跟待驗證清單合成一則",
                     rc == 0 and "「12-13」" in ctx and "完整的年-月-日" in ctx and "待驗證的技能改動" in ctx, ctx))
lines = hit_lines()
extra_checks.append(("寫回顧：日期提醒記一筆命中（只記日期那一則，不帶待驗證清單裡的編號）",
                     len(lines) == n0 + 1 and lines[-1].split("\t")[2:] == ["", SD[:8], "RETRO_DATE_HINT"], lines[-1:]))
rc, ctx = run("PreToolUse", "Edit", "", SD, tool_input=retro_new("2026-13-45"), transcript_path=trans)
extra_checks.append(("寫回顧：不存在的日期 → 提醒", rc == 0 and "「2026-13-45」" in ctx, ctx))
for label, tin in (("完整日期", retro_new("2026-12-13")),
                   ("趨勢表的區間", dict(RETRO_EDIT, old_string="x", new_string="| 2026-12-01～2026-12-07 | 59 | 0.4 | 0.1 | 36 | 54% |")),
                   ("原本就在檔案裡的列", dict(RETRO_EDIT, old_string=ROW.format(d="12-01") + "\n尾", new_string=ROW.format(d="12-01") + "\n尾巴"))):
    rc, ctx = run("PreToolUse", "Edit", "", SD, tool_input=tin, transcript_path=trans)
    extra_checks.append((f"寫回顧：{label} → 不提醒日期（對照組）", rc == 0 and "年-月-日" not in ctx, ctx))
# L-316：踩坑表規則層的格式（還開著的工作階段、別的裝置會照舊的五欄寫法加）
LF = os.path.join("x", "skills", "agile-crew", "references", "lessons-tech.md")
GOOD = "| L-900 | 什麼情況、要做什麼 | — | 0 |"
for label, tin, want in (
        ("照舊的五欄", {"file_path": LF, "old_string": GOOD, "new_string": GOOD + "\n| L-901 | 事 | — | 做法 | 0 |"}, "L-901 有 5 欄"),
        ("格子裡的管線沒跳脫", {"file_path": LF, "old_string": GOOD, "new_string": GOOD + "\n| L-901 | 用 `a | b` | — | 0 |"}, "L-901 有 5 欄"),
        ("寫成段落", {"file_path": LF, "old_string": "x", "new_string": "（L-901）要排程的先實跑"}, "寫成段落"),
        ("反斜線路徑", {"file_path": LF.replace("/", "\\"), "old_string": "x", "new_string": "| L-901 | 事 | — | 做法 | 0 |"}, "L-901 有 5 欄"),
        ("四欄寫對（對照組）", {"file_path": LF, "old_string": GOOD, "new_string": GOOD + "\n" + GOOD.replace("900", "901")}, ""),
        ("原本就在檔案裡的舊列（對照組）", {"file_path": LF, "old_string": "| L-901 | 事 | — | 做法 | 0 |", "new_string": "| L-901 | 事 | — | 做法 | 0 |\n" + GOOD}, ""),
        ("細節檔不管格式（對照組）", {"file_path": LF.replace("lessons-tech", "lesson-details"), "old_string": "x", "new_string": "| L-901 | a | b |"}, ""),
        ("別的專案的同名檔（對照組）", {"file_path": os.path.join("repo", "docs", "lessons-tech.md"), "old_string": "x", "new_string": "| L-901 | a | b |"}, "")):
    rc, ctx = run("PreToolUse", "Edit", "", str(uuid.uuid4()), tool_input=tin)
    extra_checks.append((f"踩坑表格式：{label} → " + ("提醒" if want else "安靜"), rc == 0 and ((want in ctx and "lesson-details.md" in ctx) if want else not ctx), ctx))
for name, ok, detail in extra_checks:
    fail += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else f"→ {detail!r}")

for bad_input in (b"", b"not json"):
    r = subprocess.run([sys.executable, "-I", HOOK], input=bad_input, capture_output=True)
    ok = r.returncode == 0 and not r.stdout
    fail += not ok
    print("PASS" if ok else "FAIL", "壞輸入安靜放行", bad_input)
if skipped:
    print(f"skipped: {skipped}（非 Windows，只在 Windows 適用的案例）")
print("failures:", fail)
sys.exit(1 if fail else 0)      # 有失敗結束碼就不是 0（L-046：只印 failures 的話，自動流程看不到失敗）
