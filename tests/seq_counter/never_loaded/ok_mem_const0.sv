// expect: unproved
// Harmless: an unpacked array with a constant zero lane, read at that lane; the other lane is dead.
// opt_mem connects the read to the constant 0 ("removing const-0 lane"), so the post-synthesis check has
// one value for every read. Accepted by the never-loaded rule.
module cnt #(parameter int N = 8) (
  input  logic         clk, rst, en,
  output logic [N-1:0] q
);
  logic m [0:1];
  logic u, inc;
  always_ff @(posedge clk) m[0] <= 1'b0;
  always_comb u = m[0];
  always_comb inc = ((u ? 1'b1 : 1'b0) & (q == 200)) | ((u ? 1'b0 : 1'b1) & (q == 200)) | !(q == 200);
  always_ff @(posedge clk) begin
    if (rst)     q <= '0;
    else if (en) q <= q + inc;
  end
endmodule
