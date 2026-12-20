#!/bin/bash
# usage: sweep.sh <period> ...   (runs inside the iic container, in /work/pe/flow)
export PDK_ROOT=/foss/pdks PDK=sky130A
p=$1; cfg=config_$1.json; [ -f $cfg ] || cfg=config_p$1.json
librelane --manual-pdk --pdk sky130A --scl sky130_fd_sc_hd --run-tag $p $cfg > logs/$p.log 2>&1
echo "p$p exit=$?"
