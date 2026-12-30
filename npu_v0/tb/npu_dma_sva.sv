// npu_dma_sva.sv : simulation-only checks of the DMA, attached with bind. Failures
// are counted, the first one is printed; the testbenches want 0.
module npu_dma_sva #(
  parameter int WB = 2
)(
  input logic       clk, rst_n, resident, net_done, res_wait, put,
  input logic [3:0] empty,
  input logic [1:0] cnt, flying, to_load, job_room
);
  int err = 0;
  bit armed = 1'b0;
  task automatic bad(string what);
    err++;
    if (err == 1) $display("SVA dma: %s, time %0t", what, $time);
  endtask
  always @(posedge clk) begin
    if (!rst_n) armed <= 1'b1;
    else if (armed) begin
      if (!resident && int'(empty) > WB)          bad("more empty banks than there are");
      if (cnt == 2'd3 || flying == 2'd3)          bad("too many words on their way");
      if (cnt == 2'd2 && put)                     bad("a word is lost");
      if (net_done && res_wait)                   bad("result overwritten before it was moved");
      if (to_load + job_room > 2'd2)              bad("counters of the queued images");
    end
  end
endmodule

bind npu_dma npu_dma_sva #(.WB(WB)) u_sva (
  .clk, .rst_n, .resident, .net_done, .res_wait, .put, .empty, .cnt, .flying, .to_load, .job_room);
