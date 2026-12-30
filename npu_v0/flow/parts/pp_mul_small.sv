// pp_mul_small.sv : measuring copy of the small multiplier of
// npu_v0/rtl/pp_lane.sv (small7 * m_in, up to and including sp8). Not used by
// the design; the lines are the same as in pp_lane.sv.
module pp_mul_small (
  input  logic               clk,
  input  logic signed [8:0]  small7,
  input  logic        [30:0] m_in,
  output logic signed [29:0] sp8
);
  logic signed [31:0] m_in_s;
  logic signed [39:0] sp;
  assign m_in_s = {1'b0, m_in};
  assign sp     = small7 * m_in_s;
  always_ff @(posedge clk) sp8 <= sp[39:10];
  wire unused_ok = &{1'b0, sp[9:0]};
endmodule
