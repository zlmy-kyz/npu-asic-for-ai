// RM_IHPSG13_1P_1024x64_c2_bm_bist.sv : FPGA version, NOT the file of the PDK.
// Same name and ports as the IHP macro, built from block RAM, so that the RTL in
// rtl/ goes onto the FPGA unchanged. Whole words only: A_BM is not used (the
// buffer always writes all bits), nor are A_DLY and the BIST pins.
module RM_IHPSG13_1P_1024x64_c2_bm_bist (
  input  logic        A_CLK, A_MEN, A_WEN, A_REN,
  input  logic [9:0]  A_ADDR,
  input  logic [63:0] A_DIN,
  input  logic        A_DLY,
  output logic [63:0] A_DOUT,
  input  logic [63:0] A_BM,
  input  logic        A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
  input  logic [9:0]  A_BIST_ADDR,
  input  logic [63:0] A_BIST_DIN, A_BIST_BM
);
  (* ram_style = "block" *) logic [63:0] mem [0:1023];
  always_ff @(posedge A_CLK)
    if (A_MEN) begin
      if (A_WEN) mem[A_ADDR] <= A_DIN;
      if (A_REN) A_DOUT <= mem[A_ADDR];
    end
endmodule
