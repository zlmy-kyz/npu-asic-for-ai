# Independent sign-off STA of npu_top, one corner, from the delivered files (OpenSTA). From array_v1/flow/sta_signoff.tcl,
# with the six SRAM macros added (sign-off definition v0.3).
# env: CORNER, LIB, MLIB (SRAM library, may be empty: counter-example), NL, SPEF, SDC (resolved sign-off SDC), OUT (directory),
#      EXTRA (optional Tcl sourced after the SDC: used by the counter-examples)
# Writes OUT/<corner>/*.rpt and prints "VAL <name> <value>" lines that scripts/sta_signoff.py collects.
set c $::env(CORNER)
set o $::env(OUT)/$c
file mkdir $o
proc head {f t} { set h [open $f w]; puts $h "# $t"; puts $h "# corner $::env(CORNER)\n# netlist $::env(NL)\n# spef $::env(SPEF)\n# sdc $::env(SDC)\n# lib $::env(LIB)\n# sram lib $::env(MLIB)"; close $h }
read_liberty $::env(LIB)
if {$::env(MLIB) ne ""} { read_liberty $::env(MLIB) }
read_verilog $::env(NL)
link_design npu_top
read_spef $::env(SPEF)
read_sdc $::env(SDC)
set_propagated_clock [all_clocks]
if {[info exists ::env(EXTRA)] && $::env(EXTRA) ne ""} { source $::env(EXTRA) }

# the SRAM macros: how many, and from which library each of them gets its timing
set n 0
foreach i [get_cells *u_macro] {
  incr n
  set l none
  catch { set q [get_lib_cells -of_objects $i]; set l [get_full_name $q] }
  set e 0
  catch { set e [llength [get_timing_edges -from [get_pins [get_full_name $i]/A_CLK] -to [get_pins [get_full_name $i]/A_DOUT\[0\]]]] }
  puts "SRAM [get_full_name $i] $l $e"
}
puts "VAL srams $n"

