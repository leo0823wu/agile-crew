# 我的寫作習慣

文件寫手每次寫文件前讀 `common` 節＋那一類的節；交件前用 `scripts/check_doc_style.py <檔案> --type <代號>` 檢查。
怎麼用、每一類的通用規格，見技能 `references/writing.md`。

**格式規定**（腳本靠這個找，不要改）：每一類的節名寫成 `## <代號>｜<名稱>`；機器檢查的規則放在 ```` ```check ```` 區塊，一行一條。
每條習慣寫：規則一句話（日期，原話）。被糾正第二次的規則要加進 check 區塊。

## common｜所有文件

- （例）同一件事只寫在一個地方。

```check
no_duplicate_heading
```

## exec｜給最高主管／一級主管的報告

- 結構：
- 格式：
- 放哪裡：

```check
```

## manual｜給內部使用者的操作手冊

```check
```

## guide｜給消費者的平台說明

```check
```

## memo｜部門布達

```check
```

## slides｜簡報

```check
```

## tech｜技術文件

```check
```

## confirm｜給需求方確認的文件

照技能 `references/confirm-doc.md`，交件前另外跑 `scripts/check_plain_doc.py`。

```check
```

## incident｜事件報告／復盤

```check
```

## notice｜給同仁的提醒、對外公告、信件

```check
```
