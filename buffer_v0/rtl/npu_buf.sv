// npu_buf.sv (buffer spec v0.2) : on-chip buffer next to the 8 x 8 array.
//   - 4 activation banks (32 KB) and WB weight banks, 8 KB single-port macros
//   - feeds the array with 8 weights (in_a) and 8 aligned pixels (in_b) a cycle
//   - pr / pw: activation reads and writes of the post-processing
//   - DMA port: lowest priority, the only port that can wait
// Every read takes 3 cycles, request to registered output:
//   request t | macro data t+1 | register behind the macro t+2 | output t+3
// Only one port may use an activation bank in a cycle (the DMA port waits by
// itself). This is not checked here but in simulation, tb/npu_buf_sva.sv.
// The requests of a reset cycle are ignored; a reset does not clear the SRAM.
module npu_buf #(
  parameter int WB = 2                          // weight banks, 2 .. 10
)(
  input  logic                    clk,
  input  logic                    rst_n,        // synchronous, active low
  // DMA port: a request is taken in a cycle with h_valid = h_ready = 1
  input  logic                    h_valid,
  output logic                    h_ready,
  input  logic                    h_we,
  input  logic                    h_sel,        // 0 activations, 1 weights
  input  logic [13:0]             h_addr,
  input  logic [63:0]             h_wdata,
  output logic                    h_rvalid,
  output logic [63:0]             h_rdata,
  // activation words for the array
  input  logic                    ar_valid,
  input  logic                    ar_pad,       // word outside the image
  input  logic [11:0]             ar_addr,
  input  logic [7:0]              pad_val,
  // one term for the array, or one parameter word
  input  logic                    it_valid,
  input  logic                    it_par,
  input  logic [9+$clog2(WB):0]   it_addr,
  input  logic [2:0]              it_al,
  input  logic                    it_first,
  input  logic                    it_last,
  // to the array
  output logic [63:0]             in_a,
  output logic [63:0]             in_b,
  output logic                    in_valid,
  output logic                    in_first,
  output logic                    in_last,
  output logic                    par_valid,    // in_a is a parameter word
  // post-processing
  input  logic                    pr_valid,
  input  logic [11:0]             pr_addr,
  output logic                    pr_rvalid,
  output logic [63:0]             pr_rdata,
  input  logic                    pw_valid,
  input  logic [11:0]             pw_addr,
  input  logic [63:0]             pw_data
);
  localparam int AB  = 4;                       // activation banks
  localparam int WBW = $clog2(WB);              // bits of a weight bank number
  localparam int HAW = 10 + (WBW > 2 ? WBW : 2);

  if (WB < 2 || WB > 10) begin : g_bad_wb
    $error("npu_buf: WB must be 2 .. 10");
  end

  // ---- DMA port: one request is held until its bank is free ----
  logic           hold_v, hold_we, hold_sel;
  logic [HAW-1:0] hold_addr;
  logic [63:0]    hold_wdata;
  logic           h_go;                         // the held request is done now
  assign hold_v = !h_ready;

  always_ff @(posedge clk) begin
    if (!rst_n)       h_ready <= 1'b1;
    else if (h_ready) h_ready <= !h_valid;
    else              h_ready <= h_go;
    if (h_ready && h_valid) begin
      hold_we    <= h_we;
      hold_sel   <= h_sel;
      hold_addr  <= h_addr[HAW-1:0];
      hold_wdata <= h_wdata;
    end
  end

  // ---- activation banks ----
  logic [AB-1:0]       a_ar, a_pr, a_pw, a_h;   // bank selected by each port
  logic [AB-1:0][63:0] a_q;                     // registers behind the macros
  for (genvar b = 0; b < AB; b++) begin : g_act
    logic        go_h, en, we;
    logic [9:0]  addr;
    logic [63:0] wdata, dout;
    assign a_ar[b] = rst_n && ar_valid && !ar_pad && ar_addr[11:10] == 2'(b);
    assign a_pr[b] = rst_n && pr_valid && pr_addr[11:10] == 2'(b);
    assign a_pw[b] = rst_n && pw_valid && pw_addr[11:10] == 2'(b);
    assign a_h[b]  = rst_n && hold_v && !hold_sel && hold_addr[11:10] == 2'(b);
    assign go_h    = a_h[b] && !(a_ar[b] || a_pr[b] || a_pw[b]);
    assign en      = a_ar[b] || a_pr[b] || a_pw[b] || go_h;
    assign we      = a_pw[b] || (go_h && hold_we);
    assign addr    = a_pw[b] ? pw_addr[9:0] : a_pr[b] ? pr_addr[9:0] :
                     a_ar[b] ? ar_addr[9:0] : hold_addr[9:0];
    assign wdata   = a_pw[b] ? pw_data : hold_wdata;
    sram_1024x64 u_ram (.clk, .en, .we, .addr, .wdata, .rdata(dout));
    // no logic in front of this register: the macro needs most of the cycle
    always_ff @(posedge clk) a_q[b] <= dout;
  end

  // ---- weight banks ----
  logic [WB-1:0]       w_it, w_h;
  logic [WB-1:0][63:0] w_q;
  for (genvar b = 0; b < WB; b++) begin : g_wgt
    logic        go_h, en, we;
    logic [9:0]  addr;
    logic [63:0] dout;
    assign w_it[b] = rst_n && it_valid && it_addr[10 +: WBW] == WBW'(b);
    assign w_h[b]  = rst_n && hold_v && hold_sel && hold_addr[10 +: WBW] == WBW'(b);
    assign go_h    = w_h[b] && !w_it[b];
    assign en      = w_it[b] || go_h;
    assign we      = go_h && hold_we;
    assign addr    = w_it[b] ? it_addr[9:0] : hold_addr[9:0];
    sram_1024x64 u_ram (.clk, .en, .we, .addr, .wdata(hold_wdata), .rdata(dout));
    always_ff @(posedge clk) w_q[b] <= dout;
  end

  // A request to a weight bank that does not exist selects no bank: it is done
  // at once, a write is lost and a read returns 0.
  assign h_go = hold_v && !(|(a_h & (a_ar | a_pr | a_pw))) && !(|(w_h & w_it));

  // ---- requests on their way: _1 macro puts data out, _2 data in a_q / w_q ----
  logic           ar_v1, ar_v2, ar_pad1, ar_pad2;
  logic [1:0]     ar_b1, ar_b2;
  logic [7:0]     ar_pv1, ar_pv2;
  logic           it_v1, it_v2, it_par1, it_par2, it_f1, it_f2, it_l1, it_l2;
  logic [2:0]     it_al1, it_al2;
  logic [WBW-1:0] it_b1, it_b2;
  logic           pr_v1, pr_v2;
  logic [1:0]     pr_b1, pr_b2;
  logic           hr_v1, hr_v2, hr_sel1, hr_sel2;
  logic [HAW-11:0] hr_b1, hr_b2;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      {ar_v1, ar_v2} <= '0;
      {it_v1, it_v2} <= '0;
      {pr_v1, pr_v2} <= '0;
      {hr_v1, hr_v2} <= '0;
    end else begin
      {ar_v1, ar_v2} <= {ar_valid, ar_v1};
      {it_v1, it_v2} <= {it_valid, it_v1};
      {pr_v1, pr_v2} <= {pr_valid, pr_v1};
      {hr_v1, hr_v2} <= {h_go && !hold_we, hr_v1};
    end
    {ar_pad1, ar_b1, ar_pv1} <= {ar_pad, ar_addr[11:10], pad_val};
    {ar_pad2, ar_b2, ar_pv2} <= {ar_pad1, ar_b1, ar_pv1};
    {it_par1, it_f1, it_l1, it_al1, it_b1} <= {it_par, it_first, it_last, it_al, it_addr[10 +: WBW]};
    {it_par2, it_f2, it_l2, it_al2, it_b2} <= {it_par1, it_f1, it_l1, it_al1, it_b1};
    {pr_b1, pr_b2} <= {pr_addr[11:10], pr_b1};
    {hr_sel1, hr_b1} <= {hold_sel, hold_addr[HAW-1:10]};
    {hr_sel2, hr_b2} <= {hr_sel1, hr_b1};
  end

  // ---- window: the last 4 activation words, pixels 0-7 are the oldest ----
  // An item requested in cycle u selects in u+2 and so sees the words requested
  // up to u-1.
  logic [31:0][7:0] win;
  always_ff @(posedge clk)
    if (ar_v2) win <= {ar_pad2 ? {8{ar_pv2}} : a_q[ar_b2], win[31:8]};

  // ---- alignment: 8 of the 32 pixels ----
  logic [7:0][7:0] al_d;
  for (genvar j = 0; j < 8; j++) begin : g_al
    always_comb
      unique case (it_al2)
        3'd0:    al_d[j] = win[23 + j];         // 3x3 stride 1, column 1
        3'd1:    al_d[j] = win[16 + j];         //               column 2
        3'd2:    al_d[j] = win[9 + j];          //               column 3
        3'd3:    al_d[j] = win[16 + 2*j];       // 3x3 stride 2, column 1; 1x1 stride 2
        3'd4:    al_d[j] = win[9 + 2*j];        //               column 2
        3'd5:    al_d[j] = win[2 + 2*j];        //               column 3
        default: al_d[j] = win[24 + j];         // 6: fully connected
      endcase
  end

  // ---- bank selection ----
  logic [63:0] w_sel, h_wsel;
  always_comb begin
    w_sel  = '0;
    h_wsel = '0;
    for (int b = 0; b < WB; b++) begin
      if (it_b2 == WBW'(b))          w_sel  |= w_q[b];
      if (hr_b2[WBW-1:0] == WBW'(b)) h_wsel |= w_q[b];
    end
  end

  // ---- output registers; the data registers only move with their valid ----
  always_ff @(posedge clk) begin
    if (!rst_n) begin
      in_valid  <= 1'b0;
      in_first  <= 1'b0;
      in_last   <= 1'b0;
      par_valid <= 1'b0;
      pr_rvalid <= 1'b0;
      h_rvalid  <= 1'b0;
    end else begin
      in_valid  <= it_v2 && !it_par2;
      in_first  <= it_v2 && !it_par2 && it_f2;
      in_last   <= it_v2 && !it_par2 && it_l2;
      par_valid <= it_v2 && it_par2;
      pr_rvalid <= pr_v2;
      h_rvalid  <= hr_v2;
    end
    if (it_v2)             in_a     <= w_sel;
    if (it_v2 && !it_par2) in_b     <= al_d;
    if (pr_v2)             pr_rdata <= a_q[pr_b2];
    if (hr_v2)             h_rdata  <= hr_sel2 ? h_wsel : a_q[hr_b2[1:0]];
  end

  // address bits above the memory, and pixels of the oldest word no mode takes
  wire unused_ok = &{1'b0, h_addr, win[1:0], win[3], win[5], win[7]};

endmodule
