#!/bin/bash
# usage (inside the iic container, in /work/array_v0/formal):
#   lec_equiv.sh <tag> <netlist.v> [N] [rtl_dir] [pe_os.sv]
# Register-matched equivalence of a gate netlist against the RTL (gold) with
# Yosys equiv_make / equiv_simple / equiv_induct. The netlist has one escaped
# wire per register bit (e.g. "acc[13]"), so the RTL's internal vectors are
# split the same way (splitnets) and registers are paired by name. Each paired
# signal is proven equal given equal paired signals one cycle earlier
# (equiv_induct), so the two designs behave the same from any state in which
# the paired registers agree. Same reading and preparation as eqy_run.sh,
# without EQY's partition files (which grow past 14 GB for the 8x8 array).
# equiv_status -assert fails on any unproven pair.
tag=$1; nl=$2; N=${3:-8}; rtl=${4:-/work/array_v0/rtl}; pe=${5:-$rtl/pe_os.sv}
LIB=/tmp/sky130_tt.lib
[ -f $LIB ] || zcat $PDK_ROOT/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib.gz > $LIB
cat > lec_$tag.ys <<EOT
read_slang $pe $rtl/skew_dly.sv $rtl/skew_dly_rst.sv $rtl/drain_ctrl.sv $rtl/pe_array.sv --top pe_array -G N=$N
prep -top pe_array -flatten
memory
async2sync
splitnets
rename pe_array gold
design -stash gold
read_liberty -ignore_miss_func $LIB
read_verilog $nl
# physical-only cells of the final netlist (no logic, not in the liberty file)
delete t:*__tapvpwrvgnd_* t:*__fill_* t:*__decap_* t:*__fakediode_*
prep -top pe_array -flatten
async2sync
rename pe_array gate
design -stash gate
design -copy-from gold -as gold gold
design -copy-from gate -as gate gate
equiv_make gold gate equiv
hierarchy -top equiv
equiv_simple
equiv_induct
equiv_status
equiv_status -assert
EOT
s=$(date +%s)
yosys -q -l lec_$tag.log -s lec_$tag.ys > /dev/null 2>&1
rc=$?
echo "$tag rc=$rc $(( $(date +%s) - s ))s $(grep -E 'Found [0-9]+ \$equiv cells|Of those cells [0-9]+ are proven|unproven' lec_$tag.log | tail -3 | tr '\n' ' ')"
