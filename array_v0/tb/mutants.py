"""Make deliberately wrong versions of the RTL; every one must be caught.

usage: mutants.py <rtl_dir> <out_dir>   -> <out_dir>/<mutant>/*.sv
       mutants.py --list

The mutants are edits of the current RTL, not copies kept in the repo, so they
cannot go stale. An edit that no longer matches exactly once is an error.
"""
import os
import shutil
import sys

# name: (what is wrong, [(file, old text, new text), ...])
MUTANTS = {
    # ---- the five of the spec ----
    "m1_skew_row_short": ("row N-1 (a and control) is skewed one cycle too little", [
        ("pe_array.sv", "skew_dly     #(.W(DW), .D(i)) u_a ", "skew_dly     #(.W(DW), .D(i == N-1 ? i-1 : i)) u_a "),
        ("pe_array.sv", "skew_dly_rst #(.W(3),  .D(i)) u_ctl", "skew_dly_rst #(.W(3),  .D(i == N-1 ? i-1 : i)) u_ctl")]),
    "m2_last_not_forwarded": ("last does not move to the right", [
        ("pe_array.sv", ".last_in (ctl_l[i][j][2])", ".last_in (j == 0 ? ctl_l[i][j][2] : 1'b0)")]),
    "m3_sh_from_adder": ("sh loads the adder output instead of acc, load cycle unchanged", [
        ("pe_os.sv", "sh <= acc;", "sh <= en_out ? (clr_out ? prod_ext : acc + prod_ext) : acc;")]),
    "m4_row_order": ("rows are labelled in the opposite order", [
        ("pe_array.sv", ".drain, .out_valid, .out_row\n  );",
         ".drain, .out_valid, .out_row(row_i)\n  );\n  logic [$clog2(N)-1:0] row_i;\n"
         "  assign out_row = ($clog2(N))'(N - 1) - row_i;")]),
    "m5_drain_one_more": ("drain lasts one cycle longer at the end", [
        ("drain_ctrl.sv", "drain     <= (out_row != RW'(1));", "drain     <= 1'b1;"),
        ("drain_ctrl.sv", "        out_valid <= 1'b0;\n      end\n", "        out_valid <= 1'b0;\n        drain     <= 1'b0;\n      end\n")]),
    # ---- extra ----
    "m6_delay_line_not_reset": ("a reset does not drop the pending read-out", [
        ("drain_ctrl.sv", "dly       <= '0;", "dly       <= {dly[2*N-2:0], last_i};")]),
    "m7_flags_not_gated": ("in_last / in_first count although in_valid = 0", [
        ("pe_array.sv", "{last_q & valid_q, first_q & valid_q, valid_q}", "{last_q, first_q, valid_q}")]),
    "m8_readout_one_late": ("2N+1 delay stages in front of out_valid instead of 2N", [
        ("drain_ctrl.sv", "assign start = dly[2*N-1];", "always_ff @(posedge clk) start <= rst_n & dly[2*N-1];")]),
    # ---- missing resets that do not show on the ports: only the reset assertions see them ----
    "m9_skew_ctl_not_reset": ("the skewed control bits are not reset (all stages but the first)", [
        ("skew_dly_rst.sv", "r[k] <= rst_n ? r[k-1] : '0;", "r[k] <= r[k-1];")]),
    "m10_valid_q_not_reset": ("in_valid of the reset cycle gets into the array", [
        ("pe_array.sv", "      valid_q <= 1'b0;", "      valid_q <= in_valid;")]),
    "m11_en_out_not_reset": ("en of the PE is not reset", [
        ("pe_os.sv", "      en_out  <= 1'b0;", "      en_out  <= en_in;")]),
    "m12_last_out_not_reset": ("last of the PE is not reset", [
        ("pe_os.sv", "      last_out <= 1'b0;", "      last_out <= last_in;")]),
    "m13_acc_not_reset": ("acc is not reset", [
        ("pe_os.sv", "if (!rst_n)      acc <= '0;                                  // acc reset\n    else if (en_out)", "if (en_out)")]),
}


def main():
    if sys.argv[1:] == ["--list"]:
        print("\n".join(MUTANTS))
        return
    rtl, out = sys.argv[1:]
    for name, (_, edits) in MUTANTS.items():
        d = os.path.join(out, name)
        shutil.copytree(rtl, d)
        for fn, old, new in edits:
            p = os.path.join(d, fn)
            s = open(p, encoding="utf-8").read()
            if s.count(old) != 1:
                sys.exit(f"{name}: pattern found {s.count(old)}x in {fn}: {old!r}")
            open(p, "w", encoding="utf-8").write(s.replace(old, new))


if __name__ == "__main__":
    main()
