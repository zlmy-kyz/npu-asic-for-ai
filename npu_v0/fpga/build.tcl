# build.tcl : Vivado 2019.2 project for the PYNQ-Z2 (xc7z020clg400-1): the NPU with the
# ARM, one clock of 100 MHz.
#   ARM GP0 -> SmartConnect -> AXI APB Bridge -> registers of the NPU at 0x43C00000
#   NPU -> npu_axi -> SmartConnect -> ARM HP0 -> DDR3
#   irq -> IRQ_F2P[0]
# vivado -mode batch -source build.tcl -tclargs OUTDIR [bit]
# Writes OUTDIR/timing.rpt, util.rpt, route.rpt; with "bit" also npu.bit and npu.hwh.
# Keep OUTDIR short: Windows allows 260 characters in a path.
# On the PC of this project the block design part (the first half minute) often stops with
# "couldn't read file ..." for a file that is there, each time another one; the reason is
# not known. Nothing is wrong with the design then: start it again. build.sh does that.
set here [file dirname [file normalize [info script]]]
set npu  [file dirname $here]
set root [file dirname $npu]
set out  [file normalize [lindex $argv 0]]
create_project p $out -part xc7z020clg400-1 -force
create_bd_design s
set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7 ps]
apply_bd_automation -rule xilinx.com:bd_rule:processing_system7 -config {make_external "FIXED_IO, DDR" Master Disable Slave Disable} $ps
set_property -dict [list CONFIG.PCW_USE_M_AXI_GP0 1 CONFIG.PCW_USE_S_AXI_HP0 1 CONFIG.PCW_S_AXI_HP0_DATA_WIDTH 64 \
  CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ 100 CONFIG.PCW_USE_FABRIC_INTERRUPT 1 CONFIG.PCW_IRQ_F2P_INTR 1] $ps
create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset rst
create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect sc_reg
create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect sc_mem
set_property CONFIG.NUM_SI 1 [get_bd_cells sc_reg]
set_property CONFIG.NUM_SI 1 [get_bd_cells sc_mem]
create_bd_cell -type ip -vlnv xilinx.com:ip:axi_apb_bridge apb
set_property CONFIG.C_APB_NUM_SLAVES 1 [get_bd_cells apb]
add_files [concat [glob $npu/rtl/*.sv] [glob $npu/rtl_var/fpga/*.sv] $npu/rtl_var/fpga/npu_pynq.v \
  $root/buffer_v0/rtl/npu_buf.sv [glob $root/array_v0/rtl/*.sv]]
update_compile_order -fileset sources_1
create_bd_cell -type module -reference npu_pynq npu

connect_bd_net [get_bd_pins ps/FCLK_CLK0] [get_bd_pins ps/M_AXI_GP0_ACLK] [get_bd_pins ps/S_AXI_HP0_ACLK] [get_bd_pins rst/slowest_sync_clk] \
  [get_bd_pins sc_reg/aclk] [get_bd_pins sc_mem/aclk] [get_bd_pins apb/s_axi_aclk] [get_bd_pins npu/clk]
connect_bd_net [get_bd_pins ps/FCLK_RESET0_N] [get_bd_pins rst/ext_reset_in]
connect_bd_net [get_bd_pins rst/peripheral_aresetn] [get_bd_pins sc_reg/aresetn] [get_bd_pins sc_mem/aresetn] [get_bd_pins apb/s_axi_aresetn] \
  [get_bd_pins npu/rst_n]
connect_bd_intf_net [get_bd_intf_pins ps/M_AXI_GP0] [get_bd_intf_pins sc_reg/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins sc_reg/M00_AXI] [get_bd_intf_pins apb/AXI4_LITE]
connect_bd_intf_net [get_bd_intf_pins apb/APB_M] [get_bd_intf_pins npu/S_APB]
connect_bd_intf_net [get_bd_intf_pins npu/m_axi] [get_bd_intf_pins sc_mem/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins sc_mem/M00_AXI] [get_bd_intf_pins ps/S_AXI_HP0]
connect_bd_net [get_bd_pins npu/irq] [get_bd_pins ps/IRQ_F2P]
assign_bd_address
foreach s [get_bd_addr_segs -of_objects [get_bd_addr_spaces ps/Data]] {
  set_property range 4K $s
  set_property offset 0x43C00000 $s
}
validate_bd_design
save_bd_design
foreach s [get_bd_addr_segs] { if {[get_property OFFSET $s] ne ""} { puts "ADDRESS $s [get_property OFFSET $s] [get_property RANGE $s]" } }
add_files [make_wrapper -files [get_files s.bd] -top]
set_property top s_wrapper [current_fileset]

puts "BLOCK DESIGN COMPLETE"

launch_runs synth_1 -jobs 4
wait_on_run synth_1
if {[get_property PROGRESS [get_runs synth_1]] ne "100%"} { puts "FAILED synthesis"; exit 1 }
if {[lindex $argv 1] eq "bit"} { launch_runs impl_1 -to_step write_bitstream -jobs 4 } else { launch_runs impl_1 -jobs 4 }
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} { puts "FAILED implementation"; exit 1 }
open_run impl_1
report_timing_summary -max_paths 5 -file $out/timing.rpt
report_timing -max_paths 6 -file $out/paths.rpt
report_route_status -file $out/route.rpt
report_utilization -hierarchical -hierarchical_depth 4 -file $out/util.rpt
if {[lindex $argv 1] eq "bit"} {
  file copy -force $out/p.runs/impl_1/s_wrapper.bit $out/npu.bit
  file copy -force [lindex [glob $out/p.srcs/sources_1/bd/s/hw_handoff/*.hwh] 0] $out/npu.hwh
}
puts "DONE wns [get_property SLACK [get_timing_paths -setup]] whs [get_property SLACK [get_timing_paths -hold]]"
