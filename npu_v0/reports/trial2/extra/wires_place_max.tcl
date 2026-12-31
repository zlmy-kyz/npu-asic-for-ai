set C {ss}
set LIB {/foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/lib/ez130_8t_ss_1p08v_125c.lib.gz}
set MLIB {/foss/pdks/ihp-sg13g2/libs.ref/sg13g2_sram/lib/RM_IHPSG13_1P_1024x64_c2_bm_bist_slow_1p08V_125C.lib.gz}
set ODB {/work/npu_v0/flow/runs/trial_d/46-openroad-repairantennas-1/1-openroad-diodeinsertion/npu_top.odb}
set SDC {/work/npu_v0/flow/runs/trial_d/36-openroad-cts/resolved.sdc}
set CLASSES {/work/npu_v0/flow/runs/npu_c5/prelayout/classes.tcl}
set LAYERS {Metal1 0.000844 0.00019 Metal2 0.000515 0.000189 Metal3 0.000515 0.000188 Metal4 0.000515 0.00019 Metal5 0.000515 0.000165}
set VIAS {Via1 0.02 Via2 0.02 Via3 0.02 Via4 0.02}
set OUT {/work/npu_v0/flow/runs/trial_d_sta/final_ss}
set NAMES {sram_out sram_out_any sram_in pp_sel pp_sel_queue pp_sel_half pp_sel_other pp_add_bias pp_mul1_x1 pp_mul1_m1 pp_mul2 pp_mul3_round pp_round2_hi4 pp_round2_e4 pp_clamp pp_short_small7 pp_short_add pp_short_r9 pp_param pp_wait_to_7 pp_row_to_bias1 pp_pop_to_queue pp_pool ctrl array array_mult array_acc buf dma regs array_out_c_to_x1 array_out_c_to_pp array_row_to_pp pp_to_ctrl ctrl_to_pp buf_to_pp pp_any ctrl_any core_rst_n core_rst_to_sram array_drain}
set SAME {pp_add_bias {u_pp.g_lane\[1\].u_lane._21790_/CK} {u_pp.g_lane\[1\].u_lane._21880_/D} pp_mul3_round {u_pp.g_lane\[1\].u_lane._21887_/CK} {u_pp.g_lane\[1\].u_lane._21968_/D} pp_round2_e4 {u_pp._18277_/CK} {u_pp.g_lane\[1\].u_lane._21995_/D} pp_short_r9 {u_pp._18297_/CK} {u_pp.g_lane\[0\].u_lane._22598_/D} ctrl {u_ctrl.u_cfg._2272_/CK} {u_ctrl.u_gen._2718_/D} array_acc {u_array.g_row\[0\].g_col\[0\].u_pe._1785_/CK} {u_array.g_row\[0\].g_col\[0\].u_pe._1815_/D} array_mult {u_array.g_skew\[2\].g_dly.u_b._09_/CK} {u_array.g_row\[0\].g_col\[2\].u_pe._1747_/D} sram_out {u_buf.g_act\[0\].u_ram.u_macro/A_CLK} {u_buf._8624_/D}}

define_corners $C
read_liberty -corner $C $LIB
read_liberty -corner $C $MLIB
read_db $ODB
read_sdc $SDC
set_propagated_clock [all_clocks]
foreach {l r c} $LAYERS { set_layer_rc -corner $C -layer $l -resistance [expr {$r*1.11}] -capacitance [expr {$c*1.2876}] }
foreach {v r} $VIAS { set_layer_rc -corner $C -via $v -resistance $r }
set_wire_rc -corner $C -signal -layers "Metal2 Metal3 Metal4 Metal5"
set_wire_rc -corner $C -clock -layers "Metal2 Metal3 Metal4 Metal5"
estimate_parasitics -placement
source $CLASSES

puts "VAL place_max setup [worst_slack -max] hold [worst_slack -min] slew [sta::max_slew_violation_count] cap [sta::max_capacitance_violation_count]"
foreach n $NAMES { set p [lindex [find_timing_paths -path_delay max -from $cs($n) -to $ce($n) -group_path_count 1] 0]; puts "CAT place_max $n [get_property $p slack]" }
