// npu_pp.sv (npu_v0 spec v0.11) : post-processing, 4 columns side by side.
//   - 32-bit rows of the array -> 8 bits, bias / multiplier / shift per channel
//   - adds the shortcut (cfg_add): second pass through the same 4 multipliers
//   - average over a whole map (cfg_pool), one value per channel
// A row goes through the lanes in two halves, columns 0..3 first. The array sends the
// 8 rows of a block in 8 cycles, so up to 4 rows wait in a queue. t = first row of a
// block on out_c; row n of the block, n = 0 .. 7,
//   enters stage 0 in t+2n and t+2n+1, is written in t+2n+8;
//   with shortcut: the old word is asked for in t+2n+7 and must be on pr_rdata in
//   t+2n+11, the second pass enters in t+2n+16 and t+2n+17, is written in t+2n+24.
// The last word of a channel on pr_rdata in cycle r gives the average in r+10.
// Blocks with shortcut must be 32 cycles apart: the two passes of a block fill them
// completely. That, and that the rows come as 7 .. 0, is not checked here but in
// simulation, tb/npu_pp_sva.sv.
// cfg_* must not change between the first row of a layer and its last write.
module npu_pp (
  input  logic              clk,
  input  logic              rst_n,          // synchronous, active low
  // from the array
  input  logic              out_valid,
  input  logic [2:0]        out_row,        // always 7 .. 0, only looked at in simulation
  input  logic [7:0][31:0]  out_c,
  // parameters of a slice: 9 words, 8 biases, 8 multipliers, 8 shifts
  input  logic              par_we,         // in_a is a parameter word
  input  logic [63:0]       in_a,
  // settings of the layer
  input  logic              cfg_pool,
  input  logic              cfg_add,
  input  logic              cfg_old_big,
  input  logic [11:0]       cfg_ch_step,    // words per channel, pooling
  input  logic [7:0]        cfg_zp_out,
  input  logic [7:0]        cfg_lo,
  input  logic [7:0]        cfg_hi,
  input  logic [7:0]        cfg_zp_old,
  input  logic [7:0]        cfg_zp_sum,
  input  logic [7:0]        cfg_sum_lo,
  input  logic [7:0]        cfg_sum_hi,
  input  logic [30:0]       cfg_m_in,
  input  logic [30:0]       cfg_m_sum,
  input  logic [4:0]        cfg_s_in,
  input  logic [4:0]        cfg_s_sum,
  // activation words from the buffer: old values, or the map to average
  output logic              sr_req,         // read the next old word
  input  logic              pr_rvalid,
  input  logic [63:0]       pr_rdata,
  // results to the buffer
  output logic              pw_valid,
  output logic [7:0][7:0]   pw_data
);

  // ---- parameters of the slice that is worked on ----
  logic [3:0]        par_n;                 // number of the next word
  logic [7:0][31:0]  bias;
  logic [7:0][30:0]  mult;
  logic [7:0][4:0]   shift;
  always_ff @(posedge clk) begin
    if (!rst_n)      par_n <= '0;
    else if (par_we) par_n <= par_n == 4'd8 ? '0 : par_n + 4'd1;
    for (int i = 0; i < 8; i++) begin
      if (par_we && par_n == 4'(i / 2))     bias[i]  <= in_a[32 * (i % 2) +: 32];
      if (par_we && par_n == 4'(4 + i / 2)) mult[i]  <= in_a[32 * (i % 2) +: 31];
      if (par_we && par_n == 4'd8)          shift[i] <= in_a[8 * i +: 5];
    end
  end

  // ---- average: 8 pixels a cycle, one sum per channel ----
  logic [11:0]        pool_n;               // words of this channel so far
  logic               pool_in, pool_end, pool_v1, pool_first1, pool_end1, pool_go, pool_go1;
  logic signed [10:0] pool_8, pool_81;
  logic signed [23:0] pool_sum;
  assign pool_in  = cfg_pool && pr_rvalid;
  assign pool_end = pool_n == cfg_ch_step - 12'd1;
  always_comb begin
    pool_8 = '0;
    for (int i = 0; i < 8; i++) pool_8 += 11'($signed(pr_rdata[8 * i +: 8]));
  end
  always_ff @(posedge clk) begin
    if (!rst_n) begin
      pool_n  <= '0;
      pool_v1 <= 1'b0;
      {pool_go, pool_go1} <= '0;
    end else begin
      if (pool_in) pool_n <= pool_end ? '0 : pool_n + 12'd1;
      pool_v1 <= pool_in;
      pool_go  <= pool_v1 && pool_end1;     // pool_sum is complete
      pool_go1 <= pool_go;                  // the other half of the word, all 0
    end
    pool_81     <= pool_8;
    pool_first1 <= pool_n == '0;
    pool_end1   <= pool_end;
    if (pool_v1) pool_sum <= 24'(pool_81) + (pool_first1 ? '0 : pool_sum);
  end

  // ---- rows that wait: entry 0 is in work, the used ones are always the lowest ----
  logic [3:0]            qv, keep;          // entry is used; is still used after the pop
  logic [3:0][7:0][31:0] queue, queue_up;
  logic                  half, pop;         // columns 4..7 are in stage 0; the row is done
  logic [2:0]            row, row_n;        // channel of the row in work, or of the next one
  assign pop      = half && qv[0];
  assign keep     = pop ? {1'b0, qv[3:1]} : qv;
  assign queue_up = {out_c, queue[3:1]};
  assign row_n    = row - {2'd0, pop};
  always_ff @(posedge clk) begin
    if (!rst_n) begin
      qv  <= '0;
      row <= 3'd7;
    end else begin
      qv  <= out_valid ? {keep[2:0], 1'b1} : keep;
      row <= row_n;
    end
    for (int i = 0; i < 4; i++)
      queue[i] <= !keep[i] ? out_c : pop ? queue_up[i] : queue[i];
  end

  // ---- control: number = cycles after the half row was in stage 0 ----
  logic        go_row, go_sum, go;          // stage 0 has: a row, a shortcut sum, anything
  logic [6:1]  v, two, hi;                  // something in the stage; second pass; columns 4..7
  logic [15:6] add;                         // shortcut on its way back to stage 0
  logic [2:0]  row0, row1, row2, row3, row4;
  assign go_row = out_valid || qv[0];
  assign go     = go_row || pool_go || pool_go1 || go_sum;
  assign row0   = cfg_pool ? 3'd0 : row;
  always_ff @(posedge clk) begin
    if (!rst_n) begin
      half     <= 1'b0;
      v        <= '0;
      add      <= '0;
      go_sum   <= 1'b0;
      sr_req   <= 1'b0;
      pw_valid <= 1'b0;
    end else begin
      half     <= half ^ go;                // both passes of a block are 16 halves without a gap
      v        <= {v[5:1], go};
      add      <= {add[14:6], v[5] && !two[5] && cfg_add};
      go_sum   <= add[15];
      sr_req   <= v[5] && hi[5] && !two[5] && cfg_add;
      pw_valid <= v[6] && hi[6] && (two[6] || !cfg_add);
    end
    two <= {two[5:1], go_sum};
    hi  <= {hi[5:1], half};
    {row1, row2, row3, row4} <= {row0, row1, row2, row3};
  end

  // ---- what drives all lanes is chosen one cycle early; m1, e4 and copies of cfg_* are registers of the lanes ----
  logic [31:0]        bias1;
  logic [30:0]        m1_d;
  logic [4:0]         e4_d;
  logic signed [7:0]  zp_d, lo_d, hi_d, zp5, lo5, hi5;
  logic signed [8:0]  lo5_z, hi5_z;             // limits before the zero point is added
  logic signed [31:0] rnd4, rnd_in;             // half of the last bit that stays, for the second rounding
  always_ff @(posedge clk) begin
    bias1 <= bias[cfg_pool ? 3'd0 : row_n];
    {zp5, lo5, hi5} <= {zp_d, lo_d, hi_d};
    lo5_z  <= 9'(lo_d) - 9'(zp_d);
    hi5_z  <= 9'(hi_d) - 9'(zp_d);
    rnd4   <= 32'((33'd1 << e4_d) >> 1);
    rnd_in <= 32'((33'd1 << cfg_s_in) >> 1);
  end
  assign m1_d = two[1] ? cfg_m_sum : mult[row1];
  assign e4_d = two[4] ? cfg_s_sum : shift[row4];
  assign {zp_d, lo_d, hi_d} = two[5] ? {cfg_zp_sum, cfg_sum_lo, cfg_sum_hi} : {cfg_zp_out, cfg_lo, cfg_hi};

  // ---- an old word is used in two halves, a new word is put together from two ----
  logic [31:0]     old_lo, old_hi;
  logic [3:0][7:0] q, q_first;
  always_ff @(posedge clk) begin
    old_lo  <= pr_rvalid ? pr_rdata[31:0] : old_hi;
    old_hi  <= pr_rdata[63:32];
    q_first <= q;
  end
  assign pw_data = {q, q_first};

  for (genvar j = 0; j < 4; j++) begin : g_lane
    logic half_l, wait_l;                   // own copies of half and qv[0]; synthesis must not merge them
    always_ff @(posedge clk)
      if (!rst_n) {half_l, wait_l} <= '0;
      else        {half_l, wait_l} <= {half ^ go, out_valid || keep[0]};
    pp_lane u_lane (
      .clk,
      .go_row,
      .go_pool(pool_go),
      .go_sum,
      .out_c  (half_l ? queue[0][4 + j] : wait_l ? queue[0][j] : out_c[j]),
      .pool_x (j == 0 ? {{7{pool_sum[23]}}, pool_sum, 1'b0} : 32'd0),   // the average is byte 0
      .bias   (bias1),
      .m1_d, .e4_d, .rnd4, .rnd_in,
      .zp5, .lo5, .hi5, .lo5_z, .hi5_z,
      .old    (old_lo[8 * j +: 8]),
      .old_big(cfg_old_big),
      .zp_new (cfg_zp_out),
      .zp_old (cfg_zp_old),
      .m_in_d (cfg_m_in),
      .s_in_d (cfg_s_in),
      .q      (q[j])
    );
  end

  wire unused_ok = &{1'b0, out_row};

endmodule
