// SoC 顶层（和 FPGA 型号无关）
// soc_v1 spec v0.4: the soc.sv of soc_v0, but the NPU has a clock of its own. Changed: the port
// clk_npu, and npu_cdc between npu_top and everything else. clk must not be slower than clk_npu.
//   0x0200_0000  CLINT     0x1000_0000  UART     0x1000_1000  GPIO / 系统信息
//   0x1000_2000  NPU, registers
//   0x8000_0000  RAM 256KB，最顶上 4KB 是串口下载程序，复位从那里开始
module soc import rv_pkg::*; #(
  parameter logic [31:0] CLK_HZ   = 100_000_000,
  parameter int          BAUD     = 115200,
  parameter logic [31:0] RESET_PC = 32'h8003_F000
) (
  input  logic          clk, rst,
  input  logic          clk_npu,
  input  logic          uart_rxd,
  output logic          uart_txd,
  input  logic [3:0]    btn,
  input  logic [1:0]    sw,
  output logic [3:0]    led,
  output trace_t [W-1:0] trc,
  output logic          trc_trap,
  output logic [31:0]   trc_trap_pc,
  output logic [5:0]    trc_trap_cause,
  output logic          trc_lwb,
  output logic [4:0]    trc_lwb_rd,
  output logic [31:0]   trc_lwb_data
);
  logic [3:0][RAM_AW-5:0] im_addr;
  logic [3:0][31:0]       im_rdata;
  logic [3:0][3:0]        dm_we;
  logic [RAM_AW-3:0]      dm_addr;
  logic [31:0]            dm_wdata;
  logic [3:0][31:0]       dm_q;
  tcm u_ram (.*);

  logic                   bus_req, bus_we, bus_ack;
  logic [31:0]            bus_addr, bus_wdata, bus_rdata;
  logic [3:0]             bus_wstrb;
  logic                   nice_req_valid, nice_req_ready, nice_rsp_valid, nice_rsp_ready;
  logic                   nice_mem_req_valid, nice_mem_req_ready, nice_mem_req_read, nice_mem_rsp_valid, nice_mem_rsp_ready;
  logic [31:0]            nice_req_inst, nice_req_rs1, nice_req_rs2, nice_rsp_rdat, nice_mem_req_addr, nice_mem_req_wdata, nice_mem_rsp_rdata;
  logic [ITAGW-1:0]       nice_req_itag, nice_rsp_itag;
  logic [3:0]             nice_mem_req_wmask;
  logic                   msip, mtip, meip;
  logic [63:0]            mtime;
  core #(.RESET_PC(RESET_PC)) u_core (.*);
  // ---- Sobel and NPU take turns on the memory channel of the core ----
  logic                   c_req_valid, c_req_ready, c_req_read, c_rsp_valid, c_rsp_ready;
  logic [31:0]            c_req_addr, c_req_wdata, c_rsp_rdata;
  logic [3:0]             c_req_wmask;
  nice_sobel u_nice (
    .clk, .rst, .nice_req_valid, .nice_req_ready, .nice_req_inst, .nice_req_rs1, .nice_req_rs2, .nice_req_itag,
    .nice_rsp_valid, .nice_rsp_ready, .nice_rsp_rdat, .nice_rsp_itag,
    .nice_mem_req_valid(c_req_valid), .nice_mem_req_ready(c_req_ready), .nice_mem_req_addr(c_req_addr), .nice_mem_req_read(c_req_read),
    .nice_mem_req_wdata(c_req_wdata), .nice_mem_req_wmask(c_req_wmask),
    .nice_mem_rsp_valid(c_rsp_valid), .nice_mem_rsp_ready(c_rsp_ready), .nice_mem_rsp_rdata(c_rsp_rdata));
  logic                   m_req_valid, m_req_ready, m_req_we, m_rvalid, m_rready, m_rerr, m_wvalid, m_wready, m_wdone, m_werr;
  logic [31:0]            m_req_addr;
  logic [4:0]             m_req_len;
  logic [63:0]            m_rdata, m_wdata;
  npu_mem #(.RAM_BASE(RAM_BASE), .RAM_AW(RAM_AW)) u_mem (.*);

  logic [3:0]        psel, pready;
  logic              penable, pwrite;
  logic [31:0]       paddr, pwdata;
  logic [3:0]        pstrb;
  logic [3:0][31:0]  prdata;
  apb_bridge #(.N(4),
    .BASE({32'h1000_2000, 32'h0200_0000, 32'h1000_1000, 32'h1000_0000}),
    .MASK({32'hFFFF_F000, 32'hFFFF_0000, 32'hFFFF_F000, 32'hFFFF_F000})) u_apb (
    .clk, .rst, .req(bus_req), .we(bus_we), .addr(bus_addr), .wdata(bus_wdata), .wstrb(bus_wstrb), .ack(bus_ack), .rdata(bus_rdata),
    .psel, .penable, .pwrite, .paddr, .pwdata, .pstrb, .pready, .prdata);
  // ---- NPU, on clk_npu. It looks at whole words only, pstrb is not for it. n_*: its side of npu_cdc ----
  logic              npu_irq, uart_irq;
  logic              n_rst_n, n_psel, n_penable, n_pwrite, n_pready, n_irq;
  logic [7:0]        n_paddr;
  logic [31:0]       n_pwdata, n_prdata;
  logic              n_req_valid, n_req_ready, n_req_we, n_rvalid, n_rready, n_rerr, n_wvalid, n_wready, n_wdone, n_werr;
  logic [31:0]       n_req_addr;
  logic [4:0]        n_req_len;
  logic [63:0]       n_rdata, n_wdata;
  // npu_cdc resets without a clock edge, the rest of the SoC with one: a register of its own, so both
  // happen at the same edge of clk
  logic              rst_cdc;
  always_ff @(posedge clk) rst_cdc <= rst;
  npu_cdc u_cdc (.clk_cpu(clk), .rst(rst_cdc), .clk_npu, .n_rst_n,
    .psel(psel[3]), .penable, .pwrite, .paddr(paddr[7:0]), .pwdata, .pready(pready[3]), .prdata(prdata[3]), .irq(npu_irq),
    .n_psel, .n_penable, .n_pwrite, .n_paddr, .n_pwdata, .n_pready, .n_prdata, .n_irq,
    .n_req_valid, .n_req_ready, .n_req_we, .n_req_addr, .n_req_len, .n_rvalid, .n_rready, .n_rdata, .n_rerr, .n_wvalid, .n_wready, .n_wdata, .n_wdone, .n_werr,
    .m_req_valid, .m_req_ready, .m_req_we, .m_req_addr, .m_req_len, .m_rvalid, .m_rready, .m_rdata, .m_rerr, .m_wvalid, .m_wready, .m_wdata, .m_wdone, .m_werr);
  npu_top u_npu (.clk(clk_npu), .rst_n(n_rst_n),
    .psel(n_psel), .penable(n_penable), .pwrite(n_pwrite), .paddr(n_paddr), .pwdata(n_pwdata), .prdata(n_prdata), .pready(n_pready), .irq(n_irq),
    .m_req_valid(n_req_valid), .m_req_ready(n_req_ready), .m_req_we(n_req_we), .m_req_addr(n_req_addr), .m_req_len(n_req_len),
    .m_rvalid(n_rvalid), .m_rready(n_rready), .m_rdata(n_rdata), .m_rerr(n_rerr),
    .m_wvalid(n_wvalid), .m_wready(n_wready), .m_wdata(n_wdata), .m_wdone(n_wdone), .m_werr(n_werr));
  assign meip = uart_irq || npu_irq;
  // 随频率变的常数只有两个：可读的频率值、串口分频的复位值。放进带初值、不许优化的寄存器，综合出来的网表就和频率无关，
  // 布完线以后还能换频率（改 MMCM 分频和这些初值，见 fpga/flow.tcl 的 ap_retarget）
  (* dont_touch = "true" *) logic [31:0] k_hz  = CLK_HZ;
  (* dont_touch = "true" *) logic [15:0] k_div = 16'((int'(CLK_HZ) + BAUD / 2) / BAUD - 1);
  always_ff @(posedge clk) begin k_hz <= k_hz; k_div <= k_div; end
  uart u_uart (.clk, .rst, .div_rst(k_div), .psel(psel[0]), .penable, .pwrite, .paddr(paddr[7:0]), .pwdata, .pready(pready[0]), .prdata(prdata[0]),
    .rxd(uart_rxd), .txd(uart_txd), .irq(uart_irq));
  gpio u_gpio (.clk, .rst, .clk_hz(k_hz), .psel(psel[1]), .penable, .pwrite, .paddr(paddr[7:0]), .pwdata, .pready(pready[1]), .prdata(prdata[1]), .btn, .sw, .led);
  clint u_clint (.clk, .rst, .psel(psel[2]), .penable, .pwrite, .paddr(paddr[15:0]), .pwdata, .pready(pready[2]), .prdata(prdata[2]), .msip, .mtip, .mtime);
endmodule
