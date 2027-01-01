# every net with two or more pins must have routed wires after detailed routing: usage F=<odb> openroad -exit net_wires.tcl
# Why: a router run can end with 0 violations and 0 disconnected pins while nets have no wires at all (ISSUES_npu_v0.md no. 132). LVS is the full check.
read_db $::env(F); set total 0; set none [list]
foreach net [[ord::get_db_block] getNets] {
    if { [$net isSpecial] || [lsearch {POWER GROUND} [$net getSigType]] >= 0 } { continue }
    if { [llength [$net getITerms]] + [llength [$net getBTerms]] < 2 } { continue }
    incr total
    if { [$net getWire] eq "NULL" } { lappend none [$net getName] }
}
puts "NETS $total WITHOUT_WIRES [llength $none] [lrange $none 0 9]"
exit [expr {$total < 1000 || [llength $none] > 0}]
