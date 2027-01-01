// tb_npu.sv : the whole NPU (npu_top), used only through its ports: APB registers,
// interrupt, memory port. The testbench is the CPU and the external memory
// (mem_model.sv). Data only comes from the memory; after every layer the activation
// SRAMs are compared with the results of the TFLite reference (npu_files.py), and so
// are the 10 numbers that arrive in the memory.
// With +define+AXI it is the block for the FPGA, npu_pynq.v, with an AXI memory.
// With +define+GLS it looks at nothing inside npu_top, so a netlist can take its place
// (run_gls.sh). The layers are then compared only in +test=stop, where the DMA dumps them.
//   +dir=DIR      files of npu_files.py
//   +test=images  3 images in a row (+images=N), driven by the interrupt; CYCLES register
//        =stop    one image, stopped after every layer; the result is dumped through the DMA
//        =clear   cleared at random times, then an image
//        =cpu     the CPU is late with images and switches "run" off and on
//        =error   wrong header, errors of the memory: interrupt, clear, and on again
//        =rand    66 random layers of file number +layers=K, each as a network of its own
//        =regs    every register after the reset and after writes; two full weight banks, dumped
//   +lat=N        cycles from a request to the first word;  +slow=P  memory ready in P % of the cycles
//   +resident     all weights on chip (needs WB = 10)
//   +base=HEX     the memory begins at this byte address (multiple of 2^18), to use the upper address bits
//   +steady=N     cycles per image of the model; with another image behind it an image may differ by 10
// The last line says PASS or FAIL.
module tb_npu #(
  parameter int WB = 2
);
  localparam int AW = 15, WGT = 'h400, IMG = 'h3000, RES = 'h5000, DMP = 'h6000, NL = 11, EXP = 10832;
  localparam logic [7:0] CTRL = 8'h00, STATUS = 8'h04, WGT_ADDR = 8'h08, IMG_ADDR = 8'h0C, RES_ADDR = 8'h10, STOP = 8'h14,
                         CYCLES = 8'h18, IRQ = 8'h1C, DUMP_SRC = 8'h20, DUMP_DST = 8'h24, IMG_BUF = 8'h28, RES_BUF = 8'h2C;
  localparam logic [3:0] I_IMG = 4'd1, I_STOP = 4'd2, I_ERR = 4'd4, I_DUMP = 4'd8;
  logic clk = 1'b0;
  always #5 clk = !clk;
  logic [31:0] origin = '0;                   // where the memory begins for the NPU

  logic        rst_n = 1'b0, psel = 1'b0, penable = 1'b0, pwrite = 1'b0, pready, irq;
  logic [7:0]  paddr = '0;
  logic [31:0] pwdata = '0, prdata;
  logic        m_req_valid, m_req_ready, m_req_we, m_rvalid, m_rready, m_rerr, m_wvalid, m_wready, m_wdone, m_werr;
  logic [31:0] m_req_addr;
  logic [4:0]  m_req_len;
  logic [63:0] m_rdata, m_wdata;
`ifdef AXI
  logic [31:0] m_axi_awaddr, m_axi_araddr;
  logic [7:0]  m_axi_awlen, m_axi_arlen, m_axi_wstrb;
  logic [2:0]  m_axi_awsize, m_axi_arsize, m_axi_awprot, m_axi_arprot;
  logic [1:0]  m_axi_awburst, m_axi_arburst, m_axi_bresp, m_axi_rresp;
  logic [3:0]  m_axi_awcache, m_axi_arcache;
  logic [63:0] m_axi_wdata, m_axi_rdata;
  logic        m_axi_awvalid, m_axi_awready, m_axi_wvalid, m_axi_wready, m_axi_wlast, m_axi_bvalid, m_axi_bready;
  logic        m_axi_arvalid, m_axi_arready, m_axi_rvalid, m_axi_rready, m_axi_rlast;
  npu_pynq #(.WB(WB)) u_board (.*, .s_apb_psel(psel), .s_apb_penable(penable), .s_apb_pwrite(pwrite), .s_apb_paddr({24'h43C000, paddr}),
    .s_apb_pwdata(pwdata), .s_apb_prdata(prdata), .s_apb_pready(pready), .s_apb_pslverr());
  axi_mem #(.AW(AW)) u_mem (.*);
`define DUT u_board.u_npu
`else
`ifdef GLS
  npu_top              dut (.*);            // a netlist has no parameters
