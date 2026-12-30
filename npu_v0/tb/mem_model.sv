// mem_model.sv : external memory behind the memory port of the NPU, with random or
// fixed speed, errors on demand, and a check of the rules of the port (spec, "片外的
// 内存口"). A write is only in mem[] when m_wdone says so. The knobs are set by the
// testbench; percentages are per cycle.
module mem_model #(
  parameter int AW = 14                     // 64-bit words
)(
  input  logic        clk,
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
  output logic        m_werr
);
  logic [63:0] mem [1 << AW];
  int  p_req = 100, p_r = 100, p_w = 100;   // ready to take a request, next word there, takes a word
  int  lat_lo = 1, lat_hi = 1;              // cycles from the request to the first word / last word to m_wdone
  int  bad_read = -1, bad_write = -1;       // word address that gives an error
  int  err = 0, bursts = 0;
  bit  busy = 1'b0;
  bit  on = 1'b0;                           // set by the testbench after the first reset: before it all is random

  int          left, wait_n, addr;
  bit          we, landing;
  logic [63:0] w_data [16];
  int          w_n;
  bit          w_bad;
  logic        q_valid = 1'b0, q_we, qw_valid = 1'b0;    // what was offered and not taken in the last cycle
  logic [31:0] q_addr;
  logic [4:0]  q_len;
  logic [63:0] qw_data;

  function automatic bit chance(int p);
    return int'($urandom_range(99)) < p;
  endfunction
  function automatic void bad(string what);
    err++;
    if (err <= 3) $display("memory port: %s, time %0t", what, $time);
  endfunction

  initial {m_req_ready, m_rvalid, m_rerr, m_wready, m_wdone, m_werr} = '0;

  always @(posedge clk) if (on) begin
    m_wdone <= 1'b0;
    m_werr  <= 1'b0;
    // rules
    if (q_valid && (!m_req_valid || {m_req_we, m_req_addr, m_req_len} != {q_we, q_addr, q_len})) bad("request changed before it was taken");
    if (qw_valid && (!m_wvalid || m_wdata != qw_data)) bad("write data changed before it was taken");
    q_valid  <= m_req_valid && !m_req_ready;
    {q_we, q_addr, q_len} <= {m_req_we, m_req_addr, m_req_len};
    qw_valid <= m_wvalid && !m_wready;
    qw_data  <= m_wdata;
    if (m_req_valid && busy) bad("request while a burst is under way");
    if (m_wvalid && !(busy && we && left > 0)) bad("write data without a request");
    if (m_rready && !(busy && !we && left > 0)) bad("ready for data that nobody asked for");

    m_req_ready <= !busy && !(m_req_valid && m_req_ready) && chance(p_req);
    if (m_req_valid && m_req_ready) begin
      bursts++;
      if (m_req_addr[2:0] != 0) bad("address is not a multiple of 8");
      if (m_req_len == 0 || m_req_len > 16) bad("length");
      if (int'(m_req_addr[6:3]) + int'(m_req_len) > 16) bad("burst crosses 128 bytes");
      if (m_req_addr[31:3] + 29'(m_req_len) > 29'(1 << AW)) bad("outside of the memory");
      busy    = 1'b1;
      we      = m_req_we;
      addr    = int'(m_req_addr[31:3]);
      left    = int'(m_req_len);
      wait_n  = int'($urandom_range(lat_hi, lat_lo));
      w_n     = 0;
      w_bad   = 1'b0;
      landing = 1'b0;
    end
    // read
    if (m_rvalid && m_rready) begin
      m_rvalid <= 1'b0;
      left--;
      addr++;
      if (left == 0) busy = 1'b0;
    end
    if (busy && !we) begin
      if (wait_n > 1) wait_n--;
      else if (left > 0 && (!m_rvalid || m_rready)) begin
        if (chance(p_r)) begin
          m_rvalid <= 1'b1;
          m_rdata  <= mem[AW'(addr)];
          m_rerr   <= addr == bad_read;
        end else begin
          m_rdata <= {$urandom, $urandom};
          m_rerr  <= chance(50);
        end
      end
    end
    // write
    if (m_wvalid && m_wready) begin
      w_data[w_n] = m_wdata;
      if (addr + w_n == bad_write) w_bad = 1'b1;
      w_n++;
      left--;
      if (left == 0) begin
        landing = 1'b1;
        wait_n  = int'($urandom_range(lat_hi, lat_lo));
      end
    end
    m_wready <= busy && we && left > 0 && chance(p_w);
    if (landing) begin
      if (wait_n > 1) wait_n--;
      else begin
        for (int i = 0; i < w_n; i++) if (!w_bad) mem[AW'(addr + i)] = w_data[i];
        m_wdone <= 1'b1;
        m_werr  <= w_bad;
        landing = 1'b0;
        busy    = 1'b0;
      end
    end
  end
endmodule
