#!/bin/bash
# 発走前データの保存：本番と同じ形の実行機で、ワークフロー「1分ごとに取得」の本文をそのまま実時間で動かす試験（第5回指示書 第2項）。
# JRA にはアクセスしない（偽の JRA。外への通信は 127.0.0.1:9 の偽のプロキシで止める）。GitHub のブランチにも書かない（実行機の中の git だけ）。
# 中身は架空。合言葉は試験用。所要 約40分。
# 場面：ふつう → 通信が遅い（2秒）→ 追加の起動が待ち時間を無視する遅い応答で強制終了 → 元データの書き込み失敗 → すぐ切る → 全部戻す（git revert）→ バックアップから戻す。
# 使い方：bash scripts/trial/run_trial.sh <リポジトリ> <本番のコミット> <候補のコミット> <出力先>
set -u
REPO=$(cd "$1" && pwd); PROD=$2; CAND=$3; OUT=$(mkdir -p "$4" && cd "$4" && pwd)
W=$(mktemp -d); cd "$W"
hm() { TZ=Asia/Tokyo date -d "@$(( $(date +%s) + $1 * 60 ))" +%H:%M; }
# 発走予定が日付をまたぐ（日本時間の0時をまたぐ）と、開催日の扱いが変わるので、またがない時刻まで待つ
while [ "$(hm 45)" \< "$(hm 0)" ]; do sleep 20; done
TODAY=$(TZ=Asia/Tokyo date +%Y%m%d)
log() { echo "$(TZ=Asia/Tokyo date +%H:%M:%S) $*" | tee -a "$OUT/steps.log"; }
# 発走予定：開始から18・20・22分後（15分前の追加の時点が試験の前半に来る）
RACES="{\"06-1\":\"$(hm 18)\",\"05-1\":\"$(hm 20)\",\"06-2\":\"$(hm 22)\"}"
log "開始 本番=$PROD 候補=$CAND レース=$RACES"
# 手元の origin（実行機の中だけ）
git clone -q --bare --no-local "$REPO" origin.git
for b in $(git -C origin.git for-each-ref --format='%(refname:short)' refs/heads); do git -C origin.git branch -q -D "$b"; done
git -C origin.git update-ref refs/heads/main "$PROD"; git -C origin.git symbolic-ref HEAD refs/heads/main
for b in data odds; do d=$(mktemp -d); git -C $d init -q -b $b; echo x > $d/README; git -C $d add -A; git -C $d -c user.name=t -c user.email=t@invalid commit -qm init; git -C $d push -q "$W/origin.git" $b; rm -rf $d; done
# 1. バックアップ（手順書どおり main・data・odds）と確認
for b in main data odds; do git -C origin.git branch "backup-$b" "$b"; done
for b in main data odds; do [ "$(git -C origin.git rev-parse $b)" = "$(git -C origin.git rev-parse backup-$b)" ] && log "バックアップ $b = $(git -C origin.git rev-parse --short backup-$b)" || log "バックアップ $b が合わない"; done
# 2. 反映
git -C origin.git update-ref refs/heads/main "$CAND" "$PROD"; log "反映 main=$(git -C origin.git rev-parse --short main)"
# 実行機の作業場所（ワークフローの checkout と「data・odds ブランチ」の段をまねる）
git clone -q "$W/origin.git" ws; cd ws; git config user.name t; git config user.email t@invalid
url="$W/origin.git"
git clone -q --depth 1 --branch data "file://$url" data; git clone -q --depth 1 --branch odds "file://$url" odds
rb="raw-$TODAY"; mkdir raw && git -C raw init -q -b "$rb" && git -C raw remote add origin "$url"
for d in data odds raw; do git -C $d config user.name "keiyomi-bot"; git -C $d config user.email "bot@invalid"; done
python3 - > "$W/loop.sh" <<'PY'
import yaml
y = yaml.safe_load(open(".github/workflows/daily.yml"))
st = [s for s in y["jobs"]["daily"]["steps"] if s.get("name") == "1分ごとに取得"][0]["run"]
print(st.replace("${{ github.event.inputs.force }}", "1").replace("${{ github.event.inputs.force || '0' }}", "1").replace("${{ github.repository }}", "local/trial"))
PY
export APP_PASS=test-only-not-real KEIYOMI_DEV=0 NTFY_TOPIC= GH_TOKEN= FAKEJRA=1 FAKEJRA_HARNESS="$REPO/scripts" FAKEJRA_RACES="$RACES" FAKEJRA_CTRL="$W/ctrl.json"
export PYTHONPATH="$REPO/scripts/trial" HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 http_proxy=http://127.0.0.1:9
echo '{"latency": 0.3}' > "$W/ctrl.json"; rm -f /tmp/daily_done /tmp/keiyomi_save_now /tmp/keiyomi_timing.jsonl
mkdir -p "$W/bin"; printf '#!/bin/bash\nexit 0\n' > "$W/bin/gh"; chmod +x "$W/bin/gh"; export PATH="$W/bin:$PATH"   # gh は何もしない
bash "$W/loop.sh" > "$OUT/loop.log" 2>&1 &
LOOP=$!
# 場面の操作（開始からの分）
at() { while [ "$(date +%s)" -lt "$1" ]; do sleep 2; kill -0 $LOOP 2>/dev/null || return 1; done; }
T0=$(date +%s)
at $((T0 + 3*60)) && { echo '{"latency": 2.0}' > "$W/ctrl.json"; log "場面：通信が遅い（1ページ2秒）"; }
at $((T0 + 5*60 + 20)) && { echo '{"latency": 0.3, "slow_kinds": {"pw158ou": 70}, "ignore_timeout": true}' > "$W/ctrl.json"; log "場面：3連単のページが待ち時間を無視して70秒（追加の起動を強制終了させる）"; }
at $((T0 + 8*60)) && { echo '{"latency": 0.3}' > "$W/ctrl.json"; mkdir -p "$W/ws/raw/enc/raw/$TODAY"; chmod a-w "$W/ws/raw/enc/raw/$TODAY"; log "場面：元データの書き込みができない（1分）"; }
at $((T0 + 9*60)) && { chmod u+w "$W/ws/raw/enc/raw/$TODAY"; log "元データの書き込みを戻す"; }
# すぐ切る（collect.json を消すコミット）
at $((T0 + 11*60)) && { git -C "$W" clone -q "$W/origin.git" ctl && git -C "$W/ctl" -c user.name=t -c user.email=t@invalid rm -q config/collect.json && git -C "$W/ctl" -c user.name=t -c user.email=t@invalid commit -qm "すぐ切る（試験）" && git -C "$W/ctl" push -q origin main && log "すぐ切る main=$(git -C "$W/origin.git" rev-parse --short main)"; }
# 全部戻す（手順書どおり git revert）
at $((T0 + 15*60)) && { git -C "$W/ctl" pull -q && git -C "$W/ctl" -c user.name=t -c user.email=t@invalid revert --no-commit "$PROD..HEAD" && git -C "$W/ctl" -c user.name=t -c user.email=t@invalid commit -qm "全部戻す（試験、git revert）" && git -C "$W/ctl" push -q origin main && log "全部戻す main=$(git -C "$W/origin.git" rev-parse --short main) 中身が本番と同じ=$([ "$(git -C "$W/origin.git" rev-parse main^{tree})" = "$(git -C "$W/origin.git" rev-parse $PROD^{tree})" ] && echo はい || echo いいえ)"; }
wait $LOOP; log "ループ終了 $?"
cp /tmp/keiyomi_timing.jsonl "$OUT/timing.jsonl" 2>/dev/null
# 3. 結果の確認（保存された data・odds・raw を取り出し、確認の道具を動かす）
cd "$W"; for b in data odds "raw-$TODAY"; do git clone -q --depth 1 --branch "$b" "file://$W/origin.git" "v_$b" 2>/dev/null; done
mkdir -p chk; cp -r v_data chk/data; cp -r v_odds chk/odds; cp -r "v_raw-$TODAY" chk/raw
cd "$REPO" && python3 - "$W/chk" "$OUT" "$TODAY" > "$OUT/summary.txt" 2>&1 <<'PY'
import sys, json, statistics, pathlib, importlib.util, datetime as dt
root, out, date = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, "scraper")
from store import Store; import prerace
D, O, R = Store(root / "data"), Store(root / "odds"), Store(root / "raw")
ent = prerace.read_ledger(D, date, []) or []; fl = prerace.read_fetchlog(D, date)
lv = D.read(f"live/{date}.json"); ex = O.read(f"live/{date}.json", {"races": {}}); xx = O.read(f"extra/{date}.json", {"races": {}})
print("予定", len(lv["races"]), "レース、結果あり", sum(1 for r in lv["races"].values() if r.get("result")))
for rid, r in sorted(lv["races"].items()):
    print(rid, r["post"], "単複", sorted(m for m, v in r["tf"].items() if v), "3連系", sorted((ex["races"].get(rid) or {})), "追加", sorted((xx["races"].get(rid) or {})))
