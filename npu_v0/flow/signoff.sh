#!/bin/bash
# usage: signoff.sh <run tag> quick|long|finish     (inside the iic container), from array_v1/flow/signoff.sh
#   quick:   after routing, extraction, stream-out and XOR, before Magic DRC: fill, 9-corner STA, KLayout antenna.
#            If one of them fails the rest is not worth running (TASK.md, part C)
#   long:    everything else that LibreLane's flow does not do; can run next to the flow's Magic DRC
#   finish:  after the flow's end: stops unless the files that were checked are byte for byte the ones in final/, then the verdict
# One heavy job at a time (15 GB of memory). Work files: runs/<tag>/signoff, reports: ../reports/signoff1/<tag>
cd "$(dirname "$0")"; F=$PWD; t=$1; mode=$2; R=$F/runs/$t; S=$R/signoff; P=$F/../reports/signoff1/$t; K=$F/checks; J=$F/../scripts; I=$R/staged
[ -n "$t" ] || { echo "no run tag"; exit 2; }
M=RM_IHPSG13_1P_1024x64_c2_bm_bist; G=$S/npu_top.filled.gds; mkdir -p $S $P
tm() { local s=$(date +%s) n=$1; shift; "$@"; local rc=$?; echo "$n $(($(date +%s)-s)) s exit $rc" | tee -a $S/times.txt; return $rc; }
deck() { python3 $K/klayout_deck.py $1 $G $S/drc --threads ${2:-3}; }
case $mode in
quick)
  rm -rf "${I:?}" "${S:?}"/*; mkdir -p $I
  for d in $R/*-openroad-stapostpnr; do ln -s $d $I/; done
  python3 $K/stage_final.py "$(ls -d $R/*-klayout-xor | tail -1)/state_out.json" $I/final || exit 2
  tm fill bash $K/fill.sh $(ls $I/final/gds/*.gds) $G $S/fill.log || exit 2
  DUMP=1 tm sta python3 $J/sta_signoff.py $I $S/sta --par 3 > $S/sta.txt 2>&1; tail -11 $S/sta.txt
  tm antenna_m deck antenna_m; tm antenna_v deck antenna_v;;
long)
  [ -s $G ] || { echo "no filled layout, run quick first"; exit 2; }
  g=$(ls $I/final/gds/*.gds); pnl=$(ls $I/final/pnl/*.pnl.v); odb=$(ls $I/final/odb/*.odb)
  tm main deck main; tm maximal deck maximal; tm wide deck wide; tm density deck density
  tm fill_diff python3 $K/fill_diff.py $g $G $S/fill_diff.json
  tm macro_gds python3 $K/macro_gds.py $G $S/macro_gds.json
  tm power_grid bash $K/power_grid.sh $odb $S/pg > /dev/null
  tm macro_power python3 $K/macro_power.py $odb $S/macro_power.json
  tm lvs bash $K/lvs.sh $G $pnl $S/lvs
  python3 $K/rule_coverage.py $S/rules.json $S/klayout_rules.md $S/drc/{main,maximal,antenna_m,antenna_v,density}.json $F/runs/macro/ref;;
finish)
  python3 $K/stage_final.py --compare $I/final $R/final || exit 2
  rm -f "${P:?}"/*.json; cp $S/drc/{main,maximal,wide,density}.json $S/; for d in main maximal wide density; do mv $S/$d.json $P/drc_$d.json; done
  python3 $K/magic_split.py $(ls $R/*-magic-drc/reports/drc*.rpt | tail -1) $F/runs/macro/magic/drc.rpt $(ls $I/final/gds/*.gds) $P/magic_split.json
  cp $S/{fill_diff,macro_gds,macro_power,rules}.json $S/pg/power_grid.json $S/sta/sta_signoff.json $R/resolved.json $R/final/metrics.json $S/klayout_rules.md $S/times.txt $P/; cp logs/$t.exit $P/exit
  python3 - $S $P $R $F <<'X'
import glob, hashlib, json, sys
S, P, R, F = sys.argv[1:]; sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest(); h = sha(S + "/npu_top.filled.gds")
j = json.load(open(S + "/lvs/lvs_result.json")); j["sha256"] = h; json.dump(j, open(P + "/lvs.json", "w"), indent=1)
# the two antenna parts as one result: both through, same layout, and together exactly the rules of the undivided deck
a, b = (json.load(open(f"{S}/drc/antenna_{x}.json")) for x in "mv"); full = json.load(open(F + "/runs/macro/drc/antenna.json"))["rule_names"]
names = sorted(set(a["rule_names"]) | set(b["rule_names"])); ok = a["complete"] and b["complete"] and a["sha256"] == b["sha256"] and names == sorted(full) and len(full) > 20
json.dump({"deck": "antenna", "sha256": a["sha256"], "complete": ok, "count": a["count"] + b["count"] if ok else None, "rules": {**a["rules"], **b["rules"]}, "rule_names": names, "seconds": [a["seconds"], b["seconds"]]}, open(P + "/drc_antenna.json", "w"), indent=1)
sys.path.insert(0, F + "/../scripts"); from latch_cells import latch_cells
nl = glob.glob(R + "/final/nl/*.nl.v")[0]; syn = glob.glob(R + "/*-synthesis/npu_top.nl.v")
json.dump({"latch_cells": max(latch_cells(nl), latch_cells(syn[0])), "nl_sha256": sha(nl), "gds_sha256": sha(glob.glob(R + "/final/gds/*.gds")[0]), "filled_gds_sha256": h}, open(P + "/sources.json", "w"), indent=1)
X
  cp $R/*-synthesis/reports/stat.rpt $P/synth_stat.rpt
  for c in $S/sta/*_*/; do n=$(basename $c); mkdir -p $P/sta/$n; cp $c/{setup_worst,hold_worst,setup_ff,setup_sram,hold_ff,hold_sram,clock_arrival,clock_slew,unconstrained,unannotated,drv,pulse,period}.rpt $P/sta/$n/; done
  python3 $J/judge_npu.py $P --json $P/verdict.json | tee $P/verdict.txt;;
*) echo "mode?"; exit 2;;
esac
