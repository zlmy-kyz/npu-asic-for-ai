# Used by sram_buffers.tcl and shorten_detours.tcl: routes for a few nets, without the global router.
# usage and capacity per routing cell, as the global router left them in the database
proc write_grid {file} {
    set grid [[ord::get_db_block] getGCellGrid]; set tech [ord::get_db_tech]; set nx [llength [$grid getGridX]]; set ny [llength [$grid getGridY]]
    foreach v [concat [$grid getGridX] [$grid getGridY]] { if { $v % 6300 } { puts "\[ERROR\] routing cells are not 6.3 um"; exit 1 } }
    set f [open $file w]
    foreach name {Metal2 Metal3 Metal4 Metal5 TopMetal1} {
        set layer [$tech findLayer $name]
        for {set y 0} {$y < $ny} {incr y} {
            set row "$name $y"
            for {set x 0} {$x < $nx} {incr x} { append row " [$grid getUsage $layer $x $y] [$grid getCapacity $layer $x $y]" }
            puts $f $row
        }
    }
    close $f
}
# one line per net with the pins (driver first), then its guides
proc write_nets {nets file} {
    set f [open $file w]
    foreach net $nets {
        set row "[expr {[$net getSigType] eq "CLOCK" ? "K" : "N"}] [$net getName]"; set first [$net getFirstOutput]
        foreach pin [concat [list $first] [$net getITerms]] {
            if { $pin eq "NULL" } { continue }
            set b [$pin getBBox]; set layer "Metal1"
            if { [[[$pin getInst] getMaster] isBlock] } { set layer [[lindex [[lindex [[$pin getMTerm] getMPins] 0] getGeometry] 0] getTechLayer]; set layer [$layer getName] }
            append row " $layer [$b xMin] [$b yMin] [$b xMax] [$b yMax]"
        }
        puts $f $row
        foreach guide [$net getGuides] { set b [$guide getBox]; puts $f "G [[$guide getLayer] getName] [[$guide getViaLayer] getName] [$b xMin] [$b yMin] [$b xMax] [$b yMax]" }
    }
    close $f
}
# keeps the routes the nets have and adds what is missing to reach every pin; a net without a route gets a whole one
# shorter > 0: instead, a new route for each net that can have one at least that many um shorter; returns these nets
proc mend_routes {nets dir {shorter {}}} {
    set tech [ord::get_db_tech]
    write_grid $dir/grid.txt; write_all_guides $dir/now.guide; write_nets $nets $dir/nets.txt
    exec python3 $::env(EZ_PLUGIN_DIR)/mend_routes.py $dir/grid.txt $dir/nets.txt $dir/guides.txt $::env(EZ_ROUTE_BASE)/after_grt.guide $dir/now.guide {*}$shorter >@ stdout
    file delete $dir/grid.txt $dir/now.guide
    foreach net $nets { set by_name([$net getName]) $net }
    set changed [list]
    foreach line [split [string trim [read [open $dir/guides.txt]]] "\n"] {
        if { $line eq "" } { continue }
        lassign [split $line " "] name layer via x0 y0 x1 y1  ;# split: bus names have backslashes
        if { ![info exists first($name)] } { set first($name) 1; lappend changed $by_name($name); if { $shorter ne "" } { $by_name($name) clearGuides } }
        odb::dbGuide_create $by_name($name) [$tech findLayer $layer] [$tech findLayer $via] [odb::new_Rect $x0 $y0 $x1 $y1] 0
    }
    return $changed
}
# in the format of the router's own guide file
proc write_all_guides {file} {
    set f [open $file w]
    foreach net [[ord::get_db_block] getNets] {
        set guides [$net getGuides]; if { ![llength $guides] } { continue }
        puts $f "[$net getName]\n("
        foreach guide $guides { set b [$guide getBox]; puts $f "[$b xMin] [$b yMin] [$b xMax] [$b yMax] [[$guide getLayer] getName]" }
        puts $f ")"
    }
    close $f
}
# the routes of all nets, as a list: net {layer via x0 y0 x1 y1 ...}
proc save_routes {} {
    set routes [list]
    foreach net [[ord::get_db_block] getNets] {
        set r [list]
        foreach guide [$net getGuides] { set b [$guide getBox]; lappend r [[$guide getLayer] getName] [[$guide getViaLayer] getName] [$b xMin] [$b yMin] [$b xMax] [$b yMax] }
        lappend routes $net $r
    }
    return $routes
}
# nets that were not there get no route
proc restore_routes {nets routes} {
    set tech [ord::get_db_tech]; array set old $routes
    foreach net $nets {
        $net clearGuides
        if { ![info exists old($net)] } { continue }
        foreach {layer via x0 y0 x1 y1} $old($net) { odb::dbGuide_create $net [$tech findLayer $layer] [$tech findLayer $via] [odb::new_Rect $x0 $y0 $x1 $y1] 0 }
    }
}
