#!/bin/bash
# Copy deliverables from the local work dir into deliver/ (then to the project folder).
# usage: package.sh   (run on the host in /home/user/work/pe1)
set -e
D=deliver; R=flow/runs
mkdir -p $D/rtl $D/rtl_var $D/tb $D/flow $D/scripts $D/formal $D/gds $D/reports
cp rtl/*.sv $D/rtl/
cp -r rtl_var/* $D/rtl_var/
cp -r tb/. $D/tb/; rm -rf $D/tb/sim_build* $D/tb/__pycache__ $D/tb/results.xml
cp scripts/*.py scripts/*.sh $D/scripts/
cp /mnt/project-files/npu-pe-v0/scripts/path_breakdown.py $D/scripts/path_breakdown_v0.py
cp -r formal/. $D/formal/; rm -f $D/formal/tt.lib
# flow: configs, scripts, summaries, logs (no run dirs), synth-only runs: reports only
cp flow/config_*.json flow/sweep.sh flow/run_queue2.sh flow/queue*.txt flow/summarize.py $D/flow/
mkdir -p $D/flow/logs; cp flow/logs/*.exit $D/flow/logs/
for l in flow/logs/*.log; do tail -60 $l > $D/flow/logs/$(basename $l .log).tail.txt; done
for sub in synth_rst parts; do
  mkdir -p $D/flow/$sub; cp flow/$sub/*.json flow/$sub/*.sh flow/$sub/*.csv flow/$sub/*.sv $D/flow/$sub/ 2>/dev/null || true
  for r in flow/$sub/runs/*; do t=$(basename $r); mkdir -p $D/flow/$sub/runs/$t
    cp $r/resolved.json $D/flow/$sub/runs/$t/; cp $r/*-yosys-synthesis/reports/stat.rpt $D/flow/$sub/runs/$t/; cp $r/*-yosys-synthesis/reports/latch.rpt $D/flow/$sub/runs/$t/; done
done
mkdir -p $D/flow/explore; cp $R/explore/summary.rpt $R/explore/resolved.json $D/flow/explore/
# reports for every full-flow run
for r in $R/*; do t=$(basename $r); [ -f $r/final/metrics.json ] || continue; o=$D/reports/$t; mkdir -p $o
  cp $r/final/metrics.json $r/resolved.json $o/
  cp $r/*-yosys-synthesis/reports/stat.rpt $o/synth_stat.rpt
  sp=$(ls -d $r/*-openroad-stapostpnr | tail -1); cp $sp/summary.rpt $o/sta_summary.rpt
  for c in nom_tt_025C_1v80 nom_ss_100C_1v60 max_ss_100C_1v60 nom_ff_n40C_1v95; do
    # keep the first 5 paths of each report (the full reports are ~0.5 MB each)
    awk '/^Startpoint:/{n++} n<=5' $sp/$c/max.rpt > $o/${c}_setup.rpt
    awk '/^Startpoint:/{n++} n<=5' $sp/$c/min.rpt > $o/${c}_hold.rpt
  done
  python3 scripts/path_stages.py $r/final/nl/pe_wrap.nl.v $sp/nom_ss_100C_1v60/max.rpt $sp/max_ss_100C_1v60/max.rpt > $o/path_stages.txt 2>&1 || true
done
# GDS + netlists for the key runs
for t in d10 t13 t10_die130 t9_die130 nt9 csa_t10 a3_t9; do [ -d $R/$t ] || continue; o=$D/gds/$t; mkdir -p $o
  cp $R/$t/final/gds/pe_wrap.gds $R/$t/final/nl/pe_wrap.nl.v $R/$t/final/pnl/pe_wrap.pnl.v $R/$t/final/sdc/pe_wrap.sdc $R/$t/final/metrics.json $o/
  cp $R/$t/*-yosys-synthesis/pe_wrap.nl.v $o/pe_wrap.synth.nl.v
  cp $D/reports/$t/sta_summary.rpt $o/
done
python3 scripts/summarize_v1.py $(ls -d $R/* | grep -v explore) > $D/flow/sweep_summary.csv
echo packaged; du -sh $D
