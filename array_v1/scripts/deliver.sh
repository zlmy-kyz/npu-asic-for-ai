#!/bin/bash
# usage: deliver.sh <run tag>     (after signoff.sh; writes gds/<tag>/)
# Compressed delivery files and SHA256.txt (sha256 of the uncompressed contents).
set -e; cd "$(dirname "$0")/.."; t=$1; R=flow/runs/$t; O=gds/$t; rm -rf $O; mkdir -p $O
python3 -c "import json,sys; sys.exit(not json.load(open('reports/$t/verdict.json'))['signoff_clean'])" || { echo "$t is not signed off"; exit 1; }
d="# Delivery of $t (array v1, RTL 7a300d0, spec v1.3 4758248). sha256 of the uncompressed contents (zcat X.gz | sha256sum)."
put() { gzip -9 -n -c "$1" > $O/$2.gz; echo "$(sha256sum "$1" | cut -d' ' -f1)  $2" >> $O/sum; d="$d
# $(printf %-24s $2) $3"; }
put $(ls $R/final/gds/*.gds) pe_array.gds "layout before density fill (final/gds)"
put $R/signoff/pe_array.filled.gds pe_array.filled.gds "layout after density fill: the one signed off by KLayout and LVS"
put $(ls -d $R/*-synthesis)/pe_array.nl.v pe_array.synth.nl.v "synthesis netlist"
put $(ls $R/final/nl/*.nl.v) pe_array.nl.v "final netlist without power pins (final/nl)"
put $(ls $R/final/pnl/*.pnl.v) pe_array.pnl.v "final netlist with power pins (final/pnl)"
put $(ls $R/final/def/*.def) pe_array.def "final DEF"
put $(ls $R/final/sdc/*.sdc) pe_array.sdc "SDC written by place and route (final/sdc)"
put $(ls $R/*-openroad-stapostpnr/nom_tt_1p20v_25c/resolved.sdc) pe_array.signoff.sdc "SDC as the sign-off STA resolved it"
for c in min nom max; do put $(ls $R/final/spef/$c*/*.spef) pe_array.$c.spef "extracted parasitics, $c"; done
{ echo "$d"; cat $O/sum; } > $O/SHA256.txt; rm $O/sum
( cd $O; grep -v '^#' SHA256.txt | while read s f; do [ "$(zcat $f.gz | sha256sum | cut -d' ' -f1)" = $s ] || { echo "BAD $f"; exit 1; }; done ) && echo "sha256 of all files checked"
find $O -size +95M -exec echo "TOO BIG" {} \;; du -ch $O/* | tail -20
