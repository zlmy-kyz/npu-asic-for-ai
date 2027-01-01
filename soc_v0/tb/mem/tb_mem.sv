// tb_mem.sv : npu_mem alone (soc_v0 spec, S3 and S4). One side plays the NPU: bursts of 1 to
// 16 words, every eighth one outside the RAM. Another plays the Sobel: long runs of requests.
// The core is a model with the two register slices of the real one (rslice.sv) and a RAM
// that is now and then busy for other reasons, so a request that is taken is not done yet.
//   NPU writes into the lower half of the RAM, Sobel into the upper half, and both read
//   their own half and a part nobody writes. So it is always known what a read must give.
// Inputs change at the falling edge, everything is looked at just before the rising edge.
// +n=N bursts of the NPU; seed by +verilator+seed+S. The last line says PASS or FAIL.
module tb_mem;
  localparam int TURN = 32;                 // from the spec; the module must have it by itself
  logic clk = 1'b0;
  always #5 clk = !clk;
  logic        rst = 1'b1;
  logic        m_req_valid = 1'b0, m_req_ready, m_req_we = 1'b0, m_rvalid, m_rready = 1'b0, m_rerr, m_wvalid = 1'b0, m_wready, m_wdone, m_werr;
  logic [31:0] m_req_addr = '0;
  logic [4:0]  m_req_len = 5'd1;
  logic [63:0] m_rdata, m_wdata = '0;
  logic        c_req_valid = 1'b0, c_req_ready, c_req_read = 1'b0, c_rsp_valid, c_rsp_ready = 1'b1;
  logic [31:0] c_req_addr = '0, c_req_wdata = '0, c_rsp_rdata;
  logic [3:0]  c_req_wmask = '0;
  logic        nice_mem_req_valid, nice_mem_req_ready, nice_mem_req_read, nice_mem_rsp_valid, nice_mem_rsp_ready;
  logic [31:0] nice_mem_req_addr, nice_mem_req_wdata, nice_mem_rsp_rdata;
  logic [3:0]  nice_mem_req_wmask;
  npu_mem dut (.*);

  // ---- the core: like core.sv, "busy" stands for its own loads and stores ----
  typedef struct packed {logic rd; logic [17:2] a; logic [31:0] d; logic [3:0] m;} req_t;
  req_t        q_i, q_o;
  logic        q_v, q_go, r_v, r_r, busy = 1'b0;
  logic [31:0] r_d, ram [65536], good [65536];
  assign q_i  = '{nice_mem_req_read, nice_mem_req_addr[17:2], nice_mem_req_wdata, nice_mem_req_wmask};
  assign q_go = q_v && !busy && r_r && !(r_v && nice_mem_rsp_valid && !nice_mem_rsp_ready);
  rslice #(.N($bits(req_t))) u_q (.clk, .rst, .iv(nice_mem_req_valid), .ir(nice_mem_req_ready), .id(q_i), .ov(q_v), .ore(q_go), .od(q_o), .ov_n(), .od_n());
  rslice #(.N(32))           u_r (.clk, .rst, .iv(r_v), .ir(r_r), .id(r_d), .ov(nice_mem_rsp_valid), .ore(nice_mem_rsp_ready), .od(nice_mem_rsp_rdata), .ov_n(), .od_n());
  always_ff @(posedge clk) begin
    r_v <= !rst && q_go && q_o.rd;
    r_d <= ram[q_o.a];
    if (q_go && !q_o.rd && !rst) for (int i = 0; i < 4; i++) if (q_o.m[i]) ram[q_o.a][8*i +: 8] <= q_o.d[8*i +: 8];
  end

  int err = 0, cyc = 0;
  function automatic void bad(string what);
    err++;
    if (err <= 5) $display("cycle %0d: %s", cyc, what);
  endfunction
  function automatic bit chance(int permille);
    return int'($urandom_range(999)) < permille;
  endfunction
  function automatic logic [31:0] rnd_word();
    return $urandom;
  endfunction

  // ---- NPU ----
  typedef enum {WAIT, ASK, RD, WR, DONE} who_t;
  who_t        s = WAIT;
  int          n = 20000, bursts = 0, pause = 5, got_w = 0, asked_at = 0, first_at = 0, last_at = 0, pr = 1000, pw = 1000, pb = 0, busy_for = 0;
  bit          b_we, b_in, direct, w_taken;
  logic [31:0] b_addr;
  int          b_len, asks = 0;                                    // asks: requests of this burst the core has taken
  logic [63:0] data [16];
  int          lens_r [17], lens_w [17], outs_r = 0, outs_w = 0, turns = 0, limit = 0, waits_done = 0, resets = 0, held = 0, held_max = 0;

  function automatic void new_burst();
    b_we   = chance(500);
    b_in   = !chance(125);
    b_len  = chance(300) ? 16 : $urandom_range(16, 1);
    b_addr = {14'b1000_0000_0000_00, 18'd0};
    b_addr[16:3] = 14'($urandom);                                // the lower half
    if (!b_we && chance(250)) b_addr[17:12] = 6'h3F;              // the part nobody writes
    if (int'(b_addr[6:3]) + b_len > 16) b_addr[6:3] = 4'(16 - b_len);
    if (!b_in)
      if (chance(700)) b_addr[31:18] ^= 14'd1 << $urandom_range(13);    // one bit wrong: each must be looked at
      else do b_addr[31:18] = 14'($urandom); while (b_addr[31:18] == 14'h2000);
    foreach (data[i]) data[i] = {rnd_word(), rnd_word()};
  endfunction
  function automatic logic [15:0] word(int i, bit high);
    return {b_addr[17:3] + 15'(i), high};
  endfunction

  // ---- Sobel: runs of requests ----
  int          c_left = 0, c_pause = 50, pc = 1000, c_fly = 0;
  logic [31:0] c_want [$];
  bit          c_taken = 1'b1;
  int          a_wait = 0, c_wait = 0;                             // requests of the other one while this one waits
  typedef enum {NOBODY, NPU, SOBEL} user_t;
  user_t       last = NOBODY, due = NOBODY;                        // who had the last request; who must have the next one
  int          fly = 0, dues = 0;                                  // reads without an answer; how often it was decided who is next
  int          round = 0, kept = 0;                                // requests of `last` since it got the channel; how often it went on and the other one waited
  bit          more = 1'b0, free = 1'b0, tie = 1'b0;               // `last` has wanted to go on ever since; nobody wanted the channel one cycle ago; due because both asked at once
  int          ties [2][2];                                        // [last one was the Sobel][it had done TURN requests]

  always @(negedge clk) begin
    busy = busy_for > 0;
    if (busy_for > 0) busy_for--;
    else if (!direct && chance(pb)) busy_for = chance(50) ? $urandom_range(40, 1) : $urandom_range(3, 1);
    m_req_valid = s == ASK;
    {m_req_we, m_req_addr, m_req_len} = s == ASK ? {b_we, b_addr | 32'($urandom & 7), 5'(b_len)} : {1'($urandom), rnd_word(), 5'($urandom)};
    m_rready = (s == RD || chance(500)) && chance(pr);
    if (w_taken) m_wvalid = 1'b0;
    w_taken = 1'b0;
    if (s == WR && got_w < b_len) begin
      if (!m_wvalid) m_wvalid = chance(pw);
      m_wdata = m_wvalid ? data[got_w] : {rnd_word(), rnd_word()};
    end else begin
      m_wvalid = 1'b0;
      m_wdata  = {rnd_word(), rnd_word()};
    end
    if (c_taken) begin
      c_req_valid = c_left > 0 && chance(pc);
      c_req_read  = chance(500);
      c_req_addr  = {14'h2000, 1'b1, 15'($urandom), 2'b00};
      if (c_req_read && chance(200)) c_req_addr[17:12] = 6'h3F;
      else if (c_req_addr[17:12] == 6'h3F) c_req_addr[16] = 1'b0;
      c_req_wdata = rnd_word();
      c_req_wmask = 4'($urandom);
    end
    c_rsp_ready = chance(900);
  end

  always @(posedge clk) begin
    cyc++;
    if (!rst) begin
      // ---- what the NPU sees ----
      if (m_rvalid && s != RD) bad("m_rvalid without a read");
      if (m_wready && s != WR) bad("m_wready without a write");
      if (m_wdone && s != DONE) bad("m_wdone at the wrong time");
      if (m_werr && !m_wdone) bad("m_werr without m_wdone");
      unique case (s)
        WAIT: if (pause > 0) pause--; else begin
          new_burst();
          s = ASK;
        end
        ASK: if (m_req_valid && m_req_ready) begin
          asked_at = cyc;
          got_w = 0;
          asks  = 0;
          s = b_we ? WR : RD;
          // its first request comes in the next cycle: now and then the Sobel starts in the same one
          if (!direct && c_left == 0 && chance(200)) begin c_left = $urandom_range(60, 1); pc = 1000; end
        end
        RD: if (m_rvalid && m_rready) begin
          if (m_rerr != !b_in) bad($sformatf("m_rerr is %0d for address %h", m_rerr, b_addr));
          if (b_in && m_rdata != {good[word(got_w, 1)], good[word(got_w, 0)]})
            bad($sformatf("read word %0d of %h: %h, must be %h%h", got_w, b_addr, m_rdata, good[word(got_w, 1)], good[word(got_w, 0)]));
          if (got_w == 0) first_at = cyc; else if (direct && b_in && cyc != last_at + 2) bad("direct: not one word every 2 cycles");
          if (direct && b_in && got_w == 0 && cyc - asked_at > 6) bad($sformatf("direct: first word after %0d cycles", cyc - asked_at));
          last_at = cyc;
          got_w++;
          if (got_w == b_len) finish_burst();
        end
        WR: if (m_wvalid && m_wready) begin
          if (b_in) {good[word(got_w, 1)], good[word(got_w, 0)]} = data[got_w];
          got_w++;
          w_taken = 1'b1;
          if (got_w == b_len) s = DONE;
        end
        DONE: if (m_wdone) begin
          if (m_werr != !b_in) bad($sformatf("m_werr is %0d for address %h", m_werr, b_addr));
          if (b_in) for (int i = 0; i < b_len; i++)              // now it must be in the RAM
            if ({ram[word(i, 1)], ram[word(i, 0)]} != data[i]) begin bad($sformatf("m_wdone, but word %0d of %h is not in the RAM", i, b_addr)); break; end
          waits_done++;
          finish_burst();
        end
      endcase
      // ---- what the Sobel sees ----
      c_taken = !c_req_valid || c_req_ready;
      if (c_rsp_valid && c_rsp_ready) begin
        if (c_want.size() == 0) bad("Sobel: answer without a question");
        else begin
          automatic logic [31:0] w = c_want.pop_front();
          if (c_rsp_rdata != w) bad($sformatf("Sobel: %h, must be %h", c_rsp_rdata, w));
        end
      end
      if (c_req_valid && c_req_ready) begin
        c_left--;
        if (c_req_read) c_want.push_back(good[c_req_addr[17:2]]);
        else for (int i = 0; i < 4; i++) if (c_req_wmask[i]) good[c_req_addr[17:2]][8*i +: 8] = c_req_wdata[8*i +: 8];
      end
      if (c_left == 0) if (c_pause > 0) c_pause--; else if (!direct) begin
        c_left  = chance(300) ? $urandom_range(400, 100) : $urandom_range(40, 1);
        c_pause = $urandom_range(chance(500) ? 20 : 400);
        pc      = chance(600) ? 1000 : $urandom_range(900, 100);
      end
      // ---- what goes to the core for the NPU: each half word once, in order; after a write its last word is read ----
      if (dut.a_req_valid && dut.a_req_ready) begin
        automatic bit back = b_we && asks == 2 * b_len;
        if (!(s inside {RD, WR, DONE}) || !b_in || asks >= 2 * b_len + int'(b_we)) bad("a request too many");
        else if (dut.a_req_read != (!b_we || back) || dut.a_req_addr != {14'h2000, word(0, 0), 2'b00} + 32'(4 * (back ? asks - 1 : asks)))
          bad($sformatf("request %0d of the burst at %h: read %0d, address %h", asks, b_addr, dut.a_req_read, dut.a_req_addr));
        asks++;
      end
      // ---- taking turns: who waits sees at most TURN requests of the other one ----
      if (nice_mem_req_valid && nice_mem_req_ready) begin
        if (dut.u_arb.own) begin c_wait = c_req_valid ? c_wait + 1 : 0; a_wait = 0; end
        else begin a_wait = dut.a_req_valid ? a_wait + 1 : 0; c_wait = 0; end
        if (a_wait > TURN || c_wait > TURN) bad("no change of hands");
        if (a_wait == TURN || c_wait == TURN) limit++;
      end
      // ---- who must have the next request. Only the requests are looked at, nothing of the arbiter ----
      //   the channel is free and both ask in the same cycle: the last one again, unless it has done TURN requests in this round
      //   the last one has nothing to do and the other one waits: the other one
      //   the last one wants to go on and has not done TURN requests in this round: the last one, whoever waits
      more = more && (last == NPU ? dut.a_req_valid : c_req_valid);
      if (free && fly == 0 && dut.a_req_valid && c_req_valid && last != NOBODY) begin
        tie = 1'b1;
        due = (last == NPU) == (round < TURN) ? NPU : SOBEL;
        ties[int'(last == SOBEL)][int'(round >= TURN)]++;
      end
      free = !dut.a_req_valid && !c_req_valid;
      if (nice_mem_req_valid && nice_mem_req_ready) begin
        automatic user_t me = dut.a_req_valid && dut.a_req_ready ? NPU : SOBEL;
        if (due != NOBODY && due != me) bad(tie ? $sformatf("both asked in the same cycle, %s had done %0d requests: must be for %s", last.name(), round, due.name())
                                                : $sformatf("%s keeps the channel, it had nothing to do and the other one waited", me.name()));
        if (me != last && last != NOBODY && more && round < TURN) bad($sformatf("%s is stopped after %0d requests and wanted more", last.name(), round));
        if (me == last && round < TURN && (me == NPU ? c_req_valid : dut.a_req_valid)) kept++;
        if (due != NOBODY && !tie) dues++;
        round = me == last ? round + 1 : 1;
        last = me; due = NOBODY; tie = 1'b0; more = 1'b1;
      end else if (fly == 0) begin
        if (last == NPU && c_req_valid && !dut.a_req_valid) due = SOBEL;
        if (last == SOBEL && dut.a_req_valid && !c_req_valid) due = NPU;
      end
      fly += int'(nice_mem_req_valid && nice_mem_req_ready && nice_mem_req_read) - int'(nice_mem_rsp_valid && nice_mem_rsp_ready);
      // ---- nothing may stand still ----
      held = (s == ASK || s == RD || s == WR || s == DONE) && !(m_rvalid && m_rready) && !(m_wvalid && m_wready) && !(m_wdone) ? held + 1 : 0;
      if (held > held_max) held_max = held;
      if (held == 20000) begin bad("the NPU waits for ever"); finish_burst(); end
    end
  end
  bit own_q;
  always @(posedge clk) begin own_q <= dut.u_arb.own; if (!rst && own_q != dut.u_arb.own) turns++; end

  function automatic void finish_burst();
    if (b_in && held < 20000 && asks != 2 * b_len + int'(b_we)) bad("a request too few");
    if (b_in) begin if (b_we) lens_w[b_len]++; else lens_r[b_len]++; end
    else if (b_we) outs_w++; else outs_r++;
    bursts++;
    held   = 0;
    s      = WAIT;
    pause  = direct ? 3 : chance(600) ? 2 : $urandom_range(60);      // the real DMA needs 2 cycles
    direct = bursts < 200;                                          // first without anybody else, to check the cycles
    if (direct) {pr, pw, pb} = {32'd1000, 32'd1000, 32'd0};
    else if (bursts % 50 == 0) begin
      pr = chance(500) ? 1000 : $urandom_range(950, 100);
      pw = chance(500) ? 1000 : $urandom_range(950, 100);
      pb = chance(300) ? 0 : $urandom_range(600);
    end
  endfunction

  task automatic compare_ram(string when);
    int d = 0;
    foreach (ram[i]) if (ram[i] != good[i]) begin if (d == 0) bad($sformatf("%s: RAM [%h] is %h, must be %h", when, 32'h8000_0000 + 4 * i, ram[i], good[i])); d++; end
  endtask

  initial begin
    void'($value$plusargs("n=%d", n));
    foreach (ram[i]) begin ram[i] = rnd_word(); good[i] = ram[i]; end
    direct = 1'b1;
    repeat (4) @(negedge clk);
    rst = 1'b0;
    while (bursts < n && err < 20) begin
      repeat ($urandom_range(40000, 2000)) begin @(negedge clk); if (bursts >= n || err >= 20) break; end
      if (bursts >= n || err >= 20) break;
      if (direct) continue;
      // reset in the middle of everything; what was under way may or may not be in the RAM
      rst = 1'b1;
      repeat ($urandom_range(4, 1)) @(negedge clk);
      if (dut.state != 0 || dut.u_arb.own || dut.u_arb.turn != 0 || dut.u_arb.fly != 0) bad("reset: a control register is not cleared");
      foreach (ram[i]) good[i] = ram[i];
      s = WAIT; pause = $urandom_range(5); m_req_valid = 1'b0; m_wvalid = 1'b0; c_req_valid = 1'b0; c_taken = 1'b1; c_left = 0; c_want.delete(); a_wait = 0; c_wait = 0; held = 0; last = NOBODY; due = NOBODY; fly = 0; tie = 1'b0; more = 1'b0; free = 1'b0; round = 0;
      rst = 1'b0;
      resets++;
    end
    // let everything run out
    n = 0; c_left = 0; c_pause = 1 << 30; pb = 0;
    repeat (2000) begin @(negedge clk); pause = 1000; end
    if (c_want.size() != 0) bad("Sobel: reads without an answer");
    compare_ram("at the end");
    begin
      automatic int lo = lens_r[1];
      for (int i = 1; i <= 16; i++) begin if (lens_r[i] < lo) lo = lens_r[i]; if (lens_w[i] < lo) lo = lens_w[i]; end
      $display("%0d bursts, every length read and written at least %0d times, outside the RAM %0d reads and %0d writes", bursts, lo, outs_r, outs_w);
      $display("%0d changes of hands, %0d because the owner had nothing to do, limit of %0d requests reached %0d times, %0d resets, longest wait of the NPU %0d cycles", turns, dues, TURN, limit, resets, held_max);
      $display("both asked in the same cycle: last one NPU, goes on %0d times, had done %0d and gives way %0d times; last one Sobel, %0d and %0d times. Went on although the other one waited %0d times",
               ties[0][0], TURN, ties[0][1], ties[1][0], ties[1][1], kept);
      if (ties[0][0] == 0 || ties[0][1] == 0 || ties[1][0] == 0 || ties[1][1] == 0 || kept == 0) bad("a case of taking turns was never tried");
      if (limit == 0) bad($sformatf("the limit of %0d requests was never reached", TURN));
      if (lo == 0 || outs_r == 0 || outs_w == 0 || turns == 0 || dues == 0 || resets == 0) bad("something was never tried");
    end
    $display("%s: %0d errors", err == 0 ? "PASS" : "FAIL", err);
    $finish;
  end
endmodule
