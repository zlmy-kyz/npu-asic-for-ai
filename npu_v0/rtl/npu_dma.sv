// npu_dma.sv (npu_v0 spec v0.7) : moves words between the external memory and the
// buffer. One job at a time, in this order of importance:
//   RES   result of the last layer  -> memory     after net_done
//   IMG   image                     -> buffer     when one is queued and its place is free
//   WGT   next weight slice         -> buffer     when a weight bank is empty
//   DUMP  any part of the buffer    -> memory     for debugging
// A job is a chain of bursts of at most 16 words that never cross 128 bytes; only one
// burst is under way at a time.
//
//   IDLE -> PREP -> REQ -> RECV (memory to buffer) --------> PREP .. FLUSH -> IDLE
//                       \> SEND (buffer to memory) -> LAND -> PREP .. FLUSH -> IDLE
//
// A burst never reaches into the next slice: with no empty bank its words could not be
// stored, the memory port would be blocked and the controller could wait for an image
// for ever. The length of a slice is in its header, so the first burst asks for no
// more than the shortest slice has.
// After an error the burst is received to its end, then nothing is started any more.
module npu_dma #(
  parameter int WB = 2                      // weight banks of the buffer, 2 .. 10
)(
  input  logic        clk,
  input  logic        rst_n,                // synchronous, active low
  // registers
  input  logic        run,                  // weights are loaded from the first 1 on
  input  logic        resident,             // all slices stay in the buffer
  input  logic [31:0] wgt_addr,             // multiple of 128
  input  logic        job_push,             // queue an image; ignored without room
  input  logic [31:0] job_img,              // byte addresses, multiples of 8
  input  logic [31:0] job_res,
  output logic [1:0]  job_room,
  output logic        img_done,             // a result is in the memory
  input  logic [11:0] img_buf_addr,         // place of the image and of the result in the buffer
  input  logic [12:0] img_buf_words,
  input  logic [11:0] res_buf_addr,
  input  logic [12:0] res_buf_words,
  input  logic        dump_start,
  input  logic        dump_sel,             // 0 activations, 1 weights
  input  logic [13:0] dump_addr,
  input  logic [12:0] dump_words,
  input  logic [31:0] dump_dst,
  output logic        dump_done,
  output logic        err_head,             // wrong header in front of a slice
  output logic        err_mem,
  output logic        busy,
  input  logic        halt,                 // start no other burst
  output logic        quiet,                // halted, no burst under way
  // messages from and to the controller, pulses except wt_all
  output logic        wt_loaded,
  output logic        wt_all,
  output logic        img_loaded,
  input  logic        wt_free,
  input  logic        img_free,
  input  logic        net_done,
  // DMA port of the buffer
  output logic        h_valid,
  input  logic        h_ready,
  output logic        h_we,
  output logic        h_sel,
  output logic [13:0] h_addr,
  output logic [63:0] h_wdata,
  input  logic        h_rvalid,
  input  logic [63:0] h_rdata,
  // external memory
  output logic        m_req_valid,
  input  logic        m_req_ready,
  output logic        m_req_we,
  output logic [31:0] m_req_addr,
  output logic [4:0]  m_req_len,
  input  logic        m_rvalid,
  output logic        m_rready,
  input  logic [63:0] m_rdata,
  input  logic        m_rerr,
  output logic        m_wvalid,
  input  logic        m_wready,
  output logic [63:0] m_wdata,
  input  logic        m_wdone,
  input  logic        m_werr
);
  localparam logic [12:0] SHORTEST = 13'd11;            // header, 1 weight word, 9 parameter words

  typedef enum logic [2:0] {IDLE, PREP, REQ, RECV, FLUSH, SEND, LAND} state_t;
  typedef enum logic [1:0] {RES, IMG, WGT, DUMP} job_t;
  state_t state;
  job_t   job, pick;
  logic   start, finish, out;               // out: to the memory
  assign out = !h_we;

  // ---- what is waiting ----
  logic [28:0] img_a [2], res_a [2];        // word addresses of the queued images
  logic        push_i, load_i, done_i;      // next entry to fill, to load, to finish
  logic [1:0]  to_load;                     // queued, not loaded
  logic        on, img_room, res_wait, dump_wait, push;
  logic [3:0]  empty;                       // weight banks
  logic        want_img, want_wgt;
  assign push     = job_push && job_room != '0;
  assign want_img = to_load != '0 && img_room;
  assign want_wgt = on && (resident ? !wt_all : empty != '0);
  assign pick     = res_wait ? RES : want_img ? IMG : want_wgt ? WGT : DUMP;
  assign start    = state == IDLE && !halt && !err_head && !err_mem && (res_wait || want_img || want_wgt || dump_wait);

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      {push_i, load_i, done_i} <= '0;
      job_room  <= 2'd2;
      to_load   <= '0;
      on        <= 1'b0;
      img_room  <= 1'b1;
      res_wait  <= 1'b0;
      dump_wait <= 1'b0;
      empty     <= 4'(WB);
    end else begin
      push_i   <= push_i ^ push;
      load_i   <= load_i ^ (start && pick == IMG);
      done_i   <= done_i ^ (finish && job == RES);
      job_room <= job_room - {1'b0, push} + {1'b0, finish && job == RES};
      to_load  <= to_load + {1'b0, push} - {1'b0, start && pick == IMG};
      if (run) on <= 1'b1;
      if (img_free)                      img_room <= 1'b1;
      else if (start && pick == IMG)     img_room <= 1'b0;
      if (net_done)                      res_wait <= 1'b1;
      else if (start && pick == RES)     res_wait <= 1'b0;
      if (dump_start)                    dump_wait <= 1'b1;
      else if (start && pick == DUMP)    dump_wait <= 1'b0;
      if (!resident) empty <= empty + {3'd0, wt_free} - {3'd0, start && pick == WGT};
    end
    if (push) begin
      img_a[push_i] <= job_img[31:3];
      res_a[push_i] <= job_res[31:3];
    end
  end

  // ---- job and bursts ----
  logic [28:0] ext;                         // next word in the memory
  logic [12:0] rem;                         // words not requested yet
  logic [4:0]  beats, to_read;              // left in this burst: on the memory port, on the buffer port
  logic        head, final_slice, bad;      // next word is a header; slice is the last one; error in this burst
  logic [28:0] w_ext;                       // next slice in the memory
  logic [13:0] w_buf;                       //            in the buffer
  logic [4:0]  room16, len;
  logic        got, head_ok, sent, h_take, accept;
  assign room16  = 5'd16 - {1'b0, ext[3:0]};
  assign len     = rem < {8'd0, room16} ? rem[4:0] : room16;
  assign accept  = m_req_valid && m_req_ready;
  assign got     = m_rvalid && m_rready;
  assign sent    = m_wvalid && m_wready;
  assign h_take  = h_valid && h_ready;
  assign head_ok = m_rdata[63:56] == 8'hA5 && m_rdata[55:12] == '0 && m_rdata[10:0] >= 11'd10 && m_rdata[10:0] <= 11'd1024;

  // ---- two words between the ports ----
  logic [1:0]  cnt, cnt_n, flying;          // flying: read from the buffer, not yet in the memory
  logic [63:0] d0, d1, din;
  logic        put, take, raise;
  assign put   = out ? h_rvalid : got && !head && !bad && !m_rerr;
  assign take  = out ? sent : h_take;
  assign din   = out ? h_rdata : m_rdata;
  assign cnt_n = cnt + {1'b0, put} - {1'b0, take};
  assign raise = state == SEND && to_read != '0 && (!h_valid || h_ready) && (flying != 2'd2 || sent);
  assign h_wdata = d0;
  assign m_wdata = d0;

  assign finish = state == FLUSH && cnt == '0 && !h_valid && h_ready;      // the last write is in the SRAM

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      state       <= IDLE;
      m_req_valid <= 1'b0;
      m_rready    <= 1'b0;
      m_wvalid    <= 1'b0;
      h_valid     <= 1'b0;
      cnt         <= '0;
      flying      <= '0;
      to_read     <= '0;
      {err_head, err_mem} <= '0;
      {wt_loaded, wt_all, img_loaded, img_done, dump_done} <= '0;
      w_buf       <= '0;
      busy        <= 1'b0;
      quiet       <= 1'b0;
      h_we        <= 1'b1;
    end else begin
      unique case (state)
        IDLE:
          if (start) state <= PREP;
        PREP:
          if (rem == '0) state <= FLUSH;
          else if (!halt) begin
            m_req_valid <= 1'b1;
            state       <= REQ;
          end
        REQ:
          if (m_req_ready) begin
            m_req_valid <= 1'b0;
            state       <= out ? SEND : RECV;
          end
        RECV: begin
          if (got && head && !head_ok && !m_rerr) err_head <= 1'b1;
          if (got && m_rerr)           err_mem  <= 1'b1;
          if (got && beats == 5'd1)    state <= bad || m_rerr || (head && !head_ok) ? IDLE : PREP;
        end
        SEND:
          if (sent && beats == 5'd1) state <= LAND;
        LAND:
          if (m_wdone) begin
            state <= m_werr ? IDLE : PREP;
            if (m_werr) err_mem <= 1'b1;
          end
        default:                            // FLUSH
          if (finish) state <= IDLE;
      endcase

      cnt      <= cnt_n;
      flying   <= flying + {1'b0, raise} - {1'b0, sent};
      to_read  <= accept && out ? m_req_len : to_read - {4'd0, raise};
      h_valid  <= out ? raise || (h_valid && !h_ready) : cnt_n != '0;
      m_wvalid <= out && cnt_n != '0;
      m_rready <= cnt_n < 2'd2 && ((accept && !out) || (state == RECV && beats != {4'd0, got}));

      wt_loaded  <= finish && job == WGT && !resident;
      img_loaded <= finish && job == IMG;
      img_done   <= finish && job == RES;
      dump_done  <= finish && job == DUMP;
      if (finish && job == WGT) begin
        if (final_slice && resident) wt_all <= 1'b1;
        if (resident)                         w_buf <= h_addr;
        else if (w_buf[13:10] == 4'(WB - 1))  w_buf <= '0;
        else                                  w_buf <= {w_buf[13:10] + 4'd1, 10'd0};
      end
      if (start) h_we <= pick == IMG || pick == WGT;
      busy  <= start || (state != IDLE && !finish);
      quiet <= halt && (state == IDLE || state == PREP || state == FLUSH);
    end

    // ---- data and addresses ----
    if (take)                             d0 <= d1;
    if (put && cnt == {1'b0, take})       d0 <= din;
    if (put && cnt != {1'b0, take})       d1 <= din;
    if (start) begin
      job   <= pick;
      h_sel <= pick == WGT || (pick == DUMP && dump_sel);
      unique case (pick)
        RES:     {ext, rem, h_addr} <= {res_a[done_i], res_buf_words, 2'd0, res_buf_addr};
        IMG:     {ext, rem, h_addr} <= {img_a[load_i], img_buf_words, 2'd0, img_buf_addr};
        WGT:     {ext, rem, h_addr} <= {w_ext,         SHORTEST,      w_buf};
        default: {ext, rem, h_addr} <= {dump_dst[31:3], dump_words,   dump_addr};
      endcase
    end else begin
      if (accept) begin
        ext <= ext + {24'd0, m_req_len};
        rem <= rem - {8'd0, m_req_len};
      end else if (got && head)
        rem <= {2'd0, m_rdata[10:0]} + 13'd1 - {8'd0, m_req_len};  // the header was in this burst
      if (h_take) h_addr <= h_addr + 14'd1;
    end
    if (start)            head <= pick == WGT;
    else if (got)         head <= 1'b0;
    if (got && head)      final_slice <= m_rdata[11];
    if (accept)           bad <= 1'b0;
    else if (got && (m_rerr || (head && !head_ok))) bad <= 1'b1;
    if (accept)           beats <= m_req_len;
    else if (got || sent) beats <= beats - 5'd1;
    if (state == PREP) begin
      m_req_we   <= out;
      m_req_addr <= {ext, 3'd0};
      m_req_len  <= len;
    end
    if (!on)                        w_ext <= wgt_addr[31:3];
    else if (finish && job == WGT)  w_ext <= final_slice ? wgt_addr[31:3] : ext;
  end

  wire unused_ok = &{1'b0, wgt_addr[2:0], job_img[2:0], job_res[2:0], dump_dst[2:0]};

endmodule
