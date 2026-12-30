// tb_board.sv : npu_pynq with an AXI memory of 1 MB, for test_board.py (cocotb): there
// the program for the ARM, board/npu.py, is the master of the APB port.
module tb_board;
  logic clk = 1'b0;
  always #5 clk = !clk;
  logic        rst_n = 1'b0, psel = 1'b0, penable = 1'b0, pwrite = 1'b0, pready, pslverr, irq;
  logic [31:0] paddr = '0, pwdata = '0, prdata;
  logic [31:0] m_axi_awaddr, m_axi_araddr;
  logic [7:0]  m_axi_awlen, m_axi_arlen, m_axi_wstrb;
  logic [2:0]  m_axi_awsize, m_axi_arsize, m_axi_awprot, m_axi_arprot;
  logic [1:0]  m_axi_awburst, m_axi_arburst, m_axi_bresp, m_axi_rresp;
  logic [3:0]  m_axi_awcache, m_axi_arcache;
  logic [63:0] m_axi_wdata, m_axi_rdata;
  logic        m_axi_awvalid, m_axi_awready, m_axi_wvalid, m_axi_wready, m_axi_wlast, m_axi_bvalid, m_axi_bready;
  logic        m_axi_arvalid, m_axi_arready, m_axi_rvalid, m_axi_rready, m_axi_rlast;
  npu_pynq u_board (.*, .s_apb_psel(psel), .s_apb_penable(penable), .s_apb_pwrite(pwrite), .s_apb_paddr(paddr),
    .s_apb_pwdata(pwdata), .s_apb_prdata(prdata), .s_apb_pready(pready), .s_apb_pslverr(pslverr));
  axi_mem #(.AW(17)) u_mem (.*);

  initial begin
    u_mem.lat_lo = 20; u_mem.lat_hi = 40; u_mem.p_r = 90;
    repeat (5) @(posedge clk);
    u_mem.on = 1'b1;
    rst_n <= 1'b1;
  end
  // number of errors the checks have found
  int errors;
  assign errors = u_mem.err + u_board.u_npu.u_dma.u_sva.err + u_board.u_npu.u_pp.u_sva.err;

  // the memory as the ARM sees it: one word per call would be slow through the simulator
  string file = "";
  int    at = 0, count = 0;
  logic  load = 1'b0, store = 1'b0;
  always @(posedge load)  $readmemh(file, u_mem.mem, at, at + count - 1);
  always @(posedge store) $writememh(file, u_mem.mem, at, at + count - 1);
endmodule
