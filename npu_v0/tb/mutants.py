"""RTL of npu_v0/rtl with one mistake each. run_all.sh wants every one of
them to be noticed by the test named here.

  mutants.py --list               names and tests
  mutants.py RTL_DIR OUT_DIR      one directory per mutant
  mutants.py --programs [BOARD_DIR OUT_DIR]     the same for the program of the ARM, board/npu.py
"""
import shutil
import sys
from pathlib import Path

P, L = "npu_pp.sv", "pp_lane.sv"
C, G, O = "npu_ctrl.sv", "ar_gen.sv", "out_walk.sv"
D, R, T, X = "npu_dma.sv", "npu_regs.sv", "npu_top.sv", "npu_axi.sv"     # npu_axi.sv is in rtl_var/fpga
SR = "sr_req   <= v[5] && hi[5] && !two[5] && cfg_add;"
HALF = "half_l ? queue[0][4 + j] : wait_l ? queue[0][j] : out_c[j]"
# name: (test, file, [(text, other text), ...]); m1 - m16, c1 - c14, d1 - d10: lists in the spec
MUTANTS = {
    "m1_no_minus_1_for_negative": ("random", L, [(" - $signed({32'd0, v[31] && e != 5'd0})", "")]),
    "m2_rounds_once": ("random", L, [(" - $signed({32'd0, v[31] && e != 5'd0})", ""), ("64'hC000_0000", "64'h8000_0000")]),
    "m3_range_before_zero_point": ("random", L, [("(y5 < 32'(lo5_z)) q <= lo5;", "(y5 < 32'(lo5)) q <= lo5 + zp5;"),
                                                 ("(y5 > 32'(hi5_z)) q <= hi5;", "(y5 > 32'(hi5)) q <= hi5 + zp5;")]),
    "m4_lo_ignored": ("random", L, [("(y5 < 32'(lo5_z)) q <= lo5;", "(33'(y5) + 33'(zp5) < -33'sd128) q <= -8'sd128;")]),
    "m5_old_big_reversed": ("random", P, [(".old_big(cfg_old_big)", ".old_big(!cfg_old_big)")]),
    "m6_first_pass_full_range": ("random", P, [("{cfg_zp_out, cfg_lo, cfg_hi}", "{cfg_zp_out, cfg_add ? 16'h807F : {cfg_lo, cfg_hi}}")]),
    "m7_shift_20": ("random", L, [("{{4{big10[8]}}, big10, 19'd0}", "{{3{big10[8]}}, big10, 20'd0}")]),
    "m8_sum_not_cleared": ("pool", P, [("(pool_first1 ? '0 : pool_sum)", "pool_sum")]),
    "m9_parameter_row_reversed": ("random", P, [("3'd0 : row_n];", "3'd0 : 3'd7 - row_n];")]),
    "m10_old_word_one_late": ("random", P, [(SR, "sr_req   <= add[6] && half;")]),
    "m11_second_pass_1_early": ("random", P, [("go_sum   <= add[15];", "go_sum   <= add[14];")]),
    "m12_multiplier_bit_0": ("random", P, [("two[1] ? cfg_m_sum : mult[row1];", "(two[1] ? cfg_m_sum : mult[row1]) & ~31'd1;")]),
    "m13_only_3_rows_can_wait": ("random", P, [("{keep[2:0], 1'b1}", "{1'b0, keep[1:0], 1'b1}")]),
    "m14_halves_of_a_row_swapped": ("random", P, [(HALF, "half_l ? queue[0][j] : wait_l ? queue[0][4 + j] : out_c[4 + j]")]),
    "m15_old_word_kept_1_cycle": ("random", P, [("pr_rvalid ? pr_rdata[31:0] : old_hi;", "pr_rdata[31:0];")]),
    "m16_bias_changes_1_late": ("random", P, [("3'd0 : row_n];", "3'd0 : row];")]),
    "x1_m_in_bit_0": ("random", L, [("64'(m_in) << i", "64'(m_in & ~31'd1) << i"), ("~m_in, 8'd0}", "~(m_in & ~31'd1), 8'd0}")]),
    "x2_negative_row_missing": ("random", L, [("{24'd0, 2'b11, ~m1, 7'd0}", "{24'd0, 40'hFF80000000}")]),
    "x3_shift_of_other_pass": ("random", P, [("two[4] ? cfg_s_sum", "two[3] ? cfg_s_sum")]),
    "x4_zero_point_of_other_pass": ("random", P, [("two[5] ? {cfg_zp_sum", "two[6] ? {cfg_zp_sum")]),
    "x5_shift_4_bits": ("random", P, [("in_a[8 * i +: 5]", "5'(in_a[8 * i +: 4])")]),
    "x6_first_rounding_of_shortcut": ("random", L, [("{53'd0, 1'b1, 1'b0, neg8, 8'd0}", "{53'd0, 1'b0, 1'b0, neg8, 8'd0}")]),
    "x7_second_rounding_of_shortcut": ("random", L, [("29'(round_shift(32'(r9), rnd_in, s_in))", "r9 >>> s_in")]),
    "x8_old_word_asked_twice": ("random", P, [(SR, SR.replace("!two[5] && ", ""))]),
    "x9_first_pass_written": ("random", P, [("hi[6] && (two[6] || !cfg_add)", "hi[6]")]),
    "x10_average_uses_last_row": ("pool", P, [("row0   = cfg_pool ? 3'd0 : row;", "row0   = row;")]),
    "x11_sum_21_bits": ("pool", P, [("24'(pool_81) + (pool_first1 ? '0 : pool_sum)", "24'($signed(21'(24'(pool_81) + (pool_first1 ? '0 : pool_sum))))")]),
    "x12_par_n_not_reset": ("reset", P, [("if (!rst_n)      par_n <= '0;\n    else if (par_we)", "if (par_we)")]),
    "x13_pool_n_not_reset": ("reset", P, [("      pool_n  <= '0;\n", "")]),
    "x14_pipeline_not_reset": ("reset", P, [("      v        <= '0;\n", "")]),
    "x15_shortcut_not_reset": ("reset", P, [("      add      <= '0;\n", "")]),
    "x16_mult_word_order": ("random", P, [("mult[i]  <= in_a[32 * (i % 2) +: 31]", "mult[i]  <= in_a[32 * (1 - i % 2) +: 31]")]),
    "x17_average_uses_bias_of_last_row": ("pool", P, [("bias[cfg_pool ? 3'd0 : row_n]", "bias[row_n]")]),
    "x18_queue_not_reset": ("reset", P, [("      qv  <= '0;\n", "")]),
    "x19_half_not_reset": ("reset", P, [("      half     <= 1'b0;\n", "")]),
    "x20_row_not_reset": ("reset", P, [("      row <= 3'd7;\n", "")]),
    "x21_average_only_half_a_word": ("pool", P, [("pool_go || pool_go1 || go_sum", "pool_go || go_sum")]),
    "x22_halves_of_a_result_swapped": ("random", P, [("pw_data = {q, q_first}", "pw_data = {q_first, q}")]),
    "x23_queue_not_used_by_first_half": ("random", P, [(HALF, "half_l ? queue[0][4 + j] : out_c[j]")]),
    "x24_result_waits_4_cycles": ("random", L, [("$signed(q_wait[4])", "$signed(q_wait[3])")]),
    "x25_queue_moves_up_too_late": ("random", P, [("pop ? queue_up[i] : queue[i]", "queue[i]")]),
    "x26_go_sum_not_reset": ("reset", P, [("      go_sum   <= 1'b0;\n", "")]),
    "x27_rows_stay_in_the_queue": ("random", P, [("pop      = half && qv[0];", "pop      = 1'b0;")]),
    "x28_shortcut_1_early": ("random", P, [("v[5] && !two[5] && cfg_add};", "v[4] && !two[4] && cfg_add};")]),
    "x29_carries_of_one_group_lost": ("random", L, [("64'(c2[2]) << 16", "64'd0")]),
    "x30_small_product_unsigned": ("random", L, [("small7[8] ? {24'd0, 1'b1, ~m_in, 8'd0} : '0", "'0")]),
    "x31_constant_of_the_small_product": ("random", L, [("1'b0, neg8, 8'd0}", "1'b0, 1'b0, 8'd0}")]),
    "x32_half_chosen_late": ("random", P, [("{half_l, wait_l} <= {half ^ go,", "{half_l, wait_l} <= {half,")]),
    "x33_half_of_the_last_bit_doubled": ("random", P, [("rnd4   <= 32'((33'd1 << e4_d) >> 1);", "rnd4   <= 32'(33'd1 << e4_d);")]),
    "x34_same_for_the_shortcut_input": ("random", P, [("rnd_in <= 32'((33'd1 << cfg_s_in) >> 1);", "rnd_in <= 32'(33'd1 << cfg_s_in);")]),
    "x35_multiplier_of_the_next_row": ("random", P, [("cfg_m_sum : mult[row1]", "cfg_m_sum : mult[row0]")]),
    "x36_upper_limit_1_too_high": ("random", P, [("hi5_z  <= 9'(hi_d) - 9'(zp_d);", "hi5_z  <= 9'(hi_d) - 9'(zp_d) + 9'd1;")]),
    "x37_lane_select_not_reset": ("reset", P, [("      if (!rst_n) {half_l, wait_l} <= '0;\n      else        {half_l", "      {half_l")]),
    # controller; tests: resnet8, nets0 (2 weight banks), nets2 (10 banks, also all resident)
    "c1_gap_21": ("nets0", C, [("6'd2 : 6'd12)", "6'd2 : 6'd13)")]),
    "c2_last_item_before_parameters": ("nets0", C, [("(gap_ok && par_ok)", "gap_ok")]),
    "c3_items_from_settings": ("nets0", C, [("w0 <= wa; ", "w0 <= wa - WAW'(4); ")]),
    "c4_right_edge_not_padded": ("resnet8", G, [(" || x >= $signed({2'b00, wd})", "")]),
    "c5_stride_2_from_row_minus_1": ("resnet8", G, [("y_first   = s1 ? -10'sd1 : 10'sd0", "y_first   = three ? -10'sd1 : 10'sd0")]),
    "c6_last_word_of_3x3_missing": ("resnet8", G, [("tail <= run && fin && three", "tail <= 1'b0")]),
    "c7_rows_from_0_up": ("resnet8", O, [("inc = -os;", "inc = os;")]),
    "c8_next_slice_too_near": ("resnet8", O, [("inc = {os7[10:0], 1'b1};", "inc = os7 + 12'd1;")]),
    "c9_free_after_first_block": ("nets0", C, [("(p_valid && p_end) || pool_end;", "(p_valid && p_last) || pool_end;")]),
    "c10_pooling_keeps_the_bank": ("resnet8", C, [("(layer_end && cfg_pool) wa <= w_next;", "(layer_end && cfg_pool) wa <= w0;")]),
    "c11_layer_starts_too_early": ("resnet8", C, [("layer_end = working && pw_valid && pw_last", "layer_end = working && pw_valid && u_pw.n_end && u_pw.g == g_last && (cfg_pool || u_pw.i == 3'd6)")]),
    "c12_pad_of_the_layer_before": ("nets0", C, [(".pad(pad_val),", ".pad(pad_new),"), ("  assign cfg_pool = kind[2];", "  logic [7:0] pad_new;\n  always_ff @(posedge clk) if (layer_end) pad_val <= pad_new;\n  assign cfg_pool = kind[2];")]),
    "c13_parameters_1_early": ("nets0", C, [("since == '0 && slice_ok", "since <= 6'd1 && slice_ok")]),
    "c14_shortcut_gap_31": ("nets0", C, [("6'd2 : 6'd12)", "6'd3 : 6'd12)")]),
    "y1_slice_not_loaded": ("nets0", C, [("(!c_valid || (slice_ok && (", "(!c_valid || ((")]),
    "y2_image_not_awaited": ("nets1", C, [("(img_here || !first_layer)", "1'b1")]),
    "y3_image_flag_kept": ("nets1", C, [("else if (layer_end && first_layer) img_here <= 1'b0;", "")]),
    "y4_run_ignored": ("nets0", C, [("slice_ok && (run || !first_layer)", "slice_ok")]),
    "y5_stop_counts_from_0": ("nets0", C, [("layer == stop_layer", "layer == stop_layer + 7'd1")]),
    "y6_layer_number_not_reset": ("nets0", C, [("layer       <= c_net_last ? 7'd1 : layer + 7'd1;", "layer       <= layer + 7'd1;")]),
    "y7_resident_weights_not_from_start": ("nets2", C, [("else if (c_net_last && (cfg_pool || p_fin))  w_next = '0;", "")]),
    "y8_bank_11": ("nets2", C, [("== WBW'(WB - 1) ? '0 :", "== WBW'(WB) ? '0 :")]),
    "y9_wt_all_ignored": ("nets2", C, [("resident ? wt_all : have != '0", "resident || have != '0")]),
    "y10_settings_as_parameters": ("resnet8", C, [("{par_we, par_d} <= {par_d, par_go};", "{par_we, par_d} <= {par_d, par_go || rd_set};")]),
    "y11_image_place_free_late": ("nets0", C, [("step == 4'd5 && c_img_free", "step == 4'd6 && c_img_free")]),
    "y12_stride_2_window_step": ("resnet8", G, [("dx      = two ? 12'd2 : 12'd1", "dx      = kind == 2'd1 ? 12'd2 : 12'd1")]),
    "y13_have_not_reset": ("ctrl_reset", C, [("      have        <= '0;\n", "")]),
    "y14_wa_not_reset": ("ctrl_reset", C, [("      wa       <= '0;\n", "")]),
    "y15_since_not_reset": ("ctrl_reset", C, [("if (!rst_n)                 since <= '0;\n    else if (p_valid", "if (p_valid")]),
    "y16_fresh_not_reset": ("ctrl_reset", C, [("      fresh    <= 1'b1;\n", "")]),
    "y17_step_of_7_channels_late": ("nets0", C, [("    os7    <= {out_step[8:0], 3'd0} - out_step;\n", "    os7    <= os7_d;\n    os7_d  <= {out_step[8:0], 3'd0} - out_step;\n"), ("  logic [11:0] os7,", "  logic [11:0] os7_d, os7,")]),
    "y18_blocks_of_the_input": ("resnet8", C, [("n_pw   <= out_step - 12'd1;", "n_pw   <= cfg_ch_step - 12'd1;")]),
    # DMA; random scenarios of tb_dma.sv
    "d1_one_bank_too_many": ("dma", D, [("empty     <= 4'(WB);", "empty     <= 4'(WB + 1);")]),
    "d2_image_place_not_free": ("dma", D, [("to_load != '0 && img_room", "to_load != '0")]),
    "d3_header_into_the_buffer": ("dma", D, [("got && !head && !bad", "got && !bad")]),
    "d4_one_word_less": ("dma", D, [("{2'd0, m_rdata[10:0]} + 13'd1 -", "{2'd0, m_rdata[10:0]} -")]),
    "d5_not_back_to_the_start": ("dma", D, [("final_slice ? wgt_addr[31:3] : ext", "ext")]),
    "d6_takes_without_ready": ("dma", D, [("got     = m_rvalid && m_rready", "got     = m_rvalid && state == RECV")]),
    "d7_loaded_with_first_word": ("dma", D, [("wt_loaded  <= finish && job == WGT && !resident;", "wt_loaded  <= h_take && h_we && job == WGT && !resident && h_addr[9:0] == '0;")]),
    "d8_magic_not_checked": ("dma", D, [("m_rdata[63:56] == 8'hA5 && ", "")]),
    "d9_same_image_twice": ("dma", D, [("load_i   <= load_i ^ (start && pick == IMG);", "load_i   <= load_i;")]),
    "d10_done_before_it_landed": ("dma", D, [("          if (m_wdone) begin", "          begin")]),
    "z1_first_burst_16": ("dma", D, [("SHORTEST = 13'd11", "SHORTEST = 13'd16")]),
    "z2_free_and_start_together": ("dma", D, [("if (!resident) empty <= empty + {3'd0, wt_free} - {3'd0, start && pick == WGT};", "if (!resident) empty <= wt_free ? empty + 4'd1 : empty - {3'd0, start && pick == WGT};")]),
    "z3_a_word_too_many": ("dma", D, [("m_rready <= cnt_n < 2'd2 &&", "m_rready <= cnt_n <= 2'd2 &&")]),
    "z4_crosses_128_bytes": ("dma", D, [("5'd16 - {1'b0, ext[3:0]}", "5'd16")]),
    "z5_halt_ignored": ("dma", D, [("else if (!halt) begin", "else begin")]),
    "z6_quiet_too_early": ("dma", D, [("quiet <= halt && (state == IDLE || state == PREP || state == FLUSH);", "quiet <= halt;")]),
    "z7_read_error_ignored": ("dma", D, [("if (got && m_rerr)           err_mem  <= 1'b1;", "")]),
    "z8_write_error_ignored": ("dma", D, [("state <= m_werr ? IDLE : PREP;", "state <= PREP;"), ("if (m_werr) err_mem <= 1'b1;", "")]),
    "z9_burst_cut_by_error": ("dma", D, [("if (got && beats == 5'd1)    state", "if (got && (beats == 5'd1 || m_rerr)) state")]),
    "z10_last_write_not_awaited": ("dma", D, [("&& !h_valid && h_ready;      // the last", "&& !h_valid;      // the last")]),
    "z11_all_after_one": ("dma", D, [("if (final_slice && resident) wt_all", "if (resident) wt_all")]),
    "z12_pushed_without_room": ("dma", D, [("job_push && job_room != '0", "job_push")]),
    "z13_three_reads_flying": ("dma", D, [("(flying != 2'd2 || sent)", "(flying != 2'd3 || sent)")]),
    "z14_resident_slices_overlap": ("dma", D, [("if (resident)                         w_buf <= h_addr;", "if (resident)                         w_buf <= h_addr - 14'd1;")]),
    "z15_weights_before_run": ("dma", D, [("if (run) on <= 1'b1;", "on <= 1'b1;")]),
    "z16_empty_not_reset": ("dma", D, [("      empty     <= 4'(WB);\n", "")]),
    "z17_w_buf_not_reset": ("dma", D, [("      w_buf       <= '0;\n      busy", "      busy")]),
    "z18_goes_on_after_error": ("dma", D, [("&& !halt && !err_head && !err_mem &&", "&& !halt &&")]),
    "z19_bank_number_wraps_late": ("dma", D, [("w_buf[13:10] == 4'(WB - 1)", "w_buf[13:10] == 4'(WB)")]),
    "z20_dump_from_wrong_memory": ("dma", D, [("(pick == DUMP && dump_sel)", "(pick == DUMP && !dump_sel)")]),
    "z21_result_address_of_next": ("dma", D, [("done_i   <= done_i ^ (finish && job == RES);", "done_i   <= done_i;")]),
    # registers; random transfers of tb_regs.sv
    "r1_all_causes_cleared": ("regs", R, [("a == IRQ ? pwdata[3:0]", "a == IRQ ? 4'hF")]),
    "r2_event_lost_while_clearing": ("regs", R, [("cause_n = (cause & ~(wr && a == IRQ ? pwdata[3:0] : 4'd0)) | event_n", "cause_n = (cause | event_n) & ~(wr && a == IRQ ? pwdata[3:0] : 4'd0)")]),
    "r3_write_in_the_first_cycle_too": ("regs", R, [("wr     = psel && penable && pwrite", "wr     = psel && pwrite")]),
    "r4_clear_does_not_wait": ("regs", R, [("clearing && (quiet || rst_cnt != '0)", "clearing")]),
    "r5_run_kept_by_clear": ("regs", R, [("pwdata[0] && !pwdata[3]", "pwdata[0]")]),
    "r6_interrupt_always_on": ("regs", R, [("irq_on && cause_n != '0", "cause_n != '0")]),
    "r7_takes_writes_for_others": ("regs", R, [("wr     = psel && penable && pwrite", "wr     = penable && pwrite")]),
    "r8_queued_during_clear": ("regs", R, [("a == RES_ADDR && !clearing", "a == RES_ADDR")]),
    "r9_room_one_too_many": ("regs", R, [("job_room - {1'b0, job_push && job_room != '0}", "job_room")]),
    "r10_cycles_one_less": ("regs", R, [("cycles <= count + 32'd1", "cycles <= count")]),
    "r11_cycles_with_idle_time": ("regs", R, [("img_done || job_room == 2'd2 ?", "img_done ?")]),
    "r12_image_place_after_reset": ("regs", R, [("img_buf_addr  <= 12'd2048;", "img_buf_addr  <= 12'd0;")]),
    "r13_every_stop_write_goes_on": ("regs", R, [("a == STOP && pwdata[8]", "a == STOP")]),
    "r14_stopped_again_and_again": ("regs", R, [("stopped && !was_stopped", "stopped")]),
    "r15_read_data_late": ("regs", R, [("if (psel && !penable && !pwrite) prdata", "if (psel && penable && !pwrite) prdata")]),
    "r16_core_reset_too_short": ("regs", R, [("rst_cnt == 2'd3)   {clearing", "rst_cnt == 2'd1)   {clearing"), ("rst_go = clearing && (quiet || rst_cnt != '0)", "rst_go = clearing && (quiet || rst_cnt == 2'd1)")]),
    "r17_dump_not_busy": ("regs", R, [("clearing || dumping ||", "clearing ||")]),
    "r18_memory_error_silent": ("regs", R, [("(err_head || err_mem) && !was_err", "err_head && !was_err")]),
    "r19_registers_repeated": ("regs", R, [("a      = paddr[7:2]", "a      = {2'b00, paddr[5:2]}")]),
    # connections of the top level
    "t1_controller_not_cleared": ("npu_clear", T, [("npu_ctrl #(.WB(WB)) u_ctrl (\n    .clk, .rst_n(core_rst_n)", "npu_ctrl #(.WB(WB)) u_ctrl (\n    .clk, .rst_n(rst_q)")]),
    "t2_clear_during_a_burst": ("npu_clear", T, [(".core_rst_n, .halt, .quiet, .run", ".core_rst_n, .halt, .quiet(1'b1), .run")]),
    # AXI adapter; random scenarios of tb_dma.sv with an AXI memory
    "a1_data_waits_for_the_address": ("axi", X, [("m_axi_wvalid  = w_left && m_wvalid", "m_axi_wvalid  = w_left && !aw_left && m_wvalid"), ("m_wready    = w_left &&", "m_wready    = w_left && !aw_left &&")]),
    "a2_awlen_not_minus_1": ("axi", X, [("m_axi_awlen   = beats", "m_axi_awlen   = {3'd0, len}")]),
    "a3_wlast_too_early": ("axi", X, [("m_axi_wlast   = sent == beats[4:0]", "m_axi_wlast   = sent + 5'd1 == beats[4:0]")]),
    "a4_done_without_response": ("axi", X, [("m_wdone     = state == WRESP && m_axi_bvalid", "m_wdone     = state == WRESP")]),
    "a5_read_error_ignored": ("axi", X, [("m_rerr      = m_axi_rresp[1]", "m_rerr      = 1'b0")]),
    "a6_write_error_ignored": ("axi", X, [("m_werr      = m_axi_bresp[1]", "m_werr      = 1'b0")]),
    "a7_always_ready_for_data": ("axi", X, [("m_axi_rready  = state == RDATA && m_rready", "m_axi_rready  = state == RDATA")]),
    "a8_last_word_not_taken": ("axi", X, [("m_axi_rvalid && m_rready && m_axi_rlast", "m_axi_rvalid && m_axi_rlast")]),
    "a9_address_not_held": ("axi", X, [("if (m_axi_arready) state <= RDATA;", "state <= RDATA;")]),
    "a10_wrong_bit_of_rresp": ("axi", X, [("m_axi_rresp[1];", "m_axi_rresp[0];"), ("m_axi_rresp[0], m_axi", "m_axi_rresp[1], m_axi")]),
    "a11_4_bytes_a_word": ("axi", X, [("m_axi_arprot} = {3'd3", "m_axi_arprot} = {3'd2")]),
    "a12_response_before_the_address": ("axi", X, [("if ((aw_go || !aw_left) && (!w_left", "if ((!w_left"), ("(w_go && m_axi_wlast))) state <= WRESP", "(w_go && m_axi_wlast)))  state <= WRESP")]),
    "a13_error_ends_the_read": ("axi", X, [("m_axi_rvalid && m_rready && m_axi_rlast", "m_axi_rvalid && m_rready && (m_axi_rlast || m_axi_rresp[1])")]),
}

