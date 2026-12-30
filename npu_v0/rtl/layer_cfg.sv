// layer_cfg.sv (npu_v0 spec v0.7) : the settings of the current layer, 4 words that
// stand in front of its first weight slice. Bit positions: table in the spec.
module layer_cfg (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        we,                   // the next of the 4 words is on d
  input  logic [63:0] d,
  output logic [2:0]  kind,                 // 0, 1: 3x3 stride 1, 2; 2, 3: 1x1; 4: average
  output logic        add,
  output logic        old_big,
  output logic        img_free,
  output logic        last,
  output logic [7:0]  h,
  output logic [5:0]  wd,
  output logic [9:0]  cin,
  output logic [9:0]  k,
  output logic [6:0]  slices,
  output logic [4:0]  s_in,
  output logic [4:0]  s_sum,
  output logic [11:0] ch_step,
  output logic [11:0] out_step,
  output logic [11:0] rbase,
  output logic [11:0] wbase,
  output logic [7:0]  pad,
  output logic [7:0]  zp_out,
  output logic [7:0]  lo,
  output logic [7:0]  hi,
  output logic [7:0]  zp_old,
  output logic [7:0]  zp_sum,
  output logic [7:0]  sum_lo,
  output logic [7:0]  sum_hi,
  output logic [30:0] m_in,
  output logic [30:0] m_sum
);
  logic [1:0] n;                            // number of the next word
  always_ff @(posedge clk) begin
    if (!rst_n)  n <= '0;
    else if (we) n <= n + 2'd1;
    if (we)
      unique case (n)
        2'd0: begin
          {last, img_free, old_big, add, kind} <= d[6:0];
          h      <= d[15:8];
          wd     <= d[21:16];
          cin    <= d[31:22];
          k      <= d[41:32];
          slices <= d[48:42];
          s_in   <= d[53:49];
          s_sum  <= d[58:54];
        end
        2'd1: {pad, wbase, rbase, out_step, ch_step}                <= d[55:0];
        2'd2: {sum_hi, sum_lo, zp_sum, zp_old, hi, lo, zp_out}      <= d[55:0];
        2'd3: {m_sum, m_in}                                         <= {d[62:32], d[30:0]};
      endcase
  end
  wire unused_ok = &{1'b0, d[63]};
endmodule
