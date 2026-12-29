#!/bin/bash
# usage: prelayout_paths.sh <run> <out.rpt>    (inside the iic container)
# Worst register-to-register path into the accumulator and into the product
# register, on the netlist and constraints of scripts/prelayout_sta.py
# (runs/<run>/prelayout), slow corner.
cd "$(dirname "$0")"; R=runs/$1; T=$(mktemp)
cat > $T <<EOT
source $R/prelayout/regnames.tcl
read_liberty /foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/lib/ez130_8t_ss_1p08v_125c.lib.gz
read_verilog $R/prelayout/buffered.nl.v
link_design pe_array
read_sdc [lindex [glob $R/*-openroad-staprepnr/*_ss_1p08v_125c/resolved.sdc] 0]
foreach c {acc mult} { puts "===== \$c"; report_checks -path_delay max -from [all_registers -edge_triggered -clock_pins] -to [get_pins \$cat(\$c)] -fields {fanout cap slew} -digits 3 }
EOT
/foss/tools/openroad-librelane/bin/sta -no_splash -no_init -exit $T | tee $2 | grep -E "=====|slack"; rm -f $T
