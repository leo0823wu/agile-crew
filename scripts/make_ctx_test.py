"""Write a temporary (never committed) Spring context-load test whose DB pools give up fast.
usage: make_ctx_test.py <test-dir> <package>"""
import os, sys
d, pkg = sys.argv[1], sys.argv[2]
names = ['first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth', 'eleventh']
props = []
for n in names:
    b = f'spring.datasource.druid.{n}.'
    props += [b + 'max-wait=3000', b + 'break-after-acquire-failure=true', b + 'connection-error-retry-attempts=1', b + 'initial-size=0']
body = ',\n\t\t'.join('"' + p + '"' for p in props)
src = f'''package {pkg};

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;

/** 暫時的啟動檢查，不 commit：連不到資料庫就快速放棄，只驗證 bean 與設定鍵都對得上 */
@SpringBootTest(properties = {{
\t\t{body}
}})
class ZzTmpContextLoadsTest {{
\t@Test
\tvoid contextLoads() {{
\t}}
}}
'''
os.makedirs(d, exist_ok=True)
open(os.path.join(d, 'ZzTmpContextLoadsTest.java'), 'w', encoding='utf-8').write(src)
print('written')
