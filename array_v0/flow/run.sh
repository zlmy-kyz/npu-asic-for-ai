#!/bin/bash
# usage: run.sh <tag>   (inside the iic container, in /work/array_v0/flow; config_<tag>.json)
# writes logs/<tag>.log, logs/<tag>.exit (LibreLane exit code) and logs/<tag>.time (wall seconds)
export PDK_ROOT=/foss/pdks PDK=sky130A
t=$1; s=$(date +%s)
librelane --manual-pdk --pdk sky130A --scl sky130_fd_sc_hd --run-tag $t config_$t.json > logs/$t.log 2>&1
rc=$?
echo $(( $(date +%s) - s )) > logs/$t.time
echo $rc > logs/$t.exit
