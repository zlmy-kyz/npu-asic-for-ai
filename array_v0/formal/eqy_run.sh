#!/bin/bash
# usage (inside the iic container, in /work/array_v0/formal):
#   eqy_run.sh <tag> <netlist.v> [N] [rtl_dir] [pe_os.sv]
# Equivalence of a gate netlist against the RTL with EQY (YosysHQ), the same
# tool LibreLane's experimental Yosys.EQY step uses. EQY pairs signals by name,
# cuts the design into partitions at the paired signals, and proves every
# partition (sat, then PDR as a fallback strategy). Exit status 0 and
# "Successfully proved" only if every partition is proven.
tag=$1; nl=$2; N=${3:-8}; rtl=${4:-/work/array_v0/rtl}; pe=${5:-$rtl/pe_os.sv}
LIB=/tmp/sky130_tt.lib
[ -f $LIB ] || zcat $PDK_ROOT/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib.gz > $LIB
cat > eqy_$tag.eqy <<EOT
[gold]
read_slang $pe $rtl/skew_dly.sv $rtl/skew_dly_rst.sv $rtl/drain_ctrl.sv $rtl/pe_array.sv --top pe_array -G N=$N
prep -top pe_array -flatten
memory
async2sync
# the netlist has one escaped wire per register bit (e.g. "acc[13]"); split
# the RTL's internal vectors the same way so EQY can pair them by name
splitnets

[gate]
read_liberty -ignore_miss_func $LIB
read_verilog $nl
# physical-only cells of the final netlist (no logic, not in the liberty file)
delete t:*__tapvpwrvgnd_* t:*__fill_* t:*__decap_* t:*__fakediode_*
prep -top pe_array -flatten
async2sync

[strategy sat]
use sat
depth 5

[strategy pdr]
use sby
engine abc pdr
EOT
s=$(date +%s)
rm -rf eqy_$tag
eqy -j 4 -d eqy_$tag eqy_$tag.eqy > eqy_$tag.log 2>&1
rc=$?
echo "$tag rc=$rc $(( $(date +%s) - s ))s $(grep -E 'Successfully proved|Failed to prove|partitions' eqy_$tag.log | tail -2 | tr '\n' ' ')"
