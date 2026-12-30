// tb_dma.sv : the DMA alone, against a memory of random speed (mem_model.sv), a
// buffer port that is often busy, and a stand-in for the controller that uses up
// slices and images at random times. Every word that arrives in the buffer or in the
// memory is compared, every message is checked. One run is a random scenario:
//   normal  some images, then parts of the buffer are dumped
//   clear   halted at a random time; nothing of it may show in the next run
//   error   wrong header, or an error of the memory
// With +define+AXI the memory is behind npu_axi.sv and an AXI port (axi_mem.sv).
// +iter=N scenarios, seed by +verilator+seed+S. The last line says PASS or FAIL.
module tb_dma #(
  parameter int WB = 2
);
  localparam int AW = 14, MAXS = 12, MAXJ = 8;
  logic clk = 1'b0;
  always #5 clk = !clk;

  // ---- DUT ----
  logic        rst_n = 1'b0, run = 1'b0, resident = 1'b0, job_push = 1'b0, dump_start = 1'b0, dump_sel, halt = 1'b0;
  logic [31:0] wgt_addr, job_img, job_res, dump_dst;
  logic [11:0] img_buf_addr, res_buf_addr;
  logic [12:0] img_buf_words, res_buf_words, dump_words;
  logic [13:0] dump_addr;
  logic [1:0]  job_room;
  logic        img_done, dump_done, err_head, err_mem, busy, quiet, wt_loaded, wt_all, img_loaded;
  logic        wt_free = 1'b0, img_free = 1'b0, net_done = 1'b0;
  logic        h_valid, h_ready, h_we, h_sel, h_rvalid;
  logic [13:0] h_addr;
  logic [63:0] h_wdata, h_rdata;
  logic        m_req_valid, m_req_ready, m_req_we, m_rvalid, m_rready, m_rerr, m_wvalid, m_wready, m_wdone, m_werr;
  logic [31:0] m_req_addr;
  logic [4:0]  m_req_len;
  logic [63:0] m_rdata, m_wdata;
  npu_dma #(.WB(WB)) dut (.*);
`ifdef AXI
  logic [31:0] m_axi_awaddr, m_axi_araddr;
  logic [7:0]  m_axi_awlen, m_axi_arlen, m_axi_wstrb;
  logic [2:0]  m_axi_awsize, m_axi_arsize, m_axi_awprot, m_axi_arprot;
  logic [1:0]  m_axi_awburst, m_axi_arburst, m_axi_bresp, m_axi_rresp;
  logic [3:0]  m_axi_awcache, m_axi_arcache;
  logic [63:0] m_axi_wdata, m_axi_rdata;
  logic        m_axi_awvalid, m_axi_awready, m_axi_wvalid, m_axi_wready, m_axi_wlast, m_axi_bvalid, m_axi_bready;
  logic        m_axi_arvalid, m_axi_arready, m_axi_rvalid, m_axi_rready, m_axi_rlast;
  logic        axi_rst_n = 1'b0;            // the adapter is not reset by a clear of the NPU
  npu_axi u_axi (.*, .rst_n(axi_rst_n));
  axi_mem #(.AW(AW)) u_mem (.*, .rst_n(axi_rst_n));
`else
  mem_model #(.AW(AW)) u_mem (.*);
