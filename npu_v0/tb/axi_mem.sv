// axi_mem.sv : memory behind an AXI4 port, with random or fixed speed, errors on
// demand and a check of the rules of AXI for the master. Same knobs and names as
// mem_model.sv, so the testbenches can use either. While a valid is 0 the other
// signals of its channel are garbage. A write is in mem[] when its response is given.
//   aw_mode 0  address and data are taken independently
//           1  the address only after WVALID was seen
//           2  data only after the address
//           3  the address only after all the data was taken
module axi_mem #(
  parameter int AW = 14                     // 64-bit words
)(
  input  logic        clk, rst_n,
  input  logic [31:0] m_axi_awaddr,
  input  logic [7:0]  m_axi_awlen,
  input  logic [2:0]  m_axi_awsize,
  input  logic [1:0]  m_axi_awburst,
  input  logic        m_axi_awvalid,
  output logic        m_axi_awready,
  input  logic [63:0] m_axi_wdata,
  input  logic [7:0]  m_axi_wstrb,
  input  logic        m_axi_wlast,
  input  logic        m_axi_wvalid,
  output logic        m_axi_wready,
  output logic [1:0]  m_axi_bresp,
  output logic        m_axi_bvalid,
  input  logic        m_axi_bready,
  input  logic [31:0] m_axi_araddr,
  input  logic [7:0]  m_axi_arlen,
  input  logic [2:0]  m_axi_arsize,
  input  logic [1:0]  m_axi_arburst,
  input  logic        m_axi_arvalid,
  output logic        m_axi_arready,
  output logic [63:0] m_axi_rdata,
  output logic [1:0]  m_axi_rresp,
  output logic        m_axi_rlast,
  output logic        m_axi_rvalid,
  input  logic        m_axi_rready
);
  logic [63:0] mem [1 << AW];
  int  p_req = 100, p_r = 100, p_w = 100, lat_lo = 1, lat_hi = 1, bad_read = -1, bad_write = -1, aw_mode = 0;
  int  err = 0, bursts = 0;
  bit  on = 1'b0;

  bit          rd_on = 1'b0, aw_got = 1'b0, w_got = 1'b0, saw_w = 1'b0;
  int          r_addr, r_left, r_wait, w_n = 0, w_wait, aw_addr, aw_len;
  logic [63:0] w_data [256];
  logic        busy;
  assign busy = rd_on || aw_got || w_got || w_n > 0 || m_axi_bvalid || m_axi_arvalid || m_axi_awvalid || m_axi_wvalid;

  function automatic bit chance(int p);
    return int'($urandom_range(99)) < p;
  endfunction
  function automatic void bad(string what);
    err++;
    if (err <= 3) $display("AXI: %s, time %0t", what, $time);
  endfunction
  function automatic void address(logic [31:0] a, logic [7:0] len, logic [2:0] size, logic [1:0] burst);
    bursts++;
    if (a[2:0] != 0) bad("address is not a multiple of 8");
    if (size != 3'd3 || burst != 2'b01) bad("size or burst type");
    if (len > 15) bad("more than 16 words, not possible with AXI3");
    if (int'(a[11:0]) + 8 * (int'(len) + 1) > 4096) bad("burst crosses 4 KB");
    if (a[31:3] + 29'(len) >= 29'(1 << AW)) bad("outside of the memory");
  endfunction

  // what was offered and not taken in the last cycle must still be there
  logic         q_ar = 1'b0, q_aw = 1'b0, q_w = 1'b0;
  logic [44:0]  q_ara, q_awa;
  logic [72:0]  q_wd;

  initial {m_axi_awready, m_axi_wready, m_axi_bvalid, m_axi_arready, m_axi_rvalid} = '0;

  always @(posedge clk)
    if (!rst_n) begin
      {rd_on, aw_got, w_got, saw_w, q_ar, q_aw, q_w} = '0;
      w_n = 0;
      {m_axi_awready, m_axi_wready, m_axi_bvalid, m_axi_arready, m_axi_rvalid} <= '0;
    end else if (on) begin
      if (q_ar && (!m_axi_arvalid || {m_axi_araddr, m_axi_arlen, m_axi_arsize, m_axi_arburst} != q_ara)) bad("AR changed before it was taken");
      if (q_aw && (!m_axi_awvalid || {m_axi_awaddr, m_axi_awlen, m_axi_awsize, m_axi_awburst} != q_awa)) bad("AW changed before it was taken");
      if (q_w && (!m_axi_wvalid || {m_axi_wdata, m_axi_wstrb, m_axi_wlast} != q_wd))                     bad("W changed before it was taken");
      q_ar  = m_axi_arvalid && !m_axi_arready;
      q_aw  = m_axi_awvalid && !m_axi_awready;
      q_w   = m_axi_wvalid && !m_axi_wready;
      q_ara = {m_axi_araddr, m_axi_arlen, m_axi_arsize, m_axi_arburst};
      q_awa = {m_axi_awaddr, m_axi_awlen, m_axi_awsize, m_axi_awburst};
      q_wd  = {m_axi_wdata, m_axi_wstrb, m_axi_wlast};

      // ---- read ----
      if (m_axi_rvalid && m_axi_rready) begin
        m_axi_rvalid <= 1'b0;
        r_addr++;
        r_left--;
        if (r_left == 0) rd_on = 1'b0;
      end
      if (m_axi_rready && !rd_on && !(m_axi_rvalid)) bad("RREADY without a read");
      if (m_axi_arvalid && m_axi_arready) begin
        address(m_axi_araddr, m_axi_arlen, m_axi_arsize, m_axi_arburst);
        if (rd_on || aw_got || w_n > 0) bad("two bursts at a time");
        rd_on  = 1'b1;
        r_addr = int'(m_axi_araddr[31:3]);
        r_left = int'(m_axi_arlen) + 1;
        r_wait = int'($urandom_range(lat_hi, lat_lo));
      end else if (rd_on) begin
        if (r_wait > 1) r_wait--;
      end
      if (rd_on && r_wait <= 1 && r_left > 0 && !(m_axi_arvalid && m_axi_arready) && (!m_axi_rvalid || m_axi_rready) && chance(p_r)) begin
        m_axi_rvalid <= 1'b1;
        m_axi_rdata  <= mem[AW'(r_addr)];
        m_axi_rlast  <= r_left == 1;
        m_axi_rresp  <= r_addr == bad_read ? (chance(50) ? 2'b10 : 2'b11) : 2'b00;
      end else if (!m_axi_rvalid || m_axi_rready) begin
        m_axi_rdata <= {$urandom, $urandom};
        m_axi_rlast <= chance(50);
        m_axi_rresp <= 2'($urandom);
      end
      m_axi_arready <= !rd_on && !(m_axi_arvalid && m_axi_arready) && chance(p_req);

      // ---- write ----
      if (m_axi_bvalid && m_axi_bready) begin
        m_axi_bvalid <= 1'b0;
        saw_w = 1'b0;
      end
      if (m_axi_wvalid) saw_w = 1'b1;
      if (m_axi_awvalid && m_axi_awready) begin
        address(m_axi_awaddr, m_axi_awlen, m_axi_awsize, m_axi_awburst);
        if (rd_on || aw_got) bad("two bursts at a time");
        aw_got  = 1'b1;
        aw_addr = int'(m_axi_awaddr[31:3]);
        aw_len  = int'(m_axi_awlen) + 1;
      end
      if (m_axi_wvalid && m_axi_wready) begin
        if (w_got) bad("data after WLAST");
        if (m_axi_wstrb != 8'hFF) bad("WSTRB");
        w_data[w_n % 256] = m_axi_wdata;
        w_n++;
        if (m_axi_wlast) begin
          w_got  = 1'b1;
          w_wait = int'($urandom_range(lat_hi, lat_lo));
        end
      end
      if (m_axi_bready && !(aw_got && w_got) && !m_axi_bvalid) bad("BREADY before the burst is complete");
      if (aw_got && w_got) begin
        if (w_wait > 1) w_wait--;
        else begin
          if (w_n != aw_len) bad($sformatf("%0d words with WLAST, but AWLEN says %0d", w_n, aw_len));
          m_axi_bresp <= 2'b00;
          for (int i = 0; i < w_n; i++) if (aw_addr + i == bad_write) m_axi_bresp <= 2'b10;
          if (!(bad_write >= aw_addr && bad_write < aw_addr + w_n))
            for (int i = 0; i < w_n; i++) mem[AW'(aw_addr + i)] = w_data[i];
          m_axi_bvalid <= 1'b1;
          {aw_got, w_got} = '0;
          w_n = 0;
        end
      end else if (!m_axi_bvalid) m_axi_bresp <= 2'($urandom);
      m_axi_awready <= !aw_got && !(m_axi_awvalid && m_axi_awready) && chance(p_req) &&
                       (aw_mode == 1 ? saw_w : aw_mode == 3 ? w_got : 1'b1);
      m_axi_wready  <= !w_got && !(m_axi_wvalid && m_axi_wready && m_axi_wlast) && chance(p_w) && (aw_mode != 2 || aw_got);
    end
endmodule
