save() {
  for d in data odds; do
    git -C $d add -A
    git -C $d diff --cached --quiet && continue
    git -C $d commit -q -m "開催日の取得 $(TZ=Asia/Tokyo date '+%m/%d %H:%M')"
    b=$(git -C $d branch --show-current)
    for i in 1 2 3 4; do
      git -C $d push -q -u origin "$b" && break
      git -C $d rebase --abort 2>/dev/null
      # ぶつかったら当日の取得（こちら）を優先して重ねる
      git -C $d pull -q --rebase -X theirs origin "$b" || { git -C $d rebase --abort 2>/dev/null; git -C $d pull -q --no-rebase -X ours origin "$b"; }
    done
  done
}
set +e   # 1回の失敗でループ全体を止めない
# Step 1（取得と予想の分離）：config/split.json に "split": true があるときだけ、取得と予想を分けて動かす（docs/SPEC_split_v8.md）。
# 取得係（このループ）は予想と保存を待たない。予想係（scripts/pred8.sh）と保存係（scripts/save8.sh）は裏で動き、落ちたら10秒後に起こし直す。
# 設定が無い・false のときは、これまでとまったく同じ動き（取得→予想→5回ごとに保存）。
SPLIT=0; R8=/tmp/keiyomi8; LK=$R8/tree.lock
if [ -f config/split.json ] && [ -f scripts/split8.py ] && python3 -c "import json,sys;sys.exit(0 if json.load(open('config/split.json')).get('split') is True else 1)"; then
  SPLIT=1; mkdir -p $R8; rm -f $R8/STOP
  ( while [ ! -f $R8/STOP ]; do bash scripts/pred8.sh; [ -f $R8/STOP ] || { echo "予想係を起こし直す"; sleep 10; }; done ) &
  ( while [ ! -f $R8/STOP ]; do bash scripts/save8.sh; [ -f $R8/STOP ] || { echo "保存係を起こし直す"; sleep 10; }; done ) &
  echo "取得と予想を分けて動かす（Step 1）"
fi
split_final() {   # 予想係・保存係を止め、最新の写しをもう1回予想して、最後の保存をする
  touch $R8/STOP; wait
  rm -f $R8/STOP; KEIYOMI8_ONCE=1 bash scripts/pred8.sh
  bash scripts/save8.sh final
}
# 予想係が止まっていないかの見張り：最後の予想の公開から10分を超えたら、1回だけ通知する（取得は続ける）
pred_alert=0
end=$((SECONDS + 345*60)); n=0; fails=0
while [ $SECONDS -lt $end ]; do
  h=$(TZ=Asia/Tokyo date +%H)
  if [ "1" != "1" ] && { [ "$h" -eq 6 ] || [ "$h" -eq 7 ]; }; then echo "8時まで待つ"; sleep 60; continue; fi
  if [ "1" != "1" ] && { [ "$h" -lt 8 ] || [ "$h" -ge 18 ]; }; then echo "時間外"; break; fi
  true   # 試験：コードは固定の版（自動の更新をしない） || true
  t1=$(date +%s)
  if [ $SPLIT = 1 ]; then exec 9>$LK; flock 9; fi   # 作業木のロック（保存係の commit の間だけ待つ）
  python scraper/daily.py --data data --odds odds --done-flag /tmp/daily_done; rc=$?
  if [ $rc -eq 3 ]; then fails=$((fails+1)); echo "JRAに届かない（${fails}回続けて）"; elif [ $rc -ne 0 ]; then echo "この回は失敗（次の分に続ける）"; else fails=0; fi
  if [ "${fails:-0}" -ge 4 ]; then
    # この実行機からJRAに届かない状態が続いた。保存して、別の実行機で取り直す
    if [ $SPLIT = 1 ]; then flock -u 9; split_final; else save; fi; echo "別の実行機に切り替える"
    gh workflow run daily.yml --ref main -f force=1 -R trial/none || true
    break
  fi
  if [ $SPLIT = 1 ]; then   # 分けて動かすとき：この分の写しを公開して予想係に渡す。予想と保存は裏で（ここでは待たない）
    n=$((n+1))
    python3 scripts/split8.py publish --root $R8 --data data --odds odds --slot $(TZ=Asia/Tokyo date -d @$t1 +%H%M) >/dev/null || echo "写しの公開に失敗（この分は予想に渡らない）"
    flock -u 9
    lp=$(stat -c %Y $R8/pred/LATEST 2>/dev/null || echo 0)
    if [ $pred_alert = 0 ] && [ $n -ge 10 ] && [ $(( $(date +%s) - lp )) -gt 600 ]; then
      pred_alert=1; echo "予想係が10分以上、予想を公開していない"
      python3 -c "import sys;sys.path.insert(0,'scraper');import notify;notify.send('競読み：予想が止まっています','取得は続いています。予想係が10分以上予想を出していません。')" 2>/dev/null || true
    fi
  else
  python model/predict.py --data data --odds odds || echo "予想の計算に失敗（次の分に続ける）"
  n=$((n+1))
  if [ -f /tmp/keiyomi_save_now ]; then rm -f /tmp/keiyomi_save_now; save   # 買い目の確定・通知の直後はすぐ保存
  elif [ $((n % 5)) -eq 0 ]; then save; fi
  fi
  [ -f /tmp/daily_done ] && break
  sec=$(date +%S); sleep $((60 - 10#$sec))   # 10# がないと 08・09 秒が8進数とみなされて止まる
done
if [ $SPLIT = 1 ]; then split_final; else save; fi
# 時間切れ（約6時間）で終わったのに、まだ全レースが終わっていなければ、定時実行を待たずに次の実行を自分で起動して引き継ぐ
# （12/12 は定時実行が動かず、14時から取得が止まった）
h=$(TZ=Asia/Tokyo date +%H)
if [ $SECONDS -ge $end ] && [ ! -f /tmp/daily_done ] && { [ "$h" -lt 18 ] || [ "1" = "1" ]; }; then
  echo "次の実行に引き継ぐ"
  gh workflow run daily.yml --ref main -f force=1 -R trial/none || true
fi

