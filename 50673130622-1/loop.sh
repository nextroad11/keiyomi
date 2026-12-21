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
end=$((SECONDS + 345*60)); n=0; fails=0
while [ $SECONDS -lt $end ]; do
  h=$(TZ=Asia/Tokyo date +%H)
  if [ "1" != "1" ] && { [ "$h" -eq 6 ] || [ "$h" -eq 7 ]; }; then echo "8時まで待つ"; sleep 60; continue; fi
  if [ "1" != "1" ] && { [ "$h" -lt 8 ] || [ "$h" -ge 18 ]; }; then echo "時間外"; break; fi
  git pull -q --ff-only origin trial7-main || true
  python scraper/daily.py --data data --odds odds --done-flag /tmp/daily_done; rc=$?
  if [ $rc -eq 3 ]; then fails=$((fails+1)); echo "JRAに届かない（${fails}回続けて）"; elif [ $rc -ne 0 ]; then echo "この回は失敗（次の分に続ける）"; else fails=0; fi
  if [ "${fails:-0}" -ge 4 ]; then
    # この実行機からJRAに届かない状態が続いた。保存して、別の実行機で取り直す
    save; echo "別の実行機に切り替える"
    gh workflow run daily.yml --ref main -f force=1 -R trial/none || true
    break
  fi
  python model/predict.py --data data --odds odds || echo "予想の計算に失敗（次の分に続ける）"
  n=$((n+1))
  if [ -f /tmp/keiyomi_save_now ]; then rm -f /tmp/keiyomi_save_now; save   # 買い目の確定・通知の直後はすぐ保存
  elif [ $((n % 5)) -eq 0 ]; then save; fi
  [ -f /tmp/daily_done ] && break
  sec=$(date +%S); sleep $((60 - 10#$sec))   # 10# がないと 08・09 秒が8進数とみなされて止まる
done
save
# 時間切れ（約6時間）で終わったのに、まだ全レースが終わっていなければ、定時実行を待たずに次の実行を自分で起動して引き継ぐ
# （12/12 は定時実行が動かず、14時から取得が止まった）
h=$(TZ=Asia/Tokyo date +%H)
if [ $SECONDS -ge $end ] && [ ! -f /tmp/daily_done ] && { [ "$h" -lt 18 ] || [ "1" = "1" ]; }; then
  echo "次の実行に引き継ぐ"
  gh workflow run daily.yml --ref main -f force=1 -R trial/none || true
fi

