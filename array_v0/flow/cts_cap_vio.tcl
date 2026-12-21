read_db $::env(ODB_IN)
read_liberty /foss/pdks/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__ss_100C_1v60.lib.gz
read_sdc $::env(SDC_IN)
set_wire_rc -clock -resistance 0.000157 -capacitance 0.0001915
set_wire_rc -signal -resistance 0.000893 -capacitance 0.000189
estimate_parasitics -placement
set_max_capacitance 0.2 [current_design]
report_check_types -max_capacitance -violators
puts "CAPVIO [sta::max_capacitance_violation_count]"
exit
