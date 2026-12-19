#!/bin/bash
# GitHub への保存（git push）の所要時間（第6回指示書 第4項）。本番のデータは使わない：中身は乱数（暗号化された本番のファイルと同じく圧縮の効かない文字）。
# 本番の保存1回分の変更の大きさは、手元の負荷試験で測った値に合わせる（data 4〜15ファイル・約0.3MB、odds 1〜2ファイル・約0.3MB、raw 7〜21ファイル・1ファイル約30〜80KB）。
# 書き込む先は試験用のブランチ trial-push-data・trial-push-odds・trial-push-raw だけ（本番の main・data・odds・raw-* には書かない）。
set -u
N=${1:-40}; OUT=$(mkdir -p "$2" && cd "$2" && pwd); REPO_URL=$3
W=$(mktemp -d); cd "$W"
rnd() { head -c $(( $1 * 3 / 4 )) /dev/urandom | base64 -w0 > "$2"; }
for b in data odds raw; do
  mkdir $b; cd $b; git init -q -b trial-push-$b; git config user.name keiyomi-bot; git config user.email bot@invalid
  git remote add origin "$REPO_URL"
  # 本番の data・odds に近い量の既存のファイル（試験の大きさを小さくするため、数を減らしている：data 400・odds 200 ファイル、各約60KB）
  case $b in data) k=400;; odds) k=200;; raw) k=0;; esac
  mkdir -p enc/x; for i in $(seq 1 $k); do rnd 60000 enc/x/seed_$i.json; done; echo seed > README
  git add -A; git commit -qm "試験の元（乱数）"; s=$(date +%s.%N); git push -q -f -u origin trial-push-$b; e=$(date +%s.%N)
  echo "{\"seed\": \"$b\", \"sec\": $(echo "$e - $s" | bc)}" >> "$OUT/push.jsonl"; cd ..
done
for i in $(seq 1 $N); do
  t0=$(date +%s)
  # data：4ファイル（3回に1回は11ファイル）、合計約0.3MB
  nd=4; [ $((i % 3)) = 0 ] && nd=11
  for j in $(seq 1 $nd); do rnd $(( 300000 / nd )) data/enc/x/live_$j.json; done
  no=$(( 1 + i % 2 )); for j in $(seq 1 $no); do rnd $(( 300000 / no )) odds/enc/x/live_$j.json; done
  nr=$(( 7 * (1 + i % 3) )); for j in $(seq 1 $nr); do rnd $(( 30000 + RANDOM % 50000 )) raw/enc/x/p_${i}_$j.json; done
  for b in data odds raw; do
    (cd $b; git add -A; git commit -qm "保存 $i"; s=$(date +%s.%N); git push -q origin trial-push-$b; rc=$?; e=$(date +%s.%N)
     echo "{\"i\": $i, \"branch\": \"$b\", \"sec\": $(echo "$e - $s" | bc), \"rc\": $rc}" >> "$OUT/push.jsonl")
  done
  sl=$(( 60 - ($(date +%s) - t0) )); [ $sl -gt 0 ] && sleep $sl
done
python3 - "$OUT/push.jsonl" <<'PY'
import sys, json, statistics
x = [json.loads(l) for l in open(sys.argv[1])]
for b in ("data", "odds", "raw"):
    s = sorted(r["sec"] for r in x if r.get("branch") == b and r.get("rc") == 0); f = sum(1 for r in x if r.get("branch") == b and r.get("rc") != 0)
    q = lambda p: s[min(len(s) - 1, int(p * (len(s) - 1) + 0.5))]
    print(f"push {b}：{len(s)}回（失敗 {f}） 中央値 {statistics.median(s):.2f}秒 95% {q(0.95):.2f} 99% {q(0.99):.2f} 最大 {max(s):.2f}")
tot = {}
for r in x:
    if "i" in r and r.get("rc") == 0: tot[r["i"]] = tot.get(r["i"], 0) + r["sec"]
s = sorted(tot.values()); q = lambda p: s[min(len(s) - 1, int(p * (len(s) - 1) + 0.5))]
print(f"保存1回（3つの push の合計）：中央値 {statistics.median(s):.2f}秒 95% {q(0.95):.2f} 99% {q(0.99):.2f} 最大 {max(s):.2f}")
PY