`endif

  // ---- scenario ----
  int  n_s, n_j, s_at [MAXS], s_len [MAXS], img_at [MAXJ], res_at [MAXJ], free_at, p_go, p_use;
  logic [63:0] res_want [MAXJ][32];
  int  err = 0, words = 0, cyc = 0, iter_n = 0, runs [3];
  bit  active = 1'b0;                       // the world below is running
  bit  ran;                                 // run was 1 since the reset

  function automatic int rnd(int lo, int hi);
    return int'($urandom_range(hi, lo));
  endfunction
  function automatic bit chance(int p);
    return rnd(0, 99) < p;
  endfunction
  function automatic void bad(string what);
    err++;
    if (err <= 5) $display("run %0d, cycle %0d: %s", iter_n, cyc, what);
  endfunction

  // ---- the buffer, its port as in the buffer spec ----
  logic [63:0] act [4096], wgt [WB * 1024];
  logic        go, h_we_q, h_sel_q;
  logic [13:0] h_addr_q;
  logic [63:0] h_wdata_q, rd_1, rd_2;
  logic        rv_1, rv_2;

  // ---- what must have happened ----
  int  sw, so, last_w, loaded;              // slice and word that must come next; cycle of the last write; slices announced
  int  iw, io, img_loads, pushed, dones;    // image and word that must come next; ...
  // the stand-in for the controller
  int  c_img, c_s, c_wait, used, frees, dones_sent;
  bit  c_run;
  int  push_wait;

  always @(posedge clk) begin
    cyc++;
    wt_free  <= 1'b0;
    img_free <= 1'b0;
    net_done <= 1'b0;
    job_push <= 1'b0;
    if (!rst_n) begin
      h_ready  <= 1'b1;
      {rv_1, rv_2, h_rvalid} <= '0;
      sw = 0; so = 0; loaded = 0; iw = 0; io = 0; img_loads = 0; pushed = 0; dones = 0;
      c_img = 0; c_s = 0; used = 0; frees = 0; dones_sent = 0; push_wait = 0;
      last_w = -9;
      ran    = 1'b0;
      c_run  = 1'b0;
      c_wait = 0;
    end else begin
      if (m_req_valid && !m_req_we && !ran && active && int'(m_req_addr[31:3]) < 9000) bad("weights before run");
      if (run) ran = 1'b1;
      // ---- buffer port ----
      go <= chance(p_go);
      if (h_ready) begin
        h_ready <= !h_valid;
        {h_we_q, h_sel_q, h_addr_q, h_wdata_q} <= {h_we, h_sel, h_addr, h_wdata};
      end else if (go) h_ready <= 1'b1;
      {rv_1, rv_2, h_rvalid} <= {!h_ready && go && !h_we_q, rv_1, rv_2};
      rd_1    <= h_sel_q ? wgt[int'(h_addr_q) % (WB * 1024)] : act[h_addr_q[11:0]];
      rd_2    <= rd_1;
      h_rdata <= rv_2 ? rd_2 : {$urandom, $urandom};
      if (!h_ready && go && h_we_q) begin
        words++;
        last_w = cyc;
        if (h_sel_q) begin
          if (active) begin
            if (int'(h_addr_q) != (resident ? s_at[sw % n_s] - s_at[0] - sw : (sw % WB) * 1024) + so) bad("weight word at a wrong address");
            if (h_wdata_q != u_mem.mem[AW'(s_at[sw % n_s] + 1 + so)]) bad("wrong weight word");
            if (resident ? sw >= n_s : sw >= used + WB) bad("write into a weight bank that is in use");
            so++;
            if (so == s_len[sw % n_s]) begin sw++; so = 0; end
          end
          wgt[int'(h_addr_q) % (WB * 1024)] = h_wdata_q;
        end else begin
          if (active) begin
            if (iw >= pushed) bad("an image that nobody queued");
            else begin
              if (int'(h_addr_q) != int'(img_buf_addr) + io) bad("image word at a wrong address");
              if (h_wdata_q != u_mem.mem[AW'(img_at[iw] + io)]) bad("wrong image word");
              if (iw > frees) bad("write over an image that is in use");
              io++;
              if (io == int'(img_buf_words)) begin iw++; io = 0; end
            end
          end
          act[h_addr_q[11:0]] = h_wdata_q;
        end
      end

      // ---- messages of the DMA ----
      if (wt_loaded) begin
        loaded++;
        if (loaded != sw || so != 0) bad("wt_loaded, but the slice is not complete");
        if (cyc != last_w + 2) bad($sformatf("wt_loaded %0d cycles after the last write", cyc - last_w));
        if (resident) bad("wt_loaded although resident");
      end
      if (active && wt_all && (!resident || sw != n_s)) bad("wt_all, but not all is there");
      if (img_loaded) begin
        img_loads++;
        if (img_loads != iw || io != 0) bad("img_loaded, but the image is not complete");
        if (cyc != last_w + 2) bad($sformatf("img_loaded %0d cycles after the last write", cyc - last_w));
      end
      if (img_done) begin
        if (dones >= dones_sent) bad("img_done without a result");
        else for (int i = 0; i < int'(res_buf_words); i++)
          if (u_mem.mem[AW'(res_at[dones] + i)] != res_want[dones][i]) begin bad("wrong result in the memory"); break; end
        dones++;
      end

      // ---- controller: images one after the other, each uses all slices ----
      if (active) begin
        if (!c_run) begin
          if (c_img < n_j && img_loads > c_img && (resident ? wt_all : loaded > used)) begin
            c_run  = 1'b1;
            c_wait = rnd(1, 40);
          end
        end else if (c_wait > 0) c_wait--;
        else if (c_s < n_s) begin           // slice c_s is used up
          if (c_s == free_at) begin img_free <= 1'b1; frees++; end
          if (!resident) begin wt_free <= 1'b1; used++; end
          c_s++;
          if (c_s < n_s && !resident && loaded <= used) c_run = 1'b1;
          c_wait = chance(p_use) ? 0 : rnd(1, 300);
        end else if (dones_sent <= dones) begin         // the result of the image before is gone
          for (int i = 0; i < int'(res_buf_words); i++) begin
            res_want[c_img][i] = {$urandom, $urandom};
            act[int'(res_buf_addr) + i] = res_want[c_img][i];
          end
          net_done <= 1'b1;
          dones_sent++;
          c_img++;
          c_s   = 0;
          c_run = 1'b0;
        end
        if (c_run && c_s < n_s && !resident && loaded <= used) c_wait = c_wait < 1 ? 1 : c_wait;    // not loaded yet
        // ---- CPU ----
        if (push_wait > 0) push_wait--;
        else if (job_room == 0) begin
          if (chance(5) && dones_sent == dones) begin   // no room, and none in the next cycles: must be ignored
            job_push <= 1'b1;
            job_img  <= $urandom;
            push_wait = 3;
          end
        end else if (pushed < n_j && chance(3)) begin
          job_push <= 1'b1;
          job_img  <= {15'd0, 14'(img_at[pushed]), 3'($urandom)};
          job_res  <= {15'd0, 14'(res_at[pushed]), 3'($urandom)};
          pushed++;
          push_wait = 3;
        end
        if (int'(job_room) > 2 - (pushed - dones) + 1) bad("job_room too large");
      end
    end
  end

  task automatic wait_for(input int what, input int limit, output bit ok);
    int t = 0, idle = 0;
    ok = 1'b1;
    forever begin
      @(negedge clk);
      idle = busy ? 0 : idle + 1;
      if (what == 0 && dones == n_j && idle > 5) return;
      if (what == 1 && quiet) return;
      if (what == 2 && (err_head || err_mem)) return;
      if (what == 3 && dump_done) return;
      t++;
      if (t > limit) begin ok = 1'b0; return; end
    end
  endtask

  task automatic scenario(input int kind);
    int at, total, slot, n, k, e;
    bit ok;
    active = 1'b0;
    @(posedge clk);
    // speed
    p_go  = chance(30) ? 100 : rnd(20, 90);
    p_use = chance(50) ? 90 : 10;           // bursts of wt_free, to meet a start in the same cycle
    u_mem.p_req = chance(40) ? 100 : rnd(10, 90);
    u_mem.p_r   = chance(40) ? 100 : rnd(10, 90);
    u_mem.p_w   = chance(40) ? 100 : rnd(10, 90);
`ifdef AXI
    u_mem.aw_mode = rnd(0, 3);
