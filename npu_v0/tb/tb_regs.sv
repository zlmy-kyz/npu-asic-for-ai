// tb_regs.sv : the registers alone. Random APB transfers, and random events from
// stand-ins for DMA and controller. A second description of the registers, written
// from the table in the spec, says what every read, pulse and output must be.
// +n=N transfers; seed by +verilator+seed+S. The last line says PASS or FAIL.
module tb_regs;
  logic clk = 1'b0;
  always #5 clk = !clk;
  logic        rst_n = 1'b0, psel = 1'b0, penable = 1'b0, pwrite = 1'b0, pready, irq, core_rst_n, halt, quiet = 1'b0;
  logic [7:0]  paddr = '0;
  logic [31:0] pwdata = '0, prdata, wgt_addr, job_img, job_res, dump_dst;
  logic        run, resident, stop_en, resume, stopped = 1'b0, job_push, img_done = 1'b0, dump_start, dump_sel, dump_done = 1'b0;
  logic        err_head = 1'b0, err_mem = 1'b0, busy = 1'b0;
  logic [6:0]  stop_layer;
  logic [1:0]  job_room = 2'd2;
  logic [11:0] img_buf_addr, res_buf_addr;
  logic [12:0] img_buf_words, res_buf_words, dump_words;
  logic [13:0] dump_addr;
  npu_regs dut (.*);

  int err = 0, cyc = 0, reads = 0, writes = 0, clears = 0, irqs = 0;
  function automatic void bad(string what);
    err++;
    if (err <= 5) $display("cycle %0d: %s", cyc, what);
  endfunction
  function automatic bit chance(int permille);
    return int'($urandom_range(999)) < permille;
  endfunction

  // ---- second description ----
  bit          m_run, m_res, m_irq, m_dumping, m_stop_en, e_push, e_dump, e_resume, e_irq, e_read;
  logic [6:0]  m_layer;
  logic [31:0] m_wgt, m_img, m_rsl, m_dst, m_dsrc, m_ibuf = 32'h0180_0800, m_rbuf = 32'h000A_0BF0, m_cycles, e_data;
  logic [3:0]  m_cause;
  logic [15:0] m_done;
  bit          known [12];                  // written since the start: these registers have no reset value
  int          base, low, dump_wait, quiet_wait;
  bit          quiet_q, stopped_q, err_q, core_q = 1'b1, wr, first = 1'b1;
  logic [1:0]  room;
  logic [7:0]  a;

  always @(posedge clk) begin
    cyc++;
    if (!rst_n) begin
      if (!first && (irq || job_push || dump_start || resume || halt || run)) begin end    // outputs of a reset cycle do not count
      first = 1'b0;
    end else begin
      // ---- outputs of this cycle ----
      if (job_push != e_push)     bad("job_push");
      if (dump_start != e_dump)   bad("dump_start");
      if (resume != e_resume)     bad("resume");
      if (job_push && ((known[3] && job_img != m_img) || job_res != m_rsl)) bad("address of the image or of the result");
      if (dump_start && ((known[8] && {dump_words, dump_sel, dump_addr} != {m_dsrc[28:16], m_dsrc[14:0]}) || dump_dst != m_dst)) bad("dump settings");
      if ({run, resident, stop_en} != {m_run, m_res, m_stop_en}) bad("run, resident or stop_en");
      if (known[5] && stop_layer != m_layer) bad("stop_layer");
      if (known[2] && wgt_addr != m_wgt)     bad("wgt_addr");
      if ({img_buf_words, img_buf_addr} != {m_ibuf[28:16], m_ibuf[11:0]}) bad("IMG_BUF");
      if ({res_buf_words, res_buf_addr} != {m_rbuf[28:16], m_rbuf[11:0]}) bad("RES_BUF");
      if (!halt && core_rst_n && irq != e_irq) bad("irq");
      if (irq && !halt) irqs++;
      if (!pready) bad("pready");
      if (e_read && prdata != e_data) bad($sformatf("read %h gives %h, expected %h", paddr, prdata, e_data));
      // reset of the others: only when the DMA is quiet, 4 cycles
      if (!core_rst_n) begin
        if (core_q && !quiet_q && cyc > 12) bad("the core is reset although the DMA is not quiet");
        low++;
      end else if (!core_q) begin
        if (low != 4 && cyc > 12) bad($sformatf("core reset is %0d cycles long", low));
        low = 0;
        if (cyc > 12) clears++;
      end

      // ---- what a read that starts now must give ----
      room   = job_room - 2'(job_push && job_room != 0);
      e_read = psel && !penable && !pwrite;
      a      = {paddr[7:2], 2'b00};
      case (a)
        8'h00:   e_data = {28'd0, halt, m_irq, m_res, m_run};
        8'h04:   e_data = {m_done, 10'd0, room, err_mem, err_head, stopped, busy || halt || m_dumping || room != 2'd2};
        8'h08:   e_data = m_wgt;
        8'h0C:   e_data = m_img;
        8'h10:   e_data = m_rsl;
        8'h14:   e_data = {24'd0, m_stop_en, m_layer};
        8'h18:   e_data = m_cycles;
        8'h1C:   e_data = {28'd0, m_cause};
        8'h20:   e_data = m_dsrc;
        8'h24:   e_data = m_dst;
        8'h28:   e_data = m_ibuf;
        8'h2C:   e_data = m_rbuf;
        default: e_data = '0;
      endcase
      if (e_read) begin
        reads++;                            // counted even if there is nothing to compare
        if (a inside {8'h08, 8'h0C, 8'h10, 8'h14, 8'h20, 8'h24} && !known[a[5:2]]) e_read = 1'b0;
        if (halt && a inside {8'h04, 8'h18, 8'h1C}) e_read = 1'b0;      // these go to 0 some time during a clear
      end

      // ---- what happens in this cycle ----
      wr       = psel && penable && pwrite;
      e_push   = wr && a == 8'h10 && !halt;
      e_dump   = wr && a == 8'h24 && !halt;
      e_resume = wr && a == 8'h14 && pwdata[8];
      if (wr && a == 8'h1C) m_cause &= ~pwdata[3:0];
      if (img_done)                             m_cause[0] = 1'b1;      // the event wins
      if (stopped && !stopped_q)                m_cause[1] = 1'b1;
      if ((err_head || err_mem) && !err_q)      m_cause[2] = 1'b1;
      if (dump_done)                            m_cause[3] = 1'b1;
      e_irq = m_irq && m_cause != 0;
      if (wr && a == 8'h24) m_dumping = 1'b1;
      else if (dump_done)   m_dumping = 1'b0;
      if (job_push && job_room == 2) base = cyc;
      if (img_done) begin
        m_done++;
        m_cycles = cyc - base;
        base = cyc;
      end
      if (wr) begin
        writes++;
        if (a < 8'h30) known[a[5:2]] = 1'b1;
        case (a)
          8'h00: {m_irq, m_res, m_run} = {pwdata[2:1], pwdata[0] && !pwdata[3]};
          8'h08: m_wgt  = pwdata & ~32'h7F;
          8'h0C: m_img  = pwdata & ~32'h7;
          8'h10: m_rsl  = pwdata & ~32'h7;
          8'h14: {m_stop_en, m_layer} = pwdata[7:0];
          8'h20: m_dsrc = pwdata & 32'h1FFF_7FFF;
          8'h24: m_dst  = pwdata & ~32'h7;
          8'h28: m_ibuf = pwdata & 32'h1FFF_0FFF;
          8'h2C: m_rbuf = pwdata & 32'h1FFF_0FFF;
          default: ;
        endcase
      end
      {stopped_q, err_q, quiet_q, core_q} = {stopped, err_head || err_mem, quiet, core_rst_n};

      // ---- stand-ins for DMA and controller ----
      img_done  <= 1'b0;
      dump_done <= 1'b0;
      if (!core_rst_n) begin
        job_room <= 2'd2;
        {stopped, err_head, err_mem, quiet, busy} <= '0;
        {m_cause, m_done, m_cycles, e_irq} = '0;
        m_dumping = e_dump;                 // written in the last cycle of the reset: is done after it
        {stopped_q, err_q} = '0;
        dump_wait = 0;
      end else begin
        job_room <= job_room - 2'(job_push && job_room != 0) + 2'(img_done);
        if (job_room - 2'(job_push && job_room != 0) + 2'(img_done) < 2 && !img_done && chance(30)) img_done <= 1'b1;
        if (dump_start) dump_wait = $urandom_range(40, 1);
        else if (dump_wait > 0) begin dump_wait--; if (dump_wait == 0) dump_done <= 1'b1; end
        if (chance(20)) stopped <= !stopped;
        if (chance(50)) busy <= !busy;
        if (chance(1))  err_head <= 1'b1;
        if (chance(1))  err_mem  <= 1'b1;
        if (!halt) begin quiet <= 1'b0; quiet_wait = $urandom_range(30); end
        else if (quiet_wait > 0) quiet_wait--;
        else quiet <= 1'b1;
      end
    end
  end

  int n;
  initial begin
    if (!$value$plusargs("n=%d", n)) n = 100_000;
    repeat (5) @(posedge clk);
    rst_n <= 1'b1;
    repeat (4) @(posedge clk);
    for (int i = 0; i < n; i++) begin
      // another slave may be using the bus
      if (chance(500)) begin
        psel <= 1'b0; penable <= chance(500); pwrite <= chance(500); paddr <= 8'($urandom); pwdata <= $urandom;
        repeat ($urandom_range(6, 1)) @(posedge clk);
      end                                   // else: the next transfer follows at once, psel stays 1
      psel    <= 1'b1;
      penable <= 1'b0;
      pwrite  <= chance(500);
      paddr   <= chance(50) ? 8'($urandom) : 8'($urandom_range(47));
      pwdata  <= $urandom;
      @(posedge clk);
      if (pwrite && paddr[7:2] == 0 && !chance(100)) pwdata[3] <= 1'b0;     // not too many clears
      penable <= 1'b1;
      @(posedge clk);
    end
    psel <= 1'b0;
    @(posedge clk);
    if (reads + writes < n - 2) bad("transfers got lost in the testbench");
    $display("%s: %0d reads, %0d writes, %0d clears, interrupt on in %0d cycles, %0d errors",
             err == 0 && reads > 0 && clears > 0 && irqs > 0 ? "PASS" : "FAIL", reads, writes, clears, irqs, err);
    $finish;
  end
endmodule
