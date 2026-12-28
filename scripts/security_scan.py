"""交付前資安掃描：只讀原始碼，找常見的資安弱點寫法。輸出只列「嚴重度｜類型｜檔案:行號」，不印出命中的值。

用法（repo 是專案資料夾；預設只看這次改到的行）：
    python -X utf8 -I security_scan.py <repo>                  # 工作區＋暫存區相對 HEAD 新增／改到的行，加上還沒追蹤的新檔
    python -X utf8 -I security_scan.py <repo> --base <分支>    # 這個分支相對開發分支改到的行（含還沒 commit 的）
    python -X utf8 -I security_scan.py <repo> --staged         # 只看暫存區（commit 前的 hook 用）
    python -X utf8 -I security_scan.py <repo> --all            # 全專案基準掃描（第一次接手專案時）
    --secrets-only   只看機密：寫死的密碼／金鑰／token、私鑰、連線字串帳密、.env／金鑰庫／資料庫匯出檔
    --summary        只印各類型的數量（寫進專案紀錄〈資安檢測〉用，不寫檔名）
    --out <檔>       結果另存一份

結束碼：有 🔴 → 1；只有 🟡 或沒有 → 0；參數或 git 出錯 → 2。
每一筆都要人工打開確認，腳本只找候選；0 筆不代表安全（它只認得固定寫法，看不到「哪支 API 漏了登入檢查」這類邏輯）。
確認是假值、測試素材：在那一行加註解 `security-scan: ignore <理由>`；整個檔都是規則或測試素材的，
檔頭 15 行內寫 `security-scan: ignore-file <理由>`（結果會列出這些檔，不會悄悄消失）。
security-scan: ignore-file 這支是規則定義，正規式本身會命中自己
本地規則：<本地>/security-rules.tsv，一行一條「嚴重度<TAB>類型<TAB>正規式[<TAB>secret]」，公司專屬的寫法放這裡；
第四欄寫 secret 的規則在 --secrets-only（commit 前檢查）也會用。
"""
import argparse
import os
import re
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")

LOCAL = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(
    os.path.expanduser("~"), ".claude", "agile-crew-local")
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
IGNORE_MARK = re.compile(r"security-scan:[ \t]*ignore(?!-file)[ \t]+\S", re.I)   # 要寫理由，跟整檔略過一致
IGNORE_FILE = re.compile(r"security-scan:[ \t]*ignore-file[ \t]+\S", re.I)   # 檔頭 15 行內；要寫理由；結果會列出被略過的檔

EXT = ('.java', '.kt', '.scala', '.groovy', '.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.vue', '.svelte', '.py', '.rb',
       '.php', '.go', '.cs', '.cshtml', '.razor', '.html', '.htm', '.jsp', '.jspx', '.ftl', '.vm', '.properties', '.yml',
       '.yaml', '.json', '.xml', '.env', '.sql', '.conf', '.config', '.ini', '.toml', '.sh', '.ps1', '.bat', '.cmd',
       '.gradle', '.tf', '.pem', '.key')
EXTRA_NAME = re.compile(r'^(Dockerfile[\w.\-]*|\.env(\.[\w.\-]+)?|docker-compose[\w.\-]*|id_(rsa|dsa|ecdsa|ed25519))$', re.I)
CONFIG_EXT = ('.properties', '.yml', '.yaml', '.env', '.conf', '.config', '.ini', '.toml')
YAML_EXT = ('.yml', '.yaml')
SKIP_DIRS = {'node_modules', '.git', 'target', 'build', 'dist', '.nuxt', '.output', '.next', 'vendor', '__pycache__',
             'libs-repo', '.idea', '.vscode', 'bin', 'obj', 'coverage', '.venv', 'venv', 'site-packages', '.gradle'}
SKIP_FILE = re.compile(r'(\.min\.(js|css)|package-lock\.json|yarn\.lock|pnpm-lock\.yaml|\.map)$', re.I)
MAX_BYTES = 2_000_000

