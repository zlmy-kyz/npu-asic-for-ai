#!/bin/bash
# usage: swap_vias.sh <run tag> <routed step dir name> <new step dir name> "net x y old_via new_via;..."     (in the container)
# Replaces single vias in the routed layout (flow/checks/swap_vias.py), checks the whole chip again with the router's own
# check_drc, before and after, and writes a flow state to go on from. The netlist is not touched.
set -e; cd "$(dirname "$0")/../flow/runs/$1"; O=$PWD/$2; N=$PWD/$3; C=$PWD/../../checks; mkdir -p $N
or() { /foss/tools/openroad-librelane/bin/openroad -exit -no_init -no_splash -threads 4 "$@"; }
F=$O/npu_top.odb OUT=$N/npu_top.odb SWAP="$4" or -python $C/swap_vias.py > $N/swap.log 2>&1 || { tail -5 $N/swap.log; exit 1; }
cat $N/swap.log
for w in before after; do f=$O; [ $w = after ] && f=$N
  echo "read_db $f/npu_top.odb; drt::check_drc -output_file $N/drc_$w.rpt; if {\"$w\" == \"after\"} {write_def $N/npu_top.def}; exit" > $N/$w.tcl
  /usr/bin/time -f "$w %e s %M KB" -a -o $N/time.txt /foss/tools/openroad-librelane/bin/openroad -exit -no_init -no_splash -threads 4 $N/$w.tcl > $N/$w.log 2>&1
  echo "routing DRC $w: $(grep -c 'violation type' $N/drc_$w.rpt || true)"; done
python3 - $O $N <<'X'
import json, sys; o, n = sys.argv[1:]; s = json.load(open(o + "/state_out.json"))
s["odb"], s["def"] = n + "/npu_top.odb", n + "/npu_top.def"; s["metrics"]["route__drc_errors"] = open(n + "/drc_after.rpt").read().count("violation type")
json.dump(s, open(n + "/state_out.json", "w"), indent=1); print("state written, route__drc_errors", s["metrics"]["route__drc_errors"])
X
