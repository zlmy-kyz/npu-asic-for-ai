// gls_sram.sv : model of the SRAM macro for the simulation of a netlist, run_gls.sh.
// Stricter than the model of the PDK: in the cycle after anything but a read the output
// is random, and pins that must be tied off are checked at every edge. At the end every
// macro says how many of its words were read after they had been written.
// With +define+PDK_SRAM the macro comes from the PDK and only the package is used.
package gls_pkg;
  int errors = 0, macros = 0;
  int fault = 0;                            // +fault=N: number of the gate that is wrong, gls_cells.py
endpackage
`ifndef PDK_SRAM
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
  bit          written [1024], used [1024];
  int          n_used = 0;
  function automatic void bad(string what);
    gls_pkg::errors++;
    if (gls_pkg::errors <= 5) $display("%m: %s, time %0t", what, $time);
  endfunction
  initial gls_pkg::macros++;
  always @(posedge A_CLK) begin
    if (A_DLY != 1'b1 || A_BM != '1) bad("A_DLY or A_BM is not 1");
    if ({A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN, A_BIST_ADDR, A_BIST_DIN, A_BIST_BM} != '0) bad("a BIST pin is not 0");
    if (A_MEN && A_WEN == A_REN) bad("neither a read nor a write");
    if (A_MEN && A_WEN) begin
      mem[A_ADDR]     <= A_DIN;
      written[A_ADDR] <= 1'b1;
    end
    if (A_MEN && A_REN && written[A_ADDR] && !used[A_ADDR]) begin
      used[A_ADDR] <= 1'b1;
      n_used       <= n_used + 1;
    end
    A_DOUT <= A_MEN && A_REN ? mem[A_ADDR] : {$urandom, $urandom};
  end
  final $display("%m: %0d words read after a write", n_used);
endmodule
`endif
