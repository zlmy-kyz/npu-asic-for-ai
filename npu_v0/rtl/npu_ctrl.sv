// npu_ctrl.sv (npu_v0 spec v0.11) : controller. Runs the layers of a network one after
// the other: reads the 4 setting words in front of the first weight slice of a layer,
// then requests activation words, items and parameter words from the buffer and
// addresses the results of the post-processing.
//
// Every output is a register: what is decided in cycle t-1 is on the port in cycle t.
// T0 = first setting word on the port, u = last item of a block on the port.
//   T0 .. T0+3   setting words            T0+8   first activation word, first parameter
//   u+22         earliest next last item; in a layer with shortcut u+32
//   u+33         earliest parameter of the next slice
//   e+2          T0 of the next layer, e = last result written
// An activation word waits while the item that comes with it
//   - belongs to a slice that is not loaded yet,
//   - is a last item and less than 22 (shortcut: 32) cycles behind the one before, or
//   - is a last item and the 9 parameter words of its slice are not all requested;
// in the first layer also until the image is there.
module npu_ctrl #(
  parameter int WB = 2                      // weight banks of the buffer, 2 .. 10
)(
  input  logic                  clk,
  input  logic                  rst_n,      // synchronous, active low
  // registers
  input  logic                  run,        // may start an image
  input  logic                  resident,   // all weights stay on chip
  input  logic                  stop_en,
  input  logic [6:0]            stop_layer, // stop after this layer, the first one is 1
  input  logic                  resume,     // pulse
  output logic                  stopped,
  // messages from and to the DMA, pulses except wt_all
  input  logic                  wt_loaded,  // one more weight slice is in the buffer
  input  logic                  wt_all,     // resident: all of them are
  input  logic                  img_loaded,
  output logic                  wt_free,    // a slice is used up
  output logic                  img_free,   // the next image may be loaded
  output logic                  net_done,   // the result of the last layer is written
  // to the buffer, see its spec
  output logic                  ar_valid,
  output logic                  ar_pad,
  output logic [11:0]           ar_addr,
  output logic [7:0]            pad_val,
  output logic                  it_valid,
  output logic                  it_par,
  output logic [9+$clog2(WB):0] it_addr,
  output logic [2:0]            it_al,
  output logic                  it_first,
  output logic                  it_last,
  output logic                  pr_valid,
  output logic [11:0]           pr_addr,
  output logic [11:0]           pw_addr,
  // setting words come back from the buffer
  input  logic                  par_valid,
  input  logic [63:0]           in_a,
  // post-processing
  output logic                  par_we,     // in_a is a parameter word, not a setting
  input  logic                  sr_req,     // wants the next old word
  input  logic                  pw_valid,   // writes the word at pw_addr
  output logic                  cfg_pool,
  output logic                  cfg_add,
  output logic                  cfg_old_big,
  output logic [11:0]           cfg_ch_step,
  output logic [7:0]            cfg_zp_out,
  output logic [7:0]            cfg_lo,
  output logic [7:0]            cfg_hi,
  output logic [7:0]            cfg_zp_old,
  output logic [7:0]            cfg_zp_sum,
  output logic [7:0]            cfg_sum_lo,
  output logic [7:0]            cfg_sum_hi,
  output logic [30:0]           cfg_m_in,
  output logic [30:0]           cfg_m_sum,
  output logic [4:0]            cfg_s_in,
  output logic [4:0]            cfg_s_sum
);
  localparam int WBW = $clog2(WB);
  localparam int WAW = 10 + WBW;            // word address in the weight banks

  // ---- settings ----
  logic [2:0]  kind;
  logic        c_img_free, c_net_last;
  logic [7:0]  h;
  logic [5:0]  wd;
  logic [9:0]  cin, k;
  logic [6:0]  slices;
  logic [11:0] out_step, rbase, wbase;
  layer_cfg u_cfg (
    .clk, .rst_n, .we(par_valid && !par_we), .d(in_a),
    .kind, .add(cfg_add), .old_big(cfg_old_big), .img_free(c_img_free), .last(c_net_last),
    .h, .wd, .cin, .k, .slices, .s_in(cfg_s_in), .s_sum(cfg_s_sum),
    .ch_step(cfg_ch_step), .out_step, .rbase, .wbase, .pad(pad_val),
    .zp_out(cfg_zp_out), .lo(cfg_lo), .hi(cfg_hi), .zp_old(cfg_zp_old), .zp_sum(cfg_zp_sum),
    .sum_lo(cfg_sum_lo), .sum_hi(cfg_sum_hi), .m_in(cfg_m_in), .m_sum(cfg_m_sum)
  );
  assign cfg_pool = kind[2];

  // ---- sequence of a layer: 0 waits, then T0 is at step 1, the work starts in step 8 ----
  logic [3:0] step;
  logic       working, load, layer_end;
  logic       first_layer, img_here;
  logic [6:0] layer;                        // number of the layer, from 1
  logic [3:0] have;                         // loaded slices whose last item was not requested
  logic       have_dec, slice_ok, start;
  assign slice_ok = resident ? wt_all : have != '0;
  assign start    = step == 4'd0 && !stopped && slice_ok && (run || !first_layer);
  assign load     = step == 4'd7;           // all settings but the last word are there
  assign working  = step == 4'd8;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      step        <= '0;
      stopped     <= 1'b0;
      first_layer <= 1'b1;
      layer       <= 7'd1;
      img_here    <= 1'b0;
      have        <= '0;
      img_free    <= 1'b0;
      net_done    <= 1'b0;
    end else begin
      if (step == 4'd0)   step <= {3'd0, start};
      else if (!working)  step <= step + 4'd1;
      else if (layer_end) step <= '0;
      if (layer_end) begin
        first_layer <= c_net_last;
        layer       <= c_net_last ? 7'd1 : layer + 7'd1;
      end
      if (layer_end)   stopped <= stop_en && layer == stop_layer;
      else if (resume) stopped <= 1'b0;
      if (img_loaded)                    img_here <= 1'b1;
      else if (layer_end && first_layer) img_here <= 1'b0;
      have     <= have + {3'd0, wt_loaded} - {3'd0, have_dec};
      img_free <= step == 4'd5 && c_img_free;
      net_done <= layer_end && c_net_last;
    end
  end

  // ---- activation words, with the item that follows one cycle later (p_) ----
  logic       g_valid, g_pad, c_valid, c_last, c_end, c_fin;
  logic [2:0] c_al, p_al;
  logic       p_valid, p_last, p_end, p_fin;
  logic       ar_go, gap_ok, par_ok;
  logic [11:0] g_addr;
  ar_gen u_gen (
    .clk, .rst_n, .load(load && !cfg_pool), .go(ar_go), .kind(kind[1:0]), .h, .wd, .cin, .slices,
    .ch_step(cfg_ch_step), .rbase, .valid(g_valid), .pad(g_pad), .addr(g_addr),
    .c_valid, .c_al, .c_last, .c_end, .c_fin
  );
  assign ar_go = working && g_valid && (img_here || !first_layer) &&
                 (!c_valid || (slice_ok && (!c_last || (gap_ok && par_ok))));

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      ar_valid <= 1'b0;
      p_valid  <= 1'b0;
    end else begin
      ar_valid <= ar_go;
      p_valid  <= ar_go && c_valid;
    end
    ar_pad  <= g_pad;
    ar_addr <= g_addr;
    {p_al, p_last, p_end, p_fin} <= {c_al, c_last, c_end, c_fin};
  end

  // ---- cycles since the last item of a block: 32 in cycle u, 0 from u+32 on ----
  logic [5:0] since;
  always_ff @(posedge clk)
    if (!rst_n)                 since <= '0;
    else if (p_valid && p_last) since <= 6'd32;
    else if (since != '0)       since <= since - 6'd1;
  // the word goes out in the next cycle, its item one later: 22 or 32 cycles after u
  assign gap_ok = since <= (cfg_add ? 6'd2 : 6'd12) && !(p_valid && p_last);

  // ---- weight port: setting words, items, parameter words ----
  logic [WAW-1:0] w0, wa, pa, w_next;       // item 0 of the slice; next item; next parameter
  logic [WBW-1:0] bank_next;
  logic [3:0]     par_i;
  logic           par_need, par_go, par_end, par_load, rd_set, pool_end, fresh, it_end;
  logic [3:1]     par_d;                    // parameter word on its way through the buffer
  assign rd_set   = start || step == 4'd1 || step == 4'd2 || step == 4'd3;
  assign par_go   = working && par_need && !p_valid && since == '0 && slice_ok;
  assign par_end  = par_go && par_i == 4'd8;
  assign par_ok   = !par_need || par_end;
  assign pool_end = par_end && cfg_pool;
  assign have_dec = (ar_go && c_valid && c_end) || pool_end;
  assign bank_next = w0[10 +: WBW] == WBW'(WB - 1) ? '0 : w0[10 +: WBW] + WBW'(1);
  // where the next slice starts; resident: right behind the parameters of this one
  always_comb
    if (!resident)                               w_next = {bank_next, 10'd0};
    else if (c_net_last && (cfg_pool || p_fin))  w_next = '0;
    else                                         w_next = pa;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      it_valid <= 1'b0;
      it_end   <= 1'b0;
      wt_free  <= 1'b0;
      par_need <= 1'b0;
      par_i    <= '0;
      par_load <= 1'b0;
      par_d    <= '0;
      par_we   <= 1'b0;
      fresh    <= 1'b1;
      w0       <= '0;
      wa       <= '0;
    end else begin
      it_valid <= p_valid || par_go || rd_set;
      it_end   <= (p_valid && p_end) || pool_end;
      wt_free  <= it_end;
      {par_we, par_d} <= {par_d, par_go};
      if (p_valid) fresh <= p_last;
      // parameters: of the first slice from the start on, then after the end of a slice
      if (load)                  par_need <= 1'b1;
      else if (p_valid && p_end) par_need <= !p_fin;
      else if (par_end)          par_need <= 1'b0;
      if (par_go) par_i <= par_end ? '0 : par_i + 4'd1;
      par_load <= step == 4'd6 || (p_valid && p_end);
      // addresses
      if (p_valid)                    wa <= p_end ? w_next : p_last ? w0 : wa + WAW'(1);
      else if (rd_set)                wa <= wa + WAW'(1);
      else if (layer_end && cfg_pool) wa <= w_next;
      if (p_valid && p_end)           w0 <= w_next;
      else if (step == 4'd4)          w0 <= wa;             // behind the setting words
    end
    if (par_load)    pa <= w0 + WAW'(k);
    else if (par_go) pa <= pa + WAW'(1);
    it_par   <= !p_valid;
    it_addr  <= par_go ? pa : wa;
    it_al    <= p_al;
    it_first <= fresh;
    it_last  <= p_last;
  end

  // ---- post-processing: old words or the map to average, and the results ----
  logic        pool_rd, pr_last, pw_last;
  // from the settings only; out_step is there one cycle before load, os7 just in time
  logic [11:0] os7, n_pr, n_pw, w_start;    // 7 * out_step; blocks of a slice - 1, to read and to write
  logic [9:0]  g_last;
  always_ff @(posedge clk) begin
    os7    <= {out_step[8:0], 3'd0} - out_step;
    n_pr   <= (cfg_pool ? cfg_ch_step : out_step) - 12'd1;
    n_pw   <= out_step - 12'd1;
    g_last <= (cfg_pool ? cin : {3'd0, slices}) - 10'd1;
  end
  assign w_start   = cfg_pool ? wbase : wbase + os7;
  assign layer_end = working && pw_valid && pw_last;
  out_walk u_pr (
    .clk, .load, .start(cfg_pool ? rbase : w_start), .step(pr_valid), .plus1(cfg_pool), .os(out_step), .os7,
    .n_last(n_pr), .g_last, .addr(pr_addr), .last(pr_last)
  );
  out_walk u_pw (
    .clk, .load, .start(w_start), .step(pw_valid), .plus1(cfg_pool), .os(out_step), .os7,
    .n_last(n_pw), .g_last, .addr(pw_addr), .last(pw_last)
  );
  always_ff @(posedge clk)
    if (!rst_n) begin
      pool_rd  <= 1'b0;
      pr_valid <= 1'b0;
    end else begin
      if (load)                     pool_rd <= cfg_pool;
      else if (pr_valid && pr_last) pool_rd <= 1'b0;
      pr_valid <= sr_req || (pool_rd && !(pr_valid && pr_last));
    end

endmodule