`endif
    u_mem.lat_lo = 1;
    u_mem.lat_hi = chance(40) ? 1 : rnd(1, 40);
    u_mem.bad_read  = -1;
    u_mem.bad_write = -1;
    // the weight stream; it starts at a multiple of 128 bytes
    resident = chance(30);
    n_s = rnd(1, MAXS);
    at = 16 * rnd(0, 20);
    wgt_addr = 32'(at * 8 + 8 * 0);
    total = 0;
    for (int s = 0; s < n_s; s++) begin
      s_at[s]  = at;
      s_len[s] = chance(3) ? 1024 : chance(30) ? rnd(10, 18) : rnd(10, 120);
      if (resident && total + s_len[s] > WB * 1024) begin n_s = s; break; end
      if (at + s_len[s] > 8000) begin n_s = s; break; end
      total += s_len[s];
      u_mem.mem[AW'(at)] = {8'hA5, 44'd0, 1'b0, 11'(s_len[s])};
      for (int i = 1; i <= s_len[s]; i++) u_mem.mem[AW'(at + i)] = {$urandom, $urandom};
      at += s_len[s] + 1;
    end
    u_mem.mem[AW'(s_at[n_s - 1])][11] = 1'b1;
    for (int i = at; i < at + 40; i++) u_mem.mem[AW'(i)] = {$urandom, $urandom};
    // images and results, anywhere on 8 bytes
    n_j = rnd(1, MAXJ);
    img_buf_words = 13'(rnd(1, 150));
    img_buf_addr  = 12'(rnd(0, 4095 - 200));
    res_buf_words = 13'(rnd(1, 32));
    res_buf_addr  = 12'(int'(img_buf_addr) > 2048 ? rnd(0, 2000) : rnd(2300, 4060));
    for (int j = 0; j < MAXJ; j++) begin
      img_at[j] = 9000 + 200 * j + rnd(0, 40);
      res_at[j] = 11000 + 60 * j + rnd(0, 20);
      for (int i = 0; i < int'(img_buf_words); i++) u_mem.mem[AW'(img_at[j] + i)] = {$urandom, $urandom};
    end
    free_at = rnd(0, n_s - 1);
    if (kind == 2) begin
      n = rnd(0, n_s - 1);                  // slice with the error
      e = rnd(0, 5);
      unique case (e)
        0: u_mem.mem[AW'(s_at[n])][63:56] = 8'hA5 ^ 8'(1 << rnd(0, 7));
        1: u_mem.mem[AW'(s_at[n])][rnd(12, 55)] = 1'b1;
        2: u_mem.mem[AW'(s_at[n])][10:0] = chance(50) ? 11'(rnd(0, 9)) : 11'(rnd(1025, 2047));
        3: u_mem.bad_read = s_at[n] + rnd(0, s_len[n]);
        4: u_mem.bad_read = img_at[0] + rnd(0, int'(img_buf_words) - 1);
        5: u_mem.bad_write = res_at[0] + rnd(0, int'(res_buf_words) - 1);
      endcase
    end
    rst_n <= 1'b0;
    halt  <= 1'b0;
    run   <= 1'b0;
    repeat (rnd(1, 3)) @(posedge clk);
    rst_n <= 1'b1;
`ifdef AXI
    axi_rst_n <= 1'b1;
