# EZ130.ShortenDetours: the antenna repair sends some nets a long way round when it puts jumpers in, and it does not say so. One
# was a clock net of the SRAM macros, 0.43 mm longer, which cost 0.14 ns of hold (ISSUES_npu_v0.md no. 139).
# Each net of up to 12 pins whose route is 250 um longer than the half perimeter of its pins is looked at; if there is a way that
# is at least 250 um shorter, it gets that one. All the other routes stay as they are. mend_routes.py uses only routing cells
# with a free track (the grid of the global router, capacity after the margin), so this cannot make an overflow.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb
set dir $::env(STEP_DIR)
source $::env(EZ_PLUGIN_DIR)/route_procs.tcl
set nets {}
foreach net [[ord::get_db_block] getNets] {
    if { [lsearch {POWER GROUND} [$net getSigType]] >= 0 || [$net getITermCount] > 12 || [$net getBTermCount] } { continue }
    set length 0
    foreach guide [$net getGuides] { set b [$guide getBox]; incr length [expr {max([$b xMax] - [$b xMin], [$b yMax] - [$b yMin]) - 6300}] }
    set b [$net getTermBBox]
    if { $length > [$b xMax] - [$b xMin] + [$b yMax] - [$b yMin] + 250000 } { lappend nets $net }
}
puts "\[INFO\] [llength $nets] nets looked at"
mend_routes $nets $dir 250
write_all_guides $dir/after_grt.guide
write_views
