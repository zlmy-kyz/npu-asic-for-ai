# check_synth.tcl : buffer + array on the FPGA of the PYNQ-Z2, out of context.
# Answers three questions, no bitstream: do the SRAMs become block RAM, does it
# fit, does it reach the clock. (ASCII only: Vivado reads scripts as GBK here.)
#   vivado -mode batch -source check_synth.tcl -tclargs WB PERIOD_NS PNR(0|1)
# or, in a running Vivado:  set argv {2 10.0 1}; source check_synth.tcl
# Output: fpga/runs/wbN_PERIOD/*.rpt and summary.txt
lassign $argv wb period pnr
set part xc7z020clg400-1
set here [file dirname [file normalize [info script]]]
set root [file normalize $here/../..]
set out  $here/runs/wb${wb}_$period
file mkdir $out
set_param general.maxThreads 2
catch {close_design}
catch {close_project}
create_project -in_memory -part $part
set arr $root/array_v0/rtl
read_verilog -sv [list $arr/pe_os.sv $arr/skew_dly.sv $arr/skew_dly_rst.sv $arr/drain_ctrl.sv $arr/pe_array.sv \
  $root/buffer_v0/rtl/sram_1024x64.sv $root/buffer_v0/rtl/npu_buf.sv \
  $here/RM_IHPSG13_1P_1024x64_c2_bm_bist.sv $root/buffer_v0/tb/tb_buf.sv]
set xdc [open $out/ooc.xdc w]
puts $xdc "create_clock -name clk -period $period \[get_ports clk\]"
# the requests come from registers of the controller, the outputs go to registers
puts $xdc "set_input_delay  -clock clk 2.0 \[get_ports -filter {DIRECTION == IN && NAME != clk}\]"
puts $xdc "set_output_delay -clock clk 1.0 \[get_ports -filter {DIRECTION == OUT}\]"
close $xdc
read_xdc -mode out_of_context $out/ooc.xdc
synth_design -top tb_buf -part $part -mode out_of_context -generic WB=$wb -verilog_define SYNTHESIS=1 -flatten_hierarchy rebuilt
set stage synth
if {$pnr} { opt_design; place_design; phys_opt_design; route_design; set stage routed }
report_utilization -file $out/util.rpt
report_utilization -hierarchical -hierarchical_depth 3 -file $out/util_hier.rpt
report_ram_utilization -file $out/ram.rpt
report_timing_summary -max_paths 5 -file $out/timing.rpt
report_timing -from [all_registers] -to [all_registers] -max_paths 5 -file $out/reg2reg.rpt
check_timing -file $out/check_timing.rpt
write_checkpoint -force $out/$stage.dcp

proc n {f} { llength [get_cells -hier -quiet -filter "IS_PRIMITIVE && ($f)"] }
proc slack {kind from to} {
  set p [get_timing_paths -quiet -delay_type $kind -from $from -to $to]
  expr {[llength $p] ? [get_property SLACK $p] : "none"}
}
set s [open $out/summary.txt w]
puts $s "stage $stage, WB $wb, period $period ns, part $part"
puts $s "BRAM36 [n {REF_NAME == RAMB36E1}], BRAM18 [n {REF_NAME == RAMB18E1}], distributed RAM [n {REF_NAME =~ RAM*M* || REF_NAME =~ RAM*X*}]"
# two small LUT cells can share one LUT of the device, so the count comes from the report
regexp {Slice LUTs\*?\s*\|\s*(\d+)} [report_utilization -return_string] -> luts
puts $s "LUT $luts, SRL [n {REF_NAME =~ SRL*}], CARRY4 [n {REF_NAME == CARRY4}], DSP [n {REF_NAME == DSP48E1}]"
puts $s "FF [n {REF_NAME =~ FD*}] (buffer [llength [get_cells -hier -quiet -filter {IS_PRIMITIVE && REF_NAME =~ FD* && NAME =~ u_buf/*}]], array [llength [get_cells -hier -quiet -filter {IS_PRIMITIVE && REF_NAME =~ FD* && NAME =~ u_array/*}]]), latches [n {REF_NAME =~ LD*}]"
puts $s "worst setup slack: all [slack max [all_clocks] [all_clocks]], register to register [slack max [all_registers] [all_registers]]"
puts $s "worst hold slack:  register to register [slack min [all_registers] [all_registers]]"
set p [get_timing_paths -delay_type max -from [all_registers] -to [all_registers]]
puts $s "worst path: [get_property STARTPOINT_PIN $p] -> [get_property ENDPOINT_PIN $p], [get_property LOGIC_LEVELS $p] levels"
if {$pnr} { puts $s "unrouted nets: [llength [get_nets -hier -quiet -filter {ROUTE_STATUS == UNROUTED || ROUTE_STATUS == CONFLICTS}]]" }
close $s
puts "CHECK_SYNTH_DONE $out"
