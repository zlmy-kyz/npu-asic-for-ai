# EZ130.PostGRTRepair: everything that changes the layout after global routing, in one process that routes the whole chip once.
# LibreLane's own steps (design repair, antenna repair, hold repair, each in a process of its own) route it from nothing five
# times more. Every time it is chance again which clock trunk nets get the straight way through the channel between two SRAM
# macros, 0.1 to 0.2 ns of clock arrival, so the hold repair works with a clock that the next step throws away.
# Here only nets whose cells or pins have changed are routed again. The commands and options are those of LibreLane's scripts.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
set_propagated_clock [all_clocks]
set_dont_touch_objects
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
set block [ord::get_db_block]

source $::env(EZ_PLUGIN_DIR)/diode_procs.tcl
# no empty sites kept beside the cells here: with the two sites of DPL_CELL_PADDING 4000 new cells push 24 000 others aside, without 9000
set_placement_padding -global -left 0 -right 0
if { $::env(EZ_REPAIR_ROUNDS_ONLY) } { place_gently $::env(PL_MAX_DISPLACEMENT_X) $::env(PL_MAX_DISPLACEMENT_Y) {} }

# without EZ_REPAIR_ROUNDS_ONLY: the same routing as the global routing step before, same layout, same seed
if { $::env(EZ_GRT_SEED) != 0 } { log_cmd set_global_routing_random -seed $::env(EZ_GRT_SEED) }
# with timing at hand the router re-times the chip in every iteration and favours the slowest nets; the channels then stay full
# (20 minutes and double spacing of the clock given up, against 40 seconds with nothing given up)
log_cmd grt::set_critical_nets_percentage 0
source $::env(SCRIPTS_DIR)/openroad/common/grt.tcl
file rename -force $::env(STEP_DIR)/after_grt.guide $::env(STEP_DIR)/first_grt.guide
estimate_parasitics -global_routing

proc say {text} { puts "\[INFO\] [clock format [clock seconds] -format %H:%M:%S] $text" }

# updates during the repair without rip-up, as in class QuickUpdate; overflow is removed in proc settle
proc quick_updates {} {
    log_cmd grt::set_allow_congestion 1
    log_cmd grt::set_congestion_iterations 0
}
# legal places, then the nets whose pins have moved are routed again; the clock tree stays where it is, new cells go around it.
# Not with LibreLane's dpl.tcl: OpenROAD's default legalizer (negotiation) moves cells that are legal already, up to 0.38 mm,
# and mirroring turns 85 000 more. For 4000 new cells 32 000 nets changed and 78 took a detour. The older legalizer (diamond
# search) moves only what overlaps, but it turns back every mirrored cell; those that stay in place get their orientation back.
# That is proc place_gently.
# whole: route the whole chip, for the first time with thousands of new cells: in the crowded channels tens of thousands of nets
# change, and with all the others standing still the changed ones have to go around them
proc settle {{diodes {}} {whole 0}} {
    say "placement"
    if { !$whole } { log_cmd global_route -start_incremental -allow_congestion }
    place_gently $::env(PL_MAX_DISPLACEMENT_X) $::env(PL_MAX_DISPLACEMENT_Y) $diodes
    say "routing"
    log_cmd global_route {*}[expr {$whole ? "" : "-end_incremental"}] -congestion_iterations $::env(GRT_OVERFLOW_ITERS) -verbose
    estimate_parasitics -global_routing
}
quick_updates
set design_args [list -verbose -max_wire_length $::env(GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH) -slew_margin $::env(GRT_DESIGN_REPAIR_MAX_SLEW_PCT) -cap_margin $::env(GRT_DESIGN_REPAIR_MAX_CAP_PCT)]
set setup_args [list -verbose -setup -setup_margin $::env(GRT_RESIZER_SETUP_SLACK_MARGIN) -max_buffer_percent $::env(GRT_RESIZER_SETUP_MAX_BUFFER_PCT)]
append_if_not_flag setup_args GRT_RESIZER_SETUP_BUFFERING -skip_buffering
append_if_not_flag setup_args GRT_RESIZER_SETUP_BUFFER_REMOVAL -skip_buffer_removal
append_if_not_flag setup_args GRT_RESIZER_SETUP_GATE_CLONING -skip_gate_cloning
set hold_args [list -verbose -hold -setup_margin $::env(GRT_RESIZER_SETUP_SLACK_MARGIN) -hold_margin $::env(GRT_RESIZER_HOLD_SLACK_MARGIN) -max_buffer_percent $::env(GRT_RESIZER_HOLD_MAX_BUFFER_PCT)]
append_if_flag hold_args GRT_RESIZER_ALLOW_SETUP_VIOS -allow_setup_violations
if { !$::env(EZ_REPAIR_ROUNDS_ONLY) } {
    say "design repair"
    log_cmd repair_design {*}$design_args
    say "setup repair"
    log_cmd repair_timing {*}$setup_args
    say "hold repair"
    log_cmd repair_timing {*}$hold_args
    write_db $::env(STEP_DIR)/after_hold.odb
    say "design repair, the new buffers"
    log_cmd repair_design {*}$design_args

    settle {} 1
    write_db $::env(STEP_DIR)/after_repair.odb
}

source $::env(EZ_PLUGIN_DIR)/sram_procs.tcl
# moving and rerouting can break a few nets again: look with the real routes, repair only if something is left
for {set round 1} {$round <= 5} {incr round} {
    set slews [sta::max_slew_violation_count]; set caps [sta::max_capacitance_violation_count]; set hold [worst_slack -min]
    say "after round $round: slew $slews, cap $caps, worst hold $hold, worst setup [worst_slack -max]"
    if { $slews == 0 && $caps == 0 && $hold >= $::env(GRT_RESIZER_HOLD_SLACK_MARGIN) - 0.04 } { break }
    quick_updates
    sram_input_buffers $::env(STEP_DIR)/slew_$round.rpt
    log_cmd repair_design {*}$design_args
    log_cmd repair_timing {*}$hold_args
    settle
}
unset_dont_touch_objects
write_guide $::env(STEP_DIR)/before_antennas.guide

say "antennas"
source $::env(EZ_PLUGIN_DIR)/few_diodes.tcl
write_guide $::env(STEP_DIR)/after_grt.guide
check_placement -verbose
estimate_parasitics -global_routing
say "done"
write_views