foreach {k d} {setup max hold min} {
  head $o/${k}_worst.rpt "worst $k path (sign-off SDC, derate and uncertainty included)"
  report_checks -path_delay $d -format full_clock_expanded -fields {slew cap input net fanout} -digits 4 >> $o/${k}_worst.rpt
  puts "VAL ${k}_ws [worst_slack -$d]"
}
# worst path into the flip-flops and into the SRAMs apart: the uncertainty that was really applied is read from these reports
set ffd {}; foreach p [all_registers -data_pins] { if {![string match "*u_macro/*" [get_full_name $p]]} { lappend ffd $p } }
set sin [get_pins {*u_macro/A_ADDR* *u_macro/A_DIN* *u_macro/A_MEN *u_macro/A_WEN *u_macro/A_REN}]
foreach {k d} {setup max hold min} {
  foreach {t pins} [list ff $ffd sram $sin] {
    head $o/${k}_$t.rpt "worst $k path into $t"
    report_checks -path_delay $d -to $pins -format full_clock_expanded -fields {slew cap input net fanout} -digits 4 >> $o/${k}_$t.rpt
  }
  # every macro on its own, reads and writes (record only)
  foreach i [get_cells *u_macro] {
    set m [get_full_name $i]
    foreach {w a} [list read [list -through [get_pins $m/A_DOUT*]] write [list -to [get_pins "$m/A_ADDR* $m/A_DIN* $m/A_MEN $m/A_WEN $m/A_REN"]]] {
      set p [lindex [find_timing_paths -path_delay $d {*}$a -group_path_count 1] 0]
      puts "MACRO $m $w $k [expr {$p eq "" ? "none" : [get_property $p slack]}]"
    }
  }
}
head $o/drv.rpt "max slew / max cap violators (limits: SDC data 1.0 ns; liberty max_capacitance; SRAM pins their library too). Clock pins: see clock_slew.rpt"
report_check_types -max_slew -max_capacitance -violators -max_count 100000 -digits 4 >> $o/drv.rpt
puts "VAL slew_vio [sta::max_slew_violation_count]"
puts "VAL cap_vio [sta::max_capacitance_violation_count]"
foreach {k t} {max_slew slew max_capacitance cap} {
  head $o/${t}_worst.rpt "worst pin for $k"
  report_check_types -$k -digits 4 >> $o/${t}_worst.rpt
}
# the library gives a minimum period for few cells or none: what it gives is in the report, with the worst one of each kind
foreach {k t} {min_pulse_width pulse min_period period} {
  head $o/$t.rpt "$k: violators, then the worst pin (nothing below this line: the libraries give no such limit)"
  report_check_types -$k -violators -max_count 100000 -digits 4 > $o/$t.tmp
  set h [open $o/$t.tmp]; set x [read $h]; close $h; file delete $o/$t.tmp
  set h [open $o/$t.rpt a]; puts $h $x; close $h
  puts "VAL ${t}_vio [regexp -all {\(VIOLATED\)} $x]"
  report_check_types -$k -digits 4 >> $o/$t.rpt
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

if {[info exists ::env(DUMP)]} {  # slack of every end point, with the derate, compared with the estimate before detailed routing (est_vs_real.py)
  set h [open $o/pins.slack w]
  foreach p [all_registers -data_pins] { puts $h "[string map {\\ {}} [get_full_name $p]] [get_property $p slack_min] [get_property $p slack_max]" }
  close $h
}

# raw skew: last minus first clock arrival at the clock pins of all flip-flops and of the SRAMs together, without
# uncertainty (never part of an arrival) and with the derate taken out
set_timing_derate -early 1.0
set_timing_derate -late 1.0
set n 0; set bad 0; set ffs 0; set l {}
foreach p [all_registers -clock_pins] {
  set name [get_full_name $p]
  if {[string match "*u_macro/A_BIST_CLK" $name]} { puts "BISTCLK $name"; continue }
  incr n; if {![string match "*u_macro/*" $name]} { incr ffs }
  set a [get_property $p arrival_max_rise]
  if {![string is double -strict $a] || abs($a) > 1e6} { incr bad; puts "NOARRIVAL $name"; continue }
  lappend l [list $a $name]
}
set l [lsort -real -index 0 $l]
set lo [lindex $l 0]; set hi [lindex $l end]
set h [open $o/clock_arrival.rpt w]
puts $h "# clock arrival (ns, rising edge) at every flip-flop and SRAM clock pin, no derate, no uncertainty\n# corner $c\n# netlist $::env(NL)\n# spef $::env(SPEF)"
puts $h "# clock pins $n ($ffs flip-flops), without an arrival $bad"
if {[llength $l]} {
  puts $h "# earliest [lindex $lo 0] [lindex $lo 1]\n# latest [lindex $hi 0] [lindex $hi 1]\n# skew [expr [lindex $hi 0]-[lindex $lo 0]]"
  foreach x $l { puts $h "[lindex $x 0] [lindex $x 1]" }
  puts "VAL skew [expr [lindex $hi 0]-[lindex $lo 0]]"
  puts "VAL clk_first [lindex $lo 0] [lindex $lo 1]"
  puts "VAL clk_last [lindex $hi 0] [lindex $hi 1]"
}
close $h
puts "VAL clock_pins $n"
puts "VAL ffs $ffs"
puts "VAL no_arrival $bad"

# Transition time of every pin of the clock network. This version of OpenSTA reads "set_max_transition -clock_path" but never
# applies it (ISSUES_npu_v0.md no. 103), so a data-side limit of 1 fs makes it list the value of every pin; the 0.60 ns are
# judged in sta_signoff.py. Last, because it changes the limits.
set h [open $o/clock_net_pins.txt w]
puts $h "clk in 1"
foreach p [get_fanout -flat -from [get_ports clk]] { set n [get_full_name $p]; if {$n ne "clk"} { puts $h "$n [get_property $p direction] [llength [get_nets -quiet -of_objects $p]]" } }
close $h
set_max_transition 0.000001 -data_path [all_clocks]
report_check_types -max_slew -violators -max_count 10000000 -digits 4 > $o/all_slew.tmp
puts "VAL done 1"