`else
  npu_top   #(.WB(WB)) dut (.*);
`endif
  mem_model #(.AW(AW)) u_mem (.*, .m_req_addr(m_req_addr - origin));
`define DUT dut
`endif

  // ---- what is right ----
  logic [63:0] expect_w [4 * EXP];
  int l_addr [NL], l_words [NL], l_ch [NL], l_h [NL], l_wpr [NL], l_bytes [NL], l_off [NL];
  int err = 0, cyc = 0, compared = 0, layers_seen = 0;
  int n_done, n_pushed, ctrl_img, done_at, gap;     // gap: cycles between the last two results
  int img_of [$];                           // image number of every job
  function automatic void bad(string what);
    err++;
    if (err <= 5) $display("cycle %0d: %s", cyc, what);
  endfunction

`ifndef GLS
  function automatic logic [63:0] act_word(input logic [11:0] a);
    unique case (a[11:10])
      2'd0:    return `DUT.u_buf.g_act[0].u_ram.mem[a[9:0]];
      2'd1:    return `DUT.u_buf.g_act[1].u_ram.mem[a[9:0]];
      2'd2:    return `DUT.u_buf.g_act[2].u_ram.mem[a[9:0]];
      default: return `DUT.u_buf.g_act[3].u_ram.mem[a[9:0]];
    endcase
  endfunction
`endif
  function automatic logic [63:0] mask(input int bytes);
    return bytes >= 8 ? '1 : (64'd1 << (8 * bytes)) - 64'd1;
  endfunction
  // the result of layer l (from 0) of image i, in the SRAM or dumped to the memory
  function automatic void compare(input int l, input int i, input bit dumped);
    int wrong = 0;
    for (int w = 0; w < l_ch[l] * l_h[l] * l_wpr[l]; w++) begin
`ifdef GLS
      logic [63:0] got = u_mem.mem[AW'(DMP + w)];
`else
      logic [63:0] got = dumped ? u_mem.mem[AW'(DMP + w)] : act_word(12'(l_addr[l] + w));
`endif
      compared++;
      if (((got ^ expect_w[i * EXP + l_off[l] + w]) & mask(l_bytes[l])) != 0) wrong++;
    end
    if (wrong != 0) bad($sformatf("layer %0d of image %0d%s: %0d of %0d words wrong", l + 1, i, dumped ? " (dump)" : "", wrong, l_ch[l] * l_h[l] * l_wpr[l]));
  endfunction

`ifdef GLS
  // from outside: an image is done when the burst with its result has landed
  logic [31:0] w_at;
  always @(posedge clk) begin
    cyc++;
    if (m_req_valid && m_req_ready && m_req_we) w_at <= m_req_addr - origin;
    if (m_wdone && !m_werr && w_at[31:3] >= 29'(RES) && w_at[31:3] < 29'(RES + 256)) begin
      n_done++;
      layers_seen += NL;
      gap     = cyc - done_at;
      done_at = cyc;
    end
  end
  localparam int GAP = 8;                   // the NPU counts a few cycles later, when the buffer is free
