#!/bin/bash
# restart_precheck.sh 第 3a 項（只在容器裡的 log）的測試：在本機用 alpine 起兩個測試容器，跑完刪掉。
# 用法：bash test_restart_precheck.sh        （要能跑 docker、本機有 alpine 映像；Windows 用 Git Bash）
# 換別份腳本測（改壞對照用）：SCRIPT=<路徑> bash test_restart_precheck.sh
# 全部通過 exit 0。
export MSYS_NO_PATHCONV=1   # Windows Git Bash 不要把 /app 改寫成 C:/Program Files/Git/app
DIR=$(cd "$(dirname "$0")" && pwd)
SCRIPT=${SCRIPT:-$DIR/restart_precheck.sh}
docker image inspect alpine >/dev/null 2>&1 || { echo "本機沒有 alpine 映像，跳過（docker pull alpine 後再跑）"; exit 2; }
ID=rpctest$$
A=${ID}_a; B=${ID}_b; C=${ID}_c
HT=$(mktemp -d); echo old > "$HT/bound.log"
HP="$(cd "$HT" && (pwd -W 2>/dev/null || pwd))/bound.log"   # Windows 的 Docker Desktop 要 C:/ 開頭的主機路徑
cleanup() { docker rm -f "$A" "$B" "$C" >/dev/null 2>&1; docker volume rm "${ID}_va" "${ID}_vb" >/dev/null 2>&1; rm -rf "$HT"; }
trap cleanup EXIT
pass=0; fail=0
ok() { pass=$((pass + 1)); }
bad() { fail=$((fail + 1)); echo "FAIL $*"; }
has() { echo "$OUT" | grep -q -F -- "$1" && ok || bad "$2：輸出應該要有「$1」"; }
hasnt() { echo "$OUT" | grep -q -F -- "$1" && bad "$2：輸出不應該有「$1」" || ok; }
sec3a() { echo "$FULL" | awk '/^-- 3a\./ {on = 1; next} /^-- / {on = 0} on'; }

# A：/app/logs 兩個檔（存取紀錄＋catalina.out）、名稱有空白的資料夾一個檔，都沒掛載；
#    /app/mounted 掛了磁碟區，裡面的 log 不算；/app/data/notes.txt 不是 log（歸第 3 項管）
docker run -d --name "$A" -v "${ID}_va:/app/mounted" alpine sh -c '
  mkdir -p /app/logs "/app/my logs" /app/mounted/logs /app/data
  echo GET > /app/logs/localhost_access_log.2026-12-10.txt; echo started > /app/logs/catalina.out
  echo x > "/app/my logs/app.log"; echo y > /app/mounted/logs/keep.log; echo z > /app/data/notes.txt
  sleep 600' >/dev/null
# B：log 只寫在掛載的資料夾
docker run -d --name "$B" -v "${ID}_vb:/app/logs" alpine sh -c 'echo y > /app/logs/app.log; sleep 600' >/dev/null
# C：單一檔案掛載（docker diff 會列出 A /app/logs/bound.log，要靠「排除掛載點」才不會誤報）
docker run -d --name "$C" -v "$HP:/app/logs/bound.log" alpine sh -c 'echo new >> /app/logs/bound.log; sleep 600' >/dev/null
# A 再加一個名稱有 $、反引號、單雙引號的資料夾：印出的 docker cp 指令要能直接貼上跑
WEIRD='/app/odd $HOME `id` it'"'"'s "q"'
docker exec "$A" sh -c 'mkdir -p "$1" && echo w > "$1/odd.log"' _ "$WEIRD"
sleep 2

FULL=$(bash "$SCRIPT" "$A" 2>&1); OUT=$(sec3a)
has "/app/logs：2 個檔" "A 在跑：/app/logs 分組"
has "/app/my logs：1 個檔" "A 在跑：資料夾名稱有空白"
has "⚠ 有 4 個 log 檔只在容器裡" "A 在跑：要警告"
has "docker cp '$A:/app/logs'" "A 在跑：附複製指令"
CPLINE=$(echo "$OUT" | grep "docker cp" | grep "odd" | sed 's/^ *//')
(cd "$HT" && bash -c "$CPLINE" >/dev/null 2>&1)
ls "$HT"/*odd*/odd.log >/dev/null 2>&1 && ok || bad "A 在跑：特殊字元資料夾的複製指令貼上要能跑（印出：$CPLINE）"
hasnt "/app/mounted" "A 在跑：掛載出來的不算"
hasnt "notes.txt" "A 在跑：不是 log 的檔不算"
hasnt "沒有" "A 在跑：不該說沒有"
OUT=$FULL
hasnt "沒有問題，可以重啟" "A 在跑：⚠ 要算進結果"

FULL=$(bash "$SCRIPT" "$B" 2>&1); OUT=$(sec3a)
has "沒有" "B：log 都在掛載的資料夾 → 沒有"
hasnt "⚠" "B：不該警告"

FULL=$(bash "$SCRIPT" "$C" 2>&1); OUT=$(sec3a)
has "沒有" "C：單一檔案掛載出來的 log 不算 → 沒有"
hasnt "bound.log" "C：不該列出掛載的檔"

docker stop -t 1 "$A" >/dev/null
FULL=$(bash "$SCRIPT" "$A" 2>&1); OUT=$(sec3a)
has "⚠ 有 4 個 log 檔只在容器裡" "A 停著：照樣警告（docker diff 停著也能查）"
has "大小不明" "A 停著：量不到大小要講"

echo "restart_precheck 3a 測試：pass=$pass fail=$fail"
[ "$fail" = 0 ]
