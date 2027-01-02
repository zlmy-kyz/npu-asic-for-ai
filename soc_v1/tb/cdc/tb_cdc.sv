// tb_cdc.sv : M1 of soc_v1, cdc_hand and cdc_fifo alone, both from clock a to clock b.
// Every 2,000 cycles of a: new periods (4 to 16 ns each, or one of the fixed pairs), new jitter, new
// pauses on all four sides. +n=WORDS through each of the two.
// Checks: nothing lost, doubled, out of order or changed; s_done once per word and with the right
// answer; valid stays until ready; data stood still for 3 edges of the clock that takes it; a gray
// counter moves one bit at a time; the FIFO holds at most 2**AW + 1 words.
module tb_cdc;
  localparam int HW = 41, HR = 32, FW = 65, AW = 4, STEADY = 3;
  logic a = 0, b = 0, a_rst_n = 0, b_rst_n = 0;

  // ---- clocks ----
  int pa = 6452, pb = 10000, jit = 0, mode = 0, epoch = 0;      // ps; jit: +- ps on every half period
  function automatic int half(input int p); return p / 2 + (jit == 0 ? 0 : $urandom_range(2 * jit) - jit); endfunction
  initial begin #($urandom_range(20000)); forever begin #(half(pa)); a = !a; end end
  initial begin #($urandom_range(20000)); forever begin #(half(pb)); b = !b; end end
  int psv, phr, pwv, prr;                   // per cent of the cycles with s_valid, d_ready, w_valid, r_ready
  function automatic int pick(); case ($urandom_range(4)) 0: return 100; 1: return 5; 2: return 30; 3: return 60; default: return 95; endcase endfunction
  task automatic new_epoch();
    epoch++; cdc_tb::win = 0;                // the next edges still come from the old periods
    mode = $urandom_range(7);
    case (mode)
      0: begin pa = 6452;  pb = 10000; end  // the real ones, both ways
      1: begin pa = 10000; pb = 6452;  end
      2: begin pa = 10000; pb = 10010; end  // nearly the same, the edges slide past each other
      3: begin pa = 10000; pb = 10000; end
      default: begin pa = $urandom_range(16000, 4000); pb = $urandom_range(16000, 4000); end
    endcase
    jit = ($urandom_range(1) == 0) ? 0 : 1 + $urandom_range((pa < pb ? pa : pb) / 25);
    psv = pick(); phr = pick(); pwv = pick(); prr = pick();
    repeat (4) @(posedge a);
    repeat (4) @(posedge b);
    // less than the shortest time between two edges, of either clock
    cdc_tb::win = (pa < pb ? pa : pb) - 2 * jit - 1;
  endtask

  // ---- what is tested ----
  logic s_valid = 0, s_ready, s_done, d_valid, d_ready = 0;  logic [HW-1:0] s_data, d_data;  logic [HR-1:0] s_ret, d_ret;
  logic w_valid = 0, w_ready, r_valid, r_ready = 0;          logic [FW-1:0] w_data, r_data;
  cdc_hand #(.W(HW), .RW(HR)) u_hand (.s_clk(a), .s_rst_n(a_rst_n), .s_valid, .s_ready, .s_data, .s_done, .s_ret,
                                      .d_clk(b), .d_rst_n(b_rst_n), .d_valid, .d_ready, .d_data, .d_ret);
  cdc_fifo #(.W(FW), .AW(AW)) u_fifo (.w_clk(a), .w_rst_n(a_rst_n), .w_valid, .w_ready, .w_data,
                                      .r_clk(b), .r_rst_n(b_rst_n), .r_valid, .r_ready, .r_data);

  int n = 100000, sent = 0, done = 0, taken = 0, put = 0, got = 0, full = 0, most = 0, stop = 0;
  task automatic bad(input string what);
    $display("BAD  %s, at %0t ps, epoch %0d, periods %0d and %0d ps", what, $time, epoch, pa, pb); $finish;
  endtask
  function automatic logic [95:0] rnd(); return {$urandom, $urandom, $urandom}; endfunction

  // ---- side a ----
  logic [HW-1:0] q_hand [$];  logic [HR-1:0] q_ret [$];  logic [FW-1:0] q_fifo [$];
  always @(posedge a) if (a_rst_n) begin
    if (s_done) begin
      done++;
      if (q_ret.size() == 0) bad("hand: s_done without a word taken");
      else if (s_ret !== q_ret.pop_front()) bad("hand: wrong answer");
      if (done != sent) bad("hand: s_done and words do not match");
    end
    // a new word may go in during s_done
    if (s_valid && s_ready) begin q_hand.push_back(s_data); sent++; end
    if (!s_valid || s_ready) begin s_valid <= !(stop != 0) && $urandom_range(99) < psv; s_data <= HW'(rnd()); end
    if (w_valid && w_ready) begin q_fifo.push_back(w_data); put++; if (q_fifo.size() > most) most = q_fifo.size(); end
    if (w_valid && !w_ready) full++;
    if (!w_valid || w_ready) begin w_valid <= !(stop != 0) && $urandom_range(99) < pwv; w_data <= FW'(rnd()); end
  end

  // ---- side b ----
  logic d_was = 0, r_was = 0;  logic [HW-1:0] d_old;  logic [FW-1:0] r_old;
  always @(posedge b) if (b_rst_n) begin
    if (d_was && (!d_valid || d_data !== d_old)) bad("hand: d_valid or d_data moved before d_ready");
    if (d_valid && d_ready) begin
      taken++;
      if (q_hand.size() == 0) bad("hand: a word came that was not sent, or twice");
      else if (d_data !== q_hand.pop_front()) bad("hand: wrong word");
      q_ret.push_back(d_ret);
    end
    d_was <= d_valid && !d_ready; d_old <= d_data;
    d_ready <= $urandom_range(99) < phr; d_ret <= $urandom;
    if (r_was && (!r_valid || r_data !== r_old)) bad("fifo: r_valid or r_data moved before r_ready");
    if (r_valid && r_ready) begin
      got++;
      if (q_fifo.size() == 0) bad("fifo: a word came that was not written, or twice");
      else if (r_data !== q_fifo.pop_front()) bad("fifo: wrong word");
    end
    r_was <= r_valid && !r_ready; r_old <= r_data;
    r_ready <= $urandom_range(99) < prr;
    if (q_fifo.size() > 2**AW + 1) bad("fifo: holds more than it can");
  end

  // ---- data without synchroniser: edges of the taking clock since it was written ----
  // Every variable has one writer: a counter that one clock raised and the other cleared lost the
  // clear in Verilator, and the check never fired (found with mutant a).
  int ea = 0, eb = 0, hold_at, ret_at, mem_at [2**AW];
  logic [AW:0] wg = 0, rg = 0;
  always @(posedge a) begin
    ea <= ea + 1;
    if (a_rst_n && s_valid && s_ready) hold_at <= eb;
    if (a_rst_n && u_fifo.push) mem_at[u_fifo.w_cnt[AW-1:0]] <= eb;
    if (a_rst_n && u_hand.s_back && ea - ret_at < STEADY) bad("hand: answer taken too early");
    // what goes into the synchroniser, one look per cycle of the clock it comes from
    if (a_rst_n && $countones(u_fifo.u_w2r.d ^ wg) > 1) bad("fifo: write counter moved more than one bit");
    wg <= u_fifo.u_w2r.d;
  end
  always @(posedge b) begin
    eb <= eb + 1;
    if (b_rst_n && d_valid && d_ready) ret_at <= ea;
    if (b_rst_n && !d_valid && u_hand.d_req != u_hand.d_tog && eb - hold_at < STEADY) bad("hand: data taken too early");
    if (b_rst_n && u_fifo.pop && eb - mem_at[u_fifo.r_cnt[AW-1:0]] < STEADY) bad("fifo: data taken too early");
    if (b_rst_n && $countones(u_fifo.u_r2w.d ^ rg) > 1) bad("fifo: read counter moved more than one bit");
    rg <= u_fifo.u_r2w.d;
  end

  // ---- run ----
  int last = 0, idle = 0;
  initial begin
    void'($value$plusargs("n=%d", n)); new_epoch();
    #(30000 + $urandom_range(100000)); if ($urandom_range(1) == 1) begin a_rst_n <= 1; #($urandom_range(60000)); b_rst_n <= 1; end
    else begin b_rst_n <= 1; #($urandom_range(60000)); a_rst_n <= 1; end
    while (taken < n || got < n) begin
      repeat (2000) @(posedge a);
      if (taken + got == last) begin idle++; if (idle > 3) bad("stands still"); end else idle = 0;
      last = taken + got; new_epoch();
    end
    stop = 1; phr = 100; prr = 100;
    repeat (400) @(posedge a);
    repeat (400) @(posedge b);
    if (sent != taken || done != sent || q_hand.size() != 0 || q_ret.size() != 0) bad("hand: words lost");
    if (put != got || q_fifo.size() != 0) bad("fifo: words lost");
    if (full == 0 || most < 2**AW) bad("the FIFO was never full, the test is too weak");
    $display("PASS hand %0d words, fifo %0d words, %0d epochs, FIFO full in %0d cycles, most words inside %0d, old value taken %0d times",
             taken, got, epoch, full, most, cdc_tb::late);
    $finish;
  end
endmodule
