#!/bin/bash
# usage (inside the iic container, in /work/array_v1/formal):
#   cut_lec.sh <tag> <netlist.v> [N] [rtl_dir] [pe_os.sv]
# Equivalence of a gate netlist against the RTL with every flip-flop cut open
# (ISSUES 55): both sides are flattened, each flip-flop bit is paired with the
# flip-flop of the other side that carries the same register name (any of the
# names of its Q net), and each pair is replaced by one shared input <p>_q and
# two outputs <p>_d (gold next state, gate next state). What is left is purely
# combinational: every next-state bit and every primary output is then proven
# equal on its own by equiv_simple, from the shared flip-flop values and the
# primary inputs. No induction, no assumption between proofs. Together this
# shows: from any state where paired flip-flops hold equal values, both designs
# compute the same next state and the same outputs, i.e. they are equivalent
# (given the same reset / initial values, which the paired flip-flops are).
# The pairing has to cover every flip-flop of both sides; cut_pair.py fails
# otherwise. Logs: cut_<tag>.log (Yosys), cut_<tag>.pair.txt (pairing).
set -u
tag=$1; nl=$2; N=${3:-8}; rtl=${4:-/work/array_v0/rtl}; pe=${5:-$rtl/pe_os.sv}
LIB=/tmp/ez130_tt.lib
[ -f $LIB ] || zcat /foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/lib/ez130_8t_tt_1p20v_25c.lib.gz > $LIB
nlsha=$(sha256sum $nl | cut -d' ' -f1); rtlsha=$(cat $pe $rtl/skew_dly.sv $rtl/skew_dly_rst.sv $rtl/drain_ctrl.sv $rtl/pe_array.sv | sha256sum | cut -d' ' -f1)
W=/tmp/cut_$tag; rm -rf $W; mkdir -p $W
s0=$(date +%s)
cat > $W/gold.ys <<EOT
read_slang $pe $rtl/skew_dly.sv $rtl/skew_dly_rst.sv $rtl/drain_ctrl.sv $rtl/pe_array.sv --top pe_array -G N=$N
prep -top pe_array -flatten
memory
async2sync
dffunmap
# memory mapping reads the delay lines' last word through constant-address
# read logic; fold it to plain wires, so that the word's flip-flops carry the
# same names (q, a_l, ...) as in the netlist. opt_clean without -purge keeps
# every public name.
opt_expr
opt_clean
splitnets
write_json $W/gold.json
EOT
cat > $W/gate.ys <<EOT
read_liberty -ignore_miss_func $LIB
read_verilog $nl
# physical-only cells of the final netlist (no logic, not in the liberty file)
delete t:WELLTAP t:FILLER* t:DECAP* t:ANTENNA*
techmap -map /work/array_v1/formal/dff_map_ez130.v
prep -top pe_array -flatten
async2sync
dffunmap
write_json $W/gate.json
EOT
( yosys -q -l $W/gold.log -s $W/gold.ys > /dev/null 2>&1 ) & 
( yosys -q -l $W/gate.log -s $W/gate.ys > /dev/null 2>&1 ) &
wait
python3 /work/array_v1/formal/cut_pair.py $W/gold.json $W/gate.json $W/gold_cut.json $W/gate_cut.json > $W/pair.txt 2>&1
prc=$?
{ echo "# netlist $nl"; echo "# netlist sha256 $nlsha"; echo "# rtl sha256 (5 files in read order) $rtlsha"; cat $W/pair.txt; } > cut_$tag.pair.txt
tail -5 cut_$tag.pair.txt
if [ $prc -ne 0 ]; then echo "$tag PAIRING OR CLOCK CHECK FAILED"; exit 2; fi
cat > cut_$tag.ys <<EOT
read_json $W/gold_cut.json
rename pe_array gold
read_json $W/gate_cut.json
rename pe_array gate
# keep only the port names, so that equiv_make pairs ports and nothing else
opt_clean -purge
# nothing sequential may be left after the cut
select -assert-none t:\$dff t:\$_DFF_* t:\$dffe t:\$sdff* t:\$adff* t:\$dlatch* t:\$_DLATCH_*
tee -o cut_${tag}.ports.txt select -count gold/o:d|*
tee -a cut_${tag}.ports.txt select -count gate/o:d|*
tee -a cut_${tag}.ports.txt select -count gold/i:q|*
equiv_make gold gate equiv
hierarchy -top equiv
equiv_simple
equiv_status
equiv_status -assert
EOT
s1=$(date +%s)
yosys -q -l $W/prove.log -s cut_$tag.ys > /dev/null 2>&1
rc=$?
{ echo "# netlist $nl"; echo "# netlist sha256 $nlsha"; echo "# rtl sha256 (5 files in read order) $rtlsha"; cat $W/prove.log; } > cut_$tag.log
s2=$(date +%s)
echo "# cut_lec.sh $tag netlist=$nl N=$N rc=$rc prep=$((s1-s0))s prove=$((s2-s1))s" >> cut_$tag.log
echo "$tag rc=$rc prep=$((s1-s0))s prove=$((s2-s1))s $(grep -E 'Found [0-9]+ \$equiv cells|Of those cells' cut_$tag.log | tail -2 | tr '\n' ' ')"
exit $rc
