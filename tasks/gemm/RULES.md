# Task `gemm`: the rules

The complete rules of task `gemm`, for lookup. [The task page](README.md) states the task (the layer, the three
memories, the score in brief) and how to start; this page holds everything else.

## Contents

- [The interface](#the-interface): beats, the package and the module, the job, the weights' memory, the memory
  buffers nothing, the two stores, done, timing, data-independence, why the stores are free
- [What a design may use](#what-a-design-may-use), and [the memory layout](#the-memory-layout) an entry may declare
- [Setting up](#setting-up): what the set-up commands need and do
- [Checking an entry](#checking-an-entry): what a pass looks like, [the declaration](#the-declaration), [the
  stages](#the-stages), [the check points](#the-check-points), [what each step costs](#what-each-step-costs)
- [The golfing loop](#the-golfing-loop)
- [Submitting an entry](#submitting-an-entry)
- [What the check does not show](#what-the-check-does-not-show)
- [Scoring](#scoring): area, period and cycles, [what is free](#what-is-free), [why the memory is timed in
  picoseconds](#why-the-memory-is-timed-in-picoseconds), [the hierarchy rule](#the-hierarchy-rule), [what the
  composed score leaves out](#what-the-composed-score-leaves-out), [the ABC script](#the-abc-script)
- [What a proof will have to show](#what-a-proof-will-have-to-show)
- [The files](#the-files) of the task
- [The first entries](#the-first-entries): the rule changes with their dates, and the entries

## The interface

A **segment** is `E = 2^LGE` consecutive entries of one vector, `16 E` bits (2,048 at the scored `LGE = 7`): segment
`k` of vector `b` of `X` is `X[kE .. kE+E-1][b]`, of `Y` it is `Y[kE .. kE+E-1][b]`; entry `m` of a segment is bits
`[16m+15:16m]`. A beat of the weights' memory has the same width.

The ports are grouped with packed structs (decided 2026-12-02) whose types the task provides in
[`gemm_pkg.sv`](gemm_pkg.sv). The check reads that file before an entry's design, with every tool it runs; an entry
uses it as it is and declares no package of that name. A packed struct's first field is its most significant bits, so
the order of the fields is the bit layout the environment drives and reads:

```systemverilog
// gemm_pkg: the types of the ports of task `gemm` (README.md, "The interface"; decided 2026-12-02).
//
// The task provides this file and the check reads it before an entry's design: an entry uses the types as they are
// and does not declare a package of this name. A packed struct's FIRST field is its MOST significant bits, so the
// order of the fields below is the bit layout the environment drives and reads. A design may use the types inside
// its own modules too.
package gemm_pkg;

  // A job: the layer's size, its batch and its output stage (90 bits).
  typedef struct packed {
    logic [3:0]  lgn;      // log2 N
    logic [15:0] batch;    // the number of vectors
    logic [15:0] mul;      // M
    logic [5:0]  shift;    // s
    logic [15:0] zp;       // the zero point
    logic [15:0] lo;       // the clamp's least result
    logic [15:0] hi;       // the clamp's largest result
  } job_t;

  // A burst request to the weights' memory: `len` beats from beat `addr` of the job's image (56 bits).
  typedef struct packed {
    logic [31:0] addr;
    logic [23:0] len;
  } burst_t;

  // A segment of the activation store or of the result store: segment `seg` of vector `vec`, its entries
  // seg*E .. seg*E + E - 1 (21 bits).
  typedef struct packed {
    logic [15:0] vec;
    logic [4:0]  seg;
  } seg_t;

endpackage
```

```systemverilog
module gemm #(parameter int LGE = 7, parameter int LAT = 32) (
  input  logic                   clk, rst,
  input  logic                   job_valid,          // the job channel
  input  gemm_pkg::job_t         job,
  output logic                   job_ready,
  output logic                   job_done,           // one cycle: the job's last result is written
  output logic                   rq_valid,           // the weights' memory: a burst request
  output gemm_pkg::burst_t       rq,
  input  logic                   rq_ready,
  input  logic                   rd_valid,           // the weights' memory: a beat of the burst
  input  logic [16*(1<<LGE)-1:0] rd_data,
  output logic                   rd_ready,
  output logic                   x_rd,               // the activation store: read one segment
  output gemm_pkg::seg_t         x_addr,
  input  logic [16*(1<<LGE)-1:0] x_data,             //   the segment read in the previous cycle
  output logic                   y_wr,               // the result store: write one segment
  output gemm_pkg::seg_t         y_addr,
  output logic [16*(1<<LGE)-1:0] y_data
);
```

Names: a channel's valid and ready are plain signals beside its struct, `<channel>_valid` and `<channel>_ready`;
a store's strobe is named for what it does, `x_rd` and `y_wr`, beside its address struct; the data buses, whose width
depends on `LGE`, are ports of their own. The check compares each port's name, direction and width with
[`task.json`](task.json); a port declared as a plain vector of a struct's width carries the same bits. Every output is
a register. On the job channel and the weights' two channels a transfer happens in a cycle where valid and ready are
both 1, and a sender holds valid and its payload until then.

### The job

`N = 2^job.lgn` with `E <= N <= 32*E` (128 to 4096 at the scored point), `1 <= batch`, `lo <= hi`, and `batch x N/E`
at most $2^{17}$ segments, the stores' size (the scored job fills a store exactly). `round` is half up:
$\operatorname{round}(\sigma M / 2^s) = \lfloor (\sigma M + 2^{s-1}) / 2^s \rfloor$ for $s \ge 1,$ and $\sigma M$ for
$s = 0.$ A job is **in progress** from the cycle after its acceptance to its `job_done`, both included; the
environment offers the next job only after that `job_done`: jobs do not overlap.

### The weights' memory

It is off chip, so it is timed in picoseconds, not in the design's cycles: it does not get faster or slower with the
design's clock (decided 2026-11-30). It is addressed in beats and holds the job's weights in the entry's [declared
layout](#the-memory-layout). Two constants of the task time it: $T_\mathit{LAT}$ = 40,000 ps from a request's
transfer to its first beat, and $T_\mathit{BEAT}$ = 1,875 ps between consecutive beats of a burst (a beat of the
scored width, 2,048 bits: about a bit per picosecond). Bursts are sequential: a request is accepted only when the
previous burst has ended. With the design's clock period $P$ ([Scoring](#scoring)), a request transferred at the clock
edge at time $cP$ has its beat $k$ valid no earlier than the first edge at or after
$cP + T_\mathit{LAT} + k\,T_\mathit{BEAT}$. The port moves at most one beat per cycle. The parameter `LAT` is the
first beat's latency in whole cycles, $\lceil T_\mathit{LAT} / P \rceil$: no beat comes earlier. The image changes in
the cycle after a job is accepted, and nothing of an earlier job stays.

### The memory buffers nothing

Decided 2026-12-01. A beat falls due at its time whether or not `rd_ready` is high, and the design must take it in the
cycle it is offered; any buffering is on the chip, in the design's own area. The check counts, in every cycle of every
run, the beats due and not yet taken, the one on offer included, on the memory's own schedule: the environment's
pauses and a clock slower than $T_\mathit{BEAT}$ never add to the count, and the design's own not-ready does. Above
**2** the run is refused, naming the error ("hold bound: the design left n memory beats due and not taken"). Why 2: a
design that takes every beat as it is offered holds 1, and one whose `rd_ready` is a register raised when its request
is accepted takes the first beat a cycle late and stays one behind. A design that cannot take a burst yet requests it
later: it paces its reads by when it requests them, never by holding `rd_ready` low.

### The activation store

Decided 2026-12-02. While a job is in progress it holds that job's `X`, exactly as given: no layout, no copy in another
form, nothing else. If `x_rd` is 1 in a cycle, `x_data` in the next cycle is segment `x_addr.seg` of vector
`x_addr.vec`. In every other cycle `x_data` is garbage, different every cycle, so the store's output is no place to
keep anything. One read a cycle, any segment of the job (`vec < batch`, `seg < N/E`), in any order, as often as the
design likes; a read outside the job, or with no job in progress, is refused, naming it. The store never refuses,
delays or pauses a read, and nothing can be written to it.

### The result store

Decided 2026-12-02. If `y_wr` is 1 in a cycle, the store takes `y_data` as segment `y_addr.seg` of vector
`y_addr.vec` at the edge that ends it. One write a cycle, any segment of the job, in any order; a segment may be
written any number of times and holds its last write. A write outside the job, or with no job in progress (after the
job's `job_done` in particular), is refused, naming it. The store never refuses, delays or pauses a write, and the
design has no port that reads it.

### Done

`job_done` is 1 for exactly one cycle per job, in the cycle of the job's last write or later (a second `job_done`
comes with no job in progress and is refused). At that edge the check judges the result store: every segment of `Y`
written during the job, and every word the reference's. A segment never written is wrong whatever the store held
before: the check does not model what it held, since nothing can read it.

### Timing and data-independence

The environment may pause the job channel and the weights' memory for any finite time (a paused memory is late, never
early), and drives garbage on data lines whose valid is 0. The two stores are never paused. The design starts from an
arbitrary power-up state.

The requests, every valid, ready and done the design drives, and its reads and writes (`x_rd`, `x_addr`, `y_wr`,
`y_addr`), cycle by cycle, must not depend on the weights or the activations.

### Why the stores are free

In an inference chip the activations come from the previous layer and the results go to the next, held in large
on-chip memories sized for the whole model, not for one layer's engine. The task measures the engine: how it schedules
the weights, how much it keeps on chip, how fast and how small its datapath is. The weights' memory is where the
engine waits, and the partial sums are what it must hold.

### What the stores are not

The stores are the environment's, so their area is not the entry's, and the rules above keep them from becoming free storage
for anything else: the activation store holds the job's activations and nothing else, its read data is defined only in
the cycle after a read, and the result store cannot be read, so a partial sum written there is lost to the design and
every accumulator, buffer and pipeline register is on the chip, in its area. Each store moves one segment a cycle,
what one array of `E` columns consumes and one output stage of `E` rows produces. A design that wants more than one
activation segment a cycle (to form sums of activation blocks, for example) keeps them itself, in its own area.

### Structs, not interfaces

Packed structs are welcome inside a design too. A SystemVerilog `interface` or `modport` is refused by the source
gate, by name, before anything else runs: the score synthesizes every module alone, and the pinned Yosys reads a
module with interface ports alone without an error, making `a.data` an implicit one-bit wire, a silently wrong circuit
(measured 2026-12-02).

## What a design may use

- Any algorithm that gives the exact sums: the classical array, the inner-product form, Strassen at the top
  levels over a systolic array, several arrays, any tile and cell width.
- On-chip memory as flip-flops or as blocks of the open ASAP7 SRAM catalogue
  ([`score/sram_asap7.json`](../../score/sram_asap7.json): 36 blocks, 256 to 1024 words, 16 to 80 bits),
  instantiated by name with the ports `clk, ADDRESS, wd, banksel, read, write, dataout`. A block has one port and
  a one-cycle read; it must not be read and written in the same cycle. Its table area is counted, and its own
  clock-to-output and setup times count in the period ([Scoring](#scoring)): a read takes time inside its cycle.
  Partial sums live here: a weight tile that serves a chunk of `C` vectors needs the partial sums of its `E` output
  rows for those `C` vectors until the row block's last tile, `E x C` accumulator words, in the design's area.
- Run-time `/ % **` are banned, as in every task. Weights in a transformed basis, a reduced activation range and
  rounded block sums are not the task: the sums are exact.
- The design text must be legal at every `LGE` from 2 to 7 and every `LAT` from 1 to 1024: the check runs it at
  small `LGE`, and at the scored parameters `LAT` follows from the clock period, so the range covers every period the
  ASAP7 view allows (no published design reads `LAT`). A `generate` on the parameters is allowed.

### The memory layout

Without a declaration the memory holds the matrix in `E x E` blocks, block after block (row-major over the
blocks), each block row-major, one block row per beat: block $(R, C)$ starts at beat $(R \cdot N/E + C) \cdot E.$

The declaration is `null`, `{"where": F}`, or `{"image": G}`. `null` uses the canonical image above. In
`{"where": F}`, `F(i, j, n, e, r)` is a bijection onto `0 .. N*N - 1`; it changes only where each raw 16-bit
weight is stored. In `{"image": G}`, the image has exactly `N*N` 16-bit words, packed `E` words per beat, and
word `p` is `G(p, n, e, r, W)`. `G` may use integer constants, unary minus, addition, subtraction and multiplication,
and weight references `W[A][B]`; `A` and `B` use the checked index language over `p`, `n`, `e` and `r`. Indices must stay in
range at every checked size. The image need not be injective: exact result correctness remains the design's
obligation, and the checker decodes every result. The image value is reduced modulo $2^{16}$.

The language deliberately has no shifts, masks, packing operators or summation: two independent short fields cannot
be packed into one word, and a whole-row or whole-column sum cannot be named by a single expression.

The old segment form, including stored sums or differences, upper-bit planes, and any image larger than `N*N`
words, is removed. Preprocessing may be arbitrary only within this exact raw-weight storage budget; anything else
must be computed on chip. The checker verifies declaration syntax, index bounds and image size before simulation.

## Setting up

The commands are the task page's [Set up (once)](README.md#set-up-once), on Linux or macOS. gemm needs no Lean: skip
`lake build`, which builds the Lean of the proved tasks (6 to 23 minutes in the measurements, after a 3 GB toolchain
download) and nothing gemm uses. It needs Python 3.12, Verilator 5, a C++ compiler and `make`, the pinned extractor (a
Python program in the Proglib repository, fetched alone by the sparse checkout of the repository's unit workflow,
`.github/workflows/unit.yml`) and, for a scored run, the five ASAP7 liberty files.

Any CPython 3.12 will do (install one first if there is none), and Verilator, the C++ compiler and `make` are
installed by hand: the version line must say Verilator 5. `pip` installs pyslang and the rating build of Yosys (about
26 MB); the self-check's last line is "ok: the rating build ..."; the last line fetches the five pinned ASAP7 files
(46 MB, checked by their hashes). In a fresh clone on Linux all of it took under a minute. Without the ASAP7 files the
cheap check still runs, but a scored run and `score/hier.py` (except `--rules`) stop only after the synthesis, minutes
in. Without the extractor, `check.py` stops at once with a Python traceback (`FileNotFoundError` naming
`.lake/packages/lean-models/extractors/sv/extract.py`). Verilator was checked at 5.052; a Verilator from conda-forge
writes its own compiler's name (such as `x86_64-conda-linux-gnu-c++`) into the model's makefile, so put that
environment's `bin` on `PATH` too.

## Checking an entry

From par to the scored run, set up as [the task page](README.md#set-up-once) says ([what each step
costs](#what-each-step-costs)):

```bash
cp tasks/gemm/reference/par.sv design.sv; cp tasks/gemm/reference/par.json design.json   # start from par
python3.12 score/hier.py tasks/gemm/gemm_pkg.sv design.sv --top gemm_cell               # one module weighed alone
python3.12 score/hier.py tasks/gemm/gemm_pkg.sv design.sv --top gemm --param LGE=2 --param LAT=3 --rules   # the rule
python3.12 check.py tasks/gemm design.sv --unproved --declare design.json --no-score     # the cheap check
python3.12 check.py tasks/gemm design.sv --unproved --declare design.json --json result.json   # the scored run
```

The package comes first on `score/hier.py`'s command line, as the check reads it: the design's ports name its types.

**On Linux, add `--sandbox off` for now.** The default sandbox (bubblewrap) cannot start a virtual environment's
Python on every machine, and the check then stops at stage `extract` ("the extractor refused the design") or `banlist`
("banned run-time operators (or the design does not elaborate)") with a message that ends in
`bwrap: execvp ... python3.12: No such file or directory`. That message is the sandbox failing, not your design.

**What a pass looks like.** The check prints one line per stage and per check point on stderr and a JSON result on
stdout (and into the `--json` file). A pass exits with status 0 and its result says `"stage": "unproved"`,
`"unproved_ok": true` and `"accepted": false`: `accepted` is false for every gemm entry, because the task has no
statement yet and nothing is accepted without a proof. A scored run has no public ASAP7 number until place and route
completes; before then the public status is `ASAP7: not placed and routed yet`. A failure exits with status 1, its stage in `"stage"`
and the reason in `"errors"`. A `--no-score` run measures no period: it runs the scored parameters' jobs at the
declaration's `period_ps`, else at `--period-ps P`, else at a notional $T_\mathit{BEAT}$ = 1,875 ps, and then its
result's `notes` say that those cycle counts are a preview.

### The declaration

`design.json` is the entry's declaration: `{"cycles": "<formula>", "layout": null}`, and optionally `"period_ps": P`
([Scoring](#scoring): a clock slower than the design's own) and `"abc_script": "..."` ([the ABC
script](#the-abc-script): the entry's own, instead of the pinned one). `layout` is the memory's ([the memory
layout](#the-memory-layout); `null`, the default). `cycles` is the number of cycles from one job's `job_done` to the
next job's (decided 2026-12-02; before, from one job's last result to the next's), identical jobs back to back at
nominal timing, as a formula in `n`, `batch`, `e`, `period`, `tlat`, `tbeat` and `lat` (integers, `+ - * // %`, `min`,
`max`, `ceil_div`, at most 4,000 characters; `period`, `tlat`, `tbeat` are $P$, $T_\mathit{LAT}$ and $T_\mathit{BEAT}$
in ps, and `lat` is `ceil_div(tlat, period)`). The formula describes the design at every legal `(n, batch, e)` and
memory timing, not only at the checked jobs: the check also runs jobs drawn at random, and a formula fitted to the
fixed ones fails there (decided 2026-11-30). The two stores have no term in it: a read or a write always takes one
cycle, and neither is ever paused. The layout is the weights' only; the activations and the results have none.

A burst of $L$ beats requested at edge $c$, whose beats the design takes from edge $c + W$ on as soon as each is
valid, ends at edge
$$c + \max\bigl(\max(W, \mathit{lat}) + L - 1,\ \lceil (T_\mathit{LAT} + (L-1)\,T_\mathit{BEAT}) / P \rceil\bigr):$$
the port's bound or the memory's, whichever is later. A formula written for a memory of a beat per cycle needs this
one change for each burst that can be on its critical path; par's [`par.json`](reference/par.json) is an example
(`ceil_div(tlat+(e-1)*tbeat,period)`, a tile's burst of `e` beats).

### The stages

`check.py` runs them in this order: source, declare, then extract and clocked_rules at each check point in turn, then
banlist, fourstate, hier, explore and score. The first that refuses ends the run, and its name is the result's
`"stage"`.

| stage | what it checks | at |
|---|---|---|
| source, extract, banlist, clocked_rules | the clocked tasks' source rules: one clock, synchronous reset, the ports, no banned operator, no SystemVerilog interface or modport; the task's package read before the design, and not declared by it | every check point |
| declare | the [declaration](#the-declaration), after the source gate and before the extractor: refused if it cannot be read, has a key other than `cycles`, `layout`, `period_ps`, `abc_script` and `note`, or declares an [ABC script](#the-abc-script) outside the rule, a `period_ps` that is not an integer from 1 to 1,000,000, a [layout](#the-memory-layout) that `oracle.py`'s `check_layout` refuses, or a cycle formula outside its form; refused too if the declared period (or `--period-ps`) puts `LAT` outside 1 to 1,024, and, in a scored run, if no cycle formula is declared. No tool runs: it takes hundredths of a second (at most 0.02 s on par's and on one with a declared layout, measured 2026-12-02) | once, before the check points |
| fourstate, the banlist's backstop | no value that can be `x`; no banned cell after elaboration | the small check points |
| hier | the [hierarchy rule](#the-hierarchy-rule); every module synthesized once, each in a Yosys of its own, and its netlist checked equivalent to the module before the [ABC script](#the-abc-script) | the scored parameters |
| explore: results | at every `job_done` the result store, replayed from the design's writes, holds every segment of the job written in the job and right; every read and write inside the job in progress; requests inside the image, valid held; from random power-up states under random pauses of the job channel and the weights' memory; one job list has a job per shift 0 to 63 | every check point |
| explore: independence | the same run on data of another kind has the same schedule, cycle for cycle: requests, reads, the writes' places, every valid, ready and done | every check point |
| explore: cycles | the declared formula equals the measured cycles per job, at every memory timing of the point | every check point |
| explore: drawn jobs | three jobs drawn at random (the size, the batch, the memory timing; a rating run draws from a salt the submitter does not know), each run twice with identity weights: every result right, and the declared formula equals the measured cycles | every check point |
| explore: boundary rows | jobs whose every row's exact sum sits on a decision edge of the output stage: `sum*M` on and around every power of two with all lower bits zero or one, the rounding's half-way points, the clamp's edges (decided 2026-12-01: a stage that drops a group of high bits fails only there) | `(2, 3)`, `(3, 2)`, `(4, 5)` and the scored parameters |
| explore: the scored job | the scored job itself, twice back to back at nominal timing, with identity weights: every result right, and its measured cycles equal to the declared formula; the weights' beats its second run reads are recorded (shown beside the score) | the scored parameters |
| explore: netlist | the result runs on the gate netlist of the pinned passes, hierarchy kept as for the score | `LGE = 2, LAT = 3` |

### The check points

The check points are `(LGE, LAT) = (2, 3), (2, 1), (3, 2), (4, 5)`, beats of 4 to 16 entries and layers of 4 to 512
rows, and the scored parameters, `LGE = 7` with `LAT` = $\lceil 40000 / P \rceil$. A small point has no clock period
of its own, so it runs under four notional memory timings: a beat per cycle (`period` 1,000, `tlat` 1,000 `LAT`,
`tbeat` 1,000 ps), a beat per 1.5 cycles, a beat per 2.5 cycles with the first beat 0.3 of a cycle short of `LAT`,
and $T_\mathit{BEAT}$ itself at a clock of 1,652 ps (`period` 1,652, `tlat` 1,652 `LAT` - 100, `tbeat` 1,875 ps: the
beats a little more than a cycle apart, the first 100 ps short of `LAT` whole periods); the result runs take them in
turn and the cycle formula must hold at all four. The point at `LGE = 4` also runs
two jobs of 512 and 256 rows with hundreds of vectors (identity weights), so that a design's text at a size between
the small points and the scored one is simulated too, and the point `(2, 1)` runs two jobs of 4 rows with 4,097
vectors (the first batch a 12-bit vector index cannot hold) and with 65,535, the largest legal batch (decided
2026-12-01). The boundary rows run at layers of 32 E rows and, at the scored parameters, of 1,024 rows, where a
row's sum times `M` reaches the top bits of the output stage's product. At the scored parameters every run has the
memory at the entry's period: the design text as it is scored runs short jobs (`N = 128`, `256` and `4096`, one to
three vectors), the small job `N = 4096` with a batch of 16 twice (its time is shown beside the score, decided
2026-12-02), the drawn jobs, and then the scored job, `N = 4096` with a batch of 4096, twice; every entry sees the
same jobs there. With identity weights the reference's sums are the activations, so that job can be judged; its
cycle count is measured, and the declared formula must give the same number. `--no-score` leaves this run out, and
with it the hierarchy rule (stage `hier`), the netlist run and the score.

### What each step costs

A check uses two CPUs: two modules synthesized at once (`SVGOLF_HIER_JOBS`), the model's C++ compiled two files at
a time, and two simulations at once (`SVGOLF_EXPLORE_JOBS`). The runs of a check point are independent and are
judged in the order of [the stages](#the-stages), so a verdict and its record are those of one run at a time.
Measured on par and fip on 2026-12-03 with two free cores:

| step | time | memory |
|---|---|---|
| one module weighed alone | 1.5 to 3 min | under 0.3 GB |
| the hierarchy rule alone | 2 to 2.5 min | under 0.3 GB |
| the cheap check | par 7 min | about 2.5 GB |
| the scored run | par 40 min, fip 31 | about 4.5 GB |

A scored run is mostly its scored job: 8.8 million cycles at par's and fip's clocks, one simulation of 30 minutes
for par and 19 for fip. A large module's equivalence check takes up to about 4 GB of its own.

**A slow model cannot finish.** A run at the scored parameters may take 5,400 s, so 8.8 million cycles need about
1,700 simulated cycles a second (par's model runs at about 5,000, fip's at 8,000). A model that simulates more
slowly, or a faster clock (more cycles: the memory's time is fixed in picoseconds), makes the scored job longer in
proportion. The check prints the model's speed early, in the cheap check too, with what it makes of the scored job's
time.

**Where the time goes.** After every check point the check prints its build and its runs, with the longest run and
its cycles a second; the result's `timing` holds every stage's seconds and `stages.explore.points[k].timing` every
run's.

## The golfing loop

Change one module of your copy, then:

1. weigh that module alone (`score/hier.py tasks/gemm/gemm_pkg.sv design.sv --top <module> --declare design.json`,
   which takes the declaration's ABC script if it has one): its cells, area and own period, the numbers it has inside
   the whole design when its text is the same there ([Scoring](#scoring): par's cell weighed alone and inside par
   give the same 2,064 cells and 2,046 ps). The board's period is the slowest module's unless the declaration asks
   for a slower clock, so a faster module moves the score only if it was the slowest;
2. run the hierarchy rule alone (`--rules`): the cheap check does not check it, and the scored run checks it only
   after its first synthesis of every module at the scored parameters, each module's netlist checked equivalent to
   the module before the ABC script (since 2026-12-02): par's scored run reached it after 7 minutes, 44 s of the
   earlier stages and 373 s of that synthesis, two modules at a time (measured 2026-12-02);
3. run the cheap check: every result right at every check point, the declared cycles, the same schedule on other data.
   A change of schedule needs a new cycle formula in the declaration, true at every legal job (the check draws jobs
   at random) and at every memory timing; par's is in [`par.json`](reference/par.json);
4. only then the scored run.

## Submitting an entry

Open a pull request with three files: the design, `tasks/gemm/reference/<name>.sv`; its declaration,
`tasks/gemm/reference/<name>.json` (the cycle formula, the layout and, if the design runs its clock slower than its
own period, `period_ps`, and its ABC script if it has one, in the format of [the declaration](#the-declaration)); and a
writeup, `leaderboard/explore/writeups/gemm/<name>.html`, in a record writeup's form: a first line `<h1>title</h1>`,
then what the idea is, why it scores as it does and what did not work (start from
`leaderboard/writeups/TEMPLATE.html`; README.md, "Writeups"). Give your handle, a note of at most 300 characters and
the tools or AI systems that helped in the pull request's text.

You do not need to finish the scored run yourself: the cheap check's output is enough to open the pull request. The
maintainers re-make every score on the rating setup with the pinned tools before an entry is listed, so a number from
your own machine is a preview, not a binding score: a score from anything but the rating build of Yosys says so,
`"rating_build": false` in the result. They add the entry's row to the board,
`leaderboard/explore/gemm.json` (`leaderboard/exploreboard.py add`, from their scored run), and its line to
`tasks/gemm/task.json`. Until that row is there, the writeup is a pending entry: `leaderboard/exploreboard.py verify`
names it and checks its form, and the board and the page do not show it.

## What the check does not show

No entry of this task is proved. The task has no trusted statement yet: entries are checked by simulation against
[`oracle.py`](oracle.py) and shown on an exploration board, apart from the proved records of the other tasks. The
check is a simulation, and a wrong design can pass it:

- At the scored parameters, dense weights run only on short jobs; the scored job runs with identity weights. A
  design that is wrong only for dense weights on a large layer with a large batch passes.
- The stimulus of the result runs is a fixed function of the task, the point and the seed, so a design can be
  fitted to it (the drawn jobs of a rating run are not known in advance, but they run with identity weights).
- Data-independence is checked on two data sets per run, not for every data set.
- The gate netlist is simulated at `LGE = 2` only. At the scored parameters the source text is simulated and the
  netlist is weighed; each module's netlist there is checked equivalent to the module as the ABC script receives it,
  after Yosys's own synthesis passes, which the check trusts.
- The composed period is not a routed one ([what the composed score leaves
  out](#what-the-composed-score-leaves-out)).

A proof closes the first four ([what it will have to show](#what-a-proof-will-have-to-show)); a placed-and-routed
score closes the last.

## Scoring

$$
\text{score} = \text{area} \times \text{cycles} \times P
$$

in mm²·ms per job (lower is better), at the scored job `N = 4096`, `batch = 4096`, `LGE = 7`, with the memory at
$T_\mathit{LAT}$ = 40,000 ps and $T_\mathit{BEAT}$ = 1,875 ps, for the routed ASAP7 binding (each gate of the pinned
netlist one cell of the open ASAP7 library, with its area and delay; no wires). **par**, the plain classical array, is
the board's reference point, and "× par" is a score divided by par's. The score is **composed**
([`score/hier.py`](../../score/hier.py)): every module of a design is weighed alone and the modules are put together,
because a design of this size cannot be flattened:

- **area**: every distinct module is synthesized once by the pinned passes, hierarchy kept, each in a Yosys of its
  own with its child modules as black boxes, and its netlist is checked equivalent to the module before the [ABC
  script](#the-abc-script); the area is the sum of instances times each module's own cells, plus the catalogue blocks
  at their table areas.
- **period** $P$, the **effective period**: the **composed period**, the longest of the modules' own
  register-to-register periods at the scored parameters (each module alone, its child instances cut at their pins; a
  catalogue block's dataout starts at the block's clock-to-output and its inputs end with their setups, from the
  catalogue's own timing files, decided 2026-11-30), or the declaration's `period_ps` when that is longer: a design
  may run its clock slower than its critical path, never faster. $P$ is the period everywhere: the memory's timing
  in cycles follows from it (`LAT` too), the cycle formula is evaluated at it, and the score multiplies by it. The
  record keeps the $P$ it was made with.
- **cycles**: the declared formula at the scored job and $P$, from one `job_done` to the next, which the check
  confirms by running that job with the memory at $P$.

A module's netlist is a function of its own text (the composed score's version 3, since 2026-12-02): each module is
synthesized in a Yosys of its own, its child modules as black boxes (their ports only), so the same module text maps
to the same netlist in any file and in any module order. Before, one Yosys run synthesized every module of a design,
and the order in which it named new logic reached the gate mapper: one cell module mapped at 1,652 ps in one entry's
file, 1,716 ps in another's and 1,879 ps weighed alone (measured 2026-12-01). Every entry on the board is scored
under version 3.

### What is free

Decided 2026-12-02. The two stores and the weights' memory are not in the area. **The weights' port is free too**: the
score charges nothing for the rate it offers (2,048 bits every 1,875 ps) or for the bits a design reads, although a
real chip pays for both, in the area of its memory interface and in energy for every bit. So the board shows, beside
each score and unscored, the weights' traffic of the scored job (the bits its second run read, and so how many passes
it makes over the 268 Mbit of weights) and the time of a small job, `N = 4096` with a batch of 16, by the entry's
formula at its period (run at the scored point too). The small job is memory-bound for every published design: it
ranks by area and by how a design takes its bursts, a different question from the scored job's, which is why it is
shown and not scored.

### Why the memory is timed in picoseconds

Decided 2026-11-30. The score is the time of a job, cycles times period. A memory specified in cycles would speed up
with the design's clock: a design that shortened its period got a faster memory for nothing, although an off-chip
memory does not change with the chip's clock. With the two constants above the memory delivers a beat per 1,875 ps,
faster than par's clock at the pinned script and slower than its clock at its own script and the fastest entries'. A
weight tile serves a chunk of vectors, one a cycle, while the next tile loads: a design waits on the memory when a
tile's load (its burst, about 40,000 + 127 × 1,875 ps, plus what its loader adds) is longer than its chunk. With the
activations in a store a chunk costs only accumulators, and par's and fip's rows already hold 512 vectors of them, in
two of the catalogue's smallest blocks each (256 words of 48 bits), so par and fip serve chunks of 4 E = 512 vectors
and wait on the memory only below a clock of about 620 ps (par) and 545 ps (fip). A design whose period is longer than
$T_\mathit{BEAT}$ cannot use the memory's full rate through a port of one beat per cycle: that is a limit of its own
port.

### The hierarchy rule

The composition is meaningful because of the **hierarchy rule**: in every module below the top, each output is a
register output, a child instance's output or a module input passed through, and each input of a child instance is
driven by a register, a child output, a module input or a constant (the inputs of a catalogue block are exempt).
No combinational path then crosses a module boundary inside logic.

### What the composed score leaves out

Wires, the clock tree, the delay of nets that fan out across module boundaries (their buffers are counted as area),
the clock-to-output time of a register whose path continues in another module (a module's inputs are timed from 0,
`x_data` and `rd_data` among them; a catalogue block's dataout is the exception). The memory's beat is as wide as a
store's segment (`16*E` bits), so a design cannot widen its port to read faster than a beat per cycle; and the memory
has one channel. A placed-and-routed score of hardened blocks is the next stage.

### The ABC script

An entry may declare its own ABC script, `"abc_script"` in its declaration (decided 2026-12-01):

- **What may be declared.** ABC commands separated by `;`, words by spaces, at most 40 commands and 1,000
  characters, from the allowed commands and flags only ([`score/abc_allowed.md`](../../score/abc_allowed.md), with
  why each keeps the function): no file names, aliases, `source` or shell. It starts with `strash` and ends after an
  `&get -n`; the checker appends the fixed tail `&nf; &put`, which maps onto the gates as the pinned script does. The
  check reads it before anything runs and names the word it refuses. One script serves every module of the entry.
- **Absent** (or `null`): the pinned script, Yosys's default, byte for byte as before.
- **Checked.** Every module's scored netlist is checked equivalent to the module before the script, flip-flops and
  child instances cut, by ABC's own equivalence checker and by Yosys's SAT solver; a difference refuses the entry
  and names the module and an output ([`score/hier.py`](../../score/hier.py), `equivalence`).
- **Searching** scripts is allowed, and par's own script came from a search anyone can repeat
  ([`score/abc_search.py`](../../score/abc_search.py); its budget is below). Expect noise: a script that moves the
  critical module's period by a few per cent may move another module the other way, and part of what a search finds
  is the mapper's sensitivity to small changes.

**par's script.** Since entries may declare their own ABC script, par declares one too (decided 2026-12-01: par is
scored at the best script a stated search finds), so that "× par" compares with a plain design mapped as well as the
rules allow. Its script came from this search, which anyone can repeat:

```bash
python3.12 score/abc_search.py tasks/gemm tasks/gemm/reference/par.sv tasks/gemm/reference/par.json \
    --screen gemm_cell,gemm_row,gemm_scale --seed 1 --random 24 --climb 36 --top 4 --out search
```

The budget is 73 evaluations, all from the allowed commands: the pinned script, five fixed profiles and two scripts
found before (one for another entry's cell, and the result of this search's first run, on par before the memory rule,
both 2026-12-01), then 24 random scripts and 36 hill-climbing steps from a fixed seed, each scored with par's cell,
row and output stage synthesized under it and the other modules at the pinned script, then the best four scored with
every module under the script (65 minutes on a shared 64-core machine). The best is `strash; rewrite -z; balance;
refactor; balance; strash; &get -n; &st; &if -g; &st; &dch -f`: par's period falls from 2,102 ps (its row) to 1,052 ps
(its cell), for 5 % more area and 34 % more cycles (at the faster clock a tile's load no longer overlapped the swap,
and its beats came a cycle apart or more), so its score fell by 30 % and every "× par" figure rose (measured under the
streamed interface). par keeps the script under the stores: its cell, row and output stage are the same modules, and
the search was not run again.

## What a proof will have to show

The statement is not written yet. It will say, for every `LGE` and `LAT` in range, from every power-up state, for
every sequence of legal jobs and every legal timing of the environment, with the memory holding the declared
layout of each job's weights and the activation store each job's activations (the memory's timing in picoseconds
decides the cycle count, not correctness: every timing it allows is a legal timing at
`LAT` = $\lceil T_\mathit{LAT} / P \rceil$):

1. at each job's `job_done`, every segment of the result store was written during the job and holds `oracle.py`'s
   value, and every job has one `job_done`;
2. every requested beat lies in the job's image; every read and every write lies inside the job in progress, and no
   write follows its `job_done`;
3. two runs that differ only in weights and activations show the same requests, reads, writes' places, valids,
   readys and `job_done` in every cycle;
4. every output is a register, and no construct creates an `x` from known operands.

An entry moves to a ranked board only with a kernel-checked proof of that statement.

## The files

| file | what |
|---|---|
| [`task.json`](task.json) | kind `explore-stream`, the ports, the check points, the scored job |
| [`gemm_pkg.sv`](gemm_pkg.sv) | the types of the ports (packed structs): the check reads it before every design |
| [`oracle.py`](oracle.py) | the software model: the arithmetic, the memory image, the stimulus, the protocol and result checks |
| [`env/tb.sv`](env/tb.sv) | the environment: the weights' memory, the activation store, the result store |
| [`env/sram_asap7.sv`](env/sram_asap7.sv) | behavioural models of the SRAM catalogue blocks, for simulation |
| [`reference/par.sv`](reference/par.sv), [`par.json`](reference/par.json) | par: the plain classical array, and its declaration |
| `reference/<name>.sv`, `<name>.json` | the other entries (`task.json` lists them), each with its declaration: the maintainers' made by the generators, a player's as submitted |
| [`reference/gen.py`](reference/gen.py) | the generator of the reference designs (`gen_*.py` beside it: the designs that build on par) |

## The first entries

The task's history, by date (each rule is stated in full where it applies above):

- **2026-11-26**: the board opens with the maintainers' plain designs.
- **2026-11-30**: the weights' memory is timed in picoseconds; an entry may declare a memory layout; a cycle formula
  must hold at jobs drawn at random; a catalogue block is timed by its own timing files.
- **2026-12-01**: the memory buffers nothing; an entry may declare its own ABC script, and par declares one; the
  boundary rows; the largest batches at `(2, 1)`.
- **2026-12-02**: the stores and the packed structs, and a SystemVerilog `interface` or `modport` refused; the cycle
  formula counts from one `job_done` to the next; the composed score's version 3; the weights' traffic and the small
  job shown beside the score.

**The stores (decided 2026-12-02).** The activations moved from a stream into a read-only store and the results from a
stream into a write-only store, both the environment's, and the ports were grouped with packed structs ([the
interface](#the-interface)). No entry made before fits the new ports. The two plain references were made again: par
and fip read their activations from the store and write their results to it, their activation buffer and result FIFO
are gone, and a weight tile now serves a chunk of 4 E = 512 vectors, as many as their accumulator blocks already held,
so the weights are read in 8 passes a job instead of 16: par stands at 3.717 mm² × 4,402,330 cycles × 1,052 ps = 17.22
mm²·ms (from 28.17), fip at 2.699 mm² × 4,385,282 cycles × 1,862 ps = 22.04 mm²·ms, 1.280 × par (from 28.35, 1.006 ×
par); the paper model of the change predicted 17.21 and 22.03. The other entries made before 2026-12-02 were withdrawn
from the board on 2026-12-03, and each returns when it is rebuilt for the stores.

The first entry made for the stores, `fip_own_csa3_stores_fix` by clockwork-otter (2026-12-03), is fip with a new row
chain and cell: each cell adds its product into two carry-save vectors, a sum and a carry, passed along the row and
added once at its end, on the interface of ember-stoat's earlier `n1`/`n2` cell, and its product is clockwork-otter's
earlier offset form from `fip_row_csa4_off17`. The rest is fip's, its cycle formula included, with a searched ABC
script: 2.612 mm² × 4,385,586 cycles × 1,481 ps (its cell) = 16.96 mm²·ms, 0.985 × par, the best entry.

**Before the stores.** par is the classical array and fip the inner-product form (the 1968 identity that halves the
multiplications, [`gen_fip.py`](reference/gen_fip.py)). When the memory stopped buffering (2026-12-01, [the
rule](#the-memory-buffers-nothing)), both were corrected: they request a tile only when they can take its beats as they
come.
