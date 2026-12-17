#!/bin/sh
# 監査役の第2段：repro.sh が終わった後に、重い処理を1つずつ順に実行する。
cd /home/claude/rs
A=/tmp/audit9
step() { echo "=== $1 $(date +%H:%M:%S)" >> $A/phase2.log; }
step "copy my_research"; rm -rf $A/my_research; cp -a /tmp/research $A/my_research
step "score"; python3 $A/score.py $A/my_research > $A/score_my.out 2>&1
step "seed1"; KEIYOMI_SEED=1 python3 research/walkforward.py > $A/wf_seed1.log 2>&1; mkdir -p $A/seed1; cp /tmp/research/wf_bets.pkl /tmp/research/wf_races.pkl /tmp/research/wf_meta.json /tmp/research/wf_fits.json $A/seed1/
step "mb_own F7"; python3 $A/mb_own.py F7 /tmp/research/feat_asof_d99c0e0866_21d5b97658.pkl > $A/mb_own_F7.out 2>&1
step "bw_stab"; python3 $A/bw_stab.py F7 F2 > $A/bw_stab.out 2>&1
step "market_baselines"; python3 research/market_baselines.py > $A/market_baselines_my.log 2>&1; mkdir -p $A/my_mb; cp /tmp/research/market_baselines.json /tmp/research/market_baselines_races.pkl $A/my_mb/
step "abl sample6000"; KEIYOMI_BW_SAMPLE=6000 python3 research/walkforward.py > $A/wf_s6000.log 2>&1; mkdir -p $A/s6000; cp /tmp/research/wf_bets.pkl /tmp/research/wf_races.pkl $A/s6000/
step "abl nogrades"; KEIYOMI_NO_GRADES=1 python3 research/walkforward.py > $A/wf_nogrades.log 2>&1; mkdir -p $A/nogrades; cp /tmp/research/wf_bets.pkl /tmp/research/wf_races.pkl $A/nogrades/
step "mb_own F1"; python3 $A/mb_own.py F1 /tmp/research/feat_asof_d99c0e0866_21d5b97658.pkl > $A/mb_own_F1.out 2>&1
step "done"