`else
  localparam int GAP = 0;
  logic       was_end = 1'b0, was_core = 1'b0;
  logic [6:0] was_layer;
  always @(posedge clk) begin
    cyc++;
    was_end   <= `DUT.core_rst_n && `DUT.u_ctrl.layer_end;
    was_layer <= `DUT.u_ctrl.layer;
    was_core  <= `DUT.core_rst_n;
    if (was_core && !`DUT.core_rst_n && u_mem.busy) bad("reset of the core during a burst");
    if (!`DUT.core_rst_n) begin
      img_of = {};
      n_done = 0; n_pushed = 0; ctrl_img = 0;
    end else begin
      if (was_end && test != "rand") begin  // the last word of the layer is in the SRAM now
        layers_seen++;
        if (ctrl_img >= n_pushed) bad("a layer of an image that nobody queued");
        else compare(int'(was_layer) - 1, img_of[ctrl_img], 1'b0);
        if (was_layer == 7'(NL)) ctrl_img++;
      end
      if (`DUT.img_done) begin
        n_done++;
        gap     = cyc - done_at;
        done_at = cyc;
      end
    end
  end
`endif

  // ---- the CPU ----
  task automatic wr(input logic [7:0] a, input logic [31:0] d);
    psel <= 1'b1; penable <= 1'b0; pwrite <= 1'b1; paddr <= a; pwdata <= d;
    @(posedge clk);
    penable <= 1'b1;
    do @(posedge clk); while (!pready);
    psel <= 1'b0; penable <= 1'b0; pwdata <= $urandom; paddr <= 8'($urandom);
    if (a == IMG_ADDR) img_at = d - origin;
    if (a == RES_ADDR) begin img_of.push_back((int'(img_at >> 3) - IMG) / 'h200); n_pushed++; end
    repeat ($urandom_range(3, 1)) @(posedge clk);
  endtask
  task automatic rd(input logic [7:0] a, output logic [31:0] d);
    psel <= 1'b1; penable <= 1'b0; pwrite <= 1'b0; paddr <= a;
    @(posedge clk);
    penable <= 1'b1;
    do @(posedge clk); while (!pready);
    d = prdata;
    psel <= 1'b0; penable <= 1'b0;
    repeat ($urandom_range(3, 1)) @(posedge clk);
  endtask
  logic [31:0] q, img_at;
  task automatic push(input int i);
    do rd(STATUS, q); while (q[5:4] == 0);
    wr(IMG_ADDR, origin + 32'((IMG + 'h200 * i) * 8));
    wr(RES_ADDR, origin + 32'((RES + 32 * (n_pushed % 8)) * 8));
  endtask
  // waits for the interrupt, checks its cause, clears it
  task automatic wait_irq(input logic [3:0] want, input int limit, output bit ok);
    int t = 0;
    while (!irq && t < limit) begin @(posedge clk); t++; end
    ok = irq;
    if (!ok) begin bad($sformatf("no interrupt after %0d cycles, waiting for %b", t, want)); return; end
    rd(IRQ, q);
    if (q[3:0] != want) begin bad($sformatf("cause of the interrupt is %b, expected %b", q[3:0], want)); ok = 1'b0; end
    wr(IRQ, 32'(want));
    if (irq) bad("the interrupt stays on");
  endtask
  // the result of job number j has arrived
  task automatic check_result(input int j);
    for (int i = 0; i < 10; i++)
      if (u_mem.mem[AW'(RES + 32 * (j % 8) + i)][7:0] != expect_w[img_of[j] * EXP + l_off[NL-1] + i][7:0]) begin
        bad($sformatf("result of job %0d in the memory is wrong", j));
        break;
      end
    rd(STATUS, q);
    if (int'(q[31:16]) != j + 1) bad($sformatf("STATUS counts %0d results, expected %0d", q[31:16], j + 1));
    results++;
  endtask
  task automatic clear();
    wr(CTRL, 32'(on) | 32'd8);
    do rd(CTRL, q); while (q[3]);
    if (q[3:0] != (on & 4'b1110)) bad("CTRL after a clear");
    rd(STATUS, q);
    if (q != 32'h20) bad($sformatf("STATUS after a clear is %h", q));
    if (irq) bad("interrupt after a clear");
`ifdef GLS
    img_of = {};                            // otherwise done with the reset inside
    n_done = 0; n_pushed = 0;
