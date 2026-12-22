#!/bin/bash
# 第8回 A（G1・G2）：GitHub 実環境（または手元）で、ある版のワークフロー「1分ごとに取得」のループを、偽のサイト・架空データで実時間に動かす。
# 第7回の trial7/run_day.sh を元に、次を足した：
#  - 版ごとのコード（CODE。旧版 795a4c94・第7回 28cddd4f・第8回の候補）の .github/workflows/daily.yml からループを取り出す（コードの自動更新は止める）
#  - 偽のサイトの要求ごとの記録（reqlog.jsonl）、python の起動ごとの終了コードと live の更新（slots.jsonl）
#  - 予想の障害（predsleep：次の予想の前に N 秒止める／predkill：動いている予想を SIGKILL）を、どの版にも同じ形で入れる（python の包み）
#  - 試験の終わり（stop_min：開始から N 分で /tmp/daily_done を作る。開催が終わらなくても止める）
# JRA にはアクセスしない（python は届かない代理を通す。偽のサイトが requests の代わりになる）。データは架空。合言葉は試験用。
# 使い方：bash trial8/run_day8.sh <場面ファイル> <出力先> <コードの場所> <データの組の名前（ブランチの頭）>
set -u
SCEN=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); OUT=$(mkdir -p "$2" && cd "$2" && pwd); CODE=$(cd "$3" && pwd); BR=$4
HZ=$(cd "$(dirname "$0")" && pwd)
J() { python3 -c "import json,sys;d=json.load(open('$SCEN'));v=d.get('$1','$2');print(json.dumps(v) if isinstance(v,(list,dict)) else v)"; }
export T8_T0=${T8_T0:-$(J t0 "")}
log() { echo "$(TZ=Asia/Tokyo date +%H:%M:%S) $*" | tee -a "$OUT/steps.log"; }
if [ -n "$T8_T0" ]; then while [ "$(date +%s)" -lt "$T8_T0" ]; do sleep 1; done; fi
TODAY=$(TZ=Asia/Tokyo date +%Y%m%d); T0=${T8_T0:-$(date +%s)}
NR=$(J races 12); FIRST=$(J first_min 30); GAP=$(J gap_min 2); VEN=$(J venues '["06"]'); STOP=$(J stop_min 120)
RACES=$(python3 -c "
import json,datetime as dt
t0=float($T0); ven=json.loads('$VEN'); o={}
for i in range($NR):
    j=ven[i%len(ven)]; k=i//len(ven)+1; t=t0+($FIRST+$GAP*i)*60
    o[f'{j}-{k}']=dt.datetime.fromtimestamp(t,dt.timezone(dt.timedelta(hours=9))).strftime('%H:%M')
print(json.dumps(o))")
log "開始 コード=$(git -C "$CODE" rev-parse HEAD 2>/dev/null || cat "$CODE/.t8_sha" 2>/dev/null) 場面=$(basename "$SCEN") レース=$NR 場=$VEN 実行=${GITHUB_RUN_ID:-手元}/${GITHUB_RUN_ATTEMPT:-}"
cd "$CODE"
url="${T8_URL:-https://x-access-token:${GH_TOKEN_PUSH:-}@github.com/${GITHUB_REPOSITORY:-}}"
git clone -q --depth 1 --branch $BR-data "$url" data && git clone -q --depth 1 --branch $BR-odds "$url" odds || { log "データの組 $BR を取れない（止める）"; exit 1; }
rb="$BR-raw-$TODAY"
if git ls-remote --exit-code "$url" "refs/heads/$rb" >/dev/null 2>&1; then git clone -q --depth 1 --branch "$rb" "$url" raw; else mkdir raw && git -C raw init -q -b "$rb" && git -C raw remote add origin "$url"; fi
for d in data odds raw; do git -C $d config user.name "keiyomi-trial8"; git -C $d config user.email "41898282+github-actions[bot]@users.noreply.github.com"; done
python3 - "$CODE/.github/workflows/daily.yml" > "$OUT/loop.sh" <<'PY'
import yaml, sys
y = yaml.safe_load(open(sys.argv[1]))
st = [s for s in y["jobs"]["daily"]["steps"] if s.get("name") == "1分ごとに取得"][0]["run"]
st = st.replace("${{ github.event.inputs.force }}", "1").replace("${{ github.event.inputs.force || '0' }}", "1").replace("${{ github.repository }}", "trial/none")
st = st.replace("git pull -q --ff-only origin main", "true   # 試験：コードは固定の版（自動の更新をしない）")
print(st)
PY
[ -s "$OUT/loop.sh" ] || { log "ループの本文を取り出せない（止める）"; exit 1; }
sha256sum "$OUT/loop.sh" "$CODE/.github/workflows/daily.yml" > "$OUT/loop.sha256"
mkdir -p "$CODE/.t8bin"; REALGIT=$(command -v git); REALPY=$(command -v python3)
cat > "$CODE/.t8bin/git" <<SH
#!/bin/bash
s=\$(date +%s.%N); "$REALGIT" "\$@"; rc=\$?; e=\$(date +%s.%N)
echo "{\"git\": \"\$(echo "\$*" | sed 's/x-access-token:[^@]*@/x-access-token:***@/g' | tr -d '"')\", \"start\": \$s, \"end\": \$e, \"rc\": \$rc}" | cut -c1-400 >> "$OUT/git.jsonl"; exit \$rc
SH
printf '#!/bin/bash\necho "gh は試験では何もしない: $*"\nexit 0\n' > "$CODE/.t8bin/gh"
cat > "$CODE/.t8bin/python" <<SH
#!/bin/bash
# 試験の包み：通信は届かない代理へ（JRA に届かない）。予想の障害の注入。daily.py の本体は終了コードと live の更新を記録する
export HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 http_proxy=http://127.0.0.1:9
case " \$* " in
  *model/predict.py*)
    if [ -f "$OUT/pred_off" ]; then echo "{\"t\": \$(date +%s.%N), \"fault\": \"predoff\"}" >> "$OUT/faults.jsonl"; exit 0; fi   # 取得だけの試験（予想を動かさない）
    if [ -f "$OUT/fault_pred_sleep" ]; then s=\$(cat "$OUT/fault_pred_sleep"); rm -f "$OUT/fault_pred_sleep"; echo "{\"t\": \$(date +%s.%N), \"fault\": \"predsleep\", \"secs\": \$s}" >> "$OUT/faults.jsonl"; sleep "\$s"; fi ;;
