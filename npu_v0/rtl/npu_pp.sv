// npu_pp.sv (npu_v0 spec v0.7) : post-processing, 8 columns side by side.
//   - 32-bit rows of the array -> 8 bits, bias / multiplier / shift per channel
//   - adds the shortcut (cfg_add): second pass through the same 8 multipliers
//   - average over a whole map (cfg_pool), one value per channel
// A row on out_c in cycle t is written in t+6, with shortcut in t+16; the old
// word is asked for in t+2 and must be on pr_rdata in t+6. The last word of a
// channel on pr_rdata in cycle r gives the average in r+8.
// Rows of different blocks are at least 22 cycles apart (8 rows in a row, then
// 14 cycles of nothing), so the second pass never meets the first one. This is
// not checked here but in simulation, tb/npu_pp_sva.sv.
// cfg_* must not change between the first row of a layer and its last write.
module npu_pp (
  input  logic              clk,
  input  logic              rst_n,          // synchronous, active low
  // from the array
  input  logic              out_valid,
  input  logic [2:0]        out_row,        // output channel within the slice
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
  logic               pool_in, pool_end, pool_v1, pool_first1, pool_end1, pool_go;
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
      pool_go <= 1'b0;
    end else begin
      if (pool_in) pool_n <= pool_end ? '0 : pool_n + 12'd1;
      pool_v1 <= pool_in;
      pool_go <= pool_v1 && pool_end1;      // pool_sum is complete
    end
    pool_81     <= pool_8;
    pool_first1 <= pool_n == '0;
    pool_end1   <= pool_end;
    if (pool_v1) pool_sum <= 24'(pool_81) + (pool_first1 ? '0 : pool_sum);
  end

  // ---- control: number = cycles after the row (first pass) or after go_sum ----
  logic       go_sum;                       // the shortcut sum enters stage 1
  logic [5:1] v, two;                       // something in the stage; second pass
  logic [2:0] row, row1, row2, row3;
  logic       add6, add7, add8, add9;       // shortcut on its way back to stage 1
  assign row = pool_go ? 3'd0 : out_row;
  always_ff @(posedge clk) begin
    if (!rst_n) begin
      v                                <= '0;
      {add6, add7, add8, add9, go_sum} <= '0;
      sr_req                           <= 1'b0;
      pw_valid                         <= 1'b0;
    end else begin
      v                                <= {v[4:1], out_valid || pool_go || go_sum};
      {add6, add7, add8, add9, go_sum} <= {v[5] && !two[5] && cfg_add, add6, add7, add8, add9};
      sr_req                           <= v[1] && !two[1] && cfg_add;
      pw_valid                         <= v[5] && (two[5] || !cfg_add);
    end
    two                <= {two[4:1], go_sum};
    {row1, row2, row3} <= {row, row1, row2};
  end

  // ---- multiplier and shift are chosen one cycle early: they drive all columns ----
  logic [30:0] m1;
  logic [4:0]  e4;
  logic [7:0]  zp5, lo5, hi5;
  always_ff @(posedge clk) begin
    m1 <= go_sum ? cfg_m_sum : mult[row];
    e4 <= two[3] ? cfg_s_sum : shift[row3];
  end
  assign {zp5, lo5, hi5} = two[5] ? {cfg_zp_sum, cfg_sum_lo, cfg_sum_hi} : {cfg_zp_out, cfg_lo, cfg_hi};

  for (genvar j = 0; j < 8; j++) begin : g_lane
    pp_lane u_lane (
      .clk,
      .go_row (out_valid),
      .go_pool(pool_go),
      .go_sum,
      .out_c  (out_c[j]),
      .pool_x (j == 0 ? {{7{pool_sum[23]}}, pool_sum, 1'b0} : 32'd0),   // the average is byte 0
      .bias   (bias[row]),
      .m1, .e4, .zp5, .lo5, .hi5,
      .old    (pr_rdata[8 * j +: 8]),
      .old_big(cfg_old_big),
      .zp_new (cfg_zp_out),
      .zp_old (cfg_zp_old),
      .m_in   (cfg_m_in),
      .s_in   (cfg_s_in),
      .q      (pw_data[j])
    );
  end

endmodule
