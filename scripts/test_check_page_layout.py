"""check_page_layout.py 的測試：用暫存的本機 HTML（file://）跑，該過的要過、該抓的要抓。
沒有 playwright 或 Edge 的機器：印 SKIP、failures: 0。"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_page_layout.py")
try:
    import playwright  # noqa: F401
except ImportError:
    print("SKIP 沒有安裝 playwright")
    print("failures: 0")
    sys.exit(0)

HEAD = '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' \
       '<style>body{margin:0;font:16px sans-serif} table{border-collapse:collapse}</style></head><body>'
PAGES = {
    # 正常頁：寬表格放在自己會左右捲的容器裡，不算撐破整頁
    "good": HEAD + '<h1>名單</h1><div style="overflow-x:auto"><table style="width:900px"><tr><td>王小明</td>'
                   '<td>錄取-同意報到</td></tr></table></div><p>說明</p></body></html>',
    # 撐破：固定 600px 的區塊在 375 寬超出視窗
    "wide": HEAD + '<div class="banner" style="width:600px">很寬的橫幅</div></body></html>',
    # 一字一行：狀態欄被壓到 20px
    "squeeze": HEAD + '<table style="width:100%"><tr><td>王小明</td><td style="width:20px;max-width:20px">錄取同意報到</td>'
                      '<td style="width:95%">備註</td></tr></table></body></html>',
}
tmp = Path(tempfile.mkdtemp())
urls = {}
for name, html in PAGES.items():
    f = tmp / f"{name}.html"
    f.write_text(html, encoding="utf-8")
    urls[name] = f.as_uri()


def run(*args):
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", SCRIPT, *args], capture_output=True, timeout=180)
    return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")


rc, out = run(urls["good"], "--widths", "375,1280")
if "Executable doesn't exist" in out or "msedge" in out and rc not in (0, 1):
    print("SKIP 這台沒有 Edge：", out.strip().splitlines()[-1][:120])
    print("failures: 0")
    sys.exit(0)

cases = [
    ("正常頁（寬表格在可捲容器裡）要過", (urls["good"], "--widths", "375,1280"), 0, ["RESULT PASS"], ["超出："]),
    ("固定寬區塊在 375 撐破要抓", (urls["wide"], "--widths", "375"), 1, ["整頁被撐寬", "超出： div.banner"], []),
    ("同一頁 1280 不該報", (urls["wide"], "--widths", "1280"), 0, ["RESULT PASS"], []),
    ("1280 表格一字一行要抓", (urls["squeeze"], "--widths", "1280"), 1, ["表格格子一字一行", "錄取同意報到"], []),
    ("手機寬的一字一行只列出不算失敗", (urls["squeeze"], "--widths", "375", "--table-widths", "1280"), 0,
     ["只列出、不算失敗"], ["RESULT FAIL"]),
    ("--scope 沒抓到要失敗", (urls["good"], "--widths", "1280", "--scope", "#nope"), 1, ["沒抓到"], []),
]
fail = 0
for title, args, want_rc, must, mustnot in [(c[0], c[1], c[2], c[3], c[4]) for c in cases]:
    rc, out = run(*args)
    ok = rc == want_rc and all(m in out for m in must) and not any(m in out for m in mustnot)
    fail += not ok
    print("PASS" if ok else "FAIL", title, f"(rc={rc})")
    if not ok:
        print(out)
print("failures:", fail)
sys.exit(1 if fail else 0)
