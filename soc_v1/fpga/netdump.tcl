# netdump.tcl DCP OUT : the netlist of a checkpoint as plain text, for netcmp.py
#   C cell type INIT      N driver load load ...      I cell with an inverted pin      A cell attribute value
open_checkpoint [lindex $argv 0]
set f [open [lindex $argv 1] w]
set cs [get_cells -hier -filter {IS_PRIMITIVE == 1 && PRIMITIVE_LEVEL != MACRO}]
foreach c [get_property NAME $cs] r [get_property REF_NAME $cs] i [get_property INIT $cs] { puts $f "C\t$c\t$r\t$i" }
foreach n [get_nets -hier -top_net_of_hierarchical_group] {
  set ps [get_pins -quiet -leaf -of_objects $n]; if {[llength $ps] < 2} { set ps [get_pins -quiet -leaf -of_objects [get_nets -quiet -segments $n]] }
  if {![llength $ps]} { continue }
  set o {}; set l {}; foreach p [get_property NAME $ps] d [get_property DIRECTION $ps] { if {$d eq "OUT"} { lappend o $p } elseif {$d eq "IN"} { lappend l $p } }
  if {[llength $l]} { puts $f "N\t[expr {[llength $o] ? [lindex $o 0] : "PORT:$n"}]\t[join $l \t]" }
}
foreach c [get_cells -hier -filter {REF_NAME =~ FD* && (IS_C_INVERTED == 1 || IS_D_INVERTED == 1 || IS_R_INVERTED == 1 || IS_S_INVERTED == 1 || IS_CLR_INVERTED == 1 || IS_PRE_INVERTED == 1)}] { puts $f "I\t$c" }
foreach c [get_cells -hier -filter {REF_NAME == DSP48E1}] { foreach a {AREG BREG CREG DREG ADREG MREG PREG} { puts $f "A\t$c\t$a\t[get_property $a $c]" } }
close $f; puts "DUMP done"
