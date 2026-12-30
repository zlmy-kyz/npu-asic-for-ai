// pp_lane_rest.sv : measuring copy of npu_v0/rtl/pp_lane.sv with both multipliers
// (x1 * m1 .. p3, small7 * m_in .. sp8) cut out. Not used by the design.
module pp_lane_rest (
  input  logic               clk,
  // stage 1: what goes in; at most one of the three is 1
  input  logic               go_row,        // out_c is a row of the array
  input  logic               go_pool,       // pool_x is a finished sum
  input  logic               go_sum,        // second pass: A + B
  input  logic signed [31:0] out_c,
  input  logic signed [31:0] pool_x,
  input  logic signed [31:0] bias,
  input  logic        [4:0]  e4,            // right shift, together with hi4
  input  logic signed [7:0]  zp5,           // together with y5
  input  logic signed [7:0]  lo5,
  input  logic signed [7:0]  hi5,
  // shortcut
  input  logic signed [7:0]  old,           // old value, together with q
  input  logic               old_big,       // the old values have the larger scale
  input  logic signed [7:0]  zp_new,
  input  logic signed [7:0]  zp_old,
  input  logic        [4:0]  s_in,
  output logic signed [7:0]  q,
  // cut: the two multipliers are outside
  output logic signed [31:0] x1,
  input  logic signed [32:0] p3,
  output logic signed [8:0]  small7,
  input  logic signed [29:0] sp8
);

  function automatic logic signed [31:0] round_shift(input logic signed [31:0] v, input logic [4:0] e);
    logic signed [32:0] s;
    s = 33'(v) + $signed((33'd1 << e) >> 1) - $signed({32'd0, v[31] && e != 5'd0});
    return 32'(s >>> e);
  endfunction

  logic signed [8:0]  big10;
  logic signed [28:0] b10;

  // ---- 1: add the bias, or the two shortcut inputs ----
  logic signed [31:0] sum_a, op_a, op_b;
  assign sum_a = {{4{big10[8]}}, big10, 19'd0};              // the larger scale is exactly 1/2
  assign op_a  = (go_row ? out_c : '0) | (go_pool ? pool_x : '0) | (go_sum ? sum_a : '0);
  assign op_b  = go_sum ? 32'(b10) : bias;
  always_ff @(posedge clk) x1 <= op_a + op_b;

  // ---- 4, 5: the two roundings ----
  logic signed [31:0] hi4, y5;
  always_ff @(posedge clk) begin
    hi4 <= p3[32:1] + {31'd0, p3[0]};
    y5  <= round_shift(hi4, e4);
  end

  // ---- 6: zero point, range ----
  logic signed [32:0] z;
  assign z = 33'(y5) + 33'(zp5);
  always_ff @(posedge clk)
    if      (z < 33'(lo5)) q <= lo5;
    else if (z > 33'(hi5)) q <= hi5;
    else                   q <= z[7:0];

  // ---- shortcut, 7 .. 10: q and the old value on the scale of stage 1 ----
  logic signed [8:0]  d_new, d_old, big7, big8, big9;
  logic signed [28:0] r9;
  assign d_new  = 9'(q)   - 9'(zp_new);
  assign d_old  = 9'(old) - 9'(zp_old);
  always_ff @(posedge clk) begin
    big7   <= old_big ? d_old : d_new;
    small7 <= old_big ? d_new : d_old;
    r9     <= sp8[29:1] + {28'd0, sp8[0]};
    b10    <= 29'(round_shift(32'(r9), s_in));
    big8   <= big7;
    big9   <= big8;
    big10  <= big9;
  end

endmodule
