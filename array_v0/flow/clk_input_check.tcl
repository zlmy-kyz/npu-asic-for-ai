# After CTS: where are the clk port and the clock-tree root buffer, and what is
# the slew on the clk input wire at max_ss (placement-based wire estimate,
# calibrated met3/met4 RC from the spec v0.4 table, max corner).
# env: ODB_IN, SDC_IN
read_db $::env(ODB_IN)
read_liberty /foss/pdks/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__ss_100C_1v60.lib.gz
read_sdc $::env(SDC_IN)
set_wire_rc -clock -resistance 0.000157 -capacitance 0.0001915
set_wire_rc -signal -resistance 0.000893 -capacitance 0.000189
estimate_parasitics -placement
set dbu [[ord::get_db_tech] getDbUnitsPerMicron]
set bt [[[ord::get_db] getChip] getBlock]
foreach bt_t [$bt getBTerms] { if {[$bt_t getName] == "clk"} { set bb [$bt_t getBBox]; puts "CLKPIN [expr [$bb xCenter]/double($dbu)] [expr [$bb yCenter]/double($dbu)]" } }
set n [$bt findNet clk]
foreach it [$n getITerms] {
  set inst [$it getInst]
  set loc [$inst getLocation]
  puts "CLKLOAD [$inst getName] [[$inst getMaster] getName] [expr [lindex $loc 0]/double($dbu)] [expr [lindex $loc 1]/double($dbu)]"
}
foreach p [get_pins -of_objects [get_nets clk]] { puts "SLEW [get_full_name $p] [get_property $p slew_max]" }
puts "PORTSLEW [get_property [get_ports clk] slew_max]"
exit
