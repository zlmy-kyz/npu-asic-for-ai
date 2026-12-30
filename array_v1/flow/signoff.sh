#!/bin/bash
# usage: signoff.sh <run tag> [early|finish]     (inside the iic container)
#   no mode: everything, after run.sh <tag>
#   early:   the long checks, while the flow is still in its Magic DRC. They read the files of the
#            state that Magic DRC got (netlists, GDS, ODB, SPEF: nothing after that step changes them)
#   finish:  after run.sh: stops unless those files are byte for byte the ones in final/, then reports
# Everything LibreLane's flow does not do for spec v1.3: density fill, KLayout
# DRC / maximal / antenna / density and LVS on the FILLED layout,
# 9-corner STA with raw skew, KLayout rule coverage. Work files go to
# runs/<tag>/signoff, the reports to ../reports/<tag>, then the verdict.
cd "$(dirname "$0")"; F=$PWD; t=$1; R=$F/runs/$t; S=$R/signoff; P=$F/../reports/$t; K=$F/checks
[ -n "$t" ] || { echo "no run tag"; exit 2; }
mode=${2:-all}; I=$R; mkdir -p $S $P
if [ $mode = early ]; then
  I=$R/staged; mkdir $I || exit 2; for d in $R/*-openroad-stapostpnr; do ln -s $d $I/; done
  python3 $K/stage_final.py "$(ls -d $R/*-magic-drc | tail -1)/state_in.json" $I/final || exit 2
fi
if [ $mode = finish ]; then python3 $K/stage_final.py --compare $R/staged/final $R/final || exit 2; fi
g=$(ls $I/final/gds/*.gds); pnl=$(ls $I/final/pnl/*.pnl.v); nl=$(ls $I/final/nl/*.nl.v)
if [ $mode != finish ]; then
rm -rf "${S:?}/drc"; rm -f "${P:?}"/*.json
bash $K/fill.sh $g $S/pe_array.filled.gds $S/fill.log || exit 2
G=$S/pe_array.filled.gds; h=$(sha256sum $G | cut -d' ' -f1)
D=/foss/pdks/ihp-sg13g2/libs.tech/klayout/tech/drc
python3 $K/fill_diff.py $g $G $P/fill_diff.json &
# three independent groups side by side (N = 8: about 5 GB together)
python3 $K/klayout_deck.py main $G $S/drc --threads 2 &
( for d in antenna maximal wide density; do python3 $K/klayout_deck.py $d $G $S/drc --threads 1; done ) &
( bash $K/lvs.sh $G $pnl $S/lvs; bash $K/power_grid.sh $(ls $I/final/odb/*.odb) $S/pg > /dev/null
  python3 $F/../scripts/sta_signoff.py $I $S/sta > $S/sta.txt 2>&1 ) &
wait
cp $S/pg/power_grid.json $P/
rm -rf "${S:?}/ref"; python3 $D/run_drc.py --path=$G --topcell=pe_array --run_dir=$S/ref --antenna --mp=${MP:-3} --density_thr=${MP:-3} > $S/ref.log 2>&1
python3 $K/rule_coverage.py $P/rules.json $P/klayout_rules.md $S/drc/{main,maximal,antenna,density}.json $S/ref
fi   # end of the long checks
[ $mode = early ] && { echo "early checks done"; exit 0; }
G=$S/pe_array.filled.gds; h=$(sha256sum $G | cut -d' ' -f1)
for d in main maximal wide antenna density; do cp $S/drc/$d.json $P/drc_$d.json; done
python3 - $h $S $P $nl $g <<'X'
import hashlib, json, sys
h, S, P, nl, g = sys.argv[1:]
for a, b in (("lvs/lvs_result.json", "lvs.json"),):
    j = json.load(open(f"{S}/{a}")); j["sha256"] = h; json.dump(j, open(f"{P}/{b}", "w"), indent=1)
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
sys.path.insert(0, "../scripts"); import glob; from latch_cells import latch_cells
syn = glob.glob(P.replace("reports", "flow/runs") + "/*-synthesis/pe_array.nl.v")
json.dump({"latch_cells": max(latch_cells(nl), latch_cells(syn[0])), "nl_sha256": sha(nl), "gds_sha256": sha(g), "filled_gds_sha256": h}, open(P + "/sources.json", "w"), indent=1)
X
cp $S/sta/sta_signoff.json $R/resolved.json $P/; cp $R/final/metrics.json $P/; cp logs/$t.exit $P/exit
cp $R/*-synthesis/reports/stat.rpt $P/synth_stat.rpt
mkdir -p $P/sta; for c in $S/sta/*_*/; do n=$(basename $c); mkdir -p $P/sta/$n; cp $c/{setup_worst,hold_worst,clock_arrival,unconstrained,unannotated,drv}.rpt $P/sta/$n/; done
python3 ../scripts/judge_v1.py $P --json $P/verdict.json | tee $P/verdict.txt
