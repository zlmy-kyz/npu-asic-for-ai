// pe_add.sv : measurement-only (spec v1). 32-bit acc + sign-extended 16-bit product.
module pe_add #(parameter int DW = 8, parameter int AW = 32)(
  input  logic signed [AW-1:0]   acc,
  input  logic signed [2*DW-1:0] p,
  output logic signed [AW-1:0]   s
);
  assign s = acc + {{(AW-2*DW){p[2*DW-1]}}, p};
endmodule
