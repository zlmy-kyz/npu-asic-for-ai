// cdc_fifo.sv (soc_v1 spec v0.4) : FIFO from w_clk to r_clk, 2**AW words, first in first out.
// The word goes into distributed RAM, the read side has a register behind it (r_data, r_valid).
// Each side counts in gray code and the counter goes through synchronisers: the other side sees
// either the old or the new count. An old count only makes the FIFO look fuller to the writer and
// emptier to the reader than it is.
// A word is read with the 4th edge of r_clk after it was written or later, so it has at least 3
// periods of r_clk to get from the RAM to r_data.
// Both resets have to be active at the same time once, in any order; see npu_cdc.
module cdc_fifo #(
  parameter int W  = 64,
  parameter int AW = 4
)(
  input  logic         w_clk,
  input  logic         w_rst_n,
  input  logic         w_valid,
  output logic         w_ready,
  input  logic [W-1:0] w_data,
  input  logic         r_clk,
  input  logic         r_rst_n,
  output logic         r_valid,
  input  logic         r_ready,
  output logic [W-1:0] r_data
);
  (* ram_style = "distributed" *) logic [W-1:0] mem [2**AW];
  logic [AW:0] w_cnt, w_next, w_seen;               // one bit more than the address: full and empty differ
  logic [AW:0] r_cnt, r_next, r_seen;               // w_seen: r_gray seen from w_clk; r_seen: w_gray seen from r_clk
  // keep: the top bit is the same as in the binary counter and would be merged with it; the
  // constraints find the registers by name
  (* keep = "true" *) logic [AW:0] w_gray, r_gray;
  logic        w_full, push, pop;

  function automatic logic [AW:0] gray(input logic [AW:0] x);
    return x ^ (x >> 1);
  endfunction

  // ---- write side ----
  assign w_ready = !w_full;
  assign push    = w_valid && w_ready;
  assign w_next  = w_cnt + (AW+1)'(push);
  always_ff @(posedge w_clk or negedge w_rst_n)
    if (!w_rst_n) begin
      w_cnt  <= '0;
      w_gray <= '0;
      w_full <= 1'b0;
    end else begin
      w_cnt  <= w_next;
      w_gray <= gray(w_next);
      w_full <= gray(w_next) == {~w_seen[AW:AW-1], w_seen[AW-2:0]};      // 2**AW apart: in gray code the top two bits differ
    end
  always_ff @(posedge w_clk)
    if (push) mem[w_cnt[AW-1:0]] <= w_data;
  cdc_sync #(.W(AW+1)) u_r2w (.clk(w_clk), .rst_n(w_rst_n), .d(r_gray), .q(w_seen));

  // ---- read side ----
  cdc_sync #(.W(AW+1)) u_w2r (.clk(r_clk), .rst_n(r_rst_n), .d(w_gray), .q(r_seen));
  assign pop    = r_gray != r_seen && (!r_valid || r_ready);
  assign r_next = r_cnt + (AW+1)'(pop);
  always_ff @(posedge r_clk or negedge r_rst_n)
    if (!r_rst_n) begin
      r_cnt   <= '0;
      r_gray  <= '0;
      r_valid <= 1'b0;
    end else begin
      r_cnt   <= r_next;
      r_gray  <= gray(r_next);
      r_valid <= pop || (r_valid && !r_ready);
    end
  always_ff @(posedge r_clk)
    if (pop) r_data <= mem[r_cnt[AW-1:0]];
endmodule
