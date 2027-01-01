# Used by post_grt_repair.tcl and sram_buffers.tcl
# repair_design leaves some input pins of the SRAM macros above their limit (0.60, 0.48 and 0.38 ns in the three conditions; the
# driver is weak or 1 mm away): each of those gets a buffer of its own, as near to the pin as there is room. With above, so do
# the pins whose slowest transition is above that many ns.
proc sram_input_buffers {file {above 1000}} {
    report_check_types -max_slew -violators -max_count 1000000 > $file
    foreach p [get_pins *u_macro/*] { set pin([string map {\\ {}} [get_full_name $p]]) $p }
    foreach i [$::block getInsts] { if { [[$i getMaster] isBlock] } { foreach t [$i getITerms] { set iterm([string map {\\ {}} "[$i getName]/[[$t getMTerm] getName]"]) $t } } }
    # the list first: an insertion marks nets as changed, and the next question about timing would make the router route them again
    set todo {}; set f [open $file]
    while { [gets $f l] >= 0 } {
        set name [string map {\\ {}} [lindex [split [string trim $l] " "] 0]]
        if { [string match "*VIOL*" $l] && [info exists iterm($name)] && ![string match "*CLK*" $name] && ![info exists done($name)] } { set done($name) 1; lappend todo $name }
    }
    close $f
    if { $above < 1000 } { foreach name [array names pin] {
        if { ![info exists done($name)] && ![string match "*CLK*" $name] && [get_property $pin($name) direction] eq "input" && [get_property $pin($name) slew_max] > $above } { lappend todo $name }
    } }
    foreach name $todo {
        set b [$iterm($name) getBBox]
        insert_buffer -buffer_cell BUFX8 -buffer_name sram_in -net_name sram_in -load_pins $pin($name) -location [list [ord::dbu_to_microns [$b xMin]] [ord::dbu_to_microns [$b yMin]]]
    }
    say "[llength $todo] buffers at SRAM inputs"
}
