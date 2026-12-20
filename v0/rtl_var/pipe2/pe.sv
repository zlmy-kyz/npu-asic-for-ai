// pe.sv (variant pipe2: 2-stage, product registered; acc updates 2 cycles after input) : INT8 x INT8 signed MAC, INT32 accumulate, output-stationary PE (spec v0)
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
  logic signed [AW-1:0]   prod;
  logic signed [2*DW-1:0] prod_q;  // stage-1 register: product
  logic                   en_d, clr_d;  // en/clr aligned with prod_q
  assign prod = AW'(prod_q);

  always_ff @(posedge clk) begin
    prod_q <= a_in * b_in;
    if (!rst_n) begin
      en_d  <= 1'b0;
      clr_d <= 1'b0;
    end else begin
      en_d  <= en_in;
      clr_d <= clr_in;
    end
  end

  always_ff @(posedge clk) begin
    a_out <= a_in;
    b_out <= b_in;
    if (!rst_n) begin
      en_out  <= 1'b0;
      clr_out <= 1'b0;
    end else begin
      en_out  <= en_in;
      clr_out <= clr_in;
    end
    if (en_d) acc <= clr_d ? prod : acc + prod;
  end

endmodule
