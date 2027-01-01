# Transition time of every pin of the clock network, one corner. env: LIB NL SPEF SDC OUT EXTRA
# "set_max_transition 0.60 -clock_path" is read but never applied by this version of OpenSTA: clock pins are judged against
# the data limit. So the values are read pin by pin: a data-side limit of 1 fs makes the tool list the value of every pin.
read_liberty $::env(LIB)
read_verilog $::env(NL)
link_design pe_array
read_spef $::env(SPEF)
read_sdc $::env(SDC)
set_propagated_clock [all_clocks]
if {[info exists ::env(EXTRA)] && $::env(EXTRA) ne ""} { source $::env(EXTRA) }
puts "VAL tool_slew_vio [sta::max_slew_violation_count]"
set_max_transition 0.10 -clock_path [all_clocks]
puts "VAL tool_slew_vio_clock_path_0.10 [sta::max_slew_violation_count]"
set h [open $::env(OUT).pins w]
puts $h "clk in 1"
foreach p [get_fanout -flat -from [get_ports clk]] { set n [get_full_name $p]; if {$n ne "clk"} { puts $h "$n [get_property $p direction] [llength [get_nets -quiet -of_objects $p]]" } }
close $h
set_max_transition 0.000001 -data_path [all_clocks]
report_check_types -max_slew -violators -max_count 10000000 -digits 4 > $::env(OUT).slew
puts "VAL done 1"
