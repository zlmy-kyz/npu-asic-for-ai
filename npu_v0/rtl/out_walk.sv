// out_walk.sv (npu_v0 spec v0.7) : addresses of the result words of a layer in the
// order the array delivers them: row 7 (the last of 8 channels) first, then the next
// 8 pixels, then the next slice. One step per word. With plus1 it just counts up,
// for the average pooling. Used for the writes and for the reads of the shortcut.
module out_walk (
  input  logic        clk,
  input  logic        load,                 // addr <= start, counters to 0
  input  logic [11:0] start,
  input  logic        step,                 // the word at addr is used in this cycle
  input  logic        plus1,
  input  logic [11:0] os,                   // words from one channel to the next
  input  logic [11:0] os7,                  // 7 * os
  input  logic [11:0] n_last,               // blocks of a slice - 1
  input  logic [9:0]  g_last,               // slices - 1
  output logic [11:0] addr,
  output logic        last                  // addr is the last word of the layer
);
  logic [2:0]  i;
  logic [11:0] n;
  logic [9:0]  g;
  logic        blk_end, n_end;
  assign blk_end = plus1 || i == 3'd7;
  assign n_end   = n == n_last;
  assign last    = blk_end && n_end && g == g_last;

  logic [11:0] inc;
  always_comb
    if      (plus1)    inc = 12'd1;
    else if (!blk_end) inc = -os;
    else if (!n_end)   inc = os7 + 12'd1;               // 8 pixels on, back to row 7
    else               inc = {os7[10:0], 1'b1};         // 8 channels on

  always_ff @(posedge clk)
    if (load) begin
      addr <= start;
      i    <= '0;
      n    <= '0;
      g    <= '0;
    end else if (step) begin
      addr <= addr + inc;
      i    <= blk_end ? '0 : i + 3'd1;
      if (blk_end)          n <= n_end ? '0 : n + 12'd1;
      if (blk_end && n_end) g <= g + 10'd1;
    end
endmodule
