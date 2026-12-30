// sram_1024x64.sv, FPGA version : same ports and timing as buffer_v0/rtl/sram_1024x64.sv,
// written so that Vivado takes two 36-Kbit block RAMs. Use this file instead of the other
// one: that one asks for the IHP macro in synthesis. After anything but a read, rdata
// keeps its value; nothing in the NPU uses it then (the simulation model of the other
// file gives random data there).
module sram_1024x64 (
  input  logic        clk,
  input  logic        en,                 // access in this cycle
  input  logic        we,                 // 1 write, 0 read
  input  logic [9:0]  addr,
  input  logic [63:0] wdata,
  output logic [63:0] rdata
);
  (* ram_style = "block" *) logic [63:0] mem [1024];
  always_ff @(posedge clk)
    if (en) begin
      if (we) mem[addr] <= wdata;
      else    rdata     <= mem[addr];
    end
endmodule
