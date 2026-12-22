#!/bin/bash
# usage (inside the iic container, in /work/array_v0/formal):
#   sat_tempinduct.sh <tag> <netlist.v> [N] [maxsteps] [seconds]
# The spec's literal method (阵列规格v0 "形式等价"): one miter of the RTL and
# the gate netlist, proven with Yosys "sat -tempinduct" (base case from the
# all-zero initial state, then temporal induction up to <maxsteps>). Stopped
# after <seconds> (default 7200). Log: sat_<tag>.log; the last lines say where
# it stopped and how long it ran.
tag=$1; nl=$2; N=${3:-8}; steps=${4:-10}; lim=${5:-7200}
rtl=/work/array_v0/rtl; pe=$rtl/pe_os.sv
LIB=/tmp/sky130_tt.lib
[ -f $LIB ] || zcat $PDK_ROOT/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib.gz > $LIB
cat > sat_$tag.ys <<EOT
read_slang $pe $rtl/skew_dly.sv $rtl/skew_dly_rst.sv $rtl/drain_ctrl.sv $rtl/pe_array.sv --top pe_array -G N=$N
prep -top pe_array -flatten
memory
async2sync
rename pe_array gold
design -stash gold
read_liberty -ignore_miss_func $LIB
read_verilog $nl
delete t:*__tapvpwrvgnd_* t:*__fill_* t:*__decap_* t:*__fakediode_*
prep -top pe_array -flatten
async2sync
rename pe_array gate
design -stash gate
design -copy-from gold -as gold gold
design -copy-from gate -as gate gate
miter -equiv -flatten -make_assert gold gate miter
hierarchy -top miter
sat -verify -tempinduct -prove-asserts -set-init-zero -maxsteps $steps
EOT
s=$(date +%s)
timeout $lim yosys -l sat_$tag.log -s sat_$tag.ys > /dev/null 2>&1
rc=$?
e=$(( $(date +%s) - s ))
st=$(grep -E "Trying induction|Induction step|Base case|SUCCESS|FAIL|failed" sat_$tag.log | tail -2 | tr '\n' ' ')
echo "# sat_tempinduct.sh $tag netlist=$nl N=$N maxsteps=$steps limit=${lim}s rc=$rc (124 = stopped at the time limit) elapsed=${e}s last: $st" >> sat_$tag.log
echo "$tag rc=$rc ${e}s $st"
