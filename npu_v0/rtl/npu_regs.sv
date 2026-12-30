// npu_regs.sv (npu_v0 spec v0.7) : the registers the CPU sees, APB3, 32 bits.
//   00 CTRL      0 run, 1 weights all on chip, 2 interrupt on, 3 clear (reads 1 until it is done)
//   04 STATUS    0 busy, 1 stopped after a layer, 2 wrong header, 3 memory error,
//                5:4 images that can still be queued, 31:16 images finished
//   08 WGT_ADDR  0C IMG_ADDR  10 RES_ADDR (a write queues an image)
//   14 STOP      6:0 layer, 7 on, 8 write 1: go on
//   18 CYCLES    from the result before, or from the queueing if that was later, to
//                the last result
//   1C IRQ       0 image finished, 1 stopped, 2 error, 3 dump finished; write 1 clears
//   20 DUMP_SRC  13:0 word address, 14 weights, 28:16 words
//   24 DUMP_DST  (a write starts)
//   28 IMG_BUF   2C RES_BUF   11:0 word address in the activation buffer, 28:16 words
// Other addresses and bits read 0. There are no wait states and no errors.
// Clear: no new burst is started, the one under way is received to its end, then all
// blocks behind the registers are reset. It also switches run off and forgets queued
// images, interrupts, the counter and CYCLES; the other registers keep their value.
module npu_regs (
  input  logic        clk,
  input  logic        rst_n,                // synchronous, active low
  input  logic        psel,
  input  logic        penable,
  input  logic        pwrite,
  input  logic [7:0]  paddr,
  input  logic [31:0] pwdata,
  output logic [31:0] prdata,
  output logic        pready,
  output logic        irq,
  // reset of the other blocks
  output logic        core_rst_n,
  output logic        halt,                 // DMA: start no other burst
  input  logic        quiet,                // DMA: none is under way
  // controller
  output logic        run,
  output logic        resident,
  output logic        stop_en,
  output logic [6:0]  stop_layer,
  output logic        resume,
  input  logic        stopped,
  // DMA
  output logic [31:0] wgt_addr,
  output logic        job_push,
  output logic [31:0] job_img,
  output logic [31:0] job_res,
  input  logic [1:0]  job_room,
  input  logic        img_done,
  output logic [11:0] img_buf_addr,
  output logic [12:0] img_buf_words,
  output logic [11:0] res_buf_addr,
  output logic [12:0] res_buf_words,
  output logic        dump_start,
  output logic        dump_sel,
  output logic [13:0] dump_addr,
  output logic [12:0] dump_words,
  output logic [31:0] dump_dst,
  input  logic        dump_done,
  input  logic        err_head,
  input  logic        err_mem,
  input  logic        busy
);
  localparam logic [5:0] CTRL = 6'h00, STATUS = 6'h01, WGT_ADDR = 6'h02, IMG_ADDR = 6'h03, RES_ADDR = 6'h04, STOP = 6'h05,
                         CYCLES = 6'h06, IRQ = 6'h07, DUMP_SRC = 6'h08, DUMP_DST = 6'h09, IMG_BUF = 6'h0A, RES_BUF = 6'h0B;
  logic [5:0] a;
  logic       wr;                           // the access cycle of a write
  assign a      = paddr[7:2];
  assign wr     = psel && penable && pwrite;
  assign pready = 1'b1;

  // ---- clear: halt, wait until the memory port is idle, reset the others for 4 cycles ----
  logic       clearing, rst_go;
  logic [1:0] rst_cnt;
  assign rst_go = clearing && (quiet || rst_cnt != '0);
  always_ff @(posedge clk)
    if (!rst_n) begin
      clearing   <= 1'b0;
      halt       <= 1'b0;
      rst_cnt    <= '0;
      core_rst_n <= 1'b0;
    end else begin
      if (wr && a == CTRL && pwdata[3])     {clearing, halt} <= 2'b11;
      else if (rst_go && rst_cnt == 2'd3)   {clearing, halt} <= 2'b00;
      if (rst_go) rst_cnt <= rst_cnt + 2'd1;
      core_rst_n <= !rst_go;
    end

  // ---- registers ----
  logic irq_on;
  always_ff @(posedge clk) begin
    if (!rst_n) begin
      {run, resident, irq_on, stop_en} <= '0;
      {resume, job_push, dump_start}   <= '0;
      img_buf_addr  <= 12'd2048;            // ResNet-8
      img_buf_words <= 13'd384;
      res_buf_addr  <= 12'd3056;
      res_buf_words <= 13'd10;
    end else begin
      resume     <= wr && a == STOP && pwdata[8];
      job_push   <= wr && a == RES_ADDR && !clearing;
      dump_start <= wr && a == DUMP_DST && !clearing;
      if (wr && a == CTRL)    {irq_on, resident, run} <= {pwdata[2:1], pwdata[0] && !pwdata[3]};
      if (wr && a == STOP)    stop_en <= pwdata[7];
      if (wr && a == IMG_BUF) {img_buf_words, img_buf_addr} <= {pwdata[28:16], pwdata[11:0]};
      if (wr && a == RES_BUF) {res_buf_words, res_buf_addr} <= {pwdata[28:16], pwdata[11:0]};
    end
    if (wr && a == STOP)     stop_layer <= pwdata[6:0];
    if (wr && a == WGT_ADDR) wgt_addr   <= {pwdata[31:7], 7'd0};
    if (wr && a == IMG_ADDR) job_img    <= {pwdata[31:3], 3'd0};
    if (wr && a == RES_ADDR) job_res    <= {pwdata[31:3], 3'd0};
    if (wr && a == DUMP_SRC) {dump_words, dump_sel, dump_addr} <= {pwdata[28:16], pwdata[14:0]};
    if (wr && a == DUMP_DST) dump_dst   <= {pwdata[31:3], 3'd0};
  end

  // ---- events ----
  logic [3:0]  cause, cause_n, event_n;
  logic        was_stopped, was_err, dumping;
  logic [15:0] done;
  logic [31:0] count, cycles;
  assign event_n = {dump_done, (err_head || err_mem) && !was_err, stopped && !was_stopped, img_done};
  // an event in the cycle in which its bit is cleared is kept
  assign cause_n = (cause & ~(wr && a == IRQ ? pwdata[3:0] : 4'd0)) | event_n;
  always_ff @(posedge clk)
    if (!rst_n || rst_go) begin
      cause       <= '0;
      was_stopped <= 1'b0;
      was_err     <= 1'b0;
      dumping     <= 1'b0;
      done        <= '0;
      count       <= '0;
      cycles      <= '0;
      irq         <= 1'b0;
    end else begin
      cause       <= cause_n;
      irq         <= irq_on && cause_n != '0;           // goes off together with the last cause
      was_stopped <= stopped;
      was_err     <= err_head || err_mem;
      if (wr && a == DUMP_DST) dumping <= 1'b1;
      else if (dump_done)      dumping <= 1'b0;
      if (img_done) begin
        done   <= done + 16'd1;
        cycles <= count + 32'd1;
      end
      count <= img_done || job_room == 2'd2 ? '0 : count + 32'd1;
    end

  // ---- read: the data is a register, loaded in the first cycle of the transfer ----
  logic [1:0]  room;                        // an image that is just being queued counts already
  logic [31:0] rd;
  assign room = job_room - {1'b0, job_push && job_room != '0};
  always_comb
    unique case (a)
      CTRL:     rd = {28'd0, clearing, irq_on, resident, run};
      STATUS:   rd = {done, 10'd0, room, err_mem, err_head, stopped, busy || clearing || dumping || room != 2'd2};
      WGT_ADDR: rd = wgt_addr;
      IMG_ADDR: rd = job_img;
      RES_ADDR: rd = job_res;
      STOP:     rd = {24'd0, stop_en, stop_layer};
      CYCLES:   rd = cycles;
      IRQ:      rd = {28'd0, cause};
      DUMP_SRC: rd = {3'd0, dump_words, 1'b0, dump_sel, dump_addr};
      DUMP_DST: rd = dump_dst;
      IMG_BUF:  rd = {3'd0, img_buf_words, 4'd0, img_buf_addr};
      RES_BUF:  rd = {3'd0, res_buf_words, 4'd0, res_buf_addr};
      default:  rd = '0;
    endcase
  always_ff @(posedge clk) if (psel && !penable && !pwrite) prdata <= rd;

  wire unused_ok = &{1'b0, paddr[1:0]};

endmodule
