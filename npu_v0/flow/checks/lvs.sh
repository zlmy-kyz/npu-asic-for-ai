#!/bin/bash
# usage: lvs.sh LAYOUT.gds NETLIST.pnl.v OUT_DIR
# Magic extracts the real GDS down to transistors, netgen compares it with the
# powered routed netlist (cells from the EZ130 CDL). At N = 8 netgen compares all
# cells down to transistors within a minute but gives no answer on the top level,
# so it gets a time limit (NGT seconds) and checks/lvs_top.py compares the top
# level, every instance pin by pin name; lvs_judge.py combines the two.
# Writes OUT/lvs_result.json
# {"count": N or null, "complete": ...}; count = netgen's errors, null if any
# step did not finish. The SRAM macros are black boxes: their pins come from the LEF, which is read
# first, and lvs_top.py compares every pin of every macro by name.
# Exit 0 clean, 1 mismatch, 2 not finished.
P=/foss/pdks/ihp-sg13g2; G=$(realpath "$1"); V=$(realpath "$2"); mkdir -p "$3"; O=$(realpath "$3"); H=$(cd "$(dirname "$0")"; pwd); T=${TOP:-npu_top}; M=RM_IHPSG13_1P_1024x64_c2_bm_bist
rm -rf $O/*.ext $O/$T.spice $O/lvs.rpt $O/lvs.json $O/lvs_result.json $O/top.txt; s=$SECONDS
cat > $O/ext.tcl <<X
crashbackups stop
drc off
locking disable
lef read $P/libs.ref/ez130_8t/lef/ez130_sg13g2_tech.lef
lef read $P/libs.ref/sg13g2_sram/lef/$M.lef
gds noduplicates true
gds drccheck no
gds read $G
load $T
select top cell
extract path $O
extract no all
extract do local
extract unique
extract all
ext2spice lvs
ext2spice -p $O -o $O/$T.spice
puts "EXTRACT_DONE"
quit -noprompt
X
( cd $O; magic -dnull -noconsole -rcfile $P/libs.tech/magic/ihp-sg13g2.magicrc ext.tcl < /dev/null > ext.log 2>&1 ); r1=$?
python3 $H/lvs_prep.py $P/libs.ref/ez130_8t/cdl/ez130_8t.cdl "$V" $O > $O/prep.log 2>&1; r2=$?
cat > $O/lvs.tcl <<X
set la [readnet spice $O/$T.spice]
set ne [readnet spice $O/cells.spice]
readnet verilog $O/sch.v \$ne
lvs "\$la $T" "\$ne $T" $P/libs.tech/netgen/ihp-sg13g2_setup.tcl $O/lvs.rpt -blackbox -json
puts "NETGEN_DONE"
quit
X
python3 $H/lvs_top.py $O/$T.spice $O/sch.v $T > $O/top.txt 2>&1 &
( cd $O; timeout ${NGT:-300} netgen -batch source $O/lvs.tcl < /dev/null > $O/netgen.log 2>&1 ); r3=$?; wait
rm -f $O/*.ext
python3 $H/lvs_judge.py $O $T $r1 $r2 $r3 $((SECONDS-s)) $(grep -c '^ *PIN ' $P/libs.ref/sg13g2_sram/lef/$M.lef)
