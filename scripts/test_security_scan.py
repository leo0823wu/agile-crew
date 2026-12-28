"""security_scan.py 的測試：每條規則一個該報、一個不該報的案例，加上 diff／暫存區／全專案三種範圍、不印值、本地規則。

用法：python -X utf8 -I ~/.claude/skills/agile-crew/scripts/test_security_scan.py
測試素材裡的假金鑰都在行尾加了 security-scan: ignore（不然 commit 前的機密檢查會擋這支測試本身）；
平台 token 用字串拼起來，避免被 GitHub 當成真的 token。
security-scan: ignore-file 這支是掃描規則的測試素材，裡面全是假值
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "security_scan.py")
spec = importlib.util.spec_from_file_location("security_scan", SCRIPT)
ss = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ss)

failures = 0


def check(name, ok, detail=""):
    global failures
    if ok:
        print(f"ok   {name}")
    else:
        failures += 1
        print(f"FAIL {name} {detail}")


def types(rel, text):
    return [(t, i) for _, t, i in ss.scan_text(rel, text, rules=ss.RULES)]


AKIA = "AKIA" + "ABCDEFGHIJKLMNOP"
GHP = "ghp" + "_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
PRIV = "-----BEGIN " + "RSA PRIVATE KEY-----"
PW = "Abc" + "12345"          # 假密碼，拼起來避免整行看起來像寫死的密碼

# (說明, 檔名, 內容, 該報的類型；None＝這一段完全不該有任何命中)
CASES = [
    ("私鑰：報", "certs/a.pem", PRIV + "\nMIIE\n", "私鑰內容"),
    ("私鑰：憑證不報", "certs/a.pem", "-----BEGIN CERTIFICATE-----\nMIIE\n", None),
    ("平台金鑰：AWS 報", "a.js", f'const k = "{AKIA}";\n', "雲端／平台金鑰（固定格式的 token）"),
    ("平台金鑰：GitHub 報", "deploy.sh", f"TOKEN={GHP}\n", "雲端／平台金鑰（固定格式的 token）"),
    ("平台金鑰：太短不報", "a.js", 'const k = "AKIA123";\n', None),
    ("fetch 的 credentials 設定不報", "a.html", "fetch('/x', { credentials: 'same-origin', cache: 'no-store' })\n", None),
    ("credentials 放真的值：報", "a.js", f"const c = {{ credentials: '{PW}xyz' }};\n", "金鑰／密碼寫死"),
    ("JWT：signWith 字串報", "J.java", f'Jwts.builder().signWith(SignatureAlgorithm.HS256, "{PW}xyzzy");\n', "JWT 簽章金鑰寫死"),
    ("JWT：signWith 變數不報", "J.java", 'Jwts.builder().signWith(key).setSubject("someone-subject");\n', None),
    ("設定檔：明碼報", "application.properties", f"spring.datasource.password={PW}\n", "設定檔內有明碼密碼或金鑰"),
    ("設定檔：環境變數不報", "application.properties", "spring.datasource.password=${DB_PASSWORD}\n", None),
    ("設定檔：純數字密碼報（監控頁）", "application.properties", "spring.datasource.druid.stat-view-servlet.login-password=12345678\n", "設定檔內有明碼密碼或金鑰"),
    ("設定檔：jwt.expire 數字不報", "application.properties", "jwt.expire=86400\njwt.header=Authorization\n", None),
    ("設定檔：${X:預設值} 報", "application.yml", f"spring:\n  datasource:\n    password: ${{DB_PW:{PW}}}\n", "設定檔內有明碼密碼或金鑰"),
    ("設定檔：註解掉的密碼也報", "application.properties", f"#spring.datasource.password={PW}\n", "設定檔內有明碼密碼或金鑰"),
    ("設定檔：YAML 巢狀明碼報", "application.yml", f"spring:\n  datasource:\n    password: {PW}\n", "設定檔內有明碼密碼或金鑰"),
    ("設定檔：YAML 環境變數不報", "application.yml", "spring:\n  datasource:\n    password: ${DB_PW}\n", None),
    ("設定檔：範例值不報", "app.env.example", "DB_PASSWORD=change-me\nAPI_KEY=<填這裡>\n", None),
    ("程式：常數金鑰報", "A.java", f'private static final String AES_KEY = "{PW}xyz";\n', "金鑰／密碼寫死"),
    ("程式：只叫 KEY 的常數也報", "A.java", f'private final String KEY = "{PW}xyz";\n', "金鑰／密碼寫死"),
    ("程式：JSON 密碼報", "appsettings.json", f'  "Password": "{PW}xyz",\n', "金鑰／密碼寫死"),
    ("程式：Spring XML 屬性報", "beans.xml", f'<property name="password" value="{PW}"/>\n', "金鑰／密碼寫死"),
    ("程式：讀參數不報", "A.java", 'String password = request.getParameter("password");\n', None),
    ("程式：JS 物件 key 不報", "icons.js", "var map = { key: 'arrows-alt', other: 'abcdefg' };\n", None),
    ("程式：密碼規則常數不報", "A.java", 'static final String PASSWORD_PATTERN = "^(?=.*[0-9]).{8,}$";\n', None),
    ("程式：中文標籤不報", "zh.js", 'password: "請輸入您的密碼",\n', None),
    ("連線字串：Password= 報", "Db.cs", f'var cs = "Server=db;User Id=sa;Password={PW};";\n', "連線字串或網址帶密碼"),
    ("連線字串：網址帳密報", "db.py", f'URL = "mysql://root:{PW}@db/x"\n', "連線字串或網址帶密碼"),
    ("連線字串：變數宣告不報", "A.java", "String password = (String) authentication.getCredentials();\n", None),
    ("連線字串：網址用環境變數不報", "db.py", 'URL = "mysql://root:${DB_PW}@db/x"\n', None),
    ("匯出檔：dump 報一次", "backup/dump.sql", "-- MySQL dump 10.13\n/*!40101 SET NAMES utf8 */;\n/*!40101 SET X */;\n", "資料庫匯出檔"),
    ("匯出檔：migration 不報", "db/V1__init.sql", "CREATE TABLE x (id int);\nINSERT INTO x VALUES (1);\n", None),
    ("免登入：anyRequest().permitAll 報", "Sec.java", "http.authorizeRequests().anyRequest().permitAll();\n", "所有請求都免登入（anyRequest().permitAll）"),
    ("免登入：anyRequest().authenticated 不報", "Sec.java", "http.authorizeRequests().anyRequest().authenticated();\n", None),
    ("監控：Druid 開著報", "application.properties", "spring.datasource.druid.stat-view-servlet.enabled=true\n", "Druid 監控頁開著（正式環境關掉或只給本機）"),
    ("監控：Druid YAML 巢狀報", "application.yml", "spring:\n  datasource:\n    druid:\n      stat-view-servlet:\n        enabled: true\n", "Druid 監控頁開著（正式環境關掉或只給本機）"),
    ("監控：Druid 關著不報", "application.properties", "spring.datasource.druid.stat-view-servlet.enabled=false\n", None),
    ("監控：actuator 全開報", "application.properties", "management.endpoints.web.exposure.include=*\n", "actuator 端點全開"),
    ("監控：actuator 只開 health 不報", "application.properties", "management.endpoints.web.exposure.include=health,info\n", None),
    ("監控：actuator 關登入報", "application.properties", "management.security.enabled=false\n", "actuator 關掉登入檢查"),
    ("監控：actuator 開登入不報", "application.properties", "management.security.enabled=true\n", None),
    ("監控：h2-console YAML 報", "application.yml", "spring:\n  h2:\n    console:\n      enabled: true\n", "h2-console 開著"),
    ("監控：h2-console 關著不報", "application.yml", "spring:\n  h2:\n    console:\n      enabled: false\n", None),
    ("SQL：+ 串接報", "D.java", 'String sql = "SELECT * FROM t WHERE id = " + id;\n', "SQL 用字串串接（改參數化，欄位名用白名單）"),
    ("SQL：f-string 報", "d.py", 'cur.execute(f"SELECT * FROM t WHERE id = {uid}")\n', "SQL 用字串串接（改參數化，欄位名用白名單）"),
    ("SQL：JS 樣板字串報", "d.js", "db.query(`SELECT * FROM t WHERE id = ${id}`);\n", "SQL 用字串串接（改參數化，欄位名用白名單）"),
    ("SQL：參數化不報", "D.java", 'String sql = "SELECT * FROM t WHERE id = ?";\n', None),
    ("SQL：一般字串串接不報", "D.java", 'String msg = "Please select a file: " + name;\n', None),
    ("SQL：常數相接不報", "D.java", 'String sql = BASE_SELECT + " WHERE a.id = ? ORDER BY a.id";\n', None),
    ("SQL：變數在前也報", "D.java", 'String sql = where + " ORDER BY " + sort;\n', "SQL 用字串串接（改參數化，欄位名用白名單）"),
    ("程式：命名空間字串不報", "bootstrap-ish.js", "var DATA_KEY = 'bs.collapse';\nvar DATA_API_KEY = '.data-api';\n", None),
    ("log：印密碼報", "S.java", 'log.info("login password={}", password);\n', "機敏資料寫進 log／console"),
    ("log：印帳號不報", "S.java", 'log.info("login ok user={}", userId);\n', None),
    ("log：toString 報", "S.java", "log.info(dto.toString());\n", "整個物件 toString 印進 log"),
    ("log：印筆數不報", "S.java", 'log.info("count={}", list.size());\n', None),
    ("紀錄表：帶密碼報", "S.java", "loginLogService.save(new LoginLog(user, password));\n", "密碼寫進紀錄表（log／history 物件帶密碼）"),
    ("紀錄表：方法宣告不報", "S.java", "public void saveLog(String user, String password) {\n", None),
    ("免登入：permitAll 報", "Sec.java", '.antMatchers("/api/public/**").permitAll()\n', "免登入放行（逐一確認每個路徑都該公開）"),
    ("免登入：攔截器排除報", "Web.java", 'registry.addInterceptor(i).excludePathPatterns("/login");\n', "免登入放行（逐一確認每個路徑都該公開）"),
    ("免登入：註解掉的不報", "Sec.java", '// .antMatchers("/api/public/**").permitAll()\n', None),
    ("免登入：authenticated 不報", "Sec.java", '.antMatchers("/api/**").authenticated()\n', None),
    ("網址判斷：同一行報", "I.java", 'if (request.getRequestURL().toString().contains("swagger")) return true;\n', "用整個網址字串判斷放行（Host 標頭與路徑參數可偽造）"),
    ("網址判斷：先存變數報", "I.java", "String url = request.getRequestURL().toString();\nif (url.indexOf(white) >= 0) {\n", "用整個網址字串判斷放行（Host 標頭與路徑參數可偽造）"),
    ("網址判斷：startsWith 不報", "I.java", 'String uri = request.getRequestURI();\nif (uri.startsWith("/public/")) {\n', None),
    ("測試端點：/test 報", "T.java", '@RequestMapping("/test")\n', "測試／除錯端點（正式環境要拿掉或擋）"),
    ("測試端點：value= 報", "T.java", '@GetMapping(value = "/test/encrypt")\n', "測試／除錯端點（正式環境要拿掉或擋）"),
    ("測試端點：Express 報", "app.js", "app.get('/debug/env', handler);\n", "測試／除錯端點（正式環境要拿掉或擋）"),
    ("測試端點：Flask 報", "app.py", '@app.route("/test")\n', "測試／除錯端點（正式環境要拿掉或擋）"),
    ("測試端點：/testimonials 不報", "T.java", '@GetMapping("/testimonials")\n', None),
    ("測試端點：/latest 不報", "T.java", '@GetMapping("/latest")\n', None),
    ("swagger：註解開啟報", "SwaggerConfig.java", "@EnableSwagger2\n", "API 文件頁（swagger）開著（正式環境關掉或要登入）"),
    ("swagger：設定開啟報", "application.properties", "springdoc.swagger-ui.enabled=true\n", "API 文件頁（swagger）開著（正式環境關掉或要登入）"),
    ("swagger：設定關閉不報", "application.properties", "springdoc.swagger-ui.enabled=false\n", None),
    ("Druid 程式註冊報", "DruidConfig.java", 'new ServletRegistrationBean<>(new StatViewServlet(), "/druid/*");\n', "Druid 監控頁（程式註冊；確認只給內部、帳密不寫死）"),
    ("Druid 資料源不報", "DruidConfig.java", "DataSource ds = new DruidDataSource();\n", None),
    ("MyBatis ${} 報", "UserMapper.xml", '<mapper namespace="x">\n<select id="a">SELECT * FROM t ORDER BY ${col}</select>\n</mapper>\n', "MyBatis ${} 直接拼進 SQL（改 #{}，欄位名用白名單）"),
    ("MyBatis #{} 不報", "UserMapper.xml", '<mapper namespace="x">\n<select id="a">SELECT * FROM t WHERE id = #{id}</select>\n</mapper>\n', None),
    ("Spring XML ${} 不報", "applicationContext.xml", '<beans>\n<property name="url" value="${db.url}"/>\n</beans>\n', None),
    ("XSS：v-html 報", "A.vue", '<div v-html="content"></div>\n', "直接輸出 HTML（XSS 風險）"),
    ("XSS：innerHTML 報", "a.js", "el.innerHTML = msg;\n", "直接輸出 HTML（XSS 風險）"),
    ("XSS：v-text 不報", "A.vue", '<div v-text="content"></div>\n', None),
    ("XSS：textContent 不報", "a.js", "el.textContent = msg;\n", None),
    ("CORS：* 報", "CorsConfig.java", 'config.addAllowedOrigin("*");\n', "CORS 允許所有來源"),
    ("CORS：指定網域不報", "CorsConfig.java", 'config.addAllowedOrigin("https://a.example.com");\n', None),
    # L-274：第一個是真的寫壞過的寫法（100 KB 要一分鐘），第二個是改好的
    ("遮蔽正規式：前後都沒上限 報", "Mask.java", r'"(\"(?:[\\w.-]*(?:password|passwd|pwd|secret|token)[\\w.-]*)\"\\s*:\\s*)"' + "\n", "遮機密的正規式可能很慢（關鍵字前後都沒上限；拿最長內容限時測）"),
    ("遮蔽正規式：先看關鍵字再不回頭 不報", "Mask.java", r'"(\"(?=[\\w.-]*(?:passw|pwd|secret|token))[\\w.-]*+\"\\s*+:\\s*+)"' + "\n", None),
    ("遮蔽正規式：\\w*password\\w* 報", "mask.py", r'RX = re.compile(r"\w*password\w*")' + "\n", "遮機密的正規式可能很慢（關鍵字前後都沒上限；拿最長內容限時測）"),
    ("遮蔽正規式：固定欄名 不報", "Mask.java", r'"(\"(?:token|access_token)\"\\s*:\\s*)\"[^\"]*\""' + "\n", None),
    ("遮蔽正規式：跟機密無關的關鍵字 不報", "a.js", r'const r = /\w*(?:foo|bar)\w*/;' + "\n", None),
    ("略過標記：同一行有 ignore 不報", "A.java", f'String password = "{PW}xyz"; // security-scan: ignore 測試假值\n', None),
    ("機密在註解裡也報", "A.java", f'// String password = "{PW}xyz";\n', "金鑰／密碼寫死"),
]

for name, rel, text, want in CASES:
    got = types(rel, text)
    if want is None:
        check(name, got == [], f"→ 不該有命中，實際 {got}")
    else:
        check(name, any(t == want for t, _ in got), f"→ 要有「{want}」，實際 {got}")

check("匯出檔：同一檔只報一次", len(types("dump.sql", "-- MySQL dump 10.13\n-- Dump completed\n/*!40101 SET X */;\n")) == 1)
check("網址判斷：報在 contains 那一行", ("用整個網址字串判斷放行（Host 標頭與路徑參數可偽造）", 2) in
      types("I.java", "String url = request.getRequestURL().toString();\nif (url.contains(w)) {\n"))
check("只看機密：permitAll 不報", ss.scan_text("Sec.java", ".permitAll()\n", secrets_only=True, rules=ss.RULES) == [])
check("只看機密：密碼照報", len(ss.scan_text("application.properties", f"db.password={PW}\n", secrets_only=True, rules=ss.RULES)) == 1)

# 檔案層級
check(".env：報", ss.file_rules(".env") and ss.file_rules("a/.env.local") and ss.file_rules("a/.env.production.local"))
check(".env.example：不報", ss.file_rules(".env.example") == [] and ss.file_rules("a/.env.sample") == [])
check(".env.production：檔案層級不報（Vite 慣例會進版控，交給逐行規則）", ss.file_rules("web/.env.production") == [])
check(".env.production：裡面的明碼照報", len(ss.scan_text("web/.env.production", f"DB_PASSWORD={PW}\n", rules=ss.RULES)) == 1)
check("測試程式：src/main 底下的 test 套件不算", not ss.is_test_path("src/main/java/a/test/TestController.java"))
check("第三方：src/plugins、server/lib 是專案自己的程式", not ss.third_party("src/plugins/request.js", "var a;")
      and not ss.third_party("server/lib/db.js", "var a;") and not ss.third_party("routes/moment.js", "var a;"))
check("第三方：自家檔頭只寫 Copyright 不算", not ss.third_party("static/js/app.js", "/* Copyright 2024 本公司 */\nvar a;"))

# QA 第一輪找到的誤報／漏報（2026-12-01）
QA_CASES = [
    ("誤報：TokenKey 固定字串", "auth.js", "const TokenKey = 'Admin-Token'\n", None),
    ("誤報：storageKey／cacheKey", "a.js", "storageKey = 'user-info'\ncacheKey = 'userList'\n", None),
    ("誤報：redisKey 串接", "R.java", 'String redisKey = "user:login:" + id;\n', None),
    ("誤報：Vue row-key", "A.vue", '<el-table row-key="userId" node-key="menuId">\n', None),
    ("誤報：語系檔標籤", "en.js", "password: 'Password',\noldPassword: 'OldPassword',\n", None),
    ("誤報：YAML 巢狀環境變數", "application.yml", "spring:\n  datasource:\n    password: ${A:${B}}\n", None),
    ("誤報：log 只是訊息文字", "S.java", 'log.error("驗證 token 失敗", e);\n', None),
    ("漏報：setPassword 寫死", "D.java", f'ds.setPassword("{PW}");\n', "金鑰／密碼寫死"),
    ("漏報：Druid 監控頁帳密參數", "D.java", f'bean.addInitParameter("loginPassword", "{PW}");\n', "金鑰／密碼寫死"),
    ("漏報：getConnection 帶密碼", "D.java", f'DriverManager.getConnection(url, "sa", "{PW}");\n', "金鑰／密碼寫死"),
    ("漏報：@Value 預設值", "J.java", f'@Value("${{jwt.secret:{PW}xyz}}")\n', "金鑰／密碼寫死"),
    ("漏報：getenv 預設值", "c.py", f"PW = os.getenv('DB_PASSWORD', '{PW}x')\n", "金鑰／密碼寫死"),
    ("漏報：MyBatis 註解 ${}", "M.java", '@Select("SELECT * FROM t ORDER BY ${col}")\n', "MyBatis ${} 直接拼進 SQL（改 #{}，欄位名用白名單）"),
    ("略過標記沒寫理由不算數", "A.java", f'String password = "{PW}xyz"; // security-scan: ignore\n', "金鑰／密碼寫死"),
    ("密碼夾中文照報", "application.properties", "db.password=Ab9中文密碼\n", "設定檔內有明碼密碼或金鑰"),
    ("純中文標籤不報", "messages_zh.properties", "user.password=密碼\n", None),
    ("左邊變數是 password 的 getenv 預設值", "c.py", f"password = os.getenv('PW', '{PW}x')\n", "金鑰／密碼寫死"),
    ("隨機長金鑰照報", "a.js", "const signKey = 'a8F3k2LmQ9x7Zp4R';\n", "金鑰／密碼寫死"),
]
for name, rel, text, want in QA_CASES:
    got = types(rel, text)
    if want is None:
        check(name, got == [], f"→ 不該有命中，實際 {got}")
    else:
        check(name, any(t == want for t, _ in got), f"→ 要有「{want}」，實際 {got}")
check("金鑰庫：報", bool(ss.file_rules("keys/server.jks")) and bool(ss.file_rules("id_rsa")))
check("憑證：不報", ss.file_rules("keys/server.crt") == [] and ss.file_rules("id_rsa.pub") == [])
check("第三方：lib 資料夾的 js 算", ss.third_party("static/js/lib/foo.js", "var a;"))
check("第三方：檔頭有授權聲明算", ss.third_party("static/editor.js", "/*!\n * Foo v1.0\n * (c) 2020 Someone\n * Released under the MIT License\n */"))
check("第三方：專案自己的 js 不算", not ss.third_party("static/js/app.js", "// 首頁\nvar a;"))
check("測試程式：路徑判斷", ss.is_test_path("src/test/java/a/BTest.java") and ss.is_test_path("web/a.spec.ts")
      and ss.is_test_path("tests/test_x.py") and not ss.is_test_path("src/main/java/a/TestController.java")
      and not ss.is_test_path("src/main/java/a/Latest.java"))
check("第三方：Java 的 lib 套件不算", not ss.third_party("src/main/java/com/x/lib/Util.java", "class Util {}"))


# ---------- 用真的 git repo 驗三種範圍 ----------
def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


def run_cli(*args, env=None):
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", SCRIPT, *args], capture_output=True,
                       env=dict(os.environ, **(env or {})))
    return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")


tmp = tempfile.mkdtemp(prefix="secscan_")
local_dir = tempfile.mkdtemp(prefix="secscan_local_")
ENV = {"AGILE_CREW_LOCAL": local_dir}   # 不讀使用者真的本地規則
try:
    repo = os.path.join(tmp, "r")
    os.makedirs(os.path.join(repo, "src"))
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    old = os.path.join(repo, "src", "Old.java")
    open(old, "w", encoding="utf-8").write(f'class Old {{\n  String password = "{PW}old";\n}}\n')
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init")

    # 改舊檔加一行 permitAll；舊行的密碼不在這次改動裡
    open(old, "w", encoding="utf-8").write(f'class Old {{\n  String password = "{PW}old";\n  void a() {{ http.anyRequest().permitAll(); }}\n}}\n')
    # 沒追蹤的新檔整個都算
    open(os.path.join(repo, "src", "New.java"), "w", encoding="utf-8").write('class New { void b() { el.innerHTML = x; } }\n')
    hits, _ = ss.scan(repo, "diff", rules=ss.RULES)
    locs = {loc: t for _, t, loc in hits}
    check("diff：新增的行有報", "src/Old.java:3" in locs, f"{hits}")
    check("diff：沒改到的舊行不報", "src/Old.java:2" not in locs, f"{hits}")
    check("diff：沒追蹤的新檔有報", "src/New.java:1" in locs, f"{hits}")

    hits, _ = ss.scan(repo, "all", rules=ss.RULES)
    check("all：舊行的密碼有報", any(loc == "src/Old.java:2" for _, _, loc in hits), f"{hits}")

    # 暫存區：只看 add 過的
    open(os.path.join(repo, "src", "app.properties"), "w", encoding="utf-8").write(f"db.password={PW}\n")
    git(repo, "add", "src/app.properties")
    hits, _ = ss.scan(repo, "staged", secrets_only=True, rules=ss.RULES)
    locs = [loc for _, _, loc in hits]
    check("staged：暫存的密碼有報", "src/app.properties:1" in locs, f"{hits}")
    check("staged：沒暫存的改動不報", not any(l.startswith("src/Old.java") or l.startswith("src/New.java") for l in locs), f"{hits}")
    open(os.path.join(repo, ".env"), "w", encoding="utf-8").write("X=1\n")
    git(repo, "add", ".env")
    hits, _ = ss.scan(repo, "staged", secrets_only=True, rules=ss.RULES)
    check("staged：.env 檔有報", any(loc == ".env:1" for _, _, loc in hits), f"{hits}")
    git(repo, "rm", "-q", "--cached", ".env")
    os.remove(os.path.join(repo, ".env"))

    # 暫存區讀的是暫存的版本，不是工作區
    open(os.path.join(repo, "src", "app.properties"), "w", encoding="utf-8").write("db.password=${DB_PW}\n")
    hits, _ = ss.scan(repo, "staged", secrets_only=True, rules=ss.RULES)
    check("staged：讀暫存版本（工作區改掉了照報）", any(loc == "src/app.properties:1" for _, _, loc in hits), f"{hits}")

    # 第三方：其他規則略過、機密照報
    os.makedirs(os.path.join(repo, "static", "lib"))
    open(os.path.join(repo, "static", "lib", "x.js"), "w", encoding="utf-8").write(f'el.innerHTML = a;\nvar k = "{AKIA}";\n')
    st = {}
    hits, _ = ss.scan(repo, "all", rules=ss.RULES, stats=st)
    locs = [loc for _, _, loc in hits]
    check("第三方：innerHTML 不報", "static/lib/x.js:1" not in locs, f"{hits}")
    check("第三方：金鑰照報", "static/lib/x.js:2" in locs, f"{hits}")
    check("第三方：有算進略過數", st.get("vendor") == 1, f"{st}")

    # 測試程式：SQL 串接不報、機密照報
    os.makedirs(os.path.join(repo, "src", "test"))
    open(os.path.join(repo, "src", "test", "DaoTest.java"), "w", encoding="utf-8").write(
        f'jdbc.update("DELETE FROM t WHERE id = " + id);\nString password = "{PW}tst";\n')
    hits, _ = ss.scan(repo, "all", rules=ss.RULES)
    locs = [loc for _, _, loc in hits]
    check("測試程式：SQL 串接不報", "src/test/DaoTest.java:1" not in locs, f"{hits}")
    check("測試程式：機密照報", "src/test/DaoTest.java:2" in locs, f"{hits}")

    # 從子資料夾跑：diff 與暫存區都要讀得到（QA 必修 1）
    sub = os.path.join(tmp, "sub")
    os.makedirs(os.path.join(sub, "front", "conf"))
    git(sub, "init", "-q")
    git(sub, "config", "user.email", "t@example.com")
    git(sub, "config", "user.name", "t")
    open(os.path.join(sub, "front", "conf", "app.properties"), "w", encoding="utf-8").write(f"db.password={PW}\n")
    git(sub, "add", ".")
    for mode in ("diff", "staged"):
        hits, _ = ss.scan(os.path.join(sub, "front"), mode, secrets_only=True, rules=ss.RULES)
        check(f"子資料夾：{mode} 讀得到", any(loc == "front/conf/app.properties:1" for _, _, loc in hits), f"{hits}")
    # 副檔名不在清單的私鑰（QA 必修 4）
    open(os.path.join(sub, "deploy_key"), "w", encoding="utf-8").write(PRIV + "\nabc\n")
    open(os.path.join(sub, "deploy_key.txt"), "w", encoding="utf-8").write(PRIV + "\nabc\n")
    hits, _ = ss.scan(sub, "diff", secrets_only=True, rules=ss.RULES)
    locs = [loc for _, _, loc in hits]
    check("私鑰：沒有副檔名、.txt 也報", "deploy_key:1" in locs and "deploy_key.txt:1" in locs, f"{hits}")
    # 檔數上限（QA 必修 2）
    try:
        ss.scan(sub, "diff", secrets_only=True, rules=ss.RULES, max_files=2)   # 1 個暫存＋2 個沒追蹤＝3 個
        check("檔數上限：超過丟 TimeoutError", False, "沒丟")
    except TimeoutError:
        check("檔數上限：超過丟 TimeoutError", True)
    try:
        import time as _t
        ss.scan(sub, "staged", secrets_only=True, rules=ss.RULES, deadline=_t.monotonic() - 1)
        check("時間上限：git 子程序前就檢查", False, "沒丟")
    except TimeoutError:
        check("時間上限：git 子程序前就檢查", True)
    notgit = tempfile.mkdtemp(prefix="secscan_notgit_")
    rc, out = run_cli(notgit, env=ENV)
    shutil.rmtree(notgit, ignore_errors=True)
    check("不是 git：訊息請加 --all", rc == 2 and "--all" in out, out[:200])

    # 整檔略過：要寫理由、結果會列出來
    open(os.path.join(repo, "src", "Fixture.java"), "w", encoding="utf-8").write(
        f'// security-scan: ignore-file 測試素材\nString password = "{PW}fix";\n')
    open(os.path.join(repo, "src", "NoReason.java"), "w", encoding="utf-8").write(
        f'// security-scan: ignore-file\nString password = "{PW}nor";\n')
    st = {}
    hits, _ = ss.scan(repo, "all", rules=ss.RULES, stats=st)
    locs = [loc for _, _, loc in hits]
    check("整檔略過：有寫理由的不報", "src/Fixture.java:2" not in locs and "src/Fixture.java" in st.get("ignored", []), f"{st}")
    check("整檔略過：沒寫理由不算數、照報", "src/NoReason.java:2" in locs, f"{hits}")
    rc, out = run_cli(repo, "--all", env=ENV)
    check("整檔略過：結果列出被略過的檔", "整檔略過" in out and "src/Fixture.java" in out, out[-400:])

    # CLI：不印值、結束碼、--summary 不列檔名
    rc, out = run_cli(repo, "--all", env=ENV)
    check("CLI：有 🔴 結束碼 1", rc == 1, f"rc={rc}")
    check("CLI：輸出不含密碼值", PW not in out and AKIA not in out, out[:300])
    check("CLI：輸出有檔案:行號", "src/Old.java:2" in out, out[:300])
    rc, out = run_cli(repo, "--all", "--summary", env=ENV)
    check("CLI：--summary 不列檔名", "src/Old.java" not in out and "筆數" in out, out[:300])
    clean = os.path.join(tmp, "clean")
    os.makedirs(clean)
    git(clean, "init", "-q")
    open(os.path.join(clean, "a.py"), "w", encoding="utf-8").write("print(1)\n")
    rc, out = run_cli(clean, "--all", env=ENV)
    check("CLI：沒有 🔴 結束碼 0", rc == 0, f"rc={rc} {out[:200]}")
    rc, out = run_cli(os.path.join(tmp, "nope"), env=ENV)
    check("CLI：資料夾不存在結束碼 2", rc == 2, f"rc={rc}")
    rc, out = run_cli(clean, env=ENV)
    check("CLI：剛 init 沒有 commit 也能跑 diff", rc in (0, 1) and "掃描失敗" not in out, out[:300])

    # Druid 舊版 starter：設定「沒寫」也要報（逐行規則看不到）
    dr = os.path.join(tmp, "druid")
    os.makedirs(dr)
    git(dr, "init", "-q")
    pom = "<dependency>\n<artifactId>druid-spring-boot-starter</artifactId>\n<version>%s</version>\n</dependency>\n"

    def druid(version, conf, name="application.properties"):
        for f in ("application.properties", "application.yml"):
            if os.path.exists(os.path.join(dr, f)):
                os.remove(os.path.join(dr, f))
        open(os.path.join(dr, "pom.xml"), "w", encoding="utf-8").write(pom % version)
        open(os.path.join(dr, name), "w", encoding="utf-8").write(conf)
        return any("Druid 監控頁預設開著" in h[1] for h in ss.scan(dr, "all", rules=ss.RULES)[0])
    check("Druid 1.1.9 沒寫關閉要報", druid("1.1.9", "server.port=80\n"))
    check("Druid 1.1.9 關閉寫在註解裡照報", druid("1.1.9", "#spring.datasource.druid.stat-view-servlet.enabled=false\n"))
    check("Druid 1.1.9 有關閉不報", not druid("1.1.9", "spring.datasource.druid.stat-view-servlet.enabled=false\n"))
    check("Druid 1.1.9 YAML 有關閉不報", not druid("1.1.9", "spring:\n  datasource:\n    druid:\n      stat-view-servlet:\n        enabled: false\n", "application.yml"))
    check("Druid 1.2.20 不報", not druid("1.2.20", "server.port=80\n"))
    yml = "spring:\n  datasource:\n    druid:\n      stat-view-servlet:\n        url-pattern: /druid/*\n        enabled: %s\n"
    check("Druid YAML 的 enabled 不是第一個鍵、有關閉不報", not druid("1.1.9", yml % "false", "application.yml"))
    check("Druid YAML 的 enabled 不是第一個鍵、開著照報", druid("1.1.9", yml % "true", "application.yml"))
    var = "${druid.version}</version>\n</dependency>\n<properties><druid.version>%s</druid.version></properties>\n<version>"
    check("Druid 版本寫成變數（1.1.9）要報", druid(var % "1.1.9", "server.port=80\n"))
    check("Druid 版本寫成變數（1.2.20）不報", not druid(var % "1.2.20", "server.port=80\n"))
    check("Druid 版本寫在 set('…', '…') 要報", druid("${druid.version}</version>\nset('druid.version', '1.1.9')\n<version>", "server.port=80\n"))
    check("Druid 版本變數找不到值不報、不當掉", not druid("${other.version}", "server.port=80\n"))

    # 本地規則
    open(os.path.join(local_dir, "security-rules.tsv"), "w", encoding="utf-8").write(
        "# 註解\n🔴\t寫死的測試編號\tTWX\\d{6}\n🟡\t壞的規則\t([\n🔴\t公司金鑰格式\tCOMPANYKEY-\\w{8}\tsecret\n")
    open(os.path.join(clean, "b.java"), "w", encoding="utf-8").write('if (id.equals("TWX123456")) {}\nString k = "COMPANYKEY-abcdefgh";\n')
    rc, out = run_cli(clean, "--all", env=ENV)
    check("本地規則：命中", "寫死的測試編號" in out and "b.java:1" in out, out[:400])
    check("本地規則：壞的正規式略過不當掉", "壞的規則" not in out.split("| 嚴重度")[-1] and rc == 1, out[:400])
    rc, out = run_cli(clean, "--all", "--secrets-only", env=ENV)
    check("本地規則：標 secret 的在只看機密時照報", "公司金鑰格式" in out and "寫死的測試編號" not in out, out[:400])
finally:
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(local_dir, ignore_errors=True)

print(f"failures: {failures}")
sys.exit(1 if failures else 0)
