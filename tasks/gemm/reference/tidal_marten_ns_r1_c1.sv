// tidal-marten NS_R1C1 merged-tail candidate, built on read-only ember-stoat n3.
// The travelling-sum array and raw-weight schedule are retained; this candidate merges
// registered accumulator/scale-tail state at NS_R1=1 and NS_C=1.










module gemm #(parameter int LGE = 2, parameter int LAT = 3) (
  input  logic                   clk, rst,
  input  logic                   job_valid,
  input  gemm_pkg::job_t         job,
  output logic                   job_ready,
  output logic                   job_done,
  output logic                   rq_valid,
  output gemm_pkg::burst_t       rq,
  input  logic                   rq_ready,
  input  logic                   rd_valid,
  input  logic [16*(1<<LGE)-1:0] rd_data,
  output logic                   rd_ready,
  output logic                   x_rd,
  output gemm_pkg::seg_t         x_addr,
  input  logic [16*(1<<LGE)-1:0] x_data,
  output logic                   y_wr,
  output gemm_pkg::seg_t         y_addr,
  output logic [16*(1<<LGE)-1:0] y_data
);
  localparam int E        = 1 << LGE;
  localparam int H        = E / 2;
  localparam int MEMW     = 16 * E;
  localparam int DWW      = 34 * H;
  localparam int SW       = 32 + LGE;
  localparam int CHUNK    = 8 * E;
  localparam int VW       = LGE + 3;
  localparam int VLO      = (VW > 5) ? 5 : 3;
  localparam int NS_R     = (E > 64) ? (E / 128) : 1;
  localparam int NS_C     = 1;
  localparam int WCORR_L  = LGE + 7;
  localparam int T_MEET   = (H + 6 > LGE + 9) ? (H + 6) : (LGE + 9);
  localparam int S_PAD    = T_MEET - (H + 6);
  localparam int CX_PAD   = T_MEET - (LGE + 9);
  localparam int DL       = T_MEET + 6;
  localparam int DRAIN    = DL + E - 2;
  localparam int SCALE_L  = 25;
  localparam int TPIPE    = SCALE_L + 3;
  localparam int G_RST    = NS_R + 2;


  logic            st_idle, st_tile, st_run, st_drain, st_ro, st_flush;
  logic [2:0]      rst_hold;
  logic [4:0]      rr, cc;
  logic [VW-1:0]   rv;
  logic [9:0]      dcnt;
  logic            dcnt_z, rv_last, cc_last_q, rr_last_q;
  logic            flush_upd, flush_armed_q;


  logic                     swap, x_rd_d1, r_rd, chunk_req;
  logic [(DL-1)*(VW+2)-1:0] actl;
  logic [VW-1:0]            r_v;
  logic [20:0]              r_tag;


  logic [15:0]                   mul, zp, lo, hi;
  logic [5:0]                    shift;
  logic [4:0]                    nbm;
  logic [9:0]                    m_tiles_m1;
  logic [15-VW:0]                vbase_hi;
  logic [VW-1:0]                 cnt_m2;
  logic                          cnt_is1, cnt_is2, cnt_m4, rem_is0, init_p2, chunk_busy;
  logic                          t_y_wr, t_empty;
  logic [20:0]                   tag_out;
  logic                          sh_full, b_is0;
  logic [G_RST-1:0]              rst_t;
  logic [NS_R-1:0]               r_rd_t;
  logic [NS_R*VW-1:0]            r_v_t;
  logic                          r_rd_shared;
  logic [VW-1:0]                 r_v_shared;
  logic [2*(NS_C + 1)-1:0]       rd_ctrl_t;
  logic                          swap_t;
  logic [MEMW-1:0]               wbeat0;
  logic [DWW-1:0]                dwbeat_cs;
  logic [E-1:0]                  ld0;
  logic                          sk_swap;
  logic [SW-1:0]                 sk_cx, cw_d0;
  logic [MEMW-1:0]               sk_x, ya;

  logic start_pass, flush_done, job_acc, rv_eq_m2;
  assign start_pass = st_tile & sh_full & (cnt_m4 | (~x_rd & ~x_rd_d1));
  assign flush_done = flush_armed_q & t_empty;
  assign job_acc    = st_idle & job_valid & job_ready;
  assign rv_eq_m2   = (rv == cnt_m2);


  gemm_chunk #(.LGE(LGE)) u_chunk (
    .clk(clk), .rst(rst), .job_valid(job_valid), .job_ready(job_ready),
    .job_lgn(job.lgn), .job_batch(job.batch), .flush_upd(flush_upd),
    .nbm(nbm), .m_tiles_m1(m_tiles_m1), .vbase_hi(vbase_hi),
    .cnt_m2(cnt_m2), .cnt_is1(cnt_is1), .cnt_is2(cnt_is2), .cnt_m4(cnt_m4),
    .rem_is0(rem_is0), .init_p2(init_p2), .chunk_busy(chunk_busy));
  gemm_wload #(.LGE(LGE), .LAT(LAT)) u_wload (
    .clk(clk), .rst(rst), .rq_ready(rq_ready), .rd_valid(rd_valid),
    .chunk_req(chunk_req), .tiles_ld(init_p2), .st_tile(st_tile), .cnt_m4(cnt_m4), .x_rd(x_rd), .x_rd_d1(x_rd_d1),
    .m_tiles_m1(m_tiles_m1), .rq_valid(rq_valid), .rq(rq),
    .rd_ready(rd_ready), .sh_full(sh_full), .b_is0(b_is0));
  gemm_jobreg u_jobreg (
    .clk(clk), .job_valid(job_valid), .job_ready(job_ready), .job(job),
    .mul(mul), .shift(shift), .zp(zp), .lo(lo), .hi(hi));
  gemm_tpipe #(.TPIPE(TPIPE)) u_tpipe (
    .clk(clk), .rst(rst), .r_rd(r_rd), .r_tag(r_tag), .y_wr(t_y_wr), .t_empty(t_empty), .tag_out(tag_out));


  gemm_rst_tree #(.G(G_RST)) u_rst_t (.clk(clk), .rst(rst), .rst_o(rst_t));
  gemm_bcast_shared #(.W(1),  .RST_EN(1)) u_rrd_t (
    .clk(clk), .rst(rst_t[G_RST-1]), .in(r_rd), .out(r_rd_shared));
  gemm_bcast_shared #(.W(VW), .RST_EN(0)) u_rv_t (
    .clk(clk), .rst(1'b0), .in(r_v), .out(r_v_shared));
  assign r_rd_t = {NS_R{r_rd_shared}};
  assign r_v_t  = {NS_R{r_v_shared}};
  gemm_swap_bcast #(.G(1)) u_swap_t (
    .clk(clk), .rst(rst_t[G_RST-1]), .in(swap), .out(swap_t));
  gemm_rd_bcast #(.G(NS_C + 1)) u_rd_t (
    .clk(clk), .rst(rst_t[G_RST-1]), .rd_v(rd_valid), .rd_r(rd_ready), .b0(b_is0), .out(rd_ctrl_t));
  gemm_wreg #(.LGE(LGE), .NS_C(NS_C)) wreg (
    .clk(clk), .rd_ctrl(rd_ctrl_t[2*NS_C-1:0]), .rd_d(rd_data), .wbeat0(wbeat0), .dwbeat_cs(dwbeat_cs));
  gemm_ldgen #(.LGE(LGE)) ldgen_u (
    .clk(clk), .rst(rst_t[G_RST-2]),
    .rd_t(rd_ctrl_t[2*NS_C + 1]), .beat0(rd_ctrl_t[2*NS_C]), .ld(ld0));
  gemm_skewp #(.LGE(LGE), .NS_C(NS_C), .CX_PAD(CX_PAD)) skew (
    .clk(clk), .swap_t(swap_t), .x_in(x_data), .swap_o(sk_swap), .x_o(sk_x), .cx(sk_cx));
  gemm_wcorr #(.LGE(LGE)) wcorr (.clk(clk), .w(wbeat0), .ncw(cw_d0));
  gemm_arrayf #(.LGE(LGE), .NS_R(NS_R), .NS_C(NS_C), .WCORR_L(WCORR_L), .S_PAD(S_PAD)) array (
    .clk(clk), .rst_t(rst_t[NS_R-1:0]), .ld0(ld0), .dw_d0(dwbeat_cs), .cw_d0(cw_d0),
    .swap(sk_swap), .x(sk_x), .cx(sk_cx),
    .a_rd(actl[(DL-1)*(VW+2)-1]), .a_first(actl[(DL-1)*(VW+2)-2]), .a_v(actl[(DL-1)*(VW+2)-3 -: VW]),
    .r_rd_t(r_rd_t), .r_v_t(r_v_t), .mul(mul), .shift(shift), .zp(zp), .lo(lo), .hi(hi), .y(ya));

  assign y_wr   = t_y_wr;
  assign y_addr = tag_out;
  assign y_data = ya;

  logic [VW-1:0] rv_inc;
  logic [9:0]    dcnt_dec;
  logic [4:0]    cc_inc, rr_inc;
  assign cc_inc = cc + 5'd1;
  assign rr_inc = rr + 5'd1;
  if (VW > 7) begin : g_rvi_w
    wire [2:0] r0  = {1'b0, rv[1:0]} + 3'd1;
    wire [2:0] r10 = {1'b0, rv[3:2]}; wire [2:0] r11 = {1'b0, rv[3:2]} + 3'd1;
    wire       rc1 = r0[2] & r11[2];
    wire [3:0] r20 = {1'b0, rv[6:4]}; wire [3:0] r21 = {1'b0, rv[6:4]} + 4'd1;
    wire       rc2 = rc1 & r21[3];
    wire [VW-8:0] r30 = rv[VW-1:7];   wire [VW-8:0] r31 = rv[VW-1:7] + (VW-7)'(1);
    assign rv_inc = {rc2 ? r31 : r30, rc1 ? r21[2:0] : r20[2:0], r0[2] ? r11[1:0] : r10[1:0], r0[1:0]};
  end else begin : g_rvi_n
    assign rv_inc = rv + VW'(1);
  end
  wire [1:0] d0  = dcnt[1:0] - 2'd1; wire db0 = ~|dcnt[1:0];
  wire [1:0] d10 = dcnt[3:2];        wire [1:0] d11 = dcnt[3:2] - 2'd1;
  wire       db1 = db0 & ~|dcnt[3:2];
  wire [2:0] d20 = dcnt[6:4];        wire [2:0] d21 = dcnt[6:4] - 3'd1;
  wire       db2 = db1 & ~|dcnt[6:4];
  wire [2:0] d30 = dcnt[9:7];        wire [2:0] d31 = dcnt[9:7] - 3'd1;
  assign dcnt_dec = {db2 ? d31 : d30, db1 ? d21 : d20, db0 ? d11 : d10, d0};


  wire go_run_from_tile   = start_pass & ~cnt_is1;
  wire go_drain_from_tile = start_pass &  cnt_is1 &  cc_last_q;
  wire go_drain_from_run  = st_run & rv_last &  cc_last_q;
  wire go_tile_from_run   = st_run & rv_last & ~cc_last_q;
  wire go_tile_from_ro    = st_ro  & rv_last & ~rr_last_q;
  wire go_flush_from_ro   = st_ro  & rv_last &  rr_last_q;
  wire go_tile_from_flush = flush_done & ~rem_is0;
  wire go_idle_from_flush = flush_done &  rem_is0;
  wire step_cc            = (start_pass & cnt_is1) | (st_run & rv_last);

  always_ff @(posedge clk) begin
    actl      <= {actl[(DL-2)*(VW+2)-1:0], x_rd, (x_addr.seg == 5'd0), x_addr.vec[VW-1:0]};
    x_rd_d1   <= x_rd;
    rst_hold  <= rst ? 3'b111 : {1'b0, rst_hold[2:1]};

    st_idle  <= rst ? 1'b1 : ((st_idle  & ~job_acc)                               | go_idle_from_flush);
    st_tile  <= rst ? 1'b0 : ((st_tile  & ~go_run_from_tile & ~go_drain_from_tile) | job_acc | go_tile_from_run | go_tile_from_ro | go_tile_from_flush);
    st_run   <= rst ? 1'b0 : ((st_run   & ~rv_last)                               | go_run_from_tile);
    st_drain <= rst ? 1'b0 : ((st_drain & ~dcnt_z)                                | go_drain_from_tile | go_drain_from_run);
    st_ro    <= rst ? 1'b0 : ((st_ro    & ~rv_last)                               | (st_drain & dcnt_z));
    st_flush <= rst ? 1'b0 : ((st_flush & ~flush_done)                            | go_flush_from_ro);

    job_ready <= rst ? 1'b0 : (job_acc ? 1'b0 : (go_idle_from_flush | (st_idle & (rst_hold == 3'b000)) | job_ready));
    job_done  <= rst ? 1'b0 : go_idle_from_flush;
    swap      <= rst ? 1'b0 : start_pass;
    x_rd      <= rst ? 1'b0 : (start_pass | st_run);
    r_rd      <= rst ? 1'b0 : st_ro;
    chunk_req <= rst ? 1'b0 : (job_acc | go_tile_from_flush);

    x_addr.vec <= {vbase_hi, rv};
    x_addr.seg <= cc;
    r_v        <= rv;
    r_tag      <= {{vbase_hi, rv}, rr};

    if (st_run | st_ro) rv <= rv_last ? '0 : rv_inc;
    else                rv <= {{(VW-1){1'b0}}, go_run_from_tile};

    if (rst)                 rv_last <= 1'b0;
    else if (start_pass)     rv_last <= cnt_is2;
    else if (st_drain)       rv_last <= cnt_is1;
    else if (st_run | st_ro) rv_last <= rv_eq_m2;

    dcnt   <= st_drain ? dcnt_dec : 10'(DRAIN);
    dcnt_z <= rst ? 1'b0 : (st_drain & (dcnt == 10'd1));

    if (job_acc | go_tile_from_flush) cc <= 5'd0;
    else if (step_cc)                 cc <= cc_last_q ? 5'd0 : cc_inc;

    if (job_acc | go_tile_from_flush) rr <= 5'd0;
    else if (go_tile_from_ro)         rr <= rr_inc;

    cc_last_q     <= (cc == nbm);
    rr_last_q     <= (rr == nbm);
    flush_upd     <= rst ? 1'b0 : go_flush_from_ro;
    flush_armed_q <= rst ? 1'b0 : ((st_flush & ~flush_done) & ~flush_upd & ~chunk_busy & ~r_rd);
  end
endmodule


module gemm_chunk #(parameter int LGE = 2) (
  input  logic             clk, rst,
  input  logic             job_valid, job_ready,
  input  logic [3:0]       job_lgn,
  input  logic [15:0]      job_batch,
  input  logic             flush_upd,
  output logic [4:0]       nbm,
  output logic [9:0]       m_tiles_m1,
  output logic [12-LGE:0]  vbase_hi,
  output logic [LGE+2:0]   cnt_m2,
  output logic             cnt_is1, cnt_is2, cnt_m4, rem_is0,
  output logic             init_p2,
  output logic             chunk_busy
);
  localparam int E     = 1 << LGE;
  localparam int CHUNK = 8 * E;
  localparam int VW    = LGE + 3;
  logic [3:0]     lgn_q;
  logic [15:0]    rem;
  logic [VW-1:0]  rem_lo_m2;
  logic           rem_gt_q, init_p1, flush_p1, flush_p2;
  wire job_acc = job_valid & job_ready;
  wire [2:0] j_lgq = 3'(lgn_q - 4'(LGE));
  wire rem_gt_chunk = (|rem[15:VW+1]) | (rem[VW] & (|rem[VW-1:0]));
  logic [VW-1:0] rem_sub2;
  if (VW > 6) begin : g_rs2_w
    wire [2:0] rs0  = rem[2:0] - 3'd2; wire rsb0 = (rem[2:0] < 3'd2);
    wire [2:0] rs10 = rem[5:3];        wire [2:0] rs11 = rem[5:3] - 3'd1;
    wire       rsb1 = rsb0 & ~|rem[5:3];
    wire [VW-7:0] rs20 = rem[VW-1:6];  wire [VW-7:0] rs21 = rem[VW-1:6] - (VW-6)'(1);
    assign rem_sub2 = {rsb1 ? rs21 : rs20, rsb0 ? rs11 : rs10, rs0};
  end else begin : g_rs2_n
    assign rem_sub2 = rem[VW-1:0] - VW'(2);
  end
  wire [15-VW:0] vbase_inc  = vbase_hi + (16-VW)'(1);
  wire [15-VW:0] rem_hi_dec = rem[15:VW] - (16-VW)'(1);
  logic [4:0] j_nbm; logic [9:0] j_mtiles_m1;
  always_comb begin
    case (j_lgq)
      3'd0: begin j_nbm = 5'd0;  j_mtiles_m1 = 10'd0;    end
      3'd1: begin j_nbm = 5'd1;  j_mtiles_m1 = 10'd3;    end
      3'd2: begin j_nbm = 5'd3;  j_mtiles_m1 = 10'd15;   end
      3'd3: begin j_nbm = 5'd7;  j_mtiles_m1 = 10'd63;   end
      3'd4: begin j_nbm = 5'd15; j_mtiles_m1 = 10'd255;  end
      default: begin j_nbm = 5'd31; j_mtiles_m1 = 10'd1023; end
    endcase
  end
  always_ff @(posedge clk) begin
    init_p1  <= rst ? 1'b0 : job_acc;
    init_p2  <= rst ? 1'b0 : init_p1;
    flush_p1   <= rst ? 1'b0 : flush_upd;
    flush_p2   <= rst ? 1'b0 : flush_p1;
    chunk_busy <= rst ? 1'b0 : (flush_upd | flush_p1);
    if (job_acc) begin
      lgn_q    <= job_lgn;
      rem      <= job_batch;
      vbase_hi <= '0;
    end else if (flush_upd) begin
      vbase_hi <= vbase_inc;
      rem      <= rem_gt_q ? {rem_hi_dec, rem[VW-1:0]} : 16'd0;
    end
    if (init_p1) begin
      nbm        <= j_nbm;
      m_tiles_m1 <= j_mtiles_m1;
      rem_gt_q   <= rem_gt_chunk;
      rem_lo_m2  <= rem_sub2;
    end else if (flush_p1) begin
      rem_is0    <= (rem == 16'd0);
      rem_gt_q   <= rem_gt_chunk;
      rem_lo_m2  <= rem_sub2;
    end
    if (init_p2 | flush_p2) begin
      cnt_m2  <= rem_gt_q ? VW'(CHUNK - 2) : rem_lo_m2;
      cnt_is1 <= ~rem_gt_q & (rem[VW:0] == (VW+1)'(1));
      cnt_is2 <= ~rem_gt_q & (rem[VW:0] == (VW+1)'(2));
      cnt_m4  <= rem_gt_q | (rem[1:0] == 2'b00);
    end
  end
endmodule


module gemm_wload #(parameter int LGE = 2, parameter int LAT = 3) (
  input  logic             clk,
  input  logic             rst,
  input  logic             rq_ready,
  input  logic             rd_valid,
  input  logic             chunk_req,
  input  logic             tiles_ld,
  input  logic             st_tile,
  input  logic             cnt_m4,
  input  logic             x_rd,
  input  logic             x_rd_d1,
  input  logic [9:0]       m_tiles_m1,
  output logic             rq_valid,
  output gemm_pkg::burst_t rq,
  output logic             rd_ready,
  output logic             sh_full,
  output logic             b_is0
);
  localparam int E      = 1 << LGE;
  localparam int H      = E / 2;
  localparam int NS_C   = 1;
  localparam int W_WAIT = (H - NS_C - 1 > LAT) ? (H - NS_C - 1 - LAT) : 0;
  localparam int SH_PAD = (LGE == 2) ? 4 : ((LGE == 3) ? 1 : 0);

  logic           ls_idle, ls_wait, ls_req, ls_rx;
  logic           tile_dec_q, tile_dec2_q, tile_dec3_q, trem_b_q, tidx_hi_q, tidx_cy_q;
  logic           more_tiles, b_last, wave_is1, sh_raw;
  logic [9:0]     tiles_rem, tile_idx;
  logic [LGE-1:0] b_cnt;
  logic [7:0]     wave;

  assign rq.addr = {{(32-LGE-10){1'b0}}, tile_idx, {LGE{1'b0}}};
  assign rq.len  = 24'(E);

  logic rd_take, start_pass;
  assign rd_take    = rd_valid & rd_ready;
  assign start_pass = st_tile & sh_full & (cnt_m4 | (~x_rd & ~x_rd_d1));

  if (SH_PAD == 0) begin : g_shp0
    assign sh_full = sh_raw;
  end else if (SH_PAD == 1) begin : g_shp1
    logic shp;
    always_ff @(posedge clk) shp <= (rst | start_pass) ? 1'b0 : sh_raw;
    assign sh_full = shp;
  end else begin : g_shpn
    logic [SH_PAD-1:0] shp;
    always_ff @(posedge clk) shp <= (rst | start_pass) ? '0 : {shp[SH_PAD-2:0], sh_raw};
    assign sh_full = shp[SH_PAD-1];
  end


  wire [4:0] trem_lo_dec = tiles_rem[4:0] - 5'd1;
  wire       trem_lo_bor = ~|tiles_rem[4:0];
  wire [4:0] trem_hi_dec = tiles_rem[9:5] - {4'd0, trem_b_q};
  wire [5:0] tidx_lo_inc = {1'b0, tile_idx[4:0]} + 6'd1;
  wire [4:0] tidx_hi_inc = tile_idx[9:5] + {4'd0, tidx_cy_q};
  wire [3:0] w0   = wave[3:0] - 4'd1; wire wb0 = ~|wave[3:0];
  wire [3:0] w10  = wave[7:4];        wire [3:0] w11 = wave[7:4] - 4'd1;
  wire [7:0] wave_dec  = {wb0 ? w11 : w10, w0};
  logic [LGE-1:0] bcnt_inc;
  if (LGE > 4) begin : g_bi_w
    wire [2:0] b0  = {1'b0, b_cnt[1:0]} + 3'd1;
    wire [2:0] b10 = {1'b0, b_cnt[3:2]}; wire [2:0] b11 = {1'b0, b_cnt[3:2]} + 3'd1;
    wire       bc1 = b0[2] & b11[2];
    wire [LGE-5:0] b20 = b_cnt[LGE-1:4]; wire [LGE-5:0] b21 = b_cnt[LGE-1:4] + (LGE-4)'(1);
    assign bcnt_inc = {bc1 ? b21 : b20, b0[2] ? b11[1:0] : b10[1:0], b0[1:0]};
  end else begin : g_bi_n
    assign bcnt_inc = b_cnt + LGE'(1);
  end

  wire go_req_chunk = ls_idle & chunk_req;
  wire go_next_tile = ls_idle & ~chunk_req & start_pass & more_tiles;
  wire go_req_now   = go_req_chunk | (go_next_tile & (W_WAIT == 0)) | (ls_wait & wave_is1);
  wire go_wait_now  = go_next_tile & (W_WAIT != 0);
  wire go_rx_now    = ls_req & rq_valid & rq_ready;
  wire go_idle_rx   = ls_rx & rd_take & b_last;

  always_ff @(posedge clk) begin
    ls_idle <= rst ? 1'b1 : ((ls_idle & ~go_req_chunk & ~go_next_tile) | go_idle_rx);
    ls_wait <= rst ? 1'b0 : ((ls_wait & ~wave_is1)                     | go_wait_now);
    ls_req  <= rst ? 1'b0 : ((ls_req  & ~(rq_valid & rq_ready))        | go_req_now);
    ls_rx   <= rst ? 1'b0 : ((ls_rx   & ~go_idle_rx)                   | go_rx_now);

    tile_dec_q  <= rst ? 1'b0 : go_next_tile;
    tile_dec2_q <= rst ? 1'b0 : tile_dec_q;
    tile_dec3_q <= rst ? 1'b0 : tile_dec2_q;
    if (rst)               more_tiles <= 1'b0;
    else if (tiles_ld)     more_tiles <= (m_tiles_m1 != 10'd0);
    else if (go_req_chunk) more_tiles <= (m_tiles_m1 != 10'd0);
    else if (tile_dec3_q)  more_tiles <= (tiles_rem != 10'd0);

    if (tiles_ld | go_req_chunk) begin
      tiles_rem <= m_tiles_m1;
    end else begin
      if (tile_dec_q)  begin tiles_rem[4:0] <= trem_lo_dec; trem_b_q <= trem_lo_bor; end
      if (tile_dec2_q)       tiles_rem[9:5] <= trem_hi_dec;
    end

    tidx_hi_q <= rst ? 1'b0 : go_rx_now;
    if (go_req_chunk) begin
      tile_idx <= 10'd0;
    end else begin
      if (go_rx_now) {tidx_cy_q, tile_idx[4:0]} <= tidx_lo_inc;
      if (tidx_hi_q) tile_idx[9:5]              <= tidx_hi_inc;
    end

    rq_valid <= rst ? 1'b0 : (go_req_now ? 1'b1 : (go_rx_now ? 1'b0 : rq_valid));
    rd_ready <= rst ? 1'b0 : (go_rx_now  ? 1'b1 : ((ls_idle | go_idle_rx) ? 1'b0 : rd_ready));
    sh_raw   <= rst ? 1'b0 : (go_idle_rx ? 1'b1 : (start_pass ? 1'b0 : sh_raw));

    if (go_wait_now) begin
      wave     <= 8'(W_WAIT);
      wave_is1 <= (W_WAIT == 1);
    end else if (ls_wait) begin
      wave     <= wave_dec;
      wave_is1 <= (wave == 8'd2);
    end else if (rst) begin
      wave_is1 <= 1'b0;
    end

    if (go_rx_now)              b_cnt <= '0;
    else if (ls_rx & rd_take)   b_cnt <= bcnt_inc;

    if (rst | go_rx_now | go_idle_rx) begin
      b_is0  <= 1'b1;
      b_last <= 1'b0;
    end else if (ls_rx & rd_take) begin
      b_is0  <= 1'b0;
      b_last <= (b_cnt == LGE'(E - 2));
    end
  end
endmodule


module gemm_jobreg (
  input  logic           clk,
  input  logic           job_valid,
  input  logic           job_ready,
  input  gemm_pkg::job_t job,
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


module gemm_tpipe #(parameter int TPIPE = 28) (
  input  logic        clk,
  input  logic        rst,
  input  logic        r_rd,
  input  logic [20:0] r_tag,
  output logic        y_wr,
  output logic        t_empty,
  output logic [20:0] tag_out
);
  logic [TPIPE-1:0]    t_valid;
  logic [TPIPE*21-1:0] t_tag;
  assign y_wr    = t_valid[TPIPE - 1];
  assign tag_out = t_tag[(TPIPE - 1)*21 +: 21];
  always_ff @(posedge clk) begin
    t_tag <= {t_tag[(TPIPE - 1)*21 - 1:0], r_tag};
    if (rst) begin
      t_valid <= '0;
      t_empty <= 1'b1;
    end else begin
      t_valid <= {t_valid[TPIPE - 2:0], r_rd};
      t_empty <= ~r_rd & (t_valid[TPIPE - 2:0] == '0);
    end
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


module gemm_bcast_shared #(parameter int W = 1, parameter int RST_EN = 0) (
  input  logic         clk, rst,
  input  logic [W-1:0] in,
  output logic [W-1:0] out
);
  logic [W-1:0] s1;
  gemm_reg #(.W(W), .RST_EN(RST_EN)) u_s1 (.clk(clk), .rst(rst), .d(in), .q(s1));
  gemm_reg #(.W(W), .RST_EN(RST_EN)) u_s2 (.clk(clk), .rst(rst), .d(s1), .q(out));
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
  logic [3:0] oh, ld_raw;
  assign dout = oh[3];
  always_ff @(posedge clk) begin
    if (rst) begin
      oh     <= 4'd0;
      ld_raw <= 4'd0;
      ld     <= 4'd0;
    end else begin
      ld <= ld_raw;
      if (rd_t) begin
        ld_raw <= {oh[2:0], din};
        oh     <= {oh[2:0], din};
      end else begin
        ld_raw <= 4'd0;
      end
    end
  end
endmodule


module gemm_ldgen #(parameter int LGE = 2) (
  input  logic                clk, rst,
  input  logic                rd_t, beat0,
  output logic [(1<<LGE)-1:0] ld
);
  localparam int N4 = (1 << LGE) / 4;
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
  logic [31:0] p1, p2, w_prev;
  logic [8:0]  lo0_q, lo1_q;
  logic [7:0]  ua0_q, wb0_q, ua1_q, wb1_q;
  logic        b0_q;
  wire [15:0] u0 = {~p1[15], p1[14:0]};
  wire [15:0] u1 = {~p1[31], p1[30:16]};
  wire [3:0] s0_a  = {1'b0, p2[2:0]}   + {1'b0, ~w_prev[2:0]}   + 4'd1;
  wire [3:0] s0_m0 = {1'b0, p2[5:3]}   + {1'b0, ~w_prev[5:3]};
  wire [3:0] s0_m1 = {1'b0, p2[5:3]}   + {1'b0, ~w_prev[5:3]}   + 4'd1;
  wire [2:0] s0_h0 = {1'b0, p2[7:6]}   + {1'b0, ~w_prev[7:6]};
  wire [2:0] s0_h1 = {1'b0, p2[7:6]}   + {1'b0, ~w_prev[7:6]}   + 3'd1;
  wire s0_c = s0_a[3] ? s0_m1[3] : s0_m0[3];
  wire [8:0] sub0_lo = {s0_c ? s0_h1 : s0_h0, s0_a[3] ? s0_m1[2:0] : s0_m0[2:0], s0_a[2:0]};
  wire [3:0] s1_a  = {1'b0, p2[18:16]} + {1'b0, ~w_prev[18:16]} + 4'd1;
  wire [3:0] s1_m0 = {1'b0, p2[21:19]} + {1'b0, ~w_prev[21:19]};
  wire [3:0] s1_m1 = {1'b0, p2[21:19]} + {1'b0, ~w_prev[21:19]} + 4'd1;
  wire [2:0] s1_h0 = {1'b0, p2[23:22]} + {1'b0, ~w_prev[23:22]};
  wire [2:0] s1_h1 = {1'b0, p2[23:22]} + {1'b0, ~w_prev[23:22]} + 3'd1;
  wire s1_c = s1_a[3] ? s1_m1[3] : s1_m0[3];
  wire [8:0] sub1_lo = {s1_c ? s1_h1 : s1_h0, s1_a[3] ? s1_m1[2:0] : s1_m0[2:0], s1_a[2:0]};
  wire [3:0] h0_a  = {1'b0, ua0_q[2:0]} + {1'b0, ~wb0_q[2:0]} + {3'd0, lo0_q[8]};
  wire [3:0] h0_m0 = {1'b0, ua0_q[5:3]} + {1'b0, ~wb0_q[5:3]};
  wire [3:0] h0_m1 = {1'b0, ua0_q[5:3]} + {1'b0, ~wb0_q[5:3]} + 4'd1;
  wire [2:0] h0_h0 = {1'b0, ua0_q[7:6]} + {1'b1, ~wb0_q[7:6]};
  wire [2:0] h0_h1 = {1'b0, ua0_q[7:6]} + {1'b1, ~wb0_q[7:6]} + 3'd1;
  wire h0_c = h0_a[3] ? h0_m1[3] : h0_m0[3];
  wire [8:0] sub0_hi = {h0_c ? h0_h1 : h0_h0, h0_a[3] ? h0_m1[2:0] : h0_m0[2:0], h0_a[2:0]};
  wire [3:0] h1_a  = {1'b0, ua1_q[2:0]} + {1'b0, ~wb1_q[2:0]} + {3'd0, lo1_q[8]};
  wire [3:0] h1_m0 = {1'b0, ua1_q[5:3]} + {1'b0, ~wb1_q[5:3]};
  wire [3:0] h1_m1 = {1'b0, ua1_q[5:3]} + {1'b0, ~wb1_q[5:3]} + 4'd1;
  wire [2:0] h1_h0 = {1'b0, ua1_q[7:6]} + {1'b1, ~wb1_q[7:6]};
  wire [2:0] h1_h1 = {1'b0, ua1_q[7:6]} + {1'b1, ~wb1_q[7:6]} + 3'd1;
  wire h1_c = h1_a[3] ? h1_m1[3] : h1_m0[3];
  wire [8:0] sub1_hi = {h1_c ? h1_h1 : h1_h0, h1_a[3] ? h1_m1[2:0] : h1_m0[2:0], h1_a[2:0]};
  always_ff @(posedge clk) begin
    p1     <= rd_d;
    p2     <= {u1, u0};
    if (rd_t) w_prev <= p2;
    lo0_q  <= beat0 ? {1'b0, p2[7:0]}   : sub0_lo;
    lo1_q  <= beat0 ? {1'b0, p2[23:16]} : sub1_lo;
    ua0_q  <= p2[15:8];  wb0_q <= w_prev[15:8];
    ua1_q  <= p2[31:24]; wb1_q <= w_prev[31:24];
    b0_q   <= beat0;
    w_u    <= w_prev;
    dw     <= {b0_q ? {1'b0, ua1_q, lo1_q[7:0]} : {sub1_hi, lo1_q[7:0]},
               b0_q ? {1'b0, ua0_q, lo0_q[7:0]} : {sub0_hi, lo0_q[7:0]}};
  end
endmodule


module gemm_wreg #(parameter int LGE = 2, parameter int NS_C = 1) (
  input  logic                       clk,
  input  logic [2*NS_C-1:0]          rd_ctrl,
  input  logic [16*(1<<LGE)-1:0]     rd_d,
  output logic [16*(1<<LGE)-1:0]     wbeat0,
  output logic [34*(1<<(LGE-1))-1:0] dwbeat_cs
);
  localparam int H   = 1 << (LGE - 1);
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
  if (NEG == 1) begin : g_neg
    logic [SW-1:0] na, nb, c2, ns, nc;
    assign na = ~a; assign nb = ~b; assign c2 = {(SW-2)'(0), 2'b10};
    assign ns = na ^ nb ^ c2;
    assign nc = {((na & nb) | (na & c2) | (nb & c2)), 1'b0};
    assign ae = {{(39-SW){1'b0}}, ns}; assign be = {{(39-SW){1'b0}}, nc};
  end else begin : g_pos
    assign ae = {{(39-SW){1'b0}}, a}; assign be = {{(39-SW){1'b0}}, b};
  end
  logic [7:0]  s0_lo; logic s0_cy, s1_cy, s2_cy, s3_cy;
  logic [30:0] s0_ah, s0_bh;
  logic [15:0] s1_lo; logic [22:0] s1_ah, s1_bh;
  logic [23:0] s2_lo; logic [14:0] s2_ah, s2_bh;
  logic [31:0] s3_lo; logic [6:0]  s3_ah, s3_bh;
  logic [38:0] full_q;
  wire [4:0] l0  = {1'b0, ae[3:0]}    + {1'b0, be[3:0]}    + {4'd0, cin_in};
  wire [4:0] h00 = {1'b0, ae[7:4]}    + {1'b0, be[7:4]};
  wire [4:0] h01 = {1'b0, ae[7:4]}    + {1'b0, be[7:4]}    + 5'd1;
  wire [4:0] l1  = {1'b0, s0_ah[3:0]} + {1'b0, s0_bh[3:0]} + {4'd0, s0_cy};
  wire [4:0] h10 = {1'b0, s0_ah[7:4]} + {1'b0, s0_bh[7:4]};
  wire [4:0] h11 = {1'b0, s0_ah[7:4]} + {1'b0, s0_bh[7:4]} + 5'd1;
  wire [4:0] l2  = {1'b0, s1_ah[3:0]} + {1'b0, s1_bh[3:0]} + {4'd0, s1_cy};
  wire [4:0] h20 = {1'b0, s1_ah[7:4]} + {1'b0, s1_bh[7:4]};
  wire [4:0] h21 = {1'b0, s1_ah[7:4]} + {1'b0, s1_bh[7:4]} + 5'd1;
  wire [4:0] l3  = {1'b0, s2_ah[3:0]} + {1'b0, s2_bh[3:0]} + {4'd0, s2_cy};
  wire [4:0] h30 = {1'b0, s2_ah[7:4]} + {1'b0, s2_bh[7:4]};
  wire [4:0] h31 = {1'b0, s2_ah[7:4]} + {1'b0, s2_bh[7:4]} + 5'd1;
  wire [4:0] l4  = {1'b0, s3_ah[3:0]} + {1'b0, s3_bh[3:0]} + {4'd0, s3_cy};
  wire [2:0] h40 = s3_ah[6:4]         + s3_bh[6:4];
  wire [2:0] h41 = s3_ah[6:4]         + s3_bh[6:4]         + 3'd1;
  always_ff @(posedge clk) begin
    {s0_cy, s0_lo}        <= {l0[4] ? h01 : h00, l0[3:0]};
    s0_ah <= ae[38:8]; s0_bh <= be[38:8];
    {s1_cy, s1_lo[15:8]}  <= {l1[4] ? h11 : h10, l1[3:0]};
    s1_lo[7:0] <= s0_lo; s1_ah <= s0_ah[30:8]; s1_bh <= s0_bh[30:8];
    {s2_cy, s2_lo[23:16]} <= {l2[4] ? h21 : h20, l2[3:0]};
    s2_lo[15:0] <= s1_lo; s2_ah <= s1_ah[22:8]; s2_bh <= s1_bh[22:8];
    {s3_cy, s3_lo[31:24]} <= {l3[4] ? h31 : h30, l3[3:0]};
    s3_lo[23:0] <= s2_lo; s3_ah <= s2_ah[14:8]; s3_bh <= s2_bh[14:8];
    full_q <= {l4[4] ? h41 : h40, l4[3:0], s3_lo};
  end
  assign sum_o = full_q[SW-1:0];
endmodule


module gemm_cstree #(parameter int LGE = 2, parameter int W = 39) (
  input  logic                  clk,
  input  logic [W*(1<<LGE)-1:0] d,
  output logic [W-1:0]          s0, s1
);
  localparam int E  = 1 << LGE;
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
          assign ca = {((r0 & r1) | ((r0 | r1) & r2)), 1'b0};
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
          assign ca = {((r0 & r1) | ((r0 | r1) & r2)), 1'b0};
          assign cb = {((sa & ca) | ((sa | ca) & r3)), 1'b0};
          always_ff @(posedge clk) vr[W*E*s + W*k +: W] <= cb;
        end
      end else begin : g_zero
        always_ff @(posedge clk) vr[W*E*s + W*k +: W] <= '0;
      end
    end
  end
  assign s0 = vr[W*E*(ST-1)     +: W];
  assign s1 = vr[W*E*(ST-1) + W +: W];
endmodule


module gemm_mul16_cs (input logic clk, input logic [15:0] a, b, output logic [31:0] r0, r1);
  logic [31:0] d0_q;
  logic [23:0] d2_q, d3_q;
  logic [15:0] d4_q, d5_q;
  logic [7:0]  d6_q, d7_q;
  wire [31:0] t0 = d0_q;
  wire [31:0] t1 = {4'd0, d2_q, 4'd0};
  wire [31:0] t2 = {4'd0, d3_q, 4'd0};
  wire [31:0] t3 = {8'd0, d4_q, 8'd0};
  wire [31:0] t4 = {8'd0, d5_q, 8'd0};
  wire [31:0] t5 = {12'd0, d6_q, 12'd0};
  wire [31:0] t6 = {12'd0, d7_q, 12'd0};
  wire [31:0] s0_p0 = t0 ^ t1;
  wire [31:0] s0_s0 = s0_p0 ^ t2;
  wire [31:0] s0_c0 = ((t0 & t1) | (s0_p0 & t2)) << 1;
  wire [31:0] s0_p1 = t3 ^ t4;
  wire [31:0] s0_s1 = s0_p1 ^ t5;
  wire [31:0] s0_c1 = ((t3 & t4) | (s0_p1 & t5)) << 1;
  wire [31:0] s1_p0 = s0_s0 ^ s0_c0;
  wire [31:0] s1_s0 = s1_p0 ^ s0_s1;
  wire [31:0] s1_c0 = ((s0_s0 & s0_c0) | (s1_p0 & s0_s1)) << 1;
  logic [31:0] m0_q;
  logic [31:0] m1_q;
  logic [31:0] m2_q;
  logic [31:0] m3_q;
  wire [31:0] f0_p0 = m0_q ^ m1_q;
  wire [31:0] f0_s0 = f0_p0 ^ m2_q;
  wire [31:0] f0_c0 = ((m0_q & m1_q) | (f0_p0 & m2_q)) << 1;
  wire [31:0] f1_p0 = f0_s0 ^ f0_c0;
  wire [31:0] f1_s0 = f1_p0 ^ m3_q;
  wire [31:0] f1_c0 = ((f0_s0 & f0_c0) | (f1_p0 & m3_q)) << 1;
  always_ff @(posedge clk) begin
    d0_q <= {8'(a[15:12]*b[15:12]), 8'(a[11:8]*b[11:8]), 8'(a[7:4]*b[7:4]), 8'(a[3:0]*b[3:0])};
    d2_q <= {8'(a[15:12]*b[11:8]),  8'(a[11:8]*b[7:4]),  8'(a[7:4]*b[3:0])};
    d3_q <= {8'(a[11:8]*b[15:12]),  8'(a[7:4]*b[11:8]),  8'(a[3:0]*b[7:4])};
    d4_q <= {8'(a[15:12]*b[7:4]),   8'(a[11:8]*b[3:0])};
    d5_q <= {8'(a[7:4]*b[15:12]),   8'(a[3:0]*b[11:8])};
    d6_q <= 8'(a[15:12]*b[3:0]);
    d7_q <= 8'(a[3:0]*b[15:12]);
    m0_q <= s1_s0;
    m1_q <= s1_c0;
    m2_q <= s0_c1;
    m3_q <= t6;
    r0 <= f1_s0;
    r1 <= f1_c0;
  end
endmodule


module gemm_xpair_cs (input logic clk, input logic [15:0] a, b, output logic [32:0] r0, r1);
  logic [31:0] d0_q;
  logic [23:0] d2_q, d3_q;
  logic [15:0] d4_q, d5_q;
  logic [7:0]  d6_q, d7_q;
  logic [15:0] aq, bq;
  wire [32:0] t0 = {1'd0, d0_q};
  wire [32:0] t1 = {5'd0, d2_q, 4'd0};
  wire [32:0] t2 = {5'd0, d3_q, 4'd0};
  wire [32:0] t3 = {9'd0, d4_q, 8'd0};
  wire [32:0] t4 = {9'd0, d5_q, 8'd0};
  wire [32:0] t5 = {13'd0, d6_q, 12'd0};
  wire [32:0] t6 = {13'd0, d7_q, 12'd0};
  wire [32:0] t7 = {2'd0, aq, 15'd0};
  wire [32:0] t8 = {2'd0, bq, 15'd0};
  wire [32:0] s0_p0 = t0 ^ t1;
  wire [32:0] s0_s0 = s0_p0 ^ t2;
  wire [32:0] s0_c0 = ((t0 & t1) | (s0_p0 & t2)) << 1;
  wire [32:0] s0_p1 = t3 ^ t4;
  wire [32:0] s0_s1 = s0_p1 ^ t5;
  wire [32:0] s0_c1 = ((t3 & t4) | (s0_p1 & t5)) << 1;
  wire [32:0] s0_p2 = t6 ^ t7;
  wire [32:0] s0_s2 = s0_p2 ^ t8;
  wire [32:0] s0_c2 = ((t6 & t7) | (s0_p2 & t8)) << 1;
  wire [32:0] s1_p0 = s0_s0 ^ s0_c0;
  wire [32:0] s1_s0 = s1_p0 ^ s0_s1;
  wire [32:0] s1_c0 = ((s0_s0 & s0_c0) | (s1_p0 & s0_s1)) << 1;
  wire [32:0] s1_p1 = s0_c1 ^ s0_s2;
  wire [32:0] s1_s1 = s1_p1 ^ s0_c2;
  wire [32:0] s1_c1 = ((s0_c1 & s0_s2) | (s1_p1 & s0_c2)) << 1;
  logic [32:0] m0_q;
  logic [32:0] m1_q;
  logic [32:0] m2_q;
  logic [32:0] m3_q;
  wire [32:0] f0_p0 = m0_q ^ m1_q;
  wire [32:0] f0_s0 = f0_p0 ^ m2_q;
  wire [32:0] f0_c0 = ((m0_q & m1_q) | (f0_p0 & m2_q)) << 1;
  wire [32:0] f1_p0 = f0_s0 ^ f0_c0;
  wire [32:0] f1_s0 = f1_p0 ^ m3_q;
  wire [32:0] f1_c0 = ((f0_s0 & f0_c0) | (f1_p0 & m3_q)) << 1;
  always_ff @(posedge clk) begin
    d0_q <= {8'(a[15:12]*b[15:12]), 8'(a[11:8]*b[11:8]), 8'(a[7:4]*b[7:4]), 8'(a[3:0]*b[3:0])};
    d2_q <= {8'(a[15:12]*b[11:8]),  8'(a[11:8]*b[7:4]),  8'(a[7:4]*b[3:0])};
    d3_q <= {8'(a[11:8]*b[15:12]),  8'(a[7:4]*b[11:8]),  8'(a[3:0]*b[7:4])};
    d4_q <= {8'(a[15:12]*b[7:4]),   8'(a[11:8]*b[3:0])};
    d5_q <= {8'(a[7:4]*b[15:12]),   8'(a[3:0]*b[11:8])};
    d6_q <= 8'(a[15:12]*b[3:0]);
    d7_q <= 8'(a[3:0]*b[15:12]);
    aq <= a; bq <= b;
    m0_q <= s1_s0;
    m1_q <= s1_c0;
    m2_q <= s1_s1;
    m3_q <= s1_c1;
    r0 <= f1_s0;
    r1 <= f1_c0;
  end
endmodule


module gemm_wcorr #(parameter int LGE = 2) (
  input  logic                   clk,
  input  logic [16*(1<<LGE)-1:0] w,
  output logic [31+LGE:0]        ncw
);
  localparam int H  = 1 << (LGE - 1);
  localparam int E  = 1 << LGE;
  localparam int SW = 32 + LGE;
  logic [SW*E-1:0] rows;
  for (genvar t = 0; t < H; t++) begin : g_p
    logic [31:0] p0, p1;
    gemm_mul16_cs u (.clk(clk), .a(w[32*t +: 16]), .b(w[32*t+16 +: 16]), .r0(p0), .r1(p1));
    assign rows[SW*(2*t)   +: SW] = {{(SW-32){1'b0}}, p0};
    assign rows[SW*(2*t+1) +: SW] = {{(SW-32){1'b0}}, p1};
  end
  logic [SW-1:0] ws0, ws1;
  gemm_cstree #(.LGE(LGE), .W(SW)) tree (.clk(clk), .d(rows), .s0(ws0), .s1(ws1));
  gemm_cpa39 #(.SW(SW), .NEG(1)) cpa (.clk(clk), .a(ws0), .b(ws1), .cin_in(1'b0), .sum_o(ncw));
endmodule


module gemm_skewp #(parameter int LGE = 2, parameter int NS_C = 1, parameter int CX_PAD = 0) (
  input  logic                   clk,
  input  logic                   swap_t,
  input  logic [16*(1<<LGE)-1:0] x_in,
  output logic                   swap_o,
  output logic [16*(1<<LGE)-1:0]  x_o,
  output logic [31+LGE:0]         cx
);
  localparam int E   = 1 << LGE;
  localparam int H   = E / 2;
  localparam int S_C = H / NS_C;
  localparam int SW  = 32 + LGE;

  logic [SW*E-1:0] rows;
  logic [31:0]     xo_q [0:H-1];
  for (genvar t = 0; t < H; t++) begin : g_col
    localparam int G = t / S_C;
    logic [31:0] x0;
    logic [32:0] p0, p1;
    if (t == 0) begin : g_t0
      always_ff @(posedge clk) xo_q[0] <= x_in[31:0];
      assign x0       = xo_q[0];
    end else if (t == 1) begin : g_t1
      always_ff @(posedge clk) begin
        x0       <= x_in[32*t +: 32];
        xo_q[1]  <= x0;
      end
    end else if (t == 2) begin : g_t2
      logic [31:0] d1;
      always_ff @(posedge clk) begin
        x0       <= x_in[32*t +: 32];
        d1       <= x0;
        xo_q[2]  <= d1[31:0];
      end
    end else begin : g_tn
      logic [31:0] d [0:t-2];
      always_ff @(posedge clk) begin
        x0       <= x_in[32*t +: 32];
        d[0]     <= x0;
        xo_q[t]  <= d[t-2][31:0];
      end
      for (genvar k = 1; k < t - 1; k++) begin : g_dk
        always_ff @(posedge clk) d[k] <= d[k-1];
      end
    end
    gemm_xpair_cs xp (.clk(clk), .a(x0[15:0]), .b(x0[31:16]), .r0(p0), .r1(p1));
    if (t == 0) begin : g_swap0
      assign swap_o = swap_t;
    end
    assign x_o[32*t +: 32] = xo_q[t];
    assign rows[SW*(2*t)   +: SW] = {{(SW-33){1'b0}}, p0};
    assign rows[SW*(2*t+1) +: SW] = {{(SW-33){1'b0}}, p1};
  end

  logic [SW-1:0] xs0, xs1, cx_raw;
  gemm_cstree #(.LGE(LGE), .W(SW)) tree (.clk(clk), .d(rows), .s0(xs0), .s1(xs1));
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


module gemm_hi_skew #(parameter int W = 16) (
  input  logic         clk,
  input  logic [W-1:0] d,
  output logic [W-1:0] q
);
  always_ff @(posedge clk) q <= d;
endmodule


module gemm_arrayf_old #(parameter int LGE = 2, parameter int NS_R = 1, parameter int NS_C = 1,
                     parameter int WCORR_L = 9, parameter int S_PAD = 0) (
  input  logic                       clk,
  input  logic [NS_R-1:0]            rst_t,
  input  logic [(1<<LGE)-1:0]        ld0,
  input  logic [34*(1<<(LGE-1))-1:0] dw_d0,
  input  logic [31+LGE:0]            cw_d0,
  input  logic                       swap,
  input  logic [16*(1<<LGE)-1:0]     x,
  input  logic [31+LGE:0]            cx,
  input  logic                       a_rd, a_first,
  input  logic [LGE+2:0]             a_v,
  input  logic [NS_R-1:0]            r_rd_t,
  input  logic [NS_R*(LGE+3)-1:0]    r_v_t,
  input  logic [15:0]                mul,
  input  logic [5:0]                 shift,
  input  logic [15:0]                zp, lo, hi,
  output logic [16*(1<<LGE)-1:0]     y
);
  localparam int E    = 1 << LGE;
  localparam int H    = E / 2;
  localparam int S_R  = E / NS_R;
  localparam int DWW  = 34 * H;
  localparam int SW   = 32 + LGE;
  localparam int VW   = LGE + 3;


  logic [E+H-2:0]       swap_pipe;
  logic [DWW*(E+1)-1:0] ab;
  logic [SW*(E+1)-1:0]  cxv;
  logic [E:0]           ard, af;
  logic [VW*(E+1)-1:0]  av;
  logic [16*E-1:0]  mul_b, zp_b, lo_b, hi_b;
  logic [6*E-1:0]   sh_b;
  logic [15:0] mul_g[0:3], zp_g[0:3], lo_g[0:3], hi_g[0:3];
  logic [5:0] sh_g[0:3];
  logic [5:0] scale_sh_q;
  logic [15:0] scale_zp_q, scale_lo_q, scale_hi_q;

  always_ff @(posedge clk) swap_pipe <= {swap_pipe[E+H-3:0], swap};
  always_ff @(posedge clk) begin
    scale_sh_q  <= sh_b[5:0];
    scale_zp_q  <= zp_b[15:0];
    scale_lo_q  <= lo_b[15:0];
    scale_hi_q  <= hi_b[15:0];
  end
  for (genvar t = 0; t < H; t++) begin : g_ab0
    logic [13:0] hi_d1;
    gemm_hi_skew #(.W(14)) u_hs (
      .clk(clk),
      .d({x[32*t+15 -: 7], x[32*t+31 -: 7]}),
      .q(hi_d1));

    assign ab[34*t +: 9]      = x[32*t+16 +: 9];
    assign ab[34*t + 9 +: 8]  = {1'b0, hi_d1[6:0]};
    assign ab[34*t + 17 +: 9] = x[32*t    +: 9];
    assign ab[34*t + 26 +: 8] = {1'b0, hi_d1[13:7]};
  end
  assign cxv[SW-1:0]  = cx;
  assign ard[0]       = a_rd;
  assign af[0]        = a_first;
  assign av[VW-1:0]   = a_v;
  for (genvar g = 0; g < 4; g++) begin : g_param_root
    always_ff @(posedge clk) begin
      mul_g[g] <= mul;
      sh_g[g]  <= shift;
      zp_g[g]  <= zp;
      lo_g[g]  <= lo;
      hi_g[g]  <= hi;
    end
  end
  for (genvar i = 0; i < E; i++) begin : g_param_fanout
    localparam int G = (i * 4) / E;
    assign mul_b[16*i +: 16] = mul_g[G];
    assign sh_b[6*i +: 6]    = sh_g[G];
    assign zp_b[16*i +: 16]  = zp_g[G];
    assign lo_b[16*i +: 16]  = lo_g[G];
    assign hi_b[16*i +: 16]  = hi_g[G];
  end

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

  logic [E-1:0] ld_st, cld_st;
  for (genvar i = 0; i < E; i += 4) begin : g_ld4
    localparam int S = i / S_R;
    if (S == 0) begin : g_s0
      assign ld_st[i +: 4] = ld0[i +: 4];
    end else begin : g_sn
      gemm_ldd4 #(.D(S)) u_ld (.clk(clk), .rst(rst_t[S]), .d(ld0[i +: 4]), .q(ld_st[i +: 4]));
    end
    gemm_ldd4 #(.D(WCORR_L)) u_cld (.clk(clk), .rst(rst_t[S]), .d(ld_st[i +: 4]), .q(cld_st[i +: 4]));
  end

  logic [NS_C*E-1:0] ld_cg_v;
  for (genvar i = 0; i < E; i++) begin : g_ldcg
    localparam int S = i / S_R;
    gemm_ld_cg #(.NS_C(NS_C)) u_ldcg (
      .clk(clk), .rst(rst_t[S]), .ld(ld_st[i]), .ld_cg(ld_cg_v[NS_C*i +: NS_C]));
  end

  logic [SW*E-1:0] s0_end_v, s1_end_v;
  for (genvar i = 0; i < E; i++) begin : g_rc
    localparam int S = i / S_R;
    logic [H-1:0] swap_i, swap_d;
    for (genvar t = 0; t < H; t++) begin : g_swap
      localparam int N = i + t;
      if (N == 0) begin : g_n0
        assign swap_i[t] = swap;
      end else begin : g_nn
        assign swap_i[t] = swap_pipe[N-1];
      end
      assign swap_d[t] = swap_pipe[N];
    end
    gemm_row_cells #(.LGE(LGE), .NS_C(NS_C)) rc (
      .clk(clk),
      .ld_cg(ld_cg_v[NS_C*i +: NS_C]), .dw_d(dw_st[DWW*S +: DWW]),
      .swap_in(swap_i), .swap_delayed(swap_d), .ab_in(ab[DWW*i +: DWW]),
      .ab_out(ab[DWW*(i+1) +: DWW]),
      .s0_out(s0_end_v[SW*i +: SW]), .s1_out(s1_end_v[SW*i +: SW]));
  end

  logic [48*E-1:0] d0_v, d1_v;
  logic [E-1:0]    rsel_v;
  for (genvar i = 0; i < E; i++) begin : g_row
    localparam int S = i / S_R;
    gemm_rowf #(.LGE(LGE), .S_PAD(S_PAD)) row (
      .clk(clk),
      .cld(cld_st[i]), .cw_d(cw_st[SW*S +: SW]),
      .swap0_in(swap_pipe[i]), .swap_last_in(swap_pipe[i + H - 1]),
      .s0_in(s0_end_v[SW*i +: SW]), .s1_in(s1_end_v[SW*i +: SW]),
      .cx_in(cxv[SW*i +: SW]),
      .a_rd(ard[i]), .a_first(af[i]), .a_v(av[VW*i +: VW]),
      .r_rd(r_rd_t[S]), .r_v(r_v_t[VW*S +: VW]),
      .mul(mul_b[16*i +: 16]), .shift(sh_b[6*i +: 6]),
      .zp(zp_b[16*i +: 16]), .lo(lo_b[16*i +: 16]), .hi(hi_b[16*i +: 16]),
      .cx_out(cxv[SW*(i+1) +: SW]),
      .a_rd_o(ard[i+1]), .a_first_o(af[i+1]), .a_v_o(av[VW*(i+1) +: VW]),
      .d0_o(d0_v[48*i +: 48]), .d1_o(d1_v[48*i +: 48]), .r_sel_o(rsel_v[i]));
  end

  for (genvar i = 0; i < E; i++) begin : g_sc
    gemm_scale_n4_shared sc (
      .clk(clk), .d0(d0_v[48*i +: 48]), .d1(d1_v[48*i +: 48]), .sel(rsel_v[i]),
      .mul(mul_b[16*i +: 16]),
      .zp(scale_zp_q), .lo(scale_lo_q), .hi(scale_hi_q), .shift_q(scale_sh_q),
      .y(y[16*i +: 16]));
  end
endmodule

module gemm_arrayf #(parameter int LGE = 2, parameter int NS_R = 1, parameter int NS_C = 1,
                     parameter int WCORR_L = 9, parameter int S_PAD = 0) (
  input logic                       clk,
  input logic [NS_R-1:0]             rst_t,
  input logic [(1<<LGE)-1:0]         ld0,
  input logic [34*(1<<(LGE-1))-1:0]  dw_d0,
  input logic [31+LGE:0]             cw_d0,
  input logic                        swap,
  input logic [16*(1<<LGE)-1:0]      x,
  input logic [31+LGE:0]             cx,
  input logic                        a_rd, a_first,
  input logic [LGE+2:0]              a_v,
  input logic [NS_R-1:0]             r_rd_t,
  input logic [NS_R*(LGE+3)-1:0]     r_v_t,
  input logic [15:0]                 mul,
  input logic [5:0]                  shift,
  input logic [15:0]                 zp, lo, hi,
  output logic [16*(1<<LGE)-1:0]     y
);
  localparam int E = 1 << LGE;
  localparam int H = E / 2;
  localparam int GROUPS = 4;
  localparam int S_R = E / GROUPS;
  localparam int DWW = 34 * H;
  localparam int SW = 32 + LGE;
  localparam int VW = LGE + 3;
  localparam int SWP_SEG = S_R + H - 1;

  logic [SWP_SEG-1:0] swap_group [0:GROUPS-1];
  for (genvar s = 0; s < GROUPS; s++) begin : g_swap_group
    if (s == 0) begin : g_swap_seed
      always_ff @(posedge clk) swap_group[s] <= {swap_group[s][SWP_SEG-2:0], swap};
    end else begin : g_swap_chain
      always_ff @(posedge clk) swap_group[s] <= {swap_group[s][SWP_SEG-2:0], swap_group[s-1][S_R-1]};
    end
  end

  logic [DWW*(E+1)-1:0] ab;
  logic [SW*(E+1)-1:0]  cxv;
  logic [E:0]            ard, af;
  logic [VW*(E+1)-1:0]   av;
  logic [16*E-1:0]       mul_b, zp_b, lo_b, hi_b;
  logic [6*E-1:0]       sh_b;
  logic [15:0] mul_g[0:3], zp_g[0:3], lo_g[0:3], hi_g[0:3];
  logic [5:0] sh_g[0:3];
  logic [5:0] scale_sh_q;
  logic [15:0] scale_zp_q, scale_lo_q, scale_hi_q;

  assign cxv[SW-1:0] = cx;
  assign ard[0] = a_rd;
  assign af[0] = a_first;
  assign av[VW-1:0] = a_v;
  for (genvar t = 0; t < H; t++) begin : g_ab0
    logic [13:0] hi_d1;
    gemm_hi_skew #(.W(14)) u_hs (
      .clk(clk), .d({x[32*t+15 -: 7], x[32*t+31 -: 7]}), .q(hi_d1));
    assign ab[34*t +: 9]      = x[32*t+16 +: 9];
    assign ab[34*t + 9 +: 8]  = {1'b0, hi_d1[6:0]};
    assign ab[34*t + 17 +: 9] = x[32*t +: 9];
    assign ab[34*t + 26 +: 8] = {1'b0, hi_d1[13:7]};
  end
  for (genvar g = 0; g < 4; g++) begin : g_param_root
    always_ff @(posedge clk) begin
      mul_g[g] <= mul; sh_g[g] <= shift; zp_g[g] <= zp; lo_g[g] <= lo; hi_g[g] <= hi;
    end
  end
  for (genvar i = 0; i < E; i++) begin : g_param_fanout
    localparam int G = (i * 4) / E;
    assign mul_b[16*i +: 16] = mul_g[G];
    assign sh_b[6*i +: 6] = sh_g[G];
    assign zp_b[16*i +: 16] = zp_g[G];
    assign lo_b[16*i +: 16] = lo_g[G];
    assign hi_b[16*i +: 16] = hi_g[G];
  end
  always_ff @(posedge clk) begin
    scale_sh_q <= sh_b[5:0]; scale_zp_q <= zp_b[15:0];
    scale_lo_q <= lo_b[15:0]; scale_hi_q <= hi_b[15:0];
  end

  logic [E-1:0] ld_st, cld_st;
  for (genvar i = 0; i < E; i += 4) begin : g_ld4
    assign ld_st[i +: 4] = ld0[i +: 4];
    gemm_ldd4 #(.D(WCORR_L)) u_cld (.clk(clk), .rst(rst_t[0]), .d(ld_st[i +: 4]), .q(cld_st[i +: 4]));
  end
  logic [NS_C*E-1:0] ld_cg_v;
  for (genvar i = 0; i < E; i++) begin : g_ldcg
    gemm_ld_cg #(.NS_C(NS_C)) u_ldcg (.clk(clk), .rst(rst_t[0]), .ld(ld_st[i]), .ld_cg(ld_cg_v[NS_C*i +: NS_C]));
  end

  logic [NS_C*S_R-1:0] ld_cg_g [0:GROUPS-1];
  logic [S_R-1:0] cld_g [0:GROUPS-1];
  logic [DWW-1:0] ab_g_in [0:GROUPS-1], ab_g_out [0:GROUPS-1];
  logic [SW-1:0] cx_g_in [0:GROUPS-1], cx_g_out [0:GROUPS-1];
  logic ard_g_in [0:GROUPS-1], ard_g_out [0:GROUPS-1];
  logic af_g_in [0:GROUPS-1], af_g_out [0:GROUPS-1];
  logic [VW-1:0] av_g_in [0:GROUPS-1], av_g_out [0:GROUPS-1];
  logic [48*S_R-1:0] d0_g [0:GROUPS-1], d1_g [0:GROUPS-1];
  logic [S_R-1:0] rsel_g [0:GROUPS-1];
  assign ab_g_in[0] = ab[DWW*0 +: DWW];
  assign cx_g_in[0] = cxv[SW*0 +: SW];
  assign ard_g_in[0] = ard[0]; assign af_g_in[0] = af[0]; assign av_g_in[0] = av[0 +: VW];
  for (genvar s = 1; s < GROUPS; s++) begin : g_group_chain
    assign ab_g_in[s] = ab_g_out[s-1]; assign cx_g_in[s] = cx_g_out[s-1];
    assign ard_g_in[s] = ard_g_out[s-1]; assign af_g_in[s] = af_g_out[s-1]; assign av_g_in[s] = av_g_out[s-1];
  end
  for (genvar s = 0; s < GROUPS; s++) begin : g_group_bits
    for (genvar r = 0; r < S_R; r++) begin : g_bits
      assign ld_cg_g[s][NS_C*r +: NS_C] = ld_cg_v[NS_C*(S_R*s+r) +: NS_C];
      assign cld_g[s][r] = cld_st[S_R*s+r];
    end
  end
  for (genvar s = 0; s < GROUPS; s++) begin : g_row_group
    gemm_row_group #(.LGE(LGE), .NS_C(NS_C), .S_PAD(S_PAD), .ROWS(S_R), .GROUP_INDEX(s)) group (
      .clk(clk), .ld_cg(ld_cg_g[s]), .dw_d(dw_d0), .cw_d(cw_d0),
      .swap_seed(swap), .swap_prev_tail(s ? swap_group[s-1][S_R-1] : 1'b0), .swap_group(swap_group[s]),
      .ab_in(ab_g_in[s]), .ab_out(ab_g_out[s]), .cx_in(cx_g_in[s]), .cx_out(cx_g_out[s]),
      .ard_in(ard_g_in[s]), .ard_out(ard_g_out[s]), .af_in(af_g_in[s]), .af_out(af_g_out[s]),
      .av_in(av_g_in[s]), .av_out(av_g_out[s]), .r_rd(r_rd_t[0]), .r_v(r_v_t[VW*0 +: VW]),
      .mul_b(mul_b[16*S_R*s +: 16*S_R]), .sh_b(sh_b[6*S_R*s +: 6*S_R]),
      .zp_b(zp_b[16*S_R*s +: 16*S_R]), .lo_b(lo_b[16*S_R*s +: 16*S_R]), .hi_b(hi_b[16*S_R*s +: 16*S_R]),
      .cld(cld_g[s]), .d0_o(d0_g[s]), .d1_o(d1_g[s]), .rsel_o(rsel_g[s]));
  end
  for (genvar s = 0; s < GROUPS; s++) begin : g_scale
    for (genvar r = 0; r < S_R; r++) begin : g_sc
      gemm_scale_n4_shared sc (.clk(clk), .d0(d0_g[s][48*r +: 48]), .d1(d1_g[s][48*r +: 48]), .sel(rsel_g[s][r]),
        .mul(mul_b[16*(S_R*s+r) +: 16]), .zp(scale_zp_q), .lo(scale_lo_q), .hi(scale_hi_q), .shift_q(scale_sh_q),
        .y(y[16*(S_R*s+r) +: 16]));
    end
  end
endmodule

module gemm_row_group #(parameter int LGE = 2, parameter int NS_C = 1,
                        parameter int S_PAD = 0, parameter int ROWS = 1,
                        parameter int GROUP_INDEX = 0) (
  input logic clk,
  input logic [NS_C*ROWS-1:0] ld_cg,
  input logic [34*(1<<(LGE-1))-1:0] dw_d,
  input logic [31+LGE:0] cw_d,
  input logic swap_seed, swap_prev_tail,
  input logic [ROWS+(1<<(LGE-1))-2:0] swap_group,
  input logic [34*(1<<(LGE-1))-1:0] ab_in,
  output logic [34*(1<<(LGE-1))-1:0] ab_out,
  input logic [31+LGE:0] cx_in,
  output logic [31+LGE:0] cx_out,
  input logic ard_in, output logic ard_out,
  input logic af_in, output logic af_out,
  input logic [LGE+2:0] av_in, output logic [LGE+2:0] av_out,
  input logic r_rd, input logic [LGE+2:0] r_v,
  input logic [16*ROWS-1:0] mul_b, input logic [6*ROWS-1:0] sh_b,
  input logic [16*ROWS-1:0] zp_b, input logic [16*ROWS-1:0] lo_b, input logic [16*ROWS-1:0] hi_b,
  input logic [ROWS-1:0] cld,
  output logic [48*ROWS-1:0] d0_o, output logic [48*ROWS-1:0] d1_o, output logic [ROWS-1:0] rsel_o
);
  localparam int E = 1 << LGE; localparam int H = E/2; localparam int DWW = 34*H; localparam int SW = 32+LGE; localparam int VW = LGE+3;
  logic [DWW-1:0] ab [0:ROWS]; logic [SW-1:0] cxv [0:ROWS]; logic ard [0:ROWS], af [0:ROWS]; logic [VW-1:0] av [0:ROWS];
  logic [SW-1:0] s0_end_v [0:ROWS-1], s1_end_v [0:ROWS-1];
  assign ab[0]=ab_in; assign cxv[0]=cx_in; assign ard[0]=ard_in; assign af[0]=af_in; assign av[0]=av_in;
  assign ab_out=ab[ROWS]; assign cx_out=cxv[ROWS]; assign ard_out=ard[ROWS]; assign af_out=af[ROWS]; assign av_out=av[ROWS];
  for (genvar i=0;i<ROWS;i++) begin : g_row
    logic [H-1:0] swap_i, swap_d;
    for (genvar t=0;t<H;t++) begin : g_swap
      localparam int K=i+t;
      if (GROUP_INDEX==0 && i==0 && t==0) assign swap_i[t]=swap_seed;
      else if (K==0) assign swap_i[t]=swap_prev_tail;
      else assign swap_i[t]=swap_group[K-1];
      assign swap_d[t]=swap_group[K];
    end
    gemm_row_cells #(.LGE(LGE), .NS_C(NS_C)) rc (.clk(clk), .ld_cg(ld_cg[NS_C*i +: NS_C]), .dw_d(dw_d), .swap_in(swap_i), .swap_delayed(swap_d), .ab_in(ab[i]), .ab_out(ab[i+1]), .s0_out(s0_end_v[i]), .s1_out(s1_end_v[i]));
    gemm_rowf #(.LGE(LGE), .S_PAD(S_PAD)) row (.clk(clk), .cld(cld[i]), .cw_d(cw_d), .swap0_in(swap_group[i]), .swap_last_in(swap_group[i+H-1]), .s0_in(s0_end_v[i]), .s1_in(s1_end_v[i]), .cx_in(cxv[i]), .a_rd(ard[i]), .a_first(af[i]), .a_v(av[i]), .r_rd(r_rd), .r_v(r_v), .mul(mul_b[16*i +: 16]), .shift(sh_b[6*i +: 6]), .zp(zp_b[16*i +: 16]), .lo(lo_b[16*i +: 16]), .hi(hi_b[16*i +: 16]), .cx_out(cxv[i+1]), .a_rd_o(ard[i+1]), .a_first_o(af[i+1]), .a_v_o(av[i+1]), .d0_o(d0_o[48*i +: 48]), .d1_o(d1_o[48*i +: 48]), .r_sel_o(rsel_o[i]));
  end
endmodule

module gemm_ld_cg #(parameter int NS_C = 1) (
  input  logic            clk,
  input  logic            rst,
  input  logic            ld,
  output logic [NS_C-1:0] ld_cg
);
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
endmodule


module gemm_row_cells #(parameter int LGE = 2, parameter int NS_C = 1) (
  input  logic                       clk,
  input  logic [NS_C-1:0]            ld_cg,
  input  logic [34*(1<<(LGE-1))-1:0] dw_d,
  input  logic [(1<<(LGE-1))-1:0]    swap_in,
  input  logic [(1<<(LGE-1))-1:0]    swap_delayed,
  input  logic [34*(1<<(LGE-1))-1:0] ab_in,
  output logic [34*(1<<(LGE-1))-1:0] ab_out,
  output logic [31+LGE:0]            s0_out, s1_out
);
  localparam int E   = 1 << LGE;
  localparam int H   = E / 2;
  localparam int S_C = H / NS_C;
  localparam int SW  = 32 + LGE;

  logic [SW-1:0] s0 [0:H];
  logic [SW-1:0] s1 [0:H];
  assign s0[0] = '0;
  assign s1[0] = '0;

  for (genvar t = 0; t < H; t++) begin : g_cell
    gemm_cell_3a_4s #(.SW(SW)) u (
      .clk(clk), .ld(ld_cg[t / S_C]), .dw_d(dw_d[34*t +: 34]), .swap_in(swap_in[t]),
      .swap_delayed(swap_delayed[t]),
      .alo_in(ab_in[34*t +: 9]),     .ahi_in(ab_in[34*t + 9 +: 8]),
      .blo_in(ab_in[34*t + 17 +: 9]), .bhi_in(ab_in[34*t + 26 +: 8]),
      .s0_in(s0[t]), .s1_in(s1[t]),
      .alo_out(ab_out[34*t +: 9]),     .ahi_out(ab_out[34*t + 9 +: 8]),
      .blo_out(ab_out[34*t + 17 +: 9]), .bhi_out(ab_out[34*t + 26 +: 8]),
      .s0_out(s0[t+1]), .s1_out(s1[t+1]));
  end
  assign s0_out = s0[H];
  assign s1_out = s1[H];
endmodule


module gemm_rowf #(parameter int LGE = 2, parameter int S_PAD = 0) (
  input  logic                       clk,
  input  logic                       cld,
  input  logic [31+LGE:0]            cw_d,
  input  logic                       swap0_in,
  input  logic                       swap_last_in,
  input  logic [31+LGE:0]            s0_in, s1_in,
  input  logic [31+LGE:0]            cx_in,
  input  logic                       a_rd, a_first,
  input  logic [LGE+2:0]             a_v,
  input  logic                       r_rd,
  input  logic [LGE+2:0]             r_v,
  input  logic [15:0]                mul,
  input  logic [5:0]                 shift,
  input  logic [15:0]                zp, lo, hi,
  output logic [31+LGE:0]            cx_out,
  output logic                       a_rd_o, a_first_o,
  output logic [LGE+2:0]             a_v_o,
  output logic [47:0]                d0_o, d1_o,
  output logic                       r_sel_o
);
  localparam int SW  = 32 + LGE;
  localparam int VW  = LGE + 3;

  logic [3+S_PAD:0] swapl_sr;
  logic [SW-1:0]    cw_sh, cw_act;
  if (LGE < 4) begin : g_cwm

    logic [2:0]    swap0_sr;
    logic [SW-1:0] cw_mid;
    always_ff @(posedge clk) begin
      swap0_sr <= {swap0_sr[1:0], swap0_in};
      if (swap0_sr[2])        cw_mid <= cw_sh;
      if (swapl_sr[3+S_PAD])  cw_act <= cw_mid;
    end
  end else begin : g_cwd

    always_ff @(posedge clk) begin
      if (swapl_sr[3+S_PAD])  cw_act <= cw_sh;
    end
  end

  logic [SW-1:0] se0, se1;
  if (S_PAD == 0) begin : g_sp0
    assign se0 = s0_in;
    assign se1 = s1_in;
  end else if (S_PAD == 1) begin : g_sp1
    logic [SW-1:0] d0_p, d1_p;
    always_ff @(posedge clk) begin d0_p <= s0_in; d1_p <= s1_in; end
    assign se0 = d0_p;
    assign se1 = d1_p;
  end else begin : g_spn
    logic [SW*S_PAD-1:0] d0_p, d1_p;
    always_ff @(posedge clk) begin
      d0_p <= {d0_p[SW*(S_PAD-1)-1:0], s0_in};
      d1_p <= {d1_p[SW*(S_PAD-1)-1:0], s1_in};
    end
    assign se0 = d0_p[SW*(S_PAD-1) +: SW];
    assign se1 = d1_p[SW*(S_PAD-1) +: SW];
  end

  logic [SW-1:0] nc, cs0_s, cs0_c, cs_s_q, cs_c_q, ip_r;
  assign nc    = ~cx_in;
  assign cs0_s = se0 ^ se1 ^ cw_act;
  assign cs0_c = ((se0 & se1) | (se0 & cw_act) | (se1 & cw_act)) << 1;
  gemm_cpa39 #(.SW(SW)) u_ipcpa (.clk(clk), .a(cs_s_q), .b(cs_c_q), .cin_in(1'b1), .sum_o(ip_r));


  logic          r_sel;
  logic [1:0]    rd_oh_lo, rd_oh_hi;
  logic          wr_en_q;
  logic [VW-1:0] wr_v_q;
  logic [47:0]   d0, d1, wd, rd_d;
  logic [43:0]   u0_q, u1_q;
  logic [3:0]    c_q;
  logic          rd0, rd1, wr0, wr1;
  logic [8:0]    ad0, ad1, a_addr, r_addr, w_addr;
  assign a_addr = 9'({a_v[VW-1:2], a_v[0]});
  assign r_addr = 9'({r_v[VW-1:2], r_v[0]});
  assign w_addr = 9'({wr_v_q[VW-1:2], wr_v_q[0]});
  assign wr0 = wr_en_q & ~wr_v_q[1];
  assign wr1 = wr_en_q &  wr_v_q[1];
  assign rd0 = (a_rd & ~a_v[1]) | (r_rd & ~r_v[1]);
  assign rd1 = (a_rd &  a_v[1]) | (r_rd &  r_v[1]);
  assign ad0 = wr0 ? w_addr : a_rd ? a_addr : r_addr;
  assign ad1 = wr1 ? w_addr : a_rd ? a_addr : r_addr;
  assign rd_d[23:0]  = ({24{rd_oh_lo[0]}} & d0[23:0])  | ({24{rd_oh_lo[1]}} & d1[23:0]);
  assign rd_d[47:24] = ({24{rd_oh_hi[0]}} & d0[47:24]) | ({24{rd_oh_hi[1]}} & d1[47:24]);


  wire [3:0] a0 = {1'b0, u0_q[2:0]}   + {1'b0, u1_q[2:0]};
  wire [3:0] m00= {1'b0, u0_q[5:3]}   + {1'b0, u1_q[5:3]};
  wire [3:0] m01= {1'b0, u0_q[5:3]}   + {1'b0, u1_q[5:3]}   + 4'd1;
  wire [3:0] h00= {1'b0, u0_q[8:6]}   + {1'b0, u1_q[8:6]};
  wire [3:0] h01= {1'b0, u0_q[8:6]}   + {1'b0, u1_q[8:6]}   + 4'd1;
  wire [9:0] lm0 = {(a0[3]?m01[3]:m00[3]) ? h01 : h00, a0[3] ? m01[2:0] : m00[2:0], a0[2:0]};
  wire [3:0] a1 = {1'b0, u0_q[11:9]}  + {1'b0, u1_q[11:9]}  + {3'd0, c_q[0]};
  wire [3:0] m10= {1'b0, u0_q[14:12]} + {1'b0, u1_q[14:12]};
  wire [3:0] m11= {1'b0, u0_q[14:12]} + {1'b0, u1_q[14:12]} + 4'd1;
  wire [3:0] h10= {1'b0, u0_q[17:15]} + {1'b0, u1_q[17:15]};
  wire [3:0] h11= {1'b0, u0_q[17:15]} + {1'b0, u1_q[17:15]} + 4'd1;
  wire [9:0] lm1 = {(a1[3]?m11[3]:m10[3]) ? h11 : h10, a1[3] ? m11[2:0] : m10[2:0], a1[2:0]};
  wire [3:0] a2 = {1'b0, u0_q[20:18]} + {1'b0, u1_q[20:18]} + {3'd0, c_q[1]};
  wire [3:0] m20= {1'b0, u0_q[23:21]} + {1'b0, u1_q[23:21]};
  wire [3:0] m21= {1'b0, u0_q[23:21]} + {1'b0, u1_q[23:21]} + 4'd1;
  wire [3:0] h20= {1'b0, u0_q[26:24]} + {1'b0, u1_q[26:24]};
  wire [3:0] h21= {1'b0, u0_q[26:24]} + {1'b0, u1_q[26:24]} + 4'd1;
  wire [9:0] lm2 = {(a2[3]?m21[3]:m20[3]) ? h21 : h20, a2[3] ? m21[2:0] : m20[2:0], a2[2:0]};
  wire [3:0] a3 = {1'b0, u0_q[29:27]} + {1'b0, u1_q[29:27]} + {3'd0, c_q[2]};
  wire [3:0] m30= {1'b0, u0_q[32:30]} + {1'b0, u1_q[32:30]};
  wire [3:0] m31= {1'b0, u0_q[32:30]} + {1'b0, u1_q[32:30]} + 4'd1;
  wire [3:0] h30= {1'b0, u0_q[35:33]} + {1'b0, u1_q[35:33]};
  wire [3:0] h31= {1'b0, u0_q[35:33]} + {1'b0, u1_q[35:33]} + 4'd1;
  wire [9:0] lm3 = {(a3[3]?m31[3]:m30[3]) ? h31 : h30, a3[3] ? m31[2:0] : m30[2:0], a3[2:0]};
  wire [3:0] a4 = {1'b0, u0_q[38:36]} + {1'b0, u1_q[38:36]} + {3'd0, c_q[3]};
  wire [3:0] m40= {1'b0, u0_q[41:39]} + {1'b0, u1_q[41:39]};
  wire [3:0] m41= {1'b0, u0_q[41:39]} + {1'b0, u1_q[41:39]} + 4'd1;
  wire [1:0] h40= u0_q[43:42]         + u1_q[43:42];
  wire [1:0] h41= u0_q[43:42]         + u1_q[43:42]         + 2'd1;
  wire [7:0] lm4 = {(a4[3]?m41[3]:m40[3]) ? h41 : h40, a4[3] ? m41[2:0] : m40[2:0], a4[2:0]};
  assign wd = {lm3[9], lm2[9], lm1[9], lm0[9], lm4, lm3[8:0], lm2[8:0], lm1[8:0], lm0[8:0]};

  srambank_128x4x48_6t122 m0 (.clk(clk), .ADDRESS(ad0), .wd(wd), .banksel(rd0 | wr0), .read(rd0 & ~wr0),
                              .write(wr0), .dataout(d0));
  srambank_128x4x48_6t122 m1 (.clk(clk), .ADDRESS(ad1), .wd(wd), .banksel(rd1 | wr1), .read(rd1 & ~wr1),
                              .write(wr1), .dataout(d1));

  always_ff @(posedge clk) begin
    if (cld) cw_sh <= cw_d;
    swapl_sr  <= {swapl_sr[2+S_PAD:0], swap_last_in};
    cx_out    <= cx_in;
    cs_s_q    <= cs0_s ^ cs0_c ^ nc;
    cs_c_q    <= ((cs0_s & cs0_c) | (cs0_s & nc) | (cs0_c & nc)) << 1;
    a_rd_o    <= a_rd;
    a_first_o <= a_first;
    a_v_o     <= a_v;
    rd_oh_lo  <= {~a_first & a_v[1], ~a_first & ~a_v[1]};
    rd_oh_hi  <= {~a_first & a_v[1], ~a_first & ~a_v[1]};
    wr_en_q   <= a_rd_o;
    wr_v_q    <= a_v_o;
    u0_q      <= {{(44-SW){ip_r[SW-1]}}, ip_r};
    u1_q      <= rd_d[43:0];
    c_q       <= rd_d[47:44];
    if (r_rd) r_sel <= r_v[1];
  end

  assign d0_o    = d0;
  assign d1_o    = d1;
  assign r_sel_o = r_sel;
endmodule


module gemm_cell_3a_4s #(parameter int SW = 39) (
  input  logic          clk,
  input  logic          ld,
  input  logic [33:0]   dw_d,
  input  logic          swap_in,
  input  logic          swap_delayed,
  input  logic [8:0]    alo_in, blo_in,
  input  logic [7:0]    ahi_in, bhi_in,
  input  logic [SW-1:0] s0_in, s1_in,
  output logic [8:0]    alo_out, blo_out,
  output logic [7:0]    ahi_out, bhi_out,
  output logic [SW-1:0] s0_out, s1_out
);
  logic [33:0] dw_sh;
  logic [8:0]  dwa_lo, dwb_lo, alo_d1, blo_d1, alo_d2, a3lo9_q;
  logic [9:0]  alo_s_q, blo_s_q;
  logic [7:0]  dwa_hi, dwb_hi, a3lo_d1, ahi_d1;
  logic [9:0]  a3hi_q;
  logic        b16_q;
  logic [8:0]  is1_q, is2_q, is3_q;
  wire [15:0]  mask_b0 = {1'b0, bhi_out[6:0], blo_d1[8:1]};
  wire [15:0]  mask_b1 = {bhi_out[6:0], blo_d1};
  wire [15:0]  mask_is1 = (~mask_b0 & mask_b1 & 16'h5555) | {bhi_out[7], 14'd0, 1'b0};
  wire [15:0]  mask_is2 = mask_b0 & ~mask_b1 & 16'h5555;
  wire [15:0]  mask_is3 = mask_b0 &  mask_b1 & 16'h5555;
  assign alo_out = alo_s_q[8:0];
  assign blo_out = blo_s_q[8:0];
  logic [28:0] u0_q, u0_d;
  logic [19:0] u1_q, u1_d;
  logic [24:0] t0_q, t0_d;
  logic [20:0] t1_q, t1_d;
  logic [SW-1:0] ns0, ns1;
  always_comb begin
    logic [18:0] a1, a2, a3m;
    logic [22:0] c0, c1, c2, p, v0, v1, w0, w1;
    logic [28:0] ua, ub, uc, up;
    logic [38:0] sa, sb, sc, sd, su0, su1, sp;
    a1  = {2'd0, ahi_d1, alo_d2};
    a2  = {1'b0, ahi_d1, alo_d2, 1'b0};
    a3m = {a3hi_q, a3lo_d1, alo_d2[0]};

    c0 = {4'd0, (is1_q[0]  ? a1 : 19'd0) | (is2_q[0]  ? a2 : 19'd0) | (is3_q[0]  ? a3m : 19'd0)};
    c1 = {2'd0, (is1_q[1]  ? a1 : 19'd0) | (is2_q[1]  ? a2 : 19'd0) | (is3_q[1]  ? a3m : 19'd0), 2'd0};
    c2 = {      (is1_q[2]  ? a1 : 19'd0) | (is2_q[2]  ? a2 : 19'd0) | (is3_q[2]  ? a3m : 19'd0), 4'd0};
    p  = c0 ^ c1; v0 = p ^ c2; v1 = ((c0 & c1) | (p & c2)) << 1;
    c0 = {4'd0, (is1_q[3]  ? a1 : 19'd0) | (is2_q[3]  ? a2 : 19'd0) | (is3_q[3]  ? a3m : 19'd0)};
    c1 = {2'd0, (is1_q[4]  ? a1 : 19'd0) | (is2_q[4]  ? a2 : 19'd0) | (is3_q[4]  ? a3m : 19'd0), 2'd0};
    c2 = {      (is1_q[5]  ? a1 : 19'd0) | (is2_q[5]  ? a2 : 19'd0) | (is3_q[5]  ? a3m : 19'd0), 4'd0};
    p  = c0 ^ c1; w0 = p ^ c2; w1 = ((c0 & c1) | (p & c2)) << 1;
    ua = {6'd0, v0}; ub = {6'd0, v1}; uc = {w0, 6'd0};
    up = ua ^ ub; u0_d = up ^ uc;
    ua = (ua & ub) | (up & uc);
    u1_d = ua[22:3];
    c0 = {4'd0, (is1_q[6]  ? a1 : 19'd0) | (is2_q[6]  ? a2 : 19'd0) | (is3_q[6]  ? a3m : 19'd0)};
    c1 = {2'd0, (is1_q[7]  ? a1 : 19'd0) | (is2_q[7]  ? a2 : 19'd0) | (is3_q[7]  ? a3m : 19'd0), 2'd0};
    c2 = {2'd0, (is1_q[8]  ? a1[16:0] : 17'd0), 4'd0};
    p  = c0 ^ c1; v0 = p ^ c2; v1 = ((c0 & c1) | (p & c2)) << 1;
    ua = {10'd0, w1[21:3]}; ub = {5'd0, v0[20:0], 3'd0}; uc = {4'd0, v1[21:3], 6'd0};
    up = ua ^ ub; t0_d = up[24:0] ^ uc[24:0];
    ua = ((ua & ub) | (up & uc)) << 1;
    t1_d = ua[24:4];

    sa = {10'd0, u0_q}; sb = {15'd0, u1_q, 4'd0}; sc = {5'd0, t0_q, 9'd0}; sd = {5'd0, t1_q, 13'd0};
    sp = sa ^ sb; su0 = sp ^ sd; su1 = ((sa & sb) | (sp & sd)) << 1;
    sp = sc ^ 39'(s0_in); sa = sp ^ 39'(s1_in); sb = ((sc & 39'(s0_in)) | (sp & 39'(s1_in))) << 1;
    sp = su0 ^ su1; sc = sp ^ sa; sd = ((su0 & su1) | (sp & sa)) << 1;
    sp = sc ^ sd;   su0 = sp ^ sb; su1 = ((sc & sd) | (sp & sb)) << 1;
    ns0 = su0[SW-1:0]; ns1 = su1[SW-1:0];
  end
  always_ff @(posedge clk) begin
    if (ld) dw_sh <= dw_d;
    if (swap_in)  begin dwa_lo <= dw_sh[8:0];  dwb_lo <= dw_sh[25:17]; end
    if (swap_delayed) begin dwa_hi <= dw_sh[16:9]; dwb_hi <= dw_sh[33:26]; end
    alo_s_q <= {1'b0, alo_in} + {1'b0, dwa_lo};
    blo_s_q <= {1'b0, blo_in} + {1'b0, dwb_lo};
    ahi_out <= ahi_in + dwa_hi + {7'd0, alo_s_q[9]};
    bhi_out <= bhi_in + dwb_hi + {7'd0, blo_s_q[9]};
    alo_d1  <= alo_s_q[8:0]; blo_d1 <= blo_s_q[8:0];
    a3lo9_q <= 9'(({1'b0, alo_s_q[8:0]} + {1'b0, alo_s_q[7:0], 1'b0}) >> 1);
    alo_d2  <= alo_d1; ahi_d1 <= ahi_out; a3lo_d1 <= a3lo9_q[7:0];
    a3hi_q  <= {2'd0, ahi_out} + {1'b0, ahi_out, alo_d1[8]} + {9'd0, a3lo9_q[8]};
    is1_q <= {mask_is1[15], mask_is1[14], mask_is1[12], mask_is1[10], mask_is1[8], mask_is1[6], mask_is1[4], mask_is1[2], mask_is1[0]};
    is2_q <= {mask_is2[15], mask_is2[14], mask_is2[12], mask_is2[10], mask_is2[8], mask_is2[6], mask_is2[4], mask_is2[2], mask_is2[0]};
    is3_q <= {mask_is3[15], mask_is3[14], mask_is3[12], mask_is3[10], mask_is3[8], mask_is3[6], mask_is3[4], mask_is3[2], mask_is3[0]};
    u0_q <= u0_d; u1_q <= u1_d; t0_q <= t0_d; t1_q <= t1_d;
    s0_out <= ns0; s1_out <= ns1;
  end
endmodule


module gemm_sc_head (
  input  logic        clk,
  input  logic [47:0] d0, d1,
  input  logic        sel,
  output logic [43:0] a_q
);
  logic [47:0] raw_q;
  logic [8:0]  u0_low9, u0_s0;
  logic        u0_cy, u1_cy;
  logic [25:0] u0_ra, u0_rc;
  logic [17:0] u1_low18;
  logic [12:0] u1_s1, u1_ra2, u1_rc2;
  wire [43:0] cvec = {7'd0, raw_q[47], 8'd0, raw_q[46], 8'd0, raw_q[45], 8'd0, raw_q[44], 9'd0};
  always_ff @(posedge clk) begin
    raw_q    <= sel ? d1 : d0;
    u0_low9  <= raw_q[8:0];
    {u0_cy, u0_s0} <= {1'b0, raw_q[17:9]} + {9'd0, raw_q[44]};
    u0_ra    <= raw_q[43:18]; u0_rc <= cvec[43:18];
    u1_low18 <= {u0_s0, u0_low9};
    {u1_cy, u1_s1} <= {1'b0, u0_ra[12:0]} + {1'b0, u0_rc[12:0]} + {13'd0, u0_cy};
    u1_ra2   <= u0_ra[25:13]; u1_rc2 <= u0_rc[25:13];
    a_q      <= {u1_ra2 + u1_rc2 + {12'd0, u1_cy}, u1_s1, u1_low18};
  end
endmodule


module gemm_sc_mul (
  input  logic        clk,
  input  logic [43:0] a_q,
  input  logic [15:0] mul,
  output logic [59:0] ps_q, pc_q
);
  logic [43:0] a_d1, a_d2, a_d3, a_d4, a_d5;
  logic [8:0]  a3_0_q;
  logic [17:0] a3_1_q;
  logic [26:0] a3_2_q;
  logic [35:0] a3_3_q;
  logic [45:0] a3_q;
  logic        a3_c0, a3_c1, a3_c2, a3_c3;
  logic [15:0] m_q;
  logic [59:0] v0_q, v1_q, w0_q, w1_q, c0_q, c1_q;
  logic [59:0] v0_d, v1_d, w0_d, w1_d, c0_d, c1_d, ns0, ns1;
  always_comb begin
    logic [45:0] lut [0:3];
    logic [45:0] p0, p1, p2;
    logic [59:0] r0, r1, r2, s0, s1, q;
    lut[0] = 46'd0;
    lut[1] = {{2{a_d5[43]}}, a_d5};
    lut[2] = {a_d5[43], a_d5, 1'b0};
    lut[3] = a3_q;
    p0 = lut[m_q[1:0]]; p1 = lut[m_q[3:2]]; p2 = lut[m_q[5:4]];
    r0 = {14'd0, ~p0[45], p0[44:0]};
    r1 = {12'd0, ~p1[45], p1[44:0], 2'd0};
    r2 = {10'd0, ~p2[45], p2[44:0], 4'd0};
    q = r0 ^ r1; v0_d = q ^ r2; v1_d = ((r0 & r1) | (q & r2)) << 1;
    p0 = lut[m_q[7:6]]; p1 = lut[m_q[9:8]]; p2 = lut[m_q[11:10]];
    r0 = { 8'd0, ~p0[45], p0[44:0], 6'd0};
    r1 = { 6'd0, ~p1[45], p1[44:0], 8'd0};
    r2 = { 4'd0, ~p2[45], p2[44:0], 10'd0};
    q = r0 ^ r1; w0_d = q ^ r2; w1_d = ((r0 & r1) | (q & r2)) << 1;
    p0 = lut[m_q[13:12]]; p1 = lut[m_q[15:14]];
    r0 = { 2'd0, ~p0[45], p0[44:0], 12'd0};
    r1 = {       ~p1[45], p1[44:0], 14'd0};
    q = r0 ^ r1; c0_d = q ^ 60'h555600000000000;
    c1_d = ((r0 & r1) | (q & 60'h555600000000000)) << 1;
    q = v0_q ^ v1_q; r0 = q ^ w0_q; r1 = ((v0_q & v1_q) | (q & w0_q)) << 1;
    q = w1_q ^ c0_q; s0 = q ^ c1_q; s1 = ((w1_q & c0_q) | (q & c1_q)) << 1;
    q = r0 ^ r1;     r2 = q ^ s0;   r1 = ((r0 & r1) | (q & s0)) << 1;
    q = r2 ^ r1;    ns0 = q ^ s1;  ns1 = ((r2 & r1) | (q & s1)) << 1;
  end
  wire [45:0] s0x = {{2{a_q[43]}},  a_q},  s0y = {a_q[43],  a_q,  1'b0};
  wire [45:0] s1x = {{2{a_d1[43]}}, a_d1}, s1y = {a_d1[43], a_d1, 1'b0};
  wire [45:0] s2x = {{2{a_d2[43]}}, a_d2}, s2y = {a_d2[43], a_d2, 1'b0};
  wire [45:0] s3x = {{2{a_d3[43]}}, a_d3}, s3y = {a_d3[43], a_d3, 1'b0};
  wire [45:0] s4x = {{2{a_d4[43]}}, a_d4}, s4y = {a_d4[43], a_d4, 1'b0};
  always_ff @(posedge clk) begin
    m_q  <= mul;
    a_d1 <= a_q; a_d2 <= a_d1; a_d3 <= a_d2; a_d4 <= a_d3; a_d5 <= a_d4;
    {a3_c0, a3_0_q}        <= {1'b0, s0x[8:0]}   + {1'b0, s0y[8:0]};
    {a3_c1, a3_1_q[17:9]}  <= {1'b0, s1x[17:9]}  + {1'b0, s1y[17:9]}  + {9'd0, a3_c0};
    a3_1_q[8:0]            <= a3_0_q;
    {a3_c2, a3_2_q[26:18]} <= {1'b0, s2x[26:18]} + {1'b0, s2y[26:18]} + {9'd0, a3_c1};
    a3_2_q[17:0]           <= a3_1_q;
    {a3_c3, a3_3_q[35:27]} <= {1'b0, s3x[35:27]} + {1'b0, s3y[35:27]} + {9'd0, a3_c2};
    a3_3_q[26:0]           <= a3_2_q;
    a3_q                   <= {s4x[45:36] + s4y[45:36] + {9'd0, a3_c3}, a3_3_q};
    v0_q <= v0_d; v1_q <= v1_d; w0_q <= w0_d; w1_q <= w1_d; c0_q <= c0_d; c1_q <= c1_d;
    ps_q <= ns0; pc_q <= ns1;
  end
endmodule


module gemm_sc_cpa (
  input  logic        clk,
  input  logic [59:0] ps_q, pc_q,
  output logic [59:0] p_q
);
  logic        k0_cy, k1_cy, k2_cy, k3_cy, k4_cy, k5_cy;
  logic [8:0]  k0_lo; logic [50:0] k0_sh, k0_ch;
  logic [17:0] k1_lo; logic [41:0] k1_sh, k1_ch;
  logic [26:0] k2_lo; logic [32:0] k2_sh, k2_ch;
  logic [35:0] k3_lo; logic [23:0] k3_sh, k3_ch;
  logic [43:0] k4_lo; logic [15:0] k4_sh, k4_ch;
  logic [51:0] k5_lo; logic [7:0]  k5_sh, k5_ch;
  always_ff @(posedge clk) begin
    {k0_cy, k0_lo}        <= {1'b0, ps_q[8:0]}  + {1'b0, pc_q[8:0]};
    k0_sh <= ps_q[59:9];  k0_ch <= pc_q[59:9];
    {k1_cy, k1_lo[17:9]}  <= {1'b0, k0_sh[8:0]} + {1'b0, k0_ch[8:0]} + {9'd0, k0_cy};
    k1_lo[8:0] <= k0_lo;  k1_sh <= k0_sh[50:9]; k1_ch <= k0_ch[50:9];
    {k2_cy, k2_lo[26:18]} <= {1'b0, k1_sh[8:0]} + {1'b0, k1_ch[8:0]} + {9'd0, k1_cy};
    k2_lo[17:0] <= k1_lo; k2_sh <= k1_sh[41:9]; k2_ch <= k1_ch[41:9];
    {k3_cy, k3_lo[35:27]} <= {1'b0, k2_sh[8:0]} + {1'b0, k2_ch[8:0]} + {9'd0, k2_cy};
    k3_lo[26:0] <= k2_lo; k3_sh <= k2_sh[32:9]; k3_ch <= k2_ch[32:9];
    {k4_cy, k4_lo[43:36]} <= {1'b0, k3_sh[7:0]} + {1'b0, k3_ch[7:0]} + {8'd0, k3_cy};
    k4_lo[35:0] <= k3_lo; k4_sh <= k3_sh[23:8]; k4_ch <= k3_ch[23:8];
    {k5_cy, k5_lo[51:44]} <= {1'b0, k4_sh[7:0]} + {1'b0, k4_ch[7:0]} + {8'd0, k4_cy};
    k5_lo[43:0] <= k4_lo; k5_sh <= k4_sh[15:8]; k5_ch <= k4_ch[15:8];
    p_q <= {k5_sh + k5_ch + {7'd0, k5_cy}, k5_lo};
  end
endmodule


module gemm_sc_tail (
  input  logic        clk,
  input  logic [59:0] p_q,
  input  logic [5:0]  shift,
  input  logic [15:0] zp, lo, hi,
  output logic [15:0] y
);
  logic [5:0]  sh_q;
  logic [15:0] zp_q, lo_q, hi_q;
  logic signed [60:0] q_a, q_b, q_f;
  logic        fit_lo, fit_hi, neg_q, rr_cy_q, fit_t0, neg_t0, fit_t, neg_t, lt_lo_q, gt_hi_q;
  logic [8:0]  rr_lo_q;
  logic [11:0] r_hi_q;
  logic [6:0]  z_hi_q;
  logic [20:0] t_q;
  logic [15:0] t16_q;
  wire [20:0] r_half  = {{2{q_f[19]}}, q_f[19:1]};
  wire        t_hi_nz = |t_q[19:16];
  wire        lt_16   = (t_q[15:8] < lo_q[15:8]) | ((t_q[15:8] == lo_q[15:8]) & (t_q[7:0] < lo_q[7:0]));
  wire        gt_16   = (t_q[15:8] > hi_q[15:8]) | ((t_q[15:8] == hi_q[15:8]) & (t_q[7:0] > hi_q[7:0]));
  always_ff @(posedge clk) begin
    sh_q <= shift; zp_q <= zp; lo_q <= lo; hi_q <= hi;
    q_a  <= $signed({p_q, 1'b0}) >>> {sh_q[5:4], 4'b0000};
    q_b  <= q_a >>> {sh_q[3:2], 2'b00};
    q_f  <= q_b >>> sh_q[1:0];
    fit_lo <= (q_f[40:19] == {22{q_f[19]}});
    fit_hi <= (q_f[60:41] == {20{q_f[19]}});
    neg_q  <= q_f[60];
    {rr_cy_q, rr_lo_q} <= {1'b0, r_half[8:0]} + {1'b0, zp_q[8:0]} + {9'd0, q_f[0]};
    r_hi_q  <= r_half[20:9]; z_hi_q <= zp_q[15:9];
    t_q     <= {r_hi_q + {5'd0, z_hi_q} + {11'd0, rr_cy_q}, rr_lo_q};
    fit_t0  <= fit_lo & fit_hi; neg_t0 <= neg_q;
    fit_t   <= fit_t0; neg_t  <= neg_t0;
    lt_lo_q <= t_q[20] | (~t_hi_nz & lt_16);
    gt_hi_q <= ~t_q[20] & (t_hi_nz | gt_16);
    t16_q   <= t_q[15:0];
    if (~fit_t)       y <= neg_t ? lo_q : hi_q;
    else if (lt_lo_q) y <= lo_q;
    else if (gt_hi_q) y <= hi_q;
    else              y <= t16_q;
  end
endmodule


module gemm_scale_n4 (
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

module gemm_scale_n4_shared (
  input  logic        clk,
  input  logic [47:0] d0, d1,
  input  logic        sel,
  input  logic [15:0] mul,
  input  logic [15:0] zp, lo, hi,
  input  logic [5:0]  shift_q,
  output logic [15:0] y
);
  logic [43:0] a_q;
  logic [59:0] ps_q, pc_q, p_q;
  gemm_sc_head u_h (.clk(clk), .d0(d0), .d1(d1), .sel(sel), .a_q(a_q));
  gemm_sc_mul  u_m (.clk(clk), .a_q(a_q), .mul(mul), .ps_q(ps_q), .pc_q(pc_q));
  gemm_sc_cpa  u_c (.clk(clk), .ps_q(ps_q), .pc_q(pc_q), .p_q(p_q));
  gemm_sc_tail_shared u_t (.clk(clk), .p_q(p_q), .zp(zp), .lo(lo), .hi(hi), .shift_q(shift_q), .y(y));
endmodule

module gemm_sc_tail_shared (
  input  logic        clk,
  input  logic [59:0] p_q,
  input  logic [15:0] zp, lo, hi,
  input  logic [5:0]  shift_q,
  output logic [15:0] y
);
  logic signed [60:0] q_a, q_f;
  logic        fit_lo, fit_hi, neg_q, rr_cy_q, fit_t0, neg_t0, fit_t, neg_t, lt_lo_q, gt_hi_q;
  logic [8:0]  rr_lo_q;
  logic [11:0] r_hi_q;
  logic [6:0]  z_hi_q;
  logic [20:0] t_q;
  logic [15:0] t16_q;
  logic [15:0] y_d;
  wire [5:0] lower_shift = {2'b0, shift_q[3:2], shift_q[1:0]};
  wire [20:0] r_half  = {{2{q_f[19]}}, q_f[19:1]};
  wire        t_hi_nz = |t_q[19:16];
  wire        lt_16   = (t_q[15:8] < lo[15:8]) | ((t_q[15:8] == lo[15:8]) & (t_q[7:0] < lo[7:0]));
  wire        gt_16   = (t_q[15:8] > hi[15:8]) | ((t_q[15:8] == hi[15:8]) & (t_q[7:0] > hi[7:0]));
  always_ff @(posedge clk) begin
    q_a  <= $signed({p_q, 1'b0}) >>> {shift_q[5:4], 4'b0000};
    q_f  <= q_a >>> lower_shift;
    fit_lo <= (q_f[40:19] == {22{q_f[19]}});
    fit_hi <= (q_f[60:41] == {20{q_f[19]}});
    neg_q  <= q_f[60];
    {rr_cy_q, rr_lo_q} <= {1'b0, r_half[8:0]} + {1'b0, zp[8:0]} + {9'd0, q_f[0]};
    r_hi_q  <= r_half[20:9]; z_hi_q <= zp[15:9];
    t_q     <= {r_hi_q + {5'd0, z_hi_q} + {11'd0, rr_cy_q}, rr_lo_q};
    fit_t0  <= fit_lo & fit_hi; neg_t0 <= neg_q;
    fit_t   <= fit_t0; neg_t  <= neg_t0;
    lt_lo_q <= t_q[20] | (~t_hi_nz & lt_16);
    gt_hi_q <= ~t_q[20] & (t_hi_nz | gt_16);
    t16_q   <= t_q[15:0];
    y <= y_d;
    if (~fit_t)       y_d <= neg_t ? lo : hi;
    else if (lt_lo_q) y_d <= lo;
    else if (gt_hi_q) y_d <= hi;
    else              y_d <= t16_q;
  end
endmodule
