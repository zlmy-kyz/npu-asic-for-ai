// npu_top.sv (npu_v0 spec v0.7) : the whole NPU. One clock. Outside there are only the
// APB3 port of the registers, an interrupt, and the port to the external memory.
//   memory <-> DMA <-> buffer -> array -> post-processing -> buffer
//                        ^ controller: addresses and order
// rst_n is registered here before it is spread; hold it for at least 4 cycles, also at
// what is connected to the memory port.
module npu_top #(
  parameter int WB = 2                      // weight banks, 2 .. 10; 10: all weights of ResNet-8 on chip
)(
  input  logic        clk,
  input  logic        rst_n,                // synchronous, active low
  // registers, see npu_regs.sv
  input  logic        psel,
  input  logic        penable,
  input  logic        pwrite,
  input  logic [7:0]  paddr,
  input  logic [31:0] pwdata,
  output logic [31:0] prdata,
  output logic        pready,
  output logic        irq,
  // external memory, see the spec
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
  logic rst_q, core_rst_n;
  always_ff @(posedge clk) rst_q <= rst_n;

  // ---- registers <-> controller, DMA ----
  logic        run, resident, stop_en, resume, stopped, halt, quiet, busy;
  logic [6:0]  stop_layer;
  logic [31:0] wgt_addr, job_img, job_res, dump_dst;
  logic        job_push, img_done, dump_start, dump_sel, dump_done, err_head, err_mem;
  logic [1:0]  job_room;
  logic [11:0] img_buf_addr, res_buf_addr;
  logic [12:0] img_buf_words, res_buf_words, dump_words;
  logic [13:0] dump_addr;
  npu_regs u_regs (
    .clk, .rst_n(rst_q), .psel, .penable, .pwrite, .paddr, .pwdata, .prdata, .pready, .irq,
    .core_rst_n, .halt, .quiet, .run, .resident, .stop_en, .stop_layer, .resume, .stopped,
    .wgt_addr, .job_push, .job_img, .job_res, .job_room, .img_done,
    .img_buf_addr, .img_buf_words, .res_buf_addr, .res_buf_words,
    .dump_start, .dump_sel, .dump_addr, .dump_words, .dump_dst, .dump_done, .err_head, .err_mem, .busy
  );

  // ---- DMA ----
  logic        wt_loaded, wt_all, img_loaded, wt_free, img_free, net_done;
  logic        h_valid, h_ready, h_we, h_sel, h_rvalid;
  logic [13:0] h_addr;
  logic [63:0] h_wdata, h_rdata;
  npu_dma #(.WB(WB)) u_dma (
    .clk, .rst_n(core_rst_n), .run, .resident, .wgt_addr, .job_push, .job_img, .job_res, .job_room, .img_done,
    .img_buf_addr, .img_buf_words, .res_buf_addr, .res_buf_words,
    .dump_start, .dump_sel, .dump_addr, .dump_words, .dump_dst, .dump_done, .err_head, .err_mem, .busy, .halt, .quiet,
    .wt_loaded, .wt_all, .img_loaded, .wt_free, .img_free, .net_done,
    .h_valid, .h_ready, .h_we, .h_sel, .h_addr, .h_wdata, .h_rvalid, .h_rdata,
    .m_req_valid, .m_req_ready, .m_req_we, .m_req_addr, .m_req_len, .m_rvalid, .m_rready, .m_rdata, .m_rerr,
    .m_wvalid, .m_wready, .m_wdata, .m_wdone, .m_werr
  );

  // ---- controller ----
  logic                  ar_valid, ar_pad, it_valid, it_par, it_first, it_last, pr_valid, par_valid, par_we, sr_req, pw_valid;
  logic [11:0]           ar_addr, pr_addr, pw_addr;
  logic [7:0]            pad_val;
  logic [9+$clog2(WB):0] it_addr;
  logic [2:0]            it_al;
  logic [63:0]           in_a;
  logic                  cfg_pool, cfg_add, cfg_old_big;
  logic [11:0]           cfg_ch_step;
  logic [7:0]            cfg_zp_out, cfg_lo, cfg_hi, cfg_zp_old, cfg_zp_sum, cfg_sum_lo, cfg_sum_hi;
  logic [30:0]           cfg_m_in, cfg_m_sum;
  logic [4:0]            cfg_s_in, cfg_s_sum;
  npu_ctrl #(.WB(WB)) u_ctrl (
    .clk, .rst_n(core_rst_n), .run, .resident, .stop_en, .stop_layer, .resume, .stopped,
    .wt_loaded, .wt_all, .img_loaded, .wt_free, .img_free, .net_done,
    .ar_valid, .ar_pad, .ar_addr, .pad_val, .it_valid, .it_par, .it_addr, .it_al, .it_first, .it_last,
    .pr_valid, .pr_addr, .pw_addr, .par_valid, .in_a, .par_we, .sr_req, .pw_valid,
    .cfg_pool, .cfg_add, .cfg_old_big, .cfg_ch_step, .cfg_zp_out, .cfg_lo, .cfg_hi, .cfg_zp_old, .cfg_zp_sum,
    .cfg_sum_lo, .cfg_sum_hi, .cfg_m_in, .cfg_m_sum, .cfg_s_in, .cfg_s_sum
  );

  // ---- buffer ----
  logic        in_valid, in_first, in_last, pr_rvalid;
  logic [63:0] in_b, pr_rdata, pw_data;
  npu_buf #(.WB(WB)) u_buf (
    .clk, .rst_n(core_rst_n), .h_valid, .h_ready, .h_we, .h_sel, .h_addr, .h_wdata, .h_rvalid, .h_rdata,
    .ar_valid, .ar_pad, .ar_addr, .pad_val, .it_valid, .it_par, .it_addr, .it_al, .it_first, .it_last,
    .in_a, .in_b, .in_valid, .in_first, .in_last, .par_valid,
    .pr_valid, .pr_addr, .pr_rvalid, .pr_rdata, .pw_valid, .pw_addr, .pw_data
  );

  // ---- array ----
  logic         out_valid;
  logic [2:0]   out_row;
  logic [255:0] out_c;
  pe_array #(.N(8)) u_array (
    .clk, .rst_n(core_rst_n), .in_a, .in_b, .in_valid, .in_first, .in_last, .out_valid, .out_row, .out_c
  );

  // ---- post-processing ----
  npu_pp u_pp (
    .clk, .rst_n(core_rst_n), .out_valid, .out_row, .out_c, .par_we, .in_a,
    .cfg_pool, .cfg_add, .cfg_old_big, .cfg_ch_step, .cfg_zp_out, .cfg_lo, .cfg_hi, .cfg_zp_old, .cfg_zp_sum,
    .cfg_sum_lo, .cfg_sum_hi, .cfg_m_in, .cfg_m_sum, .cfg_s_in, .cfg_s_sum,
    .sr_req, .pr_rvalid, .pr_rdata, .pw_valid, .pw_data
  );

endmodule
