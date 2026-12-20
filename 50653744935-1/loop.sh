save() {
  for d in data odds raw; do
    git -C $d add -A
    git -C $d diff --cached --quiet && continue
    # 第4回指示書 第3項：元データ（raw）の保存は、この分の残りが少なければ後回しにする（次の分の取得を遅らせない）。最後の保存（引数 final）は必ず行う
    if [ "$d" = raw ] && [ "${1:-}" != final ] && [ $((60 - 10#$(date +%S))) -lt 20 ]; then echo "元データの保存を後回し（この分の残り $((60 - 10#$(date +%S)))秒）"; rawdef=1; continue; fi
    git -C $d commit -q -m "開催日の取得 $(TZ=Asia/Tokyo date '+%m/%d %H:%M')"
    b=$(git -C $d branch --show-current)
    for i in 1 2 3 4; do
      # data の保存が成功したら、その状態の台帳・予測時点の記録の行数と先頭ハッシュを実行ログに控える（中身は出さない）
      git -C $d push -q -u origin "$b" && { [ "$d" = data ] && [ -f config/collect.json ] && [ -f scraper/prerace.py ] && python scraper/prerace.py anchor data || true; break; }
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
  git pull -q --ff-only origin trial7-gh || true
  # 1分ごとに最新のコードに入れ替わるので、そのときのコードが --raw を知っている場合だけ渡す（元に戻した直後も止まらないように）
  rawarg=""; grep -q -- '"--raw"' scraper/daily.py && rawarg="--raw raw"
  t1=$(date +%s.%N); rawdef=0
  python scraper/daily.py --data data --odds odds $rawarg --done-flag /tmp/daily_done; rc=$?
  t2=$(date +%s.%N)
  if [ $rc -eq 3 ]; then fails=$((fails+1)); echo "JRAに届かない（${fails}回続けて）"; elif [ $rc -ne 0 ]; then echo "この回は失敗（次の分に続ける）"; else fails=0; fi
  if [ "${fails:-0}" -ge 4 ]; then
    # この実行機からJRAに届かない状態が続いた。保存して、別の実行機で取り直す
    save; echo "別の実行機に切り替える"
    gh workflow run daily.yml --ref main -f force=1 -R trial/none || true
    break
  fi
  python model/predict.py --data data --odds odds || echo "予想の計算に失敗（次の分に続ける）"
  t3=$(date +%s.%N)
  n=$((n+1))
  if [ -f /tmp/keiyomi_save_now ]; then rm -f /tmp/keiyomi_save_now; save   # 買い目の確定・通知の直後はすぐ保存
  elif [ $((n % 5)) -eq 0 ]; then save; fi
  t4=$(date +%s.%N)
  # 追加の時点（15分前など）は、取得・予想・保存が済んだ後の、この分の残り時間にだけ取る（第4回指示書 第3項：既存の取得を遅らせない）。
  # 締め切りは次の分の境目の8秒前。超えそうなら止め、境目の2秒前には必ず打ち切る（次の分の取得は、これまでどおり境目に始まる）
  left=$((60 - 10#$(date +%S)))
  if [ -f config/collect.json ] && grep -q -- '"--extra-only"' scraper/daily.py && [ $left -ge 20 ]; then
    timeout -s KILL $((left - 2)) python scraper/daily.py --data data --odds odds $rawarg --extra-only --until $(( $(date +%s) + left - 8 )) || echo "追加の時点を打ち切り（次の分の取得を優先）"
  fi
  t5=$(date +%s.%N)
  # 1回ごとの所要時間（取得・予想・保存・追加）。分が飛んだときの遅れの記録に使う（/tmp だけ。保存はしない）
  python -c "import json;print(json.dumps({'start':$t1,'daily':round($t2-$t1,2),'predict':round($t3-$t2,2),'save':round($t4-$t3,2),'extra':round($t5-$t4,2),'raw_deferred':$rawdef}))" >> /tmp/keiyomi_timing.jsonl 2>/dev/null || true
  # 設定ありのときだけ、所要時間の1行を実行ログにも出す（12/19 の確認：通信・保存・予想の時間と遅れ。秒数だけで中身は出さない）
  if [ -f config/collect.json ]; then tail -1 /tmp/keiyomi_timing.jsonl 2>/dev/null | sed 's/^/TIMING /'; fi
  [ -f /tmp/daily_done ] && break
  sec=$(date +%S); sleep $((60 - 10#$sec))   # 10# がないと 08・09 秒が8進数とみなされて止まる
done
save final
# 時間切れ（約6時間）で終わったのに、まだ全レースが終わっていなければ、定時実行を待たずに次の実行を自分で起動して引き継ぐ
# （12/12 は定時実行が動かず、14時から取得が止まった）
h=$(TZ=Asia/Tokyo date +%H)
if [ $SECONDS -ge $end ] && [ ! -f /tmp/daily_done ] && { [ "$h" -lt 18 ] || [ "1" = "1" ]; }; then
  echo "次の実行に引き継ぐ"
  gh workflow run daily.yml --ref main -f force=1 -R trial/none || true
fi

