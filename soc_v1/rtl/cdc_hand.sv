// cdc_hand.sv (soc_v1 spec v0.4) : one word from s_clk to d_clk, and one word back with the answer.
//   s: s_valid/s_ready as usual. Then s_done for one cycle when the other side has taken the word;
//      s_ret is the word that came back, it stays until the next s_done.
//   d: d_valid/d_ready as usual, d_ret is taken together with d_valid && d_ready.
// One word at a time: s_ready is low from taking a word up to s_done. With d_ready = 1, d_valid is
// exactly one cycle per word, so a pulse goes across as a pulse.
//
// Only the two toggles go through synchronisers. The data registers change together with their
// toggle and stand still until the answer is back. The other side sees the toggle after 3 edges and
// takes the data with the 4th, so the data has at least 3 periods of the receiving clock to arrive.
// Both resets have to be active at the same time once, in any order; see npu_cdc.
module cdc_hand #(
  parameter int W  = 32,
  parameter int RW = 1
)(
  input  logic          s_clk,
  input  logic          s_rst_n,
  input  logic          s_valid,
  output logic          s_ready,
  input  logic [W-1:0]  s_data,
  output logic          s_done,
  (* extract_enable = "yes" *) output logic [RW-1:0] s_ret,        // with a clock enable, also when it is one bit
  input  logic          d_clk,
  input  logic          d_rst_n,
  output logic          d_valid,
  input  logic          d_ready,
  (* extract_enable = "yes" *) output logic [W-1:0]  d_data,       // only: report_cdc knows this kind of crossing
  input  logic [RW-1:0] d_ret
);
  logic          s_tog, s_ack, s_busy, s_back;      // s_ack: d_tog, seen from s_clk
  logic          d_tog, d_req;                      // d_req: s_tog, seen from d_clk
  logic [W-1:0]  s_hold;                            // cross to the other clock without synchroniser
  logic [RW-1:0] d_hold;

  // ---- sender ----
  assign s_ready = !s_busy;
  assign s_back  = s_busy && s_ack == s_tog;
  always_ff @(posedge s_clk or negedge s_rst_n)
    if (!s_rst_n) begin
      s_tog  <= 1'b0;
      s_busy <= 1'b0;
      s_done <= 1'b0;
    end else begin
      s_done <= s_back;
      if (s_valid && s_ready) begin
        s_tog  <= !s_tog;
        s_busy <= 1'b1;
      end else if (s_back) s_busy <= 1'b0;
    end
  always_ff @(posedge s_clk) begin
    if (s_valid && s_ready) s_hold <= s_data;
    if (s_back)             s_ret  <= d_hold;
  end
  cdc_sync u_ack (.clk(s_clk), .rst_n(s_rst_n), .d(d_tog), .q(s_ack));

  // ---- receiver ----
  cdc_sync u_req (.clk(d_clk), .rst_n(d_rst_n), .d(s_tog), .q(d_req));
  always_ff @(posedge d_clk or negedge d_rst_n)
    if (!d_rst_n) begin
      d_tog   <= 1'b0;
      d_valid <= 1'b0;
    end else if (d_valid) begin
      if (d_ready) begin
        d_tog   <= !d_tog;
        d_valid <= 1'b0;
      end
    end else if (d_req != d_tog) d_valid <= 1'b1;
  always_ff @(posedge d_clk) begin
    if (!d_valid && d_req != d_tog) d_data <= s_hold;
    if (d_valid && d_ready)         d_hold <= d_ret;
  end
endmodule
