#!/bin/bash
# usage (in the container): run.sh rtl NETLIST.v TAG          RTL = synthesis netlist (with NETLIST.v.json next to it: more register names)
#                           run.sh net SYNTH.v FINAL.v TAG    synthesis netlist = final netlist, registers paired by instance name
#        NEG=0 leaves the counter-examples out, PAR=n proofs at a time
# One command, exit code 0 only if every point is proved and every counter-example is caught. Writes ../reports/formal/TAG/.
cd "$(dirname "$0")"; H=$PWD; m=$1; W=$(mktemp -d); s=$SECONDS; neg=0; echo 900 > /proc/self/oom_score_adj 2> /dev/null
case $m in
rtl) net=$(realpath $2); t=$3
  yosys -Q -T -p "script gold.ys; write_json $W/gold.json" > $W/gold.log 2>&1 || { tail -3 $W/gold.log; exit 2; }
  gold=$W/gold.json; python3 make_pairing.py | diff -q - pairing.txt || { echo "pairing.txt is not what make_pairing.py writes"; exit 2; };;
net) gold=$(realpath $2); net=$(realpath $3); t=$4;;
*) sed -n 2,6p $0; exit 2;;
esac
O=$H/../reports/formal/$t; mkdir -p $O; rm -rf "${O:?}"/*
{ echo "# RTL (npu_v0/rtl, array_v0/rtl, buffer_v0/rtl), sha256 of every file"; cd $H/../..; sha256sum npu_v0/rtl/*.sv buffer_v0/rtl/*.sv array_v0/rtl/*.sv npu_v0/flow/sram_stub.v | sed 's/^/# /'; cd $H; } > $O/sources.txt
/usr/bin/time -f "peak memory %M KB, %e s" -o $O/time.txt python3 lec.py $gold $net pairing.txt $W/lec --par ${PAR:-1} --time ${T:-300}; rc=$?; cp $W/lec/lec.log $O/; cp $W/lec/result.json $O/ 2> /dev/null
if [ $m = rtl ] && [ ${NEG:-1} = 1 ]; then python3 neg.py $gold $net pairing.txt $W/neg $O/counter_examples.json > $O/counter_examples.log 2>&1; neg=$?; cat $O/counter_examples.log; fi
rm -rf $W; echo "formal $t: equivalence exit $rc, counter-examples exit $neg, $((SECONDS-s)) s" | tee $O/summary.txt; [ $rc = 0 ] && [ $neg = 0 ]
