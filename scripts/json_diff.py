"""逐欄比兩份 JSON 回應（舊系統 vs 新系統），找畫面看不出來的差別。

由來（L-132）：要求新系統跟舊的一模一樣，畫面比過了，回傳資料的日期早 8 小時、欄位名大小寫、數字變成字串都沒看到。

用法：
  python -X utf8 -I json_diff.py <舊.json> <新.json>
  python -X utf8 -I json_diff.py <舊資料夾> <新資料夾>      同檔名一對一比（含子資料夾），只有一邊有的也列出來
  --shape    只比欄位名、型別、格式（日期長怎樣、是不是數字字串），不比值；兩邊資料本來就不同時用
  --max N    每一對最多列幾項（預設 30）

每次執行先跑內建對照組（故意弄錯的一對要抓得到），抓不到就停，不會把「沒比到」說成「一樣」。
結束碼：0 一樣、1 有不同、2 比不了（檔案讀不到、不是 JSON、一對都沒有）。只讀檔，不連線、不寫檔。
"""
import argparse
import json
import os
import re
import sys
from decimal import Decimal

sys.stdout.reconfigure(encoding="utf-8")
MISSING = object()


def shape(v):
    """值的樣子：型別＋格式。日期時間只留版型（9999-99-99），看得出格式變了，看不出值。"""
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true/false"
    if isinstance(v, (int, float, Decimal)):
        return "數字"
    if isinstance(v, dict):
        return "物件"
    if isinstance(v, list):
        return "陣列"
    if re.fullmatch(r"-?\d+(?:\.\d+)?", v):
        return "數字字串"
    pattern = re.sub(r"\d", "9", v)
    return pattern if re.fullmatch(r"(?=.*9)[9:\-/ .TZ+]+", pattern) else "文字"


def show(v):
    if isinstance(v, Decimal):
        return str(v)
    text = json.dumps(v, ensure_ascii=False, default=str)
    return text if len(text) <= 60 else text[:57] + "…"


def diff_values(old, new, path="$"):
    """逐一比每個位置的型別與值。1 和 1.0、1 和 "1"、1 和 true 都算不同。"""
    if type(old) is not type(new):
        yield f"{path}：舊 {shape(old)} {show(old)}｜新 {shape(new)} {show(new)}"
    elif isinstance(old, dict):
        for k in list(old) + [k for k in new if k not in old]:
            a, b = old.get(k, MISSING), new.get(k, MISSING)
            if b is MISSING:
                yield f"{path}.{k}：舊有、新沒有"
            elif a is MISSING:
                yield f"{path}.{k}：新多出來的"
            else:
                yield from diff_values(a, b, f"{path}.{k}")
    elif isinstance(old, list):
        if len(old) != len(new):
            yield f"{path}：筆數不同，舊 {len(old)}｜新 {len(new)}"
        for i, (a, b) in enumerate(zip(old, new)):
            yield from diff_values(a, b, f"{path}[{i}]")
    elif old != new:
        yield f"{path}：舊 {show(old)}｜新 {show(new)}"


def shapes(v, path="$", out=None):
    """每個欄位（陣列裡的合在一起）出現過哪些樣子。"""
    out = {} if out is None else out
    out.setdefault(path, set()).add(shape(v))
    if isinstance(v, dict):
        for k, x in v.items():
            shapes(x, f"{path}.{k}", out)
    elif isinstance(v, list):
        for x in v:
            shapes(x, path + "[]", out)
        rows = [x for x in v if isinstance(x, dict)]
        for k in {k for x in rows for k in x}:
            if any(k not in x for x in rows):
                out[f"{path}[].{k}"].add("有些列沒有這欄")
    return out


def diff_shapes(old, new):
    a, b = shapes(old), shapes(new)
    for k in list(a) + [k for k in b if k not in a]:
        if k not in b:
            # 陣列是空的，裡面的欄位就看不到，不能說「沒有」
            yield f"{k}：舊有、新沒有" + ("（新的陣列是空的，沒比到）" if _under_empty(k, b) else "")
        elif k not in a:
            yield f"{k}：新多出來的" + ("（舊的陣列是空的，沒比到）" if _under_empty(k, a) else "")
        elif a[k] - {"null"} != b[k] - {"null"} and a[k] != b[k]:
            yield f"{k}：舊 {'、'.join(sorted(a[k]))}｜新 {'、'.join(sorted(b[k]))}"