esac
lv="data/enc/live/$TODAY.json"; m0=\$(stat -c %Y.%N "\$lv" 2>/dev/null || echo 0); s=\$(date +%s.%N)
"$REALPY" "\$@"; rc=\$?
e=\$(date +%s.%N); m1=\$(stat -c %Y.%N "\$lv" 2>/dev/null || echo 0)
case " \$* " in *scraper/daily.py*) k=daily; case " \$* " in *--extra-only*) k=extra;; esac ;; *model/predict.py*) k=predict ;; *) k=other ;; esac
[ "\$k" = other ] || echo "{\"kind\": \"\$k\", \"start\": \$s, \"end\": \$e, \"rc\": \$rc, \"live_before\": \"\$m0\", \"live_after\": \"\$m1\", \"cwd\": \"\$(pwd)\"}" >> "$OUT/slots.jsonl"
exit \$rc
SH
cp "$CODE/.t8bin/python" "$CODE/.t8bin/python3"
chmod +x "$CODE/.t8bin/"*
export PATH="$CODE/.t8bin:$PATH" APP_PASS=test-only-not-real KEIYOMI_DEV=0 NTFY_TOPIC= GH_TOKEN= FAKEJRA=1 FAKEJRA_HARNESS="$HZ/harness" FAKEJRA_RACES="$RACES" FAKEJRA_CTRL="$OUT/ctrl.json" \
       FAKEJRA_REQLOG="$OUT/reqlog.jsonl" LT_CARDS="$CODE/data/cards_synth.json" LT_TIMING="$OUT/py.jsonl" PYTHONPATH="$HZ/site" FAKEJRA_T0=$T0
