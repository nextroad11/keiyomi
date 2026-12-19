#!/bin/sh
# 第6回指示書 第7項：正解データの統一の前後比較。walkforward.py・market_baselines.py を、そろえる前（既定）とそろえた後（KEIYOMI_TRUTH=1）で動かし、出力を分けて残す。
set -e
cd /home/claude/rs; O=/tmp/research/dq_compare; mkdir -p $O
for tag in ${TAGS:-before after}; do
  if [ $tag = after ]; then export KEIYOMI_TRUTH=1; else unset KEIYOMI_TRUTH; fi
  python3 research/walkforward.py > $O/wf_$tag.log 2>&1
  for f in wf_bets.pkl wf_races.pkl wf_meta.json wf_fits.json; do cp /tmp/research/$f $O/${tag}_$f; done
  python3 research/market_baselines.py > $O/mb_$tag.log 2>&1
  for f in market_baselines.json market_baselines_races.pkl; do cp /tmp/research/$f $O/${tag}_$f; done
done
echo done > $O/DONE
