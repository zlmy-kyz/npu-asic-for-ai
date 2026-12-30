// RM_IHPSG13_1P_1024x64_c2_bm_bist.sv : NOT the file of the PDK. A stand-in, only
// used to lint and to simulate the synthesis branch of rtl/sram_1024x64.sv. The
// ports follow the PDK (the same as in the other RM_IHPSG13_1P_*_c2_bm_bist
// macros); the backend uses the files of the PDK. When a wiring rule of the buffer
// spec is broken it destroys the data, so that the tests fail.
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
  logic [63:0] mem [1024];
  logic        bad;
  assign bad = (A_WEN && A_REN) || !A_DLY || A_BM != '1 ||
               (|{A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
                  A_BIST_ADDR, A_BIST_DIN, A_BIST_BM});
  always_ff @(posedge A_CLK) begin
    if (A_MEN && A_WEN) mem[A_ADDR] <= bad ? {$urandom, $urandom} : (mem[A_ADDR] & ~A_BM) | (A_DIN & A_BM);
    if (A_MEN && A_REN) A_DOUT <= bad ? {$urandom, $urandom} : mem[A_ADDR];   // keeps its value otherwise
  end
endmodule
