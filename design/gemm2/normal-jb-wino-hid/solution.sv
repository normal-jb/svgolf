module gemm2 #(parameter int LGE = 2, parameter int LGR = 0, parameter int LAT = 3) (
  input  logic                   clk, rst,
  input  logic                   job_valid,
  input  gemm2_pkg::job_t        job,
  output logic                   job_ready,
  output logic                   job_done,
  output logic                   rq_valid,
  output gemm2_pkg::rq_t         rq,
  input  logic                   rq_ready,
  input  logic                   rd_valid,
  input  logic [16*(1<<LGE)-1:0] rd_data,
  output logic                   rd_ready,
  output logic                   wd_valid,
  output logic [16*(1<<LGE)-1:0] wd_data,
  input  logic                   wd_ready
);
  localparam int E       = 1 << LGE;
  localparam int LGE_C   = LGE - 1;
  localparam int CARR    = 1 << LGE_C;
  localparam int CW      = 16 * CARR;
  localparam int H       = CARR / 2;
  localparam int RARR    = E / 4;
  localparam int DWW     = 34 * H;
  localparam int SW      = 32 + LGE;
  localparam int VW      = LGE + 4;
  localparam int NS_R    = (RARR > 8) ? (RARR / 8) : 1;
  localparam int NS_C    = (H > 8) ? (H / 8) : 1;
  localparam int LDW     = ((RARR + 3) / 4) * 4;
  localparam int WCORR_L = LGE_C + 10;
  localparam int T_MEET  = (H + 7 > LGE_C + 13) ? (H + 7) : (LGE_C + 13);
  localparam int S_PAD   = T_MEET - (H + 7);
  localparam int CX_PAD  = T_MEET - (LGE_C + 13);
  localparam int DL      = T_MEET + 8;
  localparam int DRAIN   = DL + RARR + 6;
  localparam int SCALE_L = 31;
  localparam int TPIPE   = SCALE_L + 3;
  localparam int G_RST   = NS_R + 2;
  localparam int SH_PIPE = 9 + NS_R + WCORR_L;
  localparam int WAVE_C  = H + RARR + 6;

  // ---- Pure 6-FF outer sequencer FSM (<= 235 ps!)
  logic st_idle, st_pro_x, st_pro_w, st_rfl, st_wreq, st_wtx;
  logic st_tile, st_run, st_wait_pf, st_drain, st_ro;

  // ---- Child outputs
  logic                  pad_go;
  logic                  mf_idle, mf_req_x, mf_rx_x, mf_req_w, mf_rx_w, mf_wreq, mf_wtx;
  logic                  pf_x, pf_w, pf_done, pro_x_done, adv_q, adv_ch, wgo, wone;
  logic                  newtile, ro_go, ro_h, ctx_pre, ctx_mid, ctx_end;
  logic                  c_is1, c_last, c_part, c_ns, c_hm, c_hid, hend, hpack, hbusy;
  localparam int NGH = (E / 16 > 0) ? E / 16 : 1;   // the hidden read-out's 4-row groups (E >= 16)
  logic [4*NGH-1:0]      h_w;
  logic [9*NGH-1:0]      h_addr;
  logic [8:0]            oq_sp_w;
  logic                  hpk1;
  logic [8:0]            c_m2;
  logic                  s_rdy, rfl_rdy, rfl_rdy3, wave_nz;
  logic [2:0]            lgq;
  logic                  lgq_z;
  logic [4:0]            n_eb_m1;
  logic [3:0]            n_mb_m1;
  logic                  mb_last, k_cur_z, k_last, k_has_p2, sub_last, k_sub, xcur, wcur, half_ro;
  logic [2:0]            sub_cur;
  logic [31:0]           a_x_row, a_w_row, a_wrow;
  logic [5:0]            a_nx_skip;
  logic [9:0]            a_nx_rows, a_nx_tot;
  logic [8:0]            a_cnt, a_cnt_m2;
  logic                  a_cnt_is1, a_cnt_is2, a_cnt_odd, a_rem_eq_cnt, a_busy;
  logic                  sh_full, sl_v2, sl_b0_2, wb_rd, wb_rd_b, wb_rd_h;
  logic [7:0]            wb_rd_a;
  logic                  rb_wr, rb_rd, oq_cap, oq_occ_has_row, oq_occ_nz, oq_qn_nz, oq_sleft_done;
  logic [8:0]            rb_addr;
  logic [9:0]            oq_wcount;
  logic [2:0]            oq_qn;
  logic                  rx_rem_eq1, xb_wr, xb_wr_b, wb_wr, wb_wr_b;
  logic [7:0]            xb_wr_a, wb_wr_a;
  logic [8:0]            rv;
  logic                  rv_carry;
  logic [1:0]            rq_sub;
  logic                  go_ok, rv_last, dcnt_z, rq_sub3, swap;
  logic                  xb_rd, xb_rd_b, xb_rd_h, xb_rd_d1, xb_first_d1;
  logic [7:0]            xb_rd_a;
  logic [VW-1:0]         xb_v_d1, r_v;
  logic                  r_rd;
  logic [1:0]            r_q_in;
  logic [CW-1:0]         xb_q, wb_q;
  logic                  ro_out_v, ro_empty;
  logic [1:0]            ro_out_q;
  logic [16*RARR-1:0]    ya;
  logic [15:0]           mul, zp, lo, hi;
  logic [5:0]            shift;
  logic [G_RST-1:0]      rst_t;
  logic [NS_R-1:0]       r_rd_t;
  logic [NS_R*VW-1:0]    r_v_t;
  logic [NS_C-1:0]       swap_t;
  logic [2*(NS_C+1)-1:0] rd_ctrl_t;
  logic [CW-1:0]         wbeat0;
  logic [DWW-1:0]        dwbeat_cs;
  logic [LDW-1:0]        ld0;
  logic [H-1:0]          sk_swap;
  logic [18*H-1:0]       sk_xlo;
  logic [14*H-1:0]       sk_xhi;
  logic [SW-1:0]         sk_cx, cw_d0;
  logic                  actl_rd, actl_first;
  logic [VW-1:0]         actl_v;

  // ---- Instances
  gemm_jobreg u_jobreg (
    .clk(clk), .job_valid(job_valid), .job_ready(job_ready), .job(job),
    .mul(mul), .shift(shift), .zp(zp), .lo(lo), .hi(hi));

  gemm2_cfsm u_cfsm (
    .clk(clk), .rst(rst), .st_pro_w(st_pro_w), .st_wtx(st_wtx),
    .mf_idle(mf_idle), .mf_wreq(mf_wreq), .mf_wtx(mf_wtx), .pf_done(pf_done), .a_busy(a_busy),
    .sh_full(sh_full), .go_ok(go_ok), .c_is1(1'b0),
    .rv_last(rv_last), .dcnt_z(dcnt_z), .rq_sub3(rq_sub3),
    .sub_last(sub_last), .k_sub(k_sub), .k_last(k_last),
    .half_ro(half_ro), .lgq_z(lgq_z), .c_part(c_part), .c_last(c_last), .c_hm(c_hm),
    .oq_occ_has_row(oq_occ_has_row), .ctx_pre(ctx_pre), .ctx_mid(ctx_mid),
    .r_rd(r_rd), .ro_empty(ro_empty), .rb_wr(rb_wr), .wave_nz(wave_nz),
    .st_tile(st_tile), .st_run(st_run), .st_wait_pf(st_wait_pf),
    .st_drain(st_drain), .st_ro(st_ro), .newtile(newtile), .ro_go(ro_go), .ro_h(ro_h), .hend(hend));

  gemm2_wrdy u_wrdy (
    .clk(clk), .rst(rst), .st_tile(st_tile), .st_run(st_run), .st_wait_pf(st_wait_pf), .st_rfl(st_rfl),
    .r_rd(r_rd), .ro_empty(ro_empty), .rb_wr(rb_wr), .pf_x(pf_x), .pf_w(pf_w), .hbusy(hbusy),
    .s_rdy(s_rdy), .rfl_rdy(rfl_rdy), .rfl_rdy3(rfl_rdy3));

  gemm2_ccopy #(.LGE(LGE), .LGR(LGR)) u_cc (
    .clk(clk), .rst(rst), .st_pro_w(st_pro_w), .st_wait_pf(st_wait_pf), .newtile(newtile),
    .mf_idle(mf_idle), .pf_done(pf_done),
    .a_cnt_is1(a_cnt_is1), .lgq_z(lgq_z),
    .a_rem_eq_cnt(a_rem_eq_cnt), .mb_last(mb_last), .a_cnt(a_cnt), .a_cnt_m2(a_cnt_m2),
    .c_is1(c_is1), .c_last(c_last), .c_part(c_part), .c_ns(c_ns), .c_hm(c_hm), .c_hid(c_hid), .c_m2(c_m2));

  gemm2_jctl u_jctl (
    .clk(clk), .rst(rst), .st_idle(st_idle), .st_wtx(st_wtx),
    .job_valid(job_valid), .mf_idle(mf_idle), .a_busy(a_busy),
    .ctx_end(ctx_end), .oq_occ_nz(oq_occ_nz),
    .job_ready(job_ready), .job_done(job_done), .pad_go(pad_go));

  gemm2_mfsm u_mfsm (
    .clk(clk), .rst(rst), .st_idle(st_idle), .st_pro_x(st_pro_x), .st_pro_w(st_pro_w),
    .st_tile(st_tile), .st_run(st_run), .st_wait_pf(st_wait_pf), .newtile(newtile), .st_rfl(st_rfl),
    .job_valid(job_valid), .job_ready(job_ready), .a_busy(a_busy),
    .rq_valid(rq_valid), .rq_ready(rq_ready),
    .rd_valid(rd_valid), .rd_ready(rd_ready), .rx_rem_eq1(rx_rem_eq1),
    .oq_sleft_done(oq_sleft_done), .s_rdy(s_rdy), .rfl_rdy(rfl_rdy), .rfl_rdy3(rfl_rdy3), .ctx_end(ctx_end),
    .oq_occ_has_row(oq_occ_has_row), .pad_go(pad_go), .c_ns(c_ns), .c_hid(c_hid), .k_cur_z(k_cur_z),
    .mb_last(mb_last), .a_rem_eq_cnt(a_rem_eq_cnt),
    .k_has_p2(k_has_p2), .n_eb_m1(n_eb_m1),
    .mf_idle(mf_idle), .mf_req_x(mf_req_x), .mf_rx_x(mf_rx_x),
    .mf_req_w(mf_req_w), .mf_rx_w(mf_rx_w), .mf_wreq(mf_wreq), .mf_wtx(mf_wtx),
    .pf_x(pf_x), .pf_w(pf_w), .pf_done(pf_done), .pro_x_done(pro_x_done),
    .adv_q(adv_q), .adv_ch(adv_ch), .wgo(wgo), .wone(wone));

  gemm2_jparam #(.LGE(LGE)) u_jp (
    .clk(clk), .st_idle(st_idle), .job_valid(job_valid), .job_ready(job_ready),
    .job_lgn(job.lgn), .lgq(lgq), .lgq_z(lgq_z), .n_eb_m1(n_eb_m1), .n_mb_m1(n_mb_m1));

  gemm2_loops u_lp (
    .clk(clk), .rst(rst), .st_idle(st_idle), .st_pro_x(st_pro_x), .st_pro_w(st_pro_w),
    .st_tile(st_tile), .st_run(st_run), .st_wait_pf(st_wait_pf), .newtile(newtile),
    .job_valid(job_valid), .job_ready(job_ready), .mf_idle(mf_idle), .pf_done(pf_done),
    .sh_full(sh_full), .go_ok(go_ok),
    .c_is1(1'b0), .rv_last(rv_last), .lgq_z(lgq_z),
    .adv_q(adv_q), .adv_ch(adv_ch), .ro_go(ro_go), .ro_h(ro_h),
    .n_eb_m1(n_eb_m1), .n_mb_m1(n_mb_m1),
    .mb_last(mb_last), .k_cur_z(k_cur_z), .k_last(k_last), .k_has_p2(k_has_p2),
    .sub_last(sub_last), .k_sub(k_sub), .xcur(xcur), .wcur(wcur),
    .half_ro(half_ro), .sub_cur(sub_cur));

  gemm2_rqreg #(.LGE(LGE), .LGR(LGR)) u_rqreg (
    .clk(clk), .rst(rst), .st_pro_x(st_pro_x), .mf_idle(mf_idle), .mf_wreq(mf_wreq),
    .pf_x(pf_x), .pf_w(pf_w), .pro_x_done(pro_x_done), .a_busy(a_busy),
    .oq_qn_nz(oq_qn_nz), .rq_ready(rq_ready),
    .a_x_row(a_x_row), .a_w_row(a_w_row), .a_wrow(a_wrow),
    .a_nx_rows(a_nx_rows), .oq_wcount(oq_wcount), .lgq_z(lgq_z),
    .rq_valid(rq_valid), .rq(rq));

  gemm2_addr #(.LGE(LGE), .LGR(LGR)) u_addr (
    .clk(clk), .rst(rst), .st_idle(st_idle),
    .mf_req_x(mf_req_x), .mf_req_w(mf_req_w), .mf_wreq(mf_wreq),
    .job_valid(job_valid), .job_ready(job_ready), .init_batch(job.batch),
    .rq_valid(rq_valid), .rq_ready(rq_ready),
    .lgq(lgq), .lgq_z(lgq_z), .wcount(oq_wcount),
    .adv_q(adv_q), .adv_ch(adv_ch),
    .x_row(a_x_row), .nx_skip(a_nx_skip), .nx_rows(a_nx_rows), .nx_tot(a_nx_tot),
    .w_row_next(a_w_row), .wrow(a_wrow),
    .cnt(a_cnt), .cnt_m2(a_cnt_m2), .cnt_is1(a_cnt_is1), .cnt_is2(a_cnt_is2),
    .cnt_odd(a_cnt_odd), .rem_eq_cnt(a_rem_eq_cnt), .addr_busy(a_busy));

  gemm2_rx #(.LGE(LGE)) u_rx (
    .clk(clk), .rst(rst), .st_pro_x(st_pro_x), .mf_idle(mf_idle),
    .mf_req_x(mf_req_x), .mf_rx_x(mf_rx_x), .mf_req_w(mf_req_w), .mf_rx_w(mf_rx_w),
    .pf_x(pf_x), .pf_w(pf_w), .pro_x_done(pro_x_done), .a_busy(a_busy),
    .rq_valid(rq_valid), .rq_ready(rq_ready), .rd_valid(rd_valid),
    .lgq_z(lgq_z), .xcur(xcur), .wcur(wcur),
    .a_nx_skip(a_nx_skip), .a_cnt(a_cnt), .a_nx_tot(a_nx_tot),
    .rd_ready(rd_ready), .rx_rem_eq1(rx_rem_eq1),
    .xb_wr(xb_wr), .xb_wr_b(xb_wr_b), .xb_wr_a(xb_wr_a),
    .wb_wr(wb_wr), .wb_wr_b(wb_wr_b), .wb_wr_a(wb_wr_a));

  gemm2_dcnt #(.DRAIN(DRAIN)) u_dc (
    .clk(clk), .rst(rst), .st_tile(st_tile), .st_run(st_run), .st_drain(st_drain),
    .sh_full(sh_full), .go_ok(go_ok), .dcnt_z(dcnt_z));

  gemm2_rv_sub u_rvs (
    .clk(clk), .rst(rst), .st_ro(st_ro), .ro_go(ro_go), .rq_sub(rq_sub), .rq_sub3(rq_sub3));

  gemm2_rv_lo u_rvlo (
    .clk(clk), .rst(rst), .st_tile(st_tile), .st_run(st_run), .st_ro(st_ro), .ro_go(ro_go),
    .sh_full(sh_full), .go_ok(go_ok),
    .rq_sub3(rq_sub3), .rv_last(rv_last), .rv_lo(rv[3:0]), .rv_carry(rv_carry));

  gemm2_rv_hi #(.LGE(LGE)) u_rvhi (
    .clk(clk), .rst(rst), .st_tile(st_tile), .st_run(st_run), .st_ro(st_ro), .ro_go(ro_go),
    .sh_full(sh_full), .go_ok(go_ok),
    .rq_sub3(rq_sub3), .rv_carry(rv_carry), .c_is1(c_is1),
    .rv_lo(rv[3:0]), .c_m2(c_m2), .rv_hi(rv[8:4]), .rv_last(rv_last));

  gemm2_rv_pipe #(.LGE(LGE)) u_rvp (
    .clk(clk), .rst(rst), .st_tile(st_tile), .st_run(st_run), .st_ro(st_ro),
    .sh_full(sh_full), .xcur(xcur), .k_sub(k_sub), .k_cur_z(k_cur_z),
    .half_ro(half_ro), .a_cnt_odd(1'b0), .sub_cur(sub_cur), .rv(rv), .rq_sub(rq_sub),
    .go_ok(go_ok), .swap(swap), .xb_rd(xb_rd), .xb_rd_b(xb_rd_b), .xb_rd_h(xb_rd_h),
    .xb_rd_a(xb_rd_a), .xb_rd_d1(xb_rd_d1), .xb_first_d1(xb_first_d1), .xb_v_d1(xb_v_d1),
    .r_rd(r_rd), .r_v(r_v), .r_q_in(r_q_in));

  gemm2_sload #(.LGE(LGE), .SH_PIPE(SH_PIPE), .WAVE_C(WAVE_C)) u_sload (
    .clk(clk), .rst(rst), .st_pro_w(st_pro_w), .st_tile(st_tile), .st_wait_pf(st_wait_pf),
    .mf_idle(mf_idle), .pf_done(pf_done),
    .go_ok(go_ok), .k_sub(k_sub), .sub_cur(sub_cur), .sub_last(sub_last),
    .wcur(wcur), .lgq_z(lgq_z),
    .sh_full(sh_full), .wave_nz(wave_nz), .sl_v2(sl_v2), .sl_b0_2(sl_b0_2),
    .wb_rd(wb_rd), .wb_rd_b(wb_rd_b), .wb_rd_a(wb_rd_a), .wb_rd_h(wb_rd_h));

  gemm2_outq_ctrl #(.LGR(LGR)) u_oq_ctrl (
    .clk(clk), .rst(rst), .st_idle(st_idle), .mf_wreq(mf_wreq),
    .job_valid(job_valid), .job_ready(job_ready),
    .rq_valid(rq_valid), .rq_ready(rq_ready),
    .ro_out_v(ro_out_v), .ro_out_q(ro_out_q),
    .wgo(wgo), .wone(wone), .pad_go(pad_go), .wd_ready(wd_ready), .hpack(hpack), .sp_w(oq_sp_w),
    .rb_wr(rb_wr), .rb_rd(rb_rd), .rb_addr(rb_addr), .wd_valid(wd_valid),
    .wcount(oq_wcount), .qn(oq_qn), .cap(oq_cap),
    .occ_has_row(oq_occ_has_row), .occ_nz(oq_occ_nz), .qn_nz(oq_qn_nz), .sleft_done(oq_sleft_done));

  gemm2_outq #(.LGE(LGE)) u_outq (
    .clk(clk), .ro_out_v(ro_out_v), .ro_out_q(ro_out_q), .ya(ya),
    .rb_addr(rb_addr), .rb_rd(rb_rd), .rb_wr(rb_wr),
    .wd_valid(wd_valid), .wd_ready(wd_ready), .cap(oq_cap), .qn(oq_qn),
    .hwq(h_w), .haddr(h_addr), .wd_data(wd_data));

  if (LGE >= 4) begin : g_hid
    gemm2_hctl #(.LGE(LGE)) u_hctl (
      .clk(clk), .rst(rst), .a_rd(actl_rd), .a_first(actl_first), .hid(c_hid), .a_v(actl_v), .sp_w(oq_sp_w),
      .hwq(h_w), .haddr(h_addr), .hpk1(hpk1), .hpack(hpack), .hbusy(hbusy));
  end else begin : g_nohid
    assign h_w = '0; assign hpk1 = 1'b0; assign h_addr = '0; assign hpack = 1'b0; assign hbusy = 1'b0;
  end

  gemm2_stripbuf #(.LGE(LGE)) u_xbuf (
    .clk(clk), .wr_bank(xb_wr_b), .wr_en(xb_wr), .wr_addr(xb_wr_a), .wr_data(rd_data),
    .rd_bank(xb_rd_b), .rd_en(xb_rd), .rd_addr(xb_rd_a), .rd_half(xb_rd_h), .q(xb_q));

  gemm2_stripbuf #(.LGE(LGE)) u_wbuf (
    .clk(clk), .wr_bank(wb_wr_b), .wr_en(wb_wr), .wr_addr(wb_wr_a), .wr_data(rd_data),
    .rd_bank(wb_rd_b), .rd_en(wb_rd), .rd_addr(wb_rd_a), .rd_half(wb_rd_h), .q(wb_q));

  gemm2_actl #(.DL(DL), .VW(VW)) u_actl (
    .clk(clk), .x_rd(xb_rd_d1), .x_first(xb_first_d1), .x_v(xb_v_d1),
    .a_rd(actl_rd), .a_first(actl_first), .a_v(actl_v));

  gemm2_ropipe #(.TPIPE(TPIPE)) u_ropipe (
    .clk(clk), .rst(rst), .r_rd(r_rd), .r_q(r_q_in),
    .hpk1(hpk1), .out_v(ro_out_v), .out_q(ro_out_q), .empty(ro_empty));

  gemm_rst_tree #(.G(G_RST)) u_rst_t (.clk(clk), .rst(rst), .rst_o(rst_t));
  gemm_bcast2 #(.W(1),  .G(NS_R), .RST_EN(1)) u_rrd_t (
    .clk(clk), .rst(rst_t[G_RST-1]), .in(r_rd), .out(r_rd_t));
  gemm_bcast2 #(.W(VW), .G(NS_R), .RST_EN(0)) u_rv_t (
    .clk(clk), .rst(1'b0), .in(r_v), .out(r_v_t));
  gemm_swap_bcast #(.G(NS_C)) u_swap_t (
    .clk(clk), .rst(rst_t[G_RST-1]), .in(swap), .out(swap_t));
  gemm_rd_bcast #(.G(NS_C + 1)) u_rd_t (
    .clk(clk), .rst(rst_t[G_RST-1]), .rd_v(sl_v2), .rd_r(1'b1), .b0(sl_b0_2), .out(rd_ctrl_t));

  gemm2_wreg #(.LGE_C(LGE_C), .NS_C(NS_C)) u_wreg (
    .clk(clk), .rd_ctrl(rd_ctrl_t[2*NS_C-1:0]), .rd_d(wb_q), .wbeat0(wbeat0), .dwbeat_cs(dwbeat_cs));
  gemm2_ldgen #(.RARR(RARR)) u_ldgen (
    .clk(clk), .rst(rst_t[G_RST-2]),
    .rd_t(rd_ctrl_t[2*NS_C + 1]), .beat0(rd_ctrl_t[2*NS_C]), .ld(ld0));
  gemm2_skewp #(.LGE_C(LGE_C), .SW(SW), .NS_C(NS_C), .CX_PAD(CX_PAD)) u_skew (
    .clk(clk), .swap_t(swap_t), .x_in(xb_q), .swap_o(sk_swap), .xlo_o(sk_xlo), .xhi_o(sk_xhi), .cx(sk_cx));
  gemm2_wcorr #(.LGE_C(LGE_C), .SW(SW)) u_wcorr (.clk(clk), .w(wbeat0), .ncw(cw_d0));
  gemm2_arrayf #(.LGE(LGE), .NS_R(NS_R), .NS_C(NS_C), .WCORR_L(WCORR_L), .S_PAD(S_PAD)) u_array (
    .clk(clk), .rst_t(rst_t[NS_R-1:0]), .ld0(ld0), .dw_d0(dwbeat_cs), .cw_d0(cw_d0),
    .swap(sk_swap), .xlo(sk_xlo), .xhi(sk_xhi), .cx(sk_cx),
    .a_rd(actl_rd), .a_first(actl_first), .a_v(actl_v),
    .r_rd_t(r_rd_t), .r_v_t(r_v_t), .mul(mul), .shift(shift), .zp(zp), .lo(lo), .hi(hi), .y(ya));

  gemm2_ofsm u_ofsm (
    .clk(clk), .rst(rst), .job_valid(job_valid), .job_ready(job_ready),
    .mf_idle(mf_idle), .mf_wreq(mf_wreq), .mf_wtx(mf_wtx), .a_busy(a_busy), .pro_x_done(pro_x_done),
    .pf_x(pf_x), .pf_w(pf_w), .st_drain(st_drain), .dcnt_z(dcnt_z),
    .st_ro(st_ro), .rq_sub3(rq_sub3), .rv_last(rv_last), .half_ro(half_ro), .lgq_z(lgq_z),
    .c_part(c_part), .c_last(c_last), .hend(hend),
    .rfl_rdy(rfl_rdy), .rfl_rdy3(rfl_rdy3),
    .oq_occ_has_row(oq_occ_has_row), .oq_occ_nz(oq_occ_nz), .pad_go(pad_go),
    .st_idle(st_idle), .st_pro_x(st_pro_x), .st_pro_w(st_pro_w),
    .st_rfl(st_rfl), .st_wreq(st_wreq), .st_wtx(st_wtx),
    .ctx_pre(ctx_pre), .ctx_mid(ctx_mid), .ctx_end(ctx_end));
endmodule

module gemm2_ofsm (
  input  logic clk, rst,
  input  logic job_valid, job_ready, mf_idle, mf_wreq, mf_wtx, a_busy, pro_x_done, pf_x, pf_w,
  input  logic st_drain, dcnt_z, st_ro, rq_sub3, rv_last, half_ro, lgq_z, c_part, c_last, hend,
  input  logic rfl_rdy, rfl_rdy3, oq_occ_has_row, oq_occ_nz, pad_go,
  output logic st_idle, st_pro_x, st_pro_w, st_rfl, st_wreq, st_wtx,
  output logic ctx_pre, ctx_mid, ctx_end
);
  wire launch_pro_w = st_pro_x & mf_idle & ~a_busy & pro_x_done;
  wire dr_end   = st_drain & dcnt_z & ~mf_wreq & ~mf_wtx;
  wire ro_end   = st_ro & rq_sub3 & rv_last;
  wire h0_end   = ro_end & ~half_ro & ~lgq_z;
  wire hl_end   = ro_end & (half_ro | lgq_z);
  wire go_pre   = (dr_end | hend) & oq_occ_has_row;
  wire go_mid   = h0_end & c_part;
  wire go_end   = hl_end & c_last;
  // the end flush of rows goes 3 cycles after the pipe is quiet (as a pre-flush costs: one formula for both)
  wire rfl_go   = st_rfl & (ctx_end & oq_occ_has_row ? rfl_rdy3 : rfl_rdy) & mf_idle & ~a_busy;
  wire wtx_go   = st_wtx & mf_idle & ~a_busy;
  wire wtx_e    = wtx_go & ~pad_go & ctx_end;
  wire wtx_done = (wtx_go & pad_go) | (wtx_e & ~oq_occ_nz);

  always_ff @(posedge clk) begin
    if (rst) begin
      st_idle <= 1'b1; st_pro_x <= 1'b0; st_pro_w <= 1'b0;
      st_rfl  <= 1'b0; st_wreq  <= 1'b0; st_wtx   <= 1'b0;
      ctx_pre <= 1'b0; ctx_mid  <= 1'b0; ctx_end  <= 1'b0;
    end else begin
      if (st_idle & job_valid & job_ready) begin st_idle <= 1'b0; st_pro_x <= 1'b1; end
      if (launch_pro_w)                    begin st_pro_x <= 1'b0; st_pro_w <= 1'b1; end
      if (st_pro_w & mf_idle)              st_pro_w <= 1'b0;
      if (go_pre | go_mid | go_end) begin
        st_rfl <= 1'b1; ctx_pre <= go_pre; ctx_mid <= go_mid; ctx_end <= go_end;
      end
      if (rfl_go) begin
        st_rfl <= 1'b0;
        if (oq_occ_has_row | pad_go) st_wreq <= 1'b1;
        else                         st_wtx  <= 1'b1;
      end
      if (st_wreq & mf_wtx) begin st_wreq <= 1'b0; st_wtx <= 1'b1; end
      if (wtx_go)               st_wtx <= 1'b0;
      if (wtx_e & oq_occ_nz)    st_rfl <= 1'b1;
      if (wtx_done)             st_idle <= 1'b1;
    end
  end
endmodule

module gemm2_cfsm (
  input  logic clk, rst,
  input  logic st_pro_w, st_wtx, mf_idle, mf_wreq, mf_wtx, pf_done, a_busy,
  input  logic sh_full, go_ok, c_is1, rv_last, dcnt_z, rq_sub3,
  input  logic sub_last, k_sub, k_last, half_ro, lgq_z, c_part, c_last, c_hm,
  input  logic oq_occ_has_row, ctx_pre, ctx_mid, r_rd, ro_empty, rb_wr, wave_nz,
  output logic st_tile, st_run, st_wait_pf, st_drain, st_ro, newtile, ro_go, ro_h, hend
);
  logic nt_go, ntw, kw, kwh;   // kwh: the k-step ending is a hidden-read-out tile's last (no drain, no read-out)   // kw: a k-step ends only once the last pass's wave is done   // ntw: the read-out pipe must drain before the next tile starts   // st_wait_pf for a new tile rises a cycle after newtile (the mfsm registers its next-fetch kind)
  wire start_pass   = st_tile & sh_full & go_ok;
  wire has_next_sub = (~sub_last) | (~k_sub);
  wire sub_step     = (start_pass & c_is1) | (st_run & rv_last);
  wire pf_step      = st_wait_pf & pf_done & mf_idle;
  wire dr_end       = st_drain & dcnt_z & ~mf_wreq & ~mf_wtx;
  wire ro_end       = st_ro & rq_sub3 & rv_last;
  wire h0_end       = ro_end & ~half_ro & ~lgq_z;
  wire hl_end       = ro_end & (half_ro | lgq_z);
  wire wtx_go       = st_wtx & mf_idle & ~a_busy;
  wire go0          = ((dr_end & ~oq_occ_has_row) | (wtx_go & ctx_pre)) & ~c_hm;
  wire hnt          = (hend & ~oq_occ_has_row) | (wtx_go & ctx_pre & c_hm);   // to the next tile
  wire go1          = (h0_end & ~c_part) | (wtx_go & ctx_mid);

  always_ff @(posedge clk) begin
    if (rst) begin
      st_tile <= 1'b0; st_run <= 1'b0; st_wait_pf <= 1'b0; st_drain <= 1'b0; st_ro <= 1'b0;
      newtile <= 1'b0; ro_go <= 1'b0; ro_h <= 1'b0; nt_go <= 1'b0; ntw <= 1'b0; kw <= 1'b0;
      kwh <= 1'b0; hend <= 1'b0;
    end else begin
      hend <= 1'b0;
      if (kw & ~wave_nz) begin
        kw <= 1'b0; kwh <= 1'b0;
        if (kwh) hend <= 1'b1;
        else     st_wait_pf <= 1'b1;
      end
      nt_go <= 1'b0;
      if (nt_go) st_wait_pf <= 1'b1;
      ro_go <= go0 | go1;
      ro_h  <= go1;
      if (st_pro_w & mf_idle)   st_tile <= 1'b1;
      if (start_pass & ~c_is1)  begin st_tile <= 1'b0; st_run <= 1'b1; end
      if (sub_step) begin
        if (st_run) st_run <= 1'b0;
        if (has_next_sub) st_tile <= 1'b1;
        else begin
          st_tile <= 1'b0;
          if (~k_last)   kw       <= 1'b1;
          else if (c_hm) begin kw <= 1'b1; kwh <= 1'b1; end
          else           st_drain <= 1'b1;
        end
      end
      if (pf_step)            begin st_wait_pf <= 1'b0; newtile <= 1'b0; st_tile <= 1'b1; end
      if (dr_end)             st_drain <= 1'b0;
      if (ro_go)              st_ro <= 1'b1;
      if (ro_end)             st_ro <= 1'b0;
      if (hl_end & ~c_last)   ntw <= 1'b1;
      if (ntw & ~r_rd & ro_empty & ~rb_wr) begin ntw <= 1'b0; nt_go <= 1'b1; newtile <= 1'b1; end
      if (hnt) begin nt_go <= 1'b1; newtile <= 1'b1; end
    end
  end
