# net.tcl DCP OUT : functional netlist of a checkpoint for tb_ld.sv, in a folder made by setup.sh. Only in memory:
# the chained clock buffers side by side (without delays their skew means nothing), 16 cycles per bit of the serial port
set d [lindex $argv 0]; set o [lindex $argv 1]
source fpga/flow.tcl; open_checkpoint $d
if {[llength [get_cells -quiet u_bck_e3]]} { foreach {k c n l} [lrange $::SK_BUFG 4 end] { disconnect_net -objects [get_pins $c/I]; connect_net -hierarchical -net clk_u -objects [get_pins $c/I] } }
for {set i 0} {$i < 16} {incr i} { set_property INIT 1'b[expr {(15 >> $i) & 1}] [get_cells "u_soc/k_div_reg\[$i\]"] }
set_property SIM_COLLISION_CHECK NONE [get_cells -hier -filter {REF_NAME =~ RAMB*}]
write_verilog -mode funcsim -force $o; puts "NET done"
