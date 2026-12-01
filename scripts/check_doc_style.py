# -*- coding: utf-8 -*-
r"""照「寫作習慣檔」檢查一份文件的格式,交件前跑。

為什麼:同一位使用者對文件格式的要求(不要表格、不要分號、標題不重複、不要列別單位的事)
  每次都要重講一次;文字規則擋不住,改成把習慣寫成可以機器檢查的規則。
用法:python -X utf8 -I check_doc_style.py <文件.md|.txt> --type <類型代號> [--profile <習慣檔>]
      python -X utf8 -I check_doc_style.py --list [--profile <習慣檔>]     列出有哪些類型
  習慣檔預設 <本地>/writing-style.md。格式:
    ## <類型代號>｜<類型名稱>
    (給人看的習慣說明)
    ```check
    no_table
    max_items: 5
    forbid: 詞一, 詞二
    ```
  代號 common 的那一節套用到所有類型。
可以用的規則:
  no_table              不能有表格
  no_semicolon          不能有全形分號
  no_colon              正文不能有全形冒號(文件大標題、第一個章節標題之前的表頭不算)
  no_bullets            不能用「- 」「* 」項目符號(要用編號)
  no_duplicate_heading  標題不能重複(比對時去掉編號)
  max_items: N          同一個標題底下,最外層的編號項目最多 N 項
  max_item_chars: N     每個條列項目最多 N 個字
  forbid: 甲, 乙        不能出現的詞
  require: 甲|乙        至少要出現其中一個
  heading_order: 甲 > 乙 > 丙   標題裡含這些字的,要照這個順序出現
結束碼:0 通過;1 有不符合;2 用法或習慣檔有問題。
"""
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
LOCAL = os.environ.get("AGILE_CREW_LOCAL") or os.environ.get("DEV_TEAM_LOCAL") or os.path.join(os.path.expanduser("~"), ".claude", "agile-crew-local")
KNOWN = ("no_table", "no_semicolon", "no_colon", "no_bullets", "no_duplicate_heading", "max_items", "max_item_chars", "forbid", "require", "heading_order")
SEC = re.compile(r"^##\s+([A-Za-z0-9_-]+)\s*[｜|]\s*(.+?)\s*$")
HEAD = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
NUM_ITEM = re.compile(r"^(\s*)(?:[0-9０-９]+[.)]\s+|[0-9０-９]+、\s*|[(（][0-9０-９]+[)）]\s*|[①-⑳]\s*)(.*)$")


def read_lines(path, what):
    """讀成行;BOM 去掉。讀不到就講清楚並以結束碼 2 結束(不跟「有不符合」的 1 混在一起)"""
    try:
        return open(path, encoding="utf-8-sig").read().splitlines()
    except (OSError, UnicodeDecodeError) as e:
        reason = "不是 UTF-8 編碼,請另存成 UTF-8" if isinstance(e, UnicodeDecodeError) else "找不到這個檔,或它不是檔案"
        print(f"讀不到{what}:{path}({reason})")
        sys.exit(2)
BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")
HEAD_NUM = re.compile(r"^\s*(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）|\([一二三四五六七八九十]+\)|\d+[.、])\s*")


def load_profile(path):
    """回傳 {代號: (名稱, [(規則, 參數, 行號)])}"""
    if not os.path.exists(path):
        return None
    types, cur, in_check = {}, None, False
    for no, line in enumerate(read_lines(path, "習慣檔"), 1):
        m = SEC.match(line)
        if m and not in_check:
            cur = m.group(1)
            types[cur] = (m.group(2), [])
            continue
        if line.strip().startswith("```"):
            in_check = (not in_check) and line.strip() == "```check"
            continue
        if in_check and cur and line.strip() and not line.strip().startswith("#"):
            name, _, arg = line.strip().partition(":")
            types[cur][1].append((name.strip(), arg.strip(), no))
    return types


def strip_code(lines):
    """程式碼區塊裡的內容不檢查(換成空行,行號不變)"""
    out, fenced = [], False
    for l in lines:
        if l.strip().startswith("```"):
            fenced = not fenced
            out.append("")
        else:
            out.append("" if fenced else l)
    return out


