// pe_addsel.sv : measurement-only (spec v1). Next-state logic of acc with acc reset:
// adder + clr select + en hold + sync reset (everything between prod_q/acc and acc D).
module pe_addsel #(parameter int DW = 8, parameter int AW = 32)(
  input  logic                   rst_n,
  input  logic                   en,
  input  logic                   clr,
  input  logic signed [AW-1:0]   acc,
  input  logic signed [2*DW-1:0] p,
  output logic signed [AW-1:0]   d
);
  logic signed [AW-1:0] pext;
  assign pext = {{(AW-2*DW){p[2*DW-1]}}, p};
  assign d = !rst_n ? '0 : (en ? (clr ? pext : acc + pext) : acc);
endmodule
