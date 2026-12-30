// npu_pynq.v (npu_v0 spec v0.7), FPGA only : NPU + AXI adapter, the block for the block
// design of the PYNQ-Z2. Plain Verilog, because Vivado 2019.2 takes no SystemVerilog
// file as the top of a module in a block design.
//   S_APB   behind an AXI APB Bridge at a GP port of the ARM
//   m_axi   through a SmartConnect to the HP port (DDR)
//   irq     to IRQ_F2P
// One clock for all of them. rst_n: at least 4 cycles.
// Files: npu_v0/rtl/*.sv, npu_v0/rtl_var/fpga/*, buffer_v0/rtl/npu_buf.sv,
// array_v0/rtl/*.sv; not buffer_v0/rtl/sram_1024x64.sv.
module npu_pynq #(
  parameter WB = 2                          // weight banks; 10: all weights of ResNet-8 on chip
)(
  (* X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 clk CLK" *)
  (* X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF m_axi:S_APB, ASSOCIATED_RESET rst_n" *)
  input  wire        clk,
  (* X_INTERFACE_INFO = "xilinx.com:signal:reset:1.0 rst_n RST" *)
  (* X_INTERFACE_PARAMETER = "POLARITY ACTIVE_LOW" *)
  input  wire        rst_n,
  (* X_INTERFACE_INFO = "xilinx.com:interface:apb:1.0 S_APB PSEL" *)    input  wire        s_apb_psel,
  (* X_INTERFACE_INFO = "xilinx.com:interface:apb:1.0 S_APB PENABLE" *) input  wire        s_apb_penable,
  (* X_INTERFACE_INFO = "xilinx.com:interface:apb:1.0 S_APB PWRITE" *)  input  wire        s_apb_pwrite,
  (* X_INTERFACE_INFO = "xilinx.com:interface:apb:1.0 S_APB PADDR" *)   input  wire [31:0] s_apb_paddr,
  (* X_INTERFACE_INFO = "xilinx.com:interface:apb:1.0 S_APB PWDATA" *)  input  wire [31:0] s_apb_pwdata,
  (* X_INTERFACE_INFO = "xilinx.com:interface:apb:1.0 S_APB PRDATA" *)  output wire [31:0] s_apb_prdata,
  (* X_INTERFACE_INFO = "xilinx.com:interface:apb:1.0 S_APB PREADY" *)  output wire        s_apb_pready,
  (* X_INTERFACE_INFO = "xilinx.com:interface:apb:1.0 S_APB PSLVERR" *) output wire        s_apb_pslverr,
  (* X_INTERFACE_INFO = "xilinx.com:signal:interrupt:1.0 irq INTERRUPT" *)
  (* X_INTERFACE_PARAMETER = "SENSITIVITY LEVEL_HIGH" *)
  output wire        irq,
  output wire [31:0] m_axi_awaddr,
  output wire [7:0]  m_axi_awlen,
  output wire [2:0]  m_axi_awsize,
  output wire [1:0]  m_axi_awburst,
  output wire [3:0]  m_axi_awcache,
  output wire [2:0]  m_axi_awprot,
  output wire        m_axi_awvalid,
  input  wire        m_axi_awready,
  output wire [63:0] m_axi_wdata,
  output wire [7:0]  m_axi_wstrb,
  output wire        m_axi_wlast,
  output wire        m_axi_wvalid,
  input  wire        m_axi_wready,
  input  wire [1:0]  m_axi_bresp,
  input  wire        m_axi_bvalid,
  output wire        m_axi_bready,
  output wire [31:0] m_axi_araddr,
  output wire [7:0]  m_axi_arlen,
  output wire [2:0]  m_axi_arsize,
  output wire [1:0]  m_axi_arburst,
  output wire [3:0]  m_axi_arcache,
  output wire [2:0]  m_axi_arprot,
  output wire        m_axi_arvalid,
  input  wire        m_axi_arready,
  input  wire [63:0] m_axi_rdata,
  input  wire [1:0]  m_axi_rresp,
  input  wire        m_axi_rlast,
  input  wire        m_axi_rvalid,
  output wire        m_axi_rready
);
  wire        req_valid, req_ready, req_we, r_valid, r_ready, r_err, w_valid, w_ready, w_done, w_err;
  wire [31:0] req_addr;
  wire [4:0]  req_len;
  wire [63:0] r_data, w_data;
  assign s_apb_pslverr = 1'b0;

  npu_top #(.WB(WB)) u_npu (
    .clk(clk), .rst_n(rst_n),
    .psel(s_apb_psel), .penable(s_apb_penable), .pwrite(s_apb_pwrite), .paddr(s_apb_paddr[7:0]),
    .pwdata(s_apb_pwdata), .prdata(s_apb_prdata), .pready(s_apb_pready), .irq(irq),
    .m_req_valid(req_valid), .m_req_ready(req_ready), .m_req_we(req_we), .m_req_addr(req_addr), .m_req_len(req_len),
    .m_rvalid(r_valid), .m_rready(r_ready), .m_rdata(r_data), .m_rerr(r_err),
    .m_wvalid(w_valid), .m_wready(w_ready), .m_wdata(w_data), .m_wdone(w_done), .m_werr(w_err)
  );

  npu_axi u_axi (
    .clk(clk), .rst_n(rst_n),
    .m_req_valid(req_valid), .m_req_ready(req_ready), .m_req_we(req_we), .m_req_addr(req_addr), .m_req_len(req_len),
    .m_rvalid(r_valid), .m_rready(r_ready), .m_rdata(r_data), .m_rerr(r_err),
    .m_wvalid(w_valid), .m_wready(w_ready), .m_wdata(w_data), .m_wdone(w_done), .m_werr(w_err),
    .m_axi_awaddr(m_axi_awaddr), .m_axi_awlen(m_axi_awlen), .m_axi_awsize(m_axi_awsize), .m_axi_awburst(m_axi_awburst),
    .m_axi_awcache(m_axi_awcache), .m_axi_awprot(m_axi_awprot), .m_axi_awvalid(m_axi_awvalid), .m_axi_awready(m_axi_awready),
    .m_axi_wdata(m_axi_wdata), .m_axi_wstrb(m_axi_wstrb), .m_axi_wlast(m_axi_wlast), .m_axi_wvalid(m_axi_wvalid), .m_axi_wready(m_axi_wready),
    .m_axi_bresp(m_axi_bresp), .m_axi_bvalid(m_axi_bvalid), .m_axi_bready(m_axi_bready),
    .m_axi_araddr(m_axi_araddr), .m_axi_arlen(m_axi_arlen), .m_axi_arsize(m_axi_arsize), .m_axi_arburst(m_axi_arburst),
    .m_axi_arcache(m_axi_arcache), .m_axi_arprot(m_axi_arprot), .m_axi_arvalid(m_axi_arvalid), .m_axi_arready(m_axi_arready),
    .m_axi_rdata(m_axi_rdata), .m_axi_rresp(m_axi_rresp), .m_axi_rlast(m_axi_rlast), .m_axi_rvalid(m_axi_rvalid), .m_axi_rready(m_axi_rready)
  );

  wire unused_ok = &{1'b0, s_apb_paddr[31:8]};
endmodule