# ---------- 共用小工具 ----------
STR_LIT = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`(?:\\.|[^`\\])*`')
COMMENT_LINE = re.compile(r'^\s*(//|#|\*|/\*|<!--|--|;|REM\b)', re.I)
ENV_REF = re.compile(r'os\.getenv|os\.environ|process\.env|System\.getenv|import\.meta\.env|Environment\.GetEnvironmentVariable|\benv\(', re.I)
# ${X}、${X:?訊息}、${X:-}、${X:}、$X、%X% 只是環境變數；${X:預設值} 的預設值是寫死的，要報
PLACEHOLDER_ONLY = re.compile(r'^\$\{[^}:]*(:\?[^}]*|:-?)?\}$|^\$\w+$|^%\w+%$|^\{\{[^}]*\}\}$')
PLACEHOLDER_VAL = re.compile(r'^(change[-_]?(me|this|it)|replace[-_]?(me|with|this)|your[-_]|placeholder|example[-_]?|dummy|todo|xxx|sample[-_]|fake[-_]|test[-_]?(secret|key|token|password))[\w\-.]*$'
                             r'|^<[^>]*>$|^x{4,}$|^\*{3,}$|^\.{3,}$', re.I)
# key 的最後一段是這些字時不是機密（jwt.expire=86400、token.header=Authorization、PASSWORD_PATTERN="^…$"）
NONSECRET_TAIL = {'expire', 'expires', 'expiration', 'expired', 'ttl', 'timeout', 'time', 'length', 'enabled', 'enable',
                  'header', 'prefix', 'issuer', 'algorithm', 'alg', 'url', 'uri', 'path', 'name', 'type', 'mode', 'policy',
                  'validity', 'size', 'count', 'min', 'max', 'pattern', 'regex', 'field', 'param', 'label', 'hint',
                  'column', 'col', 'msg', 'message', 'error', 'placeholder', 'required', 'rule', 'rules', 'format',
                  'file', 'location', 'store', 'storetype', 'refresh', 'days', 'hours', 'minutes', 'seconds', 'id',
                  'username', 'user', 'account', 'encoder', 'strategy', 'class', 'impl', 'provider', 'valid',
                  'validity', 'duration', 'interval', 'period', 'lifetime', 'age', 'minute', 'second', 'hour', 'day'}
SECRET_WORD = re.compile(r'password|passwd|pwd|secret|private[-_.]?key|api[-_.]?key|access[-_.]?key|access[-_.]?token|'
                         r'auth[-_.]?token|credential|jwt|signing[-_.]?key|encrypt[-_.]?key|aes|salt', re.I)
SECRET_TAIL = {'key', 'token', 'salt', 'seed', 'iv', 'pass'}


def key_tail(key):
    parts = [p for p in re.split(r'[._\-\[\]]+|(?<=[a-z])(?=[A-Z])', key) if p]
    return parts[-1].lower() if parts else ''


def secret_key_name(key, op=None):
    """key 名稱像機密。只有一段的 key／seed／token（JS 物件常見的 key: 'x'）只在全大寫常數用 = 指定時才算（KEY = "…"）。"""
    tail = key_tail(key)
    if tail in NONSECRET_TAIL:
        return False
    if SECRET_WORD.search(key):
        return True
    if tail not in SECRET_TAIL:
        return False
    single = len([p for p in re.split(r'[._\-\[\]]+|(?<=[a-z])(?=[A-Z])', key) if p]) == 1
    return not single or (key.isupper() and op == '=')


def is_placeholder(val):
    v = val.strip().strip('"\'')
    return bool(PLACEHOLDER_ONLY.match(v) or PLACEHOLDER_VAL.match(v))


def plain_value(val):
    """值像是真的密碼／金鑰：不是空、布林、純數字或時間長度、環境變數、範例值，也沒有中文（i18n 標籤）。"""
    v = val.strip().strip('"\'').strip()
    if len(v) < 4 or v.lower() in ('true', 'false', 'null', 'none', 'nil', 'undefined'):
        return False
    # 純數字照報（監控頁密碼常是 8 位數字）；jwt.expire=86400 這類靠 key 名稱（NONSECRET_TAIL）排除
    if re.fullmatch(r'\d+[smhdSMHD]|\d+(ms|MS)', v):
        return False
    # 有中文的多半是畫面標籤（password=密碼）；但英文字母、數字、中文都有的照算（真的密碼也可能夾中文）
    if any(ord(c) > 127 for c in v) and not (re.search(r'[A-Za-z]', v) and re.search(r'\d', v)):
        return False
    if re.fullmatch(r'[a-z_\-]*\.[a-z.\-_]*', v):   # bs.collapse、.data-api、com.x.y 這類命名空間字串
        return False
    return not is_placeholder(v)


def is_config(rel):
    name = os.path.basename(rel)
    return rel.lower().endswith(CONFIG_EXT) or bool(EXTRA_NAME.match(name))


def call_args(s):
    """s 是左括號之後的字串；依括號深度切出這次呼叫的各個參數。"""
    depth, cur, out = 0, '', []
    for ch in s:
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            if depth == 0:
                break
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    out.append(cur)
    return out


# ---------- 機密 ----------
PRIVATE_KEY = re.compile(r'-----BEGIN ([A-Z0-9]+ )*PRIVATE KEY( BLOCK)?-----')
TOKEN_FORMAT = re.compile(r'\b(AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}|glpat-[A-Za-z0-9_\-]{20,}'
                          r'|xox[abprs]-[A-Za-z0-9\-]{10,}|AIza[0-9A-Za-z_\-]{35}|sk-(ant-|proj-)?[A-Za-z0-9_\-]{32,}'
                          r'|sk_live_[A-Za-z0-9]{20,})\b')
JWT_CALL = re.compile(r'(setSigningKey|signWith|hmacShaKeyFor|HMAC(256|384|512)|SymmetricSecurityKey)\s*\(')


def jwt_key(line):
    """寫死的 JWT 簽章金鑰：setSigningKey("…")、signWith(…, "…")、HMAC256("…")；字串要在這次呼叫的括號裡。"""
    for m in JWT_CALL.finditer(line):
        inner = ','.join(call_args(line[m.end():]))
        if any(plain_value(s) for s in re.findall(r'["\']([^"\'\s]{8,})["\']', inner)):
            return True
    return False


# 程式裡：password = "…"、"password": "…"、SECRET_KEY = "…"、private static final String AES_KEY = "…"
HARD_KV = re.compile(r'(?<![\w.])([A-Za-z_][\w.\-]*)["\']?\s*(:|=(?!=))\s*[@$]?["\']([^"\'\s]{6,})["\']')
# Spring XML：<property name="password" value="…"/>
XML_PROP = re.compile(r'name\s*=\s*["\']([\w.\-]+)["\']\s+value\s*=\s*["\']([^"\']{4,})["\']', re.I)


def looks_random(v):
    """像隨機產生的金鑰：10 字以上、有英文也有數字、沒有 : / 空白（TokenKey = 'Admin-Token'、redisKey = "user:login:" 不算）。"""
    v = v.strip().strip('"\'')
    return len(v) >= 10 and bool(re.search(r'[A-Za-z]', v)) and bool(re.search(r'\d', v)) and not re.search(r'[:/\s]', v)


def label_value(key, v):
    """畫面標籤：password: 'Password'、oldPassword: 'OldPassword'。"""
    v2, k2 = re.sub(r'[\W_]', '', v).lower(), re.sub(r'[\W_]', '', key).lower()
    return v2.isalpha() and (v2 == k2 or k2.endswith(v2) or v2 in ('password', 'passwd', 'secret', 'token', 'key', 'pwd'))


def fetch_option(key, val):
    """瀏覽器 fetch 送不送 cookie 的設定（credentials: 'same-origin'），不是帳密。"""
    return key.lower() == 'credentials' and val.strip().strip('"\'') in ('same-origin', 'include', 'omit')


def secret_assignment(key, op, val):
    """key＝值 像寫死的機密。名稱只靠尾段 key／token 判定（storageKey、row-key、DATA_KEY）時，值要像隨機字串才算；
    只有一段的全大寫常數（KEY、SEED）不在此限。"""
    if not secret_key_name(key, op) or not plain_value(val) or ENV_REF.search(val) or label_value(key, val) or fetch_option(key, val):
        return False
    single_const = key.isupper() and len([p for p in re.split(r'[._\-]+', key) if p]) == 1
    if not SECRET_WORD.search(key) and not single_const and not looks_random(val):
        return False
    return True


# Java／.NET 常見的寫死方式：ds.setPassword("…")、addInitParameter("loginPassword", "…")（Druid 監控頁帳密）、
# DriverManager.getConnection(url, "帳號", "密碼")、@Value("${jwt.secret:預設值}")、os.getenv("DB_PASSWORD", "預設值")
SETTER = re.compile(r'\.set(Password|Passwd|Pwd|Secret|SecretKey|SigningKey|ApiKey|AccessKey|PrivateKey)\s*\(\s*"([^"]{4,})"\s*\)')
INIT_PARAM = re.compile(r'(?:addInitParameter|setInitParameter|put)\s*\(\s*"(\w*(?:password|secret)\w*)"\s*,\s*"([^"]{3,})"', re.I)
GET_CONN = re.compile(r'getConnection\s*\([^,()]+,\s*"[^"]*"\s*,\s*"([^"]{3,})"')
AT_VALUE = re.compile(r'\$\{([\w.\-]+):([^}"\']+)\}')
GETENV_DEFAULT = re.compile(r'(?:getenv|environ\.get|env\.get|config\.get)\s*\(\s*["\'](\w+)["\']\s*,\s*["\']([^"\']{6,})["\']', re.I)


def hardcoded(line):
    for m in HARD_KV.finditer(line):
        if secret_assignment(m.group(1), m.group(2), m.group(3)):
            return True
    for m in XML_PROP.finditer(line):
        if secret_assignment(m.group(1), '=', m.group(2)):
            return True
    if any(plain_value(m.group(2)) for m in SETTER.finditer(line)):
        return True
    if any(plain_value(m.group(2)) for m in INIT_PARAM.finditer(line)):
        return True
    if any(plain_value(m.group(1)) for m in GET_CONN.finditer(line)):
        return True
    lhs = re.match(r'^\s*(?:[\w<>\[\]]+\s+)?([A-Za-z_]\w*)\s*=', line)   # password = os.getenv('PW', '預設值')
    for rx in (AT_VALUE, GETENV_DEFAULT):
        for m in rx.finditer(line):
            named = secret_key_name(m.group(1), '=') or (lhs and secret_key_name(lhs.group(1), '='))
            if named and plain_value(m.group(2)) and not m.group(2).startswith('$'):
                return True
    return False


CFG_LINE = re.compile(r'^\s*(?:-\s+)?(?:(?:ENV|ARG|export|set)\s+)?["\']?([\w.\-\[\]]+)["\']?\s*[=:]\s*(.*)$', re.I)
ENV_SPACE = re.compile(r'^\s*ENV\s+([\w.\-]+)\s+([^=\s].*)$', re.I)  # Dockerfile 舊寫法 ENV KEY 值


def cfg_secret(line):
    """設定檔（.properties／.yml／.env／Dockerfile）裡 key 是密碼／金鑰、值是明碼；${…} 環境變數不算，但 ${X:預設值} 要報。
    註解掉的設定也算：值一樣進了版控。"""
    line = re.sub(r'^\s*(#+|;+|//+)\s*', '', line)
    m = CFG_LINE.match(line) or ENV_SPACE.match(line)
    if not m or not secret_key_name(m.group(1), '='):
        return False
    key = m.group(1)
    val = re.split(r'\s+#', m.group(2).strip())[0].strip().rstrip(';,').strip()
    if ENV_REF.search(val):
        return bool(re.search(r'(,|\|\||\?\?|\bor\b)\s*["\'][^"\'\s]{6,}["\']', val))
    dm = re.fullmatch(r'["\']?\$\{[^}:]+:-?(.*)\}["\']?', val)
    if dm:
        if dm.group(1).startswith('$'):        # ${A:${B}} 巢狀環境變數
            return False
        val = dm.group(1)
    return secret_assignment(key, '=', val)


CONN_PW = re.compile(r'\b(password|pwd)\s*=\s*([^;"\'\s&$]{3,})', re.I)
URL_CRED = re.compile(r'\b[a-z][a-z0-9+.\-]*://[^/\s:@\'"]+:([^/\s@\'"]+)@', re.I)


def conn_password(line, config):
    """連線字串、JDBC 網址帶密碼（Server=…;Password=…、jdbc:…?password=…、mysql://user:pass@host）。
    程式檔只看字串常值裡面（String password = (String) x 這種變數宣告不算）。"""
    parts = [line] if config else [s[1:-1] for s in STR_LIT.findall(line)]
    for part in parts:
        for m in CONN_PW.finditer(part):
            if plain_value(m.group(2)) and not m.group(2).startswith(('{', '%', '(')):
                return True
        if any(plain_value(m.group(1)) and not m.group(1).startswith(('{', '%', '$')) for m in URL_CRED.finditer(part)):
            return True
    return False


# ---------- 免登入、測試端點、監控頁 ----------
PERMIT_ALL_ANY = re.compile(r'anyRequest\(\)\s*\.\s*permitAll\(\)')
PERMIT = re.compile(r'\bpermitAll\(\)|\.ignoring\(\)|excludePathPatterns\s*\(|@PermitAll\b|\[AllowAnonymous\]|AllowAnonymous\(\)|@AllowAnonymous\b')
URL_CONTAINS = re.compile(r'getRequest(URL|URI)\(\)[^;]*\.(contains|indexOf|endsWith|matches)\s*\(')
URL_VAR = re.compile(r'\b(\w+)\s*=\s*[\w.]*getRequest(URL|URI)\(\)')   # String url = request.getRequestURL().toString();


def url_contains(line, ctx):
    """用整個網址字串判斷放行：同一行 getRequestURL().contains(…)，或先存進變數、之後 url.contains(…)。"""
    if URL_CONTAINS.search(line):
        return True
    return any(re.search(r'\b' + re.escape(v) + r'\s*\.\s*(contains|indexOf|endsWith|matches)\s*\(', line) for v in ctx['urlvars'])
TEST_ROUTE = re.compile(
    r'@(Request|Get|Post|Put|Delete|Patch)Mapping\s*\(\s*(?:(?:value|path)\s*=\s*)?\{?\s*["\']/?(test|debug|demo)(?=[/"\'\-_]|[A-Z])'
    r'|\[(Route|Http\w+)\(\s*["\']/?(api/)?(test|debug)(?=[/"\'])'
    r'|@\w+\.(route|get|post|put|delete|patch)\(\s*["\']/(test|debug)(?=[/"\'])'
    r'|\b(app|router)\.(get|post|put|delete|patch|use|all)\(\s*["\'`]/(test|debug)(?=[/"\'`])')
MONITOR_ON = [
    (re.compile(r'stat-?view-?servlet\.enabled\s*[=:]\s*["\']?true', re.I), 'Druid 監控頁開著（正式環境關掉或只給本機）'),
    (re.compile(r'management\.endpoints\.web\.exposure\.include\s*[=:]\s*["\']?\*', re.I), 'actuator 端點全開'),
    (re.compile(r'management\.security\.enabled\s*[=:]\s*["\']?false', re.I), 'actuator 關掉登入檢查'),
    (re.compile(r'spring\.h2\.console\.enabled\s*[=:]\s*["\']?true', re.I), 'h2-console 開著'),
]
SWAGGER = re.compile(r'@EnableSwagger2\b|@EnableOpenApi\b|@EnableSwaggerBootstrapUI\b|springdoc\.(swagger-ui|api-docs)\.enabled\s*[=:]\s*["\']?true'
                     r'|springfox\.documentation\.(enabled|swagger-ui\.enabled)\s*[=:]\s*["\']?true|\bUseSwaggerUI\s*\(|knife4j\.enable\s*[=:]\s*["\']?true', re.I)
DRUID_CODE = re.compile(r'\bnew\s+StatViewServlet\s*\(|\bStatViewServlet\.class\b')

# ---------- SQL、XSS、log ----------
SQL_WORDS = re.compile(r'\b(select\b[^"\'`]*\bfrom|insert\s+into|update\s+\w+\s+set|delete\s+from|where|order\s+by|group\s+by|limit)\b', re.I)


_LIT = r'("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')'
_IDENT = r'([A-Za-z_$][\w$.]*(?:\([^()]*\))?)'
CAT_R = re.compile(_LIT + r'\s*\+\s*' + _IDENT)     # "… WHERE id = " + id
CAT_L = re.compile(_IDENT + r'\s*\+\s*' + _LIT)     # where + " ORDER BY "


def _is_const(ident):
    last = re.sub(r'\(.*', '', ident).split('.')[-1]
    return last.isupper() or last.isdigit()          # BASE_SELECT、Constants.TABLE 是程式自己的常數


def sql_concat(line):
    """含 SQL 關鍵字的字串直接接上變數（+）、f-string、% 或 .format 組 SQL。常數相接（BASE_SELECT + " WHERE …"）不算。"""
    lits = [s for s in STR_LIT.findall(line)]
    if not any(SQL_WORDS.search(s) for s in lits):
        return False
    for m in CAT_R.finditer(line):
        if SQL_WORDS.search(m.group(1)) and not _is_const(m.group(2)):
            return True
    for m in CAT_L.finditer(line):
        if SQL_WORDS.search(m.group(2)) and not _is_const(m.group(1)):
            return True
    if re.search(r'\bf["\'][^"\']*\b(where|from|values|set|order\s+by)\b[^"\']*\{', line, re.I):
        return True
    if re.search(r'(execute|query|raw|createQuery|createNativeQuery|executeQuery|executeUpdate)\s*\(\s*["\'][^"\']*["\']\s*(%|\.format\()', line):
        return True
    return bool(re.search(r'`[^`]*\b(where|from|values|set)\b[^`]*\$\{', line, re.I))


MYBATIS_DOLLAR = re.compile(r'\$\{\s*\w')
MYBATIS_ANNOT = re.compile(r'@(Select|Update|Insert|Delete)\s*\(')   # 寫在 Java 註解裡的 SQL
XSS = re.compile(r'\bv-html\s*=|\.(inner|outer)HTML\s*[+]?=|\bth:utext\s*=|dangerouslySetInnerHTML|\{!!|\|\s*safe\b|document\.write(ln)?\s*\(|@Html\.Raw\s*\(')
# 「任意字＋機密關鍵字＋任意字」前後都沒上限：關鍵字重複出現的長內容會反覆重試（L-274）。
# 後面那段寫成不回頭的 *+／++，或關鍵字放在 (?=…) 裡先看一眼的，不算。
_OPEN = r'(?:\[[^\]]+\]|\\{1,2}w|\.)[*+](?![+?])'
SLOW_MASK = re.compile(_OPEN + r'(?:\((?:\?:)?[^()]*(?:passw|pwd|secret|token)[^()]*\)|(?:password|passwd|passw|pwd|secret|token))' + _OPEN, re.I)
CORS_ANY = re.compile(r'@CrossOrigin\s*\(\s*(origins\s*=\s*)?["\']\*["\']|allowedOrigins\s*\(\s*["\']\*["\']|addAllowedOrigin\s*\(\s*["\']\*["\']'
                      r'|Access-Control-Allow-Origin["\']\s*,\s*["\']\*|\bAllowAnyOrigin\s*\(')

SENS = r'(password|passwd|pwd|token|secret|cookie|idno|id_no|identity|身分證|mobile|phone|手機)'
LOG_CALL = r'(console\.log|log\.(info|debug|warn|error|trace)|logger\.\w+|logging\.\w+|Log\.[dievw]|System\.out\.print\w*|print)\s*\('


def sens_in_log(line):
    """log 印出機敏資料：機敏字是被印出的變數，或字串裡是「password={}」這種接著要填值的樣板。
    只是訊息文字（log.error("驗證 token 失敗", e)）不算。"""
    if not re.search(LOG_CALL, line, re.I):
        return False
    code = STR_LIT.sub('""', line)
    if re.search(LOG_CALL + r'.*\b\w*' + SENS, code, re.I) or re.search(LOG_CALL + r'.*\b(access|refresh)(_?token)?\b', code, re.I):
        return True
    return bool(re.search(SENS + r'\w*\s*[:=]\s*(\{\}|%[sd]|\$\{|["\']\s*\+)', line, re.I))


LOG_TOSTRING = re.compile(r'(log(ger)?\.\w+|System\.out\.print\w*)\s*\(\s*\w+\.toString\(\)\s*\)', re.I)
PW_LOG = re.compile(r'(?:\bnew\s+|\.|\b)(\w*(?:Log|Record|History)s?(?![a-z])\w*|\w*_(?:log|record|history)s?\b\w*)\s*\(([^;]*)')
PW_ARG = re.compile(r'^\s*(\w+\.)?(password|passwd|pwd)\s*$|get(Password|Passwd|Pwd)\s*\(', re.I)
PW_DECL = re.compile(r'^\s*(final\s+)?[\w<>\[\].]+\s+(password|passwd|pwd)\s*$', re.I)


def pw_into_log(line):
    """密碼寫進紀錄表：new LoginLog(user, password)、xxxLog(…, getPassword())；方法宣告（String password）不算。"""
    for m in PW_LOG.finditer(line):
        parts = call_args(m.group(2))
        if any(PW_DECL.match(p) for p in parts):
            continue
        if any(PW_ARG.search(p) for p in parts):
            return True
    return False


SQL_DUMP = re.compile(r'^--\s*(MySQL|MariaDB) dump|^--\s*PostgreSQL database dump|^--\s*Dump completed|^/\*!40101 SET|^COPY\s+[\w.]+\s*\(.*\)\s+FROM\s+stdin;', re.I)

# 機密規則的整行預篩：行裡連這些字都沒有，內建的機密規則一定不會中（大 repo 省一半以上時間，commit 前的 hook 有時間上限）。
# 新增機密規則時，它要找的字一定要在這裡。
# 比對前先把整行轉小寫、只用字面字串（不分大小寫的正規式在 40 萬行上要多花好幾秒）
SECRET_HINT = re.compile(r'pass|pwd|secret|key|token|salt|seed|credential|jwt|sign|hmac|aes|private|begin|://|akia|gh[pousr]_|github_pat'
                         r'|glpat|xox|aiza|sk[-_]|dump|40101|copy|iv')

# ---------- 規則表 ----------
# (嚴重度, 類型, 檢查函式(line, ctx) -> bool, 是否機密, 是否只看程式行（註解掉的不算）)
# 機密規則連註解也看：註解掉的金鑰一樣進了版控。
RULES = [
    ('🔴', '私鑰內容', lambda l, c: c['hint'] and bool(PRIVATE_KEY.search(l)), True, False),
    ('🔴', '雲端／平台金鑰（固定格式的 token）', lambda l, c: c['hint'] and bool(TOKEN_FORMAT.search(l)), True, False),
    ('🔴', 'JWT 簽章金鑰寫死', lambda l, c: c['hint'] and jwt_key(l), True, False),
    ('🔴', '設定檔內有明碼密碼或金鑰', lambda l, c: c['hint'] and c['config'] and cfg_secret(l), True, False),
    ('🔴', '金鑰／密碼寫死', lambda l, c: c['hint'] and not c['config'] and hardcoded(l), True, False),
    ('🔴', '連線字串或網址帶密碼', lambda l, c: c['hint'] and conn_password(l, c['config']), True, False),
    ('🔴', '資料庫匯出檔', lambda l, c: c['hint'] and c['sql'] and bool(SQL_DUMP.search(l)), True, False),
    ('🔴', '所有請求都免登入（anyRequest().permitAll）', lambda l, c: bool(PERMIT_ALL_ANY.search(l)), False, True),
    ('🔴', 'Druid 監控頁開著（正式環境關掉或只給本機）', lambda l, c: bool(MONITOR_ON[0][0].search(l)), False, True),
    ('🔴', 'actuator 端點全開', lambda l, c: bool(MONITOR_ON[1][0].search(l)), False, True),
    ('🔴', 'actuator 關掉登入檢查', lambda l, c: bool(MONITOR_ON[2][0].search(l)), False, True),
    ('🔴', 'h2-console 開著', lambda l, c: bool(MONITOR_ON[3][0].search(l)), False, True),
    ('🔴', 'SQL 用字串串接（改參數化，欄位名用白名單）', lambda l, c: not c['config'] and sql_concat(l), False, True),
    ('🔴', '機敏資料寫進 log／console', lambda l, c: not c['config'] and sens_in_log(l), False, True),
    ('🔴', '整個物件 toString 印進 log', lambda l, c: bool(LOG_TOSTRING.search(l)), False, True),
    ('🔴', '密碼寫進紀錄表（log／history 物件帶密碼）', lambda l, c: not c['config'] and pw_into_log(l), False, True),
    ('🟡', '免登入放行（逐一確認每個路徑都該公開）', lambda l, c: bool(PERMIT.search(l)), False, True),
    ('🟡', '用整個網址字串判斷放行（Host 標頭與路徑參數可偽造）', url_contains, False, True),
    ('🟡', '測試／除錯端點（正式環境要拿掉或擋）', lambda l, c: bool(TEST_ROUTE.search(l)), False, True),
    ('🟡', 'API 文件頁（swagger）開著（正式環境關掉或要登入）', lambda l, c: bool(SWAGGER.search(l)), False, True),
    ('🟡', 'Druid 監控頁（程式註冊；確認只給內部、帳密不寫死）', lambda l, c: bool(DRUID_CODE.search(l)), False, True),
    ('🟡', 'MyBatis ${} 直接拼進 SQL（改 #{}，欄位名用白名單）', lambda l, c: (c['mapper'] or bool(MYBATIS_ANNOT.search(l))) and bool(MYBATIS_DOLLAR.search(l)), False, True),
    ('🟡', '直接輸出 HTML（XSS 風險）', lambda l, c: bool(XSS.search(l)), False, True),
    ('🟡', 'CORS 允許所有來源', lambda l, c: bool(CORS_ANY.search(l)), False, True),
    ('🟡', '遮機密的正規式可能很慢（關鍵字前後都沒上限；拿最長內容限時測）', lambda l, c: not c['config'] and bool(SLOW_MASK.search(l)), False, True),
]


def load_local_rules(path=None):
    path = path or os.path.join(LOCAL, 'security-rules.tsv')
    out = []
    if not os.path.isfile(path):
        return out
    for n, raw in enumerate(open(path, encoding='utf-8-sig'), 1):
        raw = raw.rstrip('\r\n')
        if not raw.strip() or raw.lstrip().startswith('#'):
            continue
        cols = raw.split('\t')
        if len(cols) < 3:
            print(f'本地規則第 {n} 行少欄位，略過', file=sys.stderr)
            continue
        try:
            rx = re.compile(cols[2])
        except re.error as e:
            print(f'本地規則第 {n} 行正規式錯誤（{e}），略過', file=sys.stderr)
            continue
        secret = len(cols) > 3 and cols[3].strip().lower() == 'secret'
        out.append((cols[0].strip() or '🟡', cols[1].strip(), (lambda r: lambda l, c: bool(r.search(l)))(rx), secret, not secret))
    return out


# ---------- 檔案層級 ----------
# 檔案層級只認 .env、.env.local、.env.<模式>.local；Vue／Vite 的 .env.production 照慣例會進版控（只放公開變數），交給逐行規則
ENV_FILE = re.compile(r'^\.env(\.local|\.[\w\-]+\.local)?$', re.I)
KEYSTORE = re.compile(r'\.(p12|pfx|jks|keystore|bks|ppk)$|^id_(rsa|dsa|ecdsa|ed25519)$', re.I)


def file_rules(rel):
    name = os.path.basename(rel)
    if ENV_FILE.match(name):
        return [('🔴', '.env 檔進版控（放 .gitignore，改附 .env.example）')]
    if KEYSTORE.search(name):
        return [('🔴', '金鑰庫／私鑰檔進版控')]
    return []


def wanted(rel):
    parts = rel.replace('\\', '/').split('/')
    if any(p in SKIP_DIRS for p in parts[:-1]) or SKIP_FILE.search(parts[-1]):
        return False
    return rel.lower().endswith(EXT) or bool(EXTRA_NAME.match(parts[-1])) or bool(KEYSTORE.search(parts[-1]))


# 專案裡附帶的第三方前端函式庫（編輯器、日期選擇器、圖示庫）：不是專案自己的程式，誤判又多，略過並在結果註明略過幾個
ASSET_EXT = ('.js', '.mjs', '.cjs', '.css')
VENDOR_DIR = {'lib', 'libs', 'vendor', 'vendors', 'plugins', 'plugin', 'bower_components', 'third_party', 'thirdparty',
              '3rdparty', 'external', 'externals'}
VENDOR_NAME = re.compile(r'summernote|ckeditor|tinymce|jquery|bootstrap|font-?awesome|datepicker|moment|echarts|chart\.js|'
                         r'select2|layui|swiper|sweetalert|fullcalendar|dropzone|lodash|highcharts|froala|ueditor|pdf\.js|pdfjs', re.I)
LICENSE_HEAD = re.compile(r'@license|licensed under|MIT License|under the MIT|Apache License|BSD License', re.I)
# 只有放在網頁靜態資源資料夾底下的 js／css 才可能是附帶的套件；src/plugins/request.js、server/lib/db.js 是專案自己的程式
STATIC_SEG = {'static', 'public', 'assets', 'webapp', 'wwwroot', 'www', 'resources', 'web', 'content'}


TEST_PATH = re.compile(r'(?i:(^|/)(src/test|tests?|__tests__|spec|e2e)/)|(Tests?|IT)\.(java|kt|cs)$'   # 類別尾碼分大小寫（Latest.java 不算）
                       r'|(?i:\.(spec|test)\.[jt]sx?$|(^|/)test_[^/]*\.py$|_test\.(py|go)$)')


def is_test_path(rel):
    """測試程式：SQL 串接、免登入這類不會上線，只看機密（測試裡寫了真的金鑰一樣會外流）。
    src/main/ 底下的不算（例：com/x/test/TestController.java 是會上線的程式）。"""
    p = rel.replace('\\', '/')
    if re.search(r'(^|/)src/main/', p):
        return False
    return bool(TEST_PATH.search(p))


def third_party(rel, text):
    low = rel.lower().replace('\\', '/')
    if not low.endswith(ASSET_EXT):
        return False
    parts = low.split('/')
    if not any(p in STATIC_SEG for p in parts[:-1]) and 'node_modules' not in parts:
        return False
    if any(p in VENDOR_DIR for p in parts[:-1]) or VENDOR_NAME.search(parts[-1]):
        return True
    return bool(LICENSE_HEAD.search('\n'.join(text.splitlines()[:15])))


def yaml_lines(lines):
    """YAML 巢狀的 key 攤平成 a.b.c=值，讓 spring.h2.console.enabled 這類規則看得到；行號不變。"""
    stack, out = [], []
    for line in lines:
        m = re.match(r'^(\s*)(["\']?)([\w.\-]+)\2\s*:(?:\s+(.*))?\s*$', line)
        if not m or line.lstrip().startswith(('#', '-')):
            out.append(line)
            continue
        ind, key, val = len(m.group(1)), m.group(3), (m.group(4) or '').strip()
        while stack and stack[-1][0] >= ind:
            stack.pop()
        full = '.'.join([k for _, k in stack] + [key])
        if not val or val.startswith('#'):
            stack.append((ind, key))
            out.append(line)
        else:
            out.append(f'{full}={val}')
    return out


def scan_text(rel, text, only_lines=None, secrets_only=False, rules=None):
    """掃一個檔的內容。only_lines：只看這些行號（diff 模式）；None＝整個檔。回傳 [(嚴重度, 類型, 行號)]。"""
    rules = rules if rules is not None else RULES + load_local_rules()
    lines = text.splitlines()
    low = rel.lower()
    ctx = {'config': is_config(rel), 'sql': low.endswith('.sql'),
           'mapper': low.endswith('.xml') and '<mapper' in text,
           'urlvars': set() if secrets_only else {m.group(1) for m in URL_VAR.finditer(text)}}
    once = set()   # 資料庫匯出檔一個檔報一次就好
    norm = yaml_lines(lines) if low.endswith(YAML_EXT) else lines
    hits = []
    for i, (orig, line) in enumerate(zip(lines, norm), 1):
        if only_lines is not None and i not in only_lines:
            continue
        if len(line) > 4000:
            continue
        low_line = line.lower()
        if 'security-scan' in low_line and IGNORE_MARK.search(orig):
            continue
        comment = bool(COMMENT_LINE.match(orig))
        ctx['hint'] = bool(SECRET_HINT.search(low_line))
        for sev, name, fn, secret, code_only in rules:
            if secrets_only and not secret:
                continue
            if code_only and comment:
                continue
            try:
                hit = fn(line, ctx)
            except Exception:
                hit = False
            if hit:
                if name == '資料庫匯出檔':
                    if name in once:
                        break
                    once.add(name)
                hits.append((sev, name, i))
                break
    return hits


# ---------- git ----------
_DEADLINE = None   # scan(deadline=…) 設定；每個 git 子程序都只給剩下的時間，hook 才不會被 10 秒逾時中斷而放行


def _timeout(default=60):
    if _DEADLINE is None:
        return default
    left = _DEADLINE - time.monotonic()
    if left <= 0:
        raise TimeoutError('還沒開始逐檔掃描就超過時間上限')
    return left


def run_git(cmd, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, timeout=_timeout(kw.pop('default_timeout', 60)), **kw)
    except subprocess.TimeoutExpired:
        raise TimeoutError(f"git {' '.join(cmd[1:6])} 跑太久，超過時間上限")


def git(repo, *args, check=True):
    r = run_git(['git', '-c', 'core.quotepath=false', '-C', repo, *args])
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])} 失敗：{r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout.decode('utf-8', 'replace'), r.returncode


def unquote(p):
    p = p.strip()
    if p.startswith('"') and p.endswith('"'):
        p = p[1:-1].encode('latin-1', 'backslashreplace').decode('unicode_escape').encode('latin-1').decode('utf-8', 'replace')
    return p


def diff_added(repo, diff_args):
    """解析 git diff -U0，回傳 {檔案: 新增／改到的行號集合}；刪除的檔不列。"""
    out, _ = git(repo, 'diff', '-U0', '--no-color', '--no-ext-diff', '--no-renames', *diff_args)
    files, cur = {}, None
    for line in out.splitlines():
        if line.startswith('+++ '):
            p = line[4:]
            cur = None if p.strip() == '/dev/null' else unquote(p)[2:] if unquote(p).startswith('b/') else unquote(p)
            if cur is not None:
                files.setdefault(cur, set())
        elif line.startswith('@@') and cur is not None:
            m = re.match(r'@@ -\S+ \+(\d+)(?:,(\d+))? @@', line)
            if m:
                start, cnt = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
                files[cur].update(range(start, start + cnt))
    names, _ = git(repo, 'diff', '--name-only', '--diff-filter=AM', '--no-renames', '-z', *diff_args)
    for n in names.split('\0'):
        if n:
            files.setdefault(n, set())   # 二進位檔（金鑰庫）沒有行號，但檔案層級規則要看
    return files


def head_or_empty(repo):
    _, rc = git(repo, 'rev-parse', '--verify', '-q', 'HEAD', check=False)
    return 'HEAD' if rc == 0 else EMPTY_TREE


def staged_blobs(repo, rels):
    """一次讀出暫存區裡這些檔的內容（git cat-file --batch），不是每個檔開一次 git show。回傳 {路徑: bytes}。"""
    want = set(rels)
    out = run_git(['git', '-c', 'core.quotepath=false', '-C', repo, 'ls-files', '-s', '-z']).stdout.decode('utf-8', 'replace')
    shas = {}
    for entry in out.split('\0'):
        if '\t' in entry:
            meta, path = entry.split('\t', 1)
            parts = meta.split()
            if path in want and len(parts) >= 3 and parts[2] == '0':
                shas[path] = parts[1]
    if not shas:
        return {}
    order = list(shas.items())
    r = run_git(['git', '-C', repo, 'cat-file', '--batch'], input=''.join(s + '\n' for _, s in order).encode(),
                default_timeout=120)
    data, pos, res = r.stdout, 0, {}
    for path, _ in order:
        nl = data.index(b'\n', pos)
        head = data[pos:nl].split()
        pos = nl + 1
        if len(head) < 3 or head[1] == b'missing':
            continue
        size = int(head[2])
        res[path] = data[pos:pos + size]
        pos += size + 1
    return res


def read_file(repo, rel, staged, blobs=None):
    if staged:
        if blobs is not None:
            data = blobs.get(rel, b'')
        else:
            r = subprocess.run(['git', '-C', repo, 'show', f':{rel}'], capture_output=True, timeout=60)
            data = r.stdout if r.returncode == 0 else b''
    else:
        p = os.path.join(repo, rel)
        if not os.path.isfile(p) or os.path.getsize(p) > MAX_BYTES:
            return None
        data = open(p, 'rb').read()
    if len(data) > MAX_BYTES:
        return None
    return data.decode('utf-8-sig', 'replace')


def collect(repo, mode, base=None):
    """回傳 [(相對路徑, 行號集合或 None＝整個檔)]。"""
    if mode == 'all':
        try:
            out, _ = git(repo, 'ls-files', '-z', '--cached', '--others', '--exclude-standard')
            rels = [r for r in out.split('\0') if r]
        except Exception:
            rels = []
            for root, dirs, files in os.walk(repo):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                rels += [os.path.relpath(os.path.join(root, f), repo).replace('\\', '/') for f in files]
        return [(r, None) for r in rels]
    if mode == 'staged':
        return list(diff_added(repo, ['--cached', head_or_empty(repo)]).items())
    files = diff_added(repo, [base or head_or_empty(repo)])
    out, _ = git(repo, 'ls-files', '-z', '--others', '--exclude-standard')
    for r in out.split('\0'):
        if r:
            files[r] = None
    return list(files.items())


# 副檔名不在清單裡的檔（deploy_key.txt、沒有副檔名的 deploy_key）也看「私鑰內容」「固定格式的 token」兩條；這些是二進位，不讀
BINARY_EXT = re.compile(r'\.(png|jpe?g|gif|bmp|ico|webp|svgz|pdf|zip|gz|tgz|7z|rar|jar|war|ear|class|so|dll|exe|bin|woff2?|ttf|otf|eot'
                        r'|mp[34]|mov|avi|wav|xlsx?|docx?|pptx?|psd|ai|sketch|db|sqlite|dat|iso)$', re.I)
KEY_ONLY_RULES = ('私鑰內容', '雲端／平台金鑰（固定格式的 token）')


def toplevel(repo):
    """repo 的根目錄。git diff 列的路徑以根目錄為準，從子資料夾跑時要先換成根目錄，不然讀不到內容（全部 0 筆）。"""
    out, rc = git(repo, 'rev-parse', '--show-toplevel', check=False)
    if rc != 0 or not out.strip():
        raise RuntimeError('這個資料夾不是 git repo；要掃整個資料夾請加 --all')
    return os.path.normpath(out.strip())


def scan(repo, mode='diff', base=None, secrets_only=False, rules=None, stats=None, deadline=None, max_files=None):
    """回傳 (hits, 掃了幾個檔)；hits = [(嚴重度, 類型, '檔案:行號')]。stats 是 dict 時會填 vendor＝第三方檔數、ignored＝整檔略過的檔。
    第三方函式庫檔只看機密規則：別人的程式不逐行改，但金鑰誤放進去一樣會外流。
    deadline（time.monotonic() 的時間點）、max_files（diff／暫存區要掃的檔數上限）：超過就丟 TimeoutError，給有時間上限的 hook 用。"""
    global _DEADLINE
    _DEADLINE = deadline
    try:
        return _scan(repo, mode, base, secrets_only, rules, stats if stats is not None else {}, max_files)
    finally:
        _DEADLINE = None


DRUID_STARTER = re.compile(r'druid-spring-boot-starter(?:</artifactId>\s*<version>|:)\s*(\d+)\.(\d+)\.(\d+)')
DRUID_OFF = re.compile(r'(?m)^(?!\s*#).*stat-?view-?servlet\.enabled\s*[=:]\s*["\']?false', re.I)
DRUID_OFF_YAML = re.compile(r'(?m)^\s*stat-?view-?servlet\s*:\s*\n(?:\s*#.*\n)*\s*enabled\s*:\s*["\']?false', re.I)


VERSION_VAR = re.compile(r'\$\{?([\w.\-]+)\}?')


def _version_value(text, var):
    """${druid.version} → 同一個檔裡 <druid.version>1.1.9</…> 或 druidVersion = '1.1.9' 的值；找不到就原樣。"""
    k = re.escape(var.group(1))
    m = re.search(r'<' + k + r'>\s*([\d.]+)\s*</|\b' + k + r'["\']?\s*[=,]\s*["\']([\d.]+)["\']', text)
    return (m.group(1) or m.group(2)) if m else var.group(0)


def druid_default_on(repo):
    """Druid starter 1.1.9 以下不寫設定就會開監控頁，逐行規則看不到「沒寫」。回傳依賴檔的 檔案:行號。"""
    found, off = [], False
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            low, p = f.lower(), os.path.join(root, f)
            build = low == 'pom.xml' or low.endswith(('.gradle', '.gradle.kts'))
            conf = low.startswith(('application', 'bootstrap')) and low.endswith(('.properties', '.yml', '.yaml'))
            if not (build or conf):
                continue
            with open(p, encoding='utf-8', errors='replace') as h:
                text = h.read()
            if conf:
                # YAML 攤平後再看一次：enabled 不是第一個鍵時，DRUID_OFF_YAML 對不到
                flat = '\n'.join(yaml_lines(text.splitlines())) if low.endswith(('.yml', '.yaml')) else ''
                off = off or bool(DRUID_OFF.search(text) or DRUID_OFF_YAML.search(text) or DRUID_OFF.search(flat))
                continue
            # 版本寫成變數（<version>${druid.version}</version>）：同一個檔裡找得到值就代回去；行號不變
            text = VERSION_VAR.sub(lambda v: _version_value(text, v), text)
            for m in DRUID_STARTER.finditer(text):
                if tuple(map(int, m.groups())) <= (1, 1, 9):
                    line = text.count('\n', 0, m.start()) + 1
                    found.append(f'{os.path.relpath(p, repo)}:{line}'.replace('\\', '/'))
    return [] if off else found


def _scan(repo, mode, base, secrets_only, rules, stats, max_files):
    rules = rules if rules is not None else RULES + load_local_rules()
    key_rules = [r for r in rules if r[1] in KEY_ONLY_RULES]
    hits, n = [], 0
    stats.setdefault('vendor', 0)
    stats.setdefault('ignored', [])
    if mode != 'all':
        repo = toplevel(repo)
        if max_files is not None:
            args = ['--cached', head_or_empty(repo)] if mode == 'staged' else [base or head_or_empty(repo)]
            names, _ = git(repo, 'diff', '--name-only', '--no-renames', '-z', *args)
            count = len([x for x in names.split('\0') if x])
            if mode == 'diff':   # 同一段指令 git add -A 會把沒追蹤的新檔一起帶進去
                others, _ = git(repo, 'ls-files', '-z', '--others', '--exclude-standard')
                count += len([x for x in others.split('\0') if x])
            if count > max_files:
                raise TimeoutError(f'這次要 commit 的檔有 {count} 個，超過 {max_files} 個上限')
    items = collect(repo, mode, base)
    blobs = staged_blobs(repo, [rel for rel, _ in items]) if mode == 'staged' else None
    for rel, only in items:
        if _DEADLINE is not None and time.monotonic() > _DEADLINE:
            raise TimeoutError(f'掃了 {n}／{len(items)} 個檔就超過時間上限')
        parts = rel.replace('\\', '/').split('/')
        if any(p in SKIP_DIRS for p in parts[:-1]):
            continue
        full = wanted(rel)
        if not full and BINARY_EXT.search(rel):
            continue
        n += 1
        for sev, name in file_rules(rel):
            hits.append((sev, name, f'{rel}:1'))
        if KEYSTORE.search(os.path.basename(rel)):
            continue
        text = read_file(repo, rel, mode == 'staged', blobs)
        if text is None or '\0' in text[:2000]:
            continue
        if IGNORE_FILE.search('\n'.join(text.splitlines()[:15])):
            stats['ignored'].append(rel)
            continue
        if not full:
            for sev, name, i in scan_text(rel, text, only, True, key_rules):
                hits.append((sev, name, f'{rel}:{i}'))
            continue
        only_secrets = secrets_only or is_test_path(rel)
        if not secrets_only and third_party(rel, text):
            stats['vendor'] += 1
            only_secrets = True
        for sev, name, i in scan_text(rel, text, only, only_secrets, rules):
            hits.append((sev, name, f'{rel}:{i}'))
    if not secrets_only:
        hits += [('🔴', 'Druid 監控頁預設開著（starter 1.1.9 以下沒寫關閉；設 stat-view-servlet.enabled=false）', loc)
                 for loc in druid_default_on(repo)]
    hits.sort(key=lambda h: ('🔴🟡⚪'.find(h[0][:1]) if h[0][:1] in '🔴🟡⚪' else 9, h[1], h[2]))
    return hits, n


def main():
    ap = argparse.ArgumentParser(description='交付前資安掃描（只列檔案:行號與類型，不印值）')
    ap.add_argument('repo')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--all', action='store_true', help='全專案基準掃描')
    g.add_argument('--staged', action='store_true', help='只看暫存區')
    g.add_argument('--base', help='相對這個分支／commit 改到的行')
    ap.add_argument('--secrets-only', action='store_true')
    ap.add_argument('--summary', action='store_true')
    ap.add_argument('--out')
    a = ap.parse_args()
    repo = os.path.abspath(a.repo)
    if not os.path.isdir(repo):
        print(f'找不到資料夾：{repo}', file=sys.stderr)
        return 2
    mode = 'all' if a.all else 'staged' if a.staged else 'diff'
    try:
        stats = {}
        hits, n = scan(repo, mode, a.base, a.secrets_only, stats=stats)
    except Exception as e:
        print(f'掃描失敗：{e}', file=sys.stderr)
        return 2
    scope = {'all': '全專案', 'staged': '暫存區（commit 前）', 'diff': f'這次改到的行（相對 {a.base or "HEAD"}，含沒追蹤的新檔）'}[mode]
    red = sum(1 for h in hits if h[0].startswith('🔴'))
    lines = [f'資安掃描｜範圍：{scope}｜{n} 個檔' + ('｜只看機密' if a.secrets_only else '')]
    if a.summary:
        counts = {}
        for sev, name, _ in hits:
            counts[(sev, name)] = counts.get((sev, name), 0) + 1
        lines += ['| 嚴重度 | 類型 | 筆數 |', '|---|---|---|'] + [f'| {s} | {t} | {c} |' for (s, t), c in counts.items()]
    else:
        lines += ['| 嚴重度 | 類型 | 位置 |', '|---|---|---|'] + [f'| {s} | {t} | `{loc}` |' for s, t, loc in hits]
    if stats.get('ignored'):
        lines.append(f'整檔略過 {len(stats["ignored"])} 個檔（檔頭標了 security-scan: ignore-file，請確認理由）'
                     + ('' if a.summary else f'：{"、".join(stats["ignored"])}'))
    if stats.get('vendor'):
        lines.append(f'{stats["vendor"]} 個第三方前端函式庫檔只看機密（放在 lib／vendor／plugins 資料夾、知名套件名稱，或檔頭有授權聲明的 js／css）；'
                     '其他規則略過。這些檔該改用套件管理，不是逐行修。')
    lines.append(f'共 {len(hits)} 筆（🔴 {red}、🟡 {len(hits) - red}）。每一筆都要人工打開確認；0 筆不代表安全，'
                 '登入檢查漏掉哪支 API 這類邏輯問題要照 edge-case-checklist §8 看程式、實測。')
    text = '\n'.join(lines)
    if a.out:
        open(a.out, 'w', encoding='utf-8').write(text + '\n')
    print(text)
    return 1 if red else 0


if __name__ == '__main__':
    sys.exit(main())
