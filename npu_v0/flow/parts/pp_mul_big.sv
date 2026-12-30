// pp_mul_big.sv : measuring copy of the big multiplier of npu_v0/rtl/pp_lane.sv
// (x1 * m1, stages 2 and 3, up to and including p_lo2, p_hi2, p3). Not used by
// the design; the lines are the same as in pp_lane.sv.
module pp_mul_big (
  input  logic               clk,
  input  logic signed [31:0] x1,
  input  logic        [30:0] m1,
  output logic signed [32:0] p3
);
  logic signed [16:0] m_lo;
  logic signed [15:0] m_hi;
  logic signed [48:0] p_lo2;
  logic signed [47:0] p_hi2;
  logic signed [63:0] p;
  assign m_lo = {1'b0, m1[15:0]};
  assign m_hi = {1'b0, m1[30:16]};
  assign p    = 64'(p_lo2) + {p_hi2, 16'd0};
  always_ff @(posedge clk) begin
    p_lo2 <= x1 * m_lo;
    p_hi2 <= x1 * m_hi;
    p3    <= p[62:30];
  end
  wire unused_ok = &{1'b0, p[63], p[29:0]};
endmodule
