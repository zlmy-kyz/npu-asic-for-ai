# ODB=<layout> RPT=<report> [SHIFT=<nm>]   openroad -exit -threads 4 check_drc.tcl
# The router's own rule check on the whole chip. It works in tiles of 7 x 7 gcells and loads the metal of a tile with a margin of
# 4.0 um. Metal that the router drew as two touching pieces with the seam just there is seen as a 0.045 um sliver ("Min Width").
# SHIFT moves the tiles; a real violation does not depend on them, so check_drc.py counts what two different tilings both report.
read_db $::env(ODB)
if {[info exists ::env(SHIFT)] && $::env(SHIFT) != 0} {
  set b [ord::get_db_block]; set g [$b getGCellGrid]; set x [$g getGridPatternX 0]; set y [$g getGridPatternY 0]; set d $::env(SHIFT)
  puts "gcells were $x / $y"; $g resetGrid
  $g addGridPatternX $d [lindex $x 1] [lindex $x 2]; $g addGridPatternY $d [lindex $y 1] [lindex $y 2]
  foreach n [$b getNets] { $n clearGuides }   ;# they fit the old tiles only and the check does not use them
  puts "gcells are [$g getGridPatternX 0] / [$g getGridPatternY 0]"
}
drt::check_drc -output_file $::env(RPT)
puts CHECK_DONE
