// npu_cdc.sv (soc_v1 spec v0.4) : between npu_top on clk_npu and the rest of the SoC on clk_cpu.
// Everything that goes from one clock to the other goes through here, nothing anywhere else.
//   registers  CPU -> NPU  u_apb   handshake, the read data comes back with the answer
//   requests   NPU -> CPU  u_req   handshake
//   write data NPU -> CPU  u_wr    FIFO
//   read data  CPU -> NPU  u_rd    FIFO, m_rerr goes along with its word
//   m_wdone    CPU -> NPU  u_done  handshake, one cycle here and one cycle there
//   irq        NPU -> CPU  u_irq   synchroniser
//   reset      both ways   see below
// Names: n_* on the side of the NPU, without n_ on the side of the CPU.
// clk_cpu must not be slower than clk_npu.
module npu_cdc (
  input  logic        clk_cpu,
  input  logic        rst,                  // a register on clk_cpu, active high
  input  logic        clk_npu,
  output logic        n_rst_n,              // to npu_top
  // registers: from the APB bridge ...
  input  logic        psel,
  input  logic        penable,
  input  logic        pwrite,
  input  logic [7:0]  paddr,
  input  logic [31:0] pwdata,
  output logic        pready,
  output logic [31:0] prdata,
  output logic        irq,
  // ... to the NPU
  output logic        n_psel,
  output logic        n_penable,
  output logic        n_pwrite,
  output logic [7:0]  n_paddr,
  output logic [31:0] n_pwdata,
  input  logic        n_pready,
  input  logic [31:0] n_prdata,
  input  logic        n_irq,                // comes straight from a register in npu_regs
  // memory port: from the NPU ...
  input  logic        n_req_valid,
  output logic        n_req_ready,
  input  logic        n_req_we,
  input  logic [31:0] n_req_addr,
  input  logic [4:0]  n_req_len,
  output logic        n_rvalid,
  input  logic        n_rready,
  output logic [63:0] n_rdata,
  output logic        n_rerr,
  input  logic        n_wvalid,
  output logic        n_wready,
  input  logic [63:0] n_wdata,
  output logic        n_wdone,
  output logic        n_werr,
  // ... to npu_mem
  output logic        m_req_valid,
  input  logic        m_req_ready,
  output logic        m_req_we,
  output logic [31:0] m_req_addr,
  output logic [4:0]  m_req_len,
  input  logic        m_rvalid,
  output logic        m_rready,
  input  logic [63:0] m_rdata,
  input  logic        m_rerr,
  output logic        m_wvalid,
  input  logic        m_wready,
  output logic [63:0] m_wdata,
  input  logic        m_wdone,
  input  logic        m_werr
);
  // ---- reset ----
  // rst stops both halves at once, without a clock edge: whatever the counters and toggles do while
  // they go back to 0, nobody looks. Then the half of the NPU comes out first, 11 edges of clk_npu
  // after rst (3 in the synchroniser, 8 more), npu_top one later, and the half of the CPU when it
  // has seen that. Until then an access to the registers waits in u_apb.
  // Only the synchroniser sees rst itself; the registers behind it are reset by its output, which
  // falls with rst and rises with clk_npu.
  logic       n_up, c_up, c_rst_n;                  // c_rst_n: reset of the half of the CPU
  (* keep = "true" *) logic h_rst_n;                // of the half of the NPU. keep: not merged with n_hold[7]
  logic [7:0] n_hold;                               // n_hold[7] goes up together with h_rst_n
  cdc_rst u_n_up (.clk(clk_npu), .rst, .up(n_up));
  always_ff @(posedge clk_npu or negedge n_up)
    if (!n_up) begin
      n_hold  <= '0;
      h_rst_n <= 1'b0;
      n_rst_n <= 1'b0;
    end else begin
      n_hold  <= {n_hold[6:0], 1'b1};
      h_rst_n <= n_hold[6];
      n_rst_n <= n_hold[7];
    end
  cdc_sync u_c_up (.clk(clk_cpu), .rst_n(!rst), .d(n_rst_n), .q(c_up));
  always_ff @(posedge clk_cpu or posedge rst)
    if (rst) c_rst_n <= 1'b0;
    else     c_rst_n <= c_up;

  // ---- registers, side of the CPU: one request per access, sent in the setup cycle ----
  logic asked, a_ready, a_done;
  always_ff @(posedge clk_cpu or negedge c_rst_n)
    if (!c_rst_n)                         asked <= 1'b0;
    else if (psel && !asked && a_ready)   asked <= 1'b1;
    else if (a_done)                      asked <= 1'b0;
  assign pready = a_done;

  // ---- registers, side of the NPU: setup, access, two cycles of waiting, answer ----
  // irq follows a write to CTRL one cycle after the access. It has to be on its way before the
  // answer, or an interrupt handler could return and find the old interrupt still there.
  logic        d_valid;
  logic [1:0]  after;
  logic [31:0] n_rd;
  assign n_psel = d_valid && after == 2'b00;
  always_ff @(posedge clk_npu or negedge h_rst_n)
    if (!h_rst_n) begin
      n_penable <= 1'b0;
      after     <= 2'b00;
    end else begin
      n_penable <= n_psel && !(n_penable && n_pready);
      after     <= {after[0], n_penable && n_pready};
    end
  always_ff @(posedge clk_npu)
    if (n_penable && n_pready) n_rd <= n_prdata;
  cdc_hand #(.W(41), .RW(32)) u_apb (
    .s_clk(clk_cpu), .s_rst_n(c_rst_n), .s_valid(psel && !asked), .s_ready(a_ready), .s_data({pwrite, paddr, pwdata}), .s_done(a_done), .s_ret(prdata),
    .d_clk(clk_npu), .d_rst_n(h_rst_n), .d_valid, .d_ready(after[1]), .d_data({n_pwrite, n_paddr, n_pwdata}), .d_ret(n_rd));

  // ---- memory ----
  logic req_done, req_ret, done_ready, done_done, done_ret, n_err;
  cdc_hand #(.W(38), .RW(1)) u_req (
    .s_clk(clk_npu), .s_rst_n(h_rst_n), .s_valid(n_req_valid), .s_ready(n_req_ready), .s_data({n_req_we, n_req_addr, n_req_len}), .s_done(req_done), .s_ret(req_ret),
    .d_clk(clk_cpu), .d_rst_n(c_rst_n), .d_valid(m_req_valid), .d_ready(m_req_ready), .d_data({m_req_we, m_req_addr, m_req_len}), .d_ret(1'b0));
  // at most 16 words are on their way: the NPU starts a burst after it has got all of the last one.
  // So neither FIFO is ever in the way, m_rready is 1 whenever there is a word
  cdc_fifo #(.W(64)) u_wr (
    .w_clk(clk_npu), .w_rst_n(h_rst_n), .w_valid(n_wvalid), .w_ready(n_wready), .w_data(n_wdata),
    .r_clk(clk_cpu), .r_rst_n(c_rst_n), .r_valid(m_wvalid), .r_ready(m_wready), .r_data(m_wdata));
  cdc_fifo #(.W(65)) u_rd (
    .w_clk(clk_cpu), .w_rst_n(c_rst_n), .w_valid(m_rvalid), .w_ready(m_rready), .w_data({m_rerr, m_rdata}),
    .r_clk(clk_npu), .r_rst_n(h_rst_n), .r_valid(n_rvalid), .r_ready(n_rready), .r_data({n_rerr, n_rdata}));
  // one m_wdone per burst, the handshake is free again long before the next one
  cdc_hand #(.W(1), .RW(1)) u_done (
    .s_clk(clk_cpu), .s_rst_n(c_rst_n), .s_valid(m_wdone), .s_ready(done_ready), .s_data(m_werr), .s_done(done_done), .s_ret(done_ret),
    .d_clk(clk_npu), .d_rst_n(h_rst_n), .d_valid(n_wdone), .d_ready(1'b1), .d_data(n_err), .d_ret(1'b0));
  assign n_werr = n_wdone && n_err;

  // ---- interrupt ----
  cdc_sync u_irq (.clk(clk_cpu), .rst_n(c_rst_n), .d(n_irq), .q(irq));

  wire unused_ok = &{1'b0, penable, req_done, req_ret, done_ready, done_done, done_ret};
endmodule