PROGRAMS = {    # name: (test of test_board.py, [(text, other text), ...])
    "p1_weights_stay_in_the_cache": ("selftest_passes", [("        self.weights.sync_to_device()\n", "")]),
    "p2_image_stays_in_the_cache": ("selftest_passes", [("        self.img[slot].sync_to_device()\n", "")]),
    "p3_old_result_from_the_cache": ("selftest_passes", [("        self.res[slot].sync_from_device()\n", "")]),
    "p4_pixels_not_shifted": ("selftest_passes", [("(image ^ 0x80)", "(image ^ 0)")]),
    "p5_three_images_in_two_buffers": ("selftest_passes", [("queued < done + 2:", "queued < done + 3:")]),
    "p6_result_of_the_other_buffer": ("selftest_passes", [("self._result(done % 2)", "self._result((done + 1) % 2)")]),
    "p7_wrong_byte_of_the_result": ("selftest_passes", [("[:, 0].copy()", "[:, 1].copy()")]),
    "p8_layers_counted_from_0": ("every_layer", [("self.regs.write(STOP, 0x80 | 1)", "self.regs.write(STOP, 0x80 | 0)")]),
    "p9_errors_not_looked_at": ("errors_are_reported", [("if s & (ERR_HEAD | ERR_MEM):", "if False:")]),
}


def replaced(text, changes, name, file):
    for a, b in changes:
        if text.count(a) != 1:
            sys.exit(f"mutant {name}: text found {text.count(a)} times in {file}: {a!r}")
        text = text.replace(a, b)
    return text


if __name__ == "__main__":
    if sys.argv[1] == "--programs":
        for n, (test, changes) in PROGRAMS.items():
            if len(sys.argv) == 2:
                print(n, test)
            else:
                shutil.copytree(sys.argv[2], Path(sys.argv[3]) / n)
                f = Path(sys.argv[3]) / n / "npu.py"
                f.write_text(replaced(f.read_text(encoding="utf-8"), changes, n, "npu.py"), encoding="utf-8")
        sys.exit()
    if sys.argv[1] == "--list":
        for n, (test, *_) in MUTANTS.items():
            print(n, test)
        sys.exit()
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    for n, (_, file, changes) in MUTANTS.items():
        shutil.copytree(src, out / n)
        path = src / file if (src / file).exists() else src.parent / "rtl_var" / "fpga" / file
        text = path.read_text(encoding="utf-8")
        (out / n / file).write_text(replaced(text, changes, n, file), encoding="utf-8")
