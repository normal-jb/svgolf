// expect: postsynth
// Regression twin of ok_mem_const0.sv: every write still loads 0, while a runtime index selects the written lane.
// The checker accepts this at score (no never-loaded memory finding), then its pinned ls-sv rejects the runtime
// AssignmentExpression target at postsynth; keep this source-level form tested with that true full-flow stage.
module cnt #(parameter int N = 8) (
  input  logic         clk, rst, en,
  output logic [N-1:0] q
);
  logic m [0:1];
  logic u, inc;
  always_ff @(posedge clk) m[q[0]] <= 1'b0;
  always_comb u = m[1];
  always_comb inc = ((u ? 1'b1 : 1'b0) & (q == 200)) | ((u ? 1'b0 : 1'b1) & (q == 200)) | !(q == 200);
  always_ff @(posedge clk) begin
    if (rst)     q <= '0;
    else if (en) q <= q + inc;
  end
endmodule
