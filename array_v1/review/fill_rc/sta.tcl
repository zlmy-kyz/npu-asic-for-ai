# sign-off STA of one corner, written by the reviewer: LIBC, SPEF, OUT, W from the environment
read_liberty /foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/lib/ez130_8t_$::env(LIBC).lib.gz
read_verilog $::env(W)/in/pe_array.nl.v
link_design pe_array
read_spef $::env(SPEF)
read_sdc $::env(W)/in/pe_array.signoff.sdc
set o $::env(OUT); file mkdir $o
foreach d {max min} {
  puts "R ws_$d [worst_slack -$d] tns [total_negative_slack -$d]"
  report_checks -path_delay $d -format full_clock_expanded -digits 4 > $o/$d.rpt
}
report_checks -path_delay min -group_count 100000 -endpoint_count 1 -unique_paths_to_endpoint -format end -digits 4 > $o/min_end.rpt
puts "R slew [sta::max_slew_violation_count] cap [sta::max_capacitance_violation_count]"
check_setup -verbose > $o/check.rpt
set f [open $o/arr.txt w]
set_timing_derate -early 1.0; set_timing_derate -late 1.0
set l {}
foreach p [all_registers -clock_pins] { set a [get_property $p arrival_max_rise]; lappend l $a; puts $f "$a [get_full_name $p]" }
close $f
set l [lsort -real $l]; puts "R ffs [llength $l] first [lindex $l 0] last [lindex $l end] skew [expr [lindex $l end]-[lindex $l 0]]"
exit
