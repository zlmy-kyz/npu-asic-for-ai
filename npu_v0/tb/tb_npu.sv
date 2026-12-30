// tb_npu.sv : the whole NPU (npu_top), used only through its ports: APB registers,
// interrupt, memory port. The testbench is the CPU and the external memory
// (mem_model.sv). Data only comes from the memory; after every layer the activation
// SRAMs are compared with the results of the TFLite reference (npu_files.py), and so
// are the 10 numbers that arrive in the memory.
// With +define+AXI it is the block for the FPGA, npu_pynq.v, with an AXI memory.
//   +dir=DIR      files of npu_files.py
//   +test=images  3 images in a row (+images=N), driven by the interrupt; CYCLES register
//        =stop    one image, stopped after every layer; the result is dumped through the DMA
//        =clear   cleared at random times, then an image
//        =cpu     the CPU is late with images and switches "run" off and on
//        =error   wrong header, errors of the memory: interrupt, clear, and on again
//   +lat=N        cycles from a request to the first word;  +slow=P  memory ready in P % of the cycles
//   +resident     all weights on chip (needs WB = 10)
//   +steady=N     cycles per image of the model; with another image behind it an image may differ by 10
// The last line says PASS or FAIL.
module tb_npu #(
  parameter int WB = 2
);
  localparam int AW = 15, WGT = 'h400, IMG = 'h3000, RES = 'h5000, DMP = 'h6000, NL = 11, EXP = 10832;
  localparam logic [7:0] CTRL = 8'h00, STATUS = 8'h04, WGT_ADDR = 8'h08, IMG_ADDR = 8'h0C, RES_ADDR = 8'h10, STOP = 8'h14,
                         CYCLES = 8'h18, IRQ = 8'h1C, DUMP_SRC = 8'h20, DUMP_DST = 8'h24;
  localparam logic [3:0] I_IMG = 4'd1, I_STOP = 4'd2, I_ERR = 4'd4, I_DUMP = 4'd8;
  logic clk = 1'b0;
  always #5 clk = !clk;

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
  npu_top   #(.WB(WB)) dut (.*);
  mem_model #(.AW(AW)) u_mem (.*);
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

  function automatic logic [63:0] act_word(input logic [11:0] a);
    unique case (a[11:10])
      2'd0:    return `DUT.u_buf.g_act[0].u_ram.mem[a[9:0]];
      2'd1:    return `DUT.u_buf.g_act[1].u_ram.mem[a[9:0]];
      2'd2:    return `DUT.u_buf.g_act[2].u_ram.mem[a[9:0]];
      default: return `DUT.u_buf.g_act[3].u_ram.mem[a[9:0]];
    endcase
  endfunction
  function automatic logic [63:0] mask(input int bytes);
    return bytes >= 8 ? '1 : (64'd1 << (8 * bytes)) - 64'd1;
  endfunction
  // the result of layer l (from 0) of image i, in the SRAM or dumped to the memory
  function automatic void compare(input int l, input int i, input bit dumped);
    int wrong = 0;
    for (int w = 0; w < l_ch[l] * l_h[l] * l_wpr[l]; w++) begin
      logic [63:0] got = dumped ? u_mem.mem[AW'(DMP + w)] : act_word(12'(l_addr[l] + w));
      compared++;
      if (((got ^ expect_w[i * EXP + l_off[l] + w]) & mask(l_bytes[l])) != 0) wrong++;
    end
    if (wrong != 0) bad($sformatf("layer %0d of image %0d%s: %0d of %0d words wrong", l + 1, i, dumped ? " (dump)" : "", wrong, l_ch[l] * l_h[l] * l_wpr[l]));
  endfunction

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
      if (was_end) begin                    // the last word of the layer is in the SRAM now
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

  // ---- the CPU ----
  task automatic wr(input logic [7:0] a, input logic [31:0] d);
    psel <= 1'b1; penable <= 1'b0; pwrite <= 1'b1; paddr <= a; pwdata <= d;
    @(posedge clk);
    penable <= 1'b1;
    do @(posedge clk); while (!pready);
    psel <= 1'b0; penable <= 1'b0; pwdata <= $urandom; paddr <= 8'($urandom);
    if (a == RES_ADDR) begin img_of.push_back(int'((`DUT.u_regs.job_img >> 3) - IMG) / 'h200); n_pushed++; end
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
  logic [31:0] q;
  task automatic push(input int i);
    do rd(STATUS, q); while (q[5:4] == 0);
    wr(IMG_ADDR, 32'((IMG + 'h200 * i) * 8));
    wr(RES_ADDR, 32'((RES + 32 * (n_pushed % 8)) * 8));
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
  bit          ok;
  initial begin
    if (!$value$plusargs("dir=%s", dir) || !$value$plusargs("test=%s", test)) $fatal(1, "+dir= and +test= are missing");
    if (!$value$plusargs("lat=%d", lat)) lat = 1;
    if (!$value$plusargs("slow=%d", slow)) slow = 100;
    if (!$value$plusargs("images=%d", n)) n = 3;
    if (!$value$plusargs("steady=%d", steady)) steady = 0;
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
    wr(WGT_ADDR, 32'(WGT * 8));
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
          if (int'(q) != gap) bad($sformatf("CYCLES is %0d, but the results were %0d cycles apart", q, gap));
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
          wait_irq(I_STOP | I_IMG, 100, ok);
          if (ok) check_result(0);
        end else wait_irq(I_STOP, 60_000, ok);
        if (!ok) break;
        rd(STATUS, q);
        if (!q[1]) bad("STATUS does not say stopped");
        wr(DUMP_SRC, 32'(l_addr[l]) | 32'(l_words[l]) << 16);
        wr(DUMP_DST, 32'(DMP * 8));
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
      repeat (5000) @(posedge clk);
      if (irq) bad("interrupt although it is switched off");
      if (n_done != 1 || layers_seen != NL) bad("the image after run was switched off must wait, the one before must end");
      rd(IRQ, q);
      if (q != 1) bad("the cause is not remembered while the interrupt is off");
      wr(CTRL, 32'(on));
      wait_irq(I_IMG, 100, ok);
      check_result(0);
      wait_irq(I_IMG, 300_000, ok);
      if (ok) check_result(1);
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
    end else $fatal(1, "unknown test %s", test);
    sva = `DUT.u_dma.u_sva.err + `DUT.u_pp.u_sva.err + `DUT.u_buf.u_bank_sva.err + `DUT.u_buf.u_rst_sva.err + `DUT.u_array.u_gap_sva.err;
    err += u_mem.err + sva;
    $display("%s: %0d results, %0d layers, %0d words compared, %0d cycles, %0d errors, %0d of them assertions",
             err == 0 && results > 0 && compared > 0 ? "PASS" : "FAIL", results, layers_seen, compared, cyc, err, sva);
    $finish;
  end
endmodule
