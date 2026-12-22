# Worst setup / hold slack per path class on a finished run (OpenSTA).
# env: LIB (liberty), NL (final netlist), SPEF, SDC (the resolved sign-off SDC
# the run used for this corner), TAG (printed). Run with
#   /foss/tools/openroad-librelane/bin/sta -no_splash -exit path_classes.tcl
# Classes, by endpoint register (names as in the netlist):
#   mult   : prod_ext flops (PE stage 1, a_in * b_in)
#   acc    : acc flops, startpoint a register (PE stage 2, acc + prod)
#   rst_n  : any endpoint, startpoint the rst_n port (sync reset)
#   drain  : sh_out flops (shadow / read-out shift register, driven by drain)
#   skew   : flops inside g_skew* (input skew delay lines)
#   in_reg : interface registers a_q / b_q / valid / first / last, from ports
#   out    : out_c / out_valid / out_row output ports
read_liberty $::env(LIB)
read_verilog $::env(NL)
link_design pe_array
read_spef $::env(SPEF)
read_sdc $::env(SDC)
set_propagated_clock [all_clocks]

proc dpins {pat} {
  set ps {}
  foreach n [get_nets -quiet $pat] {
    foreach p [get_pins -quiet -of_objects $n -filter "direction==output"] {
      set inst [get_cells -of_objects $p]
      set d [get_pins -quiet -of_objects $inst -filter "lib_pin_name==D"]
      if {[llength $d]} { lappend ps $d }
    }
  }
  return $ps
}
proc ws {kind args} {
  set p [lindex [eval find_timing_paths -path_delay $kind -group_path_count 1 $args] 0]
  if {$p eq ""} { return "-" }
  return [format "%.3f" [get_property $p slack]]
}
set regs [all_registers -clock_pins]
set rst [get_ports rst_n]
set ins [lsearch -all -inline -not [all_inputs] [get_ports clk]]
set ins_norst [lsearch -all -inline -not $ins $rst]
set c(mult)  [dpins {*u_pe.prod_ext*}]
set c(acc)   [dpins {*u_pe.acc*}]
set c(drain) [dpins {*u_pe.sh_out*}]
set c(skew)  [dpins {g_skew*}]
set c(in_reg) [concat [dpins {a_q*}] [dpins {b_q*}] [dpins {valid_q}] [dpins {first_q}] [dpins {last_q}]]
foreach k {mult acc drain skew in_reg} { puts "COUNT $k [llength $c($k)]" }
foreach k {mult acc drain skew} {
  puts "CLASS $::env(TAG) $k setup [ws max -from $regs -to $c($k)] hold [ws min -from $regs -to $c($k)]"
}
puts "CLASS $::env(TAG) in_reg setup [ws max -from $ins_norst -to $c(in_reg)] hold [ws min -from $ins_norst -to $c(in_reg)]"
puts "CLASS $::env(TAG) rst_n setup [ws max -from $rst] hold [ws min -from $rst]"
puts "CLASS $::env(TAG) out setup [ws max -to [all_outputs]] hold [ws min -to [all_outputs]]"
puts "CLASS $::env(TAG) all setup [ws max] hold [ws min]"
puts "LATENCY"
report_clock_latency -digits 3
report_clock_skew -setup -digits 3
report_clock_skew -hold -digits 3
