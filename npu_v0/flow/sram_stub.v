// port list of RM_IHPSG13_1P_1024x64_c2_bm_bist, from the PDK model
// sha256 158caff4bb375d802e9446110325b96151192e7e1f1adc4b287f5c3a6609238b; made by npu_v0/scripts/make_sram_stub.py
(* blackbox *)
module RM_IHPSG13_1P_1024x64_c2_bm_bist (
    A_CLK,
    A_MEN,
    A_WEN,
    A_REN,
    A_ADDR,
    A_DIN,
    A_DLY,
    A_DOUT,
    A_BM,
    A_BIST_CLK,
    A_BIST_EN,
    A_BIST_MEN,
    A_BIST_WEN,
    A_BIST_REN,
    A_BIST_ADDR,
    A_BIST_DIN,
    A_BIST_BM
);
  input A_CLK;
  input A_MEN;
  input A_WEN;
  input A_REN;
  input [9:0] A_ADDR;
  input [63:0] A_DIN;
  input A_DLY;
  output [63:0] A_DOUT;
  input [63:0] A_BM;
  input A_BIST_CLK;
  input A_BIST_EN;
  input A_BIST_MEN;
  input A_BIST_WEN;
  input A_BIST_REN;
  input [9:0] A_BIST_ADDR;
  input [63:0] A_BIST_DIN;
  input [63:0] A_BIST_BM;
endmodule
