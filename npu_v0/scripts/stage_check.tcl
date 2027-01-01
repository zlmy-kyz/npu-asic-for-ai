# One condition of scripts/stage_check.py. Variables: C LIB MLIB ODB SDC LAYERS VIAS KCAP WIRES(placement|global_routing) OUT CLASSES NAMES EXTRA
define_corners $C
read_liberty -corner $C $LIB
read_liberty -corner $C $MLIB
read_db $ODB
read_sdc $SDC
set_propagated_clock [all_clocks]
foreach {l r c} $LAYERS { set_layer_rc -corner $C -layer $l -resistance $r -capacitance [expr {$c * $KCAP}] }
foreach {v r} $VIAS { set_layer_rc -corner $C -via $v -resistance $r }
set_wire_rc -corner $C -signal -layers "Metal2 Metal3 Metal4 Metal5"
set_wire_rc -corner $C -clock -layers "Metal2 Metal3 Metal4 Metal5"
if {$WIRES eq "global_routing" && ![grt::have_routes]} { puts "NO ROUTES"; exit 1 }
estimate_parasitics -$WIRES
if {$EXTRA ne ""} { source $EXTRA }
puts "VAL setup [worst_slack -max]"
puts "VAL hold [worst_slack -min]"
puts "VAL cap [sta::max_capacitance_violation_count]"
report_check_types -max_slew -violators -max_count 1000000 -digits 4 > $OUT.slew.rpt
report_check_types -max_capacitance -violators -max_count 1000000 -digits 4 > $OUT.cap.rpt
set macros {}; foreach i [[ord::get_db_block] getInsts] { if {[string match "RM_*" [[$i getMaster] getName]]} { lappend macros [$i getName] } }
puts "VAL macros [llength $macros]"
proc worst {d name from to} {
  set p [lindex [find_timing_paths -path_delay $d {*}$from {*}$to -group_path_count 1] 0]
  if {$p eq ""} { puts "CAT $d $name none"; return }
  puts "CAT $d $name [get_property $p slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]"
  report_checks -path_delay $d {*}$from {*}$to -format full_clock_expanded -fields {fanout cap slew} -digits 4 > $::OUT.$d.$name.rpt
}
set mi [get_pins {*u_macro/A_ADDR* *u_macro/A_DIN* *u_macro/A_MEN *u_macro/A_WEN *u_macro/A_REN *u_macro/A_BM*}]
set mo [get_pins *u_macro/A_DOUT*]
set ffd {}; foreach p [all_registers -data_pins] { if {![string match "*u_macro/*" [get_full_name $p]]} { lappend ffd $p } }
set ffc {}; set mc {}; foreach p [all_registers -clock_pins] { if {[string match "*u_macro/*" [get_full_name $p]]} { lappend mc $p } else { lappend ffc $p } }
puts "VAL ffs [llength $ffc]"; puts "VAL sram_clocks [llength $mc]"
foreach d {max min} {
  worst $d into_sram {} [list -to $mi]
  worst $d from_sram [list -through $mo] {}
  worst $d from_inputs [list -from [all_inputs -no_clocks]] {}
  worst $d to_outputs {} [list -to [all_outputs]]
  worst $d ff_to_ff [list -from $ffc] [list -to $ffd]
}
if {$CLASSES ne ""} { source $CLASSES; foreach n $NAMES { worst max class.$n [list -from $cs($n)] [list -to $ce($n)] } }
# clock: arrival without derate at every flip-flop and SRAM clock pin
set_timing_derate -early 1.0
set_timing_derate -late 1.0
set h [open $OUT.arrival.txt w]
foreach p [concat $ffc $mc] { puts $h "[get_property $p arrival_max_rise] [get_full_name $p]" }
close $h
# transition time of every pin of the clock network. set_max_transition -clock_path is never applied by this version
# of the tool (ISSUES_npu_v0.md), so a limit of 1 fs on the "data" side lists the value of every pin, clock pins included.
set h [open $OUT.clkpins.txt w]
puts $h "clk"
foreach p [get_fanout -flat -from [get_ports clk]] { set n [get_full_name $p]; if {$n ne "clk"} { puts $h "$n [get_property $p direction] [llength [get_nets -quiet -of_objects $p]]" } }
close $h
set_max_transition 0.000001 -data_path [all_clocks]
report_check_types -max_slew -violators -max_count 10000000 -digits 4 > $OUT.allslew.rpt
puts "VAL done 1"
exit
