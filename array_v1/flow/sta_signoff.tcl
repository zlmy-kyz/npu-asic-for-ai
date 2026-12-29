# Independent sign-off STA of one corner from the delivered files (OpenSTA).
# env: CORNER, LIB, NL, SPEF, SDC (resolved sign-off SDC), OUT (directory),
#      EXTRA (optional Tcl sourced after the SDC: used by the counter-examples)
# Run with /foss/tools/openroad-librelane/bin/sta -no_splash -exit
# Writes OUT/<corner>/{setup_worst,hold_worst,drv,unconstrained,unannotated,clock_arrival}.rpt
# and prints "VAL <name> <value>" lines that scripts/sta_signoff.py collects.
set c $::env(CORNER)
set o $::env(OUT)/$c
file mkdir $o
proc head {f t} { set h [open $f w]; puts $h "# $t"; puts $h "# corner $::env(CORNER)\n# netlist $::env(NL)\n# spef $::env(SPEF)\n# sdc $::env(SDC)\n# lib $::env(LIB)"; close $h }
read_liberty $::env(LIB)
read_verilog $::env(NL)
link_design pe_array
read_spef $::env(SPEF)
read_sdc $::env(SDC)
set_propagated_clock [all_clocks]
if {[info exists ::env(EXTRA)] && $::env(EXTRA) ne ""} { source $::env(EXTRA) }

foreach {k d} {setup max hold min} {
  head $o/${k}_worst.rpt "worst $k path (sign-off SDC, derate and uncertainty included)"
  report_checks -path_delay $d -format full_clock_expanded -fields {slew cap input net fanout} -digits 4 >> $o/${k}_worst.rpt
  puts "VAL ${k}_ws [worst_slack -$d]"
}
head $o/drv.rpt "max slew / max cap violators (limits: SDC data 1.0 ns, clock 0.60 ns; liberty max_capacitance)"
report_check_types -max_slew -max_capacitance -violators -max_count 100000 -digits 4 >> $o/drv.rpt
puts "VAL slew_vio [sta::max_slew_violation_count]"
puts "VAL cap_vio [sta::max_capacitance_violation_count]"
foreach {k t} {max_slew slew max_capacitance cap} {
  head $o/${t}_worst.rpt "worst pin for $k"
  report_check_types -$k -digits 4 >> $o/${t}_worst.rpt
}

head $o/unconstrained.rpt "check_setup -verbose (unconstrained endpoints, no clock, no input delay, loops)"
check_setup -verbose -unconstrained_endpoints -no_clock -multiple_clock -no_input_delay -loops -generated_clocks >> $o/unconstrained.rpt
head $o/unannotated.rpt "report_parasitic_annotation -report_unannotated"
report_parasitic_annotation -report_unannotated >> $o/unannotated.rpt
# a driver without parasitics is harmless only if nothing hangs on its net
set h [open $o/unannotated.rpt]; set rows [split [read $h] "\n"]; close $h
set h [open $o/unannotated.rpt a]; puts $h "\n# per listed driver: number of loads (input pins + output ports) on its net"
set real 0; set idle 0
foreach r $rows {
  if {![regexp {^ (\S+)$} $r -> n]} continue
  set isport [expr {[llength [get_ports -quiet $n]] > 0}]
  set p [expr {$isport ? [get_ports $n] : [get_pins $n]}]
  set net [expr {$isport ? [get_nets $n] : [get_nets -of_objects $p]}]
  set k 0
  foreach q [get_pins -quiet -of_objects $net] { if {[get_property $q direction] ne "output"} { incr k } }
  if {!$isport} { foreach q [get_ports -quiet -of_objects $net] { if {[get_property $q direction] eq "output"} { incr k } } }
  if {$k} { incr real } else { incr idle }
  puts $h "$n loads $k"
}
close $h
puts "VAL unannotated_real $real"
puts "VAL unannotated_idle $idle"

# raw skew: last minus first clock arrival at the flip-flop clock pins, without
# uncertainty (never part of an arrival) and with the derate taken out
set_timing_derate -early 1.0
set_timing_derate -late 1.0
set n 0; set bad 0; set l {}
foreach p [all_registers -clock_pins] {
  incr n
  set a [get_property $p arrival_max_rise]
  if {![string is double -strict $a] || abs($a) > 1e6} { incr bad; puts "NOARRIVAL [get_full_name $p]"; continue }
  lappend l [list $a [get_full_name $p]]
}
set l [lsort -real -index 0 $l]
set lo [lindex $l 0]; set hi [lindex $l end]
set h [open $o/clock_arrival.rpt w]
puts $h "# clock arrival (ns, rising edge) at every flip-flop clock pin, no derate, no uncertainty\n# corner $c\n# netlist $::env(NL)\n# spef $::env(SPEF)"
puts $h "# flip-flops $n, without an arrival $bad"
if {[llength $l]} {
  puts $h "# earliest [lindex $lo 0] [lindex $lo 1]\n# latest [lindex $hi 0] [lindex $hi 1]\n# skew [expr [lindex $hi 0]-[lindex $lo 0]]"
  foreach x $l { puts $h "[lindex $x 0] [lindex $x 1]" }
  puts "VAL skew [expr [lindex $hi 0]-[lindex $lo 0]]"
  puts "VAL clk_first [lindex $lo 0] [lindex $lo 1]"
  puts "VAL clk_last [lindex $hi 0] [lindex $hi 1]"
}
close $h
puts "VAL ffs $n"
puts "VAL ffs_no_arrival $bad"
puts "VAL done 1"
