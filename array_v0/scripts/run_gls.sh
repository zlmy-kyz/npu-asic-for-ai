#!/bin/bash
# usage (inside the iic container): run_gls.sh <name> <netlist.v> <N> <TESTS> [A10_BLOCKS]
# Copies tb/ (read-only for the backend) to /tmp/gls/<name> and runs the
# testbench's own gate-level mode there: make GLS=1 (Icarus + sky130 functional
# models). Log to array_v0/reports/gls/<name>.log, wall time appended.
name=$1; nl=$2; n=$3; tests=$4; blk=${5:-100}
w=/tmp/gls/$name; rm -rf $w; mkdir -p $w
cp /work/array_v0/tb/*.py /work/array_v0/tb/*.sv /work/array_v0/tb/Makefile $w/
log=/work/array_v0/reports/gls/$name.log
s=$(date +%s)
(cd $w && make GLS=1 NETLIST=$nl N=$n TESTS=$tests A10_BLOCKS=$blk) > $log 2>&1
rc=$?
echo "# run_gls.sh $name netlist=$nl N=$n TESTS=$tests A10_BLOCKS=$blk rc=$rc wall=$(( $(date +%s) - s ))s" >> $log
grep -E "TESTS=[0-9]+ PASS" $log | tail -1
echo "rc=$rc wall=$(( $(date +%s) - s ))s"
