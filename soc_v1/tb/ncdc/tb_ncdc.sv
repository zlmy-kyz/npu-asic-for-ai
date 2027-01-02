// tb_ncdc.sv : M2, M3 and M4 of soc_v1. npu_cdc between
//   clock k, the NPU: bursts like its DMA (model here) and its real registers, npu_regs.sv
//   clock c, the rest: the real npu_mem.sv, the real APB bridge, a model of the core with its two
//     register slices and a RAM, and the Sobel, which takes turns on the same channel
// all at once: bursts, accesses to the registers, interrupts, and rst at any moment.
// M2: data, m_rerr, m_wdone and m_werr of every burst; each request to the RAM once and in order;
//     rules 1, 2 and 5 of the spec; the cycles of the spec at 155 / 100 MHz.
// M3: rst in the middle of everything, 1 to 6 cycles long. NPU reset at once and long enough, the
//     half of the CPU comes back last, no request to the RAM that nobody made.
// M4: rule 4: when a write to CTRL or IRQ returns, the line already has the new value.
// A variable has one writer, also here: what both clocks need is counted on both sides.
// +n=N bursts. Last line PASS or BAD.
module tb_ncdc;
  typedef enum {WAIT, ASK, RD, WR, DONE} npu_t;
  typedef struct packed {logic rd; logic [17:2] a; logic [31:0] d; logic [3:0] m;} req_t;
  localparam int FIRST = 16, ACCESS = 20, BACK = 30;       // limits of the spec: NPU cycles, CPU cycles, CPU cycles

  // ---- clocks: CPU never slower than the NPU ----
  logic c = 0, k = 0, rst = 0;
  int pc = 6452, pk = 10000, jit = 0, epoch = 0, mode = 0, steady = 0, pr = 1000, pw = 1000, pb = 0, ps = 1000, n = 100000;
  bit direct = 1;                                          // nobody else on the channel
  wire real_f = pc == 6452 && pk == 10000;                 // 155 / 100 MHz: only here the cycles are measured
  function automatic bit chance(input int permille); return int'($urandom_range(999)) < permille; endfunction
  function automatic int half(input int p); return p / 2 + (jit == 0 ? 0 : $urandom_range(2 * jit) - jit); endfunction
  initial begin #(1 + $urandom_range(20000)); forever begin #(half(pc)); c = !c; end end
  initial begin #(1 + $urandom_range(20000)); forever begin #(half(pk)); k = !k; end end
  task automatic new_epoch();
    epoch++; cdc_tb::win = 0; steady = 0;
    mode = $urandom_range(9);
    case (mode)
      0, 1, 2: begin pc = 6452;  pk = 10000; end           // 155 / 100
      3:       begin pc = 6250;  pk = 10000; end
      4:       begin pc = 7407;  pk = 10000; end           // 135 / 100
      5:       begin pc = 10000; pk = 10003; end           // the edges slide past each other
      6:       begin pc = 6250;  pk = 9091;  end           // 160 / 110
      default: begin pc = $urandom_range(10000, 4000); pk = $urandom_range(16000, pc); end
    endcase
    jit = chance(500) ? 0 : 1 + $urandom_range(pc / 30);
    direct = mode == 0 || epoch == 1;
    if (direct) begin pr = 1000; pw = 1000; pb = 0; end
    else begin
      pr = chance(500) ? 1000 : $urandom_range(950, 100);
      pw = chance(500) ? 1000 : $urandom_range(950, 100);
      pb = chance(300) ? 0 : $urandom_range(600);
      ps = chance(600) ? 1000 : $urandom_range(900, 100);
    end
    repeat (4) @(posedge c); repeat (4) @(posedge k);
    cdc_tb::win = pc - 2 * jit - 1;
    repeat (100) @(posedge k); steady = epoch;             // what started before is not measured
  endtask
  task automatic bad(input string what);
    $display("BAD  %s, at %0t ps, epoch %0d, periods %0d and %0d ps", what, $time, epoch, pc, pk); $finish;
  endtask

  // ---- what is tested, and the real things around it ----
  logic        n_rst_n, psel, penable, pwrite, pready, irq, n_psel, n_penable, n_pwrite, n_pready, n_irq;
  logic [31:0] paddr, pwdata, prdata, n_pwdata, n_prdata;
  logic [7:0]  n_paddr;
  logic        n_req_valid = 0, n_req_ready, n_req_we = 0, n_rvalid, n_rready = 0, n_rerr, n_wvalid = 0, n_wready, n_wdone, n_werr;
  logic [31:0] n_req_addr = 0;  logic [4:0] n_req_len = 1;  logic [63:0] n_rdata, n_wdata = 0;
  logic        m_req_valid, m_req_ready, m_req_we, m_rvalid, m_rready, m_rerr, m_wvalid, m_wready, m_wdone, m_werr;
  logic [31:0] m_req_addr;      logic [4:0] m_req_len;      logic [63:0] m_rdata, m_wdata;
  npu_cdc dut (.clk_cpu(c), .rst, .clk_npu(k), .n_rst_n, .psel, .penable, .pwrite, .paddr(paddr[7:0]), .pwdata, .pready, .prdata, .irq,
    .n_psel, .n_penable, .n_pwrite, .n_paddr, .n_pwdata, .n_pready, .n_prdata, .n_irq,
    .n_req_valid, .n_req_ready, .n_req_we, .n_req_addr, .n_req_len, .n_rvalid, .n_rready, .n_rdata, .n_rerr, .n_wvalid, .n_wready, .n_wdata, .n_wdone, .n_werr,
    .m_req_valid, .m_req_ready, .m_req_we, .m_req_addr, .m_req_len, .m_rvalid, .m_rready, .m_rdata, .m_rerr, .m_wvalid, .m_wready, .m_wdata, .m_wdone, .m_werr);

  logic        c_req_valid = 0, c_req_ready, c_req_read = 0, c_rsp_valid, c_rsp_ready = 1;
  logic [31:0] c_req_addr = 0, c_req_wdata = 0, c_rsp_rdata;  logic [3:0] c_req_wmask = 0;
  logic        nice_mem_req_valid, nice_mem_req_ready, nice_mem_req_read, nice_mem_rsp_valid, nice_mem_rsp_ready;
  logic [31:0] nice_mem_req_addr, nice_mem_req_wdata, nice_mem_rsp_rdata;  logic [3:0] nice_mem_req_wmask;
  npu_mem mem (.clk(c), .*);

  logic        b_req = 0, b_we = 0, b_ack;  logic [31:0] b_addr = 0, b_wdata = 0, b_rdata;
  apb_bridge #(.N(1), .BASE(32'h1000_2000), .MASK(32'hFFFF_F000)) u_apb (.clk(c), .rst, .req(b_req), .we(b_we), .addr(b_addr), .wdata(b_wdata), .wstrb(4'hF),
    .ack(b_ack), .rdata(b_rdata), .psel, .penable, .pwrite, .paddr, .pwdata, .pstrb(), .pready, .prdata);

  logic        rq = 0, job_push, img_done = 0, dump_done = 0;     // rq: the reset as npu_top hands it on
  npu_regs u_regs (.clk(k), .rst_n(rq), .psel(n_psel), .penable(n_penable), .pwrite(n_pwrite), .paddr(n_paddr), .pwdata(n_pwdata), .prdata(n_prdata), .pready(n_pready), .irq(n_irq),
    .core_rst_n(), .halt(), .quiet(1'b1), .run(), .resident(), .stop_en(), .stop_layer(), .resume(), .stopped(1'b0), .wgt_addr(), .job_push, .job_img(), .job_res(),
    .job_room(2'd2), .img_done, .img_buf_addr(), .img_buf_words(), .res_buf_addr(), .res_buf_words(), .dump_start(), .dump_sel(), .dump_addr(), .dump_words(), .dump_dst(),
    .dump_done, .err_head(1'b0), .err_mem(1'b0), .busy(1'b0));

  // ---- the core: register slice, RAM that is now and then busy, register slice (as in soc_v0/tb/mem) ----
  req_t        q_i, q_o;
  logic        q_v, q_go, r_v, r_r, busy = 0;
  logic [31:0] r_d, ram [65536], good_k [32768], good_c [32768];  // the NPU writes the lower half, the Sobel the upper one
  int          busy_for = 0;
  assign q_i  = '{nice_mem_req_read, nice_mem_req_addr[17:2], nice_mem_req_wdata, nice_mem_req_wmask};
  assign q_go = q_v && !busy && r_r && !(r_v && nice_mem_rsp_valid && !nice_mem_rsp_ready);
  rslice #(.N($bits(req_t))) u_q (.clk(c), .rst, .iv(nice_mem_req_valid), .ir(nice_mem_req_ready), .id(q_i), .ov(q_v), .ore(q_go), .od(q_o), .ov_n(), .od_n());
  rslice #(.N(32))           u_r (.clk(c), .rst, .iv(r_v), .ir(r_r), .id(r_d), .ov(nice_mem_rsp_valid), .ore(nice_mem_rsp_ready), .od(nice_mem_rsp_rdata), .ov_n(), .od_n());
  initial foreach (ram[i]) ram[i] = $urandom;
  always_ff @(posedge c) begin
    r_v <= !rst && q_go && q_o.rd;
    r_d <= ram[q_o.a];
    if (q_go && !q_o.rd && !rst) for (int i = 0; i < 4; i++) if (q_o.m[i]) ram[q_o.a][8*i +: 8] <= q_o.d[8*i +: 8];
    busy <= busy_for > 0;
    if (busy_for > 0) busy_for <= busy_for - 1; else if (!direct && chance(pb)) busy_for <= chance(50) ? $urandom_range(40, 1) : $urandom_range(3, 1);
  end

  // ---- clock k: the DMA ----
  npu_t        s = WAIT;
  int          bursts = 0, pause = 5, w = 0, kc = 0, asked_at = 0, last_at = 0, held = 0, held_max = 0, first_max = 0, gap_max = 0, reqs_k = 0, start = 0;
  bit          we, in;
  logic [31:0] addr;
  int          len = 1, lens_r [17], lens_w [17], outs_r = 0, outs_w = 0, cut [5];     // cut: rst came in this state
  logic [63:0] data [16];
  int          asks;                                       // written by clock c
  function automatic logic [14:0] word(input int i, input bit high); return {addr[16:3] + 14'(i), high}; endfunction
  task automatic new_burst();
    we = chance(500); in = !chance(125);
    len = chance(300) ? 16 : $urandom_range(16, 1);
    addr = {14'h2000, 1'b0, 14'($urandom), 3'd0};
    if (int'(addr[6:3]) + len > 16) addr[6:3] = 4'(16 - len);
    if (!in) if (chance(700)) addr[31:18] ^= 14'd1 << $urandom_range(13); else do addr[31:18] = 14'($urandom); while (addr[31:18] == 14'h2000);
    foreach (data[i]) data[i] = {$urandom, $urandom};
  endtask
  task automatic finish_burst();
    if (asks != (in ? 2 * len + int'(we) : 0)) bad($sformatf("%0d requests to the RAM for a burst of %0d, write %0d, inside %0d", asks, len, we, in));
    if (in) begin if (we) lens_w[len]++; else lens_r[len]++; end else if (we) outs_w++; else outs_r++;
    bursts++; s = WAIT; held = 0;
    pause = bursts >= n ? 1 << 30 : direct || chance(600) ? 2 : $urandom_range(60);
  endtask
  always @(posedge k) begin
    kc++; rq <= n_rst_n;
    if (!rq) begin
      if (s != WAIT) cut[s]++;
      s = WAIT; pause = $urandom_range(30); held = 0; reqs_k = 0;
      n_req_valid <= 0; n_wvalid <= 0; n_rready <= 0;
      if (n_rst_n) for (int i = 0; i < 32768; i++) good_k[i] = ram[i];       // what was under way may be in the RAM or not
    end else begin
      if (n_rvalid && s != RD) bad("m_rvalid without a read");
      if (n_wdone && s != DONE) bad("m_wdone at the wrong time, or twice");
      if (n_werr && !n_wdone) bad("m_werr without m_wdone");
      if (n_wvalid && !n_wready) bad("rule 1: the FIFO for write data is full");
      held = s == WAIT ? 0 : held + 1;
      if (held > held_max) held_max = held;
      if (held > 20000) bad("the NPU waits for ever");
      n_rready <= chance(pr);
      case (s)
        WAIT: if (pause > 0) pause--; else begin
          new_burst(); s = ASK; n_req_valid <= 1; n_req_we <= we; n_req_addr <= addr; n_req_len <= 5'(len);
        end
        ASK: if (n_req_valid && n_req_ready) begin
          n_req_valid <= 0; n_req_we <= 1'($urandom); n_req_addr <= $urandom; n_req_len <= 5'($urandom);
          reqs_k++; w = 0; asked_at = kc; start = epoch; s = we ? WR : RD;
        end
        RD: if (n_rvalid && n_rready) begin
          if (n_rerr != !in) bad($sformatf("m_rerr is %0d with word %0d of address %h", n_rerr, w, addr));
          if (in && n_rdata != {good_k[word(w, 1)], good_k[word(w, 0)]}) bad($sformatf("read word %0d of %h: %h, must be %h%h", w, addr, n_rdata, good_k[word(w, 1)], good_k[word(w, 0)]));
          if (direct && real_f && in && steady == epoch && start == epoch && reqs_k > 1) begin      // right after rst the half of the CPU may not be back; the real NPU waits for a register
            if (w == 0 && kc - asked_at > first_max) first_max = kc - asked_at;
            if (w > 0 && kc - last_at > gap_max) gap_max = kc - last_at;
            if (w == 0 && kc - asked_at > FIRST && real_f) bad($sformatf("first word after %0d cycles of the NPU", kc - asked_at));
          end
          last_at = kc; held = 0; w++;
          if (w == len) finish_burst();
        end
        WR: begin
          if (n_wvalid) begin                              // n_wready is always 1
            if (in) {good_k[word(w, 1)], good_k[word(w, 0)]} = data[w];
            w++; held = 0; n_wvalid <= 0; n_wdata <= {$urandom, $urandom};
            if (w == len) s = DONE;
          end
          if (s == WR && chance(pw)) begin n_wvalid <= 1; n_wdata <= data[w]; end
        end
        default: if (n_wdone) begin
          if (n_werr != !in) bad($sformatf("m_werr is %0d for address %h", n_werr, addr));
          if (in) for (int i = 0; i < len; i++) if ({ram[{1'b0, word(i, 1)}], ram[{1'b0, word(i, 0)}]} != data[i]) bad($sformatf("rule 2: m_wdone, but word %0d of %h is not in the RAM", i, addr));
          finish_burst();
        end
      endcase
    end
  end

  // ---- clock k: what the registers of the NPU see ----
  int          acc_k = 0, jobs_k = 0, ev_k = 0, low_k = 0;
  logic [40:0] acc_is;  logic was_setup = 0;  logic [40:0] setup_is;
  int          ev_c = 0;  logic [1:0] ev_what = 0;         // written by clock c: number and kind of events wanted
  always @(posedge k) begin
    img_done <= 0; dump_done <= 0;
    if (!rq) begin acc_k = 0; jobs_k = 0; ev_k = ev_c; was_setup = 0; end
    else begin
      if (n_penable && (!n_psel || !was_setup || {n_pwrite, n_paddr, n_pwdata} != setup_is)) bad("the access does not follow its setup cycle");
      if (n_psel && n_penable && n_pready) begin acc_k++; acc_is = {n_pwrite, n_paddr, n_pwdata}; end
      was_setup = n_psel && !n_penable; setup_is = {n_pwrite, n_paddr, n_pwdata};
      if (job_push) jobs_k++;
      if (ev_k != ev_c) begin ev_k++; img_done <= ev_what[0]; dump_done <= ev_what[1]; end
    end
  end

  // ---- clock c: requests to the RAM for the NPU, each once and in order ----
  int reqs_c = 0, cc = 0;
  always @(posedge c) begin
    cc++;
    if (rst) begin reqs_c = 0; asks = 1 << 20; end
    else begin
      if (m_rvalid && !m_rready) bad("rule 1: the FIFO for read data is full");
      if (m_wdone && !dut.u_done.s_ready) bad("m_wdone while the last one is still on its way");
      if (m_req_valid && m_req_ready) begin
        reqs_c++; asks = 0;
        if (reqs_c != reqs_k) bad("a burst that the NPU did not ask for, or twice");
        if (m_req_we != we || m_req_addr != addr || m_req_len != 5'(len)) bad("the request arrived changed");
      end else if (mem.a_req_valid && mem.a_req_ready) begin
        automatic bit back = we && asks == 2 * len;
        if (!in || asks >= 2 * len + int'(we)) bad("a request to the RAM that nobody made");
        else if (mem.a_req_read != (!we || back) || mem.a_req_addr != {addr[31:3], 3'd0} + 32'(4 * (back ? asks - 1 : asks))) bad("wrong request to the RAM");
        asks++;
      end
    end
  end

  // ---- clock c: the Sobel, runs of requests to the upper half ----
  int          left = 0, rest = 50;
  logic [31:0] want [$];
  always @(posedge c) begin
    c_rsp_ready <= chance(900);
    if (rst) begin
      c_req_valid <= 0; left = 0; want.delete();
      for (int i = 0; i < 32768; i++) good_c[i] = ram[32768 + i];
    end else begin
      if (c_rsp_valid && c_rsp_ready) begin
        if (want.size() == 0) bad("Sobel: answer without a question"); else if (c_rsp_rdata != want.pop_front()) bad("Sobel: wrong data");
      end
      if (c_req_valid && c_req_ready) begin
        left--;
        if (c_req_read) want.push_back(good_c[c_req_addr[16:2]]);
        else for (int i = 0; i < 4; i++) if (c_req_wmask[i]) good_c[c_req_addr[16:2]][8*i +: 8] = c_req_wdata[8*i +: 8];
      end
      if (direct) left = 0;
      if (left <= 0) if (rest > 0) rest--; else if (!direct) begin left = chance(300) ? $urandom_range(400, 100) : $urandom_range(40, 1); rest = $urandom_range(chance(500) ? 20 : 400); end
      if (!c_req_valid || c_req_ready) begin
        c_req_valid <= left > 0 && chance(ps); c_req_read <= chance(500);
        c_req_addr  <= {14'h2000, 1'b1, 15'($urandom), 2'b00}; c_req_wdata <= $urandom; c_req_wmask <= 4'($urandom);
      end
    end
  end

  // ---- clock c: the program, one access after the other; M4 ----
  localparam logic [7:0] CTRL = 8'h00, WGT = 8'h08, IMG = 8'h0C, RES = 8'h10, IRQ = 8'h1C, IBUF = 8'h28;
  typedef enum {IDLE, BUS, EVENT} prog_t;
  prog_t       p = IDLE;
  int          nap = 20, acc_c = 0, jobs_c = 0, waited = 0, wait_max = 0, after_max = 0, p_start = 0, accs = 0, handled = 0, entered = 0, enables = 0, seen = 0, cut_bus = 0, early = 0;
  bit          fresh = 1, handler = 0;                     // fresh: first access after rst; handler: in the interrupt handler
  logic        on = 0;  logic [3:0] cause = 0, clr;  logic [31:0] shadow [3];  logic [2:0] known = 0;  logic [7:0] what;  logic wr;  logic [31:0] val;
  task automatic bus(input logic write, input logic [7:0] a, input logic [31:0] v);
    p = BUS; what = a; wr = write; val = v; waited = 0; p_start = epoch;
    b_req <= 1; b_we <= write; b_addr <= {24'h1000_20, a}; b_wdata <= v;
  endtask
  always @(posedge c) begin
    if (rst) begin
      if (p == BUS) cut_bus++;
      p = IDLE; b_req <= 0; on = 0; cause = 0; known = 0; acc_c = 0; jobs_c = 0; handler = 0; fresh = 1; nap = chance(500) ? 0 : $urandom_range(200);
    end else case (p)
      IDLE: begin
        if (!handler && irq !== (on && cause != 0)) bad("irq is wrong while nothing happens");
        if (nap > 0) nap--;
        else if (handler) begin clr = cause; bus(1, IRQ, {28'd0, cause}); cause = 0; end      // the second half of the handler
        else if (irq) begin handler = 1; entered++; bus(0, IRQ, 0); end
        else case ($urandom_range(fresh ? 6 : 7))              // an event needs an NPU that is out of reset
          0: begin on = 1'($urandom); enables += int'(on && cause != 0); bus(1, CTRL, {29'd0, on, 2'b00}); end
          1: begin clr = 4'($urandom); bus(1, IRQ, {28'd0, clr}); cause &= ~clr; end
          2: begin jobs_c++; bus(1, RES, $urandom); end
          3: begin val = $urandom; shadow[0] = {val[31:7], 7'd0}; known[0] = 1; bus(1, WGT, val); end
          4: begin val = $urandom; shadow[1] = {val[31:3], 3'd0}; known[1] = 1; bus(1, IMG, val); end
          5: if (known[0] && chance(500)) bus(0, WGT, 0); else if (known[1]) bus(0, IMG, 0);
          6: begin val = $urandom; shadow[2] = val & 32'h1FFF_0FFF; known[2] = 1; bus(1, IBUF, val); end
          default: begin ev_what = 2'($urandom_range(3, 1)); ev_c++; cause |= {ev_what[1], 2'b00, ev_what[0]}; p = EVENT; waited = 0; end
        endcase
      end
      EVENT: begin                                         // the line follows an event by itself
        waited++;
        if (on && irq) begin p = IDLE; seen++; nap = $urandom_range(3); end
        else if (waited > 40) begin if (on) bad("no interrupt after an event"); p = IDLE; end
      end
      default: begin
        if (penable) waited++;
        if (waited > 2000) bad("the access to a register does not come back");
        if (penable && pready) begin
          accs++; acc_c++;
          if (acc_k != acc_c) bad($sformatf("rule 5: %0d accesses arrived, %0d were made when this one returns", acc_k, acc_c));
          if (acc_is[40:32] != {wr, what} || (wr && acc_is[31:0] != val)) bad("the access arrived changed");
          if (jobs_k != jobs_c) bad("rule 5: number of images queued");
          if (irq !== (on && cause != 0)) bad($sformatf("rule 4: a write of %h to %h returns and irq is still %0d", val, what, irq));
          if (real_f && steady == epoch && p_start == epoch) begin
            if (fresh) begin if (waited > after_max) after_max = waited; if (waited > ACCESS + BACK) bad($sformatf("first access after rst: %0d cycles", waited)); end
            else begin if (waited > wait_max) wait_max = waited; if (waited > ACCESS) bad($sformatf("access to a register: %0d cycles of the CPU", waited)); end
          end
          if (fresh && waited > ACCESS) early++;
          fresh = 0;
        end
        if (b_ack) begin
          b_req <= 0; p = IDLE; nap = handler || chance(300) ? 1 : $urandom_range(chance(500) ? 10 : 100);
          if (!wr) case (what)
            WGT: if (b_rdata != shadow[0]) bad("read back WGT_ADDR");
            IMG: if (b_rdata != shadow[1]) bad("read back IMG_ADDR");
            IRQ: if (b_rdata != {28'd0, cause}) bad("the handler reads the wrong cause");
            default: ;
          endcase
          else if (handler) begin handler = 0; handled++; if (irq) bad("rule 4: the handler returns and the interrupt is still there"); end
        end
      end
    endcase
  end

  // ---- rst, M3 ----
  int resets = 0, edges = 0, back = 0, back_max = 0;
  always @(posedge k) if (rst) edges = 0; else if (!n_rst_n) edges++;
  always @(posedge c) if (rst) back = 0; else if (!dut.c_rst_n) begin back++; if (real_f && steady == epoch) begin if (back > back_max) back_max = back; if (back > BACK) bad("the half of the CPU takes too long to come back"); end end
  always @(posedge n_rst_n) if ($time > 1 && edges < 8) bad($sformatf("the NPU had only %0d cycles of reset", edges));
  always @(posedge dut.c_rst_n) if ($time > 1 && !n_rst_n) bad("the half of the CPU is back before the NPU");
  initial begin
    // an asynchronous reset is a level for a real register, for the simulator it starts with an edge. At
    // power-up the registers are random here: without the edge they would stay so up to the first clock
    #1 rst = 1;
    repeat (5) @(posedge c);
    rst <= 0;
    forever begin
      repeat (chance(200) ? $urandom_range(60, 5) : $urandom_range(12000, 200)) @(posedge c);
      if (bursts >= n) break;
      rst <= 1; resets++;
      @(posedge rst); #1;
      if (n_rst_n || dut.c_rst_n || dut.h_rst_n) bad("rst does not stop both halves at once");
      repeat ($urandom_range(6, 1)) @(posedge c);
      rst <= 0;
    end
  end

  // ---- run ----
  initial begin
    void'($value$plusargs("n=%d", n));
    new_epoch();
    while (bursts < n) begin repeat (3000) @(posedge k); new_epoch(); end
    direct = 1;
    repeat (6000) @(posedge c);
    if (want.size() != 0) bad("Sobel: reads without an answer");
    for (int i = 0; i < 32768; i++) if (ram[i] != good_k[i] || ram[32768 + i] != good_c[i]) bad("the RAM is not as it must be at the end");
    for (int i = 1; i <= 16; i++) if (lens_r[i] == 0 || lens_w[i] == 0) bad("a length was never tried");
    if (outs_r == 0 || outs_w == 0 || resets == 0 || cut[RD] == 0 || cut[WR] == 0 || cut[DONE] == 0 || cut_bus == 0 || early == 0) bad("something was never tried");
    if (handled == 0 || seen == 0 || enables == 0) bad("an interrupt was never tried");
    $display("PASS %0d bursts, %0d accesses, %0d interrupts handled, %0d epochs, old value taken %0d times", bursts, accs, handled, epoch, cdc_tb::late);
    $display("%0d resets: %0d in a read, %0d in a write, %0d before m_wdone, %0d in an access; %0d first accesses had to wait", resets, cut[RD], cut[WR], cut[DONE], cut_bus, early);
    $display("155 / 100 MHz: first word at most %0d NPU cycles, next ones %0d; access %0d CPU cycles, first one after rst %0d; the half of the CPU is back after %0d", first_max, gap_max, wait_max, after_max, back_max);
    $finish;
  end
endmodule