`endif
  endtask
  // whatever is still going on must come to an end
  task automatic wait_idle(input int limit);
    int t = 0;
    do begin rd(STATUS, q); t++; end while (q[0] && t < limit);
    if (q[0]) bad("STATUS says busy for ever");
  endtask

  string       dir, test;
  int          n, lat, slow, f, sva, t, results = 0, base, steady, steady_seen = 0;
  logic [3:0]  on;                          // CTRL: run, resident, interrupt
  logic [63:0] keep;
  logic [63:0] rnd [1 << 19];
  int          r_at, r_wgt, r_dst, r_words, r_bytes, wrong;
  logic [7:0]  reg_a [6];
  logic [31:0] reg_m [6], reg_d [6];
  bit          ok, need = 1'b1;             // need: words must have been compared
  initial begin
    if (!$value$plusargs("dir=%s", dir) || !$value$plusargs("test=%s", test)) $fatal(1, "+dir= and +test= are missing");
    if (!$value$plusargs("lat=%d", lat)) lat = 1;
    if (!$value$plusargs("slow=%d", slow)) slow = 100;
    if (!$value$plusargs("images=%d", n)) n = 3;
    if (!$value$plusargs("steady=%d", steady)) steady = 0;
    if (!$value$plusargs("base=%h", origin)) origin = '0;
`ifdef GLS
    if (!$value$plusargs("fault=%d", gls_pkg::fault)) gls_pkg::fault = 0;
`endif
    on = $test$plusargs("resident") != 0 ? 4'b0111 : 4'b0101;
    $readmemh({dir, "/mem.hex"}, u_mem.mem);
    $readmemh({dir, "/expect.hex"}, expect_w);
    f = $fopen({dir, "/layers.txt"}, "r");
    for (int l = 0; l < NL; l++)
      if ($fscanf(f, "%d %d %d %d %d %d %d", l_addr[l], l_words[l], l_ch[l], l_h[l], l_wpr[l], l_bytes[l], l_off[l]) != 7) $fatal(1, "layers.txt");
    u_mem.lat_lo = lat; u_mem.lat_hi = slow < 100 ? 2 * lat : lat;
    u_mem.p_req = slow; u_mem.p_r = slow; u_mem.p_w = slow;
`ifdef AXI
    u_mem.aw_mode = $urandom_range(3);
