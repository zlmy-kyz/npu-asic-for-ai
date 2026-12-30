#!/bin/bash
# usage (container): [N=8] func_checks.sh <run tag> <part>      (N = 2 by default)
#   parts: lec_syn lec_fin lec_mut lec_mutsyn lec_clk gls (= gls_a + gls_b) gls_mut
#   FIN=<netlist> takes the final netlist from another place (the step directory while the flow still runs)
# Formal equivalence and gate-level simulation of one run and their
# counter-examples. Mutants are made from the final netlist.
cd "$(dirname "$0")/.."; A=$PWD; N=${N:-2}; t=$1; R=flow/runs/$t; fin=${FIN:-$A/$(ls $R/final/nl/*.nl.v)}; syn=$A/$(ls $R/*-synthesis/pe_array.nl.v); W=$A/$R/func; mkdir -p $W reports/formal reports/gls
gate=$(grep -oE '^ *XNOR2X1 \\g_row\[0\]\.g_col\[0\]\.u_pe\._[0-9]+_' $fin | head -1 | awk '{print $2}')
lec() { ( cd formal; bash cut_lec.sh $1 $2 $N; r=$?; mv cut_$1.* ../reports/formal/; echo "$1 exit $r"; exit $r ); }
case $2 in
 lec_syn) lec ${t}_syn $syn;;
 lec_fin) lec ${t}_final $fin;;
 lec_mut) python3 formal/mutate_netlist.py $fin $W/mut.v "$gate" XNOR2X1 XOR2X1 | tee $W/mut.txt; lec ${t}_neg_gate $W/mut.v; [ $? = 1 ];;
 lec_mutsyn) g=$(grep -oE '^ *XNOR2X1 \\g_row\[0\]\.g_col\[0\]\.u_pe\._[0-9]+_' $syn | head -1 | awk '{print $2}')
  python3 formal/mutate_netlist.py $syn $W/muts.v "$g" XNOR2X1 XOR2X1 | tee $W/muts.txt; lec ${t}_neg_syn $W/muts.v; [ $? = 1 ];;
 lec_clk) python3 - $fin $W/clk.v <<'P'
import re, sys
t = open(sys.argv[1]).read(); m = re.search(r"\n\s*DFFQX1 (\S+)\s*\((.*?)\);", t, re.S); ck = re.search(r"\.CK\s*\(\s*(.*?)\s*\)", m[2])
b = m[0].replace(ck[0], ".CK(neg_clk_n)", 1); t = t.replace(m[0], f"\n  wire neg_clk_n;\n  INVX1 neg_clk_inv (.A({ck[1]} ), .Y(neg_clk_n));{b}", 1)
open(sys.argv[2], "w").write(t); print("clock of", m[1], "inverted (was", ck[1] + ")")
P
  lec ${t}_neg_clock $W/clk.v; [ $? = 2 ];;
 gls) bash scripts/run_gls.sh ${t}_final $fin $N a03,a04,a07,a10 100;;
 gls_a) bash scripts/run_gls.sh ${t}_final_a03_a04_a07 $fin $N a03,a04,a07;;   # the same as gls, in two halves side by side
 gls_b) bash scripts/run_gls.sh ${t}_final_a10 $fin $N a10 100;;
 gls_mut) python3 formal/mutate_netlist.py $fin $W/mutg.v "$gate" XNOR2X1 XOR2X1; bash scripts/run_gls.sh ${t}_neg_gate $W/mutg.v $N a03,a04,a07; [ $? != 0 ];;
esac
r=$?; echo "$2 as expected: $([ $r = 0 ] && echo yes || echo NO)"; exit $r
