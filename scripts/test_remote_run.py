"""remote_run.py 的參數檢查測試：Git Bash 改寫過的路徑要在連線前停下（L-162）。

python -X utf8 -I ~/.claude/skills/agile-crew/scripts/test_remote_run.py
只測連線前的檢查：會擋的情況在 ssh 之前就結束；不該擋的情況用不存在的主機別名＋逾時，只確認沒印出擋下的訊息。
"""
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "remote_run.py")
fail = 0


def run(args, timeout=20):
    try:
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", SCRIPT] + args, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"") + (e.stderr or b"")
        return None, out.decode("utf-8", "replace") if isinstance(out, bytes) else out


def check(name, cond):
    global fail
    if cond:
        print("PASS", name)
    else:
        fail += 1
        print("FAIL", name)


# 該擋：工作資料夾、指令被改寫
rc, out = run(["nohost", "C:/Program Files/Git/opt/app", "x.log", "END", "echo hi"])
check("工作資料夾被改寫要擋", rc not in (0, None) and "MSYS_NO_PATHCONV" in out)
rc, out = run(["nohost", "/tmp", "x.log", "END", "bash C:/Program Files/Git/opt/run.sh"])
check("指令裡的路徑被改寫要擋", rc not in (0, None) and "MSYS_NO_PATHCONV" in out)
rc, out = run(["nohost", "D:\\Git\\opt", "x.log", "END", "ls"])
check("別的磁碟、反斜線也要擋", rc not in (0, None) and "MSYS_NO_PATHCONV" in out)

# 不該擋：正常的 Linux 路徑（之後會去連線，主機不存在，只看沒有擋下訊息；最多等 timeout）
rc, out = run(["nohost-for-test.invalid", "/opt/app", "x.log", "END", "echo hi"], timeout=4)
check("正常路徑不擋", "MSYS_NO_PATHCONV" not in (out or ""))
rc, out = run(["nohost-for-test.invalid", "/opt/app", "x.log", "END", "cp C:/data/a.txt ."], timeout=4)
check("一般 Windows 路徑（不是 Git 資料夾）不擋", "MSYS_NO_PATHCONV" not in (out or ""))
rc, out = run(["nohost-for-test.invalid", "/opt/app", "x.log", "END", "docker cp web:/git/conf ."], timeout=4)
check("容器路徑 web:/git/ 不擋", "MSYS_NO_PATHCONV" not in (out or ""))
rc, out = run(["nohost", "/tmp", "x.log", "END", "ls 'D:/Git/opt'"])
check("引號裡被改寫的路徑照擋", rc not in (0, None) and "MSYS_NO_PATHCONV" in out)

rc, out = run(["nohost", "/tmp", "x.log", "END", "docker run -vC:/Program Files/Git/x:/y img"])
check("選項黏著被改寫的路徑照擋", rc not in (0, None) and "MSYS_NO_PATHCONV" in out)
print("failures:", fail)
sys.exit(1 if fail else 0)
