# After CTS: load on the clock-tree buffers (placement-based wire estimate,
# calibrated met3/met4 RC, max corner), max_ss liberty.  env: ODB_IN, SDC_IN
read_db $::env(ODB_IN)
read_liberty /foss/pdks/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__ss_100C_1v60.lib.gz
read_sdc $::env(SDC_IN)
set_wire_rc -clock -resistance 0.000157 -capacitance 0.0001915
set_wire_rc -signal -resistance 0.000893 -capacitance 0.000189
estimate_parasitics -placement
foreach inst [get_cells {clkbuf_0_* clkbuf_1_* clkbuf_2_*}] {
  set n [get_full_name $inst]
  set net [get_full_name [get_nets -of_objects [get_pins $n/X]]]
  puts "NET $n [get_property $inst ref_name] $net"
  report_net -digits 4 $net
}
exit
