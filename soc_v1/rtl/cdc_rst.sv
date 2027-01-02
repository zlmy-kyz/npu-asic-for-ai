// cdc_rst.sv (soc_v1 spec v0.4) : brings a reset to another clock. up falls with rst, without a clock
// edge, and rises at the 3rd edge of clk after rst is over. 3 stages like cdc_sync, one register each:
// up is only used as a reset, never as data.
module cdc_rst (
  input  logic clk,
  input  logic rst,                         // from a register of the other clock, active high
  output logic up
);
  (* ASYNC_REG = "TRUE" *) logic s0, s1, s2;
  always_ff @(posedge clk or posedge rst)
    if (rst) begin
      s0 <= 1'b0;
      s1 <= 1'b0;
      s2 <= 1'b0;
    end else begin
      s0 <= 1'b1;
      s1 <= s0;
      s2 <= s1;
    end
  assign up = s2;
endmodule
