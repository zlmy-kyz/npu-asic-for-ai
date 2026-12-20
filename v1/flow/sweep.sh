#!/bin/bash
# usage: sweep.sh <tag>   (runs inside the iic container, in /work/pe1/flow; config_<tag>.json)
export PDK_ROOT=/foss/pdks PDK=sky130A
t=$1
librelane --manual-pdk --pdk sky130A --scl sky130_fd_sc_hd --run-tag $t config_$t.json > logs/$t.log 2>&1
rc=$?
echo "$t exit=$rc" ; echo $rc > logs/$t.exit
