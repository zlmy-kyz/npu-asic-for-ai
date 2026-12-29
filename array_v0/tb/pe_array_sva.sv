// pe_array_sva.sv : simulation-only checks, attached with bind so that the
// synthesised RTL in rtl/ contains no test code. Failures are counted (and the
// first one of each checker printed) instead of stopping the simulation: the
// testbench requires 0 failures, except A9, which breaks the rule on purpose.
// All checkers start with the first reset: before it the registers are random.
// A new register that has to be reset must be added to checker 3.

// 1. two in_last must be at least 3N-2 cycles apart
module gap_sva #(
  parameter int N = 8
)(
  input logic clk, rst_n, in_valid, in_last
);
  localparam int MIN_GAP = 3*N - 2;
  int since = MIN_GAP;  // cycles since the previous in_last, saturating
  int err   = 0;
  bit armed = 1'b0;
  always @(posedge clk) begin
    if (!rst_n) begin
      armed <= 1'b1;
      since <= MIN_GAP;
    end else if (armed && in_valid && in_last) begin
      since <= 1;
      a_gap: assert (since >= MIN_GAP) else begin
        err <= err + 1;
        if (err == 0) $display("SVA gap: in_last after %0d cycles, minimum is %0d (%m)", since, MIN_GAP);
      end
    end else if (since < MIN_GAP) since <= since + 1;
  end
endmodule

// 2. the shadow register is never loaded and shifted in the same cycle
module load_drain_sva (
  input logic clk, rst_n, last_q, drain
);
  int err = 0;
  bit armed = 1'b0;
  always @(posedge clk) if (!rst_n) armed <= 1'b1;
  else if (armed) begin
    a_load_drain: assert (!(last_q && drain)) else begin
      err <= err + 1;
      if (err == 0) $display("SVA load/drain: last_q and drain both 1 (%m)");
    end
  end
endmodule

// 3. in the cycle after a reset cycle every register with a reset is 0. A missing
// reset of a control register mostly does not show on the ports, because the
// first term of the next block loads acc again.
module reset_sva #(
  parameter int W = 1
)(
  input logic clk, rst_n,
  input logic [W-1:0] q
);
  int err = 0;
  bit after_rst = 1'b0;
  always @(posedge clk) begin
    after_rst <= !rst_n;
    if (after_rst) begin
      a_reset: assert (q == '0) else begin
        err <= err + 1;
        if (err == 0) $display("SVA reset: registers are %b after a reset (%m)", q);
      end
    end
  end
endmodule

// the same for the unpacked stages of a skew_dly_rst
module skew_reset_sva #(
  parameter int W = 1,
  parameter int D = 1
)(
  input logic clk, rst_n,
  input logic [W-1:0] r [D]
);
  logic [D-1:0][W-1:0] q;
  for (genvar k = 0; k < D; k++) begin : g_pack
    assign q[k] = r[k];
  end
  reset_sva #(.W(W*D)) u_chk (.clk, .rst_n, .q);
endmodule

bind pe_array gap_sva #(.N(N))  u_gap_sva (.clk, .rst_n, .in_valid, .in_last);
bind pe_os    load_drain_sva    u_ld_sva  (.clk, .rst_n, .last_q, .drain);
bind pe_array     reset_sva #(.W(3)) u_rst_sva (.clk, .rst_n, .q({valid_q, first_q, last_q}));
`ifdef ACC_NOT_RESET    // rtl_var/noreset has no acc reset on purpose
bind pe_os        reset_sva #(.W(4)) u_rst_sva (.clk, .rst_n, .q({en_out, clr_out, last_out, last_q}));
`else
bind pe_os        reset_sva #(.W(4 + AW)) u_rst_sva (.clk, .rst_n, .q({en_out, clr_out, last_out, last_q, acc}));
`endif
bind drain_ctrl   reset_sva #(.W(2*N + 2 + $clog2(N))) u_rst_sva (.clk, .rst_n, .q({dly, drain, out_valid, out_row}));
bind skew_dly_rst skew_reset_sva #(.W(W), .D(D)) u_rst_sva (.clk, .rst_n, .r);
