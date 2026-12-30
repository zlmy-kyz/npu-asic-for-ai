// npu_axi.sv (npu_v0 spec v0.7), FPGA only : memory port of the NPU -> AXI4 master,
// 64 bits, one burst at a time, 1 to 16 words, never across 128 bytes. So it also
// fits AXI3 behind a protocol converter (HP port of the Zynq).
//   read   IDLE -> RADDR -> RDATA ------> IDLE
//   write  IDLE -> WRITE -> WRESP ------> IDLE     address and data at the same time
// A master must not wait for AWREADY before it raises WVALID: a slave may wait for the
// data before it takes the address. An error of the memory does not change the
// sequence, it is handed on (m_rerr, m_werr).
// Data goes through without a register. Reset it together with the NPU, but not when
// the NPU is only cleared through its registers.
module npu_axi (
  input  logic        clk,
  input  logic        rst_n,                // synchronous, active low
  // memory port of the NPU
  input  logic        m_req_valid,
  output logic        m_req_ready,
  input  logic        m_req_we,
  input  logic [31:0] m_req_addr,
  input  logic [4:0]  m_req_len,
  output logic        m_rvalid,
  input  logic        m_rready,
  output logic [63:0] m_rdata,
  output logic        m_rerr,
  input  logic        m_wvalid,
  output logic        m_wready,
  input  logic [63:0] m_wdata,
  output logic        m_wdone,
  output logic        m_werr,
  // AXI4 master
  output logic [31:0] m_axi_awaddr,
  output logic [7:0]  m_axi_awlen,
  output logic [2:0]  m_axi_awsize,
  output logic [1:0]  m_axi_awburst,
  output logic [3:0]  m_axi_awcache,
  output logic [2:0]  m_axi_awprot,
  output logic        m_axi_awvalid,
  input  logic        m_axi_awready,
  output logic [63:0] m_axi_wdata,
  output logic [7:0]  m_axi_wstrb,
  output logic        m_axi_wlast,
  output logic        m_axi_wvalid,
  input  logic        m_axi_wready,
  input  logic [1:0]  m_axi_bresp,
  input  logic        m_axi_bvalid,
  output logic        m_axi_bready,
  output logic [31:0] m_axi_araddr,
  output logic [7:0]  m_axi_arlen,
  output logic [2:0]  m_axi_arsize,
  output logic [1:0]  m_axi_arburst,
  output logic [3:0]  m_axi_arcache,
  output logic [2:0]  m_axi_arprot,
  output logic        m_axi_arvalid,
  input  logic        m_axi_arready,
  input  logic [63:0] m_axi_rdata,
  input  logic [1:0]  m_axi_rresp,
  input  logic        m_axi_rlast,
  input  logic        m_axi_rvalid,
  output logic        m_axi_rready
);
  typedef enum logic [2:0] {IDLE, RADDR, RDATA, WRITE, WRESP} state_t;
  state_t      state;
  logic [31:0] addr;
  logic [4:0]  len, sent;                   // words of the burst; words already sent
  logic        aw_left, w_left;             // address, data not taken yet
  logic        aw_go, w_go;
  assign aw_go = m_axi_awvalid && m_axi_awready;
  assign w_go  = m_axi_wvalid && m_axi_wready;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      state   <= IDLE;
      aw_left <= 1'b0;
      w_left  <= 1'b0;
    end else
      unique case (state)
        IDLE:
          if (m_req_valid) begin
            state   <= m_req_we ? WRITE : RADDR;
            aw_left <= m_req_we;
            w_left  <= m_req_we;
          end
        RADDR:
          if (m_axi_arready) state <= RDATA;
        RDATA:
          if (m_axi_rvalid && m_rready && m_axi_rlast) state <= IDLE;
        WRITE: begin
          if (aw_go)               aw_left <= 1'b0;
          if (w_go && m_axi_wlast) w_left  <= 1'b0;
          if ((aw_go || !aw_left) && (!w_left || (w_go && m_axi_wlast))) state <= WRESP;
        end
        default:                            // WRESP
          if (m_axi_bvalid) state <= IDLE;
      endcase
    if (state == IDLE) begin
      addr <= m_req_addr;
      len  <= m_req_len;
      sent <= '0;
    end else if (w_go) sent <= sent + 5'd1;
  end

  // ---- to the NPU ----
  assign m_req_ready = state == IDLE;
  assign m_rvalid    = state == RDATA && m_axi_rvalid;
  assign m_rdata     = m_axi_rdata;
  assign m_rerr      = m_axi_rresp[1];      // SLVERR, DECERR
  assign m_wready    = w_left && m_axi_wready;
  assign m_wdone     = state == WRESP && m_axi_bvalid;
  assign m_werr      = m_axi_bresp[1];

  // ---- to the memory ----
  logic [7:0] beats;
  assign beats         = {3'd0, len} - 8'd1;
  assign m_axi_arvalid = state == RADDR;
  assign m_axi_araddr  = addr;
  assign m_axi_arlen   = beats;
  assign m_axi_rready  = state == RDATA && m_rready;
  assign m_axi_awvalid = aw_left;
  assign m_axi_awaddr  = addr;
  assign m_axi_awlen   = beats;
  assign m_axi_wvalid  = w_left && m_wvalid;
  assign m_axi_wdata   = m_wdata;
  assign m_axi_wlast   = sent == beats[4:0];
  assign m_axi_wstrb   = '1;
  assign m_axi_bready  = state == WRESP;
  // 8 bytes a word, rising addresses, normal memory (what Xilinx recommends)
  assign {m_axi_arsize, m_axi_arburst, m_axi_arcache, m_axi_arprot} = {3'd3, 2'b01, 4'b0011, 3'b000};
  assign {m_axi_awsize, m_axi_awburst, m_axi_awcache, m_axi_awprot} = {3'd3, 2'b01, 4'b0011, 3'b000};

  wire unused_ok = &{1'b0, m_axi_rresp[0], m_axi_bresp[0]};

endmodule
