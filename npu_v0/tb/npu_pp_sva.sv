// npu_pp_sva.sv : simulation-only checks of the post-processing, attached with
// bind. Failures are counted, the first one is printed; the testbenches want 0.
// The checks start with the first reset: before it the registers are random.
module npu_pp_sva (
  input logic        clk, rst_n,
  input logic        out_valid, pool_go, go_sum, add6, pr_rvalid, cfg_pool, cfg_add,
  input logic [30:0] resets                 // registers that must be 0 after a reset
);
  int err = 0;
  bit armed = 1'b0, after_rst = 1'b0;
  task automatic bad(string what);
    err++;
    if (err == 1) $display("SVA pp: %s, time %0t", what, $time);
  endtask
  always @(posedge clk) begin
    after_rst <= !rst_n;
    if (!rst_n) armed <= 1'b1;
    if (after_rst && armed && resets != '0) bad($sformatf("registers are %b after a reset", resets));
    if (rst_n && armed) begin
      if (!$onehot0({out_valid, pool_go, go_sum})) bad("two users of the multipliers");
      if (add6 != (pr_rvalid && cfg_add)) bad("old word and first result are not there together");
      if (cfg_pool && (out_valid || (cfg_add && pr_rvalid))) bad("pooling together with a row or a shortcut");
    end
  end
endmodule

bind npu_pp npu_pp_sva u_sva (
  .clk, .rst_n, .out_valid, .pool_go, .go_sum, .add6, .pr_rvalid, .cfg_pool, .cfg_add,
  .resets({par_n, pool_n, pool_v1, pool_go, v, add6, add7, add8, add9, go_sum, sr_req, pw_valid, 1'b0}));