def _under_empty(path, seen):
    i = path.rfind("[]")
    while i >= 0:
        if path[:i] in seen and path[:i + 2] not in seen:
            return True
        i = path.rfind("[]", 0, i)
    return False


def self_check():
    """對照組：一樣的要說一樣，三種常見的不同都要抓到。"""
    old = [{"id": 1, "Name": "a", "day": "2026-01-02 08:00:00"}]
    bad = [[{"id": "1", "Name": "a", "day": "2026-01-02 08:00:00"}],
           [{"id": 1, "name": "a", "day": "2026-01-02 08:00:00"}],
           [{"id": 1, "Name": "a", "day": "2026-01-02T08:00:00"}]]
    for fn in (diff_values, diff_shapes):
        if list(fn(old, json.loads(json.dumps(old)))) or not all(list(fn(old, b)) for b in bad):
            return False
    return bool(list(diff_values(old, [dict(old[0], day="2026-01-02 00:00:00")])))


def _object(items):
    keys = [k for k, _ in items]
    twice = {k for k in keys if keys.count(k) > 1} if len(set(keys)) < len(keys) else None
    if twice:
        raise ValueError(f"同一個物件裡欄位重複：{sorted(twice)[0]}")
    return dict(items)


def _constant(name):
    raise ValueError(f"有 {name}，不是標準 JSON")


def load(path):
    """小數用 Decimal 讀，位數多的才不會被四捨五入成一樣；重複欄位、NaN 比不出對錯，當成比不了。"""
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f, parse_float=Decimal, parse_constant=_constant, object_pairs_hook=_object)


def json_files(folder):
    """資料夾裡（含子資料夾）的 .json，用相對路徑當名稱。"""
    return {os.path.relpath(os.path.join(d, f), folder).replace("\\", "/")
            for d, _, files in os.walk(folder) for f in files if f.lower().endswith(".json")}


def pairs(old, new):
    """回傳 (要比的 [(名稱, 舊檔, 新檔)], 只有一邊有的檔名)。"""
    if os.path.isdir(old) and os.path.isdir(new):
        a, b = json_files(old), json_files(new)
        return ([(f, os.path.join(old, f), os.path.join(new, f)) for f in sorted(a & b)],
                [f"{f}：只有{'舊' if f in a else '新'}的有" for f in sorted(a ^ b)])
    return [(os.path.basename(new), old, new)], []


def main():
    ap = argparse.ArgumentParser(description="逐欄比兩份 JSON 回應")
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--shape", action="store_true")
    ap.add_argument("--max", type=int, default=30)
    a = ap.parse_args()
    if not self_check():
        print("內建對照組沒過，這支腳本壞了，結果不能用")
        return 2
    todo, lonely = pairs(a.old, a.new)
    if not todo:
        print("沒有可以比的檔（兩個資料夾裡沒有同名的 .json）")
        return 2
    differ, broken = 0, 0
    for name, p, q in todo:
        try:
            old, new = load(p), load(q)
            found = list(diff_shapes(old, new) if a.shape else diff_values(old, new))
        except (OSError, ValueError, RecursionError) as e:      # 不是 JSON、編碼不對、檔案不在
            broken += 1
            print(f"比不了 {name}：{type(e).__name__} {str(e)[:120]}")
            continue
        if found:
            differ += 1
            print(f"不同 {name}（{len(found)} 項）")
            for line in found[:a.max]:
                print("   " + line)
            if len(found) > a.max:
                print(f"   …另有 {len(found) - a.max} 項，用 --max 看全部")
    for line in lonely:
        print("沒比 " + line)
    print(f"比了 {len(todo) - broken} 對：不同 {differ}、比不了 {broken}、只有一邊有 {len(lonely)}"
          + ("（只比欄位名與格式，沒比值）" if a.shape else ""))
    if broken or lonely:
        return 2
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
