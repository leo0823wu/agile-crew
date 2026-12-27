"""整頁版面檢查：在各種寬度下量「整頁有沒有被撐寬」「哪個元素超出視窗」「表格格子有沒有被擠成一字一行」。

為什麼要有這支：版面撐破、格子擠成直排，連續好幾個需求都是 UI/UX 子代理或需求方才抓到（L-084、L-278）；
規則寫在清單裡（edge-case-checklist §6「交 QA 前自己先量一次」）仍一再沒量。這支一行跑完，主控交 QA 前自己就看得到。
（只看「一排項目」壓字用 check_text_overflow.py。）

用法：
  python -I -X utf8 check_page_layout.py <網址> [<網址>…] [--widths 375,768,1280] [--scope "<CSS 選擇器>"]
        [--before "<JS：量測前先執行，例如登入後展開區塊>"] [--storage <Playwright storage_state.json，已登入用>]
        [--table-widths 1280]  （哪些寬度出現「一字一行」算失敗；手機寬的表格常本來就左右捲，預設只列出不算失敗）

  例：python -I -X utf8 check_page_layout.py http://localhost:8080/admin/list --scope ".content"

  結束碼：0＝全部通過、1＝有寬度不通過、2＝頁面打不開。
  判斷：①innerWidth 不等於設定寬或 scrollWidth 大於視窗寬＝整頁被撐寬；②元素右緣超出視窗（列前幾個，告訴你是誰撐的）；
        ③表格格子（td／th）裡看得到的字有 3 行以上、而且大多數行寬不到兩個字＝一字一行。

需求：playwright（本機有 Edge 就用 channel=msedge）。
"""
import argparse
import asyncio
import json
import sys

from playwright.async_api import async_playwright

sys.stdout.reconfigure(encoding="utf-8")

PROBE = """([scope, setW]) => {
  // 用設定寬比，不用 innerWidth：手機模式下內容太寬，瀏覽器會把 innerWidth 一起撐大（edge-case-checklist §6）
  const vw = setW, root = scope ? document.querySelector(scope) : document.body;
  const out = [], sq = [];
  if (root) {
    root.querySelectorAll('*').forEach(e => {
      const r = e.getBoundingClientRect();
      if (!r.width || getComputedStyle(e).position === 'fixed') return;
      // 自己會左右捲的容器裡的東西不算撐破整頁
      for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
        const ox = getComputedStyle(p).overflowX; if (ox === 'auto' || ox === 'scroll' || ox === 'hidden') return;
      }
      if (r.right > vw + 1) out.push(e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') +
        [...e.classList].slice(0, 2).map(c => '.' + c).join('') + ' right=' + Math.round(r.right) +
        ' 「' + (e.innerText || '').trim().slice(0, 20) + '」');
    });
    root.querySelectorAll('td, th').forEach(c => {
      const t = (c.innerText || '').replace(/\\s/g, ''); if (t.length < 3 || !c.getBoundingClientRect().width) return;
      const lines = new Map(), tw = document.createTreeWalker(c, NodeFilter.SHOW_TEXT);
      for (let n; (n = tw.nextNode());) {
        if (!n.textContent.trim()) continue;
        const pr = n.parentElement.getBoundingClientRect(); if (pr.width <= 2) continue;  // 螢幕閱讀器專用的隱藏字
        const rg = document.createRange(); rg.selectNodeContents(n);
        [...rg.getClientRects()].filter(x => x.width > 2).forEach(x => {
          const k = Math.round(x.top); lines.set(k, Math.max(lines.get(k) || 0, x.width));
        });
      }
      const fs = parseFloat(getComputedStyle(c).fontSize), ws = [...lines.values()];
      const narrow = ws.filter(x => x < fs * 2.2).length;
      if (ws.length >= 3 && narrow >= 3 && narrow >= ws.length * 0.6) sq.push(t.slice(0, 10) + '（' + ws.length + ' 行）');
    });
  }
  return {vw, iw: window.innerWidth, sw: document.documentElement.scrollWidth, found: !!root,
          over: out.slice(0, 8), overCount: out.length, squeezed: sq.slice(0, 8)};
}"""


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--widths", default="375,768,1280")
    ap.add_argument("--table-widths", default="1280")
    ap.add_argument("--scope", default="")
    ap.add_argument("--before", default="")
    ap.add_argument("--storage", default="")
    a = ap.parse_args()
    widths = [int(w) for w in a.widths.split(",")]
    strict_tbl = {int(w) for w in a.table_widths.split(",") if w}
    fails = broken = 0
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="msedge", args=["--no-proxy-server", "--disable-gpu"])
        for url in a.urls:
            for w in widths:
                mobile = w < 768
                ctx = await b.new_context(viewport={"width": w, "height": 900}, is_mobile=mobile, has_touch=mobile,
                                          storage_state=a.storage or None)
                pg = await ctx.new_page()
                try:
                    await pg.goto(url, wait_until="domcontentloaded")
                except Exception as e:
                    print("✗", w, url, "打不開：", str(e).splitlines()[0])
                    broken += 1
                    await ctx.close()
                    continue
                await pg.wait_for_timeout(1200)
                if a.before:
                    await pg.evaluate(f"() => {{ {a.before} }}")
                    await pg.wait_for_timeout(400)
                r = await pg.evaluate(PROBE, [a.scope, w])
                bad = []
                if not r["found"]:
                    bad.append(f"--scope「{a.scope}」沒抓到")
                if r["iw"] != w or r["sw"] > r["iw"] + 1:
                    bad.append(f"整頁被撐寬（設定 {w}、innerWidth {r['iw']}、scrollWidth {r['sw']}）")
                if r["overCount"]:
                    bad.append(f"{r['overCount']} 個元素超出視窗")
                sq_fail = bool(r["squeezed"]) and w in strict_tbl
                if sq_fail:
                    bad.append("表格格子一字一行")
                fails += bool(bad)
                print("✗" if bad else "✓", w, url, "；".join(bad) or "OK")
                for o in r["over"]:
                    print("    超出：", o)
                if r["squeezed"]:
                    print("    一字一行%s：%s" % ("" if sq_fail else "（這個寬度只列出、不算失敗）", "、".join(r["squeezed"])))
                await ctx.close()
        await b.close()
    if broken:
        print("RESULT BROKEN")
        sys.exit(2)
    print("RESULT", "FAIL" if fails else "PASS")
    sys.exit(1 if fails else 0)


asyncio.run(main())
