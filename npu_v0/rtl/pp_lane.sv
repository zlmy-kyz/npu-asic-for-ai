// pp_lane.sv (npu_v0 spec v0.11) : post-processing, data path of one lane: column j
// in one cycle, column j + 4 in the next.
//   first pass   x = out_c + bias,  y = x * m / 2^(31+e),  q = clamp(y + zp)
//   second pass  x = A + B, the two shortcut inputs on a common scale; same path
// Rounding as in the reference kernels of TFLite, two steps:
//   hi = (x * m + 2^30) >> 31                 to the nearest, a half goes up
//   y  = (hi + 2^(e-1) - (hi < 0)) >> e       to the nearest, a half goes away from 0
// Registers are named after the stage they end: a0 .. y5, q; big7 .. b10 for the
// shortcut. Between q and stage 7 a result waits 5 cycles, until the first pass of
// the whole block is through stage 0. All control is in npu_pp.
// No stage has more than one long carry chain. The multiplications first add their
// rows without carries (three numbers become two), the only real addition comes at
// the end and rounds as well.
module pp_lane (
  input  logic               clk,
  // stage 0: what goes in; at most one of the three is 1
  input  logic               go_row,        // out_c is from a row of the array
  input  logic               go_pool,       // pool_x is a finished sum
  input  logic               go_sum,        // second pass: A + B
  input  logic signed [31:0] out_c,
  input  logic signed [31:0] pool_x,
  input  logic signed [31:0] bias,
  input  logic        [30:0] m1_d,          // multiplier, one cycle before x1
  input  logic        [4:0]  e4_d,          // right shift, one cycle before hi4
  input  logic signed [31:0] rnd4,          // 2^(e4-1), 0 for e4 = 0, together with hi4
  input  logic signed [7:0]  zp5,           // together with y5
  input  logic signed [7:0]  lo5,
  input  logic signed [7:0]  hi5,
  input  logic signed [8:0]  lo5_z,         // lo5 - zp5
  input  logic signed [8:0]  hi5_z,         // hi5 - zp5
  // shortcut
  input  logic signed [7:0]  old,           // old value, together with the result behind the wait
  input  logic               old_big,       // the old values have the larger scale
  input  logic signed [7:0]  zp_new,
  input  logic signed [7:0]  zp_old,
  input  logic        [30:0] m_in_d,        // constant during a layer, like the next two
  input  logic        [4:0]  s_in_d,
  input  logic signed [31:0] rnd_in,        // 2^(s_in-1), 0 for s_in = 0
  output logic signed [7:0]  q
);

  // rnd = 2^(e-1), 0 for e = 0
  function automatic logic signed [31:0] round_shift(input logic signed [31:0] v, rnd, input logic [4:0] e);
    logic signed [32:0] s;
    s = 33'(v) + 33'(rnd) - $signed({32'd0, v[31] && e != 5'd0});
    return 32'(s >>> e);
  endfunction

  // {c, s}: two numbers with the same sum as the three (four, eight) that go in, mod 2^64
  function automatic logic [127:0] csa(input logic [63:0] a, b, c);
    return {((a & b) | (a & c) | (b & c)) << 1, a ^ b ^ c};
  endfunction
  function automatic logic [127:0] csa4(input logic [63:0] a, b, c, d);
    logic [63:0] s0, c0;
    {c0, s0} = csa(a, b, c);
    return csa(c0, s0, d);
  endfunction
  function automatic logic [127:0] csa8(input logic [7:0][63:0] r);
    logic [63:0] s0, c0, s1, c1, s2, c2, s3, c3;
    {c0, s0} = csa(r[0], r[1], r[2]);
    {c1, s1} = csa(r[3], r[4], r[5]);
    {c2, s2} = csa(s0, c0, s1);
    {c3, s3} = csa(c1, r[6], r[7]);
    return csa4(s2, c2, s3, c3);
  endfunction

  // ---- own copies of what drives many gates in every lane; synthesis must not merge them ----
  logic [30:0] m1, m_in;
  logic [4:0]  e4, s_in;
  always_ff @(posedge clk) begin
    m1   <= m1_d;
    e4   <= e4_d;
    m_in <= m_in_d;
    s_in <= s_in_d;
  end

  logic signed [8:0]  big10;
  logic signed [28:0] b10;

  // ---- 0, 1: choose, then add: the bias, or the two shortcut inputs ----
  logic signed [31:0] a0, b0, x1, sum_a;
  assign sum_a = {{4{big10[8]}}, big10, 19'd0};              // the larger scale is exactly 1/2
  always_ff @(posedge clk) begin
    a0 <= (go_row ? out_c : '0) | (go_pool ? pool_x : '0) | (go_sum ? sum_a : '0);
    b0 <= go_sum ? 32'(b10) : bias;
    x1 <= a0 + b0;
  end

  // ---- 2, 3, 4: x1 * m1 + 2^30 ----
  // x1 = xu - 2^31 with xu >= 0, so the rows need no sign bits: xu once per bit of m1,
  // and - 2^31 * m1 = (~m1 << 31) + 2^31 with ones above, mod 2^64, as the 32nd row.
  // 2: 8 rows of one byte of m1 -> 2.   3: these 8 and the constants -> 2.   4: add.
  logic [31:0]           xu;
  logic [3:0][7:0][63:0] rows;                               // rows[g] stands 8 * g bits further left
  logic [3:0][63:0]      s2_d, c2_d;
  logic [3:0][39:0]      s2, c2;
  logic [63:0]           s3_8, c3_8, s3, c3, p4;
  assign xu = {~x1[31], x1[30:0]};
  always_comb begin
    for (int i = 0; i < 32; i++) rows[i / 8][i % 8] = i < 31 && m1[i % 31] ? 64'(xu) << (i % 8) : '0;
    rows[3][7] = {24'd0, 2'b11, ~m1, 7'd0};
    for (int g = 0; g < 4; g++) {c2_d[g], s2_d[g]} = csa8(rows[g]);
  end
  assign {c3_8, s3_8} = csa8({64'(c2[3]) << 24, 64'(s2[3]) << 24, 64'(c2[2]) << 16, 64'(s2[2]) << 16,
                              64'(c2[1]) << 8,  64'(s2[1]) << 8,  64'(c2[0]),       64'(s2[0])});
  assign p4 = s3 + c3;
  always_ff @(posedge clk) begin
    for (int g = 0; g < 4; g++) {c2[g], s2[g]} <= {c2_d[g][39:0], s2_d[g][39:0]};
    {c3, s3} <= csa(c3_8, s3_8, 64'hC000_0000);              // 2^30 to round, 2^31 of the last row
  end

  // ---- 5: the second rounding ----
  logic signed [31:0] hi4, y5;
  always_ff @(posedge clk) begin
    hi4 <= p4[62:31];
    y5  <= round_shift(hi4, rnd4, e4);
  end

  // ---- 6: range, zero point ----
  always_ff @(posedge clk)
    if      (y5 < 32'(lo5_z)) q <= lo5;
    else if (y5 > 32'(hi5_z)) q <= hi5;
    else                      q <= y5[7:0] + zp5;

  // ---- shortcut: wait, then 7 .. 10: q and the old value on the scale of stage 0 ----
  // small7 * m_in + 2^10 like above: bits 0 .. 7 of small7 give a row each, bit 8 counts
  // - 2^8 * m_in = (~m_in << 8) + 2^8 with a one above, mod 2^40.
  logic [4:0][7:0]    q_wait;
  logic signed [8:0]  d_new, d_old, big7, big8, big9, small7;
  logic [7:0][63:0]   rows_s;
  logic [63:0]        s8_8, c8_8, s8_d, c8_d, s9, c9;
  logic [39:0]        s8, c8, p9;
  logic               neg8;
  logic signed [28:0] r9;
  assign d_new = 9'($signed(q_wait[4])) - 9'(zp_new);
  assign d_old = 9'(old) - 9'(zp_old);
  always_comb
    for (int i = 0; i < 8; i++) rows_s[i] = small7[i] ? 64'(m_in) << i : '0;
  assign {c8_8, s8_8} = csa8(rows_s);
  assign {c8_d, s8_d} = csa(c8_8, s8_8, small7[8] ? {24'd0, 1'b1, ~m_in, 8'd0} : '0);
  assign {c9, s9}     = csa(64'(c8), 64'(s8), {53'd0, 1'b1, 1'b0, neg8, 8'd0});    // 2^10 to round
  assign p9           = s9[39:0] + c9[39:0];
  always_ff @(posedge clk) begin
    q_wait <= {q_wait[3:0], q};
    big7   <= old_big ? d_old : d_new;
    small7 <= old_big ? d_new : d_old;
    {c8, s8, neg8} <= {c8_d[39:0], s8_d[39:0], small7[8]};
    r9     <= p9[39:11];
    b10    <= 29'(round_shift(32'(r9), rnd_in, s_in));
    big8   <= big7;
    big9   <= big8;
    big10  <= big9;
  end

  // above bit 39 the sums of a group are 0, or do not count
  logic [7:0][23:0] above;
  always_comb for (int g = 0; g < 4; g++) above[2 * g +: 2] = {c2_d[g][63:40], s2_d[g][63:40]};
  wire unused_ok = &{1'b0, p4[63], p4[30:0], p9[10:0], s8_d[63:40], c8_d[63:40], s9[63:40], c9[63:40], above};

endmodule
