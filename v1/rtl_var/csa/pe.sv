// pe.sv (PE spec v1, optional experiment: carry-save accumulator)
// Same ports and stage 1 as rtl/pe.sv. The accumulate loop keeps acc as a
// redundant sum/carry pair (acc_s, acc_c) updated by one 3:2 compressor row,
// so the loop is ~1 full-adder deep instead of a 32-bit carry chain. A third
// stage merges the pair: acc <= acc_s + acc_c (acc latency +1 cycle, 64 extra
// flops). en/clr semantics unchanged; all of acc_s/acc_c/acc are reset.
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

  logic signed [2*DW-1:0] prod_q;
  logic signed [AW-1:0]   prod_ext;
  logic        [AW-1:0]   acc_s, acc_c;      // redundant accumulator
  logic        [AW-1:0]   csa_s, csa_c;
  assign prod_ext = {{(AW-2*DW){prod_q[2*DW-1]}}, prod_q};

  // 3:2 compressor: acc_s + acc_c + prod_ext == csa_s + csa_c (mod 2^AW)
  assign csa_s = acc_s ^ acc_c ^ prod_ext;
  assign csa_c = {(acc_s[AW-2:0] & acc_c[AW-2:0]) | (acc_s[AW-2:0] & prod_ext[AW-2:0]) |
                  (acc_c[AW-2:0] & prod_ext[AW-2:0]), 1'b0};

  always_ff @(posedge clk) begin
    a_out  <= a_in;
    b_out  <= b_in;
    prod_q <= a_in * b_in;
    if (!rst_n) begin
      en_out  <= 1'b0;
      clr_out <= 1'b0;
      acc_s   <= '0;
      acc_c   <= '0;
      acc     <= '0;
    end else begin
      en_out  <= en_in;
      clr_out <= clr_in;
      if (en_out) begin
        acc_s <= clr_out ? prod_ext : csa_s;
        acc_c <= clr_out ? '0       : csa_c;
      end
      acc <= $signed(acc_s + acc_c);              // stage 3: merge
    end
  end

endmodule
