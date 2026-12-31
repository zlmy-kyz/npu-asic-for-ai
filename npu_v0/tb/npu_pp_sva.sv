// npu_pp_sva.sv : simulation-only checks of the post-processing, attached with
// bind. Failures are counted, the first one is printed; the testbenches want 0.
// The checks start with the first reset: before it the registers are random.
module npu_pp_sva (
  input logic        clk, rst_n,
  input logic        out_valid, go_row, pool_go, pool_go1, go_sum, half, pr_rvalid, cfg_pool, cfg_add,
  input logic [2:0]  out_row, row,
  input logic [3:0]  qv, keep,
  input logic [53:0] resets                 // registers that must be 0 after a reset
);
  int err = 0;
  bit armed = 1'b0, after_rst = 1'b0;
  logic [11:1] first = '0;                  // shortcut: cycles since the first half of a row was in stage 0
  task automatic bad(string what);
    err++;
    if (err == 1) $display("SVA pp: %s, time %0t", what, $time);
  endtask
  always @(posedge clk) begin
    after_rst <= !rst_n;
    first     <= rst_n ? {first[10:1], go_row && !half && cfg_add} : '0;
    if (!rst_n) armed <= 1'b1;
    if (after_rst && armed && resets != '0) bad($sformatf("registers are %b after a reset", resets));
    if (rst_n && armed) begin
      if (!$onehot0({go_row, pool_go, pool_go1, go_sum})) bad("two users of the multipliers");
      if (out_valid && keep[3]) bad("a row comes and the queue is full");
      if (out_valid && out_row != row - 3'($countones(qv))) bad("the rows do not come as 7 .. 0");
      if (first[11] != (pr_rvalid && cfg_add)) bad("the old word does not come 11 cycles after its row");
      if (cfg_pool && (go_row || (cfg_add && pr_rvalid))) bad("pooling together with a row or a shortcut");
    end
  end
endmodule

bind npu_pp npu_pp_sva u_sva (
  .clk, .rst_n, .out_valid, .go_row, .pool_go, .pool_go1, .go_sum, .half, .pr_rvalid, .cfg_pool, .cfg_add,
  .out_row, .row, .qv, .keep,
  .resets({par_n, pool_n, pool_v1, pool_go, pool_go1, qv, half, ~row, v, add, go_sum, sr_req, pw_valid,
           g_lane[0].half_l, g_lane[0].wait_l, g_lane[1].half_l, g_lane[1].wait_l,
           g_lane[2].half_l, g_lane[2].wait_l, g_lane[3].half_l, g_lane[3].wait_l}));
