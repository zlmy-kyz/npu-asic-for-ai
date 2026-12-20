// pe.sv (variant all_rst: every register sync reset) : INT8 x INT8 signed MAC, INT32 accumulate, output-stationary PE (spec v0)
module pe #(
  parameter int DW = 8,
  parameter int AW = 32
)(
  input  logic                 clk,
  input  logic                 rst_n,
  input  logic signed [DW-1:0] a_in,
  input  logic signed [DW-1:0] b_in,
  input  logic                 en_in,
  input  logic                 clr_in,
  output logic signed [DW-1:0] a_out,
  output logic signed [DW-1:0] b_out,
  output logic                 en_out,
  output logic                 clr_out,
  output logic signed [AW-1:0] acc
);

  // Product declared AW bits wide: both operands signed, so the multiply is
  // evaluated at AW bits with sign extension (deviation from spec: avoids
  // WIDTHEXPAND in `acc + prod`).
  logic signed [AW-1:0] prod;
  assign prod = a_in * b_in;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      a_out   <= '0;
      b_out   <= '0;
      en_out  <= 1'b0;
      clr_out <= 1'b0;
      acc     <= '0;
    end else begin
      a_out   <= a_in;
      b_out   <= b_in;
      en_out  <= en_in;
      clr_out <= clr_in;
      if (en_in) acc <= clr_in ? prod : acc + prod;
    end
  end

endmodule
