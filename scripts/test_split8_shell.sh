#!/bin/bash
# 第8回 A（G1-D）：予想係（pred8.sh）・保存係（save8.sh）の動きの試験。予想は試験用の代わり（stub）、push 先は手元の空のリポジトリ。
# 確かめること：
#  1 予想係は新しい写しだけを予想し、出力を公開する（同じ ID を2回予想しない）
#  2 予想が失敗した写しは公開しない（前の出力のまま）。次の写しで続ける
#  3 KEIYOMI8_ONCE=1 なら1回で終わる
#  4 保存係は予想係の出力を作業木へ写し、commit・push する（push 先に予想の出力が載る）
#  5 取得係が作業木のロックを持っている間、保存係は commit しない（ロックを離した後に commit する）
#  6 STOP で両方とも止まる
# 使い方：bash scripts/test_split8_shell.sh
set -u
SRC=$(cd "$(dirname "$0")/.." && pwd); W=$(mktemp -d /tmp/split8_shell_XXXX); export KEIYOMI8_ROOT=$W/r8; mkdir -p $KEIYOMI8_ROOT
fail() { echo "不合格: $*"; exit 1; }
ok() { echo "合格： $*"; }
cd $W && mkdir code && cp -r "$SRC/scripts" code/ && mkdir -p code/model code/scraper && cp "$SRC/scraper/prerace.py" code/scraper/ 2>/dev/null
# 予想の代わり：写しの live の値を pred に写す。STUB_FAIL があれば失敗する
cat > code/model/predict.py <<'PY'
import sys, json, os, pathlib, time
a = sys.argv; d = pathlib.Path(a[a.index("--data") + 1])
if os.path.exists(os.environ["STUB_FAIL"]): sys.exit(3)
v = (d / "enc" / "live" / "x.json").read_text()
(d / "enc" / "pred").mkdir(parents=True, exist_ok=True); (d / "enc" / "pred" / "x.json").write_text(v)
with open(os.environ["STUB_LOG"], "a") as f: f.write(v.strip() + "\n")
PY
export STUB_FAIL=$W/fail STUB_LOG=$W/predlog
git init -q --bare $W/remote.git
mkdir -p code/data/enc/live code/odds/enc && cd code && git -C data init -q -b t && git -C data remote add origin $W/remote.git
git -C data config user.name t; git -C data config user.email t@t; echo v0 > data/enc/live/x.json; git -C data add -A; git -C data commit -qm 0; git -C data push -q origin t
pub() { echo "$1" > data/enc/live/x.json.tmp && mv data/enc/live/x.json.tmp data/enc/live/x.json; python3 scripts/split8.py publish --root $KEIYOMI8_ROOT --data data --odds odds --slot "$2" >/dev/null; }
# 1・3
pub v1 0901; KEIYOMI8_ONCE=1 bash scripts/pred8.sh > $W/p1.log 2>&1
[ "$(cat $W/predlog)" = v1 ] || fail "1回目の予想が v1 でない: $(cat $W/predlog)"
[ "$(cat $KEIYOMI8_ROOT/pred/LATEST)" = "$(cat $KEIYOMI8_ROOT/snap/LATEST)" ] || fail "出力が公開されていない"
KEIYOMI8_ONCE=1 bash scripts/pred8.sh >> $W/p1.log 2>&1
[ "$(wc -l < $W/predlog)" = 1 ] || fail "同じ写しを2回予想した"
ok "1・3 新しい写しだけを1回予想して公開する（同じ写しを2回予想しない）"
# 2
touch $W/fail; pub v2 0902; KEIYOMI8_ONCE=1 bash scripts/pred8.sh > $W/p2.log 2>&1; rm -f $W/fail
p=$(cat $KEIYOMI8_ROOT/pred/LATEST); [ "$p" != "$(cat $KEIYOMI8_ROOT/snap/LATEST)" ] || fail "失敗した予想の出力が公開された"
grep -q "予想の計算に失敗" $W/p2.log || fail "失敗の記録が無い"
pub v3 0903; KEIYOMI8_ONCE=1 bash scripts/pred8.sh > $W/p3.log 2>&1
[ "$(tail -1 $W/predlog)" = v3 ] || fail "失敗の後の写しを予想していない"
ok "2 予想が失敗した写しは公開しない。次の写しで続ける"
# 4
bash scripts/save8.sh final > $W/s1.log 2>&1
git -C $W/remote.git show t:enc/pred/x.json 2>/dev/null | grep -q v3 || fail "push 先に予想の出力が無い: $(cat $W/s1.log)"
ok "4 保存係は予想の出力を作業木へ写し、commit・push する"
# 5
pub v4 0904; KEIYOMI8_ONCE=1 bash scripts/pred8.sh > /dev/null 2>&1
exec 9>$KEIYOMI8_ROOT/tree.lock; flock 9; t0=$(date +%s.%N)
( bash scripts/save8.sh final > $W/s2.log 2>&1; date +%s.%N > $W/s2.done ) &
sleep 3; c=$(git -C data log -1 --format=%ct); git -C $W/remote.git show t:enc/pred/x.json | grep -q v4 && fail "ロックの中で保存係が commit・push した"
flock -u 9; wait
git -C $W/remote.git show t:enc/pred/x.json | grep -q v4 || fail "ロックを離した後に保存されていない"
python3 -c "import sys;sys.exit(0 if float(open('$W/s2.done').read())-$t0 >= 3 else 1)" || fail "ロックを待っていない"
ok "5 取得係がロックを持つ間、保存係は commit しない（離した後に保存）"
# 6
rm -f $KEIYOMI8_ROOT/STOP; ( bash scripts/pred8.sh > $W/p6.log 2>&1 ) & P=$!; ( KEIYOMI8_SAVE_EVERY=1 bash scripts/save8.sh > $W/s6.log 2>&1 ) & S=$!
sleep 3; touch $KEIYOMI8_ROOT/STOP; sleep 4
kill -0 $P 2>/dev/null && fail "予想係が STOP で止まらない"; kill -0 $S 2>/dev/null && fail "保存係が STOP で止まらない"
ok "6 STOP で予想係・保存係とも止まる"
echo "結果：全項目合格"
rm -rf $W
