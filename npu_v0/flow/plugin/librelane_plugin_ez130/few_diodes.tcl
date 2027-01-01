# The antenna part of post_grt_repair.tcl: jumpers first, then diodes where jumpers do not help.
# Why not LibreLane's call, repair_antennas with its diodes: after every iteration it runs OpenROAD's default legalizer over the
# whole chip. For a few hundred diodes that changed 56 000 nets, and the routes of the chip with them.
# The limit is stricter than the rule by GRT_ANTENNA_REPAIR_MARGIN + 15 %: global routing knows the length of a wire to one
# routing cell only, and a gate that fails after detailed routing costs routing the whole chip again. It is applied as in
# antenna_margin.tcl: the metal counts for 1 / (1 - margin) while this part runs, and the technology is put back before
# anything is written.
set ant_margin [expr {$::env(GRT_ANTENNA_REPAIR_MARGIN) + 15}]
set diode_name [lindex [split $::env(DIODE_CELL) "/"] 0]; set diode_pin [lindex [split $::env(DIODE_CELL) "/"] 1]
set diode [[ord::get_db] findMaster $diode_name]
set ant_rules {}
foreach layer [[ord::get_db_tech] getLayers] {
    if { [$layer getType] ne "ROUTING" || ![$layer hasDefaultAntennaRule] } { continue }
    set rule [$layer getDefaultAntennaRule]
    if { [$rule getCAR] != 200.0 || [$rule hasAreaFactor] } { error "[$layer getName]: antenna rule is not the expected one" }
    lappend ant_rules $rule; $rule setAreaFactor [expr {1 / (1 - $ant_margin / 100.0)}]
}
if { [llength $ant_rules] != 7 } { error "antenna rule on [llength $ant_rules] layers, expected 7" }

set diode_count 0
for {set i 1} {$i <= $::env(GRT_ANTENNA_REPAIR_ITERS) + 1} {incr i} {
    log_cmd repair_antennas $diode_name -iterations 1 -jumper_only
    set gates [antenna_gates $::env(STEP_DIR)/antennas_$i.rpt]
    say "antennas, round $i: [llength $gates] gates left after jumpers, $diode_count diodes tried so far"
    if { ![llength $gates] || $i > $::env(GRT_ANTENNA_REPAIR_ITERS) } { break }
    set new [add_diodes $gates $diode $diode_pin "ANTENNA_ez_${i}_"]; incr diode_count [llength $new]
    settle $new
}
foreach rule $ant_rules { $rule setAreaFactor 1.0 }
