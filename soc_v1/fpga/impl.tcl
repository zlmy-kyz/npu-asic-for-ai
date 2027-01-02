# impl.tcl : layout of soc_v1. In a folder made by setup.sh:  vivado -mode batch -source SOC_V1/fpga/impl.tcl -tclargs MODE ...
#   synth                 synthesis at 160 MHz, and ck_cross
#   cross                 ck_cross once more with the constraint file as it is now, at 155 MHz: there the nearest
#                         edges are 0.32 ns apart, at 160 MHz it is 1.25
#   close [PLACE [OVER]]  placement and routing with useful skew (fpga/skew.tcl), pressed to 160 MHz, until
#                         160 MHz is missed by 0.15 ns or less: at 155 MHz that is 0.05 ns to spare
#   final [MHZ]           the routed design set to MHZ (155), nothing moves; ck_all; final.dcp, reports
#   bit                   final.dcp -> top.bit
#   slide                 final.dcp -> slide.bit, for M9 only: the same layout, but the clock of the NPU comes from
#                         an MMCM, 125 x 8.125 / 10.125 = 100.309 MHz. The edges of the two clocks then meet in
#                         1,625 positions instead of 20, about 4 ps apart
set mode [lindex $argv 0]; set here [file dirname [file normalize [info script]]]
set SK_GOAL -0.15
source [file join [pwd] fpga flow.tcl]; source [file join $here check.tcl]
if {$mode eq "synth"} {
  # during the synthesis the RAM of the FIFOs is not there yet and two constraints find nothing: read them again
  ap_synth 3 50; reset_timing; read_xdc [file join $AP_ROOT fpga pynq_z2.xdc]; write_checkpoint -force $AP_SYN
  puts "IMPL synth setup [ap_wns]"; ck_cross
} elseif {$mode eq "cross"} {
  ap_open 3 50; open_checkpoint $AP_SYN; ap_retarget 62 50; reset_timing; read_xdc [file join $AP_ROOT fpga pynq_z2.xdc]; ck_cross
} elseif {$mode eq "close"} {
  ap_open 3 50; lassign $argv - place over
  puts "IMPL period [ap_close [expr {$place eq {} ? {Explore} : $place}] [expr {$over eq {} ? 0.125 : $over}]]"
} elseif {$mode eq "final"} {
  set mhz [lindex $argv 1]; if {$mhz eq ""} { set mhz 155 }
  ap_open 3 50 "" route; ap_retarget [expr {$mhz * 2 / 5}] 50; set AP_PLACE final_$mhz
  set bad [ck_all $mhz]; ap_report; puts "IMPL final $mhz MHz setup [ap_wns] hold [ap_wns min]"
  if {!$bad} { write_checkpoint -force [file join $AP_OUT final.dcp]; puts "IMPL PASS" }
} elseif {$mode eq "bit"} {
  ap_open 3 50 "" final; ap_bit
} elseif {$mode eq "slide"} {
  ap_open 3 50 "" final
  set g [get_nets -of_objects [get_pins u_mmcm/RST]]; set v [get_nets -of_objects [get_pins u_mmcm/CLKINSEL]]
  puts "IMPL constants: $g [get_property TYPE $g], $v [get_property TYPE $v]"
  foreach {a b} {CLKIN1 CLKIN1 CLKFBIN CLKFBIN CLKFBOUT CLKFBOUT CLKOUT0 CLKOUT0 LOCKED LOCKED} { set n($b) [get_nets -of_objects [get_pins u_pll_npu/$a]] }
  route_design -unroute -nets [get_nets [list $n(CLKFBIN) $n(CLKFBOUT) $n(CLKOUT0) $n(LOCKED)]]
  remove_cell u_pll_npu
  create_cell -reference MMCME2_ADV u_mmcm_npu
  set_property -dict {CLKIN1_PERIOD 8.000 CLKIN2_PERIOD 0.000 DIVCLK_DIVIDE 1 CLKFBOUT_MULT_F 8.125 CLKOUT0_DIVIDE_F 10.125 COMPENSATION ZHOLD BANDWIDTH OPTIMIZED} [get_cells u_mmcm_npu]
  foreach p [array names n] { connect_net -hierarchical -net $n($p) -objects [get_pins u_mmcm_npu/$p] }
  foreach p [get_pins -of_objects [get_cells u_mmcm_npu] -filter {DIRECTION == IN && IS_CONNECTED == 0}] { connect_net -hierarchical -net [expr {[string match */CLKINSEL $p] ? $v : $g}] -objects $p }
  # the MMCM next to the input pin belongs to the CPU; this one is in the next region, over the clock backbone
  set_property CLOCK_DEDICATED_ROUTE BACKBONE $n(CLKIN1)
  place_cell u_mmcm_npu MMCME2_ADV_X1Y1
  route_design; set AP_PLACE slide
  set AP_OUT [file join $AP_OUT slide]; file mkdir $AP_OUT
  foreach c [get_clocks] { puts "IMPL clock $c [get_property PERIOD $c]" }
  if {![ck_all 155 [expr {125*8.125/10.125}]]} { write_checkpoint -force [file join $AP_OUT slide.dcp]; write_bitstream -force [file join $AP_OUT slide.bit]; puts "IMPL PASS" }
}
puts "IMPL $mode DONE"
