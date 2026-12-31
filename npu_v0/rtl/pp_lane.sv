// pp_lane.sv (npu_v0 spec v0.8) : post-processing, data path of one lane: column j
// in one cycle, column j + 4 in the next.
//   first pass   x = out_c + bias,  y = x * m / 2^(31+e),  q = clamp(y + zp)
//   second pass  x = A + B, the two shortcut inputs on a common scale; same path
// Rounding as in the reference kernels of TFLite, two steps:
//   hi = (x * m + 2^30) >> 31                 to the nearest, a half goes up
//   y  = (hi + 2^(e-1) - (hi < 0)) >> e       to the nearest, a half goes away from 0
// Registers are named after the stage they end: x1 .. y5, q; big7 .. b10 for the
// shortcut. Between q and stage 7 a result waits 6 cycles, until the first pass of
// the whole block is through stage 1. All control is in npu_pp.
module pp_lane (
  input  logic               clk,
  // stage 1: what goes in; at most one of the three is 1
  input  logic               go_row,        // out_c is from a row of the array
  input  logic               go_pool,       // pool_x is a finished sum
  input  logic               go_sum,        // second pass: A + B
  input  logic signed [31:0] out_c,
  input  logic signed [31:0] pool_x,
  input  logic signed [31:0] bias,
  input  logic        [30:0] m1,            // multiplier, together with x1
  input  logic        [4:0]  e4,            // right shift, together with hi4
  input  logic signed [7:0]  zp5,           // together with y5
  input  logic signed [7:0]  lo5,
  input  logic signed [7:0]  hi5,
  // shortcut
  input  logic signed [7:0]  old,           // old value, together with the result behind the wait
  input  logic               old_big,       // the old values have the larger scale
  input  logic signed [7:0]  zp_new,
  input  logic signed [7:0]  zp_old,
  input  logic        [30:0] m_in,
  input  logic        [4:0]  s_in,
  output logic signed [7:0]  q
);

  function automatic logic signed [31:0] round_shift(input logic signed [31:0] v, input logic [4:0] e);
    logic signed [32:0] s;
    s = 33'(v) + $signed((33'd1 << e) >> 1) - $signed({32'd0, v[31] && e != 5'd0});
    return 32'(s >>> e);
  endfunction

  logic signed [8:0]  big10;
  logic signed [28:0] b10;

  // ---- 1: add the bias, or the two shortcut inputs ----
  logic signed [31:0] x1, sum_a, op_a, op_b;
  assign sum_a = {{4{big10[8]}}, big10, 19'd0};              // the larger scale is exactly 1/2
  assign op_a  = (go_row ? out_c : '0) | (go_pool ? pool_x : '0) | (go_sum ? sum_a : '0);
  assign op_b  = go_sum ? 32'(b10) : bias;
  always_ff @(posedge clk) x1 <= op_a + op_b;

  // ---- 2, 3: multiply; only bits 30 and up of the product are needed ----
  logic signed [16:0] m_lo;
  logic signed [15:0] m_hi;
  logic signed [48:0] p_lo2;
  logic signed [47:0] p_hi2;
  logic signed [63:0] p;
  logic signed [32:0] p3;                                    // product >> 30
  assign m_lo = {1'b0, m1[15:0]};
  assign m_hi = {1'b0, m1[30:16]};
  assign p    = 64'(p_lo2) + {p_hi2, 16'd0};
  always_ff @(posedge clk) begin
    p_lo2 <= x1 * m_lo;
    p_hi2 <= x1 * m_hi;
    p3    <= p[62:30];
  end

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

  // ---- shortcut: wait, then 7 .. 10: q and the old value on the scale of stage 1 ----
  logic [5:0][7:0]    q_wait;
  logic signed [8:0]  d_new, d_old, big7, big8, big9, small7;
  logic signed [31:0] m_in_s;
  logic signed [39:0] sp;
  logic signed [29:0] sp8;                                   // product >> 10
  logic signed [28:0] r9;
  assign d_new  = 9'($signed(q_wait[5])) - 9'(zp_new);
  assign d_old  = 9'(old) - 9'(zp_old);
  assign m_in_s = {1'b0, m_in};
  assign sp     = small7 * m_in_s;
  always_ff @(posedge clk) begin
    q_wait <= {q_wait[4:0], q};
    big7   <= old_big ? d_old : d_new;
    small7 <= old_big ? d_new : d_old;
    sp8    <= sp[39:10];
    r9     <= sp8[29:1] + {28'd0, sp8[0]};
    b10    <= 29'(round_shift(32'(r9), s_in));
    big8   <= big7;
    big9   <= big8;
    big10  <= big9;
  end

  wire unused_ok = &{1'b0, p[63], p[29:0], sp[9:0]};

endmodule
