// npu_mem.sv (soc_v0 spec v0.4) : memory port of the NPU (64 bits, bursts of 1 to 16 words)
// -> memory channel of the CPU core (32 bits), shared with the Sobel coprocessor (mem_arb).
//   read    IDLE -> READ ------------------> IDLE   low half first
//   write   IDLE -> WRITE -> LAST -> BACK -> IDLE
//   address outside the RAM
//           IDLE -> BAD_R -----------------> IDLE   every word with m_rerr
//           IDLE -> BAD_W -> BAD_D --------> IDLE   m_wdone together with m_werr
// The channel does not say when a write is in the RAM: a request that is taken can still
// wait in the core. It does everything in order, though. So the last word of a burst is
// read back (LAST: request, BACK: answer), and only then m_wdone is given.
// The channel looks only at the low address bits, hence the check for the RAM here.
module npu_mem #(
  parameter logic [31:0] RAM_BASE = 32'h8000_0000,
  parameter int          RAM_AW   = 18,     // bytes, 18: 256 KB
  parameter int          TURN     = 32      // see mem_arb.sv
)(
  input  logic        clk,
  input  logic        rst,                  // synchronous, active high, like the rest of the SoC
  // memory port of npu_top
  input  logic        m_req_valid,
  output logic        m_req_ready,
  input  logic        m_req_we,
  input  logic [31:0] m_req_addr,           // multiple of 8, a burst stays within 128 bytes
  input  logic [4:0]  m_req_len,            // 1 .. 16
  output logic        m_rvalid,
  input  logic        m_rready,
  output logic [63:0] m_rdata,
  output logic        m_rerr,
  input  logic        m_wvalid,
  output logic        m_wready,
  input  logic [63:0] m_wdata,
  output logic        m_wdone,
  output logic        m_werr,
  // memory channel of the Sobel coprocessor
  input  logic        c_req_valid,
  output logic        c_req_ready,
  input  logic [31:0] c_req_addr,
  input  logic        c_req_read,
  input  logic [31:0] c_req_wdata,
  input  logic [3:0]  c_req_wmask,
  output logic        c_rsp_valid,
  input  logic        c_rsp_ready,
  output logic [31:0] c_rsp_rdata,
  // memory channel of the core
  output logic        nice_mem_req_valid,
  input  logic        nice_mem_req_ready,
  output logic [31:0] nice_mem_req_addr,
  output logic        nice_mem_req_read,
  output logic [31:0] nice_mem_req_wdata,
  output logic [3:0]  nice_mem_req_wmask,
  input  logic        nice_mem_rsp_valid,
  output logic        nice_mem_rsp_ready,
  input  logic [31:0] nice_mem_rsp_rdata
);
  typedef enum logic [2:0] {IDLE, READ, WRITE, LAST, BACK, BAD_R, BAD_W, BAD_D} state_t;
  state_t              state;
  logic [RAM_AW-1:2]   addr;                // next 32-bit word of the channel
  logic [5:0]          ask;                 // READ: 32-bit words not asked for yet
  logic [4:0]          words;               // 64-bit words the NPU has not got / given yet
  logic                half;                // the high half is next
  logic [31:0]         low;                 // low half, waits for the high one
  logic                in_ram;
  assign in_ram = m_req_addr[31:RAM_AW] == RAM_BASE[31:RAM_AW];

  logic        a_req_valid, a_req_ready, a_req_read, a_rsp_valid, a_rsp_ready, go, got;
  logic [31:0] a_req_addr, a_req_wdata, a_rsp_rdata;
  assign go  = a_req_valid && a_req_ready;
  assign got = a_rsp_valid && a_rsp_ready;

  always_ff @(posedge clk) begin
    if (rst) state <= IDLE;
    else
      unique case (state)
        IDLE:
          if (m_req_valid) state <= m_req_we ? (in_ram ? WRITE : BAD_W) : (in_ram ? READ : BAD_R);
        READ:
          if (got && half && words == 5'd1) state <= IDLE;
        WRITE:
          if (go && half && words == 5'd1) state <= LAST;
        LAST:
          if (go) state <= BACK;
        BACK:
          if (got) state <= IDLE;
        BAD_R:
          if (m_rready && words == 5'd1) state <= IDLE;
        BAD_W:
          if (m_wvalid && words == 5'd1) state <= BAD_D;
        default:                            // BAD_D
          state <= IDLE;
      endcase

    if (state == IDLE) begin
      addr  <= {m_req_addr[RAM_AW-1:3], 1'b0};
      ask   <= {m_req_len, 1'b0};
      words <= m_req_len;
      half  <= 1'b0;
    end else begin
      if (go && !(state == WRITE && half && words == 5'd1)) addr <= addr + 1'b1;    // LAST reads the same word again
      if (go) ask <= ask - 6'd1;
      if (state == READ ? got : go) half <= !half;
      if ((m_rvalid && m_rready) || (m_wvalid && m_wready)) words <= words - 5'd1;
    end
    if (got && !half) low <= a_rsp_rdata;
  end

  // ---- to the NPU ----
  assign m_req_ready = state == IDLE;
  assign m_rvalid    = (state == READ && a_rsp_valid && half) || state == BAD_R;
  assign m_rdata     = {a_rsp_rdata, low};
  assign m_rerr      = state == BAD_R;
  assign m_wready    = (state == WRITE && a_req_ready && half) || state == BAD_W;
  assign m_wdone     = (state == BACK && a_rsp_valid) || state == BAD_D;
  assign m_werr      = state == BAD_D;

  // ---- to the channel ----
  assign a_req_valid = (state == READ && ask != '0) || (state == WRITE && m_wvalid) || state == LAST;
  assign a_req_read  = state != WRITE;
  assign a_req_addr  = {RAM_BASE[31:RAM_AW], addr, 2'b00};
  assign a_req_wdata = half ? m_wdata[63:32] : m_wdata[31:0];
  assign a_rsp_ready = state == BACK || !half || m_rready;
  mem_arb #(.TURN(TURN)) u_arb (
    .clk, .rst,
    .a_req_valid, .a_req_ready, .a_req_addr, .a_req_read, .a_req_wdata, .a_req_wmask(4'hF), .a_rsp_valid, .a_rsp_ready, .a_rsp_rdata,
    .c_req_valid, .c_req_ready, .c_req_addr, .c_req_read, .c_req_wdata, .c_req_wmask, .c_rsp_valid, .c_rsp_ready, .c_rsp_rdata,
    .nice_mem_req_valid, .nice_mem_req_ready, .nice_mem_req_addr, .nice_mem_req_read, .nice_mem_req_wdata, .nice_mem_req_wmask,
    .nice_mem_rsp_valid, .nice_mem_rsp_ready, .nice_mem_rsp_rdata
  );

  wire unused_ok = &{1'b0, m_req_addr[2:0]};

endmodule
