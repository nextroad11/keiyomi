#!/bin/bash
# 第7回指示書 第3項（GitHub 実環境試験）・第4項（取得の安定化）：GitHub Actions の実行機の上で、候補のワークフロー「1分ごとに取得」の
# ループ（trial7/daily.yml.candidate＝候補 a6d1611d の .github/workflows/daily.yml と同じ中身）を実時間で動かす。
# - JRA にはアクセスしない（偽のサイト trial7/site/sitecustomize.py。python には届かない代理を指定）。
# - データは架空（trial7/gen_synth.py）。保存は試験用ブランチ trial7-data・trial7-odds・trial7-raw-日付 だけ（本番の data・odds・raw・main には書かない）。
# - 合言葉は試験用（test-only-not-real）。Secrets は使わない。gh は何もしない包みに替える（本番のワークフローを起こさない）。
# 使い方（ワークフローの中）：bash trial7/run_day.sh <場面ファイル> <出力先>
set -u
SCEN=$1; OUT=$(mkdir -p "$2" && cd "$2" && pwd); WS=$(pwd)
export T7_T0=${T7_T0:-$(python3 -c "import json;print(json.load(open('$SCEN')).get('t0',''))")}
if [ -n "$T7_T0" ]; then while [ "$(date +%s)" -lt "$T7_T0" ]; do sleep 1; done; fi   # 第4項：比べる版どうしで同じ時刻に始める
TODAY=$(TZ=Asia/Tokyo date +%Y%m%d)
log() { echo "$(TZ=Asia/Tokyo date +%H:%M:%S) $*" | tee -a "$OUT/steps.log"; }
NR=$(python3 -c "import json;print(json.load(open('$SCEN')).get('races',36))")
RACES=$(python3 -c "
import json,datetime as dt,time
import os; t0=float(os.environ.get('T7_T0') or time.time()); o={}; n=$NR; st=json.load(open('$SCEN')).get('first_min',30); gap=json.load(open('$SCEN')).get('gap_min',2)
for i in range(n):
    j=['06','05','09'][i%3]; k=i//3+1; t=t0+(st+gap*i)*60
    o[f'{j}-{k}']=dt.datetime.fromtimestamp(t,dt.timezone(dt.timedelta(hours=9))).strftime('%H:%M')
print(json.dumps(o))")
LAST=$(python3 -c "import json;print(max(json.loads('$RACES').values()))"); FIRST=$(python3 -c "import json;print(min(json.loads('$RACES').values()))")
if [ "$LAST" \< "$FIRST" ] || [ "$(TZ=Asia/Tokyo date -d "@$(( $(date +%s) + 130*60 ))" +%Y%m%d)" != "$TODAY" ]; then log "日本時間の0時をまたぐので始めない（日付が変わると予定が過去になる。12/20 の4回目の試験はこれで13分で終わった）"; exit 1; fi
log "開始 コード=$(git rev-parse HEAD) 場面=$SCEN レース数=$NR 実行=${GITHUB_RUN_ID:-}/${GITHUB_RUN_ATTEMPT:-}"
url="${T7_URL:-https://x-access-token:${GH_TOKEN_PUSH:-}@github.com/${GITHUB_REPOSITORY:-}}"
BR=${T7_BR:-$(python3 -c "import json;print(json.load(open('$SCEN')).get('br','trial7'))")}   # 試験の組ごとに別のブランチ（trial7・trial7b など）
git clone -q --depth 1 --branch $BR-data "$url" data; git clone -q --depth 1 --branch $BR-odds "$url" odds
rb="$BR-raw-$TODAY"
if git ls-remote --exit-code "$url" "refs/heads/$rb" >/dev/null; then git clone -q --depth 1 --branch "$rb" "$url" raw; else mkdir raw && git -C raw init -q -b "$rb" && git -C raw remote add origin "$url"; fi
for d in data odds raw; do git -C $d config user.name "keiyomi-trial7"; git -C $d config user.email "41898282+github-actions[bot]@users.noreply.github.com"; done
# 本番のループの本文を、候補の daily.yml から取り出す（置き換えは force・repository・コードの更新元のブランチだけ）
python3 - > "$OUT/loop.sh" <<'PY'
import yaml
y = yaml.safe_load(open("trial7/daily.yml.candidate"))
st = [s for s in y["jobs"]["daily"]["steps"] if s.get("name") == "1分ごとに取得"][0]["run"]
st = st.replace("${{ github.event.inputs.force }}", "1").replace("${{ github.event.inputs.force || '0' }}", "1").replace("${{ github.repository }}", "trial/none")
import os
st = st.replace("git pull -q --ff-only origin main", "git pull -q --ff-only origin " + os.environ.get("T7_CODE_BRANCH", "trial7-gh"))
print(st)
PY
[ -s "$OUT/loop.sh" ] || { log "ループの本文を取り出せない（止める）"; exit 1; }
mkdir -p "$WS/.t7bin"; REALGIT=$(command -v git); REALPY=$(command -v python)
cat > "$WS/.t7bin/git" <<SH
#!/bin/bash
s=\$(date +%s.%N); "$REALGIT" "\$@"; rc=\$?; e=\$(date +%s.%N)
echo "{\"git\": \"\$(echo "\$*" | sed 's/x-access-token:[^@]*@/x-access-token:***@/g')\", \"start\": \$s, \"end\": \$e, \"rc\": \$rc}" | cut -c1-400 >> "$OUT/git.jsonl"; exit \$rc
SH
printf '#!/bin/bash\necho "gh は試験では何もしない: $*"\nexit 0\n' > "$WS/.t7bin/gh"
cat > "$WS/.t7bin/python" <<SH
#!/bin/bash
export HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 http_proxy=http://127.0.0.1:9
exec "$REALPY" "\$@"
SH
chmod +x "$WS/.t7bin/"*
export PATH="$WS/.t7bin:$PATH" APP_PASS=test-only-not-real KEIYOMI_DEV=0 NTFY_TOPIC= GH_TOKEN= FAKEJRA=1 FAKEJRA_HARNESS="$WS/trial7/harness" FAKEJRA_RACES="$RACES" FAKEJRA_CTRL="$OUT/ctrl.json" \
       LT_CARDS="$WS/data/cards_synth.json" LT_TIMING="$OUT/py.jsonl" PYTHONPATH="$WS/trial7/site"
T0=${T7_T0:-$(date +%s)}; export FAKEJRA_T0=$T0   # 第4項：比べる版どうしで同じ開始時刻（分の境目）にそろえる
echo '{"latency": 0.3, "jitter": 0.2}' > "$OUT/ctrl.json"; rm -f /tmp/daily_done /tmp/keiyomi_save_now /tmp/keiyomi_timing.jsonl /tmp/keiyomi_feat_*
# 資源の記録（第4項）：1秒ごとの負荷・空きメモリ・ディスク・プロセス数
( while true; do echo "{\"t\": $(date +%s.%N), \"load\": \"$(cut -d' ' -f1-3 /proc/loadavg)\", \"mem_avail_kb\": $(awk '/MemAvailable/{print $2}' /proc/meminfo), \"disk_avail_kb\": $(df -k . | awk 'NR==2{print $4}'), \"cpu\": \"$(head -1 /proc/stat | cut -c6-)\"}" >> "$OUT/res.jsonl"; sleep 1; done ) &
RES=$!
# （T0 は上で決めた）
# 場面（scen の "events"：[開始からの分, 種類, 値]）。ループはこのシェルの子として前で動かし、出力を実行ログにも出す（本番と同じく、取り消しの合図がループに届く）
python3 - "$SCEN" > "$OUT/events.tsv" <<'PY'
import json,sys
for m,k,v in json.load(open(sys.argv[1])).get("events",[]): print(f"{m}\t{k}\t{json.dumps(v)}")
PY
alive() { pgrep -f "$OUT/loop.sh" >/dev/null; }
( sleep 5
while IFS=$'\t' read -r m k v; do
  while [ "$(date +%s)" -lt $((T0 + m*60)) ]; do sleep 2; alive || exit 0; done
  case "$k" in
    ctrl) echo "$v" > "$OUT/ctrl.json"; log "場面：通信 $v" ;;
    rawro) mkdir -p "$WS/raw/enc/raw/$TODAY"; chmod a-w "$WS/raw/enc/raw/$TODAY"; log "場面：元データの書き込みができない" ;;
    rawrw) chmod u+w "$WS/raw/enc/raw/$TODAY"; log "元データの書き込みを戻す" ;;
    killmain)  # 取得の本体（--extra-only でない daily.py）を、動き始めて v 秒後に SIGKILL（第7項）
      p=""; for i in $(seq 1 120); do p=$(pgrep -f "scraper/daily.py --data data --odds odds" | while read q; do grep -qa -- "--extra-only" /proc/$q/cmdline || echo $q; done | head -1); [ -n "$p" ] && break; sleep 0.5; done
      if [ -n "$p" ]; then sleep "$(echo $v | tr -d '"')"; kill -9 "$p" 2>/dev/null && log "場面：取得の本体 pid=$p を SIGKILL" || log "取得の本体は止める前に終わった"; else log "取得の本体が見つからない"; fi ;;
    killrunner) log "場面：実行機の作業プロセス（Runner.Worker）を SIGKILL（ログの途中の欠け）"; sudo pkill -9 -f Runner.Worker || log "Runner.Worker が見つからない" ;;
  esac
done < "$OUT/events.tsv" ) &
INJ=$!
bash "$OUT/loop.sh" 2>&1 | tee "$OUT/loop.log"
log "ループ終了 ${PIPESTATUS[0]}"
kill $INJ 2>/dev/null
kill $RES 2>/dev/null
cp /tmp/keiyomi_timing.jsonl "$OUT/timing.jsonl" 2>/dev/null
log "終わり"
