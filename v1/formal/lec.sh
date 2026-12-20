#!/bin/bash
# usage (inside iic container, in /work/pe1/formal):
#   lec.sh <tag> <netlist.v> <rtl pe.sv> [defines]
# Proves (sat -tempinduct) that the gate netlist pe_wrap matches RTL pe_wrap:
# from ANY initial state, acc equal after the first load reaches the PE (and,
# with -DACCRST, after any reset), forwarding outputs equal after 2 cycles.
tag=$1; nl=$2; rtl=$3; defs=${4:--DPIPE2 -DACCRST}
cat > lec_$tag.ys <<EOT
read_liberty -ignore_miss_func /work/pe1/formal/tt.lib
read_slang $rtl /work/pe1/rtl/pe_wrap.sv --top pe_wrap
rename pe_wrap gold_pe_wrap
read_verilog $nl
read_verilog -formal $defs chk.v
hierarchy -top chk
proc
flatten
opt_clean
dffunmap
async2sync
sat -tempinduct -prove-asserts -maxsteps 8 -show-ports -verify
EOT
yosys -q -l lec_$tag.log -s lec_$tag.ys > /dev/null 2>&1
rc=$?
if grep -q "Induction step proven: SUCCESS" lec_$tag.log; then r=PROVEN; else r=FAILED; fi
echo "$tag rc=$rc $r"
