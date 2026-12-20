// skew_dly.sv : D-cycle delay line (D >= 1) for the skewed a / b inputs, no reset.
module skew_dly #(
  parameter int W = 8,
  parameter int D = 1
)(
  input  logic         clk,
  input  logic [W-1:0] d,
  output logic [W-1:0] q
);
  logic [W-1:0] r [D];
  for (genvar k = 0; k < D; k++) begin : g_stage
    if (k == 0) begin : g_first
      always_ff @(posedge clk) r[k] <= d;
    end else begin : g_next
      always_ff @(posedge clk) r[k] <= r[k-1];
    end
  end
  assign q = r[D-1];
endmodule
