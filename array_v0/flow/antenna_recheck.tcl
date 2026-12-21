# Re-run check_antennas on a finished run's DEF with a chosen cell LEF.
# env: CELL_LEF (cell LEF to use), DEF_IN (routed DEF)
read_lef /foss/pdks/sky130A/libs.ref/sky130_fd_sc_hd/techlef/sky130_fd_sc_hd__nom.tlef
read_lef $::env(CELL_LEF)
read_lef /foss/pdks/sky130A/libs.ref/sky130_fd_sc_hd/lef/sky130_ef_sc_hd.lef
read_def $::env(DEF_IN)
check_antennas -verbose
exit
