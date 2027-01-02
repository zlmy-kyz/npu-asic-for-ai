# Used by few_diodes.tcl (before detailed routing) and antenna_margin.tcl (after it).
# {net pin} of every gate above the limit, from the report of check_antennas
proc antenna_gates {file} {
    log_cmd check_antennas -report_file $file
    set f [open $file]; set net ""; set pin ""; array set bad {}
    while { [gets $f l] >= 0 } {
        if { [regexp {^\s*net\s*[-:]?\s*(\S+)} $l -> net] } { set pin ""; continue }
        if { [regexp {^\s*[Pp]in:\s*(\S+)} $l -> pin] } { continue }
        if { [string match "*VIOL*" $l] && $pin ne "" } { set bad([list $net $pin]) 1 }
    }
    close $f; return [array names bad]
}
# one diode on top of every gate in the list; returns the new cells. They still need a legal place.
proc add_diodes {gates master pin_name prefix} {
    set block [ord::get_db_block]; set new {}
    # names in the report and in the database differ in their backslashes
    foreach x [$block getInsts] { set by_name([string map {\\ {}} [$x getName]]) $x }
    foreach g $gates {
        set pin [string map {\\ {}} [lindex $g 1]]; set p [string last / $pin]
        set inst $by_name([string range $pin 0 [expr {$p - 1}]]); set n [[$inst findITerm [string range $pin [expr {$p + 1}] end]] getNet]
        set d [odb::dbInst_create $block $master "$prefix[llength $new]"]
        $d setOrient [$inst getOrient]; $d setLocation {*}[$inst getLocation]; $d setPlacementStatus PLACED; $d setSourceType TIMING
        [$d findITerm $pin_name] connect $n; lappend new $d
    }
    global_connect
    return $new
}
# legal places with few changes: only cells that overlap move, the clock tree stays. Diodes that land more than 40 um away are
# taken out again. Returns the cells that have moved.
# A cell that the placer only mirrored sideways is turned back. One that it turned over is left alone: that is a new cell, which comes
# in as R0 whatever its row is. Turning those back too left 509 buffers upside down in full run 1 (ISSUES_npu_v0.md no. 148).
proc up {orient} { return [expr {$orient in {R0 MY}}] }
proc place_gently {max_x max_y diodes} {
    set held {}; set before {}; set want {}; set moved {}; set back 0; set far 0
    foreach i [[ord::get_db_block] getInsts] { if { [string match "clkbuf_*" [$i getName]] && [$i getPlacementStatus] eq "PLACED" } { $i setPlacementStatus FIRM; lappend held $i } }
    foreach i [[ord::get_db_block] getInsts] { if { ![$i isFixed] } { lappend before $i [$i getLocation] [$i getOrient] } }
    foreach d $diodes { lappend want $d [$d getLocation] }
    log_cmd detailed_placement -max_displacement [list $max_x $max_y] -use_diamond_legalizer
    foreach {d l} $want { lassign $l x y; lassign [$d getLocation] a b; if { abs($a - $x) + abs($b - $y) > 40000 } { odb::dbInst_destroy $d; set gone($d) 1; incr far } }
    foreach {i l o} $before { if { [info exists gone($i)] } { continue }; if { [$i getLocation] ne $l } { lappend moved $i } elseif { [$i getOrient] ne $o && [up $o] == [up [$i getOrient]] } { $i setOrient $o; $i setLocation {*}$l; incr back } }
    foreach i $held { $i setPlacementStatus PLACED }
    check_placement -verbose
    puts "\[INFO\] [llength $moved] cells moved, $back turned back, [llength $held] clock buffers held, $far of [llength $diodes] diodes taken out again"
    return $moved
}