`endif
    u_mem.on = 1'b1;
    active = 1'b1;
    repeat (rnd(0, 30)) @(posedge clk);
    run <= 1'b1;
    if (chance(50)) begin repeat (rnd(1, 9)) @(posedge clk); run <= 1'b0; end
    unique case (kind)
      0: begin
        wait_for(0, 1_000_000, ok);
        if (!ok) begin bad("does not come to an end"); err += 5; end
        if (!resident && sw != used + WB) bad("banks are empty although there is nothing else to do");
        repeat (30) @(posedge clk);
        active = 1'b0;
        for (int d = 0; d < 3 && ok; d++) begin
          @(posedge clk);
          dump_sel   <= chance(50);
          dump_words <= 13'(rnd(1, 80));
          dump_dst   <= 32'((12000 + 100 * d) * 8);
          @(posedge clk);
          dump_addr  <= 14'(rnd(0, (dump_sel ? WB * 1024 : 4096) - int'(dump_words)));
          dump_start <= 1'b1;
          @(posedge clk);
          dump_start <= 1'b0;
          wait_for(3, 100_000, ok);
          if (!ok) bad("dump does not come to an end");
          for (int i = 0; i < int'(dump_words); i++) begin
            k = int'(dump_addr) + i;
            if (u_mem.mem[AW'(12000 + 100 * d + i)] != (dump_sel ? wgt[k] : act[k])) begin bad("wrong dump"); break; end
          end
        end
        if (err_head || err_mem) bad("error reported");
      end
      1: begin
        repeat (rnd(1, 4000)) @(posedge clk);
        halt <= 1'b1;
        wait_for(1, 20_000, ok);
        if (!ok) bad("halted, but never quiet");
        if (u_mem.busy) bad("quiet, but a burst is under way");
        n = u_mem.bursts;
        repeat (50) @(posedge clk);
        if (u_mem.bursts != n) bad("burst although halted");
      end
      default: begin
        wait_for(2, 1_000_000, ok);
        if (!ok) begin bad("error was not reported"); err += 5; end
        else begin
          if (e <= 2 ? !err_head || err_mem : err_head || !err_mem) bad("wrong kind of error");
          k = loaded; n = img_loads; slot = dones;
          repeat (2000) @(posedge clk);
          if (u_mem.busy) bad("the burst with the error was not received to its end");
          n = u_mem.bursts;
          repeat (300) @(posedge clk);
          if (u_mem.bursts != n || busy) bad("goes on after an error");
          if (loaded != k || dones != slot) bad("announced something after an error");
        end
        halt <= 1'b1;
        wait_for(1, 100, ok);
        if (!ok) bad("not quiet after an error");
      end
    endcase
    runs[kind]++;
  endtask

  int iter;
  initial begin
    if (!$value$plusargs("iter=%d", iter)) iter = 100;
    for (iter_n = 1; iter_n <= iter && err < 5; iter_n++) scenario(chance(60) ? 0 : chance(50) ? 1 : 2);
    err += u_mem.err + dut.u_sva.err;
    $display("%s: %0d normal, %0d clear, %0d error runs, %0d cycles, %0d words written into the buffer, %0d bursts, %0d errors",
             err == 0 && words > 0 ? "PASS" : "FAIL", runs[0], runs[1], runs[2], cyc, words, u_mem.bursts, err);
    $finish;
  end
endmodule
