# EZ130.SplitClock: a trunk buffer of the clock tree that feeds several places gets one copy of itself per place.
# Why: CTS hangs up to 16 buffers in four places, or three SRAM macros 0.5 to 0.8 mm apart, on one buffer. The router
# connects them as one chain, and between the macros, where it is crowded, it makes the chain longer still. CTS and the
# estimate before routing do not see this. Measured: one SRAM clock 1.66 mm of wire instead of 0.46 mm; the flip-flops left
# of the macros 0.3 ns later than estimated, the others 0.1 ns.
# What: the sinks of each trunk net are grouped by place; every group after the first gets a copy of the driver, the same cell
# at the same place on the same input net. Done to all nets of the chosen levels (EZ_CLOCK_SPLIT_NETS), so no level is added
# anywhere and no branch, macro or flip-flop is made early or late on purpose. Splitting every level was tried: it makes the
# flip-flops 0.35 ns earlier but not the macros, and the last levels, which are short, lose the balance CTS gave them.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
set_propagated_clock [all_clocks]
set block [ord::get_db_block]; set D [expr {int($::env(EZ_CLOCK_SPLIT_DISTANCE) * [[ord::get_db_tech] getDbUnitsPerMicron])}]
proc name {t} { return "[[$t getInst] getName]/[[$t getMTerm] getName]" }
proc where {t} { lassign [$t getAvgXY] ok x y; return [list $x $y] }
# first place, then every sink joins the first group whose first member is nearer than D (sum of x and y)
proc groups {sinks D} {
  set G {}
  foreach t $sinks { lassign [where $t] x y; set hit -1
    for {set g 0} {$g < [llength $G]} {incr g} { lassign [where [lindex $G $g 0]] u v; if { abs($x - $u) + abs($y - $v) <= $D } { set hit $g; break } }
    if { $hit < 0 } { lappend G [list $t] } else { lset G $hit [concat [lindex $G $hit] [list $t]] } }
  return $G
}
proc trunk_nets {} {
  set r {}
  foreach n [$::block getNets] { if { [$n getSigType] ne "CLOCK" || ![regexp $::env(EZ_CLOCK_SPLIT_NETS) [$n getName]] } continue
    set d ""; set s {}; set ff 0
    foreach t [$n getITerms] { if { [$t isOutputSignal] } { set d $t } else { lappend s $t; if { [[$t getMTerm] getName] eq "CK" } { set ff 1 } } }
    if { $d ne "" && !$ff && [llength $s] > 1 } { lappend r [list $n $d $s] } }
  return $r
}
set made 0; set split 0; set before {}
foreach n [$block getNets] { if { [$n getSigType] eq "CLOCK" } { foreach t [$n getITerms] { if { ![$t isOutputSignal] && [[$t getMTerm] getName] in {CK A_CLK} } { lappend before [name $t] } } } }
foreach q [trunk_nets] {
  lassign $q n d sinks; set G [groups $sinks $D]; if { [llength $G] < 2 } continue
  set b [$d getInst]; set in [$b findITerm A]; set rule [$n getNonDefaultRule]; lassign [$b getLocation] x y; set k 0; incr split
  foreach g [lrange $G 1 end] {
    incr k; set i [odb::dbInst_create $block [$b getMaster] "[$b getName]_m$k"]; set o [odb::dbNet_create $block "[$n getName]_m$k"]
    $i setOrient [$b getOrient]; $i setLocation $x $y; $i setPlacementStatus PLACED; $i setSourceType [$b getSourceType]
    foreach p [$b getITerms] { if { [$p getSigType] in {POWER GROUND} && [$p getNet] ne "NULL" } { [$i findITerm [[$p getMTerm] getName]] connect [$p getNet] } }
    $o setSigType CLOCK; if { $rule ne "NULL" } { $o setNonDefaultRule $rule }
    [$i findITerm A] connect [$in getNet]; [$i findITerm Y] connect $o; foreach t $g { $t disconnect; $t connect $o }; incr made
  }
}
source $::env(SCRIPTS_DIR)/openroad/common/dpl.tcl
# judged on the result: every clock pin still there and driven, every copy powered, every macro alone on its buffer
set after {}; set bad {}
foreach n [$block getNets] { if { [$n getSigType] ne "CLOCK" } continue
  set d 0; foreach t [$n getITerms] { if { [$t isOutputSignal] } { incr d } elseif { [[$t getMTerm] getName] in {CK A_CLK} } { lappend after [name $t] } }
  if { $d + [llength [$n getBTerms]] != 1 } { lappend bad "[$n getName] has $d drivers" } }
if { [lsort $before] ne [lsort $after] } { lappend bad "clock pins: [llength $before] before, [llength $after] after" }
foreach i [$block getInsts] {
  if { [regexp {_m\d+$} [$i getName]] && [string match "clk*" [$i getName]] } { set w 0; foreach p [$i getITerms] { if { [$p getSigType] in {POWER GROUND} && [$p getNet] ne "NULL" } { incr w } }; if { $w < 2 } { lappend bad "[$i getName] has $w supply pins" } }
  if { [string match "RM_*" [[$i getMaster] getName]] } { set n [[$i findITerm A_CLK] getNet]; puts "\[INFO\] [$i getName] clock net [$n getName], [expr {[llength [$n getITerms]] - 1}] load"; if { [llength [$n getITerms]] != 2 } { lappend bad "[$i getName] is not alone on its clock buffer" } }
}
foreach q [trunk_nets] { if { [llength [groups [lindex $q 2] [expr {2 * $D}]]] > 1 } { lappend bad "[[lindex $q 0] getName] still feeds more than one place" } }
if { [llength $bad] } { puts "\[ERROR\] [join [lrange $bad 0 5] {; }]"; exit 1 }
puts "\[INFO\] $split trunk nets split, $made clock buffers copied, [llength $after] clock pins as before"
write_views
