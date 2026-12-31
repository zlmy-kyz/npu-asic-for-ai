# One tie cell for up to EZ_TIE_SHARE neighbouring constant pins of a macro. Synthesis makes one
# per pin: about 200 cells in front of the pins of every SRAM, right in the routing channel.
# Only the pins of macros are touched; the constant values are checked before and after.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb
set block [ord::get_db_block]
proc constants {block} {
  set r {}
  foreach i [$block getInsts] { if {![[$i getMaster] isBlock]} { continue }
    foreach t [$i getITerms] { if {![$t isInputSignal]} { continue }
      set n [$t getNet]; if {$n eq "NULL"} { error "open macro input [$i getName]/[[$t getMTerm] getName]" }
      set d [$n getFirstOutput]; if {$d eq "NULL"} { continue }
      set m [[[$d getInst] getMaster] getName]
      if {$m in {TIEHI TIELO}} { lappend r "[$i getName] [[$t getMTerm] getName] $m" } } }
  return [lsort $r]
}
set before [constants $block]; set made 0; set old 0
foreach i [$block getInsts] { if {![[$i getMaster] isBlock]} { continue }
  foreach cell {TIEHI TIELO} {
    set pins {}
    foreach t [$i getITerms] { if {![$t isInputSignal]} { continue }
      set d [[$t getNet] getFirstOutput]; if {$d eq "NULL" || [[[$d getInst] getMaster] getName] ne $cell} { continue }
      set b [$t getBBox]; lappend pins [list $t [expr {[$b xMin] + [$b yMin]}] [$d getInst] [$t getNet]] }
    # pins are all on one edge, so x + y orders them along it
    set pins [lsort -integer -index 1 $pins]
    foreach p $pins { [lindex $p 0] disconnect }
    foreach p $pins { lassign $p t x c n
      set used 0; foreach q [$n getITerms] { if {[$q isInputSignal]} { set used 1 } }
      if {!$used && [$block findInst [$c getName]] ne "NULL"} { odb::dbInst_destroy $c; odb::dbNet_destroy $n; incr old } }
    for {set k 0} {$k < [llength $pins]} {incr k $::env(EZ_TIE_SHARE)} {
      set c [odb::dbInst_create $block [[ord::get_db] findMaster $cell] tie_shared_$made]
      set w [odb::dbNet_create $block tie_shared_net_$made]; incr made
      [$c findITerm Y] connect $w
      foreach p [lrange $pins $k [expr {$k + $::env(EZ_TIE_SHARE) - 1}]] { [lindex $p 0] connect $w } } } }
if {[constants $block] ne $before} { error "constant macro pins changed" }
puts "\[INFO] EZ130.ShareTies: [llength $before] constant macro pins, $old tie cells replaced by $made"
write_views
