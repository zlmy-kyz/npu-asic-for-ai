// pe.sv (PE spec v1; acc reset chosen, see ISSUES_v1 #2) : INT8 x INT8 signed MAC, INT32 accumulate,
// output-stationary PE, 2-stage pipeline.
//   stage 1: a_in * b_in -> prod_q (16 bit)
//   stage 2: acc update controlled by en_out / clr_out (= en_in / clr_in
//            delayed one cycle, aligned with prod_q)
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

  logic signed [2*DW-1:0] prod_q;    // stage-1 product register (16 bit)
  logic signed [AW-1:0]   prod_ext;  // explicit sign extension to AW bits
  assign prod_ext = {{(AW-2*DW){prod_q[2*DW-1]}}, prod_q};

  always_ff @(posedge clk) begin
    a_out  <= a_in;
    b_out  <= b_in;
    prod_q <= $unsigned(a_in) * $unsigned(b_in);  // MUTANT: unsigned multiply
    if (!rst_n) begin
      en_out  <= 1'b0;
      clr_out <= 1'b0;
    end else begin
      en_out  <= en_in;
      clr_out <= clr_in;
    end
    if (!rst_n)      acc <= '0;                                  // acc reset
    else if (en_out) acc <= clr_out ? prod_ext : acc + prod_ext;  // stage 2
  end

endmodule
