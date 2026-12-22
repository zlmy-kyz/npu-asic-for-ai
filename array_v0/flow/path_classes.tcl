# Worst setup / hold slack per path class on a finished run (OpenSTA).
# env: LIB (liberty), NL (final netlist), SPEF, SDC (the resolved sign-off SDC
# the run used for this corner), CLASSES (Tcl from classify_ffs.py: every
# flip-flop instance in exactly one class), TAG (printed). Run with
#   /foss/tools/openroad-librelane/bin/sta -no_splash -exit path_classes.tcl
# Classes by endpoint flip-flop (ISSUES 56; the names behind each class come
# from the formal pairing, so aliases such as a_q[0] = a_l[...] are known):
#   mult       PE stage 1 product register (prod_q)
#   acc        PE stage 2 accumulator
#   shadow     PE shadow / read-out shift register (sh), loaded on last_q, shifted on drain
#   pe_fwd     PE outputs passed to the neighbours: a_out, b_out, en/clr/last_out, last_q
#   skew       input skew delay lines
#   drain_ctrl read-out control (u_drain)
#   in_reg     interface registers a_q, b_q, valid_q, first_q, last_q
# For each class: worst setup over all startpoints, worst setup from flip-flops
# only (no input port), worst hold. Then rst_n paths and output ports.
read_liberty $::env(LIB)
read_verilog $::env(NL)
link_design pe_array
read_spef $::env(SPEF)
read_sdc $::env(SDC)
set_propagated_clock [all_clocks]
source $::env(CLASSES)

proc endpins {insts} {
  set ps {}
  foreach i $insts {
    foreach p [get_pins -of_objects [get_cells $i] -filter "direction==input"] {
      if {[get_property $p lib_pin_name] ne "CLK"} { lappend ps $p }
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
set total 0
foreach k {mult acc shadow pe_fwd skew drain_ctrl in_reg} {
  set n [llength $::cls($k)]; incr total $n
  set e [endpins $::cls($k)]
  puts "CLASS $::env(TAG) $k ffs $n setup [ws max -to $e] setup_from_ff [ws max -from $regs -to $e] hold [ws min -to $e]"
}
puts "TOTAL_FFS $total"
puts "CLASS $::env(TAG) rst_n setup [ws max -from $rst] hold [ws min -from $rst]"
puts "CLASS $::env(TAG) out setup [ws max -to [all_outputs]] hold [ws min -to [all_outputs]]"
puts "CLASS $::env(TAG) all setup [ws max] hold [ws min]"
set hp [lindex [find_timing_paths -path_delay min -group_path_count 1] 0]
puts "WORST_HOLD from [get_full_name [get_property $hp startpoint]] to [get_full_name [get_property $hp endpoint]] slack [format %.3f [get_property $hp slack]]"
