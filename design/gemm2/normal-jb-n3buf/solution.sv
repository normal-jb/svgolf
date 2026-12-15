// gemm2: play/gemm/n3 (record n3_treeg10_mixed6_majp4_cstree_f5 of gemm) beside the one memory.
//
// n3's datapath unchanged (3-stage travelling-sums Wallace cells, 4-bank 5-limb row accumulators, 18-stage output
// stage, CHUNK = 8 E vectors). What changes is the memory side:
// - per chunk, its activations are read in ONE burst into an on-chip activation buffer (catalogue SRAM, 8 E vectors
//   x up to 32 segments), read by the passes with two more cycles of latency than gemm's store (two registered pick
//   stages); the swap and the accumulate control are delayed by the same two cycles;
// - every row block's results go into a staging ring (catalogue SRAM) and, after the block's read-out, its whole rows
//   are written to the memory in one burst (the job's last part row once more at the end, padded);
// - one module (gemm2_mem) owns the port: the tile loader of n3 (one burst per tile, one tile ahead), the chunk's
//   activation burst and the result bursts, one at a time by construction.
//
// The data layout: chunk by chunk of 8 E vectors, in a chunk row block by row block, in a block vector by vector,
// E entries a beat: (b//(8e))*8e*n + (i//e)*e*m + (b%(8e))*e + i%e with m = min(8e, batch - (b//(8e))*8e).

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
  localparam int E        = 1 << LGE;
  localparam int H        = E / 2;
  localparam int R        = 1 << LGR;
  localparam int MEMW     = 16 * E;
  localparam int DWW      = 34 * H;
  localparam int SW       = 32 + LGE;
  localparam int CHUNK    = 8 * E;
  localparam int VW       = LGE + 3;
  localparam int VLO      = (VW > 5) ? 5 : 3;
  localparam int NS_R     = (E > 8) ? (E / 8) : 1;
  localparam int NS_C     = (H > 8) ? (H / 8) : 1;
  localparam int WCORR_L  = LGE + 5;
  localparam int T_MEET   = (H + 4 > 10) ? (H + 4) : 10;
  localparam int S_PAD    = T_MEET - (H + 4);
  localparam int CX_PAD   = T_MEET - (LGE + 7);
  localparam int XD       = 2;                         // the activation buffer's latency beyond gemm's store
  localparam int DL       = T_MEET + 4 + XD;           // from x_rd to row 0's SRAM accumulate read
  localparam int DRAIN    = DL + E - 2;
  localparam int SCALE_L  = 18;
  localparam int TPIPE    = SCALE_L + 3;
  localparam int G_RST    = NS_R + 2;
  localparam int RW       = LGE + 4;                   // the staging ring: 16 E words

  // ---- job & chunk registers
  logic [3:0]      lgn_q;
  logic [2:0]      lgq_q;
  logic [4:0]      nbm;
  logic [15:0]     rem;
  logic [VW-1:0]   cnt_m2, rem_lo_m2, nxt_cnt_m2;
  logic            cnt_is1, cnt_is2, nxt_is1, nxt_is2, rv_last;
  logic            cnt_m4, nxt_m4;
  logic            rem_gt_q, rem_is0;
  logic [9:0]      m_tiles_m1;

  // ---- one-hot main FSM
  logic            st_idle, st_xld, st_tile, st_run, st_drain, st_ro, st_wb;
  logic [2:0]      rst_hold;
  logic [4:0]      rr, cc;
  logic [VW-1:0]   rv;
  logic [9:0]      dcnt;
  logic            dcnt_z;
  logic            init_p1, init_p2, flush_upd, flush_p1, flush_p2;
  logic            last_rb, wb_wait, pad_done;
  logic [3:0]      xph;

  // ---- child control registers
  logic                     swap, x_rd, x_rd_d1, r_rd, chunk_req, job_go, x_go, wb_go, wb_pad;
  logic [XD-1:0]            swd;
  logic [VW-1:0]            x_vec;
  logic [4:0]               x_seg;
  logic [(DL-1)*(VW+2)-1:0] actl;
  logic [VW-1:0]            r_v;
  logic [VW:0]              xcnt;
  logic [15:0]              xbeats, xrows;

  // ---- inter-module wires
  logic [15:0]                   mul, zp, lo, hi;
  logic [5:0]                    shift;
  logic                          t_y_wr, t_empty;
  logic                          sh_full, b_is0, core_rd, x_done, xw, wb_done;
  logic [G_RST-1:0]              rst_t;
  logic [NS_R-1:0]               r_rd_t;
  logic [NS_R*VW-1:0]            r_v_t;
  logic [2*(NS_C + 1)-1:0]       rd_ctrl_t;
  logic [NS_C-1:0]               swap_t;
  logic [MEMW-1:0]               wbeat0;
  logic [DWW-1:0]                dwbeat_cs;
  logic [E-1:0]                  ld0;
  logic [H-1:0]                  sk_swap;
  logic [SW-1:0]                 sk_cx, cw_d0;
  logic [MEMW-1:0]               sk_x, ya, xq;
  logic [8:0]                    qoh;
  logic                          cap;
  logic [RW-1:0]                 rb_waddr, rb_raddr;
  logic                          rb_re;

  logic start_pass;
  assign start_pass = st_tile & sh_full & (cnt_m4 | (~x_rd & ~x_rd_d1));

  gemm2_mem #(.LGE(LGE), .LGR(LGR), .LAT(LAT), .XD(XD)) u_mem (
    .clk(clk), .rst(rst),
    .rq_ready(rq_ready), .rd_valid(rd_valid), .wd_ready(wd_ready),
    .rq_valid(rq_valid), .rq(rq), .rd_ready(rd_ready), .wd_valid(wd_valid),
    .chunk_req(chunk_req), .tiles_ld(init_p2), .st_tile(st_tile), .cnt_m4(cnt_m4), .x_rd(x_rd), .x_rd_d1(x_rd_d1),
    .m_tiles_m1(m_tiles_m1), .sh_full(sh_full), .b_is0(b_is0), .core_rd(core_rd),
    .job_go(job_go), .x_go(x_go), .xrows(xrows), .x_done(x_done), .xw(xw),
    .wb_go(wb_go), .wb_pad(wb_pad), .wb_done(wb_done),
    .y_wr(t_y_wr), .rb_waddr(rb_waddr), .rb_raddr(rb_raddr), .rb_re(rb_re), .qoh(qoh), .cap(cap));
  gemm2_abuf #(.LGE(LGE)) u_abuf (
    .clk(clk), .rd(x_rd), .rseg(x_seg), .rvec(x_vec), .wv(rd_valid), .xw(xw), .wd(rd_data), .xcnt(xcnt),
    .x_go(x_go), .q(xq));
  for (genvar k = 0; k < E / 4; k++) begin : g_rlane
    gemm2_rlane #(.LGE(LGE)) u_rl (
      .clk(clk), .we(t_y_wr), .waddr(rb_waddr), .wd(ya[64*k +: 64]), .re(rb_re), .raddr(rb_raddr),
      .wd_ready(wd_ready), .wd_valid(wd_valid), .push(cap), .qoh(qoh), .wdo(wd_data[64*k +: 64]));
  end
  gemm_jobreg u_jobreg (
    .clk(clk), .job_valid(job_valid), .job_ready(job_ready), .job(job),
    .mul(mul), .shift(shift), .zp(zp), .lo(lo), .hi(hi));
  gemm2_tpipe #(.TPIPE(TPIPE)) u_tpipe (
    .clk(clk), .rst(rst), .r_rd(r_rd), .y_wr(t_y_wr), .t_empty(t_empty));

  gemm_rst_tree #(.G(G_RST)) u_rst_t (.clk(clk), .rst(rst), .rst_o(rst_t));
  gemm_bcast2 #(.W(1),  .G(NS_R), .RST_EN(1)) u_rrd_t (
    .clk(clk), .rst(rst_t[G_RST-1]), .in(r_rd), .out(r_rd_t));
  gemm_bcast2 #(.W(VW), .G(NS_R), .RST_EN(0)) u_rv_t (
    .clk(clk), .rst(1'b0), .in(r_v), .out(r_v_t));
  gemm_swap_bcast #(.G(NS_C)) u_swap_t (
    .clk(clk), .rst(rst_t[G_RST-1]), .in(swd[XD-1]), .out(swap_t));
  gemm_rd_bcast #(.G(NS_C + 1)) u_rd_t (
    .clk(clk), .rst(rst_t[G_RST-1]), .rd_v(rd_valid), .rd_r(core_rd), .b0(b_is0), .out(rd_ctrl_t));
  gemm_wreg #(.LGE(LGE), .NS_C(NS_C)) wreg (
    .clk(clk), .rd_ctrl(rd_ctrl_t[2*NS_C-1:0]), .rd_d(rd_data), .wbeat0(wbeat0), .dwbeat_cs(dwbeat_cs));
  gemm_ldgen #(.LGE(LGE)) ldgen_u (
    .clk(clk), .rst(rst_t[G_RST-2]),
    .rd_t(rd_ctrl_t[2*NS_C + 1]), .beat0(rd_ctrl_t[2*NS_C]), .ld(ld0));
  gemm_skewp #(.LGE(LGE), .NS_C(NS_C), .CX_PAD(CX_PAD)) skew (
    .clk(clk), .swap_t(swap_t), .x_in(xq), .swap_o(sk_swap), .x_o(sk_x), .cx(sk_cx));
  gemm_wcorr #(.LGE(LGE)) wcorr (.clk(clk), .w(wbeat0), .ncw(cw_d0));
  gemm_arrayf #(.LGE(LGE), .NS_R(NS_R), .NS_C(NS_C), .WCORR_L(WCORR_L), .S_PAD(S_PAD)) array (
    .clk(clk), .rst_t(rst_t[NS_R-1:0]), .ld0(ld0), .dw_d0(dwbeat_cs), .cw_d0(cw_d0),
    .swap(sk_swap), .x(sk_x), .cx(sk_cx),
    .a_rd(actl[(DL-1)*(VW+2)-1]), .a_first(actl[(DL-1)*(VW+2)-2]), .a_v(actl[(DL-1)*(VW+2)-3 -: VW]),
    .r_rd_t(r_rd_t), .r_v_t(r_v_t), .mul(mul), .shift(shift), .zp(zp), .lo(lo), .hi(hi), .y(ya));

  logic [4:0]     j_nbm;
  logic [9:0]     j_mtiles_m1;
  logic           rem_gt_chunk;
  logic [VW-1:0]  rv_inc, rem_sub2;
  logic [9:0]     dcnt_dec;
  logic [15-VW:0] rem_hi_dec;
  assign rem_gt_chunk = (|rem[15:VW+1]) | (rem[VW] & (|rem[VW-1:0]));
  if (VW > 7) begin : g_rvi_w
    wire [3:0] rvi0 = {1'b0, rv[2:0]} + 4'd1;
    wire [4:0] rvi1 = {1'b0, rv[6:3]} + {4'd0, rvi0[3]};
    assign rv_inc   = {rv[VW-1:7] + (VW-7)'(rvi1[4]), rvi1[3:0], rvi0[2:0]};
  end else begin : g_rvi_n
    assign rv_inc   = rv + VW'(1);
  end
  assign rem_sub2     = {rem[VW-1:VLO] - (VW-VLO)'(rem[VLO-1:0] < VLO'(2)), rem[VLO-1:0] - VLO'(2)};
  wire [2:0] dcd0 = dcnt[2:0] - 3'd1; wire dcb0 = ~|dcnt[2:0];
  wire [3:0] dcd1 = dcnt[6:3] - {3'd0, dcb0}; wire dcb1 = dcb0 & ~|dcnt[6:3];
  assign dcnt_dec     = {dcnt[9:7] - {2'd0, dcb1}, dcd1, dcd0};
  assign rem_hi_dec   = rem[15:VW] - (16-VW)'(1);

  always_comb begin
    case (lgq_q)
      3'd0: begin j_nbm = 5'd0;  j_mtiles_m1 = 10'd0;    end
      3'd1: begin j_nbm = 5'd1;  j_mtiles_m1 = 10'd3;    end
      3'd2: begin j_nbm = 5'd3;  j_mtiles_m1 = 10'd15;   end
      3'd3: begin j_nbm = 5'd7;  j_mtiles_m1 = 10'd63;   end
      3'd4: begin j_nbm = 5'd15; j_mtiles_m1 = 10'd255;  end
      default: begin j_nbm = 5'd31; j_mtiles_m1 = 10'd1023; end
    endcase
  end

  always_ff @(posedge clk) begin
    actl      <= {actl[(DL-2)*(VW+2)-1:0], x_rd, (x_seg == 5'd0), x_vec};
    x_rd_d1   <= x_rd;
    swd       <= {swd[XD-2:0], swap};
    rst_hold  <= {1'b0, rst_hold[2:1]};
    xph       <= {xph[2:0], 1'b0};
    swap      <= 1'b0;
    x_rd      <= 1'b0;
    r_rd      <= 1'b0;
    chunk_req <= 1'b0;
    job_done  <= 1'b0;
    job_go    <= 1'b0;
    x_go      <= 1'b0;
    wb_go     <= 1'b0;

    if (st_idle) begin
      if (job_valid & job_ready) begin
        job_ready  <= 1'b0;
        job_go     <= 1'b1;
        lgn_q      <= job.lgn;
        lgq_q      <= 3'(job.lgn - 4'(LGE));
        rem        <= job.batch;
        st_idle    <= 1'b0;
        st_xld     <= 1'b1;
        rr         <= 5'd0;
        cc         <= 5'd0;
        init_p1    <= 1'b1;
        pad_done   <= 1'b0;
        xph[0]     <= 1'b1;
      end else if (rst_hold == 3'b000) begin
        job_ready <= 1'b1;
      end
    end

    // the chunk's activation burst: its beats, then its whole rows
    if (xph[1]) xcnt   <= rem_gt_q ? (VW+1)'(CHUNK) : rem[VW:0];
    if (xph[2]) xbeats <= 16'(xcnt) << lgq_q;
    if (xph[3]) begin
      xrows <= 16'((32'(xbeats) + 32'(R - 1)) >> LGR);
      x_go  <= 1'b1;
    end
    if (st_xld & x_done) begin
      st_xld    <= 1'b0;
      st_tile   <= 1'b1;
      chunk_req <= 1'b1;
    end

    if (init_p1) begin
      init_p1    <= 1'b0;
      init_p2    <= 1'b1;
      nbm        <= j_nbm;
      m_tiles_m1 <= j_mtiles_m1;
      rem_gt_q   <= rem_gt_chunk;
      rem_lo_m2  <= rem_sub2;
    end
    if (init_p2) begin
      init_p2 <= 1'b0;
      cnt_m2  <= rem_gt_q ? VW'(CHUNK - 2) : rem_lo_m2;
      cnt_is1 <= ~rem_gt_q & (rem[VW:0] == (VW+1)'(1));
      cnt_is2 <= ~rem_gt_q & (rem[VW:0] == (VW+1)'(2));
      cnt_m4  <= rem_gt_q | (rem[1:0] == 2'b00);
    end

    if (start_pass) begin
      swap       <= 1'b1;
      x_rd       <= 1'b1;
      x_vec      <= VW'(0);
      x_seg      <= cc;
      rv         <= VW'(1);
      rv_last    <= cnt_is2;
      dcnt       <= 10'(DRAIN);
      dcnt_z     <= 1'b0;
      if (cnt_is1) begin
        cc <= (cc == nbm) ? 5'd0 : cc + 5'd1;
        if (cc == nbm) begin
          st_tile  <= 1'b0;
          st_drain <= 1'b1;
        end
      end else begin
        st_tile <= 1'b0;
        st_run  <= 1'b1;
      end
    end

    if (st_run) begin
      x_rd       <= 1'b1;
      x_vec      <= rv;
      x_seg      <= cc;
      rv         <= rv_inc;
      rv_last    <= (rv == cnt_m2);
      dcnt       <= 10'(DRAIN);
      dcnt_z     <= 1'b0;
      if (rv_last) begin
        cc     <= (cc == nbm) ? 5'd0 : cc + 5'd1;
        st_run <= 1'b0;
        if (cc == nbm) st_drain <= 1'b1;
        else           st_tile  <= 1'b1;
      end
    end

    if (st_drain) begin
      dcnt    <= dcnt_dec;
      dcnt_z  <= (dcnt == 10'd1);
      rv      <= '0;
      rv_last <= cnt_is1;
      if (dcnt_z) begin
        st_drain <= 1'b0;
        st_ro    <= 1'b1;
      end
    end

    if (st_ro) begin
      r_rd    <= 1'b1;
      r_v     <= rv;
      rv      <= rv_inc;
      rv_last <= (rv == cnt_m2);
      if (rv_last) begin
        st_ro   <= 1'b0;
        st_wb   <= 1'b1;
        last_rb <= (rr == nbm);
        wb_wait <= 1'b0;
        if (rr == nbm) flush_upd <= 1'b1;
      end
    end

    if (flush_upd) begin
      flush_upd <= 1'b0;
      flush_p1  <= 1'b1;
      rem       <= rem_gt_chunk ? {rem_hi_dec, rem[VW-1:0]} : 16'd0;
    end
    if (flush_p1) begin
      flush_p1  <= 1'b0;
      flush_p2  <= 1'b1;
      rem_is0   <= (rem == 16'd0);
      rem_gt_q  <= rem_gt_chunk;
      rem_lo_m2 <= rem_sub2;
    end
    if (flush_p2) begin
      flush_p2   <= 1'b0;
      nxt_cnt_m2 <= rem_gt_q ? VW'(CHUNK - 2) : rem_lo_m2;
      nxt_is1    <= ~rem_gt_q & (rem[VW:0] == (VW+1)'(1));
      nxt_is2    <= ~rem_gt_q & (rem[VW:0] == (VW+1)'(2));
      nxt_m4     <= rem_gt_q | (rem[1:0] == 2'b00);
    end

    // the block's results: into the ring (the read-out's pipeline empties), then its whole rows to the memory
    if (st_wb) begin
      if (~wb_wait) begin
        if (~r_rd & t_empty & ~flush_upd & ~flush_p1 & ~flush_p2) begin
          wb_go   <= 1'b1;
          wb_pad  <= 1'b0;
          wb_wait <= 1'b1;
        end
      end else if (wb_done) begin
        wb_wait <= 1'b0;
        if (~last_rb) begin
          rr      <= rr + 5'd1;
          st_wb   <= 1'b0;
          st_tile <= 1'b1;
        end else if (~rem_is0) begin
          st_wb   <= 1'b0;
          st_xld  <= 1'b1;
          rr      <= 5'd0;
          cc      <= 5'd0;
          cnt_m2  <= nxt_cnt_m2;
          cnt_is1 <= nxt_is1;
          cnt_is2 <= nxt_is2;
          cnt_m4  <= nxt_m4;
          xph[0]  <= 1'b1;
        end else if (~pad_done) begin
          pad_done <= 1'b1;
          wb_go    <= 1'b1;
          wb_pad   <= 1'b1;
          wb_wait  <= 1'b1;
        end else begin
          st_wb     <= 1'b0;
          st_idle   <= 1'b1;
          job_ready <= 1'b1;
          job_done  <= 1'b1;
        end
      end
    end

    if (rst) begin
      st_idle   <= 1'b1;
      st_xld    <= 1'b0;
      st_tile   <= 1'b0;
      st_run    <= 1'b0;
      st_drain  <= 1'b0;
      st_ro     <= 1'b0;
      st_wb     <= 1'b0;
      rst_hold  <= 3'b111;
      job_ready <= 1'b0;
      job_done  <= 1'b0;
      swap      <= 1'b0;
      swd       <= '0;
      x_rd      <= 1'b0;
      x_rd_d1   <= 1'b0;
      r_rd      <= 1'b0;
      init_p1   <= 1'b0;
      init_p2   <= 1'b0;
      flush_upd <= 1'b0;
      flush_p1  <= 1'b0;
      flush_p2  <= 1'b0;
      rv_last   <= 1'b0;
      chunk_req <= 1'b0;
      dcnt_z    <= 1'b0;
      xph       <= 4'd0;
      x_go      <= 1'b0;
      wb_go     <= 1'b0;
      wb_wait   <= 1'b0;
      job_go    <= 1'b0;
    end
  end
endmodule

// The port: n3's LAT-paced per-tile weight loader, the chunk's activation burst and the results' write bursts with
// the staging ring's pointers and the send queue's count (the queue's words are in the ring's lanes). One burst at a
// time: the main sequence asks for an activation or result burst only when the loader has nothing to ask for. Every
// counter steps by a precomputed or carry-select value, and the late inputs (rq_ready, rd_valid, wd_ready) only pick.
module gemm2_mem #(parameter int LGE = 2, parameter int LGR = 0, parameter int LAT = 3, parameter int XD = 2) (
  input  logic                   clk, rst,
  input  logic                   rq_ready, rd_valid, wd_ready,
  output logic                   rq_valid,
  output gemm2_pkg::rq_t         rq,
  output logic                   rd_ready,
  output logic                   wd_valid,
  input  logic                   chunk_req, tiles_ld, st_tile, cnt_m4, x_rd, x_rd_d1,
  input  logic [9:0]             m_tiles_m1,
  output logic                   sh_full, b_is0, core_rd,
  input  logic                   job_go, x_go,
  input  logic [15:0]            xrows,
  output logic                   x_done, xw,
  input  logic                   wb_go, wb_pad,
  output logic                   wb_done,
  input  logic                   y_wr,
  output logic [LGE+3:0]         rb_waddr, rb_raddr,
  output logic                   rb_re,
  output logic [8:0]             qoh,
  output logic                   cap
);
  localparam int E      = 1 << LGE;
  localparam int H      = E / 2;
  localparam int R      = 1 << LGR;
  localparam int RW     = LGE + 4;
  localparam int NS_C   = (H > 8) ? (H / 8) : 1;
  localparam int W_WAIT = (H - NS_C - 2 + XD > LAT) ? (H - NS_C - 2 + XD - LAT) : 0;
  localparam int SH_PAD = (LGE == 2) ? 4 : ((LGE == 3) ? 1 : 0);

  // carry-select +1 / -1 (two halves)
  function automatic logic [RW:0] inc_w(input logic [RW:0] v);
    inc_w = {(&v[5:0]) ? v[RW:6] + 1'b1 : v[RW:6], v[5:0] + 6'd1};
  endfunction
  function automatic logic [RW:0] dec_w(input logic [RW:0] v);
    dec_w = {(v[5:0] == 6'd0) ? v[RW:6] - 1'b1 : v[RW:6], v[5:0] - 6'd1};
  endfunction

  typedef enum logic [1:0] {L_IDLE, L_WAIT, L_REQ, L_RX} lstate_t;
  lstate_t        ls;
  logic           tile_dec_q, more_tiles, b_last, wave_is1, sh_raw;
  logic [9:0]     tiles_rem, tile_idx;
  logic [LGE-1:0] b_cnt;
  logic [7:0]     wave;

  typedef enum logic [1:0] {O_IDLE, O_XREQ, O_XRX} xstate_t;
  xstate_t        xs;
  logic [16:0]    xleft, xleft1;
  logic           xlast;
  // the rows' bases: added 4 bits a cycle over 6 cycles (rotating), long before their next use
  logic [23:0]    arow, wrow;
  logic           w_busy, a_busy;

  typedef enum logic [1:0] {W_IDLE, W_REQ, W_TX, W_PRE} wstate_t;
  wstate_t        ws;
  logic [RW:0]    occ, occ1;
  logic [RW-1:0]  sp_r, sp_r1, wa1;   // the ring's read and write pointers and their successors (u_rp, u_wp)
  logic [RW:0]    wleft, sleft, wleft1, sleft1;
  logic           wpre;
  logic           wleft_nz, sl_is0, sl_is1;
  logic [RW-LGR:0] wcount;
  logic [RW:0]    s1_init;
  logic           s1_is1;
  logic           cap1, issue;

  logic rd_take, start_pass, pop, push;
  assign rd_take    = rd_valid & core_rd;
  assign start_pass = st_tile & sh_full & (cnt_m4 | (~x_rd & ~x_rd_d1));
  assign pop        = wd_valid & wd_ready;
  assign push       = cap;
  // the queue nonempty after this edge, from the one-hot count
  wire   qnz_n      = (qoh[0] & push) | (~qoh[0] & ~(qoh[1] & pop & ~push));

  if (SH_PAD == 0) begin : g_shp0
    assign sh_full = sh_raw;
  end else if (SH_PAD == 1) begin : g_shp1
    logic shp;
    always_ff @(posedge clk) begin
      if (rst | start_pass) shp <= 1'b0;
      else                  shp <= sh_raw;
    end
    assign sh_full = shp;
  end else begin : g_shpn
    logic [SH_PAD-1:0] shp;
    always_ff @(posedge clk) begin
      if (rst | start_pass) shp <= '0;
      else                  shp <= {shp[SH_PAD-2:0], sh_raw};
    end
    assign sh_full = shp[SH_PAD-1];
  end

  wire [9:0] tiles_dec = {tiles_rem[9:5] - {4'd0, ~|tiles_rem[4:0]}, tiles_rem[4:0] - 5'd1};
  wire [9:0] tidx_inc  = {tile_idx[9:5]  + {4'd0,  &tile_idx[4:0]},  tile_idx[4:0]  + 5'd1};
  wire [7:0] wave_dec  = {wave[7:4]      - {3'd0, ~|wave[3:0]},      wave[3:0]      - 4'd1};
  // the ring's whole rows, in words (shifts: Yosys reads `~(W)'(x)` as a cast of width ~W, not the complement)
  wire [RW:0] occ_rows  = (occ >> LGR) << LGR;
  wire [RW:0] occ_part  = occ & (RW+1)'(R - 1);
  // a ring read is issued (registered) only when its word will have a place in the queue of eight: the words
  // queued, arriving and issued now (the queue's pops only make room)

  // the row pointers, advanced 4 bits a cycle by children (the rotation's enable a port, its fanout inside)
  gemm2_racc u_arow (.clk(clk), .rst(rst), .clr(job_go), .st(2'(xs)), .rq_valid(rq_valid), .rq_ready(rq_ready),
                     .lv(24'(xrows)), .q(arow), .busy(a_busy));
  gemm2_racc u_wrow (.clk(clk), .rst(rst), .clr(job_go), .st(2'(ws)), .rq_valid(rq_valid), .rq_ready(rq_ready),
                     .lv(24'(wcount)), .q(wrow), .busy(w_busy));
  // the request's fields (a child: its select's fanout inside)
  gemm2_rqf #(.LGE(LGE), .LGR(LGR), .CW(RW-LGR+1)) u_rqf (.clk(clk), .rq_valid(rq_valid), .x_go(x_go), .ws(2'(ws)),
      .chunk_req(chunk_req), .arow(arow), .wrow(wrow), .xrows(xrows), .wcount(wcount), .tile_idx(tile_idx), .rq(rq));
  gemm2_issue #(.W(RW+1)) u_is (.clk(clk), .rst(rst), .qoh(qoh), .cap(cap), .wleft(wleft), .wleft_nz(wleft_nz),
                                .issue(issue));
  gemm2_ptr #(.W(RW)) u_rp (.clk(clk), .clr(job_go), .en(issue), .q(sp_r), .q1(sp_r1));
  gemm2_ptr #(.W(RW)) u_wp (.clk(clk), .clr(job_go), .en(y_wr), .q(rb_waddr), .q1(wa1));
  // the burst's slots left, less one: loaded as the request is taken, less one a pop
  gemm2_scnt #(.W(RW+1)) u_sl1 (.clk(clk), .ws(2'(ws)), .rq_valid(rq_valid), .rq_ready(rq_ready),
                                .wd_valid(wd_valid), .wd_ready(wd_ready), .lv(s1_init), .q(sleft1));
  // the activation burst's beats left (xlast: this beat the last)
  gemm2_xcnt #(.LGR(LGR)) u_xc (.clk(clk), .x_go(x_go), .xs(2'(xs)), .rd_valid(rd_valid), .rd_ready(rd_ready),
                                .xrows(xrows), .q(xleft1), .last(xlast));
  // the burst's words left to issue, less one: a child, so the fanout of issue does not lie in front of its borrow
  gemm2_dcnt #(.W(RW+1)) u_wl1 (.clk(clk), .ld(wpre), .lv(wleft), .en(issue), .q(wleft1));

  always_ff @(posedge clk) begin
    tile_dec_q <= 1'b0;
    x_done     <= 1'b0;
    wb_done    <= 1'b0;
    if (tiles_ld) begin
      tiles_rem  <= m_tiles_m1;
      more_tiles <= (m_tiles_m1 != 10'd0);
    end else if (tile_dec_q) begin
      tiles_rem  <= tiles_dec;
      more_tiles <= (tiles_rem != 10'd1);
    end
    if (start_pass) sh_raw <= 1'b0;

    // ---- the tile loader (n3's)
    case (ls)
      L_IDLE: begin
        if (chunk_req) begin
          rq_valid   <= 1'b1;
          tile_idx   <= 10'd0;
          tiles_rem  <= m_tiles_m1;
          more_tiles <= (m_tiles_m1 != 10'd0);
          ls         <= L_REQ;
        end else if (start_pass & more_tiles) begin
          tile_dec_q <= 1'b1;
          if (W_WAIT == 0) begin
            rq_valid <= 1'b1;
            ls       <= L_REQ;
          end else begin
            wave     <= 8'(W_WAIT);
            wave_is1 <= (W_WAIT == 1);
            ls       <= L_WAIT;
          end
        end
      end
      L_WAIT: begin
        if (wave_is1) begin
          rq_valid <= 1'b1;
          ls       <= L_REQ;
        end else begin
          wave     <= wave_dec;
          wave_is1 <= (wave == 8'd2);
        end
      end
      L_REQ: begin
        if (rq_valid & rq_ready) begin
          rq_valid <= 1'b0;
          tile_idx <= tidx_inc;
          ls       <= L_RX;
          core_rd  <= 1'b1;
          rd_ready <= 1'b1;
          b_cnt    <= '0;
          b_is0    <= 1'b1;
          b_last   <= 1'b0;
        end
      end
      L_RX: begin
        if (rd_take) begin
          if (b_last) begin
            b_cnt    <= '0;
            b_is0    <= 1'b1;
            b_last   <= 1'b0;
            core_rd  <= 1'b0;
            rd_ready <= 1'b0;
            sh_raw   <= 1'b1;
            ls       <= L_IDLE;
          end else begin
            b_cnt  <= b_cnt + 1'b1;
            b_is0  <= 1'b0;
            b_last <= (b_cnt == LGE'(E - 2));
          end
        end
      end
      default: ls <= L_IDLE;
    endcase

    // ---- the chunk's activations: one burst, every beat into the activation buffer
    case (xs)
      O_IDLE: begin
        if (x_go) begin
          rq_valid  <= 1'b1;
          xs        <= O_XREQ;
        end
      end
      O_XREQ: begin
        if (rq_valid & rq_ready) begin
          rq_valid <= 1'b0;
          rd_ready <= 1'b1;
          xw       <= 1'b1;
          xs       <= O_XRX;
        end
      end
      O_XRX: begin
        if (rd_valid & rd_ready) begin
          if (xlast) begin
            rd_ready <= 1'b0;
            xw       <= 1'b0;
            x_done   <= 1'b1;
            xs       <= O_IDLE;
          end
        end
      end
      default: xs <= O_IDLE;
    endcase

    // ---- the staging ring: the read-out's words in; a write burst's words out through the lanes' queues of eight
    // (wd_data, q1 .. q7); a ring read's word is in the lanes' register two cycles after it
    rb_re <= issue;
    if (issue) begin
      rb_raddr <= sp_r;
      wleft    <= wleft1;
      wleft_nz <= (wleft != (RW+1)'(1));
    end
    cap1  <= rb_re;
    cap   <= cap1;
    qoh <= (push & ~pop) ? {qoh[7:0], 1'b0} : (pop & ~push) ? {1'b0, qoh[8:1]} : qoh;
    if (pop) begin
      sleft  <= sleft1;
      sl_is0 <= sl_is1;
      sl_is1 <= (sleft == (RW+1)'(2));
    end

    case (ws)
      W_IDLE: begin
        if (y_wr) begin
          occ  <= occ1;
          occ1 <= inc_w(occ1);
        end
        // (wb_go comes only here, the last write over; its loads below, which an empty write leaves unchanged)
        if (wb_go) begin
          if (wb_pad ? (occ == '0) : (occ_rows == '0)) begin
            wb_done <= 1'b1;
          end else begin
            wleft_nz <= 1'b1;
            ws       <= W_PRE;
            wpre     <= 1'b1;
          end
        end
      end
      // the burst's count less one, from the registered count (the first ring read uses it a cycle on)
      W_PRE: begin
        wpre    <= 1'b0;
        s1_init <= dec_w(wleft);
        ws      <= W_REQ;
      end
      W_REQ: begin
        if (~rq_valid) begin
          if (~qoh[0] & ~w_busy) begin          // (the last write's row add over: wrow whole)
            rq_valid  <= 1'b1;
          end
        end else if (rq_ready) begin
          rq_valid <= 1'b0;
          sleft    <= (RW+1)'(wcount) << LGR;
          sl_is0   <= 1'b0;
          sl_is1   <= s1_is1;
          ws       <= W_TX;
        end
      end
      W_TX: begin
        if (sl_is0 || (sl_is1 && pop)) begin
          wb_done <= 1'b1;
          ws      <= W_IDLE;
        end
      end
    endcase
    // a write's start: its rows and the ring's remainder (an empty write: unused, or occ unchanged)
    if (wb_go) begin
      wcount <= wb_pad ? (RW-LGR+1)'(1) : (RW-LGR+1)'(occ >> LGR);
      wleft  <= wb_pad ? (RW+1)'(R) : occ_rows;
      s1_is1 <= wb_pad ? (R == 1) : (occ_rows == (RW+1)'(1));
      occ    <= wb_pad ? '0 : occ_part;
      occ1   <= wb_pad ? (RW+1)'(1) : occ_part + 1'b1;
    end
    // the write slots: wd_valid while the burst is under way, slots remain and the queue holds a word
    if ((ws == W_REQ) & rq_valid & rq_ready)
      wd_valid <= qnz_n;
    else
      wd_valid <= (ws == W_TX) & ~(sl_is0 | (sl_is1 & pop)) & qnz_n;

    if (job_go) begin
      occ      <= '0;
      occ1     <= (RW+1)'(1);
    end

    if (rst) begin
      ls         <= L_IDLE;
      xs         <= O_IDLE;
      ws         <= W_IDLE;
      wpre       <= 1'b0;
      tile_dec_q <= 1'b0;
      more_tiles <= 1'b0;
      rq_valid   <= 1'b0;
      rd_ready   <= 1'b0;
      core_rd    <= 1'b0;
      xw         <= 1'b0;
      sh_raw     <= 1'b0;
      b_is0      <= 1'b1;
      b_last     <= 1'b0;
      wave_is1   <= 1'b0;
      x_done     <= 1'b0;
      wb_done    <= 1'b0;
      wd_valid   <= 1'b0;
      rb_re      <= 1'b0;
      cap1       <= 1'b0;
      cap        <= 1'b0;
      qoh        <= 9'd1;
      wleft      <= '0;
      wleft_nz   <= 1'b0;
      sleft      <= '0;
      sl_is0     <= 1'b1;
      sl_is1     <= 1'b0;
    end
  end
endmodule

// The activation buffer of a chunk: 8 E vectors x 32 segments, 256 E words of 16 E bits, in E/4 banks of 1,024
// words; one slice (module) per 64 bits. Written by the activation burst's beats (word {seg, vec}, the vector counting
// to the chunk's size: gemm2_awr, a cycle after the beat), read by the passes; never both in a cycle. A read's word
// is on q three cycles after the read's inputs (the blocks' register, two registered pick stages): two more than
// gemm's store. Wiring only.
module gemm2_abuf #(parameter int LGE = 2) (
  input  logic                   clk,
  input  logic                   rd,
  input  logic [4:0]             rseg,
  input  logic [LGE+2:0]         rvec,
  input  logic                   wv, xw,
  input  logic [16*(1<<LGE)-1:0] wd,
  input  logic [LGE+3:0]         xcnt,
  input  logic                   x_go,
  output logic [16*(1<<LGE)-1:0] q
);
  localparam int E = 1 << LGE;
  logic          we;
  logic [LGE+7:0] waddr;
  gemm2_awr #(.LGE(LGE)) u_awr (.clk(clk), .wv(wv), .xw(xw), .x_go(x_go), .xcnt(xcnt), .we(we), .waddr(waddr));
  for (genvar k = 0; k < E / 4; k++) begin : g_lane
    gemm2_alane #(.LGE(LGE)) u (.clk(clk), .rd(rd), .raddr({rseg, rvec}), .we(we), .waddr(waddr),
                                .wd(wd[64*k +: 64]), .q(q[64*k +: 64]));
  end
endmodule

// The activation buffer's write address: the beat's word {seg, vec}, registered with its enable (a cycle after the
// beat; the lanes register the beat's data to match). Beats past the chunk's last segment (a row's tail) are dropped.
module gemm2_awr #(parameter int LGE = 2) (
  input  logic           clk,
  input  logic           wv, xw, x_go,
  input  logic [LGE+3:0] xcnt,
  output logic           we,
  output logic [LGE+7:0] waddr
);
  localparam int VW = LGE + 3;
  logic [VW-1:0] wvec, xcnt_m1;
  logic [5:0]    wseg;
  logic          vlast;
  always_ff @(posedge clk) begin
    we <= wv & xw & ~wseg[5];
    waddr <= {wseg[4:0], wvec};
    if (x_go) begin
      wvec    <= '0;
      wseg    <= '0;
      xcnt_m1 <= VW'(xcnt - 1'b1);
      vlast   <= (xcnt == (VW+1)'(1));
    end else if (wv & xw) begin
      if (vlast) begin
        wvec  <= '0;
        wseg  <= wseg + 1'b1;
        vlast <= (xcnt_m1 == '0);
      end else begin
        wvec  <= wvec + 1'b1;
        vlast <= (wvec + 1'b1 == xcnt_m1);
      end
    end
  end
endmodule

// One 64-bit slice of the activation buffer: E/4 banks (gemm2_abank, a 1,024 x 64 catalogue block each), the beat's
// data registered (it is written a cycle after the beat), the bank's pick in two registered stages (groups of up to 8
// banks).
module gemm2_alane #(parameter int LGE = 2) (
  input  logic           clk,
  input  logic           rd,
  input  logic [LGE+7:0] raddr,
  input  logic           we,
  input  logic [LGE+7:0] waddr,
  input  logic [63:0]    wd,
  output logic [63:0]    q
);
  localparam int E  = 1 << LGE;
  localparam int AW = LGE + 8;
  localparam int NB = E / 4;
  localparam int NG = (NB > 8) ? NB / 8 : 1;
  localparam int GB = NB / NG;
  logic [63:0]      wd_q;
  logic [64*NB-1:0] dout;
  logic [NB-1:0]    sel_q;
  always_ff @(posedge clk) wd_q <= wd;
  for (genvar b = 0; b < NB; b++) begin : g_bank
    gemm2_abank #(.AW(AW), .NB(NB), .B(b)) u (.clk(clk), .rd(rd), .raddr(raddr), .we(we), .waddr(waddr),
                                             .wd(wd_q), .dout(dout[64*b +: 64]));
    if (NB == 1) begin : g_one
      always_ff @(posedge clk) sel_q[b] <= rd & ~we;
    end else begin : g_many
      always_ff @(posedge clk) sel_q[b] <= rd & ~we & (raddr[AW-1:10] == b);
    end
  end
  logic [64*NG-1:0] p1;
  for (genvar g = 0; g < NG; g++) begin : g_grp
    logic [63:0] acc [GB+1];
    assign acc[0] = '0;
    for (genvar b = 0; b < GB; b++) begin : g_or
      assign acc[b+1] = acc[b] | (sel_q[g*GB+b] ? dout[64*(g*GB+b) +: 64] : 64'd0);
    end
    always_ff @(posedge clk) p1[64*g +: 64] <= acc[GB];
  end
  logic [63:0] acc2 [NG+1];
  assign acc2[0] = '0;
  for (genvar g = 0; g < NG; g++) begin : g_or2
    assign acc2[g+1] = acc2[g] | p1[64*g +: 64];
  end
  always_ff @(posedge clk) q <= acc2[NG];
endmodule

// One bank of a buffer slice: a 1,024 x 64 catalogue block (or a smaller one for a short ring), its address the write's
// or the read's, selected when the word is in this bank. Its dataout is the block's.
module gemm2_abank #(parameter int AW = 10, parameter int NB = 1, parameter int B = 0, parameter int WORDS = 1024) (
  input  logic          clk,
  input  logic          rd,
  input  logic [AW-1:0] raddr,
  input  logic          we,
  input  logic [AW-1:0] waddr,
  input  logic [63:0]   wd,
  output logic [63:0]   dout
);
  logic [AW-1:0] addr;
  logic          sel;
  assign addr = we ? waddr : raddr;
  if (NB == 1) begin : g_one
    assign sel = 1'b1;
  end else begin : g_many
    assign sel = (addr[AW-1:10] == B);
  end
  if (WORDS == 256) begin : g_256
    srambank_64x4x64_6t122 m (.clk(clk), .ADDRESS(8'(addr)), .wd(wd), .banksel(sel & (rd | we)),
                              .read(rd & ~we), .write(we), .dataout(dout));
  end else if (WORDS == 512) begin : g_512
    srambank_128x4x64_6t122 m (.clk(clk), .ADDRESS(9'(addr)), .wd(wd), .banksel(sel & (rd | we)),
                               .read(rd & ~we), .write(we), .dataout(dout));
  end else begin : g_1024
    srambank_256x4x64_6t122 m (.clk(clk), .ADDRESS(addr[9:0]), .wd(wd), .banksel(sel & (rd | we)),
                               .read(rd & ~we), .write(we), .dataout(dout));
  end
endmodule

// One 64-bit slice of the results' staging ring (16 E words, in banks of up to 1,024 words, gemm2_abank) and of the
// send queue (four gemm2_wq slices of 16 bits: wd_data, q1, q2, q3). The ring is written by the output stage and read
// by the write bursts, never both in a cycle; a read's word is in `rq` two cycles after it (the block's register, the
// bank's pick registered) and enters the queue at the next edge (`push`, gemm2_mem's `cap`).
module gemm2_rlane #(parameter int LGE = 2) (
  input  logic           clk,
  input  logic           we,
  input  logic [LGE+3:0] waddr,
  input  logic [63:0]    wd,
  input  logic           re,
  input  logic [LGE+3:0] raddr,
  input  logic           wd_ready, wd_valid, push,
  input  logic [8:0]     qoh,
  output logic [63:0]    wdo
);
  localparam int RW    = LGE + 4;
  localparam int NB    = (RW > 10) ? (1 << (RW - 10)) : 1;
  localparam int WORDS = (RW <= 8) ? 256 : ((RW == 9) ? 512 : 1024);
  localparam int AW    = (RW < 10) ? 10 : RW;
  logic [64*NB-1:0] dout;
  logic [NB-1:0]    sel_q;
  logic [63:0]      rq;
  for (genvar b = 0; b < NB; b++) begin : g_bank
    gemm2_abank #(.AW(AW), .NB(NB), .B(b), .WORDS(WORDS)) u (.clk(clk), .rd(re), .raddr(AW'(raddr)), .we(we),
                                                            .waddr(AW'(waddr)), .wd(wd), .dout(dout[64*b +: 64]));
    if (NB == 1) begin : g_one
      always_ff @(posedge clk) sel_q[b] <= re & ~we;
    end else begin : g_many
      always_ff @(posedge clk) sel_q[b] <= re & ~we & (raddr[RW-1:10] == b);
    end
  end
  logic [63:0] acc [NB+1];
  assign acc[0] = '0;
  for (genvar b = 0; b < NB; b++) begin : g_or
    assign acc[b+1] = acc[b] | (sel_q[b] ? dout[64*b +: 64] : 64'd0);
  end
  always_ff @(posedge clk) rq <= acc[NB];
  for (genvar k = 0; k < 4; k++) begin : g_q
    gemm2_wq u (.clk(clk), .d(rq[16*k +: 16]), .wd_ready(wd_ready), .wd_valid(wd_valid), .push(push), .qoh(qoh),
                .q(wdo[16*k +: 16]));
  end
endmodule

// 16 bits of the send queue of eight: q (wd_data's bits), then q1 .. q7; a word enters with `push` behind the `qn`
// held, the queue moves with every filled write slot.
module gemm2_wq (
  input  logic        clk,
  input  logic [15:0] d,
  input  logic        wd_ready, wd_valid, push,
  input  logic [8:0]  qoh,
  output logic [15:0] q
);
  logic [7:0][15:0] s;
  logic        pop;
  assign pop = wd_valid & wd_ready;
  assign q   = s[0];
  // entry k: on a pop it takes the next entry's word, or the pushed word if that goes to entry k + 1's place; else
  // the pushed word if it goes to entry k's place
  for (genvar k = 0; k < 8; k++) begin : g_s
    always_ff @(posedge clk) begin
      if (pop) begin
        if (push && qoh[k + 1]) s[k] <= d;
        else if (k < 7)         s[k] <= s[(k < 7) ? k + 1 : 7];
      end else if (push && qoh[k]) begin
        s[k] <= d;
      end
    end
  end
endmodule


// a down counter: loaded with lv - 1, else less one when en
module gemm2_dcnt #(parameter int W = 12) (
  input  logic         clk, ld, en,
  input  logic [W-1:0] lv,
  output logic [W-1:0] q
);
  function automatic logic [W-1:0] dec(input logic [W-1:0] v);
    dec = {(v[5:0] == 6'd0) ? v[W-1:6] - 1'b1 : v[W-1:6], v[5:0] - 6'd1};
  endfunction
  always_ff @(posedge clk)
    if (ld) q <= dec(lv);
    else if (en) q <= dec(q);
endmodule

// a row pointer: q += lv over six cycles from a request's acceptance in state 1 (4 bits a cycle, q rotating right);
// the addend register follows lv while idle; busy: the add under way (q not whole)
module gemm2_racc (
  input  logic        clk, rst, clr, rq_valid, rq_ready,
  input  logic [1:0]  st,
  input  logic [23:0] lv,
  output logic [23:0] q,
  output logic        busy
);
  logic [5:0] rot;
  logic [23:0] v;
  logic       c;
  wire  [4:0] sum = {1'b0, q[3:0]} + {1'b0, v[3:0]} + {4'd0, c & ~rot[5]};
  assign busy = rot[0];
  always_ff @(posedge clk) begin
    if (rot[0]) begin
      {c, q} <= {sum[4], sum[3:0], q[23:4]};
      v      <= {4'd0, v[23:4]};
      rot    <= {1'b0, rot[5:1]};
    end else begin
      v <= lv;
      if ((st == 2'd1) & rq_valid & rq_ready) rot <= 6'b111111;
    end
    if (clr) q <= '0;
    if (rst | clr) rot <= '0;
  end
endmodule

// a pointer and its successor: on en q takes q1 and q1 its successor (6-bit carry-select halves)
module gemm2_ptr #(parameter int W = 11) (
  input  logic         clk, clr, en,
  output logic [W-1:0] q, q1
);
  if (W > 6) begin : g_cs
    always_ff @(posedge clk)
      if (clr) begin
        q  <= '0;
        q1 <= W'(1);
      end else if (en) begin
        q  <= q1;
        q1 <= {(&q1[5:0]) ? q1[W-1:6] + 1'b1 : q1[W-1:6], q1[5:0] + 6'd1};
      end
  end else begin : g_plain
    always_ff @(posedge clk)
      if (clr) begin
        q  <= '0;
        q1 <= W'(1);
      end else if (en) begin
        q  <= q1;
        q1 <= q1 + 1'b1;
      end
  end
endmodule

// the write slots' down counter: loaded with lv as the write request is taken (ws == W_REQ, 1), else less one a pop
module gemm2_scnt #(parameter int W = 12) (
  input  logic         clk, rq_valid, rq_ready, wd_valid, wd_ready,
  input  logic [1:0]   ws,
  input  logic [W-1:0] lv,
  output logic [W-1:0] q
);
  always_ff @(posedge clk)
    if ((ws == 2'd1) & rq_valid & rq_ready) q <= lv;
    else if (wd_valid & wd_ready) q <= {(q[5:0] == 6'd0) ? q[W-1:6] - 1'b1 : q[W-1:6], q[5:0] - 6'd1};
endmodule

// the activation burst's beat counter: loaded with xrows rows' beats at x_go (xs == O_IDLE, 0), less one a beat
// (xs == O_XRX, 2); last: the coming beat is the burst's last
module gemm2_xcnt #(parameter int LGR = 5) (
  input  logic        clk, x_go, rd_valid, rd_ready,
  input  logic [1:0]  xs,
  input  logic [15:0] xrows,
  output logic [16:0] q,
  output logic        last
);
  wire [16:0] dec = {(q[11:0] == 12'd0) ? q[16:12] - 5'd1 : q[16:12],
                     (q[5:0] == 6'd0) ? q[11:6] - 6'd1 : q[11:6], q[5:0] - 6'd1};
  always_ff @(posedge clk)
    if ((xs == 2'd0) & x_go) begin
      q    <= 17'(32'(xrows) << LGR);
      last <= ((32'(xrows) << LGR) == 32'd1);
    end else if ((xs == 2'd2) & rd_valid & rd_ready) begin
      q    <= dec;
      last <= (q == 17'd2);
    end
endmodule

// the ring reads' issue (registered): a read is issued only when its word will have a place in the queue of eight,
// counting the words queued (qoh), arriving (inflt) and issued now
module gemm2_issue #(parameter int W = 12) (
  input  logic         clk, rst, cap, wleft_nz,
  input  logic [8:0]   qoh,
  input  logic [W-1:0] wleft,
  output logic         issue
);
  logic [2:0] inflt;
  always_ff @(posedge clk) begin
    issue <= (issue ? (wleft != W'(1)) : wleft_nz) &
             (|(qoh & (9'h0ff >> ({1'b0, inflt} + {3'd0, issue}))));
    inflt <= inflt + {2'd0, issue} - {2'd0, cap};
    if (rst) begin
      issue <= 1'b0;
      inflt <= 3'd0;
    end
  end
endmodule

// the request's fields: loaded every cycle no request is out, from the source that will raise rq_valid (an activation
// burst at x_go, a write in W_REQ (ws 1), else the tile loader: row 0 at chunk_req), held while it is out
module gemm2_rqf #(parameter int LGE = 2, parameter int LGR = 0, parameter int CW = 7) (
  input  logic          clk, rq_valid, x_go, chunk_req,
  input  logic [1:0]    ws,
  input  logic [23:0]   arow, wrow,
  input  logic [15:0]   xrows,
  input  logic [CW-1:0] wcount,
  input  logic [9:0]    tile_idx,
  output gemm2_pkg::rq_t rq
);
  localparam int E = 1 << LGE;
  always_ff @(posedge clk)
    if (~rq_valid) begin
      if (x_go) begin
        rq.write  <= 1'b0;
        rq.region <= 2'd1;
        rq.row    <= 32'(arow);
        rq.count  <= 32'(xrows);
      end else if (ws == 2'd1) begin
        rq.write  <= 1'b1;
        rq.region <= 2'd2;
        rq.row    <= 32'(wrow);
        rq.count  <= 32'(wcount);
      end else begin
        rq.write  <= 1'b0;
        rq.region <= 2'd0;
        rq.row    <= chunk_req ? 32'(0) : 32'(tile_idx) << (LGE - LGR);
        rq.count  <= 32'(E >> LGR);
      end
    end
endmodule

// The read-out's valid pipeline (n3's gemm_tpipe without the tags: the ring takes the results in order).
module gemm2_tpipe #(parameter int TPIPE = 21) (
  input  logic clk,
  input  logic rst,
  input  logic r_rd,
  output logic y_wr,
  output logic t_empty
);
  logic [TPIPE-1:0] t_valid;
  assign y_wr = t_valid[TPIPE - 1];
  always_ff @(posedge clk) begin
    if (rst) begin
      t_valid <= '0;
      t_empty <= 1'b1;
    end else begin
      t_valid <= {t_valid[TPIPE - 2:0], r_rd};
      t_empty <= ~r_rd & (t_valid[TPIPE - 2:0] == '0);
    end
  end
endmodule

// Factored static job parameter capture (keeps 70 static flops off top-level FSM fan-out).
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


// 1-stage registered broadcast tree for swap (aligns swap 1 cycle ahead of registered x_in in gemm_skewp).
module gemm_swap_bcast #(parameter int G = 1) (
  input  logic         clk, rst,
  input  logic         in,
  output logic [G-1:0] out
);
  for (genvar g = 0; g < G; g++) begin : g_l
    gemm_reg #(.W(1), .RST_EN(1)) u (.clk(clk), .rst(rst), .d(in), .q(out[g]));
  end
endmodule

// Leaf register slice (kept as distinct instances across hierarchy so synthesis preserves broadcast trees).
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

// 1-bit reset stretcher root (2-cycle pulse on any 1-cycle rst).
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

// 2-stage stretched synchronous reset broadcast tree (wiring wrapper over distinct gemm_reg leaves).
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

// Generic 2-stage registered broadcast tree (wiring wrapper: M1 Stage-1 + G Stage-2 distinct gemm_reg leaves).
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

// Stage-1 root for {rd_valid & rd_ready, beat0}.
module gemm_rd_root (
  input  logic       clk, rst,
  input  logic       rd_v, rd_r, b0,
  output logic [1:0] q
);
  logic tk;
  assign tk = rd_v & rd_r;
  always_ff @(posedge clk) q <= rst ? 2'b00 : {tk, b0};
endmodule

// 2-stage registered broadcast tree for {rd_valid & rd_ready, beat0} (M1 Stage-1 + G Stage-2 distinct leaves).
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

// 4-bit slice of distributed tile-row load pulse shift register (+1 align reg matching 2-stage gemm_wreg34).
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

// Wiring wrapper for distributed tile-row load generator (E/4 identical 4-bit slices, no wrap-around).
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

// 34-bit pipeline stage for travelling-sum weight differences (col-group skew and vertical stack distribution).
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

// 2-stage 4+4 CSel weight-capture + Pogue-Nicolici edge weight-difference slice (< 320 ps!).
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
  // Stage A: 4+4 parallel CSel low-8b subtraction (unconditional pipeline; only w_prev gated by rd_t!)
  wire [4:0] s0_a  = {1'b0, p2[3:0]}   + {1'b0, ~w_prev[3:0]}   + 5'd1;
  wire [4:0] s0_b0 = {1'b0, p2[7:4]}   + {1'b0, ~w_prev[7:4]};
  wire [4:0] s0_b1 = {1'b0, p2[7:4]}   + {1'b0, ~w_prev[7:4]}   + 5'd1;
  wire [8:0] sub0_lo = {s0_a[4] ? s0_b1 : s0_b0, s0_a[3:0]};
  wire [4:0] s1_a  = {1'b0, p2[19:16]} + {1'b0, ~w_prev[19:16]} + 5'd1;
  wire [4:0] s1_b0 = {1'b0, p2[23:20]} + {1'b0, ~w_prev[23:20]};
  wire [4:0] s1_b1 = {1'b0, p2[23:20]} + {1'b0, ~w_prev[23:20]} + 5'd1;
  wire [8:0] sub1_lo = {s1_a[4] ? s1_b1 : s1_b0, s1_a[3:0]};
  // Stage B: 4+5 parallel CSel high-9b subtraction (unconditional pipeline -> zero en_q fanout!)
  wire [4:0] h0_a  = {1'b0, ua0_q[3:0]} + {1'b0, ~wb0_q[3:0]} + {4'd0, lo0_q[8]};
  wire [4:0] h0_b0 = {1'b0, ua0_q[7:4]} + {1'b1, ~wb0_q[7:4]};
  wire [4:0] h0_b1 = {1'b0, ua0_q[7:4]} + {1'b1, ~wb0_q[7:4]} + 5'd1;
  wire [8:0] sub0_hi = {h0_a[4] ? h0_b1 : h0_b0, h0_a[3:0]};
  wire [4:0] h1_a  = {1'b0, ua1_q[3:0]} + {1'b0, ~wb1_q[3:0]} + {4'd0, lo1_q[8]};
  wire [4:0] h1_b0 = {1'b0, ua1_q[7:4]} + {1'b1, ~wb1_q[7:4]};
  wire [4:0] h1_b1 = {1'b0, ua1_q[7:4]} + {1'b1, ~wb1_q[7:4]} + 5'd1;
  wire [8:0] sub1_hi = {h1_a[4] ? h1_b1 : h1_b0, h1_a[3:0]};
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

// Weight capture + edge weight differencer + column-group skew pipeline (wbeat0 for wcorr, dwbeat_cs for array).
module gemm_wreg #(parameter int LGE = 2, parameter int NS_C = 1) (
  input  logic                    clk,
  input  logic [2*NS_C-1:0]       rd_ctrl,             // {rd_t, beat0} per col-group
  input  logic [16*(1<<LGE)-1:0]  rd_d,
  output logic [16*(1<<LGE)-1:0]  wbeat0,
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

// SW-bit 1-stage vertical weight-correction stack register.
module gemm_cwpipe #(parameter int SW = 39) (
  input  logic          clk,
  input  logic [SW-1:0] d,
  output logic [SW-1:0] q
);
  always_ff @(posedge clk) q <= d;
endmodule

// 4-bit x D-stage resettable shift register slice (used for stack ld alignment and wcorr cld delay).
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

// 3-stage 4+4+5 parallel CSel 13+13+13-bit CPA modulo 2^SW (SW <= 39, < 330 ps!).
module gemm_cpa39 #(parameter int SW = 39, parameter int NEG = 0) (
  input  logic          clk,
  input  logic [SW-1:0] a, b,
  input  logic          cin_in,
  output logic [SW-1:0] sum_o
);
  logic [38:0] ae, be;
  if (NEG == 1) begin : g_neg
    logic [SW-1:0] na, nb, c2, ns, nc;
    assign na = ~a;
    assign nb = ~b;
    assign c2 = {(SW-2)'(0), 2'b10};
    assign ns = na ^ nb ^ c2;
    assign nc = {((na & nb) | (na & c2) | (nb & c2)), 1'b0};
    assign ae = {{(39-SW){1'b0}}, ns};
    assign be = {{(39-SW){1'b0}}, nc};
  end else begin : g_pos
    assign ae = {{(39-SW){1'b0}}, a};
    assign be = {{(39-SW){1'b0}}, b};
  end
  logic [12:0] s1_lo_q;
  logic        s1_cy, s2_cy;
  logic [25:0] s1_a_hi, s1_b_hi, s2_lo_q;
  logic [12:0] s2_a_hi, s2_b_hi;
  logic [38:0] full_q;
  // Stage 1: 4+4+5 parallel CSel
  wire [4:0] l0  = {1'b0, ae[3:0]}  + {1'b0, be[3:0]}  + {4'd0, cin_in};
  wire [4:0] m00 = {1'b0, ae[7:4]}  + {1'b0, be[7:4]};
  wire [4:0] m01 = {1'b0, ae[7:4]}  + {1'b0, be[7:4]}  + 5'd1;
  wire [5:0] h00 = {1'b0, ae[12:8]} + {1'b0, be[12:8]};
  wire [5:0] h01 = {1'b0, ae[12:8]} + {1'b0, be[12:8]} + 6'd1;
  wire c0_2 = l0[4] ? m01[4] : m00[4];
  // Stage 2: 4+4+5 parallel CSel
  wire [4:0] l1  = {1'b0, s1_a_hi[3:0]}  + {1'b0, s1_b_hi[3:0]}  + {4'd0, s1_cy};
  wire [4:0] m10 = {1'b0, s1_a_hi[7:4]}  + {1'b0, s1_b_hi[7:4]};
  wire [4:0] m11 = {1'b0, s1_a_hi[7:4]}  + {1'b0, s1_b_hi[7:4]}  + 5'd1;
  wire [5:0] h10 = {1'b0, s1_a_hi[12:8]} + {1'b0, s1_b_hi[12:8]};
  wire [5:0] h11 = {1'b0, s1_a_hi[12:8]} + {1'b0, s1_b_hi[12:8]} + 6'd1;
  wire c1_2 = l1[4] ? m11[4] : m10[4];
  // Stage 3: 4+4+5 parallel CSel
  wire [4:0] l2  = {1'b0, s2_a_hi[3:0]}  + {1'b0, s2_b_hi[3:0]}  + {4'd0, s2_cy};
  wire [4:0] m20 = {1'b0, s2_a_hi[7:4]}  + {1'b0, s2_b_hi[7:4]};
  wire [4:0] m21 = {1'b0, s2_a_hi[7:4]}  + {1'b0, s2_b_hi[7:4]}  + 5'd1;
  wire [4:0] h20 = s2_a_hi[12:8]         + s2_b_hi[12:8];
  wire [4:0] h21 = s2_a_hi[12:8]         + s2_b_hi[12:8]         + 5'd1;
  wire c2_2 = l2[4] ? m21[4] : m20[4];
  always_ff @(posedge clk) begin
    {s1_cy, s1_lo_q}        <= {c0_2 ? h01 : h00, l0[4] ? m01[3:0] : m00[3:0], l0[3:0]};
    s1_a_hi                 <= ae[38:13];
    s1_b_hi                 <= be[38:13];
    {s2_cy, s2_lo_q[25:13]} <= {c1_2 ? h11 : h10, l1[4] ? m11[3:0] : m10[3:0], l1[3:0]};
    s2_lo_q[12:0]           <= s1_lo_q;
    s2_a_hi                 <= s1_a_hi[25:13];
    s2_b_hi                 <= s1_b_hi[25:13];
    full_q                  <= {c2_2 ? h21 : h20, l2[4] ? m21[3:0] : m20[3:0], l2[3:0], s2_lo_q};
  end
  assign sum_o = full_q[SW-1:0];
endmodule

// Pipelined carry-save 4:2 compressor tree reducing 2*H rows of width W to 2 rows in (LGE - 1) stages.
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
endmodule

// 3-stage 4x4 (4+4+4+4)-bit nibble-split CS 16x16 multiplier (283 ps).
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

// 3-stage 4x4 (4+4+4+4)-bit nibble-split CS activation correction (283 ps).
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

// Weight correction: -sum_t w_u[2t] * w_u[2t+1] modulo 2^SW, latency = LGE + 5 cycles.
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

// Input skew + activation correction from direct activation store x_in (zero xbuf/xbmux2!).
module gemm_skewp #(parameter int LGE = 2, parameter int NS_C = 1, parameter int CX_PAD = 0) (
  input  logic                   clk,
  input  logic [NS_C-1:0]        swap_t,
  input  logic [16*(1<<LGE)-1:0] x_in,
  output logic [(1<<(LGE-1))-1:0] swap_o,
  output logic [16*(1<<LGE)-1:0]  x_o,
  output logic [31+LGE:0]         cx
);
  localparam int E   = 1 << LGE;
  localparam int H   = E / 2;
  localparam int S_C = H / NS_C;
  localparam int SW  = 32 + LGE;

  logic [SW*E-1:0] rows;
  for (genvar t = 0; t < H; t++) begin : g_col
    localparam int G = t / S_C;
    logic [31:0] x0;
    always_ff @(posedge clk) x0 <= x_in[32*t +: 32];
    logic [32:0] p0, p1;
    gemm_xpair_cs xp (.clk(clk), .a(x0[15:0]), .b(x0[31:16]), .r0(p0), .r1(p1));
    if (t == 0) begin : g_t0
      assign swap_o[0] = swap_t[G];
      assign x_o[31:0] = x0;
    end else if (t == 1) begin : g_t1
      logic [32:0] d1;
      always_ff @(posedge clk) d1 <= {swap_t[G], x0};
      assign swap_o[1]   = d1[32];
      assign x_o[63:32]  = d1[31:0];
    end else begin : g_tn
      logic [33*t-1:0] d;
      always_ff @(posedge clk) d <= {d[33*(t-1)-1:0], swap_t[G], x0};
      assign swap_o[t]        = d[33*(t-1) + 32];
      assign x_o[32*t +: 32]  = d[33*(t-1) +: 32];
    end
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

// Array with stacked vertical 34b dw_d / 39b cw_d / ld / cld distribution and 3-stage travelling-sum rows.
module gemm_arrayf #(parameter int LGE = 2, parameter int NS_R = 1, parameter int NS_C = 1,
                     parameter int WCORR_L = 7, parameter int S_PAD = 0) (
  input  logic                       clk,
  input  logic [NS_R-1:0]            rst_t,
  input  logic [(1<<LGE)-1:0]        ld0,
  input  logic [34*(1<<(LGE-1))-1:0] dw_d0,
  input  logic [31+LGE:0]            cw_d0,
  input  logic [(1<<(LGE-1))-1:0]    swap,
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

  // Travelling sums: row 0 receives a_in = {1'b0, x[31:16]}, b_in = {1'b0, x[15:0]} per column (34b/col = DWW).
  logic [H*(E+1)-1:0]   sw;
  logic [DWW*(E+1)-1:0] ab;
  logic [SW*(E+1)-1:0]  cxv;
  logic [E:0]           ard, af;
  logic [VW*(E+1)-1:0]  av;
  logic [16*(E+1)-1:0]  mul_c, zp_c, lo_c, hi_c;
  logic [6*(E+1)-1:0]   sh_c;

  assign sw[H-1:0]    = swap;
  for (genvar t = 0; t < H; t++) begin : g_ab0
    assign ab[34*t +: 17]      = {1'b0, x[32*t+16 +: 16]};
    assign ab[34*t + 17 +: 17] = {1'b0, x[32*t    +: 16]};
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

  for (genvar i = 0; i < E; i++) begin : g_row
    localparam int S = i / S_R;
    gemm_rowf #(.LGE(LGE), .NS_C(NS_C), .S_PAD(S_PAD)) row (
      .clk(clk), .rst(rst_t[S]),
      .ld(ld_st[i]), .dw_d(dw_st[DWW*S +: DWW]),
      .cld(cld_st[i]), .cw_d(cw_st[SW*S +: SW]),
      .swap_in(sw[H*i +: H]), .ab_in(ab[DWW*i +: DWW]), .cx_in(cxv[SW*i +: SW]),
      .a_rd(ard[i]), .a_first(af[i]), .a_v(av[VW*i +: VW]),
      .r_rd(r_rd_t[S]), .r_v(r_v_t[VW*S +: VW]),
      .mul(mul_c[16*i +: 16]), .shift(sh_c[6*i +: 6]),
      .zp(zp_c[16*i +: 16]), .lo(lo_c[16*i +: 16]), .hi(hi_c[16*i +: 16]),
      .swap_out(sw[H*(i+1) +: H]), .ab_out(ab[DWW*(i+1) +: DWW]), .cx_out(cxv[SW*(i+1) +: SW]),
      .a_rd_o(ard[i+1]), .a_first_o(af[i+1]), .a_v_o(av[VW*(i+1) +: VW]),
      .mul_o(mul_c[16*(i+1) +: 16]), .shift_o(sh_c[6*(i+1) +: 6]),
      .zp_o(zp_c[16*(i+1) +: 16]), .lo_o(lo_c[16*(i+1) +: 16]), .hi_o(hi_c[16*(i+1) +: 16]),
      .y(y[16*i +: 16]));
  end
endmodule

// Row with 3-stage Pogue-Nicolici travelling-sum cells, 2-bank 5-limb CSel SRAM accumulator, and 18-stage scale.
module gemm_rowf #(parameter int LGE = 2, parameter int NS_C = 1, parameter int S_PAD = 0) (
  input  logic                       clk,
  input  logic                       rst,
  input  logic                       ld,
  input  logic [34*(1<<(LGE-1))-1:0] dw_d,
  input  logic                       cld,
  input  logic [31+LGE:0]            cw_d,
  input  logic [(1<<(LGE-1))-1:0]    swap_in,
  input  logic [34*(1<<(LGE-1))-1:0] ab_in,
  input  logic [31+LGE:0]            cx_in,
  input  logic                       a_rd, a_first,
  input  logic [LGE+2:0]             a_v,
  input  logic                       r_rd,
  input  logic [LGE+2:0]             r_v,
  input  logic [15:0]                mul,
  input  logic [5:0]                 shift,
  input  logic [15:0]                zp, lo, hi,
  output logic [(1<<(LGE-1))-1:0]    swap_out,
  output logic [34*(1<<(LGE-1))-1:0] ab_out,
  output logic [31+LGE:0]            cx_out,
  output logic                       a_rd_o, a_first_o,
  output logic [LGE+2:0]             a_v_o,
  output logic [15:0]                mul_o,
  output logic [5:0]                 shift_o,
  output logic [15:0]                zp_o, lo_o, hi_o,
  output logic [15:0]                y
);
  localparam int E   = 1 << LGE;
  localparam int H   = E / 2;
  localparam int S_C = H / NS_C;
  localparam int SW  = 32 + LGE;
  localparam int VW  = LGE + 3;

  logic                swap0_d1;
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
    gemm_cell_wallace_3s #(.SW(SW)) u (
      .clk(clk), .ld(ld_cg[t / S_C]), .dw_d(dw_d[34*t +: 34]), .swap_in(swap_in[t]),
      .a_in(ab_in[34*t +: 17]), .b_in(ab_in[34*t + 17 +: 17]),
      .s0_in(s0[SW*t +: SW]), .s1_in(s1[SW*t +: SW]),
      .swap_out(swap_out[t]),
      .a_out(ab_out[34*t +: 17]), .b_out(ab_out[34*t + 17 +: 17]),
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

  // 2-bank 512-word SRAM accumulator (1024 entries/row at LGE=7, bank = v[1], addr = {v[VW-1:2], v[0]})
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
  // Flat one-hot replicated 2-bank select + a_first mask
  assign rd_d[23:0]  = ({24{rd_oh_lo[0]}} & d0[23:0])  | ({24{rd_oh_lo[1]}} & d1[23:0]);
  assign rd_d[47:24] = ({24{rd_oh_hi[0]}} & d0[47:24]) | ({24{rd_oh_hi[1]}} & d1[47:24]);

  // Parallel 5+4 CSel 9-bit redundant-carry limb adders (2-bank fanout -> < 340 ps into SRAM wd!)
  wire [5:0] l0  = {1'b0, u0_q[4:0]}   + {1'b0, u1_q[4:0]};
  wire [4:0] h00 = {1'b0, u0_q[8:5]}   + {1'b0, u1_q[8:5]};
  wire [4:0] h01 = {1'b0, u0_q[8:5]}   + {1'b0, u1_q[8:5]}   + 5'd1;
  wire [9:0] lm0 = {l0[5] ? h01 : h00, l0[4:0]};
  wire [5:0] l1  = {1'b0, u0_q[13:9]}  + {1'b0, u1_q[13:9]}  + {5'd0, c_q[0]};
  wire [4:0] h10 = {1'b0, u0_q[17:14]} + {1'b0, u1_q[17:14]};
  wire [4:0] h11 = {1'b0, u0_q[17:14]} + {1'b0, u1_q[17:14]} + 5'd1;
  wire [9:0] lm1 = {l1[5] ? h11 : h10, l1[4:0]};
  wire [5:0] l2  = {1'b0, u0_q[22:18]} + {1'b0, u1_q[22:18]} + {5'd0, c_q[1]};
  wire [4:0] h20 = {1'b0, u0_q[26:23]} + {1'b0, u1_q[26:23]};
  wire [4:0] h21 = {1'b0, u0_q[26:23]} + {1'b0, u1_q[26:23]} + 5'd1;
  wire [9:0] lm2 = {l2[5] ? h21 : h20, l2[4:0]};
  wire [5:0] l3  = {1'b0, u0_q[31:27]} + {1'b0, u1_q[31:27]} + {5'd0, c_q[2]};
  wire [4:0] h30 = {1'b0, u0_q[35:32]} + {1'b0, u1_q[35:32]};
  wire [4:0] h31 = {1'b0, u0_q[35:32]} + {1'b0, u1_q[35:32]} + 5'd1;
  wire [9:0] lm3 = {l3[5] ? h31 : h30, l3[4:0]};
  wire [4:0] l4  = {1'b0, u0_q[39:36]} + {1'b0, u1_q[39:36]} + {4'd0, c_q[3]};
  wire [3:0] h40 = u0_q[43:40]         + u1_q[43:40];
  wire [3:0] h41 = u0_q[43:40]         + u1_q[43:40]         + 4'd1;
  wire [7:0] lm4 = {l4[4] ? h41 : h40, l4[3:0]};
  assign wd  = {lm3[9], lm2[9], lm1[9], lm0[9], lm4, lm3[8:0], lm2[8:0], lm1[8:0], lm0[8:0]};

  srambank_128x4x48_6t122 m0 (.clk(clk), .ADDRESS(ad0), .wd(wd), .banksel(rd0 | wr0), .read(rd0 & ~wr0),
                              .write(wr0), .dataout(d0));
  srambank_128x4x48_6t122 m1 (.clk(clk), .ADDRESS(ad1), .wd(wd), .banksel(rd1 | wr1), .read(rd1 & ~wr1),
                              .write(wr1), .dataout(d1));

  always_ff @(posedge clk) begin
    mul_o     <= mul;
    shift_o   <= shift;
    zp_o      <= zp;
    lo_o      <= lo;
    hi_o      <= hi;
    if (cld) cw_sh <= cw_d;
    swap0_d1  <= swap_out[0];
    if (swap0_d1) cw_act <= cw_sh;
    cx_out    <= cx_in;
    cs_s_q    <= se0 ^ se1 ^ nc;
    cs_c_q    <= ((se0 & se1) | (se0 & nc) | (se1 & nc)) << 1;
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

  gemm_scale_n3 sc (
    .clk(clk), .d0(d0), .d1(d1), .sel(r_sel),
    .mul(mul_o), .shift(shift_o), .zp(zp_o), .lo(lo_o), .hi(hi_o), .y(y));
endmodule

// 3-stage Pogue-Nicolici travelling-sums (4+4+4+5)-split no-5x5 17x17+s0+s1 CS cell (319 ff).
// Stage 1: travelling-sum 17b adds; Stage 2: 10x 4x4 + 6x 4x5 + 1b corner t33 packed disjointly in
// always_ff (<= only, srcgate clean, fast Verilator); Stage 3: 9 -> 2 shared-XOR Wallace (4 CSA levels).
module gemm_cell_wallace_3s #(parameter int SW = 39) (
  input  logic          clk,
  input  logic          ld,
  input  logic [33:0]   dw_d,
  input  logic          swap_in,
  input  logic [16:0]   a_in, b_in,
  input  logic [SW-1:0] s0_in, s1_in,
  output logic          swap_out,
  output logic [16:0]   a_out, b_out,
  output logic [SW-1:0] s0_out, s1_out
);
  logic [33:0]   dw_sh, dw_act;
  logic [31:0]   r0_q;
  logic [24:0]   r1_q, r2_q;
  logic [16:0]   r3_q, r4_q;
  logic [5:0]    t33_q;
  logic [8:0]    p03_q, p30_q;
  logic [SW-1:0] ns0, ns1;
  logic [38:0]   s0_e, s1_e;
  if (SW == 39) begin : g_sw39
    assign s0_e = s0_in;
    assign s1_e = s1_in;
  end else begin : g_swn
    assign s0_e = {{(39-SW){1'b0}}, s0_in};
    assign s1_e = {{(39-SW){1'b0}}, s1_in};
  end
  // Stage 3: 9 -> 2 shared-XOR Wallace (4 CSA levels: 9 -> 6 -> 4 -> 3 -> 2)
  always_comb begin
    logic [38:0] u0, u1, u2, v0, v1, w0, w1, x0, x1, q;
    u0 = {7'd0,  r0_q};
    u1 = {10'd0, r1_q, 4'd0};
    u2 = {10'd0, r2_q, 4'd0};
    q = u0 ^ u1; v0 = q ^ u2; v1 = ((u0 & u1) | (q & u2)) << 1;
    u0 = {5'd0,  t33_q, 3'd0, r3_q, 8'd0};
    u1 = {14'd0, r4_q, 8'd0};
    u2 = {18'd0, p03_q, 12'd0};
    q = u0 ^ u1; w0 = q ^ u2; w1 = ((u0 & u1) | (q & u2)) << 1;
    u0 = {18'd0, p30_q, 12'd0};
    q = s0_e ^ s1_e; x0 = q ^ u0; x1 = ((s0_e & s1_e) | (q & u0)) << 1;
    q = v0 ^ x0; u0 = q ^ x1; u1 = ((v0 & x0) | (q & x1)) << 1;
    q = v1 ^ w0; v0 = q ^ w1; v1 = ((v1 & w0) | (q & w1)) << 1;
    q = u0 ^ u1; w0 = q ^ v0; w1 = (((u1 | v0) & u0) | (u1 & v0)) << 1;
    q = w0 ^ w1; u0 = q ^ v1; u1 = ((w0 & w1) | (q & v1)) << 1;
    ns0 = u0[SW-1:0];
    ns1 = u1[SW-1:0];
  end
  always_ff @(posedge clk) begin
    if (ld) dw_sh <= dw_d;
    if (swap_in) dw_act <= dw_sh;
    swap_out <= swap_in;
    a_out <= a_in + dw_act[16:0];
    b_out <= b_in + dw_act[33:17];
    r0_q  <= {8'(a_out[15:12] * b_out[15:12]), 8'(a_out[11:8] * b_out[11:8]), 8'(a_out[7:4] * b_out[7:4]), 8'(a_out[3:0] * b_out[3:0])};
    r1_q  <= {9'(a_out[11:8]  * b_out[16:12]), 8'(a_out[7:4]  * b_out[11:8]), 8'(a_out[3:0] * b_out[7:4])};
    r2_q  <= {9'(a_out[16:12] * b_out[11:8]),  8'(a_out[11:8] * b_out[7:4]),  8'(a_out[7:4] * b_out[3:0])};
    r3_q  <= {9'(a_out[7:4]   * b_out[16:12]), 8'(a_out[3:0]  * b_out[11:8])};
    r4_q  <= {9'(a_out[16:12] * b_out[7:4]),   8'(a_out[11:8] * b_out[3:0])};
    p03_q <= 9'(a_out[3:0]    * b_out[16:12]);
    p30_q <= 9'(a_out[16:12]  * b_out[3:0]);
    t33_q <= {1'b0, (a_out[16] & b_out[16]), 4'd0} + {2'd0, (b_out[16] ? a_out[15:12] : 4'd0)} + {2'd0, (a_out[16] ? b_out[15:12] : 4'd0)};
    s0_out <= ns0;
    s1_out <= ns1;
  end
endmodule

// 4-stage scale head: 2-bank SRAM capture (1s) + 3-stage parallel 4+4+5 CSel carry-resolve (< 330 ps).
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

// 3-stage max-2-CSA-level 44x16 signed-by-unsigned CS multiplier (< 300 ps).
module gemm_sc_mul (
  input  logic        clk,
  input  logic [43:0] a_q,
  input  logic [15:0] mul,
  output logic [59:0] ps_q, pc_q
);
  logic [15:0] mul_q0, mul_q1, mul_q2;
  wire [59:0] pp0 = {15'd0, a_q[43], (a_q[43:29] & {15{mul_q2[0]}}), (a_q[28:15] & {14{mul_q1[0]}}), (a_q[14:0] & {15{mul_q0[0]}})};
  wire [59:0] pp1 = {15'd0, {(a_q[43:29] & {15{mul_q2[1]}}), (a_q[28:15] & {14{mul_q1[1]}}), (a_q[14:0] & {15{mul_q0[1]}})}, 1'd0};
  wire [59:0] pp2 = {14'd0, {(a_q[43:29] & {15{mul_q2[2]}}), (a_q[28:15] & {14{mul_q1[2]}}), (a_q[14:0] & {15{mul_q0[2]}})}, 2'd0};
  wire [59:0] pp3 = {13'd0, {(a_q[43:29] & {15{mul_q2[3]}}), (a_q[28:15] & {14{mul_q1[3]}}), (a_q[14:0] & {15{mul_q0[3]}})}, 3'd0};
  wire [59:0] pp4 = {12'd0, {(a_q[43:29] & {15{mul_q2[4]}}), (a_q[28:15] & {14{mul_q1[4]}}), (a_q[14:0] & {15{mul_q0[4]}})}, 4'd0};
  wire [59:0] pp5 = {11'd0, {(a_q[43:29] & {15{mul_q2[5]}}), (a_q[28:15] & {14{mul_q1[5]}}), (a_q[14:0] & {15{mul_q0[5]}})}, 5'd0};
  wire [59:0] pp6 = {10'd0, {(a_q[43:29] & {15{mul_q2[6]}}), (a_q[28:15] & {14{mul_q1[6]}}), (a_q[14:0] & {15{mul_q0[6]}})}, 6'd0};
  wire [59:0] pp7 = {9'd0, {(a_q[43:29] & {15{mul_q2[7]}}), (a_q[28:15] & {14{mul_q1[7]}}), (a_q[14:0] & {15{mul_q0[7]}})}, 7'd0};
  wire [59:0] pp8 = {8'd0, {(a_q[43:29] & {15{mul_q2[8]}}), (a_q[28:15] & {14{mul_q1[8]}}), (a_q[14:0] & {15{mul_q0[8]}})}, 8'd0};
  wire [59:0] pp9 = {7'd0, {(a_q[43:29] & {15{mul_q2[9]}}), (a_q[28:15] & {14{mul_q1[9]}}), (a_q[14:0] & {15{mul_q0[9]}})}, 9'd0};
  wire [59:0] pp10 = {6'd0, {(a_q[43:29] & {15{mul_q2[10]}}), (a_q[28:15] & {14{mul_q1[10]}}), (a_q[14:0] & {15{mul_q0[10]}})}, 10'd0};
  wire [59:0] pp11 = {5'd0, {(a_q[43:29] & {15{mul_q2[11]}}), (a_q[28:15] & {14{mul_q1[11]}}), (a_q[14:0] & {15{mul_q0[11]}})}, 11'd0};
  wire [59:0] pp12 = {4'd0, {(a_q[43:29] & {15{mul_q2[12]}}), (a_q[28:15] & {14{mul_q1[12]}}), (a_q[14:0] & {15{mul_q0[12]}})}, 12'd0};
  wire [59:0] pp13 = {3'd0, {(a_q[43:29] & {15{mul_q2[13]}}), (a_q[28:15] & {14{mul_q1[13]}}), (a_q[14:0] & {15{mul_q0[13]}})}, 13'd0};
  wire [59:0] pp14 = {2'd0, {(a_q[43:29] & {15{mul_q2[14]}}), (a_q[28:15] & {14{mul_q1[14]}}), (a_q[14:0] & {15{mul_q0[14]}})}, 14'd0};
  wire [59:0] pp15 = {1'd0, {(a_q[43:29] & {15{mul_q2[15]}}), (a_q[28:15] & {14{mul_q1[15]}}), (a_q[14:0] & {15{mul_q0[15]}})}, 15'd0};
  wire [59:0] pp16 = {({16{a_q[43]}} & ~mul_q2), 44'd0};
  wire [59:0] q0_0_p0 = pp0 ^ pp1;
  wire [59:0] q0_0_s0 = q0_0_p0 ^ pp2;
  wire [59:0] q0_0_c0 = ((pp0 & pp1) | (q0_0_p0 & pp2)) << 1;
  wire [59:0] q0_1_p0 = q0_0_s0 ^ q0_0_c0;
  wire [59:0] q0_1_s0 = q0_1_p0 ^ pp3;
  wire [59:0] q0_1_c0 = ((q0_0_s0 & q0_0_c0) | (q0_1_p0 & pp3)) << 1;
  wire [59:0] q1_0_p0 = pp4 ^ pp5;
  wire [59:0] q1_0_s0 = q1_0_p0 ^ pp6;
  wire [59:0] q1_0_c0 = ((pp4 & pp5) | (q1_0_p0 & pp6)) << 1;
  wire [59:0] q1_1_p0 = q1_0_s0 ^ q1_0_c0;
  wire [59:0] q1_1_s0 = q1_1_p0 ^ pp7;
  wire [59:0] q1_1_c0 = ((q1_0_s0 & q1_0_c0) | (q1_1_p0 & pp7)) << 1;
  wire [59:0] q2_0_p0 = pp8 ^ pp9;
  wire [59:0] q2_0_s0 = q2_0_p0 ^ pp10;
  wire [59:0] q2_0_c0 = ((pp8 & pp9) | (q2_0_p0 & pp10)) << 1;
  wire [59:0] q2_1_p0 = q2_0_s0 ^ q2_0_c0;
  wire [59:0] q2_1_s0 = q2_1_p0 ^ pp11;
  wire [59:0] q2_1_c0 = ((q2_0_s0 & q2_0_c0) | (q2_1_p0 & pp11)) << 1;
  wire [59:0] q3_0_p0 = pp12 ^ pp13;
  wire [59:0] q3_0_s0 = q3_0_p0 ^ pp14;
  wire [59:0] q3_0_c0 = ((pp12 & pp13) | (q3_0_p0 & pp14)) << 1;
  wire [59:0] q3_1_p0 = q3_0_s0 ^ q3_0_c0;
  wire [59:0] q3_1_s0 = q3_1_p0 ^ pp15;
  wire [59:0] q3_1_c0 = ((q3_0_s0 & q3_0_c0) | (q3_1_p0 & pp15)) << 1;
  logic [59:0] qa0, qa1, qa2, qa3, qa4, qa5, qa6, qa7;
  logic [15:0] pp16_q;
  wire  [59:0] pp16_e = {pp16_q, 44'd0};
  wire [59:0] mb_0_p0 = qa0 ^ qa1;
  wire [59:0] mb_0_s0 = mb_0_p0 ^ qa2;
  wire [59:0] mb_0_c0 = ((qa0 & qa1) | (mb_0_p0 & qa2)) << 1;
  wire [59:0] mb_0_p1 = qa3 ^ qa4;
  wire [59:0] mb_0_s1 = mb_0_p1 ^ qa5;
  wire [59:0] mb_0_c1 = ((qa3 & qa4) | (mb_0_p1 & qa5)) << 1;
  wire [59:0] mb_0_p2 = qa6 ^ qa7;
  wire [59:0] mb_0_s2 = mb_0_p2 ^ pp16_e;
  wire [59:0] mb_0_c2 = ((qa6 & qa7) | (mb_0_p2 & pp16_e)) << 1;
  wire [59:0] mb_1_p0 = mb_0_s0 ^ mb_0_c0;
  wire [59:0] mb_1_s0 = mb_1_p0 ^ mb_0_s1;
  wire [59:0] mb_1_c0 = ((mb_0_s0 & mb_0_c0) | (mb_1_p0 & mb_0_s1)) << 1;
  wire [59:0] mb_1_p1 = mb_0_c1 ^ mb_0_s2;
  wire [59:0] mb_1_s1 = mb_1_p1 ^ mb_0_c2;
  wire [59:0] mb_1_c1 = ((mb_0_c1 & mb_0_s2) | (mb_1_p1 & mb_0_c2)) << 1;
  logic [59:0] mr0_q, mr1_q, mr2_q, mr3_q;
  wire [59:0] mc_0_p0 = mr0_q ^ mr1_q;
  wire [59:0] mc_0_s0 = mc_0_p0 ^ mr2_q;
  wire [59:0] mc_0_c0 = ((mr0_q & mr1_q) | (mc_0_p0 & mr2_q)) << 1;
  wire [59:0] mc_1_p0 = mc_0_s0 ^ mc_0_c0;
  wire [59:0] mc_1_s0 = mc_1_p0 ^ mr3_q;
  wire [59:0] mc_1_c0 = ((mc_0_s0 & mc_0_c0) | (mc_1_p0 & mr3_q)) << 1;
  always_ff @(posedge clk) begin
    mul_q0 <= mul; mul_q1 <= mul; mul_q2 <= mul;
    qa0 <= q0_1_s0; qa1 <= q0_1_c0; qa2 <= q1_1_s0; qa3 <= q1_1_c0;
    qa4 <= q2_1_s0; qa5 <= q2_1_c0; qa6 <= q3_1_s0; qa7 <= q3_1_c0;
    pp16_q <= pp16[59:44];
    mr0_q <= mb_1_s0; mr1_q <= mb_1_c0; mr2_q <= mb_1_s1; mr3_q <= mb_1_c1;
    ps_q  <= mc_1_s0; pc_q  <= mc_1_c0;
  end
endmodule

// 5-stage 4+4+4 parallel CSel 60-bit CPA (< 345 ps).
module gemm_sc_cpa (
  input  logic        clk,
  input  logic [59:0] ps_q, pc_q,
  output logic [59:0] p_q
);
  logic [11:0] k0_lo; logic k0_cy, k1_cy, k2_cy, k3_cy;
  logic [47:0] k0_sh, k0_ch, k3_lo; logic [23:0] k1_lo, k2_sh, k2_ch;
  logic [35:0] k1_sh, k1_ch, k2_lo; logic [11:0] k3_sh, k3_ch;
  wire [4:0] c0_l   = {1'b0, ps_q[3:0]}  + {1'b0, pc_q[3:0]}  + {4'd0, 1'b0};
  wire [4:0] c0_m0  = {1'b0, ps_q[7:4]}  + {1'b0, pc_q[7:4]};
  wire [4:0] c0_m1  = {1'b0, ps_q[7:4]}  + {1'b0, pc_q[7:4]}  + 5'd1;
  wire [4:0] c0_h0  = {1'b0, ps_q[11:8]} + {1'b0, pc_q[11:8]};
  wire [4:0] c0_h1  = {1'b0, ps_q[11:8]} + {1'b0, pc_q[11:8]} + 5'd1;
  wire [8:0] c0_hi0 = {c0_m0[4] ? c0_h1 : c0_h0, c0_m0[3:0]};
  wire [8:0] c0_hi1 = {c0_m1[4] ? c0_h1 : c0_h0, c0_m1[3:0]};
  wire [4:0] c1_l   = {1'b0, k0_sh[3:0]}  + {1'b0, k0_ch[3:0]}  + {4'd0, k0_cy};
  wire [4:0] c1_m0  = {1'b0, k0_sh[7:4]}  + {1'b0, k0_ch[7:4]};
  wire [4:0] c1_m1  = {1'b0, k0_sh[7:4]}  + {1'b0, k0_ch[7:4]}  + 5'd1;
  wire [4:0] c1_h0  = {1'b0, k0_sh[11:8]} + {1'b0, k0_ch[11:8]};
  wire [4:0] c1_h1  = {1'b0, k0_sh[11:8]} + {1'b0, k0_ch[11:8]} + 5'd1;
  wire [8:0] c1_hi0 = {c1_m0[4] ? c1_h1 : c1_h0, c1_m0[3:0]};
  wire [8:0] c1_hi1 = {c1_m1[4] ? c1_h1 : c1_h0, c1_m1[3:0]};
  wire [4:0] c2_l   = {1'b0, k1_sh[3:0]}  + {1'b0, k1_ch[3:0]}  + {4'd0, k1_cy};
  wire [4:0] c2_m0  = {1'b0, k1_sh[7:4]}  + {1'b0, k1_ch[7:4]};
  wire [4:0] c2_m1  = {1'b0, k1_sh[7:4]}  + {1'b0, k1_ch[7:4]}  + 5'd1;
  wire [4:0] c2_h0  = {1'b0, k1_sh[11:8]} + {1'b0, k1_ch[11:8]};
  wire [4:0] c2_h1  = {1'b0, k1_sh[11:8]} + {1'b0, k1_ch[11:8]} + 5'd1;
  wire [8:0] c2_hi0 = {c2_m0[4] ? c2_h1 : c2_h0, c2_m0[3:0]};
  wire [8:0] c2_hi1 = {c2_m1[4] ? c2_h1 : c2_h0, c2_m1[3:0]};
  wire [4:0] c3_l   = {1'b0, k2_sh[3:0]}  + {1'b0, k2_ch[3:0]}  + {4'd0, k2_cy};
  wire [4:0] c3_m0  = {1'b0, k2_sh[7:4]}  + {1'b0, k2_ch[7:4]};
  wire [4:0] c3_m1  = {1'b0, k2_sh[7:4]}  + {1'b0, k2_ch[7:4]}  + 5'd1;
  wire [4:0] c3_h0  = {1'b0, k2_sh[11:8]} + {1'b0, k2_ch[11:8]};
  wire [4:0] c3_h1  = {1'b0, k2_sh[11:8]} + {1'b0, k2_ch[11:8]} + 5'd1;
  wire [8:0] c3_hi0 = {c3_m0[4] ? c3_h1 : c3_h0, c3_m0[3:0]};
  wire [8:0] c3_hi1 = {c3_m1[4] ? c3_h1 : c3_h0, c3_m1[3:0]};
  wire [4:0] c4_l   = {1'b0, k3_sh[3:0]}  + {1'b0, k3_ch[3:0]}  + {4'd0, k3_cy};
  wire [4:0] c4_m0  = {1'b0, k3_sh[7:4]}  + {1'b0, k3_ch[7:4]};
  wire [4:0] c4_m1  = {1'b0, k3_sh[7:4]}  + {1'b0, k3_ch[7:4]}  + 5'd1;
  wire [4:0] c4_h0  = {1'b0, k3_sh[11:8]} + {1'b0, k3_ch[11:8]};
  wire [4:0] c4_h1  = {1'b0, k3_sh[11:8]} + {1'b0, k3_ch[11:8]} + 5'd1;
  wire [8:0] c4_hi0 = {c4_m0[4] ? c4_h1 : c4_h0, c4_m0[3:0]};
  wire [8:0] c4_hi1 = {c4_m1[4] ? c4_h1 : c4_h0, c4_m1[3:0]};
  always_ff @(posedge clk) begin
    {k0_cy, k0_lo}        <= {c0_l[4] ? c0_hi1 : c0_hi0, c0_l[3:0]};
    k0_sh <= ps_q[59:12]; k0_ch <= pc_q[59:12];
    {k1_cy, k1_lo[23:12]} <= {c1_l[4] ? c1_hi1 : c1_hi0, c1_l[3:0]};
    k1_lo[11:0] <= k0_lo; k1_sh <= k0_sh[47:12]; k1_ch <= k0_ch[47:12];
    {k2_cy, k2_lo[35:24]} <= {c2_l[4] ? c2_hi1 : c2_hi0, c2_l[3:0]};
    k2_lo[23:0] <= k1_lo; k2_sh <= k1_sh[35:12]; k2_ch <= k1_ch[35:12];
    {k3_cy, k3_lo[47:36]} <= {c3_l[4] ? c3_hi1 : c3_hi0, c3_l[3:0]};
    k3_lo[35:0] <= k2_lo; k3_sh <= k2_sh[23:12]; k3_ch <= k2_ch[23:12];
    p_q   <= {(c4_l[4] ? c4_hi1[7:0] : c4_hi0[7:0]), c4_l[3:0], k3_lo};
  end
endmodule

// 6-stage scale tail: 2-stage barrel shift + 2-stage 10+11 CSel round+zp + registered cmp + clamp mux (< 330 ps).
module gemm_sc_tail (
  input  logic        clk,
  input  logic [59:0] p_q,
  input  logic [5:0]  shift,
  input  logic [15:0] zp, lo, hi,
  output logic [15:0] y
);
  logic [5:0]  sh_q0, sh_q1;
  logic [15:0] zp_q, lo_q, hi_q;
  logic signed [60:0] q_c, q_f;
  wire signed [60:0] q_c0     = sh_q0[5] ? ($signed({p_q, 1'b0}) >>> 32) : $signed({p_q, 1'b0});
  wire signed [60:0] q_coarse = q_c0 >>> {sh_q0[4:3], 3'b000};
  wire signed [60:0] q_fine   = q_c  >>> sh_q1[2:0];
  logic [5:0]  fit_grp;
  logic        neg_q, rr_cy_q, fit_t0, neg_t0;
  logic [9:0]  rr_lo_q;
  logic [10:0] r_hi_q, z_hi_q;
  logic [20:0] t_q;
  wire [20:0] r_half = {{2{q_f[19]}}, q_f[19:1]};
  wire [20:0] zp_ext = {5'd0, zp_q};
  wire [5:0] rr0  = {1'b0, r_half[4:0]}  + {1'b0, zp_ext[4:0]} + {5'd0, q_f[0]};
  wire [5:0] rr10 = {1'b0, r_half[9:5]}  + {1'b0, zp_ext[9:5]};
  wire [5:0] rr11 = {1'b0, r_half[9:5]}  + {1'b0, zp_ext[9:5]} + 6'd1;
  wire [5:0] rr2  = {1'b0, r_hi_q[4:0]}  + {1'b0, z_hi_q[4:0]} + {5'd0, rr_cy_q};
  wire [5:0] rr30 = r_hi_q[10:5]         + z_hi_q[10:5];
  wire [5:0] rr31 = r_hi_q[10:5]         + z_hi_q[10:5]        + 6'd1;
  logic        fit_t, neg_t, lt_lo_q, gt_hi_q;
  logic [15:0] t16_q;
  wire t_hi_nz = |t_q[19:16];
  wire [3:0] lt_eq = {t_q[15:12]==lo_q[15:12], t_q[11:8]==lo_q[11:8], t_q[7:4]==lo_q[7:4], t_q[3:0]==lo_q[3:0]};
  wire [3:0] lt_lt = {t_q[15:12]< lo_q[15:12], t_q[11:8]< lo_q[11:8], t_q[7:4]< lo_q[7:4], t_q[3:0]< lo_q[3:0]};
  wire [3:0] gt_eq = {t_q[15:12]==hi_q[15:12], t_q[11:8]==hi_q[11:8], t_q[7:4]==hi_q[7:4], t_q[3:0]==hi_q[3:0]};
  wire [3:0] gt_gt = {t_q[15:12]> hi_q[15:12], t_q[11:8]> hi_q[11:8], t_q[7:4]> hi_q[7:4], t_q[3:0]> hi_q[3:0]};
  wire lt_lo = t_q[20] | (~t_hi_nz & (lt_lt[3] | (lt_eq[3] & (lt_lt[2] | (lt_eq[2] & (lt_lt[1] | (lt_eq[1] & lt_lt[0])))))));
  wire gt_hi = ~t_q[20] & (t_hi_nz | gt_gt[3] | (gt_eq[3] & (gt_gt[2] | (gt_eq[2] & (gt_gt[1] | (gt_eq[1] & gt_gt[0]))))));
  always_ff @(posedge clk) begin
    sh_q0 <= shift; sh_q1 <= shift; zp_q <= zp; lo_q <= lo; hi_q <= hi;
    q_c   <= q_coarse;
    q_f   <= q_fine;
    fit_grp[0] <= (q_f[26:19] == {8{q_f[19]}});
    fit_grp[1] <= (q_f[33:27] == {7{q_f[19]}});
    fit_grp[2] <= (q_f[40:34] == {7{q_f[19]}});
    fit_grp[3] <= (q_f[47:41] == {7{q_f[19]}});
    fit_grp[4] <= (q_f[54:48] == {7{q_f[19]}});
    fit_grp[5] <= (q_f[60:55] == {6{q_f[19]}});
    neg_q   <= q_f[60];
    {rr_cy_q, rr_lo_q} <= {rr0[5] ? rr11 : rr10, rr0[4:0]};
    r_hi_q  <= r_half[20:10];
    z_hi_q  <= zp_ext[20:10];
    t_q     <= {rr2[5] ? rr31 : rr30, rr2[4:0], rr_lo_q};
    fit_t0  <= &fit_grp;
    neg_t0  <= neg_q;
    fit_t   <= fit_t0;
    neg_t   <= neg_t0;
    lt_lo_q <= lt_lo;
    gt_hi_q <= gt_hi;
    t16_q   <= t_q[15:0];
    if (~fit_t)       y <= neg_t ? lo_q : hi_q;
    else if (lt_lo_q) y <= lo_q;
    else if (gt_hi_q) y <= hi_q;
    else              y <= t16_q;
  end
endmodule

// Wiring wrapper for 18-stage factored output stage (zero own logic, all boundaries registered).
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
