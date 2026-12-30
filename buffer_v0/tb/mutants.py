"""Make deliberately wrong versions of the RTL; every one must be caught.

usage: mutants.py <buffer_v0 dir> <out_dir>   -> <out_dir>/<mutant>/{rtl,tb}
       mutants.py --list                      -> name, test that must fail, make arguments

The mutants are edits of the current files, not copies kept in the repo, so they
cannot go stale. An edit that no longer matches exactly once is an error.
"""
import os
import shutil
import sys

BUF, SVA, RAM = "rtl/npu_buf.sv", "tb/npu_buf_sva.sv", "rtl/sram_1024x64.sv"
OUT = "  // ---- output registers; the data registers only move with their valid ----\n"
WIN = "if (ar_v2) win <= {ar_pad2 ? {8{ar_pv2}} : a_q[ar_b2], win[31:8]};"

# name: (what is wrong, test that has to notice it, make arguments, [(file, old text, new text), ...])
MUTANTS = {
    # ---- the eight of the spec ----
    "m1_window_3_words": ("the window keeps only 3 words", "b03", "", [
        (BUF, "win[31:8]};", "win[31:16], 64'd0};")]),
    "m2_pad_always_0": ("words outside the image are 0 instead of pad_val", "b03", "", [
        (BUF, "{8{ar_pv2}}", "64'd0")]),
    "m3a_stride2_col1_off_by_1": ("alignment 3 starts one pixel too far", "b03", "", [
        (BUF, "win[16 + 2*j]", "win[17 + 2*j]")]),
    "m3b_stride2_col2_off_by_1": ("alignment 4 starts one pixel too far", "b03", "", [
        (BUF, "win[9 + 2*j]", "win[10 + 2*j]")]),
    "m3c_stride2_col3_off_by_1": ("alignment 5 starts one pixel too far", "b03", "", [
        (BUF, "win[2 + 2*j]", "win[3 + 2*j]")]),
    "m4_weight_banks_swapped": ("the array reads the weight banks in the opposite order", "b04", "", [
        (BUF, "it_addr[10 +: WBW] == WBW'(b)", "it_addr[10 +: WBW] == WBW'(WB-1-b)"),
        (BUF, "if (it_b2 == WBW'(b))", "if (it_b2 == WBW'(WB-1-b))")]),
    "m5_last_one_late": ("in_last comes one cycle late", "b02", "", [
        (BUF, OUT, OUT + "  logic last_d;\n  always_ff @(posedge clk) last_d <= it_v2 && !it_par2 && it_l2;\n"),
        (BUF, "in_last   <= it_v2 && !it_par2 && it_l2;", "in_last   <= last_d;")]),
    "m6a_dma_takes_act_bank": ("the DMA does not wait for an activation bank, it takes it", "b06", "", [
        (BUF, "a_h[b] && !(a_ar[b] || a_pr[b] || a_pw[b]);", "a_h[b];"),
        (BUF, "assign we      = a_pw[b] || (go_h && hold_we);", "assign we      = go_h ? hold_we : a_pw[b];"),
        (BUF, "assign addr    = a_pw[b] ?", "assign addr    = go_h ? hold_addr[9:0] : a_pw[b] ?"),
        (BUF, "assign wdata   = a_pw[b] ?", "assign wdata   = (a_pw[b] && !go_h) ?"),
        (BUF, "!(|(a_h & (a_ar | a_pr | a_pw))) && ", "")]),
    "m6b_dma_takes_weight_bank": ("the DMA does not wait for a weight bank, it takes it", "b06", "", [
        (BUF, "w_h[b] && !w_it[b];", "w_h[b];"),
        (BUF, "w_it[b] ? it_addr[9:0]", "(w_it[b] && !go_h) ? it_addr[9:0]"),
        (BUF, " && !(|(w_h & w_it));", ";")]),
    "m7a_dma_done_twice": ("every DMA request is done twice", "b06", "", [
        (BUF, OUT, OUT + "  logic again;\n  always_ff @(posedge clk) again <= rst_n && (h_go ? !again : again);\n"),
        (BUF, "h_ready <= h_go;", "h_ready <= h_go && again;")]),
    "m7b_dma_write_repeated": ("a DMA write is repeated later, nothing shows on h_ready", "b06", "", [
        (BUF, OUT, OUT + "  logic rep;\n  always_ff @(posedge clk)\n"
                         "    rep <= rst_n && hold_we && (h_go || (rep && |(a_h & (a_ar | a_pr | a_pw))));\n"),
        (BUF, "rst_n && hold_v && !hold_sel", "rst_n && (hold_v || rep) && !hold_sel")]),
    "m8a_pr_one_early": ("pr has a latency of 2 cycles", "b02", "", [
        (BUF, OUT, OUT + "  logic [AB-1:0][63:0] dq;\n"
                         "  assign dq = {g_act[3].dout, g_act[2].dout, g_act[1].dout, g_act[0].dout};\n"),
        (BUF, "pr_rvalid <= pr_v2;", "pr_rvalid <= pr_v1;"),
        (BUF, "if (pr_v2)             pr_rdata <= a_q[pr_b2];", "if (pr_v1)             pr_rdata <= dq[pr_b1];")]),
    "m8b_items_one_early": ("the terms for the array have a latency of 2 cycles", "b02", "", [
        (BUF, OUT, OUT + "  logic [WB-1:0][63:0] wd;\n"
                         "  for (genvar b = 0; b < WB; b++) begin : g_wd\n    assign wd[b] = g_wgt[b].dout;\n  end\n"
                         "  assign it_v2 = it_v1;\n"
                         "  assign {it_par2, it_f2, it_l2, it_al2, it_b2} = {it_par1, it_f1, it_l1, it_al1, it_b1};\n"),
        (BUF, "{it_v1, it_v2} <= '0;", "it_v1 <= '0;"),
        (BUF, "{it_v1, it_v2} <= {it_valid, it_v1};", "it_v1 <= it_valid;"),
        (BUF, "    {it_par2, it_f2, it_l2, it_al2, it_b2} <= {it_par1, it_f1, it_l1, it_al1, it_b1};\n", ""),
        (BUF, "w_sel  |= w_q[b];", "w_sel  |= wd[b];")]),
    # ---- extra ----
    "x1_dma_unused_address_bits": ("weight reads of the DMA look at address bits above the memory (was a real bug)", "b01", "", [
        (BUF, "if (hr_b2[WBW-1:0] == WBW'(b))", "if (hr_b2 == (HAW-10)'(b))")]),
    "x2_pr_address_line": ("the top address line of pr is stuck in one bank", "b01", "", [
        (BUF, "a_pr[b] ? pr_addr[9:0]", "a_pr[b] ? {pr_addr[9] && b != 2, pr_addr[8:0]}")]),
    "x3_pad_val_late": ("pad_val is taken 2 cycles after the request", "b09", "", [
        (BUF, "{8{ar_pv2}}", "{8{pad_val}}")]),
    "x4_window_moves_with_items": ("the window also moves when no new word has come", "b03", "", [
        (BUF, WIN, WIN.replace("if (ar_v2)", "if (ar_v2 || it_v2)"))]),
    "x5_parameters_reach_array": ("in_valid is 1 for parameter words", "b02", "", [
        (BUF, "in_valid  <= it_v2 && !it_par2;", "in_valid  <= it_v2;")]),
    "x6_column3_from_newest_word": ("alignment 2 is one pixel off", "b03", "", [
        (BUF, "win[9 + j]", "win[10 + j]")]),
    "x7_dma_loses_waiting_write": ("a DMA write that had to wait is dropped", "b06", "", [
        (BUF, "assign h_go = hold_v && !(|(a_h & (a_ar | a_pr | a_pw))) && !(|(w_h & w_it));",
         "assign h_go = hold_v && (hold_we || (!(|(a_h & (a_ar | a_pr | a_pw))) && !(|(w_h & w_it))));")]),
    "x8_ar_not_reset": ("activation words in flight survive a reset", "b07", "", [
        (BUF, "{ar_v1, ar_v2} <= '0;", "{ar_v1, ar_v2} <= {ar_valid, ar_v1};")]),
    "x9_it_not_reset": ("terms in flight survive a reset", "b07", "", [
        (BUF, "{it_v1, it_v2} <= '0;", "{it_v1, it_v2} <= {it_valid, it_v1};")]),
    "x10_pr_not_reset": ("pr reads in flight survive a reset", "b07", "", [
        (BUF, "{pr_v1, pr_v2} <= '0;", "{pr_v1, pr_v2} <= {pr_valid, pr_v1};")]),
    "x11_dma_read_not_reset": ("DMA reads in flight survive a reset", "b07", "", [
        (BUF, "{hr_v1, hr_v2} <= '0;", "{hr_v1, hr_v2} <= {h_go && !hold_we, hr_v1};")]),
    "x12_dma_request_not_reset": ("a waiting DMA request survives a reset", "b07", "", [
        (BUF, "if (!rst_n)       h_ready <= 1'b1;\n    else if (h_ready)", "if (h_ready)")]),
    "x13_write_in_reset_cycle": ("pw writes in a reset cycle", "b09", "", [
        (BUF, "rst_n && pw_valid", "pw_valid")]),
    "x14_bank_rule_pr_pw_unchecked": ("the assertion does not know the pair pr / pw", "b08", "", [
        (SVA, "pr_valid && pw_valid && pr_addr", "1'b0 && pr_valid && pw_valid && pr_addr")]),
    "x15_bank_rule_counts_pad": ("the assertion also counts words outside the image", "b08", "", [
        (SVA, "assign ar_use = ar_valid && !ar_pad;", "assign ar_use = ar_valid;")]),
    "x16_wb10_bank_number_cut": ("only the lowest bit of the bank number selects the weights", "b10", "WB=10 TESTS=b10 LAYERS=fc", [
        (BUF, "if (it_b2 == WBW'(b))", "if (it_b2[0] == 1'(b))")]),
    "x17_macro_read_during_write": ("A_REN is always 1 on the macro", "b01", "MACRO=1 TESTS=b01", [
        (RAM, ".A_REN      (!we)", ".A_REN      (1'b1)")]),
    "x18_macro_bit_mask": ("A_BM is not all 1", "b01", "MACRO=1 TESTS=b01", [
        (RAM, ".A_BM       ('1)", ".A_BM       (64'h7FFF_FFFF_FFFF_FFFF)")]),
}


def main():
    if sys.argv[1:] == ["--list"]:
        for name, (_, test, args, _) in MUTANTS.items():
            print(name, test, args)
        return
    src, out = sys.argv[1:]
    for name, (_, _, _, edits) in MUTANTS.items():
        d = os.path.join(out, name)
        for sub in ("rtl", "tb"):
            shutil.copytree(os.path.join(src, sub), os.path.join(d, sub),
                            ignore=shutil.ignore_patterns("logs", "__pycache__", "sim_build"))
        for fn, old, new in edits:
            p = os.path.join(d, fn)
            s = open(p, encoding="utf-8").read()
            if s.count(old) != 1:
                sys.exit(f"{name}: pattern found {s.count(old)}x in {fn}: {old!r}")
            open(p, "w", encoding="utf-8").write(s.replace(old, new))


if __name__ == "__main__":
    main()
