# hold paths of every flip-flop endpoint (json) + underated arrival at every clock buffer output and flip-flop clock pin
read_liberty /foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/lib/ez130_8t_ff_1p32v_m40c.lib.gz
read_verilog $::env(W)/in/pe_array.nl.v
link_design pe_array
read_spef $::env(SPEF)
read_sdc $::env(W)/in/pe_array.signoff.sdc
set o $::env(OUT); file mkdir $o
puts "R ws_min [worst_slack -min]"
report_checks -path_delay min -group_path_count 100000 -endpoint_path_count 1 -slack_max 0.30 -format json > $o/hold.json
set_timing_derate -early 1.0; set_timing_derate -late 1.0
set f [open $o/clk.txt w]
foreach p [all_registers -clock_pins] { puts $f "[get_full_name $p] [get_property $p arrival_max_rise]" }
foreach c [get_cells {clkbuf_*}] { set p [get_pins [get_full_name $c]/Y]; puts $f "[get_full_name $p] [get_property $p arrival_max_rise]" }
close $f
exit
