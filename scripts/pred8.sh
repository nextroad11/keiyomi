#!/bin/bash
# 第8回 A（G1）：予想係。取得係が公開した最新の写し（ID）だけを予想する。設計は docs/SPEC_split_v8.md。
# 写しの上で予想し、出力（予想係の持ち物）を公開する。取得係・保存係を待たせない。JRA には要求を出さない。
# 止める：$R8/STOP を作る。KEIYOMI8_ONCE=1 なら、新しい写しがあれば1回だけ予想して終わる（最後の保存の前）。
R8=${KEIYOMI8_ROOT:-/tmp/keiyomi8}; W=$R8/work; last=""
[ -f "$R8/pred/LATEST" ] && last=$(cat "$R8/pred/LATEST")
while [ ! -f "$R8/STOP" ]; do
  id=$(cat "$R8/snap/LATEST" 2>/dev/null)
  if [ -z "$id" ] || [ "$id" = "$last" ]; then [ "${KEIYOMI8_ONCE:-}" = 1 ] && break; sleep 1; continue; fi
  ts=$(date +%s.%N)
  if ! python3 scripts/split8.py prepare --root "$R8" --id "$id" --work "$W" --data data; then echo "予想係：作業場所を作れない（$id）"; last=$id; continue; fi
  tp=$(date +%s.%N)
  python model/predict.py --data "$W/data" --odds "$W/odds"; rc=$?
  te=$(date +%s.%N)
  if [ $rc -eq 0 ]; then python3 scripts/split8.py finish --root "$R8" --id "$id" --work "$W" || echo "予想係：出力を公開しない（$id）"
  else echo "予想係：予想の計算に失敗（$id、終了コード $rc）"; fi
  python3 -c "import json;print(json.dumps({'who':'予想係','id':'$id','prepare':round($tp-$ts,2),'predict':round($te-$tp,2),'rc':$rc}))" >> "$R8/timing.jsonl" 2>/dev/null || true
  last=$id
  [ "${KEIYOMI8_ONCE:-}" = 1 ] && break   # 最後の保存の前の1回だけ
done
