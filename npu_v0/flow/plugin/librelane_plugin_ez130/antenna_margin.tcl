# EZ130.AntennaMargin: antenna repair after detailed routing, against a limit that
# is EZ_ANTENNA_LIMIT_MARGIN percent stricter than the technology LEF.
# Why: check_antennas adds up the routed wires only. The KLayout deck (sign-off) also
# counts the Metal1 inside the cell's own input pin, so a net at 199.5 of 200 passes
# here and fails there (ISSUES_array_v1.md no. 27). The stricter limit exists only in
# this process: it is put back before the database is written, and the PDK is not touched.
# How: the metal area is multiplied by 1 / (1 - margin) (the LEF's ANTENNAAREAFACTOR, not
# used by this technology), which is the same as a lower limit. The checker reads its rules
# once, at the first check, so the factor has to be set before that; the check at the LEF
# limit is therefore left to the flow's next step (OpenROAD.CheckAntennas, a new process).
# The repair puts a diode on every gate above the limit. Not with OpenROAD's repair_antennas: it runs the default legalizer over
# the whole chip, which moves thousands of cells and changes the routes of their nets (see post_grt_repair.tcl).
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb
source $::env(SCRIPTS_DIR)/openroad/common/set_routing_layers.tcl
source $::env(SCRIPTS_DIR)/openroad/common/set_layer_adjustments.tcl
set_macro_extension $::env(GRT_MACRO_EXTENSION)
source $::env(SCRIPTS_DIR)/openroad/common/dpl_cell_pad.tcl
source $::env(EZ_PLUGIN_DIR)/diode_procs.tcl

set rules [list]
foreach layer [[ord::get_db_tech] getLayers] {
    if { [$layer getType] ne "ROUTING" || ![$layer hasDefaultAntennaRule] } { continue }
    set rule [$layer getDefaultAntennaRule]
    if { [$rule getCAR] != 200.0 || ([$rule hasAreaFactor] && [$rule getAreaFactor] != 1.0) } { puts "\[ERROR\] [$layer getName]: antenna rule is not the expected one"; exit 1 }
    lappend rules $rule
}
if { [llength $rules] != 7 } { puts "\[ERROR\] antenna rule on [llength $rules] layers, expected 7"; exit 1 }
set keep [expr {1 - $::env(EZ_ANTENNA_LIMIT_MARGIN) / 100.0}]
set strict [expr {200.0 * $keep}]
foreach rule $rules { $rule setAreaFactor [expr {1 / $keep}] }
puts "\[INFO\] metal area x [expr {1 / $keep}]: a cumulative limit of $strict instead of 200"
lassign [split $::env(DIODE_CELL) "/"] diode_name diode_pin
set diode [[ord::get_db] findMaster $diode_name]
for {set i 1} {1} {incr i} {
    set gates [antenna_gates $::env(STEP_DIR)/antennas_$i.rpt]; set left [llength $gates]
    if { !$left || $i > $::env(EZ_ANTENNA_REPAIR_ITERS) } { break }
    puts "\[INFO\] Running antenna repair iteration $i: $left gates above $strict"
    log_cmd global_route -start_incremental -allow_congestion
    set new [add_diodes $gates $diode $diode_pin "ANTENNA_drt_${i}_"]
    place_gently $::env(PL_MAX_DISPLACEMENT_X) $::env(PL_MAX_DISPLACEMENT_Y) $new
    log_cmd global_route -end_incremental -allow_congestion -verbose
    # this routes the whole chip again, whatever has changed: tried with the guides of the other nets taken out, and two thirds of
    # the nets came back without wires, which neither the router nor the check for disconnected pins reported
    file mkdir $::env(STEP_DIR)/drt-run-$i
    log_cmd detailed_route -droute_end_iter $::env(DRT_OPT_ITERS) -or_seed 42 -verbose 1 -output_drc $::env(STEP_DIR)/drt-run-$i/$::env(DESIGN_NAME).drc
    file copy -force $::env(STEP_DIR)/drt-run-$i/$::env(DESIGN_NAME).drc $::env(STEP_DIR)/$::env(DESIGN_NAME).drc
}
puts "\[INFO\] nets above $strict at the end: $left"
foreach rule $rules { $rule setAreaFactor 1.0 }
write_views
