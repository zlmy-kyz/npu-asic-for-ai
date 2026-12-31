foreach {t f} [list A runs/trial_a_p3/04-openroad-repairantennas-1/1-openroad-diodeinsertion/npu_top.odb C runs/trial_c_p3/01-openroad-globalrouting/npu_top.odb] {
  set db [ord::get_db]; if {[$db getChip] ne "NULL"} { odb::dbChip_destroy [$db getChip] }
  read_db $f
  set nh 0; set ns 0; set ar 0.0
  foreach i [[ord::get_db_block] getInsts] {
    if {![string match "*hold*" [$i getName]]} continue
    incr nh; set cur $i; set hit 0
    for {set d 0} {$d < 30} {incr d} {
      set o ""; foreach it [$cur getITerms] { if {[$it isOutputSignal]} { set o [$it getNet] } }
      if {$o eq "" || $o eq "NULL"} break
      set nxt ""
      foreach it [$o getITerms] { if {[$it isOutputSignal]} continue; set x [$it getInst]; if {[string match "RM_IHP*" [[$x getMaster] getName]]} { set hit 1; break }; if {[string match "BUF*" [[$x getMaster] getName]]} { set nxt $x } }
      if {$hit || $nxt eq ""} break
      set cur $nxt
    }
    if {$hit} { incr ns; set ar [expr {$ar + [[$i getMaster] getWidth]*1.0*[[$i getMaster] getHeight]/1e6}] }
  }
  puts "HOLD $t all $nh to_sram $ns area_um2 $ar"
}
