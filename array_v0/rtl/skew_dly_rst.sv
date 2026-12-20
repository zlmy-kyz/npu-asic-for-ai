// skew_dly_rst.sv : D-cycle delay line (D >= 1) for the skewed control bits,
// synchronous reset to 0.
module skew_dly_rst #(
  parameter int W = 3,
  parameter int D = 1
)(
  input  logic         clk,
  input  logic         rst_n,
  input  logic [W-1:0] d,
  output logic [W-1:0] q
);
  logic [W-1:0] r [D];
  for (genvar k = 0; k < D; k++) begin : g_stage
    if (k == 0) begin : g_first
      always_ff @(posedge clk) r[k] <= rst_n ? d : '0;
    end else begin : g_next
      always_ff @(posedge clk) r[k] <= rst_n ? r[k-1] : '0;
    end
  end
  assign q = r[D-1];
endmodule
