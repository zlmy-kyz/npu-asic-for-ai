// pe_array_sva.sv : simulation-only checks, attached with bind so that the
// synthesised RTL in rtl/ contains no test code. Failures are counted (and the
// first one of each checker printed) instead of stopping the simulation: the
// testbench requires 0 failures, except A9, which breaks the rule on purpose.
// Both checkers start with the first reset: before it the registers are random.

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

bind pe_array gap_sva #(.N(N))  u_gap_sva (.clk, .rst_n, .in_valid, .in_last);
bind pe_os    load_drain_sva    u_ld_sva  (.clk, .rst_n, .last_q, .drain);
