"""same_rule_check.py 的測試：在暫存資料夾建 git repo，模擬「只改一處」與各種不該報的情況。
用法：python -X utf8 -I test_same_rule_check.py（全部通過 exit 0）"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("src", os.environ.get("SAME_RULE_SCRIPT") or os.path.join(HERE, "same_rule_check.py"))
src = importlib.util.module_from_spec(spec)
spec.loader.exec_module(src)

ROOT = tempfile.mkdtemp()
fail = 0


def git(repo, *a):
    subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True)


def repo(name, files):
    d = os.path.join(ROOT, name)
    os.makedirs(d)
    git(d, "init", "-q")
    git(d, "config", "user.email", "t@example.com")
    git(d, "config", "user.name", "t")
    git(d, "config", "core.autocrlf", "false")
    write(d, files)
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "init")
    return d


def nothing(fn):
    """fn 丟出 NothingToCheck（這次沒有可以比對的改動）→ True。"""
    try:
        fn()
    except src.NothingToCheck:
        return True
    return False


def write(d, files):
    for rel, text in files.items():
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(text)


def expect(name, got, want):
    global fail
    ok = got == want
    fail += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else f"→ got {got!r}, want {want!r}")


LIST = '<li>\n  <span class="price">{{ item.price * 0.9 }}</span>\n  <span class="tag">限時優惠中</span>\n</li>\n'
DETAIL = '<div>\n  <span class="price">{{ item.price * 0.9 }}</span>\n  <p class="tag">限時優惠中</p>\n</div>\n'
SVC = ("class Svc {\n  List<Row> byCode(String code) {\n    return dao.find(\"select * from course where code = ?\", code);\n  }\n"
       "  List<Row> byCode2(String code) {\n    return dao.find(\"select * from course where code = ?\", code);\n  }\n}\n")
BASE = {"web/list.html": LIST, "web/detail.html": DETAIL, "src/Svc.java": SVC,
        "src/Rate.java": "class Rate { double discountRate = 0.9; }\n", "src/Use.java": "class Use { double p(Rate r) { return r.discountRate * 100; } }\n",
        "tests/test_list.py": "assert '{{ item.price * 0.9 }}' in html\n", "README.md": "# demo\n"}

try:
    # 1. 列表改折後價，內頁同一行沒改（L-001 原型）
    d = repo("price", BASE)
    write(d, {"web/list.html": LIST.replace("* 0.9", "* 0.85")})
    same, left, _ = src.check(d)
    expect("列表改折後價：內頁同一行列在 ①", [s[0] for s in same], ["web/detail.html:2"])
    expect("列表改折後價：測試檔裡的同一行不列", any("tests/" in s[0] for s in same), False)
    expect("列表改折後價：數字 0.9 列在 ②（Rate.java 也有 0.9）", sorted(l[0] for l in left if l[0] == "0.9"), ["0.9"])
    expect("命令列：有找到 exit 1", src.main([d]), 1)

    # 2. 兩處一起改 → 不報
    write(d, {"web/detail.html": DETAIL.replace("* 0.9", "* 0.85")})
    same, left, _ = src.check(d)
    expect("列表、內頁一起改：① 沒有", same, [])

    # 3. 只在一個查詢方法加條件（後端版）
    d = repo("query", BASE)
    write(d, {"src/Svc.java": SVC.replace("where code = ?\", code);\n  }\n  List<Row> byCode2",
                                         "where code = ? and code <> ''\", code);\n  }\n  List<Row> byCode2", 1)})
    same, left, _ = src.check(d)
    expect("只改一個查詢方法：另一個方法列在 ①", [s[0] for s in same], ["src/Svc.java:6"])

    # 4. 改名：discountRate 改掉，別的檔還在用
    d = repo("rename", BASE)
    write(d, {"src/Rate.java": "class Rate { double memberRate = 0.9; }\n"})
    same, left, _ = src.check(d)
    expect("改名：舊名稱在 Use.java 列在 ②", [(l[0], l[2]) for l in left if l[0] == "discountRate"], [("discountRate", ["src/Use.java:1"])])

    # 5. 文案：列表的中文字改了，內頁還是舊字
    d = repo("copy", BASE)
    write(d, {"web/list.html": LIST.replace("限時優惠中", "優惠進行中")})
    same, left, _ = src.check(d)
    expect("文案：舊中文字在內頁列在 ②", [(l[0], l[2]) for l in left if l[0] == "限時優惠中"], [("限時優惠中", ["web/detail.html:3"])])

    # 6. 不該報：舊寫法別處沒有、整行搬位置、只改註解、只改測試檔
    d = repo("quiet", BASE)
    write(d, {"README.md": "# demo project\n"})
    expect("舊寫法別處沒有：都不報", src.check(d)[:2], ([], []))
    write(d, {"README.md": "# demo\n", "web/list.html": '<li>\n  <span class="tag">限時優惠中</span>\n  <span class="price">{{ item.price * 0.9 }}</span>\n</li>\n'})
    expect("整行搬位置：① 不報", src.check(d)[0], [])
    git(d, "checkout", "--", ".")
    write(d, {"tests/test_list.py": "assert '{{ item.price * 0.85 }}' in html\n"})
    expect("只改測試檔：當成沒有可以比對的（不是「檢查過沒問題」）", nothing(lambda: src.check(d)), True)
    expect("命令列：沒有可以比對的 exit 0", src.main([d]), 0)
    # 第三方套件裡碰巧同名不列
    d = repo("vendor", dict(BASE, **{"static/vendor/font-awesome/css/font-awesome.css": ".fa-database:before { content: '0.9' }\n",
                                     "static/js/jquery-3.6.0.js": "var x = item.price * 0.9;\n",
                                     "src/main/java/com/acme/vendor/VendorDao.java": "double r = 0.9;\n"}))
    write(d, {"web/list.html": LIST.replace("* 0.9", "* 0.85")})
    left_files = [h for _t, _f, hits in src.check(d)[1] for h in hits]
    expect("第三方套件（vendor／jquery）裡的同名不列", [h for h in left_files if "static/" in h and ("vendor" in h or "jquery" in h)], [])
    expect("自己的 Java 套件 com/acme/vendor/ 照列", any("VendorDao.java" in h for h in left_files), True)

    # 7. --staged 只看暫存區、--commit 看那個 commit
    d = repo("modes", BASE)
    write(d, {"web/list.html": LIST.replace("* 0.9", "* 0.85")})
    expect("--staged：還沒 add 就說「暫存區沒有」", nothing(lambda: src.check(d, "staged")), True)
    git(d, "add", "web/list.html")
    expect("--staged：add 之後列出內頁", [s[0] for s in src.check(d, "staged")[0]], ["web/detail.html:2"])
    git(d, "commit", "-q", "-m", "list only")
    sha = subprocess.run(["git", "-C", d, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    expect("--commit：那個 commit 只改列表，列出內頁", [s[0] for s in src.check(d, "commit", sha)[0]], ["web/detail.html:2"])

    # 8. 樣板行：同一行別處超過 5 處都有，不算漏改
    boiler = {f"src/C{i}.java": f'class C{i} {{\n  String go() {{\n    return "admin/toPath";\n  }}\n}}\n' for i in range(7)}
    d = repo("boiler", boiler)
    write(d, {"src/C0.java": 'class C0 {\n  String go() {\n    return "admin/home";\n  }\n}\n'})
    same, left, common = src.check(d)
    expect("樣板行（別處 6 處都有）：① 不列", same, [])
    expect("樣板行：放進太常見略過", any("admin/toPath" in c for c in common), True)

    # 9. 不是 git repo
    expect("不是 git repo：exit 2", src.main([ROOT]), 2)
finally:
    shutil.rmtree(ROOT, ignore_errors=True)

print("failures:", fail)
sys.exit(1 if fail else 0)
