# EZ130.SramBuffers: the last touch before detailed routing. The antenna repair puts other wires in, and then a few input pins of
# the SRAM macros are above their slew limit again. Each SRAM input pin above the limit, or above 80 % of the slow limit
# (detailed routing and extraction change the wires once more), gets a BUFX8 and an antenna diode beside it.
# Nothing is routed again: the whole chip would get another clock tree route (tried: hold into one SRAM -0.56 ns). Only the nets
# of the new and moved cells get a piece of route from where they were to where the pin is now, over routing cells with a free
# track, so this cannot make an overflow.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
set_propagated_clock [all_clocks]
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
foreach file {diode_procs sram_procs route_procs} { source $::env(EZ_PLUGIN_DIR)/$file.tcl }
proc say {text} { puts "\[INFO\] [clock format [clock seconds] -format %H:%M:%S] $text" }
set block [ord::get_db_block]; set dir $::env(STEP_DIR)
if { ![grt::have_routes] } { puts "\[ERROR\] no routes"; exit 1 }
estimate_parasitics -global_routing
say "before: slew [sta::max_slew_violation_count], cap [sta::max_capacitance_violation_count], worst hold [worst_slack -min], worst setup [worst_slack -max]"
foreach inst [$block getInsts] { set old($inst) 1 }
set_placement_padding -global -left 0 -right 0
set moved [place_gently 500 100 {}]
if { [llength $moved] } { puts "\[ERROR\] the layout was not legal"; exit 1 }
set routes [save_routes]
sram_input_buffers $dir/slew.rpt 0.476
set gates {}
foreach inst [$block getInsts] { if { ![info exists old($inst)] } { lappend gates [list x "[$inst getName]/A"] } }
set new [add_diodes $gates [[ord::get_db] findMaster [lindex [split $::env(DIODE_CELL) "/"] 0]] [lindex [split $::env(DIODE_CELL) "/"] 1] "ANTENNA_sram_"]
set moved [place_gently 500 100 $new]
foreach inst [$block getInsts] { if { ![info exists old($inst)] } { lappend moved $inst } }
set nets {}
foreach inst $moved { foreach pin [$inst getITerms] { set net [$pin getNet]; if { $net ne "NULL" && [lsearch {POWER GROUND} [$net getSigType]] < 0 && ![info exists seen($net)] } { set seen($net) 1; lappend nets $net } } }
say "[llength $nets] nets have pins that are new or have moved"
# the router may have routed some of them again behind our back, without knowing what is taken (ISSUES_npu_v0.md no. 140)
restore_routes $nets $routes
mend_routes $nets $dir
write_all_guides $dir/after_grt.guide
write_views
