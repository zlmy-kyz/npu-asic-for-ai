# Magic DRC of the SRAM macro alone, same settings as LibreLane's magic/drc.tcl. env: GDS TOP OUT
crashbackups disable
locking disable
units internal
gds noduplicates true
gds readonly true
gds maskhints true
gds read $::env(GDS)
set oscale [cif scale out]
load $::env(TOP)
select top cell
drc euclidean on
drc style drc(full)
drc check
set r [drc listall why]
set f [open $::env(OUT) w]; set n 0
puts $f "$::env(TOP)"
foreach {t l} $r { puts $f "----------------------------------------\n$t\n----------------------------------------"; foreach c $l { incr n; puts $f [format " %.3fum %.3fum %.3fum %.3fum" {*}[lmap x $c {expr {$oscale * $x}}]] } }
close $f
puts "MACRO_DRC_DONE $n"
quit -noprompt
