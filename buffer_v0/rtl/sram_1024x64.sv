// sram_1024x64.sv (buffer spec v0.2) : shell around one 8 KB single-port macro.
// One access per cycle, whole words only. rdata is valid in the cycle after a
// read; there is no register behind the macro in here.
//   synthesis  : the IHP macro (SYNTHESIS is defined by the synthesis tool)
//   simulation : a behavioural model. In the cycle after anything but a read it
//                puts out random data, so that using stale data is noticed.
module sram_1024x64 (
  input  logic        clk,
  input  logic        en,                 // access in this cycle
  input  logic        we,                 // 1 write, 0 read
  input  logic [9:0]  addr,
  input  logic [63:0] wdata,
  output logic [63:0] rdata
);

`ifdef SYNTHESIS
  RM_IHPSG13_1P_1024x64_c2_bm_bist u_macro (
    .A_CLK      (clk),
    .A_MEN      (en),
    .A_WEN      (we),                     // A_WEN and A_REN are never both 1
    .A_REN      (!we),
    .A_ADDR     (addr),
    .A_DIN      (wdata),
    .A_DLY      (1'b1),                   // required by the PDK model
    .A_DOUT     (rdata),
    .A_BM       ('1),                     // always the whole word
    .A_BIST_CLK (1'b0),
    .A_BIST_EN  (1'b0),
    .A_BIST_MEN (1'b0),
    .A_BIST_WEN (1'b0),
    .A_BIST_REN (1'b0),
    .A_BIST_ADDR('0),
    .A_BIST_DIN ('0),
    .A_BIST_BM  ('0)
  );
`else
  logic [63:0] mem [1024];
  always_ff @(posedge clk) begin
    if (en && we) mem[addr] <= wdata;
    rdata <= (en && !we) ? mem[addr] : {$urandom, $urandom};
  end
`endif

endmodule
