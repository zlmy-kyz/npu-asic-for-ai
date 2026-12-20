#!/bin/bash
export PDK_ROOT=/foss/pdks PDK=sky130A
n=$1
librelane --manual-pdk --pdk sky130A --scl sky130_fd_sc_hd -T Yosys.Synthesis --run-tag $n cfg_$n.json > log_$n.txt 2>&1
echo "$n exit=$?"
