#!/bin/bash
# 第8回 A（G1）：保存係。5分ごと（と、予想係が「すぐ保存」の印を出したとき）に、最新の予想の出力を作業木へ写し、
# 作業木のロックの中で add・commit だけを行い、ロックの外で push する（取得係を待たせない）。設計は docs/SPEC_split_v8.md。
# 引数 final：最後の保存（待たずに1回だけ行い、元データの後回しをしない）。
R8=${KEIYOMI8_ROOT:-/tmp/keiyomi8}; LK=$R8/tree.lock; EVERY=${KEIYOMI8_SAVE_EVERY:-300}; last=0
once() {
  ts=$(date +%s.%N)
  exec 9>"$LK"; flock 9; tl=$(date +%s.%N)
  python3 scripts/split8.py collect --root "$R8" --data data || echo "保存係：予想の出力を写せない（前の出力のまま）"
  for d in data odds raw; do
    [ -d $d/.git ] || continue
    git -C $d add -A; git -C $d diff --cached --quiet && continue
    git -C $d commit -q -m "開催日の取得 $(TZ=Asia/Tokyo date '+%m/%d %H:%M')"
  done
  flock -u 9; tu=$(date +%s.%N)
  for d in data odds raw; do
    [ -d $d/.git ] || continue
    b=$(git -C $d branch --show-current)
    [ "$(git -C $d rev-list --count origin/$b..HEAD 2>/dev/null || echo 1)" = 0 ] && continue
    for i in 1 2 3 4; do
      git -C $d push -q -u origin "$b" && { [ "$d" = data ] && [ -f config/collect.json ] && [ -f scraper/prerace.py ] && python scraper/prerace.py anchor data || true; break; }
      exec 9>"$LK"; flock 9   # 重ね直しは作業木を変えるので、ロックの中で
      git -C $d rebase --abort 2>/dev/null
      git -C $d pull -q --rebase -X theirs origin "$b" || { git -C $d rebase --abort 2>/dev/null; git -C $d pull -q --no-rebase -X ours origin "$b"; }
      flock -u 9
    done
  done
  te=$(date +%s.%N)
  python3 -c "import json;print(json.dumps({'who':'保存係','lockwait':round($tl-$ts,2),'locked':round($tu-$tl,2),'total':round($te-$ts,2)}))" >> "$R8/timing.jsonl" 2>/dev/null || true
}
if [ "${1:-}" = final ]; then once; exit 0; fi
while [ ! -f "$R8/STOP" ]; do
  if [ -f /tmp/keiyomi_save_now ] || [ $(( $(date +%s) - last )) -ge $EVERY ]; then
    rm -f /tmp/keiyomi_save_now; once; last=$(date +%s)
  fi
  sleep 1
done