echo "{\"latency\": $(J latency 0.3), \"jitter\": $(J jitter 0.2)}" > "$OUT/ctrl.json"; rm -rf /tmp/daily_done /tmp/keiyomi_save_now /tmp/keiyomi_timing.jsonl /tmp/keiyomi_feat_* /tmp/keiyomi8
[ "$(J pred_off False)" = True ] && { touch "$OUT/pred_off"; log "場面：予想を動かさない（取得だけ）"; }
python3 "$HZ/preflight8.py" "$SCEN" "$OUT" "$CODE" "$T0" "$RACES" || { log "予行の機械確認に失敗（本試験をしない）"; exit 2; }
( while true; do echo "{\"t\": $(date +%s.%N), \"load\": \"$(cut -d' ' -f1-3 /proc/loadavg)\", \"mem_avail_kb\": $(awk '/MemAvailable/{print $2}' /proc/meminfo), \"disk_avail_kb\": $(df -k . | awk 'NR==2{print $4}'), \"cpu\": \"$(head -1 /proc/stat | cut -c6-)\"}" >> "$OUT/res.jsonl"; sleep 1; done ) &
RES=$!
python3 - "$SCEN" > "$OUT/events.tsv" <<'PY'
import json,sys
for m,k,v in json.load(open(sys.argv[1])).get("events",[]): print(f"{m}\t{k}\t{json.dumps(v)}")
PY
printf '%s\tstop\t""\n' "$STOP" >> "$OUT/events.tsv"
alive() { pgrep -f "$OUT/loop.sh" >/dev/null; }
( sleep 5
while IFS=$'\t' read -r m k v; do
  while [ "$(date +%s)" -lt "$(python3 -c "print(int($T0 + float($m)*60))")" ]; do sleep 1; alive || exit 0; done
  v=$(echo "$v" | sed 's/^"//; s/"$//')
  case "$k" in
    ctrl) echo "$v" | sed 's/\\"/"/g' > "$OUT/ctrl.json"; log "場面：通信 $(cat "$OUT/ctrl.json")" ;;
    predsleep) echo "$v" > "$OUT/fault_pred_sleep"; log "場面：次の予想の前に ${v}秒止める" ;;
    predoff) touch "$OUT/pred_off"; log "場面：予想を動かさない（取得だけ）" ;;
    predon) rm -f "$OUT/pred_off"; log "場面：予想を戻す" ;;
    predkill) p=""; for i in $(seq 1 240); do p=$(pgrep -f "model/predict.py" | head -1); [ -n "$p" ] && break; sleep 0.5; done
      if [ -n "$p" ]; then kill -9 "$p" 2>/dev/null && { log "場面：予想 pid=$p を SIGKILL"; echo "{\"t\": $(date +%s.%N), \"fault\": \"predkill\", \"pid\": $p}" >> "$OUT/faults.jsonl"; }; else log "予想が見つからない"; fi ;;
    killmain)
      p=""; for i in $(seq 1 120); do p=$(pgrep -f "scraper/daily.py --data data --odds odds" | while read q; do grep -qa -- "--extra-only" /proc/$q/cmdline || echo $q; done | head -1); [ -n "$p" ] && break; sleep 0.5; done
      if [ -n "$p" ]; then sleep "$v"; kill -9 "$p" 2>/dev/null && { log "場面：取得の本体 pid=$p を SIGKILL"; echo "{\"t\": $(date +%s.%N), \"fault\": \"killmain\", \"pid\": $p}" >> "$OUT/faults.jsonl"; } || log "取得の本体は止める前に終わった"; else log "取得の本体が見つからない"; fi ;;
    ledgerro) d="$CODE/data/enc/ledger/$TODAY"; mkdir -p "$d"; chmod a-w "$d"; log "場面：台帳の書き込みができない"; echo "{\"t\": $(date +%s.%N), \"fault\": \"ledgerro\"}" >> "$OUT/faults.jsonl" ;;
    ledgerrw) chmod u+w "$CODE/data/enc/ledger/$TODAY" 2>/dev/null; log "台帳の書き込みを戻す" ;;
    stop) touch /tmp/daily_done; log "試験の終わり（開始から ${m} 分）" ;;
  esac
done < "$OUT/events.tsv" ) &
INJ=$!
bash "$OUT/loop.sh" 2>&1 | tee "$OUT/loop.log"
log "ループ終了 ${PIPESTATUS[0]}"
kill $INJ $RES 2>/dev/null
cp /tmp/keiyomi_timing.jsonl "$OUT/timing.jsonl" 2>/dev/null; cp -r /tmp/keiyomi8/log.jsonl "$OUT/split8_log.jsonl" 2>/dev/null; cp /tmp/keiyomi8/timing.jsonl "$OUT/split8_timing.jsonl" 2>/dev/null
echo "{\"t0\": $T0, \"today\": \"$TODAY\", \"races\": $RACES, \"stop_min\": $STOP, \"br\": \"$BR\"}" > "$OUT/run.json"
for d in data odds raw; do git -C "$CODE/$d" log --format='%H %ct %s' -n 400 > "$OUT/commits_$d.txt" 2>/dev/null; git -C "$CODE/$d" status --porcelain | head -50 > "$OUT/status_$d.txt"; done
T8_CODE="$CODE" python3 "$HZ/slots8.py" "$OUT" > "$OUT/slots_summary.json" 2> "$OUT/slots_summary.err" || true
log "終わり"
