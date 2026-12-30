source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
set_propagated_clock [all_clocks]
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
source $::env(SCRIPTS_DIR)/openroad/common/grt.tcl
estimate_parasitics -global_routing
puts "WS [worst_slack -min]"
set h [open $::env(STEP_DIR)/est_hold.txt w]
foreach p [all_registers -data_pins] { puts $h "[get_full_name $p] [get_property $p slack_min]" }
close $h
write_views
