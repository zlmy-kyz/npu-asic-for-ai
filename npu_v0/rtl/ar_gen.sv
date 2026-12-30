// ar_gen.sv (npu_v0 spec v0.7) : order of the activation words and of the items of a
// layer. From outside to inside: slice, output row, 8 pixels of a row, input channel,
// window row, word of the window row. Every word comes with at most one item (weight x
// 8 pixels); the item goes to the array one cycle after the word.
//   3x3          3 words per window row; an item needs the word to its right, so it
//                comes with the next word, and a layer ends with one padding word
//   1x1          one word, one item
//   1x1 stride 2 two words, the item comes with the second one
// Only additions; the settings must be stable from `load` on.
module ar_gen (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        load,                 // start of a layer (not for pooling)
  input  logic        go,                   // the word is requested in this cycle
  input  logic [1:0]  kind,
  input  logic [7:0]  h,
  input  logic [5:0]  wd,
  input  logic [9:0]  cin,
  input  logic [6:0]  slices,
  input  logic [11:0] ch_step,
  input  logic [11:0] rbase,
  output logic        valid,                // there is a word
  output logic        pad,                  // it lies outside of the image
  output logic [11:0] addr,
  output logic        c_valid,              // an item comes with it
  output logic [2:0]  c_al,                 // where its pixels are in the window
  output logic        c_last,               // last item of a block
  output logic        c_end,                //           of a slice
  output logic        c_fin                 //           of the layer
);
  // ---- constants of the layer ----
  logic               three, two, s1;       // 3x3; stride 2; 3x3 with stride 1: starts at -1
  logic [1:0]         i_max;
  logic [11:0]        dx, dy, a_first;
  logic signed [9:0]  y_max;
  logic signed [7:0]  x_max;
  assign three   = !kind[1];
  assign two     = kind[0];
  assign s1      = kind == 2'd0;
  assign i_max   = three ? 2'd2 : {1'b0, two};
  assign dx      = two ? 12'd2 : 12'd1;
  assign dy      = two ? {5'd0, wd, 1'b0} : {6'd0, wd};
  assign a_first = rbase - (s1 ? {6'd0, wd} + 12'd1 : 12'd0);
  assign y_max   = $signed({2'b00, h})  - (kind == 2'd2 ? 10'sd1 : 10'sd2);   // first row of the last window
  assign x_max   = $signed({2'b00, wd}) - (kind == 2'd2 ? 8'sd1  : 8'sd2);

  // ---- counters: word, window row, channel, slice; first row / word of the window ----
  logic               run, tail;            // tail: only the padding word at the end is left
  logic [1:0]         i, r;
  logic [9:0]         ci;
  logic [6:0]         g;
  logic signed [9:0]  y0, y;
  logic signed [7:0]  x0, x;
  logic [11:0]        a_line, a_blk, a_ch, a_row;       // address of word x0, by loop
  logic               i_end, r_end, ci_end, x_end, y_end, g_end;
  logic               blk_end, line_end, slice_end, fin;
  assign i_end     = i == i_max;
  assign r_end     = !three || r == 2'd2;
  assign ci_end    = ci == cin - 10'd1;
  assign x_end     = x0 == x_max;
  assign y_end     = y0 == y_max;
  assign g_end     = g == slices - 7'd1;
  assign blk_end   = i_end && r_end && ci_end;
  assign line_end  = blk_end && x_end;
  assign slice_end = line_end && y_end;
  assign fin       = slice_end && g_end;

  logic signed [9:0]  y_first, y0_next;
  logic signed [7:0]  x_first, x0_next;
  logic [11:0]        line_next, blk_next, ch_next;
  assign y_first   = s1 ? -10'sd1 : 10'sd0;
  assign x_first   = s1 ? -8'sd1  : 8'sd0;
  assign y0_next   = !line_end ? y0 : y_end ? y_first : y0 + $signed(dx[9:0]);
  assign x0_next   = !blk_end  ? x0 : x_end ? x_first : x0 + $signed(dx[7:0]);
  assign line_next = !line_end ? a_line : y_end ? a_first : a_line + dy;
  assign blk_next  = !blk_end  ? a_blk  : x_end ? line_next : a_blk + dx;
  assign ch_next   = ci_end    ? blk_next : a_ch + ch_step;           // used with i_end && r_end

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      run  <= 1'b0;
      tail <= 1'b0;
    end else if (load) begin
      run  <= 1'b1;
      tail <= 1'b0;
    end else if (go) begin
      if (fin) run <= 1'b0;
      tail <= run && fin && three;
    end
    if (load) begin
      {i, r}         <= '0;
      ci             <= '0;
      g              <= '0;
      {y0, y}        <= {y_first, y_first};
      {x0, x}        <= {x_first, x_first};
      {a_line, a_blk, a_ch, a_row} <= {4{a_first}};
    end else if (go && run) begin
      y0     <= y0_next;
      x0     <= x0_next;
      a_line <= line_next;
      a_blk  <= blk_next;
      if (slice_end) g <= g + 7'd1;
      if (!i_end) begin
        i <= i + 2'd1;
        x <= x + 8'sd1;
      end else begin
        i <= '0;
        x <= x0_next;
        if (!r_end) begin
          r     <= r + 2'd1;
          y     <= y + 10'sd1;
          a_row <= a_row + {6'd0, wd};
        end else begin
          r     <= '0;
          y     <= y0_next;
          a_row <= ch_next;
          a_ch  <= ch_next;
          ci    <= ci_end ? '0 : ci + 10'd1;
        end
      end
    end
  end

  assign valid = run || tail;
  assign pad   = !run || y < 0 || y >= $signed({2'b00, h}) || x < 0 || x >= $signed({2'b00, wd});
  assign addr  = a_row + {10'd0, i};

  // ---- item: of this word, or for 3x3 of the word before ----
  logic       w_valid;
  logic [2:0] w_al, q_al;
  logic       q_valid, q_last, q_end, q_fin;
  assign w_valid = run && i_end;                        // only used for 1x1
  assign w_al    = three ? (two ? 3'd3 : 3'd0) + {1'b0, i} : two ? 3'd3 : 3'd6;
  always_ff @(posedge clk) begin
    if (!rst_n || load) q_valid <= 1'b0;
    else if (go)        q_valid <= run;
    if (go) {q_al, q_last, q_end, q_fin} <= {w_al, blk_end, slice_end, fin};
  end
  assign c_valid                      = three ? q_valid : w_valid;
  assign {c_al, c_last, c_end, c_fin} = three ? {q_al, q_last, q_end, q_fin} : {w_al, blk_end, slice_end, fin};

endmodule
