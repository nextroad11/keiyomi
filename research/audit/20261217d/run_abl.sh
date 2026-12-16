#!/bin/sh
cd /tmp/audit4
run() { name=$1; shift; echo "START $name $(date +%T)"; python3 ablate.py /tmp/audit4/abl_$name "$@" > /tmp/audit4/abl_$name.log 2>&1; echo "END $name rc=$? $(date +%T)"; }
run oldpack oldpack tri
run asofoff asofoff tri
run oldcls oldcls tri
run allold oldpack oldcls asofoff tri
run revtie revtie
run seed1 seed=1
run tight tight
echo ALLDONE
