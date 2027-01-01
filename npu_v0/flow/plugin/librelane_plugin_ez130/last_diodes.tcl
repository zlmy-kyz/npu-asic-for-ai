# EZ130.LastDiodes: the steps after the antenna repair have given some nets other routes. Each gate that is above the antenna limit
# now (35 % stricter than the rule, as in few_diodes.tcl) gets one more diode; like in sram_buffers.tcl no other route changes.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb
foreach file {diode_procs route_procs} { source $::env(EZ_PLUGIN_DIR)/$file.tcl }
set block [ord::get_db_block]; set dir $::env(STEP_DIR); set rules {}
set margin [expr {$::env(GRT_ANTENNA_REPAIR_MARGIN) + 15}]
foreach layer [[ord::get_db_tech] getLayers] {
    if { [$layer getType] ne "ROUTING" || ![$layer hasDefaultAntennaRule] } { continue }
    set rule [$layer getDefaultAntennaRule]
    if { [$rule getCAR] != 200.0 } { puts "\[ERROR\] [$layer getName]: antenna rule is not the expected one"; exit 1 }
    lappend rules $rule; $rule setAreaFactor [expr {1 / (1 - $margin / 100.0)}]
}
if { [llength $rules] != 7 } { puts "\[ERROR\] antenna rule on [llength $rules] layers, expected 7"; exit 1 }
set routes [save_routes]
if { ![grt::have_routes] } { puts "\[ERROR\] no routes"; exit 1 }
set gates [antenna_gates $dir/antennas.rpt]
puts "\[INFO\] [llength $gates] gates above the limit less $margin %"
foreach rule $rules { $rule setAreaFactor 1.0 }
set_placement_padding -global -left 0 -right 0
set new [add_diodes $gates [[ord::get_db] findMaster [lindex [split $::env(DIODE_CELL) "/"] 0]] [lindex [split $::env(DIODE_CELL) "/"] 1] "ANTENNA_last_"]
set moved [place_gently 500 100 $new]
foreach inst [$block getInsts] { if { [string match "ANTENNA_last_*" [$inst getName]] } { lappend moved $inst } }
set nets {}
foreach inst $moved { foreach pin [$inst getITerms] { set net [$pin getNet]; if { $net ne "NULL" && [lsearch {POWER GROUND} [$net getSigType]] < 0 && ![info exists seen($net)] } { set seen($net) 1; lappend nets $net } } }
restore_routes $nets $routes
mend_routes $nets $dir
write_all_guides $dir/after_grt.guide
write_views
