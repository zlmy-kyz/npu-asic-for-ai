# EZ130.ShortenDetours: a net that takes a detour after the last repair (route longer than 2 x the half perimeter of its pins +
# 600 um, the same measure as scripts/route_detours.py) gets a new route by itself.
# EZ130.ShortenNets: the same for the nets named in EZ_SHORTEN_NETS, and for no others; before that, an antenna diode of these nets
# that is more than 40 um away from every other pin is put back beside the nearest one. A diode is placed beside its pin, but a
# later placement can push it away, and the net goes with it: a clock net of the SRAM macros was 0.4 mm longer (ISSUES_npu_v0.md no. 139).
# All the other routes stay as they are. mend_routes.py uses only routing cells with a free track, so this makes no overflow.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb
set block [ord::get_db_block]; set dir $::env(STEP_DIR); set nets {}
source $::env(EZ_PLUGIN_DIR)/route_procs.tcl
foreach net [$block getNets] {
    if { [lsearch {POWER GROUND} [$net getSigType]] >= 0 } { continue }
    set length 0
    foreach guide [$net getGuides] { set b [$guide getBox]; incr length [expr {max([$b xMax] - [$b xMin], [$b yMax] - [$b yMin]) - 6300}] }
    set b [$net getTermBBox]; set half [expr {[$b xMax] - [$b xMin] + [$b yMax] - [$b yMin]}]
    if { $::env(EZ_SHORTEN_NETS) ne "" } {
        if { [lsearch -exact $::env(EZ_SHORTEN_NETS) [$net getName]] >= 0 } { lappend nets $net
        } elseif { [$net getITermCount] <= 12 && $length > $half + 250000 } { puts "\[INFO\] not changed, longer than the half perimeter + 250 um: [$net getName] [$net getSigType] $length $half" }
    } elseif { [$net getSigType] ne "CLOCK" && $length > 2 * $half + 600000 } { lappend nets $net }
}
foreach net $nets { if { [$net getBTermCount] } { puts "\[ERROR\] [$net getName] has a port, not handled"; exit 1 } }
if { $::env(EZ_SHORTEN_NETS) ne "" && [llength $nets] != [llength $::env(EZ_SHORTEN_NETS)] } { puts "\[ERROR\] not all nets found"; exit 1 }
if { $::env(EZ_SHORTEN_NETS) ne "" } {
    source $::env(EZ_PLUGIN_DIR)/diode_procs.tcl
    set diode_name [lindex [split $::env(DIODE_CELL) "/"] 0]; set diodes {}
    foreach net $nets {
        foreach pin [$net getITerms] {
            if { [[[$pin getInst] getMaster] getName] ne $diode_name } { continue }
            set d [$pin getBBox]; set best 1e9
            foreach other [$net getITerms] {
                if { [[[$other getInst] getMaster] getName] eq $diode_name || [$other isOutputSignal] } { continue }
                set b [$other getBBox]; set far [expr {abs([$b xMin] - [$d xMin]) + abs([$b yMin] - [$d yMin])}]
                if { $far < $best } { set best $far; set to [list [$b xMin] [$b yMin]] }
            }
            puts "\[INFO\] diode [[$pin getInst] getName] of [$net getName] is [expr {$best / 1000.0}] um away"
            if { $best > 40000 } { [$pin getInst] setLocation {*}$to; lappend diodes [$pin getInst] }
        }
    }
    set_placement_padding -global -left 0 -right 0
    set moved [concat [place_gently 500 100 $diodes] $diodes]; set others {}
    foreach inst $moved { foreach pin [$inst getITerms] { set net [$pin getNet]; if { $net ne "NULL" && [lsearch {POWER GROUND} [$net getSigType]] < 0 && [lsearch $nets $net] < 0 && ![info exists seen($net)] } { set seen($net) 1; lappend others $net } } }
    mend_routes $others $dir
    file rename -force $dir/nets.txt $dir/moved_nets.txt; file rename -force $dir/guides.txt $dir/moved_guides.txt
}
set changed [mend_routes $nets $dir 1]
if { [llength $changed] != [llength $nets] } { puts "\[ERROR\] no shorter route for some nets"; exit 1 }
write_all_guides $dir/after_grt.guide
write_views
