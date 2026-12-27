"""pick_tests.py 的測試：在暫存資料夾建小 repo，看該挑的有沒有挑到、不該挑的有沒有多挑。
用法：python -X utf8 -I test_pick_tests.py（全部通過 exit 0）"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.environ.get("PICK_TESTS_SCRIPT") or os.path.join(HERE, "pick_tests.py")
spec = importlib.util.spec_from_file_location("src", SCRIPT)
src = importlib.util.module_from_spec(spec)
spec.loader.exec_module(src)
ROOT = tempfile.mkdtemp()
fail = 0


def check(name, got, want):
    global fail
    ok = got == want
    fail += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n     得到 {got}\n     應為 {want}"))


def repo(name, files):
    d = os.path.join(ROOT, name)
    os.makedirs(d)
    for p, t in files.items():
        os.makedirs(os.path.dirname(os.path.join(d, p)) or d, exist_ok=True)
        with open(os.path.join(d, p), "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    for a in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"], ["config", "core.autocrlf", "false"], ["add", "-A"], ["commit", "-qm", "init"]):
        subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
    return d


def picked(d, *files):
    return sorted(src.pick(d, list(files))[0])


web = repo("web", {
    "tsconfig.json": '{\n  // 註解\n  "compilerOptions": {"paths": {"@/*": ["./*"]},}\n}',
    "package.json": '{"devDependencies": {"vitest": "1"}}',
    "lib/price.ts": "export const price = 1",
    "lib/index.ts": "export * from './price'",
    "lib/other.ts": "export const other = 1",
    "lib/lazy.ts": "export const lazy = 1",
    "lib/alone.ts": "export const alone = 1",
    "components/card.tsx": "import { price } from '@/lib'\nexport const Card = () => price",
    "app/(shop)/items/[id]/page.tsx": "import { Card } from '@/components/card'\nexport default Card",
    "app/(shop)/items/[id]/edit/page.tsx": "import { other } from '@/lib/other'\nexport default () => other",
    "app/(shop)/cart/page.tsx": "const x = () => import('@/lib/lazy')\nexport default x",
    "app/api/notes/route.ts": "import { db } from '../../../lib/db'\nexport const POST = () => db.rpc('save_note')",
    "lib/db.ts": "export const db = { rpc: (n: string) => n }",
    "types/database.ts": "export type T = { save_note: 1 }",
    "supabase/migrations/001_a.sql": "create or replace function public.save_note() returns void as $$ $$;",
    "docs/a.md": "x",
    "tests/unit/price.test.ts": "import { price } from '@/lib/price'",
    "tests/unit/card.test.ts": "import { Card } from '../../components/card'",
    "tests/unit/other.test.ts": "import { other } from '@/lib/other'",
    "tests/unit/nav.test.ts": "expect(nav).toContain('/items/1')",
    "tests/unit/source.test.ts": "import { readFileSync } from 'fs'\nreadFileSync('lib/alone.ts')",
    "tests/integration/note.integration.test.ts": "await sb.rpc('save_note')",
    "tests/integration/types.integration.test.ts": "import type { T } from '@/types/database'",
    "tests/e2e/item.spec.ts": "import { test } from '@playwright/test'\nawait page.goto(`/items/${id}`)",
    "tests/e2e/edit.spec.ts": "import { test } from '@playwright/test'\nawait page.goto(`/items/${id}/edit`)",
    "tests/e2e/cart.spec.ts": "import { test } from '@playwright/test'\nawait page.goto('/cart?x=1')",
    "tests/e2e/api.spec.ts": "import { test } from '@playwright/test'\nawait page.request.post('/api/notes')",
})
check("經過 index 與別名，一路找到單元測試、頁面、流程測試", picked(web, "lib/price.ts"),
      ["tests/e2e/item.spec.ts", "tests/unit/card.test.ts", "tests/unit/price.test.ts"])
check("只影響編輯頁：不挑內頁的流程測試", picked(web, "lib/other.ts"), ["tests/e2e/edit.spec.ts", "tests/unit/other.test.ts"])
check("動態 import 也算；網址帶參數也對得上", picked(web, "lib/lazy.ts"), ["tests/e2e/cart.spec.ts"])
check("用讀檔方式檢查原始碼的測試", picked(web, "lib/alone.ts"), ["tests/unit/source.test.ts"])
check("SQL 函式：直接呼叫的測試＋經過程式的流程測試；不從型別檔全選", picked(web, "supabase/migrations/001_a.sql"),
      ["tests/e2e/api.spec.ts", "tests/integration/note.integration.test.ts"])
check("測試檔自己有改", picked(web, "tests/unit/nav.test.ts"), ["tests/unit/nav.test.ts"])
check("改設定檔 → 全部重跑", src.pick(web, ["package.json"])[2], ["package.json"])
check("文件不列成沒有測試", src.pick(web, ["docs/a.md"])[3], [])
with open(os.path.join(web, "lib", "new.ts"), "w", encoding="utf-8") as f:
    f.write("export const n = 1")
check("新檔沒有測試 → 列出來", src.pick(web, ["lib/new.ts", "lib/price.ts"])[3], ["lib/new.ts"])
os.remove(os.path.join(web, "lib", "alone.ts"))
check("刪掉的檔：還讀它的測試要跑", picked(web, "lib/alone.ts"), ["tests/unit/source.test.ts"])

py = repo("py", {
    "app/__init__.py": "", "app/core.py": "X = 1", "app/svc.py": "from .core import X", "app/view.py": "from app import svc\n" "@bp.route('/report/<id>')\ndef r(): pass",
    "tests/test_svc.py": "from app.svc import X", "tests/test_view.py": "from flask.testing import x\nr = app.test_client()\nr.get('/report/1')", "tests/test_none.py": "import os",
})
check("Python 相對 import、套件 import、路由字串", picked(py, "app/core.py"), ["tests/test_svc.py", "tests/test_view.py"])

java = repo("java", {
    "pom.xml": "<x/>",
    "src/main/java/com/a/Fee.java": "package com.a; public class Fee {}",
    "src/main/java/com/a/Pay.java": "package com.a; class Pay { Fee f; }",
    "src/main/java/com/b/Fee.java": "package com.b; public class Fee {}",
    "src/test/java/com/a/PayTest.java": "package com.a; class PayTest { Pay p; }",
    "src/test/java/com/b/FeeTest.java": "package com.b; class FeeTest { Fee f; }",
})
check("Java 同套件引用；同名類別不混在一起", picked(java, "src/main/java/com/a/Fee.java"), ["src/test/java/com/a/PayTest.java"])


def cli(*a):
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", SCRIPT, *a], capture_output=True)
    return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")


rc, out = cli(web, "--files", "lib/price.ts")
check("指令列：給得出可以直接貼的指令", (rc, "npx vitest run tests/unit/card.test.ts tests/unit/price.test.ts" in out, "npx playwright test tests/e2e/item.spec.ts" in out), (0, True, True))
rc, out = cli(web)
check("沒給參數：看沒 commit 的改動（含新檔、刪檔）", (rc, "改到 2 個檔" in out, "lib/new.ts" in out), (0, True, True))
rc, out = cli(ROOT)
check("不是 git repo → 結束碼 2", rc, 2)
rc, out = cli(web, "--base", "no-such-ref")
check("ref 打錯 → 結束碼 2，不當成沒有改動", rc, 2)


# ── 獨立驗收找到的：會漏掉、卻看起來像「不用跑」的情況 ──
def git(d, *a):
    subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)


gap = repo("gap", {
    "package.json": '{"devDependencies": {"vitest": "1"}}',
    "app/docs/page.tsx": "export default () => 1",
    "app/globals.css": "a{}",
    "app/start/page.tsx": "import '../globals.css'\nexport default () => <img src='/logo.svg' />",
    "app/docs/pic.png": "x", "lib/card.css": "a{}", "lib/card.tsx": "import './card.css'\nexport const Card = 1", "tests/unit/card.test.ts": "import { Card } from '../../lib/card'",
    "public/logo.svg": "<svg/>", "public/robots.txt": "x", "docs/pic.png": "x", "README.md": "x",
    "lib/a.ts": "export const a = 1", "lib/b.ts": "export const b = 1",
    "lib/client.ts": "export const call = () => 1",
    "lib/sync.ts": "import { call } from './client'\nexport const sync = () => call()",
    "lib/part.ts": "export const x = 1",
    "lib/tags.ts": "export const q = (sb) => sb.from('tags')",
    "db/002.sql": "create table public.orders_log (id int);\ncreate or replace function public.make_order() returns void as $$ insert into audit_rows values (1) $$ language sql;\n"
                  "insert into role_rights (role) values ('x');\nalter table public.tags add column n int;",
    "db/003.sql": "create index i on zzz (id);",
    "tests/unit/a.test.ts": "import { a } from '../../lib/a'",
    "tests/unit/b.test.ts": "import { b } from '../../lib/b'",
    "tests/unit/sync.test.ts": "import { sync } from '../../lib/sync'\nvi.mock('../../lib/client', () => ({ call: vi.fn() }))",
    "tests/unit/part.test.ts": "import { x } from '../../lib/part'\nvi.mock('../../lib/part', async (importOriginal) => ({ ...(await importOriginal()) }))",
    "tests/unit/order.test.ts": "expect(rpc).toHaveBeenCalledWith('make_order')",
    "tests/integration/order.integration.test.ts": "await sb.from('orders_log')",
    "tests/e2e/start.spec.ts": "import { test } from '@playwright/test'\nawait page.goto('/start')",
    "app/(shop)/[id]/x.test.ts": "import { b } from '../../../lib/b'",
})


def bare(*files):
    return src.pick(gap, list(files))[3]


check("網站自己有一頁叫 docs：不當成文件", bare("app/docs/page.tsx", "app/docs/pic.png"), ["app/docs/page.tsx", "app/docs/pic.png"])
check("最外層的 docs/、README 才是文件", bare("docs/pic.png", "README.md"), [])
check("公開的圖片與文字檔要列出來", [x.split("（")[0] for x in bare("public/logo.svg", "public/robots.txt")], ["public/logo.svg", "public/robots.txt"])
check("圖片、樣式：會用到的頁面照樣挑流程測試", (picked(gap, "public/logo.svg"), picked(gap, "app/globals.css")), (["tests/e2e/start.spec.ts"], ["tests/e2e/start.spec.ts"]))
check("樣式有測試經過，還是列出來（測試看不出好不好看）", (len(bare("app/globals.css")), len(bare("lib/card.css"))), (1, 1))
check("被換成假的：測試照跑，但不算有測到", (picked(gap, "lib/client.ts"), [x.split("（")[0] for x in bare("lib/client.ts")]), (["tests/unit/sync.test.ts"], ["lib/client.ts"]))
check("換成假的那支測試，自己要測的檔算有測到", bare("lib/sync.ts"), [])
check("只換掉一部分（importOriginal）算有測到", bare("lib/part.ts"), [])
out = bare("db/002.sql")
check("SQL：列得出哪幾個名稱沒有測試（函式只有單元測試提到、改資料的表、短的表名）", (len(out), [n for n in ("make_order", "role_rights", "tags", "orders_log", "audit_rows") if n in out[0]]), (1, ["make_order", "role_rights", "tags"]))
check("SQL：抓不到名稱就整檔列出來", bare("db/003.sql"), ["db/003.sql"])

rc, out = cli(gap, "--files", "lib/b.ts")
check("路徑有括號、方括號：指令加引號", (rc, "'app/(shop)/[id]/x.test.ts'" in out), (0, True))
rc, out = cli(gap, "--files", "lib/typo.ts")
check("--files 打錯 → 結束碼 2，不當成碰不到", (rc, "找不到" in out), (2, True))
with open(os.path.join(gap, "lib", "a.ts"), "a", encoding="utf-8") as f:
    f.write("\n// 改")
rc, out = cli(gap)
rc2, out2 = cli(os.path.join(gap, "lib"))
check("從子資料夾跑，結果跟從最外層跑一樣", (rc, rc2, out == out2, "tests/unit/a.test.ts" in out2), (0, 0, True, True))
rc, out = cli(os.path.join(gap, "lib"), "--files", "a.ts")
check("--files 可以相對於給的資料夾", (rc, "tests/unit/a.test.ts" in out), (0, True))
git(gap, "checkout", "--", ".")
git(gap, "mv", "lib/a.ts", "lib/a2.ts")
git(gap, "rm", "-q", "lib/b.ts")
rc, out = cli(gap)
check("改名、刪掉：還 import 舊檔的測試要跑（沒 commit）", (rc, "tests/unit/a.test.ts" in out, "tests/unit/b.test.ts" in out), (0, True, True))
git(gap, "commit", "-qm", "mv")
rc, out = cli(gap, "--commit", "HEAD")
check("改名、刪掉：還 import 舊檔的測試要跑（--commit）", (rc, "tests/unit/a.test.ts" in out, "tests/unit/b.test.ts" in out), (0, True, True))
none = repo("none", {"src/a.ts": "export const a = 1"})
with open(os.path.join(none, "src", "a.ts"), "a", encoding="utf-8") as f:
    f.write("\n//")
rc, out = cli(none)
check("認不出任何測試檔 → 結束碼 2，改動照樣列出來", (rc, "src/a.ts" in out, "認不出" in out), (2, True, True))

shutil.rmtree(ROOT, ignore_errors=True)
print(f"failures: {fail}")
sys.exit(1 if fail else 0)
