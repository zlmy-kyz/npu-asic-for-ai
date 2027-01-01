#!/bin/bash
# The stop before detailed routing: every number of the B table of TASK.md, from the last layout of a run.
# usage (container, in /work/npu_v0): scripts/b_check.sh <run> OUT_DIR      writes OUT_DIR/{table.md,*.json,*.txt}; work files: flow/runs/chk_<name>; exit 0 only if all pass
# CLASSES=1 also lists the slack of every path class of the synthesis report (10 minutes more, not needed for the table)
set -u; R=$1; O=$2; mkdir -p "$O"; export PYTHONPATH=$PWD/scripts
# the last layout is the one the last step hands on; antenna repair writes no new guides, so those are the ones of the last global routing
L=$(dirname $(python3 -c "import glob,json; s=sorted(glob.glob('$R/[0-9]*-*/state_out.json'),key=lambda p:int(p.split('/')[-2].split('-')[0]))[-1]; print(json.load(open(s))['odb'])"))/
G=$(ls -d $R/[0-9]*-*/ | while read d; do [ -s $d/npu_top.odb ] && [ -s $d/after_grt.guide ] && [ -s $d/state_out.json ] && echo $d; done | tail -1)
T=flow/runs/chk_$(basename $O); mkdir -p $T
SDC=${SDC:-${L}resolved.sdc}; echo "layout $L   guides $G   sdc $SDC" | tee "$O/source.txt"
python3 scripts/stage_check.py $R ${L}npu_top.odb $SDC "$T" ${CLASSES:+--prelayout flow/runs/npu_c5/prelayout} --wires global_routing --par ${PAR:-3} > "$O/stage.txt" 2>&1 & S=$!
python3 scripts/layout_ffs.py $R ${L}npu_top.odb "$O/ffs.json" > /dev/null; python3 flow/checks/macro_power.py ${L}npu_top.odb "$O/macro_power.json" > "$O/macro_power.txt" 2>&1
python3 scripts/route_detours.py $G > "$O/detours.txt" 2>&1; wait $S || { echo "stage_check failed"; exit 1; }
cp "$T/summary.json" "$O/"; n() { python3 -c "import json,sys; d=json.load(open('$1')); print($2)"; }
det=$(grep -oP 'um: \K\d+' "$O/detours.txt" | head -1); 
# overflow after the last step, counted from its guides; the router's own table is from EZ130.PostGRTRounds
B=$(ls -d $R/[0-9]*-ez130-postgrtrounds | tail -1); python3 scripts/recount_overflow.py $B $G "$O/overflow.json" > "$O/overflow.txt" 2>&1
ovf=$(python3 -c "import json; d=json.load(open('$O/overflow.json')); print(d['overflow'] if not d['clock_trunks_changed'] and not d['cells_with_less_usage_than_wires'] else '')" 2>/dev/null)
# pins that the estimated wires do not reach: the numbers of such a net are wrong (the router says so only in the log)
miss=$(grep -ho 'EST-0026.*' $T/*_x*.log | sort -u | wc -l); [ $(ls $T/*_x*.log | wc -l) = 9 ] || miss=
python3 scripts/b_table.py "$T/summary.json" ${miss:+--unrouted $miss} ${det:+--detours $det} ${ovf:+--overflow $ovf} --copies $(n "$O/ffs.json" "d['copies']") --power-bad $(n "$O/macro_power.json" "d['count'] if d['complete'] else 99") > "$O/table.md"; rc=$?; exit $rc
