#!/bin/bash
# Reviewer's check: how much of the hold uncertainty does the fill metal use up?
# usage (iic-osic-tools 2026.12, repo mounted at $1): run.sh <repo> <empty work dir>       about 2 minutes, 4 GB
#   1. unpack gds/n8_r3 and re-extract the SPEF from the DEF: must equal the delivered one
#   2. fill_rects.py takes the fill shapes out of the filled GDS; rcx.tcl adds them as grounded
#      VGND metal and extracts again. Real fill floats, so this is an upper bound.
#   3. sta.tcl: 9 corners, without and with fill; hold_dump.tcl + hold_mix.py: launch branch of the
#      clock tree with the lightest parasitics, capture branch with the heaviest
set -e; R=$1/array_v1; export W=$2; H=$(cd "$(dirname "$0")"; pwd); B=/foss/tools/openroad-librelane/bin
PAT=/foss/pdks/ihp-sg13g2/libs.tech/librelane/openrcx/IHP_rcx_patterns.rules
mkdir -p $W/in $W/ext $W/sta; for f in $R/gds/n8_r3/*.gz; do zcat $f > $W/in/$(basename ${f%.gz}) & done; wait
python3 $H/fill_rects.py $W
rcx() { FILL=$1 RULES=$2 OUTSPEF=$W/ext/$3.spef $B/openroad -no_splash -exit $H/rcx.tcl > $W/ext/$3.log 2>&1; }
for f in base fill; do for p in min nom max; do r=$R/flow/rcx/patterns_$p.rules; [ $p = nom ] && r=$PAT
  x=; [ $f = fill ] && x=$W/ext/fill.txt; rcx "$x" $r ${f}_$p &
done; wait; done
for p in min nom max; do cmp <(sed '1,/NAME_MAP/d' $W/ext/base_$p.spef) <(sed '1,/NAME_MAP/d' $W/in/pe_array.$p.spef) && echo "SPEF $p: same as delivered"; grep added $W/ext/fill_$p.log; done
for v in base fill; do for p in min nom max; do for c in ss_1p08v_125c tt_1p20v_25c ff_1p32v_m40c; do
  LIBC=$c SPEF=$W/ext/${v}_$p.spef OUT=$W/sta/${v}_${p}_$c $B/sta -no_splash -exit $H/sta.tcl > $W/sta/${v}_${p}_$c.log 2>&1 &
done; wait; echo "$v $p done"; done; done
for v in base_min base_max fill_min fill_max; do SPEF=$W/ext/$v.spef OUT=$W/sta/d_$v $B/sta -no_splash -exit $H/hold_dump.tcl > $W/sta/d_$v.log 2>&1 & done; wait
python3 $H/hold_mix.py $W $R
