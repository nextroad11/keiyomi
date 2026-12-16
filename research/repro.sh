#!/bin/sh
# 完全再現：特徴量の作成 → 学習 → 予測 → 採点 → 自動テスト を、作業用のファイルを消してから最初から実行する。
# 実行の記録（コミットID・データの識別情報・実行環境・ログ・出力のハッシュ）を research/runs/<実行ID>/ に残す。
set -e
cd /home/claude/rs
ID=$(date +%Y%m%dT%H%M%S); OUT=research/runs/$ID; mkdir -p $OUT
test -z "$(git status --porcelain -- model research scraper ':!research/runs')" || { echo "未コミットの変更があります。先にコミットしてください"; exit 1; }
rm -f /tmp/research/fit_stability.json /tmp/research/feat*.pkl /tmp/research/wf_bets.pkl /tmp/research/wf_fits.json /tmp/research/tri_fits.json /tmp/research/wf_bets.pkl /tmp/research/wf_races.pkl /tmp/research/wf_meta.json /tmp/research/tri_points_bets.pkl /tmp/research/tri_points_meta.json
{
  echo "実行ID: $ID"; echo "コミット: $(git rev-parse HEAD)"; echo "ブランチ: $(git rev-parse --abbrev-ref HEAD)"
  echo "作り直す前の races.pkl sha256: $(sha256sum /tmp/ten/races.pkl | cut -c1-64)"; echo "作り直す前の ex.pkl sha256: $(sha256sum /tmp/ten/ex.pkl | cut -c1-64)"
  echo "元データ（封）manifest sha256: $(sha256sum /tmp/ro/reseal/manifest.json 2>/dev/null | cut -c1-64)"
  python3 -c "import sys,numpy,pandas,scipy,platform;print('環境: python',sys.version.split()[0],'numpy',numpy.__version__,'pandas',pandas.__version__,'scipy',scipy.__version__,platform.platform())"
  python3 -c "import pickle;r=pickle.load(open('/tmp/ten/races.pkl','rb'));print('レース数',len(r),min(x['date'] for x in r),max(x['date'] for x in r))"
  echo "乱数の種: 20261208（walkforward.SEED）"
} > $OUT/manifest.txt
# 段0：封をした元データ（research-out の reseal）から作業用データを作り直す。件数・除外・ハッシュを記録する
python3 research/build_workdata.py > $OUT/build_workdata.log 2>&1
# 段0b：追加の元データ（レースの格＝JRA公式の一覧、枠連・馬連・ワイド・馬単の確定オッズ）から作業用のファイルを作り直す
python3 research/build_extra.py > $OUT/build_extra.log 2>&1
{ echo "作り直した races.pkl sha256: $(sha256sum /tmp/ten/races.pkl | cut -c1-64)"; echo "作り直した ex.pkl sha256: $(sha256sum /tmp/ten/ex.pkl | cut -c1-64)"
  echo "作り直した grades.json sha256: $(sha256sum /tmp/ten/grades.json | cut -c1-64)"; echo "作り直した pairs.pkl sha256: $(sha256sum /tmp/ten/pairs.pkl | cut -c1-64)"
  echo "設定: 重みの当てはめの抜き出し KEIYOMI_BW_SAMPLE=${KEIYOMI_BW_SAMPLE:-0}（0＝全部）、格 KEIYOMI_NO_GRADES=${KEIYOMI_NO_GRADES:-0}、種 KEIYOMI_SEED=${KEIYOMI_SEED:-既定}"; } >> $OUT/manifest.txt
python3 research/walkforward.py > $OUT/walkforward.log 2>&1
python3 research/tri_points.py > $OUT/tri_points.log 2>&1
python3 research/tri_points.py summary > $OUT/tri_points_summary.txt 2>&1
# テストの失敗は無視しない（外部監査 指摘1）。集計と記録は残したうえで、最後に失敗として終わる。
set +e
python3 research/tests/run_all.py > $OUT/tests.log 2>&1; TEST_RC=$?
cp /tmp/research/external_audit_repro.json /tmp/research/fit_stability.json $OUT/ 2>/dev/null   # 外部監査の再現テストは自動テスト10、最適化の安定性はテスト13の中で実行される
set -e
python3 research/summary_run.py > $OUT/summary.txt 2>&1
{ echo "出力のハッシュ:"; for f in wf_bets.pkl wf_races.pkl tri_points_bets.pkl; do echo "$f $(sha256sum /tmp/research/$f | cut -c1-64)"; done; } >> $OUT/manifest.txt
cp /tmp/research/wf_fits.json /tmp/research/tri_fits.json /tmp/research/external_audit_repro.json $OUT/ 2>/dev/null || true
if [ "$TEST_RC" -ne 0 ]; then echo "結果: 不合格（自動テストの終了コード $TEST_RC）。この実行の数字は有効としない" >> $OUT/manifest.txt; echo $OUT; exit 1; fi
echo "結果: 自動テスト（外部監査の再現テストを含む）合格" >> $OUT/manifest.txt
echo $OUT
