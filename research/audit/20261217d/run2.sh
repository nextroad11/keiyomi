#!/bin/sh
cd /tmp/audit4
python3 ablate.py /tmp/audit4/abl_seed2 seed=2 > abl_seed2.log 2>&1; echo "END seed2 $?"
python3 ablate.py /tmp/audit4/abl_seed3 seed=3 > abl_seed3.log 2>&1; echo "END seed3 $?"
cp -a /tmp/audit4/my_research/wf_bets.pkl /tmp/audit4/my_research/wf_races.pkl /tmp/audit4/my_research/wf_meta.json /tmp/audit4/my_research/wf_fits.json /tmp/audit4/my_research/tri_points_bets.pkl /tmp/audit4/my_research/tri_points_meta.json /tmp/audit4/my_research/tri_fits.json /tmp/research/
python3 probs_check.py > probs_check.log 2>&1; echo "END probs $?"
python3 /tmp/audit4/before_run/research/tests/external_audit_repro.py > before_ext.log 2>&1; echo "END before_ext $?"
echo ALLDONE2
