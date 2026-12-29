#!/bin/bash
# usage: run.sh <tag> [extra librelane args]   (inside the iic container, in /work/array_v1/flow)
# configs: ez130.json (EZ130 cell library on IHP SG13G2) + <tag>.json (or CFG=<file>)
# writes logs/<tag>.log, logs/<tag>.exit (LibreLane exit code), logs/<tag>.time (wall seconds)
cd "$(dirname "$0")"; mkdir -p logs
export PDK_ROOT=/foss/pdks PDK=ihp-sg13g2 PYTHONPATH=$PWD/plugin:$PYTHONPATH
t=$1; shift; rm -f logs/$t.exit logs/$t.time; s=$(date +%s)
librelane --manual-pdk --pdk ihp-sg13g2 --scl sg13g2_stdcell --run-tag $t ez130.json ${CFG:-$t.json} "$@" > logs/$t.log 2>&1
rc=$?
echo $(( $(date +%s) - s )) > logs/$t.time
echo $rc > logs/$t.exit
exit $rc
