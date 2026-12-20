// pe_wrap.sv : measurement wrapper. One register stage in front of every PE
// input models the upstream PE's forwarding registers, so the critical path
// is reg -> mult -> add -> acc, independent of IO constraints.
module pe_wrap #(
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

  logic signed [DW-1:0] a_q, b_q;
  logic                 en_q, clr_q;

  always_ff @(posedge clk) begin
    a_q <= a_in;
    b_q <= b_in;
    if (!rst_n) begin
      en_q  <= 1'b0;
      clr_q <= 1'b0;
    end else begin
      en_q  <= en_in;
      clr_q <= clr_in;
    end
  end

  pe #(.DW(DW), .AW(AW)) u_pe (
    .clk    (clk),
    .rst_n  (rst_n),
    .a_in   (a_q),
    .b_in   (b_q),
    .en_in  (en_q),
    .clr_in (clr_q),
    .a_out  (a_out),
    .b_out  (b_out),
    .en_out (en_out),
    .clr_out(clr_out),
    .acc    (acc)
  );

endmodule