endmodule

module gemm2_addr_chi (
  input  logic        clk, rst,
  input  logic        st10,
  input  logic [8:0]  cnt,
  input  logic [2:0]  lgq,
  output logic [13:0] ch_inc_q
);
  always_ff @(posedge clk) begin
    if (rst)       ch_inc_q <= 14'd0;
    else if (st10) ch_inc_q <= {5'd0, cnt} << lgq;
  end
endmodule

module gemm2_addr_cm2 (
  input  logic       clk, rst,
  input  logic       st10, st11,
  input  logic [8:0] cnt,
  output logic [8:0] cnt_m2
);
  logic cm2_bor;
  always_ff @(posedge clk) begin
    if (rst) begin
      cnt_m2 <= 9'd0; cm2_bor <= 1'b0;
    end else begin
      if (st10) begin
        cnt_m2[3:0] <= cnt[3:0] - 4'd2;
        cm2_bor     <= (cnt[3:0] < 4'd2);
      end
      if (st11) begin
        cnt_m2[8:4] <= cm2_bor ? (cnt[8:4] - 5'd1) : cnt[8:4];
      end
    end
  end
endmodule

module gemm2_addr #(parameter int LGE = 2, parameter int LGR = 0) (
  input  logic        clk, rst,
  input  logic        st_idle,
  input  logic        mf_req_x, mf_req_w, mf_wreq,
  input  logic        job_valid, job_ready,
  input  logic [15:0] init_batch,
  input  logic        rq_valid, rq_ready,
  input  logic [2:0]  lgq,
  input  logic        lgq_z,
  input  logic [9:0]  wcount,
  input  logic        adv_q, adv_ch,
  output logic [31:0] x_row,
  output logic [5:0]  nx_skip,
  output logic [9:0]  nx_rows,
  output logic [9:0]  nx_tot,
  output logic [31:0] w_row_next,
  output logic [31:0] wrow,
  output logic [8:0]  cnt,
  output logic [8:0]  cnt_m2,
  output logic        cnt_is1,
  output logic        cnt_is2,
  output logic        cnt_odd,
  output logic        rem_eq_cnt,
  output logic        addr_busy
);
  logic        op_init, op_add_x, op_add_w, op_add_wrow, op_reset_x, op_step_ch;
  logic        st0, st1, st2, st3, st4, st5, st6, st7, st8, st8b, st9, st10, st11;
  logic        dst_x, dst_w, dst_wr, dst_ch;
  logic [15:0] rem, rem_sub;
  logic [13:0] ch_inc_q;
  logic [31:0] x_beat;
  logic [7:0]  cy;

  gemm2_addr_fsm u_fsm (
    .clk(clk), .rst(rst), .st_idle(st_idle),
    .mf_req_x(mf_req_x), .mf_req_w(mf_req_w), .mf_wreq(mf_wreq),
    .job_valid(job_valid), .job_ready(job_ready), .rq_valid(rq_valid), .rq_ready(rq_ready),
    .adv_q(adv_q), .adv_ch(adv_ch),
    .op_init(op_init), .op_add_x(op_add_x), .op_add_w(op_add_w),
    .op_add_wrow(op_add_wrow), .op_reset_x(op_reset_x), .op_step_ch(op_step_ch),
    .st0(st0), .st1(st1), .st2(st2), .st3(st3), .st4(st4), .st5(st5), .st6(st6),
    .st7(st7), .st8(st8), .st8b(st8b), .st9(st9), .st10(st10), .st11(st11),
    .dst_x(dst_x), .dst_w(dst_w), .dst_wr(dst_wr), .dst_ch(dst_ch), .addr_busy(addr_busy));

  gemm2_addr_sub u_sub (
    .clk(clk), .rst(rst), .st0(st0), .st1(st1), .st2(st2), .st3(st3), .st4(st4),
    .st5(st5), .st6(st6), .st7(st7), .st8(st8), .rem(rem), .cnt(cnt), .rem_sub(rem_sub));

  gemm2_addr_cnt #(.LGE(LGE)) u_cnt (
    .clk(clk), .rst(rst), .init_batch(init_batch), .rem_sub(rem_sub),
    .op_init(op_init), .st8b(st8b), .st9(st9),
    .rem(rem), .cnt(cnt), .cnt_is1(cnt_is1), .cnt_is2(cnt_is2),
    .cnt_odd(cnt_odd), .rem_eq_cnt(rem_eq_cnt));

  gemm2_addr_chi u_chi (
    .clk(clk), .rst(rst), .st10(st10), .cnt(cnt), .lgq(lgq), .ch_inc_q(ch_inc_q));
  gemm2_addr_cm2 u_cm2 (
    .clk(clk), .rst(rst), .st10(st10), .st11(st11), .cnt(cnt), .cnt_m2(cnt_m2));

  gemm2_addr_nx #(.LGR(LGR)) u_nx (
    .clk(clk), .rst(rst), .st10(st10), .st11(st11), .xb_lo(x_beat[5:0]), .cnt(cnt),
    .nx_skip(nx_skip), .nx_rows(nx_rows), .nx_tot(nx_tot));

  gemm2_addr_nib #(.LGE(LGE), .LGR(LGR), .NIB(0)) u_n0 (
    .clk(clk), .rst(rst), .op_init(op_init), .op_reset_x(op_reset_x), .op_step_ch(op_step_ch),
    .st0(st0), .st_my(st1), .st10(st10), .dst_x(dst_x), .dst_w(dst_w), .dst_wr(dst_wr), .dst_ch(dst_ch),
    .cy_in(1'b0), .lgq_z(lgq_z), .op_x(cnt[3:0]), .op_wr(wcount[3:0]), .op_ch(ch_inc_q[3:0]),
    .x_beat_hi(x_beat[8:4]), .x_beat_n(x_beat[3:0]), .w_row_n(w_row_next[3:0]),
    .wrow_n(wrow[3:0]), .x_row_n(x_row[3:0]), .cy_out(cy[0]));

  gemm2_addr_nib #(.LGE(LGE), .LGR(LGR), .NIB(1)) u_n1 (
    .clk(clk), .rst(rst), .op_init(op_init), .op_reset_x(op_reset_x), .op_step_ch(op_step_ch),
    .st0(st0), .st_my(st2), .st10(st10), .dst_x(dst_x), .dst_w(dst_w), .dst_wr(dst_wr), .dst_ch(dst_ch),
    .cy_in(cy[0]), .lgq_z(lgq_z), .op_x(cnt[7:4]), .op_wr(wcount[7:4]), .op_ch(ch_inc_q[7:4]),
    .x_beat_hi(x_beat[12:8]), .x_beat_n(x_beat[7:4]), .w_row_n(w_row_next[7:4]),
    .wrow_n(wrow[7:4]), .x_row_n(x_row[7:4]), .cy_out(cy[1]));

  gemm2_addr_nib #(.LGE(LGE), .LGR(LGR), .NIB(2)) u_n2 (
    .clk(clk), .rst(rst), .op_init(op_init), .op_reset_x(op_reset_x), .op_step_ch(op_step_ch),
    .st0(st0), .st_my(st3), .st10(st10), .dst_x(dst_x), .dst_w(dst_w), .dst_wr(dst_wr), .dst_ch(dst_ch),
    .cy_in(cy[1]), .lgq_z(lgq_z), .op_x({3'd0, cnt[8]}), .op_wr({2'd0, wcount[9:8]}), .op_ch(ch_inc_q[11:8]),
    .x_beat_hi(x_beat[16:12]), .x_beat_n(x_beat[11:8]), .w_row_n(w_row_next[11:8]),
    .wrow_n(wrow[11:8]), .x_row_n(x_row[11:8]), .cy_out(cy[2]));

  gemm2_addr_nib #(.LGE(LGE), .LGR(LGR), .NIB(3)) u_n3 (
    .clk(clk), .rst(rst), .op_init(op_init), .op_reset_x(op_reset_x), .op_step_ch(op_step_ch),
    .st0(st0), .st_my(st4), .st10(st10), .dst_x(dst_x), .dst_w(dst_w), .dst_wr(dst_wr), .dst_ch(dst_ch),
    .cy_in(cy[2]), .lgq_z(lgq_z), .op_x(4'd0), .op_wr(4'd0), .op_ch({2'd0, ch_inc_q[13:12]}),
    .x_beat_hi(x_beat[20:16]), .x_beat_n(x_beat[15:12]), .w_row_n(w_row_next[15:12]),
    .wrow_n(wrow[15:12]), .x_row_n(x_row[15:12]), .cy_out(cy[3]));

  gemm2_addr_nib #(.LGE(LGE), .LGR(LGR), .NIB(4)) u_n4 (
    .clk(clk), .rst(rst), .op_init(op_init), .op_reset_x(op_reset_x), .op_step_ch(op_step_ch),
    .st0(st0), .st_my(st5), .st10(st10), .dst_x(dst_x), .dst_w(dst_w), .dst_wr(dst_wr), .dst_ch(dst_ch),
    .cy_in(cy[3]), .lgq_z(lgq_z), .op_x(4'd0), .op_wr(4'd0), .op_ch(4'd0),
    .x_beat_hi(x_beat[24:20]), .x_beat_n(x_beat[19:16]), .w_row_n(w_row_next[19:16]),
    .wrow_n(wrow[19:16]), .x_row_n(x_row[19:16]), .cy_out(cy[4]));

  gemm2_addr_nib #(.LGE(LGE), .LGR(LGR), .NIB(5)) u_n5 (
    .clk(clk), .rst(rst), .op_init(op_init), .op_reset_x(op_reset_x), .op_step_ch(op_step_ch),
    .st0(st0), .st_my(st6), .st10(st10), .dst_x(dst_x), .dst_w(dst_w), .dst_wr(dst_wr), .dst_ch(dst_ch),
    .cy_in(cy[4]), .lgq_z(lgq_z), .op_x(4'd0), .op_wr(4'd0), .op_ch(4'd0),
    .x_beat_hi(x_beat[28:24]), .x_beat_n(x_beat[23:20]), .w_row_n(w_row_next[23:20]),
    .wrow_n(wrow[23:20]), .x_row_n(x_row[23:20]), .cy_out(cy[5]));

  gemm2_addr_nib #(.LGE(LGE), .LGR(LGR), .NIB(6)) u_n6 (
    .clk(clk), .rst(rst), .op_init(op_init), .op_reset_x(op_reset_x), .op_step_ch(op_step_ch),
    .st0(st0), .st_my(st7), .st10(st10), .dst_x(dst_x), .dst_w(dst_w), .dst_wr(dst_wr), .dst_ch(dst_ch),
    .cy_in(cy[5]), .lgq_z(lgq_z), .op_x(4'd0), .op_wr(4'd0), .op_ch(4'd0),
    .x_beat_hi({1'b0, x_beat[31:28]}), .x_beat_n(x_beat[27:24]), .w_row_n(w_row_next[27:24]),
    .wrow_n(wrow[27:24]), .x_row_n(x_row[27:24]), .cy_out(cy[6]));

  gemm2_addr_nib #(.LGE(LGE), .LGR(LGR), .NIB(7)) u_n7 (
    .clk(clk), .rst(rst), .op_init(op_init), .op_reset_x(op_reset_x), .op_step_ch(op_step_ch),
    .st0(st0), .st_my(st8), .st10(st10), .dst_x(dst_x), .dst_w(dst_w), .dst_wr(dst_wr), .dst_ch(dst_ch),
    .cy_in(cy[6]), .lgq_z(lgq_z), .op_x(4'd0), .op_wr(4'd0), .op_ch(4'd0),
    .x_beat_hi(5'd0), .x_beat_n(x_beat[31:28]), .w_row_n(w_row_next[31:28]),
    .wrow_n(wrow[31:28]), .x_row_n(x_row[31:28]), .cy_out(cy[7]));
endmodule

module gemm2_rv_hi #(parameter int LGE = 2) (
  input  logic       clk, rst,
  input  logic       st_tile, st_run, st_ro, ro_go,
  input  logic       sh_full, go_ok,
  input  logic       rq_sub3, rv_carry, c_is1,
  input  logic [3:0] rv_lo,
  input  logic [8:0] c_m2,
  output logic [4:0] rv_hi,
  output logic       rv_last
);
  localparam int C = 2 << LGE;
  // a pass always runs a full chunk's 2E vectors (a partial chunk's passes too: its k-steps then take a full chunk's
  // time, which hides their memory traffic); the read-out runs the chunk's own count
  wire start_pass = st_tile & sh_full & go_ok;
  wire do_inc     = st_run | (st_ro & rq_sub3 & ~rv_last);
  wire [8:0] lm2  = st_run ? 9'(C - 2) : c_m2;
  always_ff @(posedge clk) begin
    if (rst) begin rv_hi <= 5'd0; rv_last <= 1'b0; end
    else begin
      if (start_pass) begin rv_hi <= 5'd0; rv_last <= 1'b0; end
      if (ro_go)      begin rv_hi <= 5'd0; rv_last <= c_is1; end
      if (do_inc) begin
        if (rv_carry) rv_hi <= rv_hi + 5'd1;
        rv_last <= ({rv_hi, rv_lo} == lm2);
      end
    end
  end
endmodule

module gemm2_jctl (
  input  logic clk, rst,
  input  logic st_idle, st_wtx, job_valid, mf_idle, a_busy, ctx_end, oq_occ_nz,
  output logic job_ready, job_done, pad_go
);
  logic [2:0] rst_hold;
  wire wtx_go   = st_wtx & mf_idle & ~a_busy;
  wire wtx_pad  = wtx_go &  pad_go;
  wire wtx_e    = wtx_go & ~pad_go & ctx_end;
  wire need_pad = wtx_e &  oq_occ_nz;
  wire done     = wtx_pad | (wtx_e & ~oq_occ_nz);

  always_ff @(posedge clk) begin
    if (rst) begin
      rst_hold <= 3'b111; job_ready <= 1'b0; job_done <= 1'b0; pad_go <= 1'b0;
    end else begin
      rst_hold <= {1'b0, rst_hold[2:1]};
      job_done <= done;
      if (st_idle & ~job_ready & (rst_hold == 3'b000)) job_ready <= 1'b1;
      if (st_idle &  job_valid &  job_ready) begin job_ready <= 1'b0; pad_go <= 1'b0; end
      if (wtx_pad)  pad_go <= 1'b0;
      if (need_pad) pad_go <= 1'b1;
      if (done)     job_ready <= 1'b1;
    end
  end
endmodule

module gemm2_rx_remhi #(parameter int LGE = 2) (
  input  logic       clk, rst,
  input  logic       st_pro_x, mf_idle, mf_rx_x, mf_rx_w,
  input  logic       pf_x, pf_w, pro_x_done, a_busy,
  input  logic       rd_valid, rd_ready, lgq_z,
  input  logic [9:0] a_nx_tot,
  input  logic [4:0] rem_lo,
  output logic       rx_rem_eq1
);
  localparam int E = 1 << LGE;
  logic [4:0] rem_hi;
  logic       bor_hi, rhi_lo_z;
  wire launch_x = mf_idle & ~a_busy & (pf_x | (st_pro_x & ~pro_x_done));
  wire launch_w = mf_idle & ~a_busy & (pf_w | (st_pro_x &  pro_x_done));
  wire rx_tk    = (mf_rx_x | mf_rx_w) & rd_valid & rd_ready;
  wire [9:0] w_tot = lgq_z ? 10'(E) : 10'(2 * E);
  always_ff @(posedge clk) begin
    if (rst) begin
      rem_hi <= 5'd0; bor_hi <= 1'b0; rhi_lo_z <= 1'b0; rx_rem_eq1 <= 1'b0;
    end else begin
      if (launch_x) begin
        rem_hi     <= a_nx_tot[9:5];
        bor_hi     <= ~(|a_nx_tot[4:0]);
        rhi_lo_z   <= ~(|a_nx_tot[7:5]);
        rx_rem_eq1 <= (a_nx_tot == 10'd1);
      end
      if (launch_w) begin
        rem_hi     <= w_tot[9:5];
        bor_hi     <= ~(|w_tot[4:0]);
        rhi_lo_z   <= ~(|w_tot[7:5]);
        rx_rem_eq1 <= 1'b0;
      end
      if (rx_tk) begin
        if (bor_hi) begin
          rem_hi[2:0] <= rem_hi[2:0] - 3'd1;
          if (rhi_lo_z) rem_hi[4:3] <= rem_hi[4:3] - 2'd1;
          rhi_lo_z <= (rem_hi[2:0] == 3'd1);
        end
        bor_hi     <= (rem_lo == 5'd1);
        rx_rem_eq1 <= (~(|rem_hi)) & (rem_lo == 5'd2);
      end
    end
  end
endmodule

module gemm2_rx #(parameter int LGE = 2) (
  input  logic       clk, rst,
  input  logic       st_pro_x, mf_idle, mf_req_x, mf_rx_x, mf_req_w, mf_rx_w,
  input  logic       pf_x, pf_w, pro_x_done, a_busy,
  input  logic       rq_valid, rq_ready, rd_valid,
  input  logic       lgq_z, xcur, wcur,
  input  logic [5:0] a_nx_skip,
  input  logic [8:0] a_cnt,
  input  logic [9:0] a_nx_tot,
  output logic       rd_ready, rx_rem_eq1,
  output logic       xb_wr, xb_wr_b,
  output logic [7:0] xb_wr_a,
  output logic       wb_wr, wb_wr_b,
  output logic [7:0] wb_wr_a
);
  logic       rx_skip_nz, rx_cap_nz;
  logic [4:0] rem_lo;
  gemm2_rx_remlo #(.LGE(LGE)) u_rlo (
    .clk(clk), .rst(rst), .st_pro_x(st_pro_x), .mf_idle(mf_idle),
    .mf_req_x(mf_req_x), .mf_rx_x(mf_rx_x), .mf_req_w(mf_req_w), .mf_rx_w(mf_rx_w),
    .pf_x(pf_x), .pf_w(pf_w), .pro_x_done(pro_x_done), .a_busy(a_busy),
    .rq_valid(rq_valid), .rq_ready(rq_ready), .rd_valid(rd_valid), .lgq_z(lgq_z),
    .rx_rem_eq1(rx_rem_eq1), .a_nx_tot_lo(a_nx_tot[4:0]), .rem_lo(rem_lo), .rd_ready(rd_ready));
  gemm2_rx_remhi #(.LGE(LGE)) u_rhi (
    .clk(clk), .rst(rst), .st_pro_x(st_pro_x), .mf_idle(mf_idle),
    .mf_rx_x(mf_rx_x), .mf_rx_w(mf_rx_w), .pf_x(pf_x), .pf_w(pf_w),
    .pro_x_done(pro_x_done), .a_busy(a_busy), .rd_valid(rd_valid), .rd_ready(rd_ready),
    .lgq_z(lgq_z), .a_nx_tot(a_nx_tot), .rem_lo(rem_lo), .rx_rem_eq1(rx_rem_eq1));
  gemm2_rx_skip u_sk (
    .clk(clk), .rst(rst), .st_pro_x(st_pro_x), .mf_idle(mf_idle), .mf_rx_x(mf_rx_x),
    .pf_x(pf_x), .pro_x_done(pro_x_done), .a_busy(a_busy),
    .rd_valid(rd_valid), .rd_ready(rd_ready),
    .a_nx_skip(a_nx_skip), .a_cnt(a_cnt), .rx_skip_nz(rx_skip_nz), .rx_cap_nz(rx_cap_nz));
  gemm2_rx_wr u_wr (
    .clk(clk), .rst(rst), .st_pro_x(st_pro_x), .mf_idle(mf_idle),
    .mf_rx_x(mf_rx_x), .mf_rx_w(mf_rx_w), .pf_x(pf_x), .pf_w(pf_w),
    .pro_x_done(pro_x_done), .a_busy(a_busy), .rd_valid(rd_valid), .rd_ready(rd_ready),
    .rx_skip_nz(rx_skip_nz), .rx_cap_nz(rx_cap_nz), .xcur(xcur), .wcur(wcur),
    .xb_wr(xb_wr), .xb_wr_b(xb_wr_b), .xb_wr_a(xb_wr_a),
    .wb_wr(wb_wr), .wb_wr_b(wb_wr_b), .wb_wr_a(wb_wr_a));
endmodule

module gemm2_addr_cnt #(parameter int LGE = 2) (
  input  logic        clk, rst,
  input  logic [15:0] init_batch,
  input  logic [15:0] rem_sub,
  input  logic        op_init, st8b, st9,
  output logic [15:0] rem,
  output logic [8:0]  cnt,
  output logic        cnt_is1,
  output logic        cnt_is2,
  output logic        cnt_odd,
  output logic        rem_eq_cnt
);
  localparam int E = 1 << LGE;
  localparam int C = 2 * E;
  logic [15:0] init_b_q;
  wire       rem_gt_c = (|rem[15:9]) | (rem[8:0] > 9'(C));
  wire [8:0] cnt_calc = rem_gt_c ? 9'(C) : rem[8:0];
  wire       rem_eq_w = (~(|rem[15:9])) & (rem[8:0] == cnt_calc);

  always_ff @(posedge clk) begin
    init_b_q <= init_batch;
    if (rst) begin
      rem <= 16'd0; cnt <= 9'd1; cnt_is1 <= 1'b1; cnt_is2 <= 1'b0;
      cnt_odd <= 1'b1; rem_eq_cnt <= 1'b1;
    end else begin
      if (op_init) rem <= init_b_q;
      if (st8b)    rem <= rem_sub;
      if (st9) begin
        cnt        <= cnt_calc;
        cnt_is1    <= (cnt_calc == 9'd1);
        cnt_is2    <= (cnt_calc == 9'd2);
        cnt_odd    <= cnt_calc[0];
        rem_eq_cnt <= rem_eq_w;
      end
    end
  end
endmodule

module gemm2_addr_fsm (
  input  logic clk, rst,
  input  logic st_idle,
  input  logic mf_req_x, mf_req_w, mf_wreq,
  input  logic job_valid, job_ready,
  input  logic rq_valid, rq_ready,
  input  logic adv_q, adv_ch,
  output logic op_init, op_add_x, op_add_w, op_add_wrow, op_reset_x, op_step_ch,
  output logic st0, st1, st2, st3, st4, st5, st6, st7, st8, st8b, st9, st10, st11,
  output logic dst_x, dst_w, dst_wr, dst_ch,
  output logic addr_busy
);
  wire cmd_init     = st_idle  & job_valid & job_ready;
  wire cmd_add_x    = mf_req_x & rq_valid  & rq_ready;
  wire cmd_add_w    = mf_req_w & rq_valid  & rq_ready;
  wire cmd_add_wrow = mf_wreq  & rq_valid  & rq_ready;
  wire cmd_reset_x  = adv_q & ~adv_ch;
  wire cmd_step_ch  = adv_q &  adv_ch;
  wire cmd_any      = cmd_init | cmd_add_x | cmd_add_w | cmd_add_wrow | cmd_reset_x | cmd_step_ch;

  always_ff @(posedge clk) begin
    if (rst) begin
      op_init <= 1'b0; op_add_x <= 1'b0; op_add_w <= 1'b0;
      op_add_wrow <= 1'b0; op_reset_x <= 1'b0; op_step_ch <= 1'b0;
      st0 <= 1'b0; st1 <= 1'b0; st2 <= 1'b0; st3 <= 1'b0; st4 <= 1'b0;
      st5 <= 1'b0; st6 <= 1'b0; st7 <= 1'b0; st8 <= 1'b0; st8b <= 1'b0;
      st9 <= 1'b0; st10 <= 1'b0; st11 <= 1'b0;
      dst_x <= 1'b0; dst_w <= 1'b0; dst_wr <= 1'b0; dst_ch <= 1'b0;
      addr_busy <= 1'b0;
    end else begin
      op_init     <= cmd_init;
      op_add_x    <= cmd_add_x;
      op_add_w    <= cmd_add_w;
      op_add_wrow <= cmd_add_wrow;
      op_reset_x  <= cmd_reset_x;
      op_step_ch  <= cmd_step_ch;
      if (cmd_any) addr_busy <= 1'b1;

      st0  <= op_add_x | op_add_w | op_add_wrow | op_step_ch;
      st1  <= st0;
      st2  <= st1;
      st3  <= st2;
      st4  <= st3;
      st5  <= st4;
      st6  <= st5;
      st7  <= st6;
      st8  <= st7;
      st8b <= st8 & dst_ch;
      st9  <= op_init | st8b;
      st10 <= op_reset_x | (st8 & dst_x) | st9;
      st11 <= st10;

      if (op_add_x | op_add_w | op_add_wrow | op_step_ch) begin
        dst_x  <= op_add_x;
        dst_w  <= op_add_w;
        dst_wr <= op_add_wrow;
        dst_ch <= op_step_ch;
      end

      if ((st8 & (dst_w | dst_wr)) | st11) begin
        if (~cmd_any) addr_busy <= 1'b0;
      end
    end
  end
endmodule

module gemm2_addr_sub (
  input  logic        clk, rst,
  input  logic        st0, st1, st2, st3, st4, st5, st6, st7, st8,
  input  logic [15:0] rem,
  input  logic [8:0]  cnt,
  output logic [15:0] rem_sub
);
  logic [15:0] ra;
  logic [15:0] rb;
  logic        rc;
  wire [2:0] sd = {1'b0, ra[1:0]} + {1'b0, ~rb[1:0]} + {2'd0, rc};
  wire       sh = st1 | st2 | st3 | st4 | st5 | st6 | st7 | st8;
  always_ff @(posedge clk) begin
    if (rst) begin
      ra <= 16'd0; rb <= 16'd0; rc <= 1'b1; rem_sub <= 16'd0;
    end else begin
      if (st0) begin ra <= rem; rb <= {7'd0, cnt}; rc <= 1'b1; end
      if (sh)  begin
        ra      <= {2'd0, ra[15:2]};
        rb      <= {2'd0, rb[15:2]};
        rc      <= sd[2];
        rem_sub <= {sd[1:0], rem_sub[15:2]};
      end
    end
  end
endmodule

module gemm2_addr_nx #(parameter int LGR = 0) (
  input  logic       clk, rst,
  input  logic       st10, st11,
  input  logic [5:0] xb_lo,
  input  logic [8:0] cnt,
  output logic [5:0] nx_skip,
  output logic [9:0] nx_rows,
  output logic [9:0] nx_tot
);
  localparam int R = 1 << LGR;
  logic [5:0] s1_lo;
  logic [4:0] s1_hi;

  // Stage 1 (st10): independent 4b + 5b sums (< 185 ps!)
  wire [5:0] sk_w  = (LGR > 0) ? (xb_lo & 6'(R - 1)) : 6'd0;
  wire [5:0] lo_w  = {2'd0, sk_w[3:0]} + {2'd0, cnt[3:0]} + {2'd0, 4'((R - 1) & 15)};
  wire [4:0] hi_w  = {3'd0, sk_w[5:4]} + cnt[8:4] + {4'd0, 1'((R - 1) >> 4)};

  // Stage 2 (st11): single 5b sum (< 185 ps!)
  wire [4:0] hi_f  = s1_hi + {3'd0, s1_lo[5:4]};
  wire [9:0] x_sum = {1'b0, hi_f, s1_lo[3:0]};
  wire [9:0] x_rws = x_sum >> LGR;

  always_ff @(posedge clk) begin
    if (rst) begin
      s1_lo   <= 6'd0;
      s1_hi   <= 5'd0;
      nx_skip <= 6'd0;
      nx_rows <= 10'd1;
      nx_tot  <= 10'd1;
    end else begin
      if (st10) begin
        nx_skip <= sk_w;
        s1_lo   <= lo_w;
        s1_hi   <= hi_w;
      end
      if (st11) begin
        nx_rows <= x_rws;
        nx_tot  <= x_rws << LGR;
      end
    end
  end
endmodule

module gemm2_addr_nib #(parameter int LGE = 2, parameter int LGR = 0, parameter int NIB = 0) (
  input  logic       clk, rst,
  input  logic       op_init, op_reset_x, op_step_ch,
  input  logic       st0, st_my, st10,
  input  logic       dst_x, dst_w, dst_wr, dst_ch,
  input  logic       cy_in, lgq_z,
  input  logic [3:0] op_x, op_wr, op_ch,
  input  logic [4:0] x_beat_hi,
  output logic [3:0] x_beat_n, w_row_n, wrow_n, x_row_n,
  output logic       cy_out
);
  localparam int E = 1 << LGE;
  logic [3:0] ch_base_n, pa, pb;
  wire [11:0] wrb  = lgq_z ? 12'(E >> LGR) : 12'((2 * E) >> LGR);
  wire [3:0]  op_w = (NIB == 0) ? wrb[3:0] : (NIB == 1) ? wrb[7:4] : (NIB == 2) ? wrb[11:8] : 4'd0;
  wire [3:0]  a_in = ({4{dst_x}}  & x_beat_n)  |
                     ({4{dst_w}}  & w_row_n)   |
                     ({4{dst_wr}} & wrow_n)    |
                     ({4{dst_ch}} & ch_base_n);
  wire [3:0]  b_in = ({4{dst_x}}  & op_x)  |
                     ({4{dst_w}}  & op_w)  |
                     ({4{dst_wr}} & op_wr) |
                     ({4{dst_ch}} & op_ch);
  // 2+2 CSel directly on registered pa, pb (zero pre-mux delay -> <= 220 ps!)
  wire [2:0]  lo2  = {1'b0, pa[1:0]} + {1'b0, pb[1:0]} + {2'd0, cy_in};
  wire [2:0]  hi0  = {1'b0, pa[3:2]} + {1'b0, pb[3:2]};
  wire [2:0]  hi1  = {1'b0, pa[3:2]} + {1'b0, pb[3:2]} + 3'd1;
  wire [4:0]  sum  = {lo2[2] ? hi1 : hi0, lo2[1:0]};
  wire [8:0]  xr_cat = {x_beat_hi, x_beat_n};
  wire [3:0]  xr_sh  = xr_cat[LGR +: 4];

  always_ff @(posedge clk) begin
    if (rst) begin
      x_beat_n  <= 4'd0;
      ch_base_n <= 4'd0;
      w_row_n   <= 4'd0;
      wrow_n    <= 4'd0;
      x_row_n   <= 4'd0;
      pa        <= 4'd0;
      pb        <= 4'd0;
      cy_out    <= 1'b0;
    end else begin
      if (op_init) begin
        x_beat_n  <= 4'd0;
        ch_base_n <= 4'd0;
        w_row_n   <= 4'd0;
        wrow_n    <= 4'd0;
      end
      if (op_reset_x) x_beat_n <= ch_base_n;
      if (op_step_ch) w_row_n  <= 4'd0;
      if (st0) begin pa <= a_in; pb <= b_in; end
      if (st_my) begin
        cy_out <= sum[4];
        if (dst_x)  x_beat_n <= sum[3:0];
        if (dst_w)  w_row_n  <= sum[3:0];
        if (dst_wr) wrow_n   <= sum[3:0];
        if (dst_ch) begin ch_base_n <= sum[3:0]; x_beat_n <= sum[3:0]; end
      end
      if (st10) x_row_n <= xr_sh;
    end
  end
endmodule

module gemm2_rx_remlo #(parameter int LGE = 2) (
  input  logic       clk, rst,
  input  logic       st_pro_x, mf_idle, mf_req_x, mf_rx_x, mf_req_w, mf_rx_w,
  input  logic       pf_x, pf_w, pro_x_done, a_busy,
  input  logic       rq_valid, rq_ready, rd_valid, lgq_z, rx_rem_eq1,
  input  logic [4:0] a_nx_tot_lo,
  output logic [4:0] rem_lo,
  output logic       rd_ready
);
  localparam int E = 1 << LGE;
  logic lo_z;
  wire launch_x = mf_idle & ~a_busy & (pf_x | (st_pro_x & ~pro_x_done));
  wire launch_w = mf_idle & ~a_busy & (pf_w | (st_pro_x &  pro_x_done));
  wire rx_tk    = (mf_rx_x | mf_rx_w) & rd_valid & rd_ready;
  wire [9:0] w_tot = lgq_z ? 10'(E) : 10'(2 * E);
  always_ff @(posedge clk) begin
    if (rst) begin
      rem_lo <= 5'd0; lo_z <= 1'b0; rd_ready <= 1'b0;
    end else begin
      if (launch_x) begin rem_lo <= a_nx_tot_lo; lo_z <= ~(|a_nx_tot_lo[2:0]); end
      if (launch_w) begin rem_lo <= w_tot[4:0];  lo_z <= ~(|w_tot[2:0]); end
      if ((mf_req_x | mf_req_w) & rq_valid & rq_ready) rd_ready <= 1'b1;
      if (rx_tk) begin
        rem_lo[2:0] <= rem_lo[2:0] - 3'd1;
        if (lo_z) rem_lo[4:3] <= rem_lo[4:3] - 2'd1;
        lo_z <= (rem_lo[2:0] == 3'd1);
        if (rx_rem_eq1) rd_ready <= 1'b0;
      end
    end
  end
endmodule

module gemm2_rx_skip (
  input  logic       clk, rst,
  input  logic       st_pro_x, mf_idle, mf_rx_x,
  input  logic       pf_x, pro_x_done, a_busy, rd_valid, rd_ready,
  input  logic [5:0] a_nx_skip,
  input  logic [8:0] a_cnt,
  output logic       rx_skip_nz, rx_cap_nz
);
  logic [5:0] sk;
  logic       sk_lo_z;
  logic [8:0] cap;
  logic       cap_lo_z, cap_mid_z;
  wire launch_x = mf_idle & ~a_busy & (pf_x | (st_pro_x & ~pro_x_done));
  wire rx_x_tk  = mf_rx_x & rd_valid & rd_ready;
  wire do_sk    = rx_x_tk &  rx_skip_nz;
  wire do_cap   = rx_x_tk & ~rx_skip_nz & rx_cap_nz;

  always_ff @(posedge clk) begin
    if (rst) begin
      sk <= 6'd0; sk_lo_z <= 1'b0; rx_skip_nz <= 1'b0;
      cap <= 9'd0; cap_lo_z <= 1'b0; cap_mid_z <= 1'b0; rx_cap_nz <= 1'b0;
    end else begin
      if (launch_x) begin
        sk         <= a_nx_skip;
        sk_lo_z    <= ~(|a_nx_skip[2:0]);
        rx_skip_nz <= |a_nx_skip;
        cap        <= a_cnt;
        cap_lo_z   <= ~(|a_cnt[2:0]);
        cap_mid_z  <= ~(|a_cnt[5:0]);
        rx_cap_nz  <= 1'b1;
      end
      if (do_sk) begin
        sk[2:0] <= sk[2:0] - 3'd1;
        if (sk_lo_z) sk[5:3] <= sk[5:3] - 3'd1;
        sk_lo_z    <= (sk[2:0] == 3'd1);
        rx_skip_nz <= (sk != 6'd1);
      end
      if (do_cap) begin
        cap[2:0] <= cap[2:0] - 3'd1;
        if (cap_lo_z)  cap[5:3] <= cap[5:3] - 3'd1;
        if (cap_mid_z) cap[8:6] <= cap[8:6] - 3'd1;
        cap_lo_z  <= (cap[2:0] == 3'd1);
        cap_mid_z <= (cap[5:0] == 6'd1);
        rx_cap_nz <= (cap != 9'd1);
      end
    end
  end
endmodule

module gemm2_rx_wr (
  input  logic       clk, rst,
  input  logic       st_pro_x, mf_idle, mf_rx_x, mf_rx_w,
  input  logic       pf_x, pf_w, pro_x_done, a_busy,
  input  logic       rd_valid, rd_ready, rx_skip_nz, rx_cap_nz,
  input  logic       xcur, wcur,
  output logic       xb_wr, xb_wr_b,
  output logic [7:0] xb_wr_a,
  output logic       wb_wr, wb_wr_b,
  output logic [7:0] wb_wr_a
);
  logic [7:0] wa;
  logic       wa_lo_f, x_dst_b, w_dst_b;
  wire launch_x = mf_idle & ~a_busy & (pf_x | (st_pro_x & ~pro_x_done));
  wire launch_w = mf_idle & ~a_busy & (pf_w | (st_pro_x &  pro_x_done));
  wire x_cap    = mf_rx_x & rd_valid & rd_ready & ~rx_skip_nz & rx_cap_nz;
  wire w_cap    = mf_rx_w & rd_valid & rd_ready;
  wire wa_inc   = x_cap | w_cap;

  always_ff @(posedge clk) begin
    if (rst) begin
      wa <= 8'd0; wa_lo_f <= 1'b0; x_dst_b <= 1'b0; w_dst_b <= 1'b0;
      xb_wr <= 1'b0; xb_wr_b <= 1'b0; xb_wr_a <= 8'd0;
      wb_wr <= 1'b0; wb_wr_b <= 1'b0; wb_wr_a <= 8'd0;
    end else begin
      xb_wr <= x_cap;
      wb_wr <= w_cap;
      if (launch_x) begin wa <= 8'd0; wa_lo_f <= 1'b0; x_dst_b <= pf_x ? ~xcur : 1'b0; end
      if (launch_w) begin wa <= 8'd0; wa_lo_f <= 1'b0; w_dst_b <= pf_w ? ~wcur : 1'b0; end
      if (wa_inc) begin
        wa[3:0] <= wa[3:0] + 4'd1;
        if (wa_lo_f) wa[7:4] <= wa[7:4] + 4'd1;
        wa_lo_f <= (wa[3:0] == 4'hE);
      end
      if (x_cap) begin xb_wr_b <= x_dst_b; xb_wr_a <= wa; end
      if (w_cap) begin wb_wr_b <= w_dst_b; wb_wr_a <= wa; end
    end
  end
endmodule

module gemm2_slwave #(parameter int WAVE_C = 10) (
  input  logic clk, rst,
  input  logic st_tile, sh_full, go_ok,
  output logic wave_nz
);
  logic [7:0] wave;
  logic       wave_eq1;
  wire pass_start = st_tile & sh_full & go_ok;
  wire [3:0] wv_lo = wave[3:0] - 4'd1;
  wire [7:0] wv_m1 = {(~(|wave[3:0])) ? (wave[7:4] - 4'd1) : wave[7:4], wv_lo};
  always_ff @(posedge clk) begin
    if (rst) begin
      wave     <= 8'd0;
      wave_nz  <= 1'b0;
      wave_eq1 <= 1'b0;
    end else if (pass_start) begin
      wave     <= 8'(WAVE_C);
      wave_nz  <= 1'b1;
      wave_eq1 <= (WAVE_C == 1);
    end else if (wave_nz) begin
      wave     <= wv_m1;
      wave_nz  <= ~wave_eq1;
      wave_eq1 <= (wave == 8'd2);
    end
  end
endmodule

module gemm2_slwait #(parameter int LGE = 2, parameter int SH_PIPE = 20) (
  input  logic       clk, rst,
  input  logic       st_tile, go_ok, sl_active,
  input  logic [4:0] sl_r,
  output logic       sl_wait_nz, sh_full
);
  localparam int RARR = 1 << (LGE - 2);
  logic [5:0] sl_wait;
  logic       sl_wait_eq1, slw_lo_z;
  wire pass_start = st_tile & sh_full & go_ok;
  wire sl_done    = sl_active & (sl_r == 5'(RARR - 1));
  always_ff @(posedge clk) begin
    if (rst) begin
      sl_wait <= 6'd0; sl_wait_nz <= 1'b0; sl_wait_eq1 <= 1'b0; slw_lo_z <= 1'b0; sh_full <= 1'b0;
    end else begin
      if (pass_start) sh_full <= 1'b0;
      if (sl_wait_nz) begin
        sl_wait[2:0] <= sl_wait[2:0] - 3'd1;
        if (slw_lo_z) sl_wait[5:3] <= sl_wait[5:3] - 3'd1;
        slw_lo_z    <= (sl_wait[2:0] == 3'd1);
        sl_wait_nz  <= ~sl_wait_eq1;
        sl_wait_eq1 <= (sl_wait == 6'd2);
        if (sl_wait_eq1) sh_full <= 1'b1;
      end
      if (sl_done) begin
        sl_wait     <= 6'(SH_PIPE);
        slw_lo_z    <= ~(|(6'(SH_PIPE) & 6'd7));
        sl_wait_nz  <= 1'b1;
        sl_wait_eq1 <= (SH_PIPE == 1);
      end
    end
  end
endmodule

module gemm2_sload_fsm #(parameter int LGE = 2) (
  input  logic       clk, rst,
  input  logic       st_pro_w, st_tile, st_wait_pf,
  input  logic       mf_idle, pf_done, go_ok, wave_nz, sh_full, sl_wait_nz,
  input  logic       k_sub, sub_last,
  input  logic [2:0] sub_cur,
  output logic       sl_active, sl_ksub,
  output logic [2:0] sl_sub,
  output logic [4:0] sl_r
);
  localparam int RARR = 1 << (LGE - 2);
  logic sl_need, slr_lo_f;
  wire       pass_start   = st_tile & sh_full & go_ok;
  wire       has_next_sub = (~sub_last) | (~k_sub);
  wire       next_ksub    = (~sub_last) ? k_sub : 1'b1;
  wire [2:0] next_sub     = (~sub_last) ? (sub_cur + 3'd1) : 3'd0;
  wire       kick_tile    = pass_start & has_next_sub;
  wire       kick         = (st_pro_w & mf_idle) | (st_wait_pf & pf_done & mf_idle) | kick_tile;
  wire       kick_ksub    = kick_tile ? next_ksub : 1'b0;
  wire [2:0] kick_sub     = kick_tile ? next_sub  : 3'd0;
  wire       sl_last_r    = (sl_r == 5'(RARR - 1));
  wire       start_sl     = ~sl_wait_nz & ~sl_active & sl_need & ~sh_full & ~pass_start & ~wave_nz;

  always_ff @(posedge clk) begin
    if (rst) begin
      sl_active <= 1'b0; sl_need <= 1'b0; sl_ksub <= 1'b0;
      sl_sub <= 3'd0; sl_r <= 5'd0; slr_lo_f <= 1'b0;
    end else begin
      if (kick) begin sl_ksub <= kick_ksub; sl_sub <= kick_sub; sl_need <= 1'b1; end
      if (sl_active) begin
        if (sl_last_r) sl_active <= 1'b0;
        else begin
          sl_r[2:0] <= sl_r[2:0] + 3'd1;
          if (slr_lo_f) sl_r[4:3] <= sl_r[4:3] + 2'd1;
          slr_lo_f <= (sl_r[2:0] == 3'd6);
        end
      end
      if (start_sl) begin sl_need <= 1'b0; sl_active <= 1'b1; sl_r <= 5'd0; slr_lo_f <= 1'b0; end
    end
  end
endmodule

module gemm2_slrd #(parameter int LGE = 2) (
  input  logic       clk, rst,
  input  logic       sl_active, sl_ksub,
  input  logic [2:0] sl_sub,
  input  logic [4:0] sl_r,
  input  logic       wcur, lgq_z,
  output logic       sl_v2, sl_b0_2,
  output logic       wb_rd, wb_rd_b, wb_rd_h,
  output logic [7:0] wb_rd_a
);
  localparam int E = 1 << LGE;
  logic sl_v0, sl_v1, sl_b0_0, sl_b0_1;
  wire [7:0] half_beats = lgq_z ? 8'(E / 2) : 8'(E);
  wire [8:0] sl_row_idx = ({6'd0, sl_sub} << (LGE - 2)) | {4'd0, sl_r};
  wire [7:0] sl_waddr   = (sl_ksub ? half_beats : 8'd0) | sl_row_idx[8:1];
  wire       sl_whalf   = sl_row_idx[0];
  always_ff @(posedge clk) begin
    sl_v1   <= sl_v0;
    sl_v2   <= sl_v1;
    sl_b0_1 <= sl_b0_0;
    sl_b0_2 <= sl_b0_1;
    if (rst) begin
      sl_v0   <= 1'b0; sl_v1 <= 1'b0; sl_v2 <= 1'b0;
      sl_b0_0 <= 1'b0; sl_b0_1 <= 1'b0; sl_b0_2 <= 1'b0;
      wb_rd   <= 1'b0; wb_rd_b <= 1'b0; wb_rd_h <= 1'b0; wb_rd_a <= 8'd0;
    end else begin
      wb_rd   <= sl_active;
      sl_v0   <= sl_active;
      sl_b0_0 <= sl_active & (~(|sl_r));
      if (sl_active) begin
        wb_rd_b <= wcur;
        wb_rd_a <= sl_waddr;
        wb_rd_h <= sl_whalf;
      end
    end
  end
endmodule

module gemm2_sload #(parameter int LGE = 2, parameter int SH_PIPE = 20, parameter int WAVE_C = 10) (
  input  logic       clk, rst,
  input  logic       st_pro_w, st_tile, st_wait_pf,
  input  logic       mf_idle, pf_done, go_ok,
  input  logic       k_sub, sub_last,
  input  logic [2:0] sub_cur,
  input  logic       wcur, lgq_z,
  output logic       sh_full, wave_nz,
  output logic       sl_v2, sl_b0_2,
  output logic       wb_rd, wb_rd_b, wb_rd_h,
  output logic [7:0] wb_rd_a
);
  logic       sl_wait_nz, sl_active, sl_ksub;
  logic [2:0] sl_sub;
  logic [4:0] sl_r;
  gemm2_slwave #(.WAVE_C(WAVE_C)) u_wv (
    .clk(clk), .rst(rst), .st_tile(st_tile), .sh_full(sh_full), .go_ok(go_ok), .wave_nz(wave_nz));
  gemm2_slwait #(.LGE(LGE), .SH_PIPE(SH_PIPE)) u_wt (
    .clk(clk), .rst(rst), .st_tile(st_tile), .go_ok(go_ok), .sl_active(sl_active),
    .sl_r(sl_r), .sl_wait_nz(sl_wait_nz), .sh_full(sh_full));
  gemm2_sload_fsm #(.LGE(LGE)) u_fsm (
    .clk(clk), .rst(rst), .st_pro_w(st_pro_w), .st_tile(st_tile), .st_wait_pf(st_wait_pf),
    .mf_idle(mf_idle), .pf_done(pf_done), .go_ok(go_ok), .wave_nz(wave_nz),
    .sh_full(sh_full), .sl_wait_nz(sl_wait_nz),
    .k_sub(k_sub), .sub_last(sub_last), .sub_cur(sub_cur),
    .sl_active(sl_active), .sl_ksub(sl_ksub), .sl_sub(sl_sub), .sl_r(sl_r));
  gemm2_slrd #(.LGE(LGE)) u_rd (
    .clk(clk), .rst(rst), .sl_active(sl_active), .sl_ksub(sl_ksub),
    .sl_sub(sl_sub), .sl_r(sl_r), .wcur(wcur), .lgq_z(lgq_z),
    .sl_v2(sl_v2), .sl_b0_2(sl_b0_2),
    .wb_rd(wb_rd), .wb_rd_b(wb_rd_b), .wb_rd_h(wb_rd_h), .wb_rd_a(wb_rd_a));
endmodule

module gemm2_oq_wcnt #(parameter int LGR = 0) (
  input  logic       clk, rst,
  input  logic       wgo, wone, pad_go,
  input  logic [9:0] rows,
  output logic [9:0] wcount
);
  always_ff @(posedge clk) begin
    if (rst) wcount <= 10'd0;
    else if (wgo) wcount <= (wone | pad_go) ? 10'd1 : rows;
  end
endmodule

module gemm2_oq_sp (
  input  logic       clk, rst,
  input  logic       st_idle, job_valid, job_ready,
  input  logic       ro_out_v,
  input  logic [1:0] ro_out_q,
  input  logic       wleft_nz, tot_lt4, hpack,
  output logic [8:0] sp_w,
  output logic       rb_wr, rb_rd,
  output logic [8:0] rb_addr
);
  logic [8:0] sp_r;
  wire job_init = st_idle & job_valid & job_ready;
  wire pack_wr  = ro_out_v & (ro_out_q == 2'd3);
  wire issue    = wleft_nz & tot_lt4 & ~pack_wr;
  wire [4:0] spw_lo = {1'b0, sp_w[3:0]} + 5'd1;
  wire [8:0] spw_p1 = {spw_lo[4] ? (sp_w[8:4] + 5'd1) : sp_w[8:4], spw_lo[3:0]};
  wire [4:0] spr_lo = {1'b0, sp_r[3:0]} + 5'd1;
  wire [8:0] spr_p1 = {spr_lo[4] ? (sp_r[8:4] + 5'd1) : sp_r[8:4], spr_lo[3:0]};
  always_ff @(posedge clk) begin
    if (rst) begin
      sp_w    <= 9'd0;
      sp_r    <= 9'd0;
      rb_wr   <= 1'b0;
      rb_rd   <= 1'b0;
      rb_addr <= 9'd0;
    end else begin
      rb_wr   <= pack_wr & ~hpack;           // a hidden read-out writes the ring itself
      rb_rd   <= issue;
      rb_addr <= (pack_wr & ~hpack) ? sp_w : sp_r;
      if (job_init) begin
        sp_w <= 9'd0;
        sp_r <= 9'd0;
      end else begin
        if (pack_wr) sp_w <= spw_p1;
        if (issue)   sp_r <= spr_p1;
      end
    end
  end
endmodule

module gemm2_oq_wl #(parameter int LGR = 0) (
  input  logic       clk, rst,
  input  logic       wgo, wone, pad_go, tot_lt4,
  input  logic       ro_out_v,
  input  logic [1:0] ro_out_q,
  input  logic [9:0] rows,
  output logic       wleft_nz
);
  localparam int R = 1 << LGR;
  logic [9:0] wleft;
  logic       wleft_eq1, lo_z, mid_z;
  wire pack_wr = ro_out_v & (ro_out_q == 2'd3);
  wire issue   = wleft_nz & tot_lt4 & ~pack_wr;
  wire one     = wone | pad_go;
  wire [9:0] ld = one ? 10'(R) : (rows << LGR);
  always_ff @(posedge clk) begin
    if (rst) begin
      wleft <= 10'd0; wleft_nz <= 1'b0; wleft_eq1 <= 1'b0; lo_z <= 1'b0; mid_z <= 1'b0;
    end else begin
      if (wgo) begin
        wleft     <= ld;
        lo_z      <= ~(|ld[2:0]);
        mid_z     <= ~(|ld[5:0]);
        wleft_nz  <= 1'b1;
        wleft_eq1 <= (LGR == 0) & (one | (rows == 10'd1));
      end else if (issue) begin
        wleft[2:0] <= wleft[2:0] - 3'd1;
        if (lo_z)  wleft[5:3] <= wleft[5:3] - 3'd1;
        if (mid_z) wleft[9:6] <= wleft[9:6] - 4'd1;
        lo_z      <= (wleft[2:0] == 3'd1);
        mid_z     <= (wleft[5:0] == 6'd1);
        wleft_nz  <= ~wleft_eq1;
        wleft_eq1 <= (wleft == 10'd2);
      end
    end
  end
endmodule

module gemm2_oq_sleft #(parameter int LGR = 0) (
  input  logic       clk, rst,
  input  logic       mf_wreq, rq_valid, rq_ready,
  input  logic       wd_valid, wd_ready,
  input  logic [9:0] wcount,
  output logic       sleft_nz, sleft_eq1, sleft_done
);
  logic [9:0] sleft;
  logic       sl_lo_z, sl_mid_z;
  wire wreq_fire = mf_wreq & rq_valid & rq_ready;
  wire pop       = wd_valid & wd_ready;
  wire [9:0] sl_ld = wcount << LGR;

  always_ff @(posedge clk) begin
    if (rst) begin
      sleft <= 10'd0; sl_lo_z <= 1'b0; sl_mid_z <= 1'b0;
      sleft_nz <= 1'b0; sleft_eq1 <= 1'b0; sleft_done <= 1'b1;
    end else begin
      if (wreq_fire) begin
        sleft      <= sl_ld;
        sl_lo_z    <= ~(|sl_ld[2:0]);
        sl_mid_z   <= ~(|sl_ld[5:0]);
        sleft_nz   <= 1'b1;
        sleft_eq1  <= (LGR == 0) & (wcount == 10'd1);
        sleft_done <= 1'b0;
      end
      if (pop) begin
        sleft[2:0] <= sleft[2:0] - 3'd1;
        if (sl_lo_z)  sleft[5:3] <= sleft[5:3] - 3'd1;
        if (sl_mid_z) sleft[9:6] <= sleft[9:6] - 4'd1;
        sl_lo_z    <= (sleft[2:0] == 3'd1);
        sl_mid_z   <= (sleft[5:0] == 6'd1);
        sleft_nz   <= ~sleft_eq1;
        sleft_eq1  <= (sleft == 10'd2);
        sleft_done <= sleft_eq1;
      end
    end
  end
endmodule

module gemm2_oq_tot (
  input  logic       clk, rst,
  input  logic       ro_out_v,
  input  logic [1:0] ro_out_q,
  input  logic       wleft_nz, wd_valid, wd_ready,
  output logic       tot_lt4
);
  logic [2:0] tot;
  wire pack_wr     = ro_out_v & (ro_out_q == 2'd3);
  wire issue       = wleft_nz & tot_lt4 & ~pack_wr;
  wire pop         = wd_valid & wd_ready;
  wire [2:0] tot_n = tot + {2'd0, issue} - {2'd0, pop};
  always_ff @(posedge clk) begin
    if (rst) begin tot <= 3'd0; tot_lt4 <= 1'b1; end
    else     begin tot <= tot_n; tot_lt4 <= ~tot_n[2]; end
  end
endmodule

module gemm2_oq_q (
  input  logic       clk, rst,
  input  logic       mf_wreq, rq_valid, rq_ready,
  input  logic       rb_rd, wd_ready,
  input  logic       sleft_nz, sleft_eq1,
  output logic       wd_valid, cap, qn_nz,
  output logic [2:0] qn
);
  wire wreq_fire   = mf_wreq & rq_valid & rq_ready;
  wire pop         = wd_valid & wd_ready;
  wire [2:0] qn_n  = qn + {2'd0, cap} - {2'd0, pop};
  wire sleft_nx_nz = wreq_fire | (sleft_nz & ~(pop & sleft_eq1));
  always_ff @(posedge clk) begin
    if (rst) begin
      qn <= 3'd0; qn_nz <= 1'b0; cap <= 1'b0; wd_valid <= 1'b0;
    end else begin
      cap      <= rb_rd;
      qn       <= qn_n;
      qn_nz    <= |qn_n;
      wd_valid <= sleft_nx_nz & (|qn_n);
    end
  end
endmodule

module gemm2_outq_ctrl #(parameter int LGR = 0) (
  input  logic       clk, rst,
  input  logic       st_idle, mf_wreq,
  input  logic       job_valid, job_ready,
  input  logic       rq_valid, rq_ready,
  input  logic       ro_out_v,
  input  logic [1:0] ro_out_q,
  input  logic       wgo, wone, pad_go, wd_ready, hpack,
  output logic [8:0] sp_w,
  output logic       rb_wr, rb_rd,
  output logic [8:0] rb_addr,
  output logic       wd_valid,
  output logic [9:0] wcount,
  output logic [2:0] qn,
  output logic       cap,
  output logic       occ_has_row,
  output logic       occ_nz,
  output logic       qn_nz,
  output logic       sleft_done
);
  logic [9:0] rows;
  logic       wleft_nz, tot_lt4, sleft_nz, sleft_eq1;
  gemm2_oq_occ #(.LGR(LGR)) u_occ (
    .clk(clk), .rst(rst), .st_idle(st_idle), .job_valid(job_valid), .job_ready(job_ready),
    .ro_out_v(ro_out_v), .ro_out_q(ro_out_q), .wgo(wgo), .wone(wone), .pad_go(pad_go),
    .rows(rows), .occ_has_row(occ_has_row), .occ_nz(occ_nz));
  gemm2_oq_wcnt #(.LGR(LGR)) u_wc (
    .clk(clk), .rst(rst), .wgo(wgo), .wone(wone), .pad_go(pad_go), .rows(rows), .wcount(wcount));
  gemm2_oq_sp u_sp (
    .clk(clk), .rst(rst), .st_idle(st_idle), .job_valid(job_valid), .job_ready(job_ready),
    .ro_out_v(ro_out_v), .ro_out_q(ro_out_q), .hpack(hpack), .wleft_nz(wleft_nz), .tot_lt4(tot_lt4),
    .sp_w(sp_w), .rb_wr(rb_wr), .rb_rd(rb_rd), .rb_addr(rb_addr));
  gemm2_oq_wl #(.LGR(LGR)) u_wl (
    .clk(clk), .rst(rst), .wgo(wgo), .wone(wone), .pad_go(pad_go), .tot_lt4(tot_lt4),
    .ro_out_v(ro_out_v), .ro_out_q(ro_out_q), .rows(rows), .wleft_nz(wleft_nz));
  gemm2_oq_sleft #(.LGR(LGR)) u_sl (
    .clk(clk), .rst(rst), .mf_wreq(mf_wreq), .rq_valid(rq_valid), .rq_ready(rq_ready),
    .wd_valid(wd_valid), .wd_ready(wd_ready), .wcount(wcount),
    .sleft_nz(sleft_nz), .sleft_eq1(sleft_eq1), .sleft_done(sleft_done));
  gemm2_oq_tot u_tot (
    .clk(clk), .rst(rst), .ro_out_v(ro_out_v), .ro_out_q(ro_out_q),
    .wleft_nz(wleft_nz), .wd_valid(wd_valid), .wd_ready(wd_ready), .tot_lt4(tot_lt4));
  gemm2_oq_q u_q (
    .clk(clk), .rst(rst), .mf_wreq(mf_wreq), .rq_valid(rq_valid), .rq_ready(rq_ready),
    .rb_rd(rb_rd), .wd_ready(wd_ready), .sleft_nz(sleft_nz), .sleft_eq1(sleft_eq1),
    .wd_valid(wd_valid), .cap(cap), .qn_nz(qn_nz), .qn(qn));
endmodule

module gemm2_rv_sub (
  input  logic       clk, rst,
  input  logic       st_ro, ro_go,
  output logic [1:0] rq_sub,
  output logic       rq_sub3
);
  always_ff @(posedge clk) begin
    if (rst) begin rq_sub <= 2'd0; rq_sub3 <= 1'b0; end
    else begin
      if (ro_go) begin rq_sub <= 2'd0; rq_sub3 <= 1'b0; end
      if (st_ro) begin
        if (rq_sub3) begin rq_sub <= 2'd0; rq_sub3 <= 1'b0; end
        else         begin rq_sub <= rq_sub + 2'd1; rq_sub3 <= (rq_sub == 2'd2); end
      end
    end
  end
endmodule

module gemm2_rv_lo (
  input  logic       clk, rst,
  input  logic       st_tile, st_run, st_ro, ro_go,
  input  logic       sh_full, go_ok,
  input  logic       rq_sub3, rv_last,
  output logic [3:0] rv_lo,
  output logic       rv_carry
);
  wire start_pass = st_tile & sh_full & go_ok;
  wire do_inc     = st_run | (st_ro & rq_sub3 & ~rv_last);
  always_ff @(posedge clk) begin
    if (rst) begin rv_lo <= 4'd0; rv_carry <= 1'b0; end
    else begin
      if (start_pass) begin rv_lo <= 4'd1; rv_carry <= 1'b0; end
      if (ro_go)      begin rv_lo <= 4'd0; rv_carry <= 1'b0; end
      if (do_inc)     begin rv_lo <= rv_lo + 4'd1; rv_carry <= (rv_lo == 4'hE); end
    end
  end
endmodule

module gemm2_mfsm (
  input  logic       clk, rst,
  input  logic       st_idle, st_pro_x, st_pro_w, st_tile, st_run, st_wait_pf, newtile, st_rfl,
  input  logic       job_valid, job_ready, a_busy, rq_valid, rq_ready,
  input  logic       rd_valid, rd_ready, rx_rem_eq1, oq_sleft_done,
  input  logic       s_rdy, rfl_rdy, rfl_rdy3, ctx_end, oq_occ_has_row, pad_go,
  input  logic       mb_last, a_rem_eq_cnt, k_has_p2, c_ns, c_hid, k_cur_z,
  input  logic [4:0] n_eb_m1,
  output logic       mf_idle, mf_req_x, mf_rx_x, mf_req_w, mf_rx_w, mf_wreq, mf_wtx,
  output logic       pf_x, pf_w, pf_done, pro_x_done, adv_q, adv_ch, wgo, wone
);
  logic slot, sw, advp, nk, nt, rf_q, sl_q, sn_q;   // nk/nt: next fetch kind, registered (stable long before each event)
  wire launch_x     = mf_idle & ~a_busy & (pf_x | (st_pro_x & ~pro_x_done));
  wire launch_w     = mf_idle & ~a_busy & (pf_w | (st_pro_x &  pro_x_done));
  wire launch_pro_w = st_pro_x & mf_idle & ~a_busy & pro_x_done;
  wire rd_last      = rd_valid & rd_ready & rx_rem_eq1;
  wire rfl_wr       = rf_q & mf_idle & ~a_busy;   // a cycle after the ofsm's rfl_go
  wire eb_z         = ~(|n_eb_m1);
  wire tsf          = st_pro_w & mf_idle;
  wire pfs          = st_wait_pf & pf_done & mf_idle;
  wire evt          = tsf | pfs;
  wire s_wr         = sl_q & mf_idle & ~a_busy;          // slot with a row (mf_idle drops after it)
  wire s_no         = sn_q & slot & mf_idle & ~a_busy;   // slot without a row

  always_ff @(posedge clk) begin
    if (rst) begin
      pf_x <= 1'b0; pf_w <= 1'b0; pf_done <= 1'b0; slot <= 1'b0; sw <= 1'b0; advp <= 1'b0;
      mf_idle <= 1'b1; mf_req_x <= 1'b0; mf_rx_x <= 1'b0; mf_req_w <= 1'b0;
      mf_rx_w <= 1'b0; mf_wreq <= 1'b0; mf_wtx <= 1'b0;
      pro_x_done <= 1'b0; adv_q <= 1'b0; adv_ch <= 1'b0; wgo <= 1'b0; wone <= 1'b0;
      rf_q <= 1'b0; sl_q <= 1'b0; sn_q <= 1'b0; nk <= 1'b0; nt <= 1'b0;
    end else begin
      rf_q  <= st_rfl & (ctx_end & oq_occ_has_row ? rfl_rdy3 : rfl_rdy) & (oq_occ_has_row | pad_go);
      sl_q  <= slot & s_rdy &  oq_occ_has_row & ~c_ns & ~(c_hid & k_cur_z);
      sn_q  <= slot & (c_ns | (c_hid & k_cur_z) | (s_rdy & ~oq_occ_has_row));
      nk    <= (st_pro_w | newtile) ? ~eb_z : k_has_p2;
      nt    <= ~(mb_last & a_rem_eq_cnt);
      wgo   <= rfl_wr | s_wr;
      wone  <= s_wr;
      adv_q <= 1'b0;
      if (launch_x) begin mf_idle <= 1'b0; mf_req_x <= 1'b1; end
      if (launch_w) begin mf_idle <= 1'b0; mf_req_w <= 1'b1; end
      if (mf_req_x & rq_valid & rq_ready) begin mf_req_x <= 1'b0; mf_rx_x <= 1'b1; end
      if (mf_rx_x & rd_last) begin
        mf_rx_x <= 1'b0; mf_idle <= 1'b1;
        if (pf_x) begin pf_x <= 1'b0; pf_w <= 1'b1; end
        else      pro_x_done <= 1'b1;
      end
      if (mf_req_w & rq_valid & rq_ready) begin mf_req_w <= 1'b0; mf_rx_w <= 1'b1; end
      if (mf_rx_w & rd_last) begin
        mf_rx_w <= 1'b0; mf_idle <= 1'b1;
        if (pf_w) begin pf_w <= 1'b0; slot <= 1'b1; end
      end
      if (rfl_wr | s_wr)                 begin mf_idle <= 1'b0; mf_wreq <= 1'b1; end
      if (mf_wreq & rq_valid & rq_ready) begin mf_wreq <= 1'b0; mf_wtx  <= 1'b1; end
      if (mf_wtx & oq_sleft_done)        begin mf_wtx  <= 1'b0; mf_idle <= 1'b1; end

      if (s_wr) begin slot <= 1'b0; sw <= 1'b1; end
      if (s_no) begin slot <= 1'b0; pf_done <= 1'b1; end
      if (sw & mf_idle & ~a_busy) begin sw <= 1'b0; pf_done <= 1'b1; end
      if (evt) begin
        pf_done <= 1'b0;
        if (nk)      pf_x <= 1'b1;
        else if (nt) begin advp <= 1'b1; adv_ch <= mb_last; end
        else         slot <= 1'b1;
      end
      if (advp & ~a_busy) begin advp <= 1'b0; adv_q <= 1'b1; end
      if (adv_q) pf_x <= 1'b1;

      if (st_idle & job_valid & job_ready) begin
        pro_x_done <= 1'b0; pf_x <= 1'b0; pf_w <= 1'b0; pf_done <= 1'b0; slot <= 1'b0; sw <= 1'b0; advp <= 1'b0;
      end
      if (launch_pro_w) pro_x_done <= 1'b0;
    end
  end
endmodule

module gemm2_dcnt #(parameter int DRAIN = 20) (
  input  logic clk, rst,
  input  logic st_tile, st_run, st_drain, sh_full, go_ok,
  output logic dcnt_z
);
  logic [6:0] dcnt;
  logic       dc_lo_z;
  wire reload = (st_tile & sh_full & go_ok) | st_run;
  always_ff @(posedge clk) begin
    if (rst) begin
      dcnt <= 7'd0; dc_lo_z <= 1'b0; dcnt_z <= 1'b0;
    end else begin
      if (reload) begin
        dcnt    <= 7'(DRAIN);
        dc_lo_z <= ~(|(7'(DRAIN) & 7'd7));
        dcnt_z  <= 1'b0;
      end
      if (st_drain & ~dcnt_z) begin
        dcnt[2:0] <= dcnt[2:0] - 3'd1;
        if (dc_lo_z) dcnt[6:3] <= dcnt[6:3] - 4'd1;
        dc_lo_z <= (dcnt[2:0] == 3'd1);
        dcnt_z  <= (dcnt == 7'd1);
      end
    end
  end
endmodule

module gemm2_rv_pipe #(parameter int LGE = 2) (
  input  logic           clk, rst,
  input  logic           st_tile, st_run, st_ro,
  input  logic           sh_full, xcur, k_sub, k_cur_z, half_ro, a_cnt_odd,
  input  logic [2:0]     sub_cur,
  input  logic [8:0]     rv,
  input  logic [1:0]     rq_sub,
  output logic           go_ok, swap,
  output logic           xb_rd, xb_rd_b, xb_rd_h,
  output logic [7:0]     xb_rd_a,
  output logic           xb_rd_d1, xb_first_d1,
  output logic [LGE+3:0] xb_v_d1,
  output logic           r_rd,
  output logic [LGE+3:0] r_v,
  output logic [1:0]     r_q_in
);
  localparam int VW_V = LGE + 1;
  localparam int VW   = LGE + 4;
  logic          swap0, xb_first;
  logic [VW-1:0] xb_v;
  logic          x_rd_p1, x_rd_p2, x_rd_p3;
  wire start_pass = st_tile & sh_full & go_ok;
  wire do_xrd     = start_pass | st_run;

  always_ff @(posedge clk) begin
    swap        <= swap0;
    xb_rd_d1    <= xb_rd;
    xb_first_d1 <= xb_first;
    xb_v_d1     <= xb_v;
    x_rd_p1     <= xb_rd;
    x_rd_p2     <= x_rd_p1;
    x_rd_p3     <= x_rd_p2;
    go_ok       <= (~a_cnt_odd) | (~start_pass & ~st_run & ~xb_rd & ~x_rd_p1 & ~x_rd_p2 & ~x_rd_p3);
    if (rst) begin
      swap0 <= 1'b0; swap <= 1'b0;
      xb_rd <= 1'b0; xb_rd_b <= 1'b0; xb_rd_h <= 1'b0; xb_rd_a <= 8'd0;
      xb_rd_d1 <= 1'b0; xb_first <= 1'b0; xb_first_d1 <= 1'b0;
      xb_v <= '0; xb_v_d1 <= '0;
      r_rd <= 1'b0; r_v <= '0; r_q_in <= 2'd0;
    end else begin
      swap0 <= start_pass;
      xb_rd <= do_xrd;
      r_rd  <= st_ro;
      if (do_xrd) begin
        xb_rd_b  <= xcur;
        xb_rd_a  <= start_pass ? 8'd0 : rv[7:0];
        xb_rd_h  <= k_sub;
        xb_first <= k_cur_z & ~k_sub;
        xb_v     <= start_pass ? {sub_cur, {VW_V{1'b0}}} : {sub_cur, rv[VW_V-1:0]};
      end
      if (st_ro) begin
        r_v    <= {half_ro, rq_sub, rv[VW_V-1:0]};
        r_q_in <= rq_sub;
      end
    end
  end
endmodule

module gemm2_jparam #(parameter int LGE = 2) (
  input  logic       clk,
  input  logic       st_idle, job_valid, job_ready,
  input  logic [3:0] job_lgn,
  output logic [2:0] lgq,
  output logic       lgq_z,
  output logic [4:0] n_eb_m1,
  output logic [3:0] n_mb_m1
);
  wire [2:0] j_lgq = 3'(job_lgn - 4'(LGE));
  logic [4:0] j_eb_m1;
  logic [3:0] j_mb_m1;
  always_comb begin
    case (j_lgq)
      3'd0: begin j_eb_m1 = 5'd0;  j_mb_m1 = 4'd0;  end
      3'd1: begin j_eb_m1 = 5'd1;  j_mb_m1 = 4'd0;  end
      3'd2: begin j_eb_m1 = 5'd3;  j_mb_m1 = 4'd1;  end
      3'd3: begin j_eb_m1 = 5'd7;  j_mb_m1 = 4'd3;  end
      3'd4: begin j_eb_m1 = 5'd15; j_mb_m1 = 4'd7;  end
      default: begin j_eb_m1 = 5'd31; j_mb_m1 = 4'd15; end
    endcase
  end
  always_ff @(posedge clk) begin
    if (st_idle & job_valid & job_ready) begin
      lgq     <= j_lgq;
      lgq_z   <= (j_lgq == 3'd0);
      n_eb_m1 <= j_eb_m1;
      n_mb_m1 <= j_mb_m1;
    end
  end
endmodule

module gemm2_loops (
  input  logic       clk, rst,
  input  logic       st_idle, st_pro_x, st_pro_w, st_tile, st_run, st_wait_pf, newtile,
  input  logic       job_valid, job_ready, mf_idle, pf_done, sh_full, go_ok,
  input  logic       c_is1, rv_last, lgq_z, adv_q, adv_ch, ro_go, ro_h,
  input  logic [4:0] n_eb_m1,
  input  logic [3:0] n_mb_m1,
  output logic       mb_last, k_cur_z, k_last, k_has_p2, sub_last,
  output logic       k_sub, xcur, wcur, half_ro,
  output logic [2:0] sub_cur
);
  logic [4:0] k_cur;
  logic [3:0] mb;
  logic       k_last_n, k_p2_n, mb_last_n;   // next-step values, a cycle late (steps are far apart)
  wire job_init     = st_idle & job_valid & job_ready;
  wire pro_w_done   = st_pro_w & mf_idle;
  wire start_pass   = st_tile & sh_full & go_ok;
  wire sub_step     = (start_pass & c_is1) | (st_run & rv_last);
  wire has_next_sub = (~sub_last) | (~k_sub);
  wire next_ksub    = (~sub_last) ? k_sub : 1'b1;
  wire [2:0] next_sub = (~sub_last) ? (sub_cur + 3'd1) : 3'd0;
  wire pf_step      = st_wait_pf & pf_done & mf_idle;
  wire k_step       = pf_step & ~newtile;
  wire t_step       = pf_step &  newtile;

  always_ff @(posedge clk) begin
    if (rst) begin
      k_cur <= 5'd0; k_cur_z <= 1'b1; k_last <= 1'b0; k_has_p2 <= 1'b0;
      mb <= 4'd0; mb_last <= 1'b0;
      k_sub <= 1'b0; sub_cur <= 3'd0; sub_last <= 1'b0;
      xcur <= 1'b0; wcur <= 1'b0; half_ro <= 1'b0;
    end else begin
      k_last_n  <= (k_cur + 5'd1 == n_eb_m1);
      k_p2_n    <= ({1'b0, k_cur} + 6'd2 < {1'b0, n_eb_m1});
      mb_last_n <= (mb + 4'd1 == n_mb_m1);
      if (job_init) mb <= 4'd0;
      if (st_pro_x) mb_last <= (mb == n_mb_m1);
      if (pro_w_done | t_step) begin
        xcur     <= pro_w_done ? 1'b0 : ~xcur;
        wcur     <= pro_w_done ? 1'b0 : ~wcur;
        k_cur    <= 5'd0;
        k_cur_z  <= 1'b1;
        k_last   <= (n_eb_m1 == 5'd0);
        k_has_p2 <= (n_eb_m1 > 5'd1);
        k_sub    <= 1'b0;
        sub_cur  <= 3'd0;
        sub_last <= 1'b0;
      end
      if (sub_step & has_next_sub) begin
        k_sub    <= next_ksub;
        sub_cur  <= next_sub;
        sub_last <= (next_sub == (lgq_z ? 3'd3 : 3'd7));
      end
      if (k_step) begin
        xcur     <= ~xcur;
        wcur     <= ~wcur;
        k_cur    <= k_cur + 5'd1;
        k_cur_z  <= 1'b0;
        k_last   <= k_last_n;
        k_has_p2 <= k_p2_n;
        k_sub    <= 1'b0;
        sub_cur  <= 3'd0;
        sub_last <= 1'b0;
      end
      if (ro_go) half_ro <= ro_h;
      if (adv_q & ~adv_ch) begin
        mb      <= mb + 4'd1;
        mb_last <= mb_last_n;
      end
      if (adv_q & adv_ch) begin
        mb      <= 4'd0;
        mb_last <= (n_mb_m1 == 4'd0);
      end
    end
  end
endmodule

module gemm2_rqslice8 (
  input  logic       clk, rst,
  input  logic       st_pro_x, mf_idle, mf_wreq, pf_x, pf_w,
  input  logic       pro_x_done, a_busy, rq_valid, oq_qn_nz,
  input  logic [7:0] x_row_b, w_row_b, wr_row_b,
  output logic [7:0] rq_row_b
);
  wire fire_x  = mf_idle & ~a_busy & (pf_x | (st_pro_x & ~pro_x_done));
  wire fire_w  = mf_idle & ~a_busy & (pf_w | (st_pro_x &  pro_x_done));
  wire fire_wr = mf_wreq & ~rq_valid & oq_qn_nz & ~a_busy;
  always_ff @(posedge clk) begin
    if (rst) rq_row_b <= 8'd0;
    else begin
      if (fire_x)  rq_row_b <= x_row_b;
      if (fire_w)  rq_row_b <= w_row_b;
      if (fire_wr) rq_row_b <= wr_row_b;
    end
  end
endmodule

module gemm2_rqcnt5 #(parameter int LGE = 2, parameter int LGR = 0, parameter int HI = 0) (
  input  logic       clk, rst,
  input  logic       st_pro_x, mf_idle, mf_wreq, pf_x, pf_w,
  input  logic       pro_x_done, a_busy, rq_valid, oq_qn_nz, lgq_z,
  input  logic [4:0] x_cnt_h, wr_cnt_h,
  output logic [4:0] rq_cnt_h
);
  localparam int E = 1 << LGE;
  wire [9:0] wrb = lgq_z ? 10'(E >> LGR) : 10'((2 * E) >> LGR);
  wire [4:0] w_cnt_h = HI ? wrb[9:5] : wrb[4:0];
  wire fire_x  = mf_idle & ~a_busy & (pf_x | (st_pro_x & ~pro_x_done));
  wire fire_w  = mf_idle & ~a_busy & (pf_w | (st_pro_x &  pro_x_done));
  wire fire_wr = mf_wreq & ~rq_valid & oq_qn_nz & ~a_busy;
  always_ff @(posedge clk) begin
    if (rst) rq_cnt_h <= 5'd0;
    else begin
      if (fire_x)  rq_cnt_h <= x_cnt_h;
      if (fire_w)  rq_cnt_h <= w_cnt_h;
      if (fire_wr) rq_cnt_h <= wr_cnt_h;
    end
  end
endmodule

module gemm2_rqv (
  input  logic       clk, rst,
  input  logic       st_pro_x, mf_idle, mf_wreq, pf_x, pf_w,
  input  logic       pro_x_done, a_busy, oq_qn_nz, rq_ready,
  output logic       rq_valid,
  output logic       rq_write,
  output logic [1:0] rq_region
);
  wire fire_x  = mf_idle & ~a_busy & (pf_x | (st_pro_x & ~pro_x_done));
  wire fire_w  = mf_idle & ~a_busy & (pf_w | (st_pro_x &  pro_x_done));
  wire fire_wr = mf_wreq & ~rq_valid & oq_qn_nz & ~a_busy;
  always_ff @(posedge clk) begin
    if (rst) begin
      rq_valid  <= 1'b0;
      rq_write  <= 1'b0;
      rq_region <= 2'd0;
    end else begin
      if (rq_valid & rq_ready) rq_valid <= 1'b0;
      if (fire_x)  begin rq_valid <= 1'b1; rq_write <= 1'b0; rq_region <= 2'd1; end
      if (fire_w)  begin rq_valid <= 1'b1; rq_write <= 1'b0; rq_region <= 2'd0; end
      if (fire_wr) begin rq_valid <= 1'b1; rq_write <= 1'b1; rq_region <= 2'd2; end
    end
  end
endmodule

module gemm2_rqreg #(parameter int LGE = 2, parameter int LGR = 0) (
  input  logic         clk, rst,
  input  logic         st_pro_x, mf_idle, mf_wreq, pf_x, pf_w,
  input  logic         pro_x_done, a_busy, oq_qn_nz, rq_ready,
  input  logic [31:0]  a_x_row, a_w_row, a_wrow,
  input  logic [9:0]   a_nx_rows, oq_wcount,
  input  logic         lgq_z,
  output logic         rq_valid,
  output gemm2_pkg::rq_t rq
);
  logic       rq_write;
  logic [1:0] rq_region;
  logic [9:0] rq_count;
  logic [31:0] rq_row;
  gemm2_rqv u_v (
    .clk(clk), .rst(rst), .st_pro_x(st_pro_x), .mf_idle(mf_idle), .mf_wreq(mf_wreq),
    .pf_x(pf_x), .pf_w(pf_w), .pro_x_done(pro_x_done), .a_busy(a_busy),
    .oq_qn_nz(oq_qn_nz), .rq_ready(rq_ready),
    .rq_valid(rq_valid), .rq_write(rq_write), .rq_region(rq_region));
  gemm2_rqcnt5 #(.LGE(LGE), .LGR(LGR), .HI(0)) u_c0 (
    .clk(clk), .rst(rst), .st_pro_x(st_pro_x), .mf_idle(mf_idle), .mf_wreq(mf_wreq),
    .pf_x(pf_x), .pf_w(pf_w), .pro_x_done(pro_x_done), .a_busy(a_busy),
    .rq_valid(rq_valid), .oq_qn_nz(oq_qn_nz), .lgq_z(lgq_z),
    .x_cnt_h(a_nx_rows[4:0]), .wr_cnt_h(oq_wcount[4:0]), .rq_cnt_h(rq_count[4:0]));
  gemm2_rqcnt5 #(.LGE(LGE), .LGR(LGR), .HI(1)) u_c1 (
    .clk(clk), .rst(rst), .st_pro_x(st_pro_x), .mf_idle(mf_idle), .mf_wreq(mf_wreq),
    .pf_x(pf_x), .pf_w(pf_w), .pro_x_done(pro_x_done), .a_busy(a_busy),
    .rq_valid(rq_valid), .oq_qn_nz(oq_qn_nz), .lgq_z(lgq_z),
    .x_cnt_h(a_nx_rows[9:5]), .wr_cnt_h(oq_wcount[9:5]), .rq_cnt_h(rq_count[9:5]));
  for (genvar b = 0; b < 4; b++) begin : g_b
    gemm2_rqslice8 u_r (
      .clk(clk), .rst(rst), .st_pro_x(st_pro_x), .mf_idle(mf_idle), .mf_wreq(mf_wreq),
      .pf_x(pf_x), .pf_w(pf_w), .pro_x_done(pro_x_done), .a_busy(a_busy),
      .rq_valid(rq_valid), .oq_qn_nz(oq_qn_nz),
      .x_row_b(a_x_row[8*b +: 8]), .w_row_b(a_w_row[8*b +: 8]), .wr_row_b(a_wrow[8*b +: 8]),
      .rq_row_b(rq_row[8*b +: 8]));
  end
  assign rq = {rq_write, rq_region, rq_row, 22'd0, rq_count};
endmodule

module gemm2_sbmux8 (
  input  logic       clk,
  input  logic       rd_bank, rd_half,
  input  logic [7:0] d0l, d1l, d0h, d1h,
  output logic [7:0] q
);
  logic rb_q, rh_q;
  wire [7:0] s0 = rh_q ? d0h : d0l;
  wire [7:0] s1 = rh_q ? d1h : d1l;
  always_ff @(posedge clk) begin
    rb_q <= rd_bank;
    rh_q <= rd_half;
    q    <= rb_q ? s1 : s0;
  end
endmodule

module gemm2_sbslice32 (
  input  logic        clk,
  input  logic        wr_bank, wr_en,
  input  logic [7:0]  wr_addr,
  input  logic [63:0] wr_data,
  input  logic        rd_bank, rd_en,
  input  logic [7:0]  rd_addr,
  input  logic        rd_half,
  output logic [31:0] q
);
  logic [63:0] wd_q, d0, d1;
  wire w0 = wr_en & ~wr_bank;
  wire w1 = wr_en &  wr_bank;
  wire r0 = rd_en & ~rd_bank;
  wire r1 = rd_en &  rd_bank;
  wire [7:0] a0 = w0 ? wr_addr : rd_addr;
  wire [7:0] a1 = w1 ? wr_addr : rd_addr;
  srambank_64x4x64_6t122 b0 (
    .clk(clk), .ADDRESS(a0), .wd(wd_q), .banksel(r0 | w0), .read(r0 & ~w0), .write(w0), .dataout(d0));
  srambank_64x4x64_6t122 b1 (
    .clk(clk), .ADDRESS(a1), .wd(wd_q), .banksel(r1 | w1), .read(r1 & ~w1), .write(w1), .dataout(d1));
  always_ff @(posedge clk) wd_q <= wr_data;
  for (genvar g = 0; g < 4; g++) begin : g_q
    gemm2_sbmux8 u (
      .clk(clk), .rd_bank(rd_bank), .rd_half(rd_half),
      .d0l(d0[8*g +: 8]),      .d1l(d1[8*g +: 8]),
      .d0h(d0[32 + 8*g +: 8]), .d1h(d1[32 + 8*g +: 8]),
      .q(q[8*g +: 8]));
  end
endmodule

module gemm2_sbslice64 (
  input  logic        clk,
  input  logic        wr_bank, wr_en,
  input  logic [7:0]  wr_addr,
  input  logic [63:0] wd_lo, wd_hi,
  input  logic        rd_bank, rd_en,
  input  logic [7:0]  rd_addr,
  input  logic        rd_half,
  output logic [63:0] q
);
  logic [63:0] wdl_q, wdh_q, d0l, d1l, d0h, d1h;
  wire w0 = wr_en & ~wr_bank;
  wire w1 = wr_en &  wr_bank;
  wire r0 = rd_en & ~rd_bank;
  wire r1 = rd_en &  rd_bank;
  wire [7:0] a0 = w0 ? wr_addr : rd_addr;
  wire [7:0] a1 = w1 ? wr_addr : rd_addr;
  srambank_64x4x64_6t122 b0l (.clk(clk), .ADDRESS(a0), .wd(wdl_q), .banksel(r0 | w0), .read(r0 & ~w0), .write(w0), .dataout(d0l));
  srambank_64x4x64_6t122 b1l (.clk(clk), .ADDRESS(a1), .wd(wdl_q), .banksel(r1 | w1), .read(r1 & ~w1), .write(w1), .dataout(d1l));
  srambank_64x4x64_6t122 b0h (.clk(clk), .ADDRESS(a0), .wd(wdh_q), .banksel(r0 | w0), .read(r0 & ~w0), .write(w0), .dataout(d0h));
  srambank_64x4x64_6t122 b1h (.clk(clk), .ADDRESS(a1), .wd(wdh_q), .banksel(r1 | w1), .read(r1 & ~w1), .write(w1), .dataout(d1h));
  always_ff @(posedge clk) begin
    wdl_q <= wd_lo;
    wdh_q <= wd_hi;
  end
  for (genvar g = 0; g < 8; g++) begin : g_q
    gemm2_sbmux8 u (
      .clk(clk), .rd_bank(rd_bank), .rd_half(rd_half),
      .d0l(d0l[8*g +: 8]), .d1l(d1l[8*g +: 8]),
      .d0h(d0h[8*g +: 8]), .d1h(d1h[8*g +: 8]),
      .q(q[8*g +: 8]));
  end
endmodule

module gemm2_stripbuf #(parameter int LGE = 2) (
  input  logic                     clk,
  input  logic                     wr_bank,
  input  logic                     wr_en,
  input  logic [7:0]               wr_addr,
  input  logic [16*(1<<LGE)-1:0]   wr_data,
  input  logic                     rd_bank,
  input  logic                     rd_en,
  input  logic [7:0]               rd_addr,
  input  logic                     rd_half,
  output logic [8*(1<<LGE)-1:0]    q
);
  localparam int E  = 1 << LGE;
  localparam int CW = 8 * E;
  localparam int NS = E / 4;
  if (NS == 1) begin : g_s32
    gemm2_sbslice32 u (
      .clk(clk), .wr_bank(wr_bank), .wr_en(wr_en), .wr_addr(wr_addr), .wr_data(wr_data),
      .rd_bank(rd_bank), .rd_en(rd_en), .rd_addr(rd_addr), .rd_half(rd_half), .q(q));
  end else begin : g_s64
    for (genvar k = 0; k < NS / 2; k++) begin : g_sl
      gemm2_sbslice64 u (
        .clk(clk), .wr_bank(wr_bank), .wr_en(wr_en), .wr_addr(wr_addr),
        .wd_lo(wr_data[64*k +: 64]), .wd_hi(wr_data[CW + 64*k +: 64]),
        .rd_bank(rd_bank), .rd_en(rd_en), .rd_addr(rd_addr), .rd_half(rd_half),
        .q(q[64*k +: 64]));
    end
  end
endmodule

module gemm2_rowf #(parameter int LGE_C = 1, parameter int SW = 34, parameter int VW = 6,
                    parameter int NS_C = 1, parameter int S_PAD = 0) (
  input  logic                          clk,
  input  logic                          rst,
  input  logic                          ld,
  input  logic [34*(1<<(LGE_C-1))-1:0]  dw_d,
  input  logic                          cld,
  input  logic [SW-1:0]                 cw_d,
  input  logic [(1<<(LGE_C-1))-1:0]     swap_in,
  input  logic [18*(1<<(LGE_C-1))-1:0]  ablo_in,
  input  logic [16*(1<<(LGE_C-1))-1:0]  abhi_in,
  input  logic [SW-1:0]                 cx_in,
  input  logic                          a_rd, a_first,
  input  logic [VW-1:0]                 a_v,
  input  logic                          r_rd,
  input  logic [VW-1:0]                 r_v,
  input  logic [15:0]                   mul,
  input  logic [5:0]                    shift,
  input  logic [15:0]                   zp, lo, hi,
  output logic [(1<<(LGE_C-1))-1:0]     swap_out,
  output logic [18*(1<<(LGE_C-1))-1:0]  ablo_out,
  output logic [16*(1<<(LGE_C-1))-1:0]  abhi_out,
  output logic [SW-1:0]                 cx_out,
  output logic                          a_rd_o, a_first_o,
  output logic [VW-1:0]                 a_v_o,
  output logic [15:0]                   mul_o,
  output logic [5:0]                    shift_o,
  output logic [15:0]                   zp_o, lo_o, hi_o,
  output logic [15:0]                   y
);
  localparam int H   = 1 << (LGE_C - 1);
  localparam int S_C = H / NS_C;

  logic                swap0_d1, swap0_d2, swap0_d3, swap0_d4;
  logic [SW-1:0]       cw_sh, cw_act;
  logic [SW*(H+1)-1:0] s0, s1;
  assign s0[SW-1:0] = cw_act;
  assign s1[SW-1:0] = '0;

  logic [NS_C-1:0] ld_cg;
  assign ld_cg[0] = ld;
  if (NS_C == 2) begin : g_ldh2
    logic ld_sr;
    always_ff @(posedge clk) ld_sr <= rst ? 1'b0 : ld;
    assign ld_cg[1] = ld_sr;
  end else if (NS_C > 2) begin : g_ldhn
    logic [NS_C-2:0] ld_sr;
    always_ff @(posedge clk) ld_sr <= rst ? '0 : {ld_sr[NS_C-3:0], ld};
    assign ld_cg[NS_C-1:1] = ld_sr;
  end

  for (genvar t = 0; t < H; t++) begin : g_cell
    gemm_cell_stagger_5s #(.SW(SW)) u (
      .clk(clk), .ld(ld_cg[t / S_C]), .dw_d(dw_d[34*t +: 34]), .swap_in(swap_in[t]),
      .alo_in(ablo_in[18*t +: 9]), .blo_in(ablo_in[18*t + 9 +: 9]),
      .ahi_in(abhi_in[16*t +: 8]), .bhi_in(abhi_in[16*t + 8 +: 8]),
      .s0_in(s0[SW*t +: SW]), .s1_in(s1[SW*t +: SW]),
      .swap_out(swap_out[t]),
      .alo_out(ablo_out[18*t +: 9]), .blo_out(ablo_out[18*t + 9 +: 9]),
      .ahi_out(abhi_out[16*t +: 8]), .bhi_out(abhi_out[16*t + 8 +: 8]),
      .s0_out(s0[SW*(t+1) +: SW]), .s1_out(s1[SW*(t+1) +: SW]));
  end

  logic [SW-1:0] se0, se1;
  if (S_PAD == 0) begin : g_sp0
    assign se0 = s0[SW*H +: SW];
    assign se1 = s1[SW*H +: SW];
  end else if (S_PAD == 1) begin : g_sp1
    logic [SW-1:0] d0_p, d1_p;
    always_ff @(posedge clk) begin d0_p <= s0[SW*H +: SW]; d1_p <= s1[SW*H +: SW]; end
    assign se0 = d0_p;
    assign se1 = d1_p;
  end else begin : g_spn
    logic [SW*S_PAD-1:0] d0_p, d1_p;
    always_ff @(posedge clk) begin
      d0_p <= {d0_p[SW*(S_PAD-1)-1:0], s0[SW*H +: SW]};
      d1_p <= {d1_p[SW*(S_PAD-1)-1:0], s1[SW*H +: SW]};
    end
    assign se0 = d0_p[SW*(S_PAD-1) +: SW];
    assign se1 = d1_p[SW*(S_PAD-1) +: SW];
  end

  logic [SW-1:0] nc, cs_s_q, cs_c_q, ip_r;
  assign nc = ~cx_in;
  gemm_cpa39 #(.SW(SW)) u_ipcpa (.clk(clk), .a(cs_s_q), .b(cs_c_q), .cin_in(1'b1), .sum_o(ip_r));

  logic          r_sel;
  logic [1:0]    rd_oh_lo, rd_oh_hi;
  logic          wr_en_d1, wr_en_d2, wr_en_d3, wr0_q, wr1_q;
  logic [VW-1:0] wr_v_d1, wr_v_d2, wr_v_d3, wr_v_q;
  logic [47:0]   d0, d1, wd_c, wd_d1, wd_q, rd_d;
  logic [38:0]   u0_q;
  logic [43:0]   u1_q;
  logic [3:0]    c_q;
  logic [4:0]    s1_l0, s1_l1, s1_l2, s1_l3;
  logic [2:0]    s1_l4;
  logic [19:0]   s1_u0h, s1_u1h;
  logic          s1_s38;
  logic [5:0]    s1_u1t;
  logic          rd0, rd1, wr0, wr1;
  logic [9:0]    ad0, ad1, a_addr, r_addr, w_addr;
  assign a_addr = 10'(a_v[VW-1:1]);
  assign r_addr = 10'(r_v[VW-1:1]);
  assign w_addr = 10'(wr_v_q[VW-1:1]);
  assign wr0 = wr0_q;
  assign wr1 = wr1_q;
  assign rd0 = (a_rd & ~a_v[0]) | (r_rd & ~r_v[0]);
  assign rd1 = (a_rd &  a_v[0]) | (r_rd &  r_v[0]);
  assign ad0 = wr0 ? w_addr : a_rd ? a_addr : r_addr;
  assign ad1 = wr1 ? w_addr : a_rd ? a_addr : r_addr;
  assign rd_d[23:0]  = ({24{rd_oh_lo[0]}} & d0[23:0])  | ({24{rd_oh_lo[1]}} & d1[23:0]);
  assign rd_d[47:24] = ({24{rd_oh_hi[0]}} & d0[47:24]) | ({24{rd_oh_hi[1]}} & d1[47:24]);

  wire [2:0] a0_l = {1'b0, u0_q[1:0]}   + {1'b0, u1_q[1:0]};
  wire [2:0] a0_h0 = {1'b0, u0_q[3:2]}  + {1'b0, u1_q[3:2]}; wire [2:0] a0_h1 = {1'b0, u0_q[3:2]}  + {1'b0, u1_q[3:2]}  + 3'd1;
  wire [4:0] l0_st1 = {a0_l[2] ? a0_h1 : a0_h0, a0_l[1:0]};

  wire [2:0] a1_l0 = {1'b0, u0_q[10:9]} + {1'b0, u1_q[10:9]}; wire [2:0] a1_l1 = {1'b0, u0_q[10:9]} + {1'b0, u1_q[10:9]} + 3'd1;
  wire [2:0] a1_l  = c_q[0] ? a1_l1 : a1_l0;
  wire [2:0] a1_h0 = {1'b0, u0_q[12:11]}+ {1'b0, u1_q[12:11]}; wire [2:0] a1_h1 = {1'b0, u0_q[12:11]}+ {1'b0, u1_q[12:11]} + 3'd1;
  wire [4:0] l1_st1 = {a1_l[2] ? a1_h1 : a1_h0, a1_l[1:0]};

  wire [2:0] a2_l0 = {1'b0, u0_q[19:18]}+ {1'b0, u1_q[19:18]}; wire [2:0] a2_l1 = {1'b0, u0_q[19:18]}+ {1'b0, u1_q[19:18]} + 3'd1;
  wire [2:0] a2_l  = c_q[1] ? a2_l1 : a2_l0;
  wire [2:0] a2_h0 = {1'b0, u0_q[21:20]}+ {1'b0, u1_q[21:20]}; wire [2:0] a2_h1 = {1'b0, u0_q[21:20]}+ {1'b0, u1_q[21:20]} + 3'd1;
  wire [4:0] l2_st1 = {a2_l[2] ? a2_h1 : a2_h0, a2_l[1:0]};

  wire [2:0] a3_l0 = {1'b0, u0_q[28:27]}+ {1'b0, u1_q[28:27]}; wire [2:0] a3_l1 = {1'b0, u0_q[28:27]}+ {1'b0, u1_q[28:27]} + 3'd1;
  wire [2:0] a3_l  = c_q[2] ? a3_l1 : a3_l0;
  wire [2:0] a3_h0 = {1'b0, u0_q[30:29]}+ {1'b0, u1_q[30:29]}; wire [2:0] a3_h1 = {1'b0, u0_q[30:29]}+ {1'b0, u1_q[30:29]} + 3'd1;
  wire [4:0] l3_st1 = {a3_l[2] ? a3_h1 : a3_h0, a3_l[1:0]};

  wire [2:0] a4_l0 = {1'b0, u0_q[37:36]}+ {1'b0, u1_q[37:36]}; wire [2:0] a4_l1 = {1'b0, u0_q[37:36]}+ {1'b0, u1_q[37:36]} + 3'd1;
  wire [2:0] l4_st1 = c_q[3] ? a4_l1 : a4_l0;

  wire [2:0] b0_l0 = {1'b0, s1_u0h[1:0]}  + {1'b0, s1_u1h[1:0]};  wire [2:0] b0_l1 = {1'b0, s1_u0h[1:0]}  + {1'b0, s1_u1h[1:0]}  + 3'd1;
  wire [2:0] b0_l  = s1_l0[4] ? b0_l1 : b0_l0;
  wire [3:0] b0_h0 = {1'b0, s1_u0h[4:2]}  + {1'b0, s1_u1h[4:2]};  wire [3:0] b0_h1 = {1'b0, s1_u0h[4:2]}  + {1'b0, s1_u1h[4:2]}  + 4'd1;
  wire [9:0] lm0   = {b0_l[2] ? b0_h1 : b0_h0, b0_l[1:0], s1_l0[3:0]};

  wire [2:0] b1_l0 = {1'b0, s1_u0h[6:5]}  + {1'b0, s1_u1h[6:5]};  wire [2:0] b1_l1 = {1'b0, s1_u0h[6:5]}  + {1'b0, s1_u1h[6:5]}  + 3'd1;
  wire [2:0] b1_l  = s1_l1[4] ? b1_l1 : b1_l0;
  wire [3:0] b1_h0 = {1'b0, s1_u0h[9:7]}  + {1'b0, s1_u1h[9:7]};  wire [3:0] b1_h1 = {1'b0, s1_u0h[9:7]}  + {1'b0, s1_u1h[9:7]}  + 4'd1;
  wire [9:0] lm1   = {b1_l[2] ? b1_h1 : b1_h0, b1_l[1:0], s1_l1[3:0]};

  wire [2:0] b2_l0 = {1'b0, s1_u0h[11:10]}+ {1'b0, s1_u1h[11:10]}; wire [2:0] b2_l1 = {1'b0, s1_u0h[11:10]}+ {1'b0, s1_u1h[11:10]} + 3'd1;
  wire [2:0] b2_l  = s1_l2[4] ? b2_l1 : b2_l0;
  wire [3:0] b2_h0 = {1'b0, s1_u0h[14:12]}+ {1'b0, s1_u1h[14:12]}; wire [3:0] b2_h1 = {1'b0, s1_u0h[14:12]}+ {1'b0, s1_u1h[14:12]} + 4'd1;
  wire [9:0] lm2   = {b2_l[2] ? b2_h1 : b2_h0, b2_l[1:0], s1_l2[3:0]};

  wire [2:0] b3_l0 = {1'b0, s1_u0h[16:15]}+ {1'b0, s1_u1h[16:15]}; wire [2:0] b3_l1 = {1'b0, s1_u0h[16:15]}+ {1'b0, s1_u1h[16:15]} + 3'd1;
  wire [2:0] b3_l  = s1_l3[4] ? b3_l1 : b3_l0;
  wire [3:0] b3_h0 = {1'b0, s1_u0h[19:17]}+ {1'b0, s1_u1h[19:17]}; wire [3:0] b3_h1 = {1'b0, s1_u0h[19:17]}+ {1'b0, s1_u1h[19:17]} + 4'd1;
  wire [9:0] lm3   = {b3_l[2] ? b3_h1 : b3_h0, b3_l[1:0], s1_l3[3:0]};

  wire [2:0] t_p0 = s1_u1t[2:0] + 3'd1; wire [2:0] t_p1 = s1_u1t[5:3] + 3'd1;
  wire [5:0] t_inc = {(&s1_u1t[2:0]) ? t_p1 : s1_u1t[5:3], t_p0};
  wire [2:0] t_m0 = s1_u1t[2:0] - 3'd1; wire [2:0] t_m1 = s1_u1t[5:3] - 3'd1;
  wire [5:0] t_dec = {(~|s1_u1t[2:0]) ? t_m1 : s1_u1t[5:3], t_m0};
  wire [5:0] lm4_hi = (~s1_s38 & s1_l4[2]) ? t_inc : ((s1_s38 & ~s1_l4[2]) ? t_dec : s1_u1t);
  wire [7:0] lm4    = {lm4_hi, s1_l4[1:0]};
  assign wd_c = {lm3[9], lm2[9], lm1[9], lm0[9], lm4, lm3[8:0], lm2[8:0], lm1[8:0], lm0[8:0]};

  srambank_256x4x48_6t122 m0 (.clk(clk), .ADDRESS(ad0), .wd(wd_q), .banksel(rd0 | wr0), .read(rd0 & ~wr0),
                              .write(wr0), .dataout(d0));
  srambank_256x4x48_6t122 m1 (.clk(clk), .ADDRESS(ad1), .wd(wd_q), .banksel(rd1 | wr1), .read(rd1 & ~wr1),
                              .write(wr1), .dataout(d1));

  always_ff @(posedge clk) begin
    mul_o     <= mul;
    shift_o   <= shift;
    zp_o      <= zp;
    lo_o      <= lo;
    hi_o      <= hi;
    if (cld) cw_sh <= cw_d;
    swap0_d1  <= swap_out[0];
    swap0_d2  <= swap0_d1;
    swap0_d3  <= swap0_d2;
    swap0_d4  <= swap0_d3;
    if (swap0_d4) cw_act <= cw_sh;
    cx_out    <= cx_in;
    cs_s_q    <= se0 ^ se1 ^ nc;
    cs_c_q    <= ((se0 & se1) | (se0 & nc) | (se1 & nc)) << 1;
    a_rd_o    <= a_rd;
    a_first_o <= a_first;
    a_v_o     <= a_v;
    rd_oh_lo  <= {~a_first & a_v[0], ~a_first & ~a_v[0]};
    rd_oh_hi  <= {~a_first & a_v[0], ~a_first & ~a_v[0]};
    wr_en_d1  <= a_rd_o;    wr_v_d1 <= a_v_o;
    wr_en_d2  <= wr_en_d1;  wr_v_d2 <= wr_v_d1;
    wr_en_d3  <= wr_en_d2;  wr_v_d3 <= wr_v_d2;
    wr0_q     <= wr_en_d3 & ~wr_v_d3[0];
    wr1_q     <= wr_en_d3 &  wr_v_d3[0];
    wr_v_q    <= wr_v_d3;
    u0_q      <= (SW == 39) ? ip_r[SW-1:0] : {{(39-SW){ip_r[SW-1]}}, ip_r};
    u1_q      <= rd_d[43:0];
    c_q       <= rd_d[47:44];
    s1_l0     <= l0_st1; s1_l1 <= l1_st1; s1_l2 <= l2_st1; s1_l3 <= l3_st1; s1_l4 <= l4_st1;
    s1_u0h    <= {u0_q[35:31], u0_q[26:22], u0_q[17:13], u0_q[8:4]};
    s1_u1h    <= {u1_q[35:31], u1_q[26:22], u1_q[17:13], u1_q[8:4]};
    s1_s38    <= u0_q[38];
    s1_u1t    <= u1_q[43:38];
    wd_d1     <= wd_c;
    wd_q      <= wd_d1;
    if (r_rd)      r_sel <= r_v[0];
    else if (a_rd) r_sel <= a_v[0];   // a hidden read-out: the first-contribution passes' reads
  end

  gemm_scale_n3 sc (
    .clk(clk), .d0(d0), .d1(d1), .sel(r_sel),
    .mul(mul_o), .shift(shift_o), .zp(zp_o), .lo(lo_o), .hi(hi_o), .y(y));
endmodule

module gemm2_q8 (
  input  logic       clk,
  input  logic       wd_valid, wd_ready,
  input  logic       cap,
  input  logic [2:0] qn,
  input  logic [7:0] rb_q,
  output logic [7:0] wd_data
);
  logic [7:0] q1, q2, q3;
  wire pop  = wd_valid & wd_ready;
  wire push = cap;
  wire qn0 = (qn == 3'd0);
  wire qn1 = (qn == 3'd1);
  wire qn2 = (qn == 3'd2);
  wire qn3 = (qn == 3'd3);
  wire qn4 = (qn == 3'd4);
  always_ff @(posedge clk) begin
    if (pop) begin
      wd_data <= (push & qn1) ? rb_q : q1;
      q1      <= (push & qn2) ? rb_q : q2;
      q2      <= (push & qn3) ? rb_q : q3;
      if (push & qn4) q3 <= rb_q;
    end else if (push) begin
      if (qn0) wd_data <= rb_q;
      if (qn1) q1      <= rb_q;
      if (qn2) q2      <= rb_q;
      if (qn3) q3      <= rb_q;
    end
  end
endmodule

module gemm2_pk16 #(parameter int QIDX = 0) (
  input  logic        clk,
  input  logic        ro_out_v,
  input  logic [1:0]  ro_out_q,
  input  logic [15:0] ya_in,
  output logic [15:0] rb_wd
);
  logic [15:0] pk_q;
  always_ff @(posedge clk) begin
    if (ro_out_v && (ro_out_q == 2'(QIDX))) pk_q <= ya_in;
    rb_wd <= (QIDX == 3) ? ya_in : pk_q;
  end
endmodule

module gemm2_outq_slice64 #(parameter int QIDX = 0) (
  input  logic        clk,
  input  logic        ro_out_v,
  input  logic [1:0]  ro_out_q,
  input  logic [63:0] ya_in,
  input  logic [8:0]  rb_addr,
  input  logic        rb_rd, rb_wr,
  input  logic        wd_valid, wd_ready,
  input  logic        cap,
  input  logic [2:0]  qn,
  input  logic        hw,
  input  logic [8:0]  haddr,
  input  logic [63:0] hd,
  output logic [63:0] wd_data
);
  logic [63:0] rb_wd, rb_q;
  for (genvar p = 0; p < 4; p++) begin : g_pk
    gemm2_pk16 #(.QIDX(QIDX)) upk (
      .clk(clk), .ro_out_v(ro_out_v), .ro_out_q(ro_out_q),
      .ya_in(ya_in[16*p +: 16]), .rb_wd(rb_wd[16*p +: 16]));
  end
  srambank_128x4x64_6t122 m (
    .clk(clk), .ADDRESS(hw ? haddr : rb_addr), .wd(hw ? hd : rb_wd),
    .banksel(rb_rd | rb_wr | hw), .read(rb_rd & ~rb_wr & ~hw), .write(rb_wr | hw), .dataout(rb_q));
  for (genvar g = 0; g < 8; g++) begin : g_q8
    gemm2_q8 uq (
      .clk(clk), .wd_valid(wd_valid), .wd_ready(wd_ready),
      .cap(cap), .qn(qn), .rb_q(rb_q[8*g +: 8]), .wd_data(wd_data[8*g +: 8]));
  end
endmodule

module gemm2_outq_small #(parameter int LGE = 2) (
  input  logic                      clk,
  input  logic                      ro_out_v,
  input  logic [1:0]                ro_out_q,
  input  logic [16*(1<<(LGE-2))-1:0] ya,
  input  logic [8:0]                rb_addr,
  input  logic                      rb_rd, rb_wr,
  input  logic                      wd_valid, wd_ready,
  input  logic                      cap,
  input  logic [2:0]                qn,
  output logic [16*(1<<LGE)-1:0]    wd_data
);
  localparam int E    = 1 << LGE;
  localparam int RARR = E / 4;
  localparam int MEMW = 16 * E;
  logic [16*RARR-1:0] pk0, pk1, pk2;
  logic [MEMW-1:0]    rb_wd, rb_q, q1, q2, q3;
  for (genvar k = 0; k < E / 4; k++) begin : g_sl
    srambank_128x4x64_6t122 m (
      .clk(clk), .ADDRESS(rb_addr), .wd(rb_wd[64*k +: 64]),
      .banksel(rb_rd | rb_wr), .read(rb_rd & ~rb_wr), .write(rb_wr), .dataout(rb_q[64*k +: 64]));
  end
  wire pop  = wd_valid & wd_ready;
  wire push = cap;
  always_ff @(posedge clk) begin
    if (ro_out_v) begin
      if (ro_out_q == 2'd0) pk0 <= ya;
      if (ro_out_q == 2'd1) pk1 <= ya;
      if (ro_out_q == 2'd2) pk2 <= ya;
    end
    rb_wd <= {ya, pk2, pk1, pk0};
    if (pop) begin
      wd_data <= (push && qn == 3'd1) ? rb_q : q1;
      q1      <= (push && qn == 3'd2) ? rb_q : q2;
      q2      <= (push && qn == 3'd3) ? rb_q : q3;
      if (push && qn == 3'd4) q3 <= rb_q;
    end else if (push) begin
      if (qn == 3'd0) wd_data <= rb_q;
      if (qn == 3'd1) q1      <= rb_q;
      if (qn == 3'd2) q2      <= rb_q;
      if (qn == 3'd3) q3      <= rb_q;
    end
  end
endmodule

module gemm2_outq #(parameter int LGE = 2) (
  input  logic                      clk,
  input  logic                      ro_out_v,
  input  logic [1:0]                ro_out_q,
  input  logic [16*(1<<(LGE-2))-1:0] ya,
  input  logic [8:0]                rb_addr,
  input  logic                      rb_rd, rb_wr,
  input  logic                      wd_valid, wd_ready,
  input  logic                      cap,
  input  logic [2:0]                qn,
  input  logic [4*((1<<LGE)/16 > 0 ? (1<<LGE)/16 : 1)-1:0]   hwq,
  input  logic [9*((1<<LGE)/16 > 0 ? (1<<LGE)/16 : 1)-1:0]   haddr,
  output logic [16*(1<<LGE)-1:0]    wd_data
);
  localparam int E  = 1 << LGE;
  localparam int NS = E / 4;
  logic [4*E-1:0] hd;   // the hidden read-out's aligned 4-row groups (E >= 16)
  if (NS < 4) begin : g_sm
    gemm2_outq_small #(.LGE(LGE)) u (
      .clk(clk), .ro_out_v(ro_out_v), .ro_out_q(ro_out_q), .ya(ya),
      .rb_addr(rb_addr), .rb_rd(rb_rd), .rb_wr(rb_wr),
      .wd_valid(wd_valid), .wd_ready(wd_ready), .cap(cap), .qn(qn), .wd_data(wd_data));
  end else begin : g_big
    localparam int SPQ = NS / 4;
    for (genvar g = 0; g < SPQ; g++) begin : g_dsk
      gemm2_hdsk u (.clk(clk), .y(ya[64*g +: 64]), .d(hd[64*g +: 64]));
    end
    for (genvar k = 0; k < NS; k++) begin : g_sl
      localparam int QI = k / SPQ;
      localparam int LI = k % SPQ;
      gemm2_outq_slice64 #(.QIDX(QI)) u (
        .clk(clk), .ro_out_v(ro_out_v), .ro_out_q(ro_out_q),
        .ya_in(ya[64*LI +: 64]), .rb_addr(rb_addr), .rb_rd(rb_rd), .rb_wr(rb_wr),
        .wd_valid(wd_valid), .wd_ready(wd_ready), .cap(cap), .qn(qn),
        .hw(hwq[4*LI+QI]), .haddr(haddr[9*LI +: 9]), .hd(hd[64*LI +: 64]),
        .wd_data(wd_data[64*k +: 64]));
    end
  end
endmodule

module gemm2_actl #(parameter int DL = 20, parameter int VW = 6) (
  input  logic          clk,
  input  logic          x_rd,
  input  logic          x_first,
  input  logic [VW-1:0] x_v,
  output logic          a_rd,
  output logic          a_first,
  output logic [VW-1:0] a_v
);
  localparam int W = VW + 2;
  logic [DL*W-1:0] sr;
  always_ff @(posedge clk) sr <= {sr[(DL-1)*W-1:0], x_rd, x_first, x_v};
  assign a_rd    = sr[DL*W - 1];
  assign a_first = sr[DL*W - 2];
  assign a_v     = sr[DL*W - 3 -: VW];
endmodule

module gemm2_ropipe #(parameter int TPIPE = 34) (
  input  logic       clk, rst,
  input  logic       r_rd,
  input  logic [1:0] r_q,
  input  logic       hpk1,      // a hidden read-out's ring pack, next cycle
  output logic       out_v,
  output logic [1:0] out_q,
  output logic       empty
);
  logic [TPIPE-1:0]   v_sr;
  logic [2*TPIPE-1:0] q_sr;
  wire  [TPIPE-1:0]   v_nx = {v_sr[TPIPE-2:0], r_rd};
  always_ff @(posedge clk) begin
    if (rst) begin
      v_sr  <= '0;
      empty <= 1'b1;
      out_v <= 1'b0;
    end else begin
      v_sr  <= v_nx;
      empty <= ~(|v_nx);
      out_v <= v_sr[TPIPE-2] | hpk1;     // a hidden read-out's pack shows as a read-out beat of quarter 3
    end
    q_sr <= {q_sr[2*(TPIPE-1)-1:0], r_q};
    out_q <= hpk1 ? 2'd3 : q_sr[2*(TPIPE-2) +: 2];
  end
endmodule

module gemm_jobreg (
  input  logic           clk,
  input  logic           job_valid,
  input  logic           job_ready,
  input  gemm2_pkg::job_t job,
  output logic [15:0]    mul,
  output logic [5:0]     shift,
  output logic [15:0]    zp, lo, hi
);
  always_ff @(posedge clk) begin
    if (job_valid & job_ready) begin
      mul   <= job.mul;
      shift <= job.shift;
      zp    <= job.zp;
      lo    <= job.lo;
      hi    <= job.hi;
    end
  end
endmodule

module gemm_reg #(parameter int W = 1, parameter int RST_EN = 0) (
  input  logic         clk, rst,
  input  logic [W-1:0] d,
  output logic [W-1:0] q
);
  if (RST_EN != 0) begin : g_r
    always_ff @(posedge clk) q <= rst ? '0 : d;
  end else begin : g_nr
    always_ff @(posedge clk) q <= d;
  end
endmodule

module gemm_rst_root (
  input  logic clk, rst,
  output logic q
);
  logic s0;
  always_ff @(posedge clk) begin
    s0 <= rst;
    q  <= rst | s0;
  end
endmodule

module gemm_rst_tree #(parameter int G = 4) (
  input  logic         clk, rst,
  output logic [G-1:0] rst_o
);
  localparam int M1 = (G >= 4) ? 4 : G;
  logic [M1-1:0] s1;
  for (genvar i = 0; i < M1; i++) begin : g_s1
    gemm_rst_root u (.clk(clk), .rst(rst), .q(s1[i]));
  end
  for (genvar j = 0; j < G; j++) begin : g_s2
    localparam int IDX = (j * M1) / G;
    gemm_reg #(.W(1), .RST_EN(0)) u (.clk(clk), .rst(1'b0), .d(s1[IDX]), .q(rst_o[j]));
  end
endmodule

module gemm_bcast2 #(parameter int W = 1, parameter int G = 4, parameter int RST_EN = 0) (
  input  logic           clk, rst,
  input  logic [W-1:0]   in,
  output logic [G*W-1:0] out
);
  localparam int M1 = (G >= 4) ? 4 : G;
  logic [M1*W-1:0] s1;
  for (genvar i = 0; i < M1; i++) begin : g_s1
    gemm_reg #(.W(W), .RST_EN(RST_EN)) u (.clk(clk), .rst(rst), .d(in), .q(s1[i*W +: W]));
  end
  for (genvar j = 0; j < G; j++) begin : g_s2
    localparam int IDX = (j * M1) / G;
    gemm_reg #(.W(W), .RST_EN(RST_EN)) u (.clk(clk), .rst(rst), .d(s1[IDX*W +: W]), .q(out[j*W +: W]));
  end
endmodule

module gemm_swap_bcast #(parameter int G = 1) (
  input  logic         clk, rst,
  input  logic         in,
  output logic [G-1:0] out
);
  for (genvar g = 0; g < G; g++) begin : g_l
    gemm_reg #(.W(1), .RST_EN(1)) u (.clk(clk), .rst(rst), .d(in), .q(out[g]));
  end
endmodule

module gemm_rd_root (
  input  logic       clk, rst,
  input  logic       rd_v, rd_r, b0,
  output logic [1:0] q
);
  logic tk;
  assign tk = rd_v & rd_r;
  always_ff @(posedge clk) q <= rst ? 2'b00 : {tk, b0};
endmodule

module gemm_rd_bcast #(parameter int G = 2) (
  input  logic           clk, rst,
  input  logic           rd_v, rd_r, b0,
  output logic [2*G-1:0] out
);
  localparam int M1 = (G >= 4) ? 4 : G;
  logic [2*M1-1:0] s1;
  for (genvar i = 0; i < M1; i++) begin : g_s1
    gemm_rd_root u (.clk(clk), .rst(rst), .rd_v(rd_v), .rd_r(rd_r), .b0(b0), .q(s1[2*i +: 2]));
  end
  for (genvar j = 0; j < G; j++) begin : g_s2
    localparam int IDX = (j * M1) / G;
    gemm_reg #(.W(2), .RST_EN(1)) u (.clk(clk), .rst(rst), .d(s1[2*IDX +: 2]), .q(out[2*j +: 2]));
  end
endmodule

module gemm_ldgen4 (
  input  logic       clk, rst,
  input  logic       rd_t,
  input  logic       din,
  output logic [3:0] ld,
  output logic       dout
);
  logic [3:0] oh, ld_raw, ld_d1, ld_d2;
  assign dout = oh[3];
  always_ff @(posedge clk) begin
    if (rst) begin
      oh     <= 4'd0;
      ld_raw <= 4'd0;
      ld_d1  <= 4'd0;
      ld_d2  <= 4'd0;
      ld     <= 4'd0;
    end else begin
      ld_d1 <= ld_raw;
      ld_d2 <= ld_d1;
      ld    <= ld_d2;
      if (rd_t) begin
        ld_raw <= {oh[2:0], din};
        oh     <= {oh[2:0], din};
      end else begin
        ld_raw <= 4'd0;
      end
    end
  end
endmodule

module gemm2_ldgen #(parameter int RARR = 1) (
  input  logic                               clk, rst,
  input  logic                               rd_t, beat0,
  output logic [(((RARR + 3) / 4) * 4)-1:0]  ld
);
  localparam int N4 = (RARR + 3) / 4;
  logic [N4-1:0] ch;
  for (genvar k = 0; k < N4; k++) begin : g_lg
    gemm_ldgen4 u (
      .clk(clk), .rst(rst), .rd_t(rd_t),
      .din((k == 0) ? beat0 : ch[k-1]),
      .ld(ld[4*k +: 4]), .dout(ch[k])
    );
  end
endmodule

module gemm_pipe34 #(parameter int D = 1) (
  input  logic        clk,
  input  logic [33:0] d,
  output logic [33:0] q
);
  if (D == 1) begin : g1
    always_ff @(posedge clk) q <= d;
  end else begin : gn
    logic [34*D-1:0] sr;
    always_ff @(posedge clk) sr <= {sr[34*(D-1)-1:0], d};
    assign q = sr[34*(D-1) +: 34];
  end
endmodule

module gemm_wreg34 (
  input  logic        clk,
  input  logic        rd_t,
  input  logic        beat0,
  input  logic [31:0] rd_d,
  output logic [31:0] w_u,
  output logic [33:0] dw
);
  logic [31:0] p1, p2, w_prev, wu_d1, wu_d2;
  logic [4:0]  s0_a_q, s1_a_q;
  logic [11:0] u0_a, v0_a, u1_a, v1_a; logic b0_a;
  logic [8:0]  s0_b_q, s1_b_q;
  logic [7:0]  u0_b, v0_b, u1_b, v1_b; logic b0_b;
  logic [12:0] s0_c_q, s1_c_q;
  logic [3:0]  u0_c, v0_c, u1_c, v1_c; logic b0_c;
  wire [15:0] u0 = {~p1[15], p1[14:0]};
  wire [15:0] u1 = {~p1[31], p1[30:16]};

  // 2+2 CSel per nibble
  wire [2:0] a0l = {1'b0, p2[1:0]} + {1'b0, ~w_prev[1:0]} + 3'd1;
  wire [2:0] a0h0 = {1'b0, p2[3:2]} + {1'b0, ~w_prev[3:2]}; wire [2:0] a0h1 = {1'b0, p2[3:2]} + {1'b0, ~w_prev[3:2]} + 3'd1;
  wire [4:0] sub0_a = {a0l[2] ? a0h1 : a0h0, a0l[1:0]};
  wire [2:0] a1l = {1'b0, p2[17:16]} + {1'b0, ~w_prev[17:16]} + 3'd1;
  wire [2:0] a1h0 = {1'b0, p2[19:18]} + {1'b0, ~w_prev[19:18]}; wire [2:0] a1h1 = {1'b0, p2[19:18]} + {1'b0, ~w_prev[19:18]} + 3'd1;
  wire [4:0] sub1_a = {a1l[2] ? a1h1 : a1h0, a1l[1:0]};

  wire [2:0] b0l = {1'b0, u0_a[1:0]} + {1'b0, ~v0_a[1:0]} + {2'd0, s0_a_q[4]};
  wire [2:0] b0h0 = {1'b0, u0_a[3:2]} + {1'b0, ~v0_a[3:2]}; wire [2:0] b0h1 = {1'b0, u0_a[3:2]} + {1'b0, ~v0_a[3:2]} + 3'd1;
  wire [4:0] sub0_b = {b0l[2] ? b0h1 : b0h0, b0l[1:0]};
  wire [2:0] b1l = {1'b0, u1_a[1:0]} + {1'b0, ~v1_a[1:0]} + {2'd0, s1_a_q[4]};
  wire [2:0] b1h0 = {1'b0, u1_a[3:2]} + {1'b0, ~v1_a[3:2]}; wire [2:0] b1h1 = {1'b0, u1_a[3:2]} + {1'b0, ~v1_a[3:2]} + 3'd1;
  wire [4:0] sub1_b = {b1l[2] ? b1h1 : b1h0, b1l[1:0]};

  wire [2:0] c0l = {1'b0, u0_b[1:0]} + {1'b0, ~v0_b[1:0]} + {2'd0, s0_b_q[8]};
  wire [2:0] c0h0 = {1'b0, u0_b[3:2]} + {1'b0, ~v0_b[3:2]}; wire [2:0] c0h1 = {1'b0, u0_b[3:2]} + {1'b0, ~v0_b[3:2]} + 3'd1;
  wire [4:0] sub0_c = {c0l[2] ? c0h1 : c0h0, c0l[1:0]};
  wire [2:0] c1l = {1'b0, u1_b[1:0]} + {1'b0, ~v1_b[1:0]} + {2'd0, s1_b_q[8]};
  wire [2:0] c1h0 = {1'b0, u1_b[3:2]} + {1'b0, ~v1_b[3:2]}; wire [2:0] c1h1 = {1'b0, u1_b[3:2]} + {1'b0, ~v1_b[3:2]} + 3'd1;
  wire [4:0] sub1_c = {c1l[2] ? c1h1 : c1h0, c1l[1:0]};

  wire [2:0] d0l = {1'b0, u0_c[1:0]} + {1'b0, ~v0_c[1:0]} + {2'd0, s0_c_q[12]};
  wire [2:0] d0h0 = {1'b0, u0_c[3:2]} + {1'b1, ~v0_c[3:2]}; wire [2:0] d0h1 = {1'b0, u0_c[3:2]} + {1'b1, ~v0_c[3:2]} + 3'd1;
  wire [4:0] sub0_d = {d0l[2] ? d0h1 : d0h0, d0l[1:0]};
  wire [2:0] d1l = {1'b0, u1_c[1:0]} + {1'b0, ~v1_c[1:0]} + {2'd0, s1_c_q[12]};
  wire [2:0] d1h0 = {1'b0, u1_c[3:2]} + {1'b1, ~v1_c[3:2]}; wire [2:0] d1h1 = {1'b0, u1_c[3:2]} + {1'b1, ~v1_c[3:2]} + 3'd1;
  wire [4:0] sub1_d = {d1l[2] ? d1h1 : d1h0, d1l[1:0]};

  always_ff @(posedge clk) begin
    p1     <= rd_d;
    p2     <= {u1, u0};
    if (rd_t) w_prev <= p2;
    wu_d1  <= w_prev;
    wu_d2  <= wu_d1;
    w_u    <= wu_d2;

    s0_a_q <= beat0 ? {1'b0, p2[3:0]}   : sub0_a;
    s1_a_q <= beat0 ? {1'b0, p2[19:16]} : sub1_a;
    u0_a   <= p2[15:4];  v0_a <= w_prev[15:4];
    u1_a   <= p2[31:20]; v1_a <= w_prev[31:20];
    b0_a   <= beat0;

    s0_b_q <= b0_a ? {1'b0, u0_a[3:0], s0_a_q[3:0]} : {sub0_b, s0_a_q[3:0]};
    s1_b_q <= b0_a ? {1'b0, u1_a[3:0], s1_a_q[3:0]} : {sub1_b, s1_a_q[3:0]};
    u0_b   <= u0_a[11:4]; v0_b <= v0_a[11:4];
    u1_b   <= u1_a[11:4]; v1_b <= v1_a[11:4];
    b0_b   <= b0_a;

    s0_c_q <= b0_b ? {1'b0, u0_b[3:0], s0_b_q[7:0]} : {sub0_c, s0_b_q[7:0]};
    s1_c_q <= b0_b ? {1'b0, u1_b[3:0], s1_b_q[7:0]} : {sub1_c, s1_b_q[7:0]};
    u0_c   <= u0_b[7:4]; v0_c <= v0_b[7:4];
    u1_c   <= u1_b[7:4]; v1_c <= v1_b[7:4];
    b0_c   <= b0_b;

    dw     <= {b0_c ? {1'b0, u1_c, s1_c_q[11:0]} : {sub1_d, s1_c_q[11:0]},
               b0_c ? {1'b0, u0_c, s0_c_q[11:0]} : {sub0_d, s0_c_q[11:0]}};
  end
endmodule

module gemm2_wreg #(parameter int LGE_C = 1, parameter int NS_C = 1) (
  input  logic                          clk,
  input  logic [2*NS_C-1:0]             rd_ctrl,
  input  logic [16*(1<<LGE_C)-1:0]      rd_d,
  output logic [16*(1<<LGE_C)-1:0]      wbeat0,
  output logic [34*(1<<(LGE_C-1))-1:0]  dwbeat_cs
);
  localparam int H   = 1 << (LGE_C - 1);
  localparam int S_C = H / NS_C;
  for (genvar t = 0; t < H; t++) begin : g_c
    localparam int G = t / S_C;
    logic [31:0] w_u;
    logic [33:0] dw;
    gemm_wreg34 u (
      .clk(clk), .rd_t(rd_ctrl[2*G + 1]), .beat0(rd_ctrl[2*G]),
      .rd_d(rd_d[32*t +: 32]), .w_u(w_u), .dw(dw));
    assign wbeat0[32*t +: 32] = w_u;
    if (G == 0) begin : g_d0
      assign dwbeat_cs[34*t +: 34] = dw;
    end else begin : g_dn
      gemm_pipe34 #(.D(G)) p (.clk(clk), .d(dw), .q(dwbeat_cs[34*t +: 34]));
    end
  end
endmodule

module gemm_cwpipe #(parameter int SW = 39) (
  input  logic          clk,
  input  logic [SW-1:0] d,
  output logic [SW-1:0] q
);
  always_ff @(posedge clk) q <= d;
endmodule

module gemm_ldd4 #(parameter int D = 6) (
  input  logic       clk, rst,
  input  logic [3:0] d,
  output logic [3:0] q
);
  if (D == 1) begin : g_1
    logic [3:0] sr;
    always_ff @(posedge clk) sr <= rst ? 4'd0 : d;
    assign q = sr;
  end else begin : g_n
    logic [4*D-1:0] sr;
    always_ff @(posedge clk) sr <= rst ? '0 : {sr[4*(D-1)-1:0], d};
    assign q = sr[4*(D-1) +: 4];
  end
endmodule

module gemm_cpa39 #(parameter int SW = 39, parameter int NEG = 0) (
  input  logic          clk,
  input  logic [SW-1:0] a, b,
  input  logic          cin_in,
  output logic [SW-1:0] sum_o
);
  logic [38:0] ae, be;
  logic        c0_in;
  if (NEG == 1) begin : g_neg
    logic [SW-1:0] na, nb, c2, ns, nc;
    assign na = ~a; assign nb = ~b; assign c2 = {(SW-2)'(0), 2'b10};
    assign ns = na ^ nb ^ c2;
    assign nc = {((na & nb) | (na & c2) | (nb & c2)), 1'b0};
    always_ff @(posedge clk) begin
      ae <= {{(39-SW){1'b0}}, ns};
      be <= {{(39-SW){1'b0}}, nc};
      c0_in <= cin_in;
    end
  end else begin : g_pos
    always_ff @(posedge clk) begin
      ae <= {{(39-SW){1'b0}}, a};
      be <= {{(39-SW){1'b0}}, b};
      c0_in <= cin_in;
    end
  end
  logic [5:0]  lo0; logic [11:0] lo1; logic [17:0] lo2; logic [23:0] lo3; logic [29:0] lo4; logic [35:0] lo5;
  logic        cy0, cy1, cy2, cy3, cy4, cy5;
  logic [32:0] a0, b0; logic [26:0] a1, b1; logic [20:0] a2, b2; logic [14:0] a3, b3; logic [8:0] a4, b4; logic [2:0] a5, b5;
  logic [38:0] full_q;
  wire [3:0] l0 = {1'b0, ae[2:0]} + {1'b0, be[2:0]} + {3'd0, c0_in};
  wire [3:0] h00 = {1'b0, ae[5:3]} + {1'b0, be[5:3]}; wire [3:0] h01 = {1'b0, ae[5:3]} + {1'b0, be[5:3]} + 4'd1;
  wire [3:0] l1 = {1'b0, a0[2:0]} + {1'b0, b0[2:0]} + {3'd0, cy0};
  wire [3:0] h10 = {1'b0, a0[5:3]} + {1'b0, b0[5:3]}; wire [3:0] h11 = {1'b0, a0[5:3]} + {1'b0, b0[5:3]} + 4'd1;
  wire [3:0] l2 = {1'b0, a1[2:0]} + {1'b0, b1[2:0]} + {3'd0, cy1};
  wire [3:0] h20 = {1'b0, a1[5:3]} + {1'b0, b1[5:3]}; wire [3:0] h21 = {1'b0, a1[5:3]} + {1'b0, b1[5:3]} + 4'd1;
  wire [3:0] l3 = {1'b0, a2[2:0]} + {1'b0, b2[2:0]} + {3'd0, cy2};
  wire [3:0] h30 = {1'b0, a2[5:3]} + {1'b0, b2[5:3]}; wire [3:0] h31 = {1'b0, a2[5:3]} + {1'b0, b2[5:3]} + 4'd1;
  wire [3:0] l4 = {1'b0, a3[2:0]} + {1'b0, b3[2:0]} + {3'd0, cy3};
  wire [3:0] h40 = {1'b0, a3[5:3]} + {1'b0, b3[5:3]}; wire [3:0] h41 = {1'b0, a3[5:3]} + {1'b0, b3[5:3]} + 4'd1;
  wire [3:0] l5 = {1'b0, a4[2:0]} + {1'b0, b4[2:0]} + {3'd0, cy4};
  wire [3:0] h50 = {1'b0, a4[5:3]} + {1'b0, b4[5:3]}; wire [3:0] h51 = {1'b0, a4[5:3]} + {1'b0, b4[5:3]} + 4'd1;
  wire [2:0] l6 = a5 + b5 + {2'd0, cy5};
  always_ff @(posedge clk) begin
    {cy0, lo0}        <= {l0[3] ? h01 : h00, l0[2:0]}; a0 <= ae[38:6]; b0 <= be[38:6];
    {cy1, lo1[11:6]}  <= {l1[3] ? h11 : h10, l1[2:0]}; lo1[5:0]  <= lo0; a1 <= a0[32:6]; b1 <= b0[32:6];
    {cy2, lo2[17:12]} <= {l2[3] ? h21 : h20, l2[2:0]}; lo2[11:0] <= lo1; a2 <= a1[26:6]; b2 <= b1[26:6];
    {cy3, lo3[23:18]} <= {l3[3] ? h31 : h30, l3[2:0]}; lo3[17:0] <= lo2; a3 <= a2[20:6]; b3 <= b2[20:6];
    {cy4, lo4[29:24]} <= {l4[3] ? h41 : h40, l4[2:0]}; lo4[23:0] <= lo3; a4 <= a3[14:6]; b4 <= b3[14:6];
    {cy5, lo5[35:30]} <= {l5[3] ? h51 : h50, l5[2:0]}; lo5[29:0] <= lo4; a5 <= a4[8:6];  b5 <= b4[8:6];
    full_q            <= {l6, lo5};
  end
  assign sum_o = full_q[SW-1:0];
endmodule

module gemm_cstree #(parameter int LGE = 2, parameter int W = 39) (
  input  logic                  clk,
  input  logic [W*(1<<LGE)-1:0] d,
  output logic [W-1:0]          s0, s1
);
  localparam int E = 1 << LGE;
  if (LGE == 1) begin : g_l1
    assign s0 = d[W-1:0];
    assign s1 = d[W +: W];
  end else begin : g_l2p
    localparam int ST = LGE - 1;
    logic [W*E*ST-1:0] vr, vi;
    assign vi[W*E-1:0] = d;
    for (genvar s = 1; s < ST; s++) begin : g_in
      assign vi[W*E*s +: W*E] = vr[W*E*(s-1) +: W*E];
    end
    for (genvar s = 0; s < ST; s++) begin : g_st
      localparam int NR = E >> s;
      localparam int NG = NR / 4;
      for (genvar k = 0; k < E; k++) begin : g_k
        if (k < 2 * NG) begin : g_act
          if (k % 2 == 0) begin : g_even
            localparam int G = k / 2;
            logic [W-1:0] r0, r1, r2, r3, sa, ca, sb;
            assign r0 = vi[W*E*s + W*(4*G)   +: W];
            assign r1 = vi[W*E*s + W*(4*G+1) +: W];
            assign r2 = vi[W*E*s + W*(4*G+2) +: W];
            assign r3 = vi[W*E*s + W*(4*G+3) +: W];
            assign sa = r0 ^ r1 ^ r2;
            assign ca = {((r0 & r1) | ((r0 ^ r1) & r2)), 1'b0};
            assign sb = sa ^ ca ^ r3;
            always_ff @(posedge clk) vr[W*E*s + W*k +: W] <= sb;
          end else begin : g_odd
            localparam int G = k / 2;
            logic [W-1:0] r0, r1, r2, r3, sa, ca, cb;
            assign r0 = vi[W*E*s + W*(4*G)   +: W];
            assign r1 = vi[W*E*s + W*(4*G+1) +: W];
            assign r2 = vi[W*E*s + W*(4*G+2) +: W];
            assign r3 = vi[W*E*s + W*(4*G+3) +: W];
            assign sa = r0 ^ r1 ^ r2;
            assign ca = {((r0 & r1) | ((r0 ^ r1) & r2)), 1'b0};
            assign cb = {((sa & ca) | ((sa ^ ca) & r3)), 1'b0};
            always_ff @(posedge clk) vr[W*E*s + W*k +: W] <= cb;
          end
        end else begin : g_zero
          always_ff @(posedge clk) vr[W*E*s + W*k +: W] <= '0;
        end
      end
    end
    assign s0 = vr[W*E*(ST-1)     +: W];
    assign s1 = vr[W*E*(ST-1) + W +: W];
  end
endmodule

module gemm_bdec16 (
  input  logic        clk,
  input  logic [15:0] mul,
  output logic [24:0] ctl
);
  wire [17:0] me = {1'b0, mul, 1'b0};
  wire [7:0]  neg_c = {me[16], me[14], me[12], me[10], me[8], me[6], me[4], me[2]};
  wire [7:0]  one_c = {me[14]^me[15], me[12]^me[13], me[10]^me[11], me[8]^me[9],
                       me[6]^me[7],   me[4]^me[5],   me[2]^me[3],   me[0]^me[1]};
  wire [7:0]  two_c = {(me[16:14]==3'b011)||(me[16:14]==3'b100),
                       (me[14:12]==3'b011)||(me[14:12]==3'b100),
                       (me[12:10]==3'b011)||(me[12:10]==3'b100),
                       (me[10:8] ==3'b011)||(me[10:8] ==3'b100),
                       (me[8:6]  ==3'b011)||(me[8:6]  ==3'b100),
                       (me[6:4]  ==3'b011)||(me[6:4]  ==3'b100),
                       (me[4:2]  ==3'b011)||(me[4:2]  ==3'b100),
                       (me[2:0]  ==3'b011)||(me[2:0]  ==3'b100)};
  always_ff @(posedge clk) ctl <= {mul[15], neg_c, two_c, one_c};
endmodule

module gemm_mul16_cs #(parameter int SW = 39) (
  input  logic          clk,
  input  logic [15:0]   a, b,
  output logic [SW-1:0] r0, r1
);
  localparam int S0W = (SW > 34) ? 34 : SW;
  localparam int S1W = (SW > 35) ? 35 : SW;
  logic [24:0] c0, c1;
  gemm_bdec16 u0 (.clk(clk), .mul(b), .ctl(c0));
  gemm_bdec16 u1 (.clk(clk), .mul(b), .ctl(c1));
  logic [15:0] a_d;
  wire [17:0] a1 = {2'b00, a_d};
  wire [17:0] a2 = {1'b0, a_d, 1'b0};
  wire [17:0] p0 = {{9{c1[16+0]}} ^ (({9{c1[0]}} & a1[17:9]) | ({9{c1[8+0]}} & a2[17:9])),
                    {9{c0[16+0]}} ^ (({9{c0[0]}} & a1[8:0])  | ({9{c0[8+0]}} & a2[8:0]))};
  wire [17:0] p1 = {{9{c1[16+1]}} ^ (({9{c1[1]}} & a1[17:9]) | ({9{c1[8+1]}} & a2[17:9])),
                    {9{c0[16+1]}} ^ (({9{c0[1]}} & a1[8:0])  | ({9{c0[8+1]}} & a2[8:0]))};
  wire [17:0] p2 = {{9{c1[16+2]}} ^ (({9{c1[2]}} & a1[17:9]) | ({9{c1[8+2]}} & a2[17:9])),
                    {9{c0[16+2]}} ^ (({9{c0[2]}} & a1[8:0])  | ({9{c0[8+2]}} & a2[8:0]))};
  wire [17:0] p3 = {{9{c1[16+3]}} ^ (({9{c1[3]}} & a1[17:9]) | ({9{c1[8+3]}} & a2[17:9])),
                    {9{c0[16+3]}} ^ (({9{c0[3]}} & a1[8:0])  | ({9{c0[8+3]}} & a2[8:0]))};
  wire [17:0] p4 = {{9{c1[16+4]}} ^ (({9{c1[4]}} & a1[17:9]) | ({9{c1[8+4]}} & a2[17:9])),
                    {9{c0[16+4]}} ^ (({9{c0[4]}} & a1[8:0])  | ({9{c0[8+4]}} & a2[8:0]))};
  wire [17:0] p5 = {{9{c1[16+5]}} ^ (({9{c1[5]}} & a1[17:9]) | ({9{c1[8+5]}} & a2[17:9])),
                    {9{c0[16+5]}} ^ (({9{c0[5]}} & a1[8:0])  | ({9{c0[8+5]}} & a2[8:0]))};
  wire [17:0] p6 = {{9{c1[16+6]}} ^ (({9{c1[6]}} & a1[17:9]) | ({9{c1[8+6]}} & a2[17:9])),
                    {9{c0[16+6]}} ^ (({9{c0[6]}} & a1[8:0])  | ({9{c0[8+6]}} & a2[8:0]))};
  wire [17:0] p7 = {{9{c1[16+7]}} ^ (({9{c1[7]}} & a1[17:9]) | ({9{c1[8+7]}} & a2[17:9])),
                    {9{c0[16+7]}} ^ (({9{c0[7]}} & a1[8:0])  | ({9{c0[8+7]}} & a2[8:0]))};
  wire [15:0] p8 = {{8{c1[24]}} & a_d[15:8], {8{c0[24]}} & a_d[7:0]};
  wire [32:0] q0 = {13'd0, ~p0[17], p0[17], p0[17], p0[16:0]};
  wire [32:0] q1 = {12'd0, 1'b1, ~p1[17], p1[16:0], 1'b0, c0[16]};
  wire [32:0] q2 = {10'd0, 1'b1, ~p2[17], p2[16:0], 1'b0, c0[17], 2'd0};
  wire [32:0] q3 = {8'd0,  1'b1, ~p3[17], p3[16:0], 1'b0, c0[18], 4'd0};
  wire [32:0] q4 = {6'd0,  1'b1, ~p4[17], p4[16:0], 1'b0, c0[19], 6'd0};
  wire [32:0] q5 = {4'd0,  1'b1, ~p5[17], p5[16:0], 1'b0, c0[20], 8'd0};
  wire [32:0] q6 = {2'd0,  1'b1, ~p6[17], p6[16:0], 1'b0, c0[21], 10'd0};
  wire [32:0] q7 = {       1'b1, ~p7[17], p7[16:0], 1'b0, c0[22], 12'd0};
  wire [32:0] q8 = {1'b0,  p8[15:0], 1'b0, c0[23], 14'd0};
  wire [32:0] qa = q0 ^ q1; wire [32:0] v0_c = qa ^ q2; wire [32:0] v1_c = ((q0 & q1) | (qa & q2)) << 1;
  wire [32:0] qb = q3 ^ q4; wire [32:0] w0_c = qb ^ q5; wire [32:0] w1_c = ((q3 & q4) | (qb & q5)) << 1;
  wire [32:0] qc = q6 ^ q7; wire [32:0] x0_c = qc ^ q8; wire [32:0] x1_c = ((q6 & q7) | (qc & q8)) << 1;
  logic [21:0] v0_q; logic [21:0] v1_q;
  logic [23:0] w0_q; logic [23:0] w1_q;
  logic [21:0] x0_q; logic [21:0] x1_q;
  wire [34:0] vv0 = {2'b11, 10'd0, 1'b1, v0_q};
  wire [34:0] vv1 = {12'd0, v1_q, 1'b0};
  wire [34:0] ww0 = {6'd0,  1'b1, w0_q, 4'd0};
  wire [34:0] ww1 = {6'd0,  w1_q, 5'd0};
  wire [34:0] xx0 = {2'd0,  1'b1, x0_q, 10'd0};
  wire [34:0] xx1 = {2'd0,  x1_q, 11'd0};
  wire [34:0] pa = vv0 ^ vv1; wire [34:0] a0 = pa ^ ww0; wire [34:0] a1c = ((vv0 & vv1) | (pa & ww0)) << 1;
  wire [34:0] pb = ww1 ^ xx0; wire [34:0] b0 = pb ^ xx1; wire [34:0] b1c = ((ww1 & xx0) | (pb & xx1)) << 1;
  wire [34:0] pc = a0 ^ a1c;  wire [34:0] k0 = pc ^ b0;  wire [34:0] k1  = ((a0 & a1c)  | (pc & b0))  << 1;
  wire [34:0] pd = k0 ^ k1;   wire [34:0] s0 = pd ^ b1c; wire [34:0] s1  = ((k0 & k1)   | (pd & b1c)) << 1;
  logic [S0W-1:0] r0_q;
  logic [S1W-1:4] r1_q;
  always_ff @(posedge clk) begin
    a_d  <= a;
    v0_q <= v0_c[21:0];  v1_q <= v1_c[22:1];
    w0_q <= w0_c[27:4];  w1_q <= w1_c[28:5];
    x0_q <= x0_c[31:10]; x1_q <= x1_c[32:11];
    r0_q <= s0[S0W-1:0];
    r1_q <= s1[S1W-1:4];
  end
  if (SW > 34) begin : g_r0w
    assign r0 = {{(SW-34){1'b1}}, r0_q};
  end else begin : g_r0n
    assign r0 = r0_q;
  end
  if (SW > 35) begin : g_r1w
    assign r1 = {{(SW-35){1'b0}}, r1_q, 4'd0};
  end else begin : g_r1n
    assign r1 = {r1_q, 4'd0};
  end
endmodule

module gemm_xpair_cs #(parameter int SW = 39) (
  input  logic          clk,
  input  logic [15:0]   a, b,
  output logic [SW-1:0] r0, r1
);
  localparam int F0W = (SW > 36) ? 36 : SW;
  localparam int F1W = (SW > 37) ? 37 : SW;
  logic [24:0] c0, c1;
  gemm_bdec16 u0 (.clk(clk), .mul(b), .ctl(c0));
  gemm_bdec16 u1 (.clk(clk), .mul(b), .ctl(c1));
  logic [15:0] a_d, b_d, a_d2, b_d2, a_d3, b_d3;
  wire [17:0] a1 = {2'b00, a_d};
  wire [17:0] a2 = {1'b0, a_d, 1'b0};
  wire [17:0] p0 = {{9{c1[16+0]}} ^ (({9{c1[0]}} & a1[17:9]) | ({9{c1[8+0]}} & a2[17:9])),
                    {9{c0[16+0]}} ^ (({9{c0[0]}} & a1[8:0])  | ({9{c0[8+0]}} & a2[8:0]))};
  wire [17:0] p1 = {{9{c1[16+1]}} ^ (({9{c1[1]}} & a1[17:9]) | ({9{c1[8+1]}} & a2[17:9])),
                    {9{c0[16+1]}} ^ (({9{c0[1]}} & a1[8:0])  | ({9{c0[8+1]}} & a2[8:0]))};
  wire [17:0] p2 = {{9{c1[16+2]}} ^ (({9{c1[2]}} & a1[17:9]) | ({9{c1[8+2]}} & a2[17:9])),
                    {9{c0[16+2]}} ^ (({9{c0[2]}} & a1[8:0])  | ({9{c0[8+2]}} & a2[8:0]))};
  wire [17:0] p3 = {{9{c1[16+3]}} ^ (({9{c1[3]}} & a1[17:9]) | ({9{c1[8+3]}} & a2[17:9])),
                    {9{c0[16+3]}} ^ (({9{c0[3]}} & a1[8:0])  | ({9{c0[8+3]}} & a2[8:0]))};
  wire [17:0] p4 = {{9{c1[16+4]}} ^ (({9{c1[4]}} & a1[17:9]) | ({9{c1[8+4]}} & a2[17:9])),
                    {9{c0[16+4]}} ^ (({9{c0[4]}} & a1[8:0])  | ({9{c0[8+4]}} & a2[8:0]))};
  wire [17:0] p5 = {{9{c1[16+5]}} ^ (({9{c1[5]}} & a1[17:9]) | ({9{c1[8+5]}} & a2[17:9])),
                    {9{c0[16+5]}} ^ (({9{c0[5]}} & a1[8:0])  | ({9{c0[8+5]}} & a2[8:0]))};
  wire [17:0] p6 = {{9{c1[16+6]}} ^ (({9{c1[6]}} & a1[17:9]) | ({9{c1[8+6]}} & a2[17:9])),
                    {9{c0[16+6]}} ^ (({9{c0[6]}} & a1[8:0])  | ({9{c0[8+6]}} & a2[8:0]))};
  wire [17:0] p7 = {{9{c1[16+7]}} ^ (({9{c1[7]}} & a1[17:9]) | ({9{c1[8+7]}} & a2[17:9])),
                    {9{c0[16+7]}} ^ (({9{c0[7]}} & a1[8:0])  | ({9{c0[8+7]}} & a2[8:0]))};
  wire [15:0] p8 = {{8{c1[24]}} & a_d[15:8], {8{c0[24]}} & a_d[7:0]};
  wire [32:0] q0 = {13'd0, ~p0[17], p0[17], p0[17], p0[16:0]};
  wire [32:0] q1 = {12'd0, 1'b1, ~p1[17], p1[16:0], 1'b0, c0[16]};
  wire [32:0] q2 = {10'd0, 1'b1, ~p2[17], p2[16:0], 1'b0, c0[17], 2'd0};
  wire [32:0] q3 = {8'd0,  1'b1, ~p3[17], p3[16:0], 1'b0, c0[18], 4'd0};
  wire [32:0] q4 = {6'd0,  1'b1, ~p4[17], p4[16:0], 1'b0, c0[19], 6'd0};
  wire [32:0] q5 = {4'd0,  1'b1, ~p5[17], p5[16:0], 1'b0, c0[20], 8'd0};
  wire [32:0] q6 = {2'd0,  1'b1, ~p6[17], p6[16:0], 1'b0, c0[21], 10'd0};
  wire [32:0] q7 = {       1'b1, ~p7[17], p7[16:0], 1'b0, c0[22], 12'd0};
  wire [32:0] q8 = {1'b0,  p8[15:0], 1'b0, c0[23], 14'd0};
  wire [32:0] qa = q0 ^ q1; wire [32:0] v0_c = qa ^ q2; wire [32:0] v1_c = ((q0 & q1) | (qa & q2)) << 1;
  wire [32:0] qb = q3 ^ q4; wire [32:0] w0_c = qb ^ q5; wire [32:0] w1_c = ((q3 & q4) | (qb & q5)) << 1;
  wire [32:0] qc = q6 ^ q7; wire [32:0] x0_c = qc ^ q8; wire [32:0] x1_c = ((q6 & q7) | (qc & q8)) << 1;
  logic [21:0] v0_q; logic [21:0] v1_q;
  logic [23:0] w0_q; logic [23:0] w1_q;
  logic [21:0] x0_q; logic [21:0] x1_q;
  wire [34:0] vv0 = {2'b11, 10'd0, 1'b1, v0_q};
  wire [34:0] vv1 = {12'd0, v1_q, 1'b0};
  wire [34:0] ww0 = {6'd0,  1'b1, w0_q, 4'd0};
  wire [34:0] ww1 = {6'd0,  w1_q, 5'd0};
  wire [34:0] xx0 = {2'd0,  1'b1, x0_q, 10'd0};
  wire [34:0] xx1 = {2'd0,  x1_q, 11'd0};
  wire [34:0] pa = vv0 ^ vv1; wire [34:0] a0 = pa ^ ww0; wire [34:0] a1c = ((vv0 & vv1) | (pa & ww0)) << 1;
  wire [34:0] pb = ww1 ^ xx0; wire [34:0] b0 = pb ^ xx1; wire [34:0] b1c = ((ww1 & xx0) | (pb & xx1)) << 1;
  wire [34:0] pc = a0 ^ a1c;  wire [34:0] k0 = pc ^ b0;  wire [34:0] k1  = ((a0 & a1c)  | (pc & b0))  << 1;
  wire [34:0] pd = k0 ^ k1;   wire [34:0] m0 = pd ^ b1c; wire [34:0] m1  = ((k0 & k1)   | (pd & b1c)) << 1;
  logic [33:0] m0_q; logic [30:0] m1_q;
  wire [36:0] mm0 = {3'b111, m0_q};
  wire [36:0] mm1 = {2'd0,   m1_q, 4'd0};
  wire [36:0] ta  = {6'd0,   a_d3, 15'd0};
  wire [36:0] tb  = {6'd0,   b_d3, 15'd0};
  wire [36:0] f0_p = mm0 ^ mm1; wire [36:0] f0_s = f0_p ^ ta; wire [36:0] f0_c = ((mm0 & mm1) | (f0_p & ta)) << 1;
  wire [36:0] f1_p = f0_s ^ f0_c; wire [36:0] f1_s = f1_p ^ tb; wire [36:0] f1_c = ((f0_s & f0_c) | (f1_p & tb)) << 1;
  logic [F0W-1:0] r0_q;
  logic [F1W-1:6] r1_q;
  always_ff @(posedge clk) begin
    a_d <= a; b_d <= b; a_d2 <= a_d; b_d2 <= b_d; a_d3 <= a_d2; b_d3 <= b_d2;
    v0_q <= v0_c[21:0];  v1_q <= v1_c[22:1];
    w0_q <= w0_c[27:4];  w1_q <= w1_c[28:5];
    x0_q <= x0_c[31:10]; x1_q <= x1_c[32:11];
    m0_q <= m0[33:0];    m1_q <= m1[34:4];
    r0_q <= f1_s[F0W-1:0];
    r1_q <= f1_c[F1W-1:6];
  end
  if (SW > 36) begin : g_x0w
    assign r0 = {{(SW-36){1'b1}}, r0_q};
  end else begin : g_x0n
    assign r0 = r0_q;
  end
  if (SW > 37) begin : g_x1w
    assign r1 = {{(SW-37){1'b0}}, r1_q, 6'd0};
  end else begin : g_x1n
    assign r1 = {r1_q, 6'd0};
  end
endmodule

module gemm2_wcorr #(parameter int LGE_C = 1, parameter int SW = 34) (
  input  logic                     clk,
  input  logic [16*(1<<LGE_C)-1:0] w,
  output logic [SW-1:0]            ncw
);
  localparam int H = 1 << (LGE_C - 1);
  localparam int C = 1 << LGE_C;
  logic [SW*C-1:0] rows;
  for (genvar t = 0; t < H; t++) begin : g_p
    logic [SW-1:0] p0, p1;
    gemm_mul16_cs #(.SW(SW)) u (.clk(clk), .a(w[32*t +: 16]), .b(w[32*t+16 +: 16]), .r0(p0), .r1(p1));
    assign rows[SW*(2*t)   +: SW] = p0;
    assign rows[SW*(2*t+1) +: SW] = p1;
  end
  logic [SW-1:0] ws0, ws1;
  gemm_cstree #(.LGE(LGE_C), .W(SW)) tree (.clk(clk), .d(rows), .s0(ws0), .s1(ws1));
  gemm_cpa39 #(.SW(SW), .NEG(1)) cpa (.clk(clk), .a(ws0), .b(ws1), .cin_in(1'b0), .sum_o(ncw));
endmodule

module gemm2_skewp #(parameter int LGE_C = 1, parameter int SW = 34,
                     parameter int NS_C = 1, parameter int CX_PAD = 0) (
  input  logic                          clk,
  input  logic [NS_C-1:0]               swap_t,
  input  logic [16*(1<<LGE_C)-1:0]      x_in,
  output logic [(1<<(LGE_C-1))-1:0]     swap_o,
  output logic [18*(1<<(LGE_C-1))-1:0]  xlo_o,
  output logic [14*(1<<(LGE_C-1))-1:0]  xhi_o,
  output logic [SW-1:0]                 cx
);
  localparam int C   = 1 << LGE_C;
  localparam int H   = C / 2;
  localparam int S_C = H / NS_C;

  logic [SW*C-1:0] rows;
  for (genvar t = 0; t < H; t++) begin : g_col
    localparam int G = t / S_C;
    logic [31:0] x0;
    always_ff @(posedge clk) x0 <= x_in[32*t +: 32];
    logic [SW-1:0] p0, p1;
    gemm_xpair_cs #(.SW(SW)) xp (.clk(clk), .a(x0[15:0]), .b(x0[31:16]), .r0(p0), .r1(p1));
    logic [17:0] lo0;
    logic [13:0] hi0;
    assign lo0 = {x0[8:0], x0[24:16]};
    assign hi0 = {x0[15:9], x0[31:25]};
    if (t == 0) begin : g_t0
      logic [13:0] hi_d1;
      always_ff @(posedge clk) hi_d1 <= hi0;
      assign swap_o[0]   = swap_t[G];
      assign xlo_o[17:0] = lo0;
      assign xhi_o[13:0] = hi_d1;
    end else if (t == 1) begin : g_t1
      logic [32:0] d1;
      logic [13:0] hi_d2;
      always_ff @(posedge clk) begin
        d1    <= {swap_t[G], hi0, lo0};
        hi_d2 <= d1[31:18];
      end
      assign swap_o[1]       = d1[32];
      assign xlo_o[18 +: 18] = d1[17:0];
      assign xhi_o[14 +: 14] = hi_d2;
    end else begin : g_tn
      logic [33*t-1:0] d;
      logic [13:0]     hi_dt;
      always_ff @(posedge clk) begin
        d     <= {d[33*(t-1)-1:0], swap_t[G], hi0, lo0};
        hi_dt <= d[33*(t-1) + 18 +: 14];
      end
      assign swap_o[t]         = d[33*(t-1) + 32];
      assign xlo_o[18*t +: 18] = d[33*(t-1) +: 18];
      assign xhi_o[14*t +: 14] = hi_dt;
    end
    assign rows[SW*(2*t)   +: SW] = p0;
    assign rows[SW*(2*t+1) +: SW] = p1;
  end

  logic [SW-1:0] xs0, xs1, cx_raw;
  gemm_cstree #(.LGE(LGE_C), .W(SW)) tree (.clk(clk), .d(rows), .s0(xs0), .s1(xs1));
  gemm_cpa39 #(.SW(SW), .NEG(0)) cpa (.clk(clk), .a(xs0), .b(xs1), .cin_in(1'b0), .sum_o(cx_raw));

  if (CX_PAD == 0) begin : g_cp0
    assign cx = cx_raw;
  end else if (CX_PAD == 1) begin : g_cp1
    logic [SW-1:0] cp;
    always_ff @(posedge clk) cp <= cx_raw;
    assign cx = cp;
  end else begin : g_cpn
    logic [SW*CX_PAD-1:0] cp;
    always_ff @(posedge clk) cp <= {cp[SW*(CX_PAD-1)-1:0], cx_raw};
    assign cx = cp[SW*(CX_PAD-1) +: SW];
  end
endmodule

module gemm2_arrayf #(parameter int LGE = 2, parameter int NS_R = 1, parameter int NS_C = 1,
                      parameter int WCORR_L = 11, parameter int S_PAD = 0) (
  input  logic                                    clk,
  input  logic [NS_R-1:0]                         rst_t,
  input  logic [((((1<<(LGE-2))+3)/4)*4)-1:0]     ld0,
  input  logic [34*(1<<(LGE-2))-1:0]              dw_d0,
  input  logic [31+LGE:0]                         cw_d0,
  input  logic [(1<<(LGE-2))-1:0]                 swap,
  input  logic [18*(1<<(LGE-2))-1:0]              xlo,
  input  logic [14*(1<<(LGE-2))-1:0]              xhi,
  input  logic [31+LGE:0]                         cx,
  input  logic                                    a_rd, a_first,
  input  logic [LGE+3:0]                          a_v,
  input  logic [NS_R-1:0]                         r_rd_t,
  input  logic [NS_R*(LGE+4)-1:0]                 r_v_t,
  input  logic [15:0]                             mul,
  input  logic [5:0]                              shift,
  input  logic [15:0]                             zp, lo, hi,
  output logic [16*(1<<(LGE-2))-1:0]              y
);
  localparam int RARR  = 1 << (LGE - 2);
  localparam int LGE_C = LGE - 1;
  localparam int H     = 1 << (LGE - 2);
  localparam int S_R   = RARR / NS_R;
  localparam int DWW   = 34 * H;
  localparam int SW    = 32 + LGE;
  localparam int VW    = LGE + 4;
  localparam int LDW   = ((RARR + 3) / 4) * 4;

  logic [H*(RARR+1)-1:0]     sw;
  logic [18*H*(RARR+1)-1:0]  ablo;
  logic [16*H*(RARR+1)-1:0]  abhi;
  logic [SW*(RARR+1)-1:0]    cxv;
  logic [RARR:0]             ard, af;
  logic [VW*(RARR+1)-1:0]    av;
  logic [16*(RARR+1)-1:0]    mul_c, zp_c, lo_c, hi_c;
  logic [6*(RARR+1)-1:0]     sh_c;

  assign sw[H-1:0]      = swap;
  assign ablo[18*H-1:0] = xlo;
  for (genvar t = 0; t < H; t++) begin : g_ab0
    assign abhi[16*t +: 8]     = {1'b0, xhi[14*t +: 7]};
    assign abhi[16*t + 8 +: 8] = {1'b0, xhi[14*t + 7 +: 7]};
  end
  assign cxv[SW-1:0]  = cx;
  assign ard[0]       = a_rd;
  assign af[0]        = a_first;
  assign av[VW-1:0]   = a_v;
  assign mul_c[15:0]  = mul;
  assign sh_c[5:0]    = shift;
  assign zp_c[15:0]   = zp;
  assign lo_c[15:0]   = lo;
  assign hi_c[15:0]   = hi;

  logic [DWW*NS_R-1:0] dw_st;
  logic [SW*NS_R-1:0]  cw_st;
  assign dw_st[DWW-1:0] = dw_d0;
  assign cw_st[SW-1:0]  = cw_d0;
  for (genvar s = 1; s < NS_R; s++) begin : g_st
    for (genvar t = 0; t < H; t++) begin : g_dw
      gemm_pipe34 #(.D(1)) u_dw (.clk(clk), .d(dw_st[DWW*(s-1) + 34*t +: 34]), .q(dw_st[DWW*s + 34*t +: 34]));
    end
    gemm_cwpipe #(.SW(SW)) u_cw (.clk(clk), .d(cw_st[SW*(s-1) +: SW]), .q(cw_st[SW*s +: SW]));
  end

  logic [LDW-1:0] ld_st, cld_st;
  for (genvar i = 0; i < LDW; i += 4) begin : g_ld4
    localparam int S = (i < RARR) ? (i / S_R) : 0;
    if (S == 0) begin : g_s0
      assign ld_st[i +: 4] = ld0[i +: 4];
    end else begin : g_sn
      gemm_ldd4 #(.D(S)) u_ld (.clk(clk), .rst(rst_t[S]), .d(ld0[i +: 4]), .q(ld_st[i +: 4]));
    end
    gemm_ldd4 #(.D(WCORR_L)) u_cld (.clk(clk), .rst(rst_t[S]), .d(ld_st[i +: 4]), .q(cld_st[i +: 4]));
  end

  for (genvar i = 0; i < RARR; i++) begin : g_row
    localparam int S = i / S_R;
    gemm2_rowf #(.LGE_C(LGE_C), .SW(SW), .VW(VW), .NS_C(NS_C), .S_PAD(S_PAD)) row (
      .clk(clk), .rst(rst_t[S]),
      .ld(ld_st[i]), .dw_d(dw_st[DWW*S +: DWW]),
      .cld(cld_st[i]), .cw_d(cw_st[SW*S +: SW]),
      .swap_in(sw[H*i +: H]), .ablo_in(ablo[18*H*i +: 18*H]), .abhi_in(abhi[16*H*i +: 16*H]), .cx_in(cxv[SW*i +: SW]),
      .a_rd(ard[i]), .a_first(af[i]), .a_v(av[VW*i +: VW]),
      .r_rd(r_rd_t[S]), .r_v(r_v_t[VW*S +: VW]),
      .mul(mul_c[16*i +: 16]), .shift(sh_c[6*i +: 6]),
      .zp(zp_c[16*i +: 16]), .lo(lo_c[16*i +: 16]), .hi(hi_c[16*i +: 16]),
      .swap_out(sw[H*(i+1) +: H]), .ablo_out(ablo[18*H*(i+1) +: 18*H]), .abhi_out(abhi[16*H*(i+1) +: 16*H]), .cx_out(cxv[SW*(i+1) +: SW]),
      .a_rd_o(ard[i+1]), .a_first_o(af[i+1]), .a_v_o(av[VW*(i+1) +: VW]),
      .mul_o(mul_c[16*(i+1) +: 16]), .shift_o(sh_c[6*(i+1) +: 6]),
      .zp_o(zp_c[16*(i+1) +: 16]), .lo_o(lo_c[16*(i+1) +: 16]), .hi_o(hi_c[16*(i+1) +: 16]),
      .y(y[16*i +: 16]));
  end
endmodule

module gemm_cell_stagger_5s #(parameter int SW = 39) (
  input  logic          clk,
  input  logic          ld,
  input  logic [33:0]   dw_d,
  input  logic          swap_in,
  input  logic [8:0]    alo_in, blo_in,
  input  logic [7:0]    ahi_in, bhi_in,
  input  logic [SW-1:0] s0_in, s1_in,
  output logic          swap_out,
  output logic [8:0]    alo_out, blo_out,
  output logic [7:0]    ahi_out, bhi_out,
  output logic [SW-1:0] s0_out, s1_out
);
  logic [33:0]   dw_sh;
  logic [8:0]    dwa_lo, dwb_lo;
  logic [7:0]    dwa_hi, dwb_hi;
  logic          ca_q, cb_q;
  logic [8:0]    alo_d, blo_d;
  logic [16:0]   a_d;
  logic [7:0]    one_q, two_q, neg_q;
  logic          one8_q, two8_q;
  logic [22:0]   v0_q;
  logic [21:0]   v1_q;
  logic [24:0]   w0_q;
  logic [23:0]   w1_q;
  logic [23:0]   x0_q;
  logic [23:0]   x1_q;
  logic [35:0]   p0_w;
  logic [35:0]   p1_w;

  logic [9:0]    alo_nx, blo_nx;
  logic [7:0]    ahi_nx, bhi_nx;
  logic [7:0]    one_c, two_c, neg_c;
  logic [22:0]   v0_nx;
  logic [21:0]   v1_nx;
  logic [24:0]   w0_nx;
  logic [23:0]   w1_nx;
  logic [23:0]   x0_nx;
  logic [23:0]   x1_nx;
  logic [35:0]   p0_nx, p1_nx;
  logic [SW-1:0] ns0, ns1;

  always_comb begin
    logic [4:0]  l0, h0, h1;
    logic [5:0]  m0, m1;
    logic [19:0] be_w;
    logic [15:0] bx0, bx1;
    logic [18:0] a1_w, a2_w, p0_m, p1_m, p2_m, p3_m, p4_m, p5_m, p6_m, p7_m;
    logic [17:0] p8_m;
    logic [22:0] a0_3, a1_3, a2_3, qa, ta0, ta1;
    logic [24:0] b0_3, b1_3, b2_3, qb, tb0, tb1;
    logic [24:0] c0_3, c1_3, c2_3, qc, tc0, tc1;
    logic [38:0] u0, u1, u2, a0, a1, b0, b1, c0, c1, q39, s0e, s1e, p0e, p1e;

    // Stage 1a/1b: 4+5 and 4+4 CSel travelling-sum adders (< 255 ps)
    l0 = {1'b0, alo_in[3:0]} + {1'b0, dwa_lo[3:0]};
    m0 = {1'b0, alo_in[8:4]} + {1'b0, dwa_lo[8:4]};
    m1 = {1'b0, alo_in[8:4]} + {1'b0, dwa_lo[8:4]} + 6'd1;
    alo_nx = {l0[4] ? m1 : m0, l0[3:0]};

    l0 = {1'b0, blo_in[3:0]} + {1'b0, dwb_lo[3:0]};
    m0 = {1'b0, blo_in[8:4]} + {1'b0, dwb_lo[8:4]};
    m1 = {1'b0, blo_in[8:4]} + {1'b0, dwb_lo[8:4]} + 6'd1;
    blo_nx = {l0[4] ? m1 : m0, l0[3:0]};

    h0 = {1'b0, ahi_in[3:0]} + {1'b0, dwa_hi[3:0]};
    h1 = {1'b0, ahi_in[3:0]} + {1'b0, dwa_hi[3:0]} + 5'd1;
    l0 = ca_q ? h1 : h0;
    h0 = {1'b0, ahi_in[7:4]} + {1'b0, dwa_hi[7:4]};
    h1 = {1'b0, ahi_in[7:4]} + {1'b0, dwa_hi[7:4]} + 5'd1;
    ahi_nx = {l0[4] ? h1[3:0] : h0[3:0], l0[3:0]};

    h0 = {1'b0, bhi_in[3:0]} + {1'b0, dwb_hi[3:0]};
    h1 = {1'b0, bhi_in[3:0]} + {1'b0, dwb_hi[3:0]} + 5'd1;
    l0 = cb_q ? h1 : h0;
    h0 = {1'b0, bhi_in[7:4]} + {1'b0, dwb_hi[7:4]};
    h1 = {1'b0, bhi_in[7:4]} + {1'b0, dwb_hi[7:4]} + 5'd1;
    bhi_nx = {l0[4] ? h1[3:0] : h0[3:0], l0[3:0]};

    // Stage 2: vectorized bitwise Booth decode (zero 3b compares!)
    be_w  = {2'b00, bhi_out, blo_d, 1'b0};
    bx0   = be_w[15:0] ^ be_w[16:1];
    bx1   = (~bx0) & (be_w[16:1] ^ be_w[17:2]);
    neg_c = {be_w[16], be_w[14], be_w[12], be_w[10], be_w[8], be_w[6], be_w[4], be_w[2]};
    one_c = {bx0[14],  bx0[12],  bx0[10],  bx0[8],   bx0[6],  bx0[4],  bx0[2],  bx0[0]};
    two_c = {bx1[14],  bx1[12],  bx1[10],  bx1[8],   bx1[6],  bx1[4],  bx1[2],  bx1[0]};

    // Stage 3: AO22 Booth mux + 3x compact 23b/25b IData CSAs (9 -> 6)
    a1_w = {2'b00, a_d};
    a2_w = {1'b0, a_d, 1'b0};
    p0_m = {19{neg_q[0]}} ^ (({19{one_q[0]}} & a1_w) | ({19{two_q[0]}} & a2_w));
    p1_m = {19{neg_q[1]}} ^ (({19{one_q[1]}} & a1_w) | ({19{two_q[1]}} & a2_w));
    p2_m = {19{neg_q[2]}} ^ (({19{one_q[2]}} & a1_w) | ({19{two_q[2]}} & a2_w));
    p3_m = {19{neg_q[3]}} ^ (({19{one_q[3]}} & a1_w) | ({19{two_q[3]}} & a2_w));
    p4_m = {19{neg_q[4]}} ^ (({19{one_q[4]}} & a1_w) | ({19{two_q[4]}} & a2_w));
    p5_m = {19{neg_q[5]}} ^ (({19{one_q[5]}} & a1_w) | ({19{two_q[5]}} & a2_w));
    p6_m = {19{neg_q[6]}} ^ (({19{one_q[6]}} & a1_w) | ({19{two_q[6]}} & a2_w));
    p7_m = {19{neg_q[7]}} ^ (({19{one_q[7]}} & a1_w) | ({19{two_q[7]}} & a2_w));
    p8_m = ({18{one8_q}} & {1'b0, a_d}) | ({18{two8_q}} & {a_d, 1'b0});

    a0_3 = {2'd0, ~p0_m[18], p0_m[18], p0_m[18], p0_m[17:0]};
    a1_3 = {1'd0, 1'b1, ~p1_m[18], p1_m[17:0], 1'b0, neg_q[0]};
    a2_3 = {~p2_m[18], p2_m[17:0], 1'b0, neg_q[1], 2'd0};
    qa = a0_3 ^ a1_3; ta0 = qa ^ a2_3; ta1 = ((a0_3 & a1_3) | (qa & a2_3)) << 1;
    v0_nx = ta0; v1_nx = ta1[22:1];

    b0_3 = {3'd0, 1'b1, ~p3_m[18], p3_m[17:0], 1'b0, neg_q[2]};
    b1_3 = {1'd0, 1'b1, ~p4_m[18], p4_m[17:0], 1'b0, neg_q[3], 2'd0};
    b2_3 = {~p5_m[18], p5_m[17:0], 1'b0, neg_q[4], 4'd0};
    qb = b0_3 ^ b1_3; tb0 = qb ^ b2_3; tb1 = ((b0_3 & b1_3) | (qb & b2_3)) << 1;
    w0_nx = tb0; w1_nx = tb1[24:1];

    c0_3 = {3'd0, 1'b1, ~p6_m[18], p6_m[17:0], 1'b0, neg_q[5]};
    c1_3 = {1'd0, 1'b1, ~p7_m[18], p7_m[17:0], 1'b0, neg_q[6], 2'd0};
    c2_3 = {1'd0, p8_m, 1'b0, neg_q[7], 4'd0};
    qc = c0_3 ^ c1_3; tc0 = qc ^ c2_3; tc1 = ((c0_3 & c1_3) | (qc & c2_3)) << 1;
    x0_nx = tc0[23:0]; x1_nx = tc1[24:1];

    // Stage 4: 6 -> 2 Wallace (3 CSA levels) with exact bias 39'h7c_0000_0000
    u0 = {5'b11111, 10'd0, 1'b1, v0_q};
    u1 = {16'd0, v1_q, 1'b0};
    u2 = {9'd0,  1'b1, w0_q, 4'd0};
    q39 = u0 ^ u1; a0 = q39 ^ u2; a1 = ((u0 & u1) | (q39 & u2)) << 1;

    u0 = {10'd0, w1_q, 5'd0};
    u1 = {5'd0,  x0_q, 10'd0};
    u2 = {4'd0,  x1_q, 11'd0};
    q39 = u0 ^ u1; b0 = q39 ^ u2; b1 = ((u0 & u1) | (q39 & u2)) << 1;

    q39 = a0 ^ a1; c0 = q39 ^ b0; c1 = ((a0 & a1) | (q39 & b0)) << 1;
    q39 = c0 ^ c1; u0 = q39 ^ b1; u1 = ((c0 & c1) | (q39 & b1)) << 1;
    p0_nx = u0[35:0]; p1_nx = u1[36:1];

    // Stage 5: 4 -> 2 Wallace (ONLY 2 CSA levels!)
    s0e = 39'(s0_in);
    s1e = 39'(s1_in);
    p0e = {3'b111, p0_w};
    p1e = {2'b00, p1_w, 1'b0};
    q39 = s0e ^ s1e; a0 = q39 ^ p0e; a1 = ((s0e & s1e) | (q39 & p0e)) << 1;
    q39 = a0 ^ a1;   u0 = q39 ^ p1e; u1 = ((a0 & a1)   | (q39 & p1e)) << 1;
    ns0 = u0[SW-1:0];
    ns1 = u1[SW-1:0];
  end

  always_ff @(posedge clk) begin
    if (ld) dw_sh <= dw_d;
    if (swap_in) begin
      dwa_lo <= dw_sh[8:0];
      dwb_lo <= dw_sh[25:17];
    end
    if (swap_out) begin
      dwa_hi <= dw_sh[16:9];
      dwb_hi <= dw_sh[33:26];
    end
    swap_out <= swap_in;
    {ca_q, alo_out} <= alo_nx;
    {cb_q, blo_out} <= blo_nx;
    ahi_out <= ahi_nx;
    bhi_out <= bhi_nx;
    alo_d   <= alo_out;
    blo_d   <= blo_out;
    a_d     <= {ahi_out, alo_d};
    one_q   <= one_c;
    two_q   <= two_c;
    neg_q   <= neg_c;
    one8_q  <= bhi_out[7] ^ bhi_out[6];
    two8_q  <= bhi_out[7] & bhi_out[6];
    v0_q    <= v0_nx;
    v1_q    <= v1_nx;
    w0_q    <= w0_nx;
    w1_q    <= w1_nx;
    x0_q    <= x0_nx;
    x1_q    <= x1_nx;
    p0_w    <= p0_nx;
    p1_w    <= p1_nx;
    s0_out  <= ns0;
    s1_out  <= ns1;
  end
endmodule

module gemm_sc_head (
  input  logic        clk,
  input  logic [47:0] d0, d1,
  input  logic        sel,
  output logic [43:0] a_q
);
  logic [47:0] raw_q;
  wire  [47:0] raw_w = sel ? d1 : d0;
  wire  [43:0] cvec  = {7'd0, raw_q[47], 8'd0, raw_q[46], 8'd0, raw_q[45], 8'd0, raw_q[44], 9'd0};
  logic [8:0]  u0_low9, u0_s0;
  logic        u0_cy, u1_cy;
  logic [25:0] u0_ra, u0_rc;
  logic [17:0] u1_low18;
  logic [12:0] u1_s1, u1_ra2, u1_rc2;
  wire [5:0] u0_l5  = {1'b0, raw_q[13:9]} + {5'd0, raw_q[44]};
  wire [4:0] u0_h0  = {1'b0, raw_q[17:14]};
  wire [4:0] u0_h1  = {1'b0, raw_q[17:14]} + 5'd1;
  wire [4:0] s2_l   = {1'b0, u0_ra[3:0]}   + {1'b0, u0_rc[3:0]}   + {4'd0, u0_cy};
  wire [4:0] s2_m0  = {1'b0, u0_ra[7:4]}   + {1'b0, u0_rc[7:4]};
  wire [4:0] s2_m1  = {1'b0, u0_ra[7:4]}   + {1'b0, u0_rc[7:4]}   + 5'd1;
  wire [5:0] s2_h0  = {1'b0, u0_ra[12:8]}  + {1'b0, u0_rc[12:8]};
  wire [5:0] s2_h1  = {1'b0, u0_ra[12:8]}  + {1'b0, u0_rc[12:8]}  + 6'd1;
  wire [9:0] s2_hi0 = {s2_m0[4] ? s2_h1 : s2_h0, s2_m0[3:0]};
  wire [9:0] s2_hi1 = {s2_m1[4] ? s2_h1 : s2_h0, s2_m1[3:0]};
  wire [4:0] s3_l   = {1'b0, u1_ra2[3:0]}  + {1'b0, u1_rc2[3:0]}  + {4'd0, u1_cy};
  wire [4:0] s3_m0  = {1'b0, u1_ra2[7:4]}  + {1'b0, u1_rc2[7:4]};
  wire [4:0] s3_m1  = {1'b0, u1_ra2[7:4]}  + {1'b0, u1_rc2[7:4]}  + 5'd1;
  wire [4:0] s3_h0  = u1_ra2[12:8]         + u1_rc2[12:8];
  wire [4:0] s3_h1  = u1_ra2[12:8]         + u1_rc2[12:8]         + 5'd1;
  wire [8:0] s3_hi0 = {s3_m0[4] ? s3_h1 : s3_h0, s3_m0[3:0]};
  wire [8:0] s3_hi1 = {s3_m1[4] ? s3_h1 : s3_h0, s3_m1[3:0]};
  always_ff @(posedge clk) begin
    raw_q    <= raw_w;
    u0_low9  <= raw_q[8:0];
    {u0_cy, u0_s0} <= {u0_l5[5] ? u0_h1 : u0_h0, u0_l5[4:0]};
    u0_ra    <= raw_q[43:18]; u0_rc <= cvec[43:18]; u1_low18 <= {u0_s0, u0_low9};
    {u1_cy, u1_s1} <= {s2_l[4] ? s2_hi1 : s2_hi0, s2_l[3:0]};
    u1_ra2   <= u0_ra[25:13]; u1_rc2 <= u0_rc[25:13];
    a_q      <= {s3_l[4] ? s3_hi1 : s3_hi0, s3_l[3:0], u1_s1, u1_low18};
  end
endmodule

module gemm_sc_mul (
  input  logic        clk,
  input  logic [43:0] a_q,
  input  logic [15:0] mul,
  output logic [59:0] ps_q, pc_q
);
  logic [24:0] c0, c1, c2, c3, c4;
  gemm_bdec16 u0 (.clk(clk), .mul(mul), .ctl(c0));
  gemm_bdec16 u1 (.clk(clk), .mul(mul), .ctl(c1));
  gemm_bdec16 u2 (.clk(clk), .mul(mul), .ctl(c2));
  gemm_bdec16 u3 (.clk(clk), .mul(mul), .ctl(c3));
  gemm_bdec16 u4 (.clk(clk), .mul(mul), .ctl(c4));
  logic [43:0] a_d;
  wire [44:0] a1 = {a_d[43], a_d};
  wire [44:0] a2 = {a_d, 1'b0};
  // 5 slices of 9 bits each -> fanout = 9!
  wire [44:0] p0 = {{9{c4[16+0]}} ^ (({9{c4[0]}} & a1[44:36]) | ({9{c4[8+0]}} & a2[44:36])),
                    {9{c3[16+0]}} ^ (({9{c3[0]}} & a1[35:27]) | ({9{c3[8+0]}} & a2[35:27])),
                    {9{c2[16+0]}} ^ (({9{c2[0]}} & a1[26:18]) | ({9{c2[8+0]}} & a2[26:18])),
                    {9{c1[16+0]}} ^ (({9{c1[0]}} & a1[17:9])  | ({9{c1[8+0]}} & a2[17:9])),
                    {9{c0[16+0]}} ^ (({9{c0[0]}} & a1[8:0])   | ({9{c0[8+0]}} & a2[8:0]))};
  wire [44:0] p1 = {{9{c4[16+1]}} ^ (({9{c4[1]}} & a1[44:36]) | ({9{c4[8+1]}} & a2[44:36])),
                    {9{c3[16+1]}} ^ (({9{c3[1]}} & a1[35:27]) | ({9{c3[8+1]}} & a2[35:27])),
                    {9{c2[16+1]}} ^ (({9{c2[1]}} & a1[26:18]) | ({9{c2[8+1]}} & a2[26:18])),
                    {9{c1[16+1]}} ^ (({9{c1[1]}} & a1[17:9])  | ({9{c1[8+1]}} & a2[17:9])),
                    {9{c0[16+1]}} ^ (({9{c0[1]}} & a1[8:0])   | ({9{c0[8+1]}} & a2[8:0]))};
  wire [44:0] p2 = {{9{c4[16+2]}} ^ (({9{c4[2]}} & a1[44:36]) | ({9{c4[8+2]}} & a2[44:36])),
                    {9{c3[16+2]}} ^ (({9{c3[2]}} & a1[35:27]) | ({9{c3[8+2]}} & a2[35:27])),
                    {9{c2[16+2]}} ^ (({9{c2[2]}} & a1[26:18]) | ({9{c2[8+2]}} & a2[26:18])),
                    {9{c1[16+2]}} ^ (({9{c1[2]}} & a1[17:9])  | ({9{c1[8+2]}} & a2[17:9])),
                    {9{c0[16+2]}} ^ (({9{c0[2]}} & a1[8:0])   | ({9{c0[8+2]}} & a2[8:0]))};
  wire [44:0] p3 = {{9{c4[16+3]}} ^ (({9{c4[3]}} & a1[44:36]) | ({9{c4[8+3]}} & a2[44:36])),
                    {9{c3[16+3]}} ^ (({9{c3[3]}} & a1[35:27]) | ({9{c3[8+3]}} & a2[35:27])),
                    {9{c2[16+3]}} ^ (({9{c2[3]}} & a1[26:18]) | ({9{c2[8+3]}} & a2[26:18])),
                    {9{c1[16+3]}} ^ (({9{c1[3]}} & a1[17:9])  | ({9{c1[8+3]}} & a2[17:9])),
                    {9{c0[16+3]}} ^ (({9{c0[3]}} & a1[8:0])   | ({9{c0[8+3]}} & a2[8:0]))};
  wire [44:0] p4 = {{9{c4[16+4]}} ^ (({9{c4[4]}} & a1[44:36]) | ({9{c4[8+4]}} & a2[44:36])),
                    {9{c3[16+4]}} ^ (({9{c3[4]}} & a1[35:27]) | ({9{c3[8+4]}} & a2[35:27])),
                    {9{c2[16+4]}} ^ (({9{c2[4]}} & a1[26:18]) | ({9{c2[8+4]}} & a2[26:18])),
                    {9{c1[16+4]}} ^ (({9{c1[4]}} & a1[17:9])  | ({9{c1[8+4]}} & a2[17:9])),
                    {9{c0[16+4]}} ^ (({9{c0[4]}} & a1[8:0])   | ({9{c0[8+4]}} & a2[8:0]))};
  wire [44:0] p5 = {{9{c4[16+5]}} ^ (({9{c4[5]}} & a1[44:36]) | ({9{c4[8+5]}} & a2[44:36])),
                    {9{c3[16+5]}} ^ (({9{c3[5]}} & a1[35:27]) | ({9{c3[8+5]}} & a2[35:27])),
                    {9{c2[16+5]}} ^ (({9{c2[5]}} & a1[26:18]) | ({9{c2[8+5]}} & a2[26:18])),
                    {9{c1[16+5]}} ^ (({9{c1[5]}} & a1[17:9])  | ({9{c1[8+5]}} & a2[17:9])),
                    {9{c0[16+5]}} ^ (({9{c0[5]}} & a1[8:0])   | ({9{c0[8+5]}} & a2[8:0]))};
  wire [44:0] p6 = {{9{c4[16+6]}} ^ (({9{c4[6]}} & a1[44:36]) | ({9{c4[8+6]}} & a2[44:36])),
                    {9{c3[16+6]}} ^ (({9{c3[6]}} & a1[35:27]) | ({9{c3[8+6]}} & a2[35:27])),
                    {9{c2[16+6]}} ^ (({9{c2[6]}} & a1[26:18]) | ({9{c2[8+6]}} & a2[26:18])),
                    {9{c1[16+6]}} ^ (({9{c1[6]}} & a1[17:9])  | ({9{c1[8+6]}} & a2[17:9])),
                    {9{c0[16+6]}} ^ (({9{c0[6]}} & a1[8:0])   | ({9{c0[8+6]}} & a2[8:0]))};
  wire [44:0] p7 = {{9{c4[16+7]}} ^ (({9{c4[7]}} & a1[44:36]) | ({9{c4[8+7]}} & a2[44:36])),
                    {9{c3[16+7]}} ^ (({9{c3[7]}} & a1[35:27]) | ({9{c3[8+7]}} & a2[35:27])),
                    {9{c2[16+7]}} ^ (({9{c2[7]}} & a1[26:18]) | ({9{c2[8+7]}} & a2[26:18])),
                    {9{c1[16+7]}} ^ (({9{c1[7]}} & a1[17:9])  | ({9{c1[8+7]}} & a2[17:9])),
                    {9{c0[16+7]}} ^ (({9{c0[7]}} & a1[8:0])   | ({9{c0[8+7]}} & a2[8:0]))};
  wire [43:0] p8 = {{8{c4[24]}} & a_d[43:36], {9{c3[24]}} & a_d[35:27], {9{c2[24]}} & a_d[26:18], {9{c1[24]}} & a_d[17:9], {9{c0[24]}} & a_d[8:0]};
  wire [59:0] r0 = {12'd0, ~p0[44], p0[44], p0[44], p0[44:0]};
  wire [59:0] r1 = {11'd0, 1'b1, ~p1[44], p1[44:0], 1'b0, c0[16]};
  wire [59:0] r2 = {9'd0,  1'b1, ~p2[44], p2[44:0], 1'b0, c0[17], 2'd0};
  wire [59:0] r3 = {7'd0,  1'b1, ~p3[44], p3[44:0], 1'b0, c0[18], 4'd0};
  wire [59:0] r4 = {5'd0,  1'b1, ~p4[44], p4[44:0], 1'b0, c0[19], 6'd0};
  wire [59:0] r5 = {3'd0,  1'b1, ~p5[44], p5[44:0], 1'b0, c0[20], 8'd0};
  wire [59:0] r6 = {1'd0,  1'b1, ~p6[44], p6[44:0], 1'b0, c0[21], 10'd0};
  wire [59:0] r7 = {       ~p7[44], p7[44:0], 1'b0, c0[22], 12'd0};
  wire [59:0] r8 = {       p8[43:0], 1'b0, c0[23], 14'd0};
  wire [59:0] qa = r0 ^ r1; wire [59:0] v0_c = qa ^ r2; wire [59:0] v1_c = ((r0 & r1) | (qa & r2)) << 1;
  wire [59:0] qb = r3 ^ r4; wire [59:0] w0_c = qb ^ r5; wire [59:0] w1_c = ((r3 & r4) | (qb & r5)) << 1;
  wire [59:0] qc = r6 ^ r7; wire [59:0] x0_c = qc ^ r8; wire [59:0] x1_c = ((r6 & r7) | (qc & r8)) << 1;
  logic [49:0] v0_q; logic [49:0] v1_q;
  logic [51:0] w0_q; logic [51:0] w1_q;
  logic [49:0] x0_q; logic [48:0] x1_q;
  wire [59:0] vv0 = {9'd0, 1'b1, v0_q}; wire [59:0] vv1 = {9'd0, v1_q, 1'b0};
  wire [59:0] ww0 = {3'd0, 1'b1, w0_q, 4'd0}; wire [59:0] ww1 = {3'd0, w1_q, 5'd0};
  wire [59:0] xx0 = {x0_q, 10'd0}; wire [59:0] xx1 = {x1_q, 11'd0};
  wire [59:0] pa = vv0 ^ vv1; wire [59:0] a0 = pa ^ ww0; wire [59:0] a1c = ((vv0 & vv1) | (pa & ww0)) << 1;
  wire [59:0] pb = ww1 ^ xx0; wire [59:0] b0 = pb ^ xx1; wire [59:0] b1c = ((ww1 & xx0) | (pb & xx1)) << 1;
  logic [55:0] a0_q; logic [55:0] a1_q; logic [54:0] b0_q; logic [53:0] b1_q;
  wire [59:0] aa0 = {3'd0, 1'b1, a0_q}; wire [59:0] aa1 = {3'd0, a1_q, 1'b0};
  wire [59:0] bb0 = {b0_q, 5'd0}; wire [59:0] bb1 = {b1_q, 6'd0};
  wire [59:0] pc = aa0 ^ aa1; wire [59:0] k0 = pc ^ bb0; wire [59:0] k1 = ((aa0 & aa1) | (pc & bb0)) << 1;
  wire [59:0] pd = k0 ^ k1;   wire [59:0] s0 = pd ^ bb1; wire [59:0] s1 = ((k0 & k1)   | (pd & bb1)) << 1;
  always_ff @(posedge clk) begin
    a_d  <= a_q;
    v0_q <= v0_c[49:0]; v1_q <= v1_c[50:1];
    w0_q <= w0_c[55:4]; w1_q <= w1_c[56:5];
    x0_q <= x0_c[59:10]; x1_q <= x1_c[59:11];
    a0_q <= a0[55:0]; a1_q <= a1c[56:1];
    b0_q <= b0[59:5]; b1_q <= b1c[59:6];
    ps_q <= s0; pc_q <= s1;
  end
endmodule

module gemm_sc_cpa (
  input  logic        clk,
  input  logic [59:0] ps_q, pc_q,
  output logic [59:0] p_q
);
  logic [5:0]  lo0; logic [11:0] lo1; logic [17:0] lo2; logic [23:0] lo3; logic [29:0] lo4;
  logic [35:0] lo5; logic [41:0] lo6; logic [47:0] lo7; logic [53:0] lo8;
  logic        cy0, cy1, cy2, cy3, cy4, cy5, cy6, cy7, cy8;
  logic [53:0] a0, b0; logic [47:0] a1, b1; logic [41:0] a2, b2; logic [35:0] a3, b3; logic [29:0] a4, b4;
  logic [23:0] a5, b5; logic [17:0] a6, b6; logic [11:0] a7, b7; logic [5:0]  a8, b8;
  wire [3:0] l0 = {1'b0, ps_q[2:0]} + {1'b0, pc_q[2:0]};
  wire [3:0] h00 = {1'b0, ps_q[5:3]} + {1'b0, pc_q[5:3]}; wire [3:0] h01 = {1'b0, ps_q[5:3]} + {1'b0, pc_q[5:3]} + 4'd1;
  wire [3:0] l1 = {1'b0, a0[2:0]} + {1'b0, b0[2:0]} + {3'd0, cy0};
  wire [3:0] h10 = {1'b0, a0[5:3]} + {1'b0, b0[5:3]}; wire [3:0] h11 = {1'b0, a0[5:3]} + {1'b0, b0[5:3]} + 4'd1;
  wire [3:0] l2 = {1'b0, a1[2:0]} + {1'b0, b1[2:0]} + {3'd0, cy1};
  wire [3:0] h20 = {1'b0, a1[5:3]} + {1'b0, b1[5:3]}; wire [3:0] h21 = {1'b0, a1[5:3]} + {1'b0, b1[5:3]} + 4'd1;
  wire [3:0] l3 = {1'b0, a2[2:0]} + {1'b0, b2[2:0]} + {3'd0, cy2};
  wire [3:0] h30 = {1'b0, a2[5:3]} + {1'b0, b2[5:3]}; wire [3:0] h31 = {1'b0, a2[5:3]} + {1'b0, b2[5:3]} + 4'd1;
  wire [3:0] l4 = {1'b0, a3[2:0]} + {1'b0, b3[2:0]} + {3'd0, cy3};
  wire [3:0] h40 = {1'b0, a3[5:3]} + {1'b0, b3[5:3]}; wire [3:0] h41 = {1'b0, a3[5:3]} + {1'b0, b3[5:3]} + 4'd1;
  wire [3:0] l5 = {1'b0, a4[2:0]} + {1'b0, b4[2:0]} + {3'd0, cy4};
  wire [3:0] h50 = {1'b0, a4[5:3]} + {1'b0, b4[5:3]}; wire [3:0] h51 = {1'b0, a4[5:3]} + {1'b0, b4[5:3]} + 4'd1;
  wire [3:0] l6 = {1'b0, a5[2:0]} + {1'b0, b5[2:0]} + {3'd0, cy5};
  wire [3:0] h60 = {1'b0, a5[5:3]} + {1'b0, b5[5:3]}; wire [3:0] h61 = {1'b0, a5[5:3]} + {1'b0, b5[5:3]} + 4'd1;
  wire [3:0] l7 = {1'b0, a6[2:0]} + {1'b0, b6[2:0]} + {3'd0, cy6};
  wire [3:0] h70 = {1'b0, a6[5:3]} + {1'b0, b6[5:3]}; wire [3:0] h71 = {1'b0, a6[5:3]} + {1'b0, b6[5:3]} + 4'd1;
  wire [3:0] l8 = {1'b0, a7[2:0]} + {1'b0, b7[2:0]} + {3'd0, cy7};
  wire [3:0] h80 = {1'b0, a7[5:3]} + {1'b0, b7[5:3]}; wire [3:0] h81 = {1'b0, a7[5:3]} + {1'b0, b7[5:3]} + 4'd1;
  wire [3:0] l9 = {1'b0, a8[2:0]} + {1'b0, b8[2:0]} + {3'd0, cy8};
  wire [2:0] h90 = a8[5:3] + b8[5:3]; wire [2:0] h91 = a8[5:3] + b8[5:3] + 3'd1;
  always_ff @(posedge clk) begin
    {cy0, lo0}        <= {l0[3] ? h01 : h00, l0[2:0]}; a0 <= ps_q[59:6]; b0 <= pc_q[59:6];
    {cy1, lo1[11:6]}  <= {l1[3] ? h11 : h10, l1[2:0]}; lo1[5:0]  <= lo0; a1 <= a0[53:6]; b1 <= b0[53:6];
    {cy2, lo2[17:12]} <= {l2[3] ? h21 : h20, l2[2:0]}; lo2[11:0] <= lo1; a2 <= a1[47:6]; b2 <= b1[47:6];
    {cy3, lo3[23:18]} <= {l3[3] ? h31 : h30, l3[2:0]}; lo3[17:0] <= lo2; a3 <= a2[41:6]; b3 <= b2[41:6];
    {cy4, lo4[29:24]} <= {l4[3] ? h41 : h40, l4[2:0]}; lo4[23:0] <= lo3; a4 <= a3[35:6]; b4 <= b3[35:6];
    {cy5, lo5[35:30]} <= {l5[3] ? h51 : h50, l5[2:0]}; lo5[29:0] <= lo4; a5 <= a4[29:6]; b5 <= b4[29:6];
    {cy6, lo6[41:36]} <= {l6[3] ? h61 : h60, l6[2:0]}; lo6[35:0] <= lo5; a6 <= a5[23:6]; b6 <= b5[23:6];
    {cy7, lo7[47:42]} <= {l7[3] ? h71 : h70, l7[2:0]}; lo7[41:0] <= lo6; a7 <= a6[17:6]; b7 <= b6[17:6];
    {cy8, lo8[53:48]} <= {l8[3] ? h81 : h80, l8[2:0]}; lo8[47:0] <= lo7; a8 <= a7[11:6]; b8 <= b7[11:6];
    p_q               <= {l9[3] ? h91 : h90, l9[2:0], lo8};
  end
endmodule

module gemm_sc_tail (
  input  logic        clk,
  input  logic [59:0] p_q,
  input  logic [5:0]  shift,
  input  logic [15:0] zp, lo, hi,
  output logic [15:0] y
);
  logic [5:0] sh0, sh1, sh2, sh3;
  gemm_reg #(.W(6), .RST_EN(0)) r_sh0 (.clk(clk), .rst(1'b0), .d(shift), .q(sh0));
  gemm_reg #(.W(6), .RST_EN(0)) r_sh1 (.clk(clk), .rst(1'b0), .d(shift), .q(sh1));
  gemm_reg #(.W(6), .RST_EN(0)) r_sh2 (.clk(clk), .rst(1'b0), .d(shift), .q(sh2));
  gemm_reg #(.W(6), .RST_EN(0)) r_sh3 (.clk(clk), .rst(1'b0), .d(shift), .q(sh3));
  logic [15:0] zp_q, lo_q, hi_q;
  logic [60:0] q_s0, q_s1, q_s2, q_f;
  wire [60:0] p_ext = {p_q, 1'b0};
  wire [60:0] qs0_w = {
    sh3[5] ? {15{p_ext[60]}} : p_ext[60:46],
    sh2[5] ? {15{p_ext[60]}} : p_ext[45:31],
    sh1[5] ? {{2{p_ext[60]}}, p_ext[60:48]} : p_ext[30:16],
    sh0[5] ? p_ext[47:32] : p_ext[15:0]
  };
  wire [60:0] qs1_w;
  assign qs1_w[15:0]  = (sh0[4:3] == 2'd0) ? q_s0[15:0]  : (sh0[4:3] == 2'd1) ? q_s0[23:8]  : (sh0[4:3] == 2'd2) ? q_s0[31:16] : q_s0[39:24];
  assign qs1_w[30:16] = (sh1[4:3] == 2'd0) ? q_s0[30:16] : (sh1[4:3] == 2'd1) ? q_s0[38:24] : (sh1[4:3] == 2'd2) ? q_s0[46:32] : q_s0[54:40];
  assign qs1_w[45:31] = (sh2[4:3] == 2'd0) ? q_s0[45:31] : (sh2[4:3] == 2'd1) ? q_s0[53:39] : (sh2[4:3] == 2'd2) ? {{1{q_s0[60]}}, q_s0[60:47]} : {{9{q_s0[60]}}, q_s0[60:55]};
  assign qs1_w[60:46] = (sh3[4:3] == 2'd0) ? q_s0[60:46] : (sh3[4:3] == 2'd1) ? {{8{q_s0[60]}}, q_s0[60:54]} : {15{q_s0[60]}};
  wire [60:0] qs2_w = {
    sh3[2] ? {{4{q_s1[60]}}, q_s1[60:50]} : q_s1[60:46],
    sh2[2] ? q_s1[49:35] : q_s1[45:31],
    sh1[2] ? q_s1[34:20] : q_s1[30:16],
    sh0[2] ? q_s1[19:4]  : q_s1[15:0]
  };
  wire [60:0] qf_w;
  assign qf_w[15:0]  = (sh0[1:0] == 2'd0) ? q_s2[15:0]  : (sh0[1:0] == 2'd1) ? q_s2[16:1]  : (sh0[1:0] == 2'd2) ? q_s2[17:2]  : q_s2[18:3];
  assign qf_w[30:16] = (sh1[1:0] == 2'd0) ? q_s2[30:16] : (sh1[1:0] == 2'd1) ? q_s2[31:17] : (sh1[1:0] == 2'd2) ? q_s2[32:18] : q_s2[33:19];
  assign qf_w[45:31] = (sh2[1:0] == 2'd0) ? q_s2[45:31] : (sh2[1:0] == 2'd1) ? q_s2[46:32] : (sh2[1:0] == 2'd2) ? q_s2[47:33] : q_s2[48:34];
  assign qf_w[60:46] = (sh3[1:0] == 2'd0) ? q_s2[60:46] : (sh3[1:0] == 2'd1) ? {q_s2[60], q_s2[60:47]} : (sh3[1:0] == 2'd2) ? {{2{q_s2[60]}}, q_s2[60:48]} : {{3{q_s2[60]}}, q_s2[60:49]};

  // 6-stage 2+2 CSel 4-bit/stage (4+4+4+4+4+1 = 21b) round+zp adder (<= 225 ps!)
  logic [5:0]  fit_grp;
  logic        neg_q;
  logic [6:0]  fit_sr, neg_sr;
  logic [3:0]  lt_eq_q, lt_lt_q, gt_eq_q, gt_gt_q;
  logic        t_hi_nz_q, t_sign_q;
  logic [15:0] t16_d1;
  logic [3:0]  ra0; logic [7:0] ra1; logic [11:0] ra2; logic [15:0] ra3; logic [19:0] ra4;
  logic        rc0, rc1, rc2, rc3, rc4;
  logic [16:0] rh0; logic [12:0] rh1; logic [8:0] rh2; logic [4:0] rh3; logic rh4;
  logic [11:0] zh0; logic [7:0]  zh1; logic [3:0] zh2;
  logic [20:0] t_q;
  wire [20:0] r_half = {{2{q_f[19]}}, q_f[19:1]};
  // Stage 0: bits 3..0 (2+2 CSel)
  wire [2:0] s0_l = {1'b0, r_half[1:0]} + {1'b0, zp_q[1:0]} + {2'd0, q_f[0]};
  wire [2:0] s0_h0 = {1'b0, r_half[3:2]} + {1'b0, zp_q[3:2]}; wire [2:0] s0_h1 = {1'b0, r_half[3:2]} + {1'b0, zp_q[3:2]} + 3'd1;
  // Stage 1: bits 7..4
  wire [2:0] s1_l = {1'b0, rh0[1:0]} + {1'b0, zh0[1:0]} + {2'd0, rc0};
  wire [2:0] s1_h0 = {1'b0, rh0[3:2]} + {1'b0, zh0[3:2]}; wire [2:0] s1_h1 = {1'b0, rh0[3:2]} + {1'b0, zh0[3:2]} + 3'd1;
  // Stage 2: bits 11..8
  wire [2:0] s2_l = {1'b0, rh1[1:0]} + {1'b0, zh1[1:0]} + {2'd0, rc1};
  wire [2:0] s2_h0 = {1'b0, rh1[3:2]} + {1'b0, zh1[3:2]}; wire [2:0] s2_h1 = {1'b0, rh1[3:2]} + {1'b0, zh1[3:2]} + 3'd1;
  // Stage 3: bits 15..12
  wire [2:0] s3_l = {1'b0, rh2[1:0]} + {1'b0, zh2[1:0]} + {2'd0, rc2};
  wire [2:0] s3_h0 = {1'b0, rh2[3:2]} + {1'b0, zh2[3:2]}; wire [2:0] s3_h1 = {1'b0, rh2[3:2]} + {1'b0, zh2[3:2]} + 3'd1;
  // Stage 4: bits 19..16 (zp bits 19..16 are 0 -> pure 4-bit incrementer!)
  wire [4:0] s4_sum = {1'b0, rh3[3:0]} + {4'd0, rc3};
  // Stage 5: bit 20
  wire       s5_sum = rh4 ^ rc4;

  logic        lt_lo_q, gt_hi_q;
  logic [15:0] t16_q;
  wire t_hi_nz = |t_q[19:16];
  wire [3:0] lt_eq = {t_q[15:12]==lo_q[15:12], t_q[11:8]==lo_q[11:8], t_q[7:4]==lo_q[7:4], t_q[3:0]==lo_q[3:0]};
  wire [3:0] lt_lt = {t_q[15:12]< lo_q[15:12], t_q[11:8]< lo_q[11:8], t_q[7:4]< lo_q[7:4], t_q[3:0]< lo_q[3:0]};
  wire [3:0] gt_eq = {t_q[15:12]==hi_q[15:12], t_q[11:8]==hi_q[11:8], t_q[7:4]==hi_q[7:4], t_q[3:0]==hi_q[3:0]};
  wire [3:0] gt_gt = {t_q[15:12]> hi_q[15:12], t_q[11:8]> hi_q[11:8], t_q[7:4]> hi_q[7:4], t_q[3:0]> hi_q[3:0]};
  wire lt_lo = t_sign_q | (~t_hi_nz_q & (lt_lt_q[3] | (lt_eq_q[3] & (lt_lt_q[2] | (lt_eq_q[2] & (lt_lt_q[1] | (lt_eq_q[1] & lt_lt_q[0])))))));
  wire gt_hi = ~t_sign_q & (t_hi_nz_q | gt_gt_q[3] | (gt_eq_q[3] & (gt_gt_q[2] | (gt_eq_q[2] & (gt_gt_q[1] | (gt_eq_q[1] & gt_gt_q[0]))))));
  always_ff @(posedge clk) begin
    zp_q  <= zp; lo_q <= lo; hi_q <= hi;
    q_s0  <= qs0_w;
    q_s1  <= qs1_w;
    q_s2  <= qs2_w;
    q_f   <= qf_w;
    fit_grp[0] <= (q_f[26:19] == {8{q_f[19]}});
    fit_grp[1] <= (q_f[33:27] == {7{q_f[19]}});
    fit_grp[2] <= (q_f[40:34] == {7{q_f[19]}});
    fit_grp[3] <= (q_f[47:41] == {7{q_f[19]}});
    fit_grp[4] <= (q_f[54:48] == {7{q_f[19]}});
    fit_grp[5] <= (q_f[60:55] == {6{q_f[19]}});
    neg_q   <= q_f[60];
    {rc0, ra0}        <= {s0_l[2] ? s0_h1 : s0_h0, s0_l[1:0]}; rh0 <= r_half[20:4]; zh0 <= zp_q[15:4];
    {rc1, ra1[7:4]}   <= {s1_l[2] ? s1_h1 : s1_h0, s1_l[1:0]}; ra1[3:0]  <= ra0; rh1 <= rh0[16:4]; zh1 <= zh0[11:4];
    {rc2, ra2[11:8]}  <= {s2_l[2] ? s2_h1 : s2_h0, s2_l[1:0]}; ra2[7:0]  <= ra1; rh2 <= rh1[12:4]; zh2 <= zh1[7:4];
    {rc3, ra3[15:12]} <= {s3_l[2] ? s3_h1 : s3_h0, s3_l[1:0]}; ra3[11:0] <= ra2; rh3 <= rh2[8:4];
    {rc4, ra4[19:16]} <= s4_sum;                               ra4[15:0] <= ra3; rh4 <= rh3[4];
    t_q               <= {s5_sum, ra4};
    fit_sr            <= {fit_sr[5:0], &fit_grp};
    neg_sr            <= {neg_sr[5:0], neg_q};
    lt_eq_q   <= lt_eq; lt_lt_q <= lt_lt; gt_eq_q <= gt_eq; gt_gt_q <= gt_gt;
    t_hi_nz_q <= t_hi_nz; t_sign_q <= t_q[20];
    t16_d1    <= t_q[15:0];
    lt_lo_q   <= lt_lo;
    gt_hi_q   <= gt_hi;
    t16_q     <= t16_d1;
    if (~fit_sr[6])   y <= neg_sr[6] ? lo_q : hi_q;
    else if (lt_lo_q) y <= lo_q;
    else if (gt_hi_q) y <= hi_q;
    else              y <= t16_q;
  end
endmodule

module gemm_scale_n3 (
  input  logic        clk,
  input  logic [47:0] d0, d1,
  input  logic        sel,
  input  logic [15:0] mul,
  input  logic [5:0]  shift,
  input  logic [15:0] zp, lo, hi,
  output logic [15:0] y
);
  logic [43:0] a_q;
  logic [59:0] ps_q, pc_q, p_q;
  gemm_sc_head u_h (.clk(clk), .d0(d0), .d1(d1), .sel(sel), .a_q(a_q));
  gemm_sc_mul  u_m (.clk(clk), .a_q(a_q), .mul(mul), .ps_q(ps_q), .pc_q(pc_q));
  gemm_sc_cpa  u_c (.clk(clk), .ps_q(ps_q), .pc_q(pc_q), .p_q(p_q));
  gemm_sc_tail u_t (.clk(clk), .p_q(p_q), .shift(shift), .zp(zp), .lo(lo), .hi(hi), .y(y));
endmodule

module gemm2_ccopy #(parameter int LGE = 2, parameter int LGR = 0) (
  input  logic       clk, rst,
  input  logic       st_pro_w, st_wait_pf, newtile, mf_idle, pf_done, lgq_z,
  input  logic       a_cnt_is1, a_rem_eq_cnt, mb_last,
  input  logic [8:0] a_cnt, a_cnt_m2,
  output logic       c_is1, c_last, c_part, c_ns, c_hm, c_hid,
  output logic [8:0] c_m2
);
  localparam int C = 2 << LGE;
  wire ts = (st_pro_w & mf_idle) | (st_wait_pf & newtile & pf_done & mf_idle);
  always_ff @(posedge clk) begin
    if (ts) begin
      c_is1  <= a_cnt_is1;
      c_m2   <= a_cnt_m2;
      c_last <= mb_last & a_rem_eq_cnt;
      // a flush between the read-out halves only where the 512-beat ring could overflow (partial rows + 2 halves)
      c_part <= (a_cnt != 9'(C)) & (a_cnt > 9'(256 - (1 << LGR) / 2));
      // no result-row writes inside the k-steps of a partial chunk's tiles or of N = E tiles (their rows go at the
      // tile's end): keeps those tiles' memory off the k-step path
      c_ns   <= (a_cnt != 9'(C)) | lgq_z;
    end
  end
  // hidden read-out (E >= 16): a full tile that is not the job's last ends without a read-out; the next tile's
  // first k-step reads its results out.  Reset: a powered-up c_hid would start a stray read-out.
  always_ff @(posedge clk) begin
    if (rst) begin c_hm <= 1'b0; c_hid <= 1'b0; end
    else if (ts) begin
      c_hm   <= (LGE >= 4) & (a_cnt == 9'(C)) & ~(mb_last & a_rem_eq_cnt) & ~lgq_z;
      c_hid  <= ~st_pro_w & c_hm;
    end
  end
endmodule

module gemm2_oq_occ #(parameter int LGR = 0) (
  input  logic       clk, rst,
  input  logic       st_idle, job_valid, job_ready,
  input  logic       ro_out_v,
  input  logic [1:0] ro_out_q,
  input  logic       wgo, wone, pad_go,
  output logic [9:0] rows,
  output logic       occ_has_row, occ_nz
);
  localparam int R = 1 << LGR;
  logic [5:0] part;
  logic       part_f, part_nz;
  logic [9:0] rp1, rm1;      // rows +- 1, a cycle late: rows never changes on two cycles in a row
  logic       r_is1;
  wire job_init = st_idle & job_valid & job_ready;
  wire pack_wr  = ro_out_v & (ro_out_q == 2'd3);
  always_ff @(posedge clk) begin
    rp1   <= rows + 10'd1;
    rm1   <= rows - 10'd1;
    r_is1 <= (rows == 10'd1);
    if (rst | job_init) begin
      rows <= 10'd0; part <= 6'd0; part_f <= (R == 1); part_nz <= 1'b0;
      occ_has_row <= 1'b0; occ_nz <= 1'b0;
    end else begin
      if (pack_wr) begin
        if (part_f) begin
          part <= 6'd0; part_f <= (R == 1); part_nz <= 1'b0; rows <= rp1; occ_has_row <= 1'b1;
        end else begin
          part <= part + 6'd1; part_f <= (part == 6'(R - 2)); part_nz <= 1'b1;
        end
        occ_nz <= 1'b1;
      end
      if (wgo) begin
        if (wone) begin
          rows        <= rm1;
          occ_has_row <= ~r_is1;
          occ_nz      <= ~r_is1 | part_nz;
        end else begin
          rows        <= 10'd0;
          occ_has_row <= 1'b0;
          if (pad_go) begin part <= 6'd0; part_f <= (R == 1); part_nz <= 1'b0; occ_nz <= 1'b0; end
          else        occ_nz <= part_nz;
        end
      end
    end
  end
endmodule

module gemm2_wrdy (
  input  logic clk, rst,
  input  logic st_tile, st_run, st_wait_pf, st_rfl, r_rd, ro_empty, rb_wr, pf_x, pf_w, hbusy,
  output logic s_rdy, rfl_rdy, rfl_rdy3
);
  logic d1, d2;
  always_ff @(posedge clk) begin
    if (rst) begin s_rdy <= 1'b0; rfl_rdy <= 1'b0; d1 <= 1'b0; d2 <= 1'b0; rfl_rdy3 <= 1'b0; end
    else begin
      d1 <= rfl_rdy & st_rfl; d2 <= d1 & st_rfl; rfl_rdy3 <= d2 & st_rfl;
      s_rdy   <= (st_tile | st_run | st_wait_pf) & ~r_rd & ro_empty & ~rb_wr & ~hbusy;
      rfl_rdy <= st_rfl & ~r_rd & ro_empty & ~rb_wr & ~pf_x & ~pf_w;
    end
  end
endmodule

module gemm2_hdsk (                       // a 4-row group: row j comes j cycles after row 0; align, then register
  input  logic        clk,
  input  logic [63:0] y,
  output logic [63:0] d
);
  logic [15:0] r0a, r0b, r0c, r1a, r1b, r2a;
  always_ff @(posedge clk) begin
    r0a <= y[15:0];  r0b <= r0a; r0c <= r0b;
    r1a <= y[31:16]; r1b <= r1a;
    r2a <= y[47:32];
    d   <= {y[63:48], r2a, r1b, r0c};
  end
endmodule

module gemm2_hctl #(parameter int LGE = 4) (
  input  logic                   clk, rst,
  input  logic                   a_rd, a_first, hid,
  input  logic [LGE+3:0]         a_v,
  input  logic [8:0]             sp_w,
  output logic [4*(1<<(LGE-4))-1:0] hwq,     // per 4-row group, per quarter: the ring slice's write enable
  output logic [9*(1<<(LGE-4))-1:0] haddr,
  output logic                   hpk1, hpack, hbusy
);
  localparam int NG = 1 << (LGE - 4);        // 4-row groups
  localparam int C  = 2 << LGE;
  localparam int L  = 36 + 4 * (NG - 1);     // group g writes 4g+36 cycles after row 0's read
  logic [L-1:0]    v_sr;
  logic [2*L-1:0]  q_sr;
  logic [9*L-1:0]  a_sr;
  logic [8:0]      base;
  wire en = a_rd & a_first & hid;
  wire [8:0] ad = base + (a_v[LGE+3] ? 9'(C) : 9'd0) + 9'(a_v[LGE:0]);
  always_ff @(posedge clk) begin
    if (rst) begin v_sr <= '0; hbusy <= 1'b0; hpack <= 1'b0; hpk1 <= 1'b0; end
    else begin
      v_sr  <= {v_sr[L-2:0], en};
      hbusy <= en | (|v_sr);
      hpack <= v_sr[L-2] & (q_sr[2*(L-2) +: 2] == 2'd3);   // a beat's last quarter lands
      hpk1  <= v_sr[L-3] & (q_sr[2*(L-3) +: 2] == 2'd3);   // ... a cycle ahead (the ring pack strobe's register)
    end
    q_sr <= {q_sr[2*(L-1)-1:0], a_v[LGE+2:LGE+1]};
    a_sr <= {a_sr[9*(L-1)-1:0], ad};
    if (~en & ~hbusy) base <= sp_w;          // the ring is empty when a hidden read-out starts
  end
  for (genvar g = 0; g < NG; g++) begin : g_tap
    localparam int K = 4 * g + 35;
    for (genvar q = 0; q < 4; q++) begin : g_q
      always_ff @(posedge clk) hwq[4*g+q] <= ~rst & v_sr[K-1] & (q_sr[2*(K-1) +: 2] == 2'(q));
    end
    assign haddr[9*g +: 9] = a_sr[9*K +: 9];
  end
endmodule
