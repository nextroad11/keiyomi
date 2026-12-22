#!/bin/bash
# 第8回 A（G1）：ワークフロー「1分ごとに取得」のループ（.github/workflows/daily.yml の本文そのもの）を、設定 split=true で約3分動かす試験。
# 取得・予想は試験用の代わり（stub）。push 先は手元の空のリポジトリ。JRA にはアクセスしない。/tmp/keiyomi8・/tmp/daily_done を使うので、
# ほかの試験（手元の実時間の試験）と同時に動かさないこと。
# 確かめること：
#  1 取得係は daily.py の間、作業木のロックを持つ（daily.py の中から別のプロセスでロックを取れない）
#  2 分けて動かすとき、予想はループ（取得係）からは呼ばれず、予想係が写しの作業場所の上で呼ぶ
#  3 毎分、写しが公開される（取得の回の数と同じ数）
#  4 最後の保存で、予想の出力が push 先に載る
# 使い方：bash scripts/test_split8_loop.sh
set -u
SRC=$(cd "$(dirname "$0")/.." && pwd); W=$(mktemp -d /tmp/split8_loop_XXXX)
fail() { echo "不合格: $*"; exit 1; }
ok() { echo "合格： $*"; }
rm -rf /tmp/keiyomi8 /tmp/daily_done /tmp/keiyomi_save_now /tmp/keiyomi_timing.jsonl
mkdir -p $W/code/scraper $W/code/model $W/code/config && cp -r "$SRC/scripts" $W/code/ && cd $W/code
echo '{"prerace": true, "raw": true, "split": true}' > config/collect.json
DAY=$(TZ=Asia/Tokyo date +%Y%m%d)
cat > scraper/daily.py <<PY
import sys, os, fcntl, json, time
a = sys.argv
if "--extra-only" in a: sys.exit(0)
try:
    fcntl.flock(open("/tmp/keiyomi8/tree.lock", "w"), fcntl.LOCK_EX | fcntl.LOCK_NB); held = False
except OSError: held = True
n = int(open("$W/n").read()) + 1 if os.path.exists("$W/n") else 1
open("$W/n", "w").write(str(n))
with open("$W/daily.log", "a") as f: f.write(json.dumps({"n": n, "lock_held_by_fetcher": held}) + "\n")
p = "data/enc/live/$DAY.json"; os.makedirs(os.path.dirname(p), exist_ok=True)
open(p + ".tmp", "w").write(json.dumps({"n": n})); os.replace(p + ".tmp", p)
if n >= 3: open(a[a.index("--done-flag") + 1], "w").write("done")
PY
cat > scraper/prerace.py <<'PY'
PY
cat > model/predict.py <<PY
import sys, os, json
a = sys.argv; d = a[a.index("--data") + 1]
with open("$W/predict.log", "a") as f: f.write(json.dumps({"data": d}) + "\n")
v = open(os.path.join(d, "enc/live/$DAY.json")).read()
os.makedirs(os.path.join(d, "enc/pred"), exist_ok=True); open(os.path.join(d, "enc/pred/$DAY.json"), "w").write(v)
PY
for r in data odds raw; do git init -q --bare $W/$r.git; git init -q -b t $r; git -C $r remote add origin $W/$r.git; git -C $r config user.name t; git -C $r config user.email t@t; mkdir -p $r/enc; echo x > $r/enc/.keep; git -C $r add -A; git -C $r commit -qm 0; git -C $r push -q origin t 2>/dev/null; done
python3 - "$SRC/.github/workflows/daily.yml" > $W/loop.sh <<'PY'
import yaml, sys
y = yaml.safe_load(open(sys.argv[1]))
st = [s for s in y["jobs"]["daily"]["steps"] if s.get("name") == "1分ごとに取得"][0]["run"]
st = st.replace("${{ github.event.inputs.force }}", "1").replace("${{ github.event.inputs.force || '0' }}", "1").replace("${{ github.repository }}", "trial/none")
st = st.replace("git pull -q --ff-only origin main", "true")
print(st)
PY
mkdir -p $W/bin && printf '#!/bin/bash\nexit 0\n' > $W/bin/gh && chmod +x $W/bin/gh
PATH=$W/bin:$PATH timeout 300 bash $W/loop.sh > $W/loop.log 2>&1
grep -q "取得と予想を分けて動かす" $W/loop.log || fail "分けて動かす形にならない: $(tail -5 $W/loop.log)"
n=$(wc -l < $W/daily.log); [ "$n" -ge 3 ] || fail "取得の回が3回に届かない（$n）"
grep -q '"lock_held_by_fetcher": false' $W/daily.log && fail "取得の間に作業木のロックを持っていない回がある: $(cat $W/daily.log)"
ok "1 取得係は daily.py の間、作業木のロックを持つ（$n 回）"
[ -s $W/predict.log ] || fail "予想が1回も動いていない"
grep -v '/tmp/keiyomi8/work/data' $W/predict.log && fail "予想がループ（取得係）の作業木の上で呼ばれた"
ok "2 予想は予想係が写しの作業場所の上でだけ呼ぶ（$(wc -l < $W/predict.log) 回）"
np=$(grep -c '"who": "取得係", "what": "公開"' /tmp/keiyomi8/log.jsonl 2>/dev/null || echo 0); [ "$np" -ge "$n" ] || fail "写しの公開が取得の回より少ない（公開 $np・取得 $n）"
ok "3 写しを毎回公開する（$np 回）"
git -C $W/data.git show t:enc/pred/$DAY.json 2>/dev/null | grep -q '"n": 3' || fail "最後の保存で予想の出力が push 先に無い: $(git -C $W/data.git show t:enc/pred/$DAY.json 2>&1 | head -2)"
ok "4 最後の保存で、最後の取得の予想の出力が push 先に載る"
echo "結果：全項目合格"
rm -rf $W /tmp/keiyomi8 /tmp/daily_done
