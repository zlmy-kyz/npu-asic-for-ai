// pe_mul.sv : signed DW x DW multiplier, own module so STA can attribute delay
module pe_mul #(
  parameter int DW = 8
)(
  input  logic signed [DW-1:0]   a,
  input  logic signed [DW-1:0]   b,
  output logic signed [2*DW-1:0] p
);
  assign p = a * b;
endmodule
