#!/bin/bash
# usage: deliver.sh <run tag>     (after signoff.sh finish; writes gds/<tag>/)
# Compressed delivery files and SHA256.txt (sha256 of the uncompressed contents).
set -e; cd "$(dirname "$0")/.."; t=$1; R=flow/runs/$t; O=gds/$t; rm -rf $O; mkdir -p $O
python3 -c "import json,sys; sys.exit(not json.load(open('reports/signoff1/$t/verdict.json'))['signoff_clean'])" || { echo "$t is not signed off"; exit 1; }
d="# Delivery of $t (NPU v0, RTL 7d43014, sign-off definition v0.3). sha256 of the uncompressed contents (zcat X.gz | sha256sum)."
put() { gzip -9 -n -c "$1" > $O/$2.gz; echo "$(sha256sum "$1" | cut -d' ' -f1)  $2" >> $O/sum; d="$d
# $(printf %-24s $2) $3"; }
put $(ls $R/final/gds/*.gds) npu_top.gds "layout before density fill (final/gds)"
put $R/signoff/npu_top.filled.gds npu_top.filled.gds "layout after density fill: the one signed off by KLayout and LVS"
put $(ls -d $R/*-synthesis)/npu_top.nl.v npu_top.synth.nl.v "synthesis netlist"
put $(ls $R/final/nl/*.nl.v) npu_top.nl.v "final netlist without power pins (final/nl)"
put $(ls $R/final/pnl/*.pnl.v) npu_top.pnl.v "final netlist with power pins (final/pnl)"
put $(ls $R/final/def/*.def) npu_top.def "final DEF"
put $(ls $R/final/sdc/*.sdc) npu_top.sdc "SDC written by place and route (final/sdc)"
put $(ls $R/*-openroad-stapostpnr/nom_tt_1p20v_25c/resolved.sdc) npu_top.signoff.sdc "SDC as the sign-off STA resolved it"
for c in min nom max; do put $(ls $R/final/spef/$c*/*.spef) npu_top.$c.spef "extracted parasitics, $c"; done
{ echo "$d"; cat $O/sum; } > $O/SHA256.txt; rm $O/sum
( cd $O; grep -v '^#' SHA256.txt | while read s f; do [ "$(zcat $f.gz | sha256sum | cut -d' ' -f1)" = $s ] || { echo "BAD $f"; exit 1; }; done ) && echo "sha256 of all files checked"
find $O -size +95M -exec echo "TOO BIG" {} \;; du -ch $O/* | tail -20
