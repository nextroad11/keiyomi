#!/bin/bash
# ワークフローの save()（.github/workflows/daily.yml の本文からそのまま取り出す）の動作テスト：元データ（raw）の保存の後回し。
# 第4回指示書 第3項：この分の残りが20秒未満なら raw の push を後回しにし、data・odds は保存する。最後の保存（final）は必ず raw も保存する。
# date の「秒」だけを偽物にする。手元の git だけを使い、外部にはつながない。
# 使い方：bash scripts/test_save_shell.sh
ROOT=$(cd "$(dirname "$0")/.." && pwd); export ROOT
W=$(mktemp -d); cd "$W" || exit 1
git init -q --bare o.git
for d in data odds raw; do mkdir $d; git -C $d init -q -b $d; git -C $d remote add origin "$W/o.git"; git -C $d config user.name t; git -C $d config user.email t@invalid; done
python3 - > save.sh <<'PY'
import os, yaml
st = [s for s in yaml.safe_load(open(os.environ["ROOT"] + "/.github/workflows/daily.yml"))["jobs"]["daily"]["steps"] if s.get("name") == "1分ごとに取得"][0]["run"]
a = st.index("save() {"); b = st.index("\n}\n", a) + 3; print(st[a:b])
PY
source save.sh || exit 1
mkdir bin; printf '#!/bin/bash\nif [ "$1" = "+%%S" ]; then cat %s/sec; else /bin/date "$@"; fi\n' "$W" > bin/date; chmod +x bin/date; export PATH="$W/bin:$PATH"
r() { for d in data odds raw; do echo $1 > $d/f; done; }
has() { git -C o.git rev-parse -q --verify "$1" >/dev/null; }
fail=0
echo 50 > sec; r a; rawdef=0; save >/dev/null 2>&1
if [ "$rawdef" = 1 ] && ! has raw && has data && has odds; then echo "合格 残り10秒：raw は後回し（記録あり）、data・odds は保存"; else echo "不合格 残り10秒 rawdef=$rawdef"; fail=1; fi
echo 10 > sec; r b; rawdef=0; save >/dev/null 2>&1
if [ "$rawdef" = 0 ] && [ "$(git -C o.git show raw:f)" = b ]; then echo "合格 残り50秒：raw も保存（後回しの分も入る）"; else echo "不合格 残り50秒"; fail=1; fi
echo 55 > sec; r c; rawdef=0; save final >/dev/null 2>&1
if [ "$rawdef" = 0 ] && [ "$(git -C o.git show raw:f)" = c ]; then echo "合格 最後の保存（final）：残り5秒でも raw を保存"; else echo "不合格 最後の保存"; fail=1; fi
echo 50 > sec; echo d > data/f; rawdef=0; out=$(save 2>&1)
if [ "$rawdef" = 0 ] && ! echo "$out" | grep -q "後回し"; then echo "合格 raw に保存するものが無ければ、残り10秒でも「後回し」と出さない（設定なしの日と同じ出力）"; else echo "不合格 raw が空のときの出力"; fail=1; fi
# ループ全体：分の残りが少ない回ばかりでも、ループの後の最後の保存で raw が必ず保存される（python は偽物にして、ループの本文をそのまま動かす）
W2=$(mktemp -d); cd "$W2" || exit 1
git init -q --bare o.git
for d in data odds raw; do mkdir $d; git -C $d init -q -b $d; git -C $d remote add origin "$W2/o.git"; git -C $d config user.name t; git -C $d config user.email t@invalid; done
mkdir -p scraper; touch scraper/daily.py
python3 - > loop.sh <<'PY'
import os, yaml
st = [s for s in yaml.safe_load(open(os.environ["ROOT"] + "/.github/workflows/daily.yml"))["jobs"]["daily"]["steps"] if s.get("name") == "1分ごとに取得"][0]["run"]
st = st.replace("${{ github.event.inputs.force }}", "1").replace("${{ github.event.inputs.force || '0' }}", "1").replace("${{ github.repository }}", "local/test")
print(st)
PY
mkdir bin; echo 55 > sec
printf '#!/bin/bash\nif [ "$1" = "+%%S" ]; then cat %s/sec; else /bin/date "$@"; fi\n' "$W2" > bin/date
# 偽の python：daily.py は1回目に「すぐ保存」の印、3回目で終わりの印を書く。予想・控えは何もしない。それ以外（所要時間の記録）は本物
cat > bin/python <<PYX
#!/bin/bash
case "\$1" in
  scraper/daily.py) n=\$(cat $W2/n 2>/dev/null || echo 0); n=\$((n+1)); echo \$n > $W2/n; for d in data odds raw; do echo \$n > $W2/\$d/f; done; [ \$n -eq 1 ] && touch /tmp/keiyomi_save_now; [ \$n -ge 3 ] && echo done > /tmp/daily_done; exit 0;;
  model/predict.py|scraper/prerace.py) exit 0;;
  *) exec /usr/bin/python3 "\$@";;
esac
PYX
chmod +x bin/date bin/python; rm -f /tmp/daily_done
rm -f /tmp/keiyomi_save_now; PATH="$W2/bin:$PATH" timeout 120 bash loop.sh > loop.out 2>&1; rm -f /tmp/daily_done /tmp/keiyomi_save_now
if [ "$(git -C o.git show raw:f 2>/dev/null)" = 3 ] && grep -q "元データの保存を後回し" loop.out; then echo "合格 ループの中では raw を後回しにし（残り5秒）、ループの後の最後の保存で raw を必ず保存"; else echo "不合格 ループの後の最後の保存"; tail -5 loop.out; fail=1; fi
[ $fail = 0 ] && echo "結果：全項目合格" || { echo "結果：不合格あり"; exit 1; }
