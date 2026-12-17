#!/bin/sh
cd /home/claude/rs; A=/tmp/audit9
while ! grep -q "=== done" $A/phase2.log; do sleep 15; done
step() { echo "=== $1 $(date +%H:%M:%S)" >> $A/phase3.log; }
F=$A/my_research/feat_asof_d99c0e0866_21d5b97658.pkl
step "mb_own F7"; python3 $A/mb_own.py F7 $F > $A/mb_own_F7.out 2>&1
step "e1c F7"; python3 $A/e1c.py F7 $F > $A/e1c_F7.out 2>&1
step "e1c F1"; python3 $A/e1c.py F1 $F > $A/e1c_F1.out 2>&1
step "shuf_real"; python3 $A/shuf_real.py > $A/shuf_real.out 2>&1
step "power latest"; python3 $A/power_own.py $A/my_research/wf_bets.pkl > $A/power_latest.out 2>&1; python3 research/power_sens.py $A/my_research/wf_bets.pkl $A/power_sens_latest.json > $A/power_sens_latest.txt 2>&1; python3 research/power_sens.py $A/dev_pw/wf_bets.pkl $A/power_sens_025950.json > $A/power_sens_025950.txt 2>&1
step "done"
