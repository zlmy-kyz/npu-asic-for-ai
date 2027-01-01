# EZ130.ClockRoot: one clock buffer next to the clock port, in front of everything CTS has built.
# Why: the port is driven by BUFX4 (sign-off constraint) and CTS leaves the whole wire to the root of the tree on it
# (about 1.3 mm, 0.3 pF, 0.95 ns transition; limit 0.60). Cutting long wires everywhere (CTS_CLK_MAX_WIRE_LENGTH) puts
# buffers into single branches after CTS has balanced them; this buffer is common to all branches, so the balance stays.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
set_propagated_clock [all_clocks]
estimate_parasitics -placement
set block [ord::get_db_block]; set u [[ord::get_db_tech] getDbUnitsPerMicron]
set port [$block findBTerm $::env(CLOCK_PORT)]; set net [$port getNet]; set r [$port getBBox]; set c [$block getCoreArea]
proc clamp {v lo hi} { expr {min(max($v, $lo), $hi)} }
set d [expr {$::env(EZ_CLOCK_ROOT_DISTANCE) * $u}]
set x [clamp [expr {([$r xMin] + [$r xMax]) / 2}] [expr {[$c xMin] + $d}] [expr {[$c xMax] - $d}]]
set y [clamp [expr {([$r yMin] + [$r yMax]) / 2}] [expr {[$c yMin] + $d}] [expr {[$c yMax] - $d}]]
set loads [llength [$net getITerms]]; set rule [$net getNonDefaultRule]
if { $loads > 10 } { puts "\[ERROR\] $loads loads on the clock port: this step belongs after CTS"; exit 1 }
set pins {}; foreach t [$net getITerms] { lappend pins [get_pins "[[$t getInst] getName]/[[$t getMTerm] getName]"] }
insert_buffer -net [$net getName] -load_pins $pins -buffer_cell $::env(EZ_CLOCK_ROOT_BUFFER) -location [list [expr {$x / double($u)}] [expr {$y / double($u)}]] -buffer_name clkbuf_port -net_name clknet_port
# the port must now drive this buffer alone, and the buffer everything the port drove before
set new [$port getNet]; set t [$new getITerms]
if { [$new getName] ne $::env(CLOCK_PORT) } { puts "\[ERROR\] the net of the clock port is now [$new getName]"; exit 1 }
if { [llength $t] != 1 } { puts "\[ERROR\] the clock port still has [llength $t] loads"; exit 1 }
set buf [[lindex $t 0] getInst]; set out [[$buf findITerm Y] getNet]
if { [llength [$out getITerms]] != $loads + 1 } { puts "\[ERROR\] the new buffer drives [expr {[llength [$out getITerms]] - 1}] pins, expected $loads"; exit 1 }
$out setSigType CLOCK
if { $rule ne "NULL" } { $out setNonDefaultRule $rule }
puts "\[INFO\] [$buf getName] ([[$buf getMaster] getName]) at [$buf getLocation] drives $loads pins, routing rule [expr {$rule eq "NULL" ? "default" : [$rule getName]}]"
source $::env(SCRIPTS_DIR)/openroad/common/dpl.tcl
puts "\[INFO\] after legalization: [$buf getLocation]"
write_views
