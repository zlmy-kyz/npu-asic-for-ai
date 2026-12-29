#!/bin/bash
# usage (inside the iic container): run_gls.sh <name> <netlist.v> <N> <TESTS> [A10_BLOCKS]
# Copies array_v0/tb (read-only for the backend) to /tmp/gls/<name> and runs the
# testbench's own gate-level mode there with the EZ130 model:
#   make GLS=1 GLS_LIB="<EZ130 Verilog> ez130_physical_stubs.v" GLS_ARGS=-g2012
# Log: array_v1/reports/gls/<name>.log, headed by the sha256 of netlist and model.
name=$1; nl=$(realpath $2); n=$3; tests=$4; blk=${5:-100}
A=$(cd "$(dirname "$0")/.."; pwd); LIB=/foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/verilog/ez130_8t.v
[ -f $LIB ] || LIB=$(ls /foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/verilog/*.v | head -1)
w=/tmp/gls/$name; rm -rf $w; mkdir -p $w $A/reports/gls; cp $A/../array_v0/tb/*.py $A/../array_v0/tb/*.sv $A/../array_v0/tb/Makefile $w/
log=$A/reports/gls/$name.log; s=$(date +%s)
{ echo "# netlist $nl"; echo "# netlist sha256 $(sha256sum $nl | cut -d' ' -f1)"; echo "# cell model $LIB sha256 $(sha256sum $LIB | cut -d' ' -f1)"; echo "# N=$n TESTS=$tests A10_BLOCKS=$blk"; } > $log
(cd $w && make GLS=1 GLS_LIB="$LIB $A/scripts/ez130_physical_stubs.v" GLS_ARGS=-g2012 NETLIST=$nl N=$n TESTS=$tests A10_BLOCKS=$blk) >> $log 2>&1; rc=$?
# the testbench prints one summary line; without it nothing was tested
sum=$(grep -E "TESTS=[0-9]+ PASS=[0-9]+ FAIL=[0-9]+" $log | tail -1); [ -n "$sum" ] || rc=99
grep -qE "FAIL=[1-9]" <<< "$sum" && [ $rc = 0 ] && rc=1
echo "# run_gls.sh $name rc=$rc wall=$(( $(date +%s) - s ))s" >> $log; echo "$name $sum"; echo "rc=$rc wall=$(( $(date +%s) - s ))s"; exit $rc
