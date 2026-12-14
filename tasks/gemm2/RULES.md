# Task `gemm2`: the rules

The complete rules of task `gemm2`, for lookup. [The task page](README.md) states the task (the layer, the one
memory, the score in brief) and how to start; this page holds everything else. Where this page is silent, gemm's
rules hold ([gemm's rules](../gemm/RULES.md)): the arithmetic, the clocked rules, the SRAM catalogue, the hierarchy
rule, the ABC script, the golfing loop and submitting an entry.

## Contents

- [The interface](#the-interface): beats and rows, the package and the module, the job, the memory, the memory buffers
  nothing, result rows, done, timing and data-independence
- [The layouts](#the-layouts): the data formula, the weight layout, what a layout cannot do
- [The declaration](#the-declaration), with [the formula language](#the-formula-language)
- [What a design may use](#what-a-design-may-use)
- [Checking an entry](#checking-an-entry): [the stages](#the-stages), [the check points](#the-check-points), [what each
  step costs](#what-each-step-costs)
- [What the check does not show](#what-the-check-does-not-show)
- [Scoring](#scoring): area, period and cycles, [what is free](#what-is-free), [the ABC script](#the-abc-script), [why the
  memory is like this](#why-the-memory-is-like-this)
- [What a proof will have to show](#what-a-proof-will-have-to-show)
- [The files](#the-files) of the task
- [The first entries](#the-first-entries)

## The interface

`E = 2^LGE` entries make a **beat**, `16 E` bits (2,048 at the scored `LGE = 7`); entry `k` of a beat is bits
`[16k+15:16k]`. A **row** is $2^{\mathit{LGR}}$ beats: 32 beats, 4,096 words, 8 KiB at the scored `LGR = 5`. `LGR` is
a parameter of the task (decided 2026-12-01): a design's text must be right at every `LGR` from 0 to
$\min(6, \mathit{LGE})$, a row of one beat to a row of 64. On every channel a transfer happens in a cycle where valid
and ready are both 1, and a sender holds valid and its payload until then. Every output is a register.

The ports' types are the task's package [`gemm2_pkg.sv`](gemm2_pkg.sv), which the check reads before an entry's
design (an entry uses it as it is and declares no package of its name; packed structs, not SystemVerilog interfaces,
as gemm's). A packed struct's first field is its most significant bits:

```systemverilog
package gemm2_pkg;
  typedef struct packed {
    logic [3:0]  lgn;      // log2 N
    logic [15:0] batch;    // the number of vectors
    logic [15:0] mul;      // M
    logic [5:0]  shift;    // s
    logic [15:0] zp;       // the zero point
    logic [15:0] lo;       // the clamp's least result
    logic [15:0] hi;       // the clamp's largest result
  } job_t;
  typedef struct packed {
    logic        write;    // 1: a write burst (the results region only); 0: a read burst
    logic [1:0]  region;   // 0 weights, 1 activations, 2 results; 3 is refused
    logic [31:0] row;      // the first row, inside the region
    logic [31:0] count;    // rows, at least 1: the burst is count * 2^LGR beats
  } rq_t;
endpackage

module gemm2 #(parameter int LGE = 7, parameter int LGR = 5, parameter int LAT = 25) (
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
```

### The job

As in gemm: $N = 2^{\mathit{lgn}}$ with $E \le N \le 32E$, $1 \le \mathit{batch} \le 65535$, $\mathit{lo} \le
\mathit{hi}$, gemm's output stage. There is no store and so no store cap: a job of 4,096 rows may have any batch. The
environment offers a job only after the previous job's `job_done`, and the memory changes in the cycle after a job is
accepted: the weights and activations become the new job's, and every result row holds arbitrary values, fresh in
every run and every job. Nothing of an earlier job stays.

### The memory

Three regions, each a flat array of 16-bit words cut into rows: **weights** (read only: the image of the declared
weight layout), **activations** (read only: `N × batch` words placed by the declared data formula) and **results**
(read and write: `N × batch` words placed by the same formula). Word `w` of a region is entry `w mod E` of beat
`w div E`; beat `t` is beat `t mod 2^LGR` of row `t div 2^LGR`; a region's last row is padded (zeros in the inputs,
not checked in the results).

A **request** names a direction (`rq.write`), a region, a first row and a count of rows, at least 1, all inside the
region; a write outside the results region, a count of 0, region 3 or rows outside the region are refused, named,
and served no beat. The burst is those rows' beats in order. **One port, one burst at a time**, shared by reads and
writes: a request is accepted only when the previous burst has ended.

**Timed in picoseconds**, reads and writes alike: with the declared period $P$, beat $k$ of a request transferred at
the edge at time $cP$ is ready no earlier than the first edge at or after

$$
cP + T_\mathit{LAT} + k\,T_\mathit{BEAT}, \qquad T_\mathit{LAT} = 40{,}000\ \text{ps},\quad T_\mathit{BEAT} = 1{,}875\ \text{ps},
$$

`rd_valid` with the beat for a read, `wd_ready` for a write; the port moves at most one beat a cycle. Consecutive rows
of one request follow at the beat rate: the latency is paid once per request. The parameter `LAT` is
$\lceil T_\mathit{LAT} / P \rceil$. Without a clock of its own (a small check point) the memory runs at notional
timings ([the check points](#the-check-points)).

### The memory buffers nothing

A read beat falls due at its time whether the design is ready or not, and so does a write slot; nothing is kept for
the design off the chip (decided 2026-12-03, as gemm's: "any buffering has to happen on the chip using its own SRAM
area"). The check counts, in every cycle, the read beats due and not taken (the one on offer included) and the write
slots due and not filled, on the memory's own schedule, so that the environment's pauses and a clock slower than the
beat never add to it. More than **2** at once refuses the run, by name. A design that takes every beat in the cycle it
is offered holds 1; one whose ready is a register, raised when its request is accepted, takes the first beat a cycle
late and stays one behind. A design paces itself by WHEN it requests, never by holding its ready low, and a write burst
is requested when its words will be there.

### Result rows are ordinary memory

A design may read any result row and write it any number of times during the job; a row read before its first write
in the job holds arbitrary values (a run checks that a design does not use them: other unwritten contents change
nothing); a written beat is what every later read returns. After `job_done` the environment reads the results region;
decoded through the data formula it must be the reference's `Y`.

### Done

`job_done` is one cycle, after the cycle of the job's last write beat, with no burst under way; a second `job_done`,
or one during a burst, refuses the run. A request between `job_done` and the next job's acceptance, or in the cycle a
job is accepted, is refused.

### Timing and data-independence

The environment may delay any ready or valid it drives for any finite time beyond the timing above (never earlier)
and drives garbage on data lines whose valid is 0. The design starts from an arbitrary power-up state. The requests
(direction, region, row, count), the cycle of each, every valid, ready and done the design drives, and so the cycle
count of every job, must not depend on the weights, the activations or the contents of result rows not yet written.

## The layouts

The entry declares where every word sits, by formulas in [the formula language](#the-formula-language). A layout is
the witness of the existential in the statement to come ([what a proof will have to
show](#what-a-proof-will-have-to-show)): nothing about it is trusted beyond the bijection the check verifies.

**Activations and results: one formula for both.** `data` gives the word position of entry $(i, b)$ (row `i` of
vector `b`) as a formula in `i`, `b`, `n`, `batch`, `e` and `r` (beats per row). It must be a bijection onto
`0 .. n*batch - 1` at every job size the check runs; the check verifies that, builds the activations from it and reads
the results through it. One formula for both makes a design's results its own kind of input, so that layers chain.
No holes: a ragged last block is packed (the `min()` idiom below). Without a declaration: vector by vector, `b*n + i`.

| layout | `data` |
|---|---|
| vector by vector (the default) | `b*n + i` |
| entry by entry (the transposed matrix) | `i*batch + b` |
| `E × E` blocks, vector blocks outer, a beat = `E` entries of one vector | `(b//e)*e*n + (i//e)*e*min(e, batch - (b//e)*e) + (b%e)*e + i%e` |
| `E × E` blocks, vector blocks outer, a beat = one entry of `E` vectors | `(b//e)*e*n + i*min(e, batch - (b//e)*e) + b%e` |
| `E × E` blocks, entry blocks outer, a beat = `E` entries of one vector | `(i//e)*e*batch + b*e + i%e` |
| `E × E` blocks, entry blocks outer, a beat = one entry of `E` vectors | `(i//e)*e*batch + (b//e)*e*e + (i%e)*min(e, batch - (b//e)*e) + b%e` |
| interleaved pairs: two beats hold a row of all four sub-blocks of a vector pair | `(i//e)*e*batch + b*e + i%e if b >= batch - batch%2 else (i//e)*e*batch + (b//2)*2*e + ((i%e)//(e//2))*e + (b%2)*(e//2) + i%(e//2)` |
| par's: chunks of `4E` vectors, in a chunk row block by row block, a beat = `E` entries of one vector (fip's: `2E`, `2*e` for `4*e`) | `(b//(4*e))*4*e*n + (i//e)*e*min(4*e, batch - (b//(4*e))*4*e) + (b%(4*e))*e + i%e` |

**Weights: what is stored, and where.** `weights` is one of:

- `null`: the weights at 16 bits in gemm's canonical `E × E` blocks, `W[i][j]` at
  `((i//e)*(n//e) + j//e)*e*e + (i%e)*e + j%e`;
- `{"where": F}`: the weights at 16 bits, `W[i][j]` at `F`, a formula in `i`, `j`, `n`, `e`, `r` and a bijection onto
  `0 .. n*n - 1` (`i*n + j`: the plain row-major matrix; each `E × E` tile column by column:
  `((i//e)*(n//e) + j//e)*e*e + (j%e)*e + i%e`);
 - `{"image": G}`: exactly `n*n` stored 16-bit words, packed into beats, where word `p` is `G(p, n, e, r, W)`.
  `G` uses integer constants, unary minus, addition, subtraction and multiplication, and `W[A][B]`; indices use the checked
  `p`, `n`, `e`, `r` index language and must stay in range at every checked size. The image need not be injective,
  and its value is reduced modulo `2^16`; exact results remain the design's obligation.

  Shifts, masks, packing operators and summation are not in the language: two short fields cannot be packed into one
  word, and a whole-row or whole-column sum cannot be named by one expression.

The old `segments` form, stored sums or differences, upper-bit planes, and images larger than `n*n` words are
rejected. Offline preprocessing is allowed only within this exact raw-weight storage budget; other computation is
on chip. The checker verifies syntax, index bounds and the exact image size before simulation.

**What a layout cannot do.** A position formula depends only on indices and sizes, so the same jobs get the same
placement whatever the data. An image may preprocess only the weights and only within its exact `n*n`-word budget;
the checker still computes the reference from the original weights and decodes every one of the `n*batch` results.

## The declaration

`design.json`, beside the design:

```json
{
  "period_ps": 1652,
  "cycles": "<formula in n, batch, e, r, period, tlat, tbeat, lat>",
  "data": "<formula in i, b, n, batch, e, r>",
  "weights": null,
  "abc_script": null,
  "note": "<at most 300 characters>"
}
```

- `period_ps`: the clock period in picoseconds, never shorter than the composed period (optional, as gemm's).
- `cycles`: the cycles from one job's `job_done` to the next job's, identical jobs back to back at nominal timing, as
  gemm's; right for every legal job and memory timing (the check draws jobs at random).
- `data`, `weights`: [the layouts](#the-layouts).
- `abc_script`: null for the pinned flow, or a script of the allowed set ([gemm's rule](../gemm/RULES.md#the-abc-script),
  checked by `score/abc_script.py` before anything runs).

### The formula language

One language for every formula (`check/formula.py`): integers, the names listed, `+ - * // %` (floor division and its
remainder), unary minus, parentheses, `min(...)`, `max(...)`, `ceil_div(a, b)`, and the conditional
`A if C else B` with `C` one comparison (`< <= > >= == !=`) of two expressions; conditionals nest. At most 2,000
characters; at every evaluated index every divisor is nonzero (in both branches of a conditional) and every
intermediate value is below $2^{40}$ in magnitude. Every construct is an integer term of a proof assistant
(`Int.fdiv`, `Int.fmod`, `min`, `max`, if-then-else on a decidable comparison), so a layout written here can be stated
in a proof unchanged. A refusal names the column and the token, or the index where a guard breaks.

## What a design may use

Any algorithm that gives the exact sums; the results region read and written as it likes; on-chip memory as
flip-flops or blocks of the open ASAP7 SRAM catalogue ([`score/sram_asap7.json`](../../score/sram_asap7.json)), timed
with their own times, their table area counted. There is no external scratch: any storage beyond the three matrices is
on the chip and counted. Run-time `/ % **` are banned, as in every task. The design text must be legal at every `LGE`
from 2 to 7, every `LGR` from 0 to $\min(6, \mathit{LGE})$ and every `LAT` from 1 to 1024.

## Checking an entry

```bash
python3.12 check.py tasks/gemm2 design.sv --unproved --declare design.json --no-score     # the cheap check
python3.12 check.py tasks/gemm2 design.sv --unproved --declare design.json --json result.json   # the scored run
```

### The stages

As gemm's ([gemm's stages](../gemm/RULES.md#the-stages)), with these differences:

| stage | what it checks | at |
|---|---|---|
| declare | the declaration's keys and formulas in the language; the ABC script in the allowed set; the data and weight layouts bijections at every job size the check will run (the first offending index named); in a scored run, a cycle formula | once, before the check points |
| explore: results | after every `job_done` the results region decoded through `data` is the reference, every entry; every request inside its region with an allowed direction; one burst at a time; bursts complete; valid and payload held; no write beat outside a write burst; at most 2 beats due and not taken, or slots due and not filled; from random power-up states under random pauses of the job channel and the memory's three channels | every check point |
| explore: independence | the same run on data of another kind AND other contents of the unwritten result rows has the same schedule, cycle for cycle | every check point |
| explore: cycles, drawn jobs, boundary rows | as gemm's | every check point |
| explore: the scored job | the scored job twice back to back at nominal timing, the memory at the entry's period, salted random dense weights and random probes: every result right, the cycles equal to the formula; its traffic recorded (shown beside the score) | the scored parameters |
| explore: netlist | the result runs on the gate netlist | `LGE = 2, LGR = 2, LAT = 3` |

### The check points

gemm's small points, each at three row sizes: `(LGE, LAT) = (2, 3)` and `(2, 1)` at `LGR` = 0, 1 and 2, `(3, 2)` at
`LGR` = 0, 1 and 3; the point at `LGE = 4` at `LGR = 4` (two jobs of 512 and 256 rows with hundreds of vectors); and
the scored parameters, `LGE = 7`, `LGR = 5`, `LAT` = $\lceil 40000 / P \rceil$, with gemm's short jobs, drawn jobs, the
small job (`N = 4096`, batch 16, twice: its time is shown beside the score) and the scored job. The small points run
under gemm's four notional memory timings (a beat per cycle; per 1.5 cycles; per 2.5 cycles with the first beat 0.3 of
a cycle short of `LAT`; $T_\mathit{BEAT}$ itself at a clock of 1,652 ps). The point `(2, 1)` at `LGR = 1` runs jobs of
4,097 and 65,535 vectors. The job lists have ragged batches throughout (not a multiple of `E` or of a row), gemm's
sweep (a job per shift of the output stage) and jobs at the clamp's edges.

### What each step costs

A check uses two CPUs, as gemm's. Measured on 2026-12-03 on a shared machine (64 cores at a load of 70 to 100):

| step | par | fip |
|---|---|---|
| the cheap check | about 8 minutes (eleven builds: the small points take seconds each, the scored point's about 85 s) | about the same |
| the scored run | 51 minutes | 35 minutes |
| of it, synthesis (`hier`) | 11 minutes (two passes: its period moved `LAT` from 22 to 39) | 10 minutes |
| of it, the scored job | 33 minutes: 9.8 million cycles at 4,982 a second | 21 minutes: 9.5 million cycles at 7,958 a second |

**A slow model cannot finish.** A run at the scored parameters may take 5,400 s, so the scored job (two jobs, about
9.8 million cycles at par's clock) needs about 1,800 simulated cycles a second, more at a faster clock (the memory's
time is fixed in picoseconds). The check prints the model's speed early, in the cheap check too, with what it makes
of the scored job's time.

## What the check does not show

No entry of this task is proved. gemm's list holds here too ([gemm's
list](../gemm/RULES.md#what-the-check-does-not-show)): at the scored parameters dense weights run only on short jobs,
and the fixed and drawn jobs use identity weights; the scored job uses a salted random challenge, but the stimulus is
still fixed for one salt, so a design can be fitted to it; data-independence
is checked on two data sets per run; the gate netlist is simulated at one small point; the composed period is not a
routed one. And: the unwritten result rows are random in each run, not every value; the layouts are verified at the
checked job sizes, not at every size.

## Scoring

$$
\text{score} = \text{area} \times \text{cycles} \times P
$$

The repository retains an internal composed estimate for maintenance, but it is not an ASAP7 result. Public pages show
**ASAP7: not placed and routed yet** until a valid placed-and-routed run exists; the routed result is the only public
ASAP7 score. The declaration's cycles and layout are still checked at every required point.

### What is free

Only on-chip area counts: the memory, its capacity and its traffic do not. The scored job's **traffic** (rows read
from each region, rows written, and their bits) is recorded and shown beside the score, unranked: it is what an
energy figure would weigh most.

### The ABC script

As gemm's ([gemm's rule](../gemm/RULES.md#the-abc-script)): an entry may declare its own ABC script, made of commands
from the allowed set, checked before anything runs and used for every module; without one the pinned script maps it.
par declares gemm's par's script (the best of gemm's stated search, on the same cell, row and output stage; not
searched again for gemm2's par); fip declares none.

### Why the memory is like this

An accelerator's operands come from memory and its results go back to it; the interesting choice is how much on-chip
memory to spend, and on what (decided 2026-12-01). The memory's numbers are those of a few current memory packages
together: a row of 8 KiB, about 40 ns from a request to its first data, consecutive rows prepared while data flows,
the pins shared by reads and writes. At these numbers the scored job's compulsory traffic (every weight and activation
read once, every result written once: 12,288 rows) takes 0.77 ms of the port, a tenth of a job at the board's speed:
re-reading is affordable but not free, and several different strategies stay in play. gemm's memory has the same two
constants.

## What a proof will have to show

The statement is not written yet. It will say that there exist a data layout `L` (a bijection from indices to word
positions, a function of the job's sizes only) and a bounded weight image `S` such that, for every `LGE`, `LGR` and `LAT` in range, from every
power-up state, for every sequence of legal jobs, every weight matrix, every batch of activations, every legal timing
of the environment and every initial content of the result rows, with the memory holding `S(W)` and `L(X)` when each
job is accepted:

1. after the job's `job_done` the results region holds `L(Y)`, with `Y` the reference's;
2. every request lies in its region, and every write in the results region;
3. two runs that differ only in weights, activations and initial result contents show the same requests, valids,
   readys and dones in every cycle;
4. every output is a register, and no construct creates an `x` from known operands.

The layouts are existentially quantified and the proof supplies them. While entries are unproved the declaration
states them, because the check must fill the memory, and whoever uses the block (the previous layer, a host) needs them
too. When proofs arrive the solution gives each layout once, as a definition in the restricted language above, and the
checker derives the memory image from it, so the declaration and the proof cannot disagree. An entry moves to a ranked
board only with a kernel-checked proof of that statement. No entry of this task is proved.

## The files

| file | what |
|---|---|
| [`task.json`](task.json) | kind `explore-stream`, the ports, the check points, the scored job |
| [`gemm2_pkg.sv`](gemm2_pkg.sv) | the package of the ports' types |
| [`oracle.py`](oracle.py) | gemm's arithmetic; the regions, rows and layouts; the protocol and result checks |
| [`env/tb.sv`](env/tb.sv) | the environment: the memory in rows behind one port, timed in picoseconds (with gemm's `env/memtime.svh`), and the job source |
| [`reference/gen.py`](reference/gen.py) | the generator of par and fip, from gemm's module texts |

## The first entries

The task opened on 2026-12-03 with two references, gemm's machines beside the one memory (own code,
[`reference/gen.py`](reference/gen.py)):

- **par**, gemm's plain classical array: per chunk of `4E` vectors (512 at the scored size, gemm's chunk) the chunk's
  activations are read from the memory once into an on-chip buffer of catalogue SRAM (4 MiB at the scored size: what
  par chose to keep on the chip); the weights are read a tile at a time, one tile ahead of the array, once per chunk
  (8 times a job);
  after each row block its results go through a staging ring (a row block's results and a part row) to the memory, in
  whole rows. Its data layout puts every chunk's results in the order the machine makes them.
- **fip**, gemm's inner-product form, gemm's edits on par's gemm2 machine: half the multipliers per row, at chunks of
  `2E` vectors (2 MiB of buffer; the weights read 16 times a job): at fip's slower clock a tile's beats come within a
  pass of 256 vectors, so the larger buffer would buy under 2 % of the time for 14 % of the area. par declares gemm's
  par's ABC script, searched on the same cell, row and output stage.

Both declare cycle formulas derived from their schedules, exact at every check point and memory timing. Made on
the rating setup on 2026-12-03:

| entry | area | cycles | period | score | × par | through the memory (scored job) |
|---|---|---|---|---|---|---|
| par | 5.012 mm² (SRAM 1.433) | 4,882,714 | 1,052 ps | 25.75 mm²·ms | 1.000 | 2.68 Gbit: the weights 8×, the activations 1×, the results written 1× |
| fip | 3.354 mm² (SRAM 0.794) | 4,727,426 | 1,862 ps | 29.53 mm²·ms | 1.147 | 4.83 Gbit: the weights 16×, the activations 1×, the results written 1× |
| mirror | pending its rating run; generated reference and cheap check are in `reference/gen_mirror.py` | — | — | — | — | same protocol and declared layout as the row-streaming reference |

par's time is 86 % the array's passes and 4 % its row-block transitions; 10 % waits on the memory (the chunks'
fetches 5 %, the results' writes 5 %), and every weight tile loads behind a pass. fip's is 89 %, 5 % and 6 %. gemm's
par and fip, whose activations and results are free, score 17.22 and 22.04: the activation buffer (par 4 MiB, fip
2 MiB) and the memory's share are what keeping every operand in the memory costs them.
