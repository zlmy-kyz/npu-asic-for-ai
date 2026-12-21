# After CTS: clock insertion delay and skew with propagated clock, placement-based
# wire estimate (calibrated RC, max corner), per corner liberty. env: ODB_IN, SDC_IN, LIB
read_db $::env(ODB_IN)
read_liberty $::env(LIB)
read_sdc $::env(SDC_IN)
set_wire_rc -clock -resistance 0.000157 -capacitance 0.0001915
set_wire_rc -signal -resistance 0.000893 -capacitance 0.000189
estimate_parasitics -placement
set_propagated_clock [all_clocks]
report_clock_latency -digits 3
report_clock_skew -setup -digits 3
report_clock_skew -hold -digits 3
exit
