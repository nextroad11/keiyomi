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
# 追加の時点の段（第4回指示書 第3項）：取得→予想→保存の後に、分の残りが20秒以上・設定ありのときだけ、強制終了つきで --extra-only を呼ぶ
run_loop() {   # $1=秒（date +%S の偽物）、$2=設定ファイルを置くか（1/0）。呼ばれた順を calls に書く
  W3=$(mktemp -d); cd "$W3" || exit 1
  for d in data odds raw; do mkdir $d; git -C $d init -q -b $d; done
  mkdir -p scraper config bin; echo 'ap.add_argument("--extra-only")' > scraper/daily.py; [ "$2" = 1 ] && echo '{"prerace": true}' > config/collect.json
  cp "$W2/loop.sh" .; echo "$1" > sec
  printf '#!/bin/bash\nif [ "$1" = "+%%S" ]; then cat %s/sec; else /bin/date "$@"; fi\n' "$W3" > bin/date
  printf '#!/bin/bash\nexit 0\n' > bin/sleep
  printf '#!/bin/bash\necho "timeout $*" >> %s/calls; shift 3; exec "$@"\n' "$W3" > bin/timeout
  cat > bin/python <<PYX
#!/bin/bash
case "\$1" in
  scraper/daily.py) echo "daily \$*" >> $W3/calls; n=\$(cat $W3/n 2>/dev/null || echo 0); case "\$*" in *--extra-only*) ;; *) n=\$((n+1)); echo \$n > $W3/n; [ \$n -ge 2 ] && echo done > /tmp/daily_done;; esac; exit 0;;
  model/predict.py) echo "predict" >> $W3/calls; exit 0;;
  scraper/prerace.py) echo "ANCHOR 試験" ; exit 0;;
  *) exec /usr/bin/python3 "\$@";;
esac
PYX
  chmod +x bin/*; rm -f /tmp/daily_done
  PATH="$W3/bin:$PATH" /usr/bin/timeout 60 bash loop.sh > loop.out 2>&1; rm -f /tmp/daily_done
  cat calls 2>/dev/null
}
c=$(run_loop 10 1)
first=$(echo "$c" | head -4 | tr '\n' '|')
if echo "$first" | grep -q "^daily scraper/daily.py --data data --odds odds [^|]*--done-flag /tmp/daily_done|predict|timeout -s KILL 48 python scraper/daily.py .*--extra-only --until [0-9]*|daily scraper/daily.py .*--extra-only"; then echo "合格 設定あり・残り50秒：取得→予想→（保存）の後に、境目の2秒前に強制終了する --extra-only（締め切りつき）を呼ぶ"; else echo "不合格 追加の段の順と引数: $first"; fail=1; fi
c=$(run_loop 45 1)
if ! echo "$c" | grep -q "extra-only"; then echo "合格 設定あり・残り15秒：追加の段を呼ばない"; else echo "不合格 残り15秒で呼んだ"; fail=1; fi
c=$(run_loop 10 0)
if ! echo "$c" | grep -q "extra-only" && ! echo "$c" | grep -q "^timeout"; then echo "合格 設定なし：追加の段を呼ばない（これまでと同じ）"; else echo "不合格 設定なしで呼んだ"; fail=1; fi
# 実行ログの ANCHOR の行：設定ありのときだけ（設定なしの日のログを本番と同じに。変異 P9）。保存（push）が成功したときに出す
anc() { W4=$(mktemp -d); cd "$W4"; git init -q --bare o.git; for d in data odds raw; do mkdir $d; git -C $d init -q -b $d; git -C $d remote add origin "$W4/o.git"; git -C $d config user.name t; git -C $d config user.email t@invalid; done
  mkdir -p scraper config bin; touch scraper/prerace.py; [ "$1" = 1 ] && echo '{}' > config/collect.json
  printf '#!/bin/bash\nif [ "$2" = anchor ]; then echo ANCHOR 試験; fi\nexit 0\n' > bin/python; chmod +x bin/python
  python3 - > save.sh <<'PY'
import os, yaml
st = [s for s in yaml.safe_load(open(os.environ["ROOT"] + "/.github/workflows/daily.yml"))["jobs"]["daily"]["steps"] if s.get("name") == "1分ごとに取得"][0]["run"]
a = st.index("save() {"); b = st.index("\n}\n", a) + 3; print(st[a:b])
PY
  echo x > data/f; ( PATH="$W4/bin:$PATH"; source ./save.sh; save final ) 2>&1; }
if anc 1 | grep -q "ANCHOR" && ! anc 0 | grep -q "ANCHOR"; then echo "合格 実行ログの ANCHOR の行は設定ありのときだけ（data の保存の成功の後）"; else echo "不合格 ANCHOR の行"; fail=1; fi
[ $fail = 0 ] && echo "結果：全項目合格" || { echo "結果：不合格あり"; exit 1; }
