# Hold and setup slack of every flip-flop and SRAM input pin, and the transition time of every pin, for est_vs_real.py.
# Sourced with $dump (a file name) set, once with the estimated wires before detailed routing and once with the extracted ones.
set dump_f [open $dump.slack w]
foreach p [all_registers -data_pins] { puts $dump_f "[string map {\\ {}} [get_full_name $p]] [get_property $p slack_min] [get_property $p slack_max]" }
close $dump_f
# a limit of 1 fs lists every pin (see stage_check.tcl). Last, because it stays in force
set_max_transition 0.000001 -data_path [all_clocks]
report_check_types -max_slew -violators -max_count 10000000 -digits 4 > $dump.slew