`endif
    repeat (4) @(posedge clk);
    rst_n <= 1'b1;
    u_mem.on = 1'b1;
    repeat (4) @(posedge clk);
    wr(WGT_ADDR, origin + 32'(WGT * 8));
    if (test == "images") begin
      wr(CTRL, 32'(on));
      push(0);
      push(1 % n == 0 ? 0 : 1);
      for (int i = 0; i < n; i++) begin
        wait_irq(I_IMG, 450_000, ok);
        if (!ok) break;
        if (i + 2 < n) push((i + 2) % 4);
        check_result(i);
        rd(CYCLES, q);
        if (i > 0) begin
          if (int'(q) > gap + GAP || int'(q) < gap - GAP) bad($sformatf("CYCLES is %0d, but the results were %0d cycles apart", q, gap));
          $display("image %0d: %0d cycles", i, q);
          if (steady > 0 && i < n - 1) begin        // the last one has no next image to load
            steady_seen++;
            if (int'(q) > steady + 10 || int'(q) < steady - 10) bad($sformatf("%0d cycles per image, the model has %0d", q, steady));
          end
        end
      end
      if (n == 1) wait_irq(I_IMG, 450_000, ok);
      if (steady > 0 && steady_seen == 0) bad("no image to compare with the model");
      wait_idle(20_000);
    end else if (test == "stop") begin
      wr(STOP, 32'h81);
      wr(CTRL, 32'(on));
      push(1);
      for (int l = 0; l < NL; l++) begin
        if (l == NL - 1) begin              // the last layer: its result arrives although the NPU has stopped
          t = 0;
          while (n_done == 0 && t < 5000) begin @(posedge clk); t++; end
          repeat (GAP) @(posedge clk);
          wait_irq(I_STOP | I_IMG, 100, ok);
          if (ok) check_result(0);
        end else wait_irq(I_STOP, 60_000, ok);
        if (!ok) break;
        rd(STATUS, q);
        if (!q[1]) bad("STATUS does not say stopped");
        if (l == 2) begin                   // a write without "go on" changes nothing
          wr(STOP, 32'h80 | 32'(l + 1));
          repeat (100) @(posedge clk);
          rd(STATUS, q);
          if (!q[1]) bad("goes on without being told");
        end
        wr(DUMP_SRC, 32'(l_addr[l]) | 32'(l_words[l]) << 16);
        wr(DUMP_DST, origin + 32'(DMP * 8));
        rd(STATUS, q);
        if (!q[0]) bad("STATUS does not say busy during a dump");
        wait_irq(I_DUMP, 60_000, ok);
        if (!ok) break;
        compare(l, 1, 1'b1);
        if (l == 5) push(2);                // the next image is loaded while this one goes on
        wr(STOP, 32'h180 | 32'(l + 2));     // go on to the next layer; the second image: there is no layer 12
      end
      if (ok) begin
        wait_irq(I_IMG, 400_000, ok);
        if (ok) check_result(1);
      end
      wait_idle(20_000);
    end else if (test == "clear") begin
      for (int k = 0; k < n; k++) begin
        wr(CTRL, 32'(on));
        push($urandom_range(3));
        repeat ($urandom_range(k == 0 ? 3000 : 120_000)) @(posedge clk);
        // the memory port is mostly idle: meet a burst every other time
        for (int w = 0; k % 2 == 1 && !u_mem.busy && w < 20_000; w++) @(posedge clk);
        clear();
      end
      wr(CTRL, 32'(on));
      push(3);
      wait_irq(I_IMG, 400_000, ok);
      if (ok) check_result(0);
      wait_idle(20_000);
    end else if (test == "cpu") begin
      push(2);                              // queued before "run"
      repeat (2000) @(posedge clk);
      if (layers_seen != 0) bad("starts without run");
      wr(CTRL, 32'(on));
      repeat (5000) @(posedge clk);
      wr(CTRL, 32'(on) & ~32'd5);           // no run, no interrupt; this image goes on, the next one must wait
      push(0);
      t = 0;
      while (n_done < 1 && t < 300_000) begin @(posedge clk); t++; end
      repeat (20_000) @(posedge clk);
      if (irq) bad("interrupt although it is switched off");
      if (n_done != 1 || layers_seen != NL) bad("the image after run was switched off must wait, the one before must end");
      rd(IRQ, q);
      if (q != 1) bad("the cause is not remembered while the interrupt is off");
      wr(CTRL, 32'(on));
      t = cyc;
      wait_irq(I_IMG, 100, ok);
      check_result(0);
      wait_irq(I_IMG, 300_000, ok);
      if (ok) check_result(1);
      if (cyc - t < 195_000) bad($sformatf("the image that had to wait is ready %0d cycles after run", cyc - t));
      wait_idle(20_000);
    end else if (test == "error") begin
      for (int k = 0; k < 4; k++) begin
        base = k == 3 ? RES + 3 : k == 2 ? IMG + 'h400 + 100 : WGT;
        keep = u_mem.mem[AW'(base)];
        if (k == 0)      u_mem.mem[AW'(base)][56] = 1'b0;               // header of the first slice
        else if (k == 1) u_mem.bad_read = WGT + 5000;                   // a weight word in the middle
        else if (k == 2) u_mem.bad_read = base;                         // the image
        else             u_mem.bad_write = base;                        // the result
        wr(CTRL, 32'(on));
        push(2);
        wait_irq(I_ERR, 400_000, ok);
        rd(STATUS, q);
        if (q[3:2] != (k == 0 ? 2'b01 : 2'b10)) bad($sformatf("error bits of STATUS are %b in case %0d", q[3:2], k));
        if (!q[0]) bad("the image is not finished, but STATUS does not say busy");
        t = u_mem.bursts;
        repeat (3000) @(posedge clk);
        if (u_mem.bursts != t) bad("the DMA goes on after an error");
        u_mem.mem[AW'(base)] = keep;
        u_mem.bad_read = -1; u_mem.bad_write = -1;
        clear();
      end
      wr(CTRL, 32'(on));
      push(3);
      wait_irq(I_IMG, 400_000, ok);
      if (ok) check_result(0);
    end else if (test == "rand") begin
      if (!$value$plusargs("layers=%d", n)) n = 1;
      $readmemh($sformatf("%s/rand%0d.hex", dir, n), rnd);
      f = $fopen($sformatf("%s/rand%0d.txt", dir, n), "r");
      if (f == 0) $fatal(1, "no random layers");
      while ($fscanf(f, "%d %d %d %d %d", r_at, r_wgt, r_dst, r_words, r_bytes) == 5) begin
        for (int i = 0; i < r_wgt; i++)   u_mem.mem[AW'(WGT + i)] = rnd[19'(r_at + i)];
        for (int i = 0; i < 4096; i++)    u_mem.mem[AW'(IMG + i)] = rnd[19'(r_at + r_wgt + i)];
        for (int i = 0; i < r_words; i++) u_mem.mem[AW'(DMP + i)] = {$urandom, $urandom};
        if (slow < 100) begin               // another speed for every layer
          u_mem.lat_hi = $urandom_range(2 * lat, lat);
          u_mem.p_req = $urandom_range(100, slow); u_mem.p_r = $urandom_range(100, slow); u_mem.p_w = $urandom_range(100, slow);
        end
        wr(WGT_ADDR, origin + 32'(WGT * 8));
        on = results % 2 == 1 ? 4'b0111 : 4'b0101;    // every other one with all weights on chip
        wr(IMG_BUF, 32'(4096) << 16);
        wr(RES_BUF, 32'(r_words) << 16 | 32'(r_dst));
        wr(CTRL, 32'(on));
        wr(IMG_ADDR, origin + 32'(IMG * 8));
        wr(RES_ADDR, origin + 32'(DMP * 8));
        wait_irq(I_IMG, 200_000, ok);
        if (!ok) break;
        wrong = 0;
        for (int i = 0; i < r_words; i++) begin
          compared++;
          if (((u_mem.mem[AW'(DMP + i)] ^ rnd[19'(r_at + r_wgt + 4096 + i)]) & mask(r_bytes)) != 0) wrong++;
        end
        if (wrong != 0) bad($sformatf("random layer %0d: %0d of %0d words wrong", results + 1, wrong, r_words));
        results++;
        clear();
      end
      if (ok && results < 60) bad($sformatf("only %0d random layers", results));
    end else if (test == "regs") begin
      // reset values, then every bit that can be written, as 1 and as 0 (spec, "寄存器")
      rd(CTRL, q);     if (q != 0) bad("CTRL after the reset");
      rd(STATUS, q);   if (q != 32'h20) bad("STATUS after the reset");
      rd(STOP, q);     if (q[7]) bad("STOP after the reset");
      rd(CYCLES, q);   if (q != 0) bad("CYCLES after the reset");
      rd(IRQ, q);      if (q != 0) bad("IRQ after the reset");
      rd(IMG_BUF, q);  if (q != {3'd0, 13'd384, 4'd0, 12'd2048}) bad("IMG_BUF after the reset");
      rd(RES_BUF, q);  if (q != {3'd0, 13'd10, 4'd0, 12'd3056}) bad("RES_BUF after the reset");
      for (int k = 0; k < 40; k++) begin
        for (int r = 0; r < 6; r++) begin
          reg_a[r] = r == 0 ? WGT_ADDR : r == 1 ? IMG_ADDR : r == 2 ? STOP : r == 3 ? DUMP_SRC : r == 4 ? IMG_BUF : RES_BUF;
          reg_m[r] = r == 0 ? 32'hFFFF_FF80 : r == 1 ? 32'hFFFF_FFF8 : r == 2 ? 32'h0000_00FF : r == 3 ? 32'h1FFF_7FFF : 32'h1FFF_0FFF;
          reg_d[r] = k < 32 ? 32'd1 << ((k + 5 * r) % 32) : k == 32 ? '1 : k == 33 ? '0 : $urandom;
          wr(reg_a[r], reg_d[r] & (r == 2 ? 32'hFFFF_FEFF : '1));          // not "go on"
        end
        for (int r = 0; r < 6; r++) begin
          rd(reg_a[r], q);
          if (q != (reg_d[r] & reg_m[r])) bad($sformatf("register %h is %h, written %h", reg_a[r], q, reg_d[r]));
        end
      end
      // transfers of other blocks on the same bus: no psel
      for (int a = 0; a < 'h30; a += 4) begin
        penable <= 1'b1; pwrite <= 1'b1; paddr <= 8'(a); pwdata <= $urandom;
        @(posedge clk);
      end
      penable <= 1'b0;
      @(posedge clk);
      for (int r = 0; r < 6; r++) begin
        rd(reg_a[r], q);
        if (q != (reg_d[r] & reg_m[r])) bad($sformatf("register %h is written without psel", reg_a[r]));
      end
      for (int a = 'h30; a < 'h100; a += 4) begin
        wr(8'(a), $urandom);
        rd(8'(a), q);
        if (q != 0) bad($sformatf("address %h reads %h", a, q));
      end
      if (u_mem.bursts != 0) bad("the memory is used before run");
      // two weight slices that fill their banks to the last word, then a dump of them
      f = 'h4000;
      for (int k = 0; k < 2; k++)
        for (int i = 0; i <= 1024; i++)
          u_mem.mem[AW'(f + 1025 * k + i)] = i == 0 ? {8'hA5, 44'd0, k == 1, 11'd1024} : {$urandom, $urandom};
      wr(STOP, 0);
      wr(WGT_ADDR, origin + 32'(f * 8));
      wr(CTRL, 32'(on));
      do begin t = u_mem.bursts; repeat (400) @(posedge clk); end while (u_mem.bursts != t);
      for (int k = 0; k < 2; k++) begin
        wr(DUMP_SRC, 32'(1024) << 16 | 32'h4000 | 32'(1024 * k));
        wr(DUMP_DST, origin + 32'(DMP * 8));
        wait_irq(I_DUMP, 60_000, ok);
        if (!ok) break;
        for (int i = 0; i < 1024; i++) begin
          compared++;
          if (u_mem.mem[AW'(DMP + i)] != u_mem.mem[AW'(f + 1025 * k + 1 + i)]) begin bad($sformatf("weight bank %0d, word %0d", k, i)); break; end
        end
      end
      results = 1;
      clear();
    end else $fatal(1, "unknown test %s", test);
`ifdef GLS
    sva  = gls_pkg::errors;                 // found by the SRAM model
    need = test == "stop" || test == "regs" || test == "rand";
`ifndef PDK_SRAM
    if (gls_pkg::macros != 6) bad($sformatf("%0d SRAMs", gls_pkg::macros));
`endif
`else
    sva = `DUT.u_dma.u_sva.err + `DUT.u_pp.u_sva.err + `DUT.u_buf.u_bank_sva.err + `DUT.u_buf.u_rst_sva.err + `DUT.u_array.u_gap_sva.err;
`endif
    err += u_mem.err + sva;
    $display("%s: %0d results, %0d layers, %0d words compared, %0d cycles, %0d errors, %0d of them assertions",
             err == 0 && results > 0 && (compared > 0 || !need) ? "PASS" : "FAIL", results, layers_seen, compared, cyc, err, sva);
    $finish;
  end
endmodule
