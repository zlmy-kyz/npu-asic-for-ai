#!/bin/bash
# usage: eco.sh <step 50 directory of full run 1> <out dir>     (inside the iic container)
# Makes the repaired layout again from eco/changes.json: <out>/npu_top.odb, then the router's own checks on it:
#   antennas at a limit of 190 and of 200, the whole chip's wiring with two tilings. Result: <out>/eco.json
cd "$(dirname "$0")/.."; F=$PWD; A=$(realpath "$1"); mkdir -p "$2"; O=$(realpath "$2"); X="/foss/tools/openroad-librelane/bin/openroad -exit -no_init -no_splash"; export PYTHONDONTWRITEBYTECODE=1
s=$(date +%s); rm -f $O/*.rpt $O/*.json $O/*.odb
LIST=$F/eco/changes.json F=$A/npu_top.odb STAGE=all OUT=$O/npu_top.odb $X -python $F/eco/apply.py > $O/apply.log 2>&1; a=$?; echo "apply $(($(date +%s)-s)) s exit $a"; [ $a = 0 ] || { tail -3 $O/apply.log; exit 1; }
cat > $O/ant.tcl <<T
read_db $O/npu_top.odb
set ls {}; foreach l [[ord::get_db_tech] getLayers] { if {[\$l getType] eq "ROUTING" && [\$l hasDefaultAntennaRule]} { lappend ls [\$l getDefaultAntennaRule] } }
if {[info exists ::env(K)]} { foreach r \$ls { \$r setAreaFactor \$::env(K) } }
puts "rules [llength \$ls] limit [[lindex \$ls 0] getCAR]"
puts "nets with a violation: [check_antennas -report_file \$::env(RPT) -report_violating_nets]"
T
RPT=$O/ant200.rpt $X $O/ant.tcl > $O/ant200.log 2>&1 & p=$!
K=$(python3 -c 'print(200/190)') RPT=$O/ant190.rpt $X $O/ant.tcl > $O/ant190.log 2>&1; wait $p
for x in 200 190; do python3 checks/router_antennas.py $O/ant$x.rpt | grep . > $O/ant$x.txt; echo "gates over $x: $(wc -l < $O/ant$x.txt)"; done
for h in 0 2100; do ODB=$O/npu_top.odb RPT=$O/drc_$h.rpt SHIFT=$h $X -threads 4 checks/check_drc.tcl > $O/drc_$h.log 2>&1; echo "check_drc $h $(($(date +%s)-s)) s exit $?"; done
touch $O/drc_0.rpt $O/drc_2100.rpt; python3 checks/check_drc.py $O/drc.json $O/drc_0.rpt $O/drc_0.log $O/drc_2100.rpt $O/drc_2100.log
