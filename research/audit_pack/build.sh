#!/bin/sh
# 外部監査用の資料をまとめる。元データ・秘密情報・取得コードは入れない。
set -e
RS=/home/claude/rs; MAIN=/home/claude/keiyomi; OUT=/tmp/audit_pack; NAME=keiyomi_audit_pack_$(date +%Y%m%d)
rm -rf $OUT; mkdir -p $OUT/$NAME; P=$OUT/$NAME
cp $RS/research/audit_pack/README_監査のお願い.md $RS/research/audit_pack/DATA_STRUCTURE.md $P/
{ echo "research ブランチ: $(git -C $RS rev-parse HEAD)"; echo "main ブランチ（本番）: $(git -C $MAIN rev-parse HEAD)"
  echo "完全再現の実行（独立監査、根拠に使う）: research/runs/20261217T004232（コミット 23a1c525…、出力のハッシュは manifest.txt）"
  echo "完全再現の実行（開発側）: research/runs/20261217T002317（コミット 7c79d9d8…）"; echo "リポジトリ: nextroad11/keiyomi"; } > $P/COMMITS.txt
mkdir -p $P/research_branch/model $P/research_branch/config $P/research_branch/research/tests $P/research_branch/research/results $P/main_branch/model $P/main_branch/config $P/main_branch/scripts $P/main_branch/ops $P/main_branch/nexus
for f in features pl prod stage exotic train predict; do git -C $RS show HEAD:model/$f.py > $P/research_branch/model/$f.py; done
git -C $RS show HEAD:config/bet.json > $P/research_branch/config/bet.json
for f in feats.py walkforward.py tri_points.py scoring.py power.py summary_run.py test_outcome_leak.py repro.sh SPEC_scoring.md SPEC_evaluation.md README.md; do git -C $RS show HEAD:research/$f > $P/research_branch/research/$f; done
git -C $RS show HEAD:research/tests/run_all.py > $P/research_branch/research/tests/run_all.py
for f in 20261217_repro.md 20261216_independent_audit.md 20261217_independent_audit2.md 20261217_independent_audit3.md power_20261217b.txt tests_20261217.txt; do git -C $RS show HEAD:research/results/$f > $P/research_branch/research/results/$f; done
git -C $RS archive HEAD research/runs research/audit research/ledger | tar -x -C $P/research_branch
for f in features pl prod stage exotic train predict snapshot; do git -C $MAIN show HEAD:model/$f.py > $P/main_branch/model/$f.py; done
git -C $MAIN show HEAD:config/bet.json > $P/main_branch/config/bet.json
git -C $MAIN show HEAD:scripts/test_snapshot.py > $P/main_branch/scripts/test_snapshot.py
git -C $MAIN show HEAD:ops/SNAPSHOT.md > $P/main_branch/ops/SNAPSHOT.md
git -C $MAIN show HEAD:nexus/versions.py > $P/main_branch/nexus/versions.py
( cd $P && find . -type f | sort | while read f; do echo "$(sha256sum "$f" | cut -c1-64)  $f"; done > /tmp/audit_pack/FILES.sha256 ) && mv /tmp/audit_pack/FILES.sha256 $P/FILES.sha256
( cd $OUT && rm -f $NAME.zip && zip -q -r $NAME.zip $NAME )
echo $OUT/$NAME.zip