def check(lines, rules):
    problems = []
    heads = [(i, len(m.group(1)), m.group(2)) for i, l in enumerate(lines, 1) for m in [HEAD.match(l)] if m]
    for name, arg, pno in rules:
        if name not in KNOWN:
            problems.append(f"習慣檔第 {pno} 行的規則「{name}」這支腳本不認得(可用:{'、'.join(KNOWN)})")
        elif name in ("forbid", "require", "heading_order") and not arg:
            problems.append(f"習慣檔第 {pno} 行的 {name} 後面沒有寫內容")
        elif name == "no_table":
            hit = [i for i, l in enumerate(lines, 1) if l.lstrip().startswith("|")]
            if hit:
                problems.append(f"有表格({len(hit)} 行,第一處在第 {hit[0]} 行):改成文字或編號條列")
        elif name == "no_semicolon":
            hit = [i for i, l in enumerate(lines, 1) if "；" in l]
            if hit:
                problems.append(f"有全形分號 {len(hit)} 行(第 {'、'.join(map(str, hit[:5]))} 行):改成句號,或拆成下一個小點")
        elif name == "no_colon":
            body = next((i for i, lv, _ in heads if lv >= 2), 1)
            hit = [i for i, l in enumerate(lines, 1) if i >= body and "：" in l]
            if hit:
                problems.append(f"正文有全形冒號 {len(hit)} 行(第 {'、'.join(map(str, hit[:5]))} 行):改寫成一句話,或拆成標題加小點")
        elif name == "no_bullets":
            hit = [i for i, l in enumerate(lines, 1) if BULLET.match(l)]
            if hit:
                problems.append(f"用了項目符號 {len(hit)} 行(第一處在第 {hit[0]} 行):改成編號")
        elif name == "no_duplicate_heading":
            seen = {}
            for i, _, text in heads:
                key = re.sub(r"[\s*_`]", "", HEAD_NUM.sub("", text))
                if key in seen:
                    problems.append(f"標題重複:第 {seen[key]} 行與第 {i} 行都是「{key}」,同一件事只寫一處")
                else:
                    seen[key] = i
        elif name in ("max_items", "max_item_chars"):
            if not arg.isdigit():
                problems.append(f"習慣檔第 {pno} 行 {name} 後面要接數字")
                continue
            limit = int(arg)
            if name == "max_item_chars":
                for i, l in enumerate(lines, 1):
                    m = NUM_ITEM.match(l) or BULLET.match(l)
                    if m and len(m.group(2)) > limit:
                        problems.append(f"第 {i} 行的條列項目 {len(m.group(2))} 字,超過 {limit} 字:拆成幾個小點,一點講一件事")
            else:
                title, count, start = "(開頭)", 0, 0
                for i, l in enumerate(lines + ["# 結尾"], 1):
                    h = HEAD.match(l)
                    if h:
                        if count > limit:
                            problems.append(f"「{title}」底下有 {count} 項(第 {start} 行起),超過 {limit} 項:把同一類的整合在一起")
                        title, count, start = h.group(2), 0, i
                    else:
                        m = NUM_ITEM.match(l)
                        if m and not m.group(1):
                            count += 1
        elif name == "forbid":
            for word in [w.strip() for w in re.split(r"[,，、]", arg) if w.strip()]:
                hit = [i for i, l in enumerate(lines, 1) if word in l]
                if hit:
                    problems.append(f"出現不該有的「{word}」{len(hit)} 處(第 {'、'.join(map(str, hit[:5]))} 行)")
        elif name == "require":
            words = [w.strip() for w in arg.split("|") if w.strip()]
            if not any(w in l for w in words for l in lines):
                problems.append(f"沒有出現「{'」或「'.join(words)}」")
        elif name == "heading_order":
            keys = [k.strip() for k in arg.split(">") if k.strip()]
            # 每個關鍵字都從「上一個找到的位置之後」找:文件大標題剛好含後面的關鍵字時不會誤判
            last, wrong = 0, False
            for k in keys:
                at = next((i for i, _, text in heads if i > last and k in text), None)
                if at is not None:
                    last = at
                elif any(k in text for _, _, text in heads):
                    wrong = True
                else:
                    problems.append(f"沒有含「{k}」的標題(固定順序:{' → '.join(keys)})")
            if wrong:
                problems.append(f"標題順序不對,要照:{' → '.join(keys)}")
    return problems


def main():
    argv = sys.argv[1:]
    def opt(flag):
        return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else None
    profile = opt("--profile") or os.path.join(LOCAL, "writing-style.md")
    types = load_profile(profile)
    if types is None:
        print(f"找不到習慣檔:{profile}\n先照技能 templates/writing-style.md 建一份(或跑 scripts/init_local.py)。")
        sys.exit(2)
    if "--list" in argv:
        for code, (title, rules) in types.items():
            print(f"{code}｜{title}(檢查 {len(rules)} 條)")
        sys.exit(0)
    skip = {opt("--profile"), opt("--type")}
    files = [a for a in argv if not a.startswith("--") and a not in skip]
    kind = opt("--type")
    if not files or not kind:
        print(__doc__)
        sys.exit(2)
    if kind not in types:
        print(f"習慣檔裡沒有類型「{kind}」。現有:{'、'.join(types) or '(空)'}")
        sys.exit(2)
    rules = list(types.get("common", ("", []))[1]) + (list(types[kind][1]) if kind != "common" else [])
    lines = strip_code(read_lines(files[0], "文件"))
    problems = check(lines, rules)
    label = f"文件格式檢查({kind}｜{types[kind][0]},{len(rules)} 條)"
    if problems:
        print(f"{label}:{len(problems)} 項要改")
        for p in problems:
            print("  - " + p)
        sys.exit(1)
    print(f"{label}:通過")


if __name__ == "__main__":
    main()