print("台帳", len(ent), "行（ページ", sum(1 for e in ent if e.get("type") == "page"), "、取得の記録", sum(1 for e in ent if e.get("type") == "fetchlog"), "）")
from collections import Counter
print("取得の記録の notes", dict(Counter(n["type"] + (":" + str(n.get("what")) if n.get("what") else "") for n in fl["notes"])))
ms = [e["ms"] for e in fl["events"] if e.get("ms") is not None]
tm = [json.loads(x) for x in open(out / "timing.jsonl")] if (out / "timing.jsonl").exists() else []
def st(xs):
    xs = sorted(xs)
    return f"件数 {len(xs)} 最大 {max(xs):.2f} 中央値 {statistics.median(xs):.2f} 95% {xs[int(0.95 * (len(xs) - 1))]:.2f} 平均 {statistics.mean(xs):.2f}" if xs else "なし"
print("通信（1回、ミリ秒）", st(ms))
for k in ("daily", "predict", "save", "extra"):
    print(f"所要時間 {k}（秒）", st([float(x[k]) for x in tm if k in x]))
starts = [float(x["start"]) for x in tm]; gaps = [b - a for a, b in zip(starts, starts[1:])]
print("回の間隔（秒）", st(gaps), " 飛んだ分", sum(1 for g in gaps if g >= 119))
spec = importlib.util.spec_from_file_location("ck", "scripts/check_prerace.py"); ck = importlib.util.module_from_spec(spec); spec.loader.exec_module(ck)
lf = root / "log.txt"; lf.write_text(open(out / "loop.log", errors="replace").read()); lines = []
rc = ck.main(["x", date, str(lf), str(root / "raw")], root=root, out=lines.append)
print("確認の道具 終了", rc); print("\n".join("  " + l for l in lines[-25:]))
PY
cat "$OUT/summary.txt" | tee -a "$OUT/steps.log" | tail -40
echo "== 回ごとの所要時間（timing.jsonl そのまま）"; cat "$OUT/timing.jsonl" 2>/dev/null
echo "== ループのログ（強制終了・遅れ・取れなかった時点の行）"; grep -n -E "Killed|killed|強制|遅れ|missed|取れ|TIMING|Traceback|Error" "$OUT/loop.log" | cut -c1-240 | head -120
# 4. バックアップから戻す（手順書どおり）と確かめ
cd "$W/ctl" && for b in main data odds; do git push -q -f origin "backup-$b:$b" 2>/dev/null || git push -q -f origin "refs/remotes/origin/backup-$b:refs/heads/$b" 2>/dev/null; done
for b in main data odds; do [ "$(git -C "$W/origin.git" rev-parse $b)" = "$(git -C "$W/origin.git" rev-parse backup-$b)" ] && log "バックアップから戻した $b：一致" || log "バックアップから戻した $b：一致しない"; done
log "終わり"
