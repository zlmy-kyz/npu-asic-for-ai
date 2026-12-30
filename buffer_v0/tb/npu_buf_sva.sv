// npu_buf_sva.sv : simulation-only checks of the buffer, attached with bind.
// Failures are counted (the first one of each checker is printed) instead of
// stopping the simulation: the testbench requires 0 failures, except B8, which
// breaks the rule on purpose. The checkers start with the first reset: before
// it the registers are random.

// Rule 1 of the spec: in one cycle an activation bank is used by one port only.
// Decoded from the ports, not from the signals inside the buffer. The DMA port
// does not count, it waits by itself.
module bank_sva (
  input logic        clk, rst_n,
  input logic        ar_valid, ar_pad, pr_valid, pw_valid,
  input logic [11:0] ar_addr, pr_addr, pw_addr
);
  int err = 0;
  bit armed = 1'b0;
  logic ar_use;
  assign ar_use = ar_valid && !ar_pad;
  always @(posedge clk) begin
    if (!rst_n) armed <= 1'b1;
    else if (armed) begin
      a_bank: assert (!(ar_use && pr_valid && ar_addr[11:10] == pr_addr[11:10]) &&
                      !(ar_use && pw_valid && ar_addr[11:10] == pw_addr[11:10]) &&
                      !(pr_valid && pw_valid && pr_addr[11:10] == pw_addr[11:10])) else begin
        err <= err + 1;
        if (err == 0) $display("SVA bank: two ports on one activation bank: ar %b %0d, pr %b %0d, pw %b %0d (%m)",
          ar_use, ar_addr[11:10], pr_valid, pr_addr[11:10], pw_valid, pw_addr[11:10]);
      end
    end
  end
endmodule

// In the cycle after a reset cycle every control register has its reset value
// (0, and h_ready = 1). A new register with a reset must be added to the bind.
module buf_reset_sva #(
  parameter int W = 1
)(
  input logic clk, rst_n,
  input logic [W-1:0] q
);
  int err = 0;
  bit after_rst = 1'b0;
  always @(posedge clk) begin
    after_rst <= !rst_n;
    if (after_rst) begin
      a_reset: assert (q == '0) else begin
        err <= err + 1;
        if (err == 0) $display("SVA reset: registers are %b after a reset (%m)", q);
      end
    end
  end
endmodule

bind npu_buf bank_sva u_bank_sva (
  .clk, .rst_n, .ar_valid, .ar_pad, .pr_valid, .pw_valid, .ar_addr, .pr_addr, .pw_addr);
bind npu_buf buf_reset_sva #(.W(15)) u_rst_sva (
  .clk, .rst_n,
  .q({!h_ready, ar_v1, ar_v2, it_v1, it_v2, pr_v1, pr_v2, hr_v1, hr_v2,
      in_valid, in_first, in_last, par_valid, pr_rvalid, h_rvalid}));
