#!/bin/bash
cd /work/pe1/flow
until [ $(cat sweep_done.txt | wc -l) -ge 18 ]; do sleep 30; done
cat queue2.txt | xargs -P 4 -n 1 ./sweep.sh > sweep2_done.txt 2>&1
export PDK_ROOT=/foss/pdks PDK=sky130A
librelane --manual-pdk --pdk sky130A --scl sky130_fd_sc_hd --flow synthesisexploration --run-tag explore config_explore.json > logs/explore.log 2>&1
echo "explore exit=$?" >> sweep2_done.txt
