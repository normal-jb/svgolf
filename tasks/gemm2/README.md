# Task `gemm2`: an inference layer beside one memory (exploration)

Build an accelerator for one neural-network layer beside an external memory that holds its weights, its activations
and its results. A job is the layer of [`gemm`](../gemm/README.md) on a batch of activation vectors:

$$
\begin{aligned}
Y[i][b] &= \operatorname{clamp}\bigl(\operatorname{round}(\sigma M / 2^{s}) + \mathit{zp},\ \mathit{lo},\ \mathit{hi}\bigr),\\
\sigma &= \sum_{j=0}^{N-1} W[i][j] \, X[j][b],
\end{aligned}
$$

for $0 \le i < N$ and $0 \le b < \mathit{batch},$ with gemm's rounding, clamping and exact sums
([`oracle.py`](oracle.py) imports gemm's arithmetic).

All three matrices live in ONE memory, off the chip, and nothing else does:

| region | holds | the design may | placed by |
|---|---|---|---|
| 0, weights | `W`, signed 16-bit, `N × N` | read | the entry's weight layout (default: gemm's `E × E` blocks) |
| 1, activations | `X`, unsigned 16-bit, `N × batch` | read | the entry's data formula |
| 2, results | `Y`, unsigned 16-bit, `N × batch` | read and write | the same data formula |

The memory moves whole **rows** of $2^{\mathit{LGR}}$ beats (8 KiB at the scored `LGR = 5`) through one port shared by
reads and writes, timed in picoseconds: $T_\mathit{LAT}$ = 40,000 ps from a request to its first beat, $T_\mathit{BEAT}$
= 1,875 ps a beat. It buffers nothing: a read beat is taken, and a write slot filled, as it comes. Any other storage
(a block of activations, a band of weights, partial sums, a staging row) is on the chip and counts in the design's
area. So every design chooses, for every operand, how much to keep on the chip (area) against how often to read it
again (time). [gemm](../gemm/README.md) is an inference-only layer, its weights outside and its activations small;
gemm2 keeps every operand in the memory, as training needs. With as many vectors as rows the task is symmetric: $Y = WX$ and $Y^T = X^T W^T$ are the same problem,
and the rules treat the operands alike.

**Status: exploration, unproved entries.** The task has no trusted statement yet: entries are checked by simulation,
not proved, and shown on gemm2's own exploration board. gemm is unchanged and keeps its own board. This page is what
a first entry needs; [the rules](RULES.md) hold the rest.

## The interface

The ports group as the task's package [`gemm2_pkg.sv`](gemm2_pkg.sv) does (packed structs, as gemm's); the module
header and the protocol signal by signal are in [the rules](RULES.md#the-interface). `E = 2^LGE` entries make a
**beat**, `16 E` bits (2,048 at the scored `LGE = 7`); a **row** is $2^{\mathit{LGR}}$ beats.

| group | direction | what it carries |
|---|---|---|
| clock | in: `clk`, `rst` | one clock, a synchronous reset |
| the job | in: `job_valid`, `job` (`job_t`); out: `job_ready` | $N = 2^{\mathit{lgn}}$, the batch, and the output stage's $M$, $s$, $\mathit{zp}$, $\mathit{lo}$, $\mathit{hi}$ (gemm's) |
| done | out: `job_done` | one cycle per job, after its last write |
| a request | out: `rq_valid`, `rq` (`rq_t`); in: `rq_ready` | read or write, a region, a first row, a count of rows |
| a read beat | in: `rd_valid`, `rd_data`; out: `rd_ready` | one beat of a read burst, rows and beats in order |
| a write beat | out: `wd_valid`, `wd_data`; in: `wd_ready` | one beat of a write burst, rows and beats in order |

- **Jobs.** A transfer happens in a cycle where valid and ready are both 1. The next job is offered only after
  `job_done`: jobs do not overlap. When a job is accepted the regions become its own: its weights and activations,
  and result rows that hold arbitrary values until written.
- **The memory.** One burst at a time. Beat $k$ of a request transferred at the edge at time $cP$, $P$ the clock
  period, a read beat or a write slot, is ready no earlier than the first edge at or after
  $cP + T_\mathit{LAT} + k\,T_\mathit{BEAT}$; at most a beat a cycle. More than 2 beats due and not taken (or slots due
  and not filled) refuses the run: a design paces itself by when it requests.
- **Result rows are ordinary memory.** A design may read them and write them any number of times; only what they hold
  at `job_done` counts.
- **Every design.** Every output is a register, the power-up state is arbitrary, the environment may pause any channel,
  and the schedule (requests, every valid, ready and done) must not depend on the weights, the activations or what an
  unwritten row holds.

## The layouts

The entry places the data itself, by formulas in one small language ([in full](RULES.md#the-layouts)): `data`, a
formula in `i`, `b`, `n`, `batch`, `e`, `r`, gives the word where entry $(i, b)$ of the activations AND of the results
sits; `weights` is null, a bijective `{"where": F}` placement, or an exactly `N*N`-word `{"image": G}` as defined
in the rules. Position formulas must be bijections, which the check verifies at every job size it runs; a layout
only moves or preprocesses the bounded image, so it cannot hide anything. The
default is vector by vector, `b*n + i`.

| layout | `data` |
|---|---|
| vector by vector (the default) | `b*n + i` |
| entry by entry (the transposed matrix) | `i*batch + b` |
| `E × E` blocks, entry blocks outer, a beat = `E` entries of one vector | `(i//e)*e*batch + b*e + i%e` |
| `E × E` blocks, vector blocks outer, a beat = one entry of `E` vectors | `(b//e)*e*n + i*min(e, batch - (b//e)*e) + b%e` |
| par's: chunks of `4E` vectors, in a chunk row block by row block | `(b//(4*e))*4*e*n + (i//e)*e*min(4*e, batch - (b//(4*e))*4*e) + (b%(4*e))*e + i%e` |

## Scoring

$$
\text{score} = \text{area} \times \text{cycles} \times P
$$

The repository retains an internal composed estimate for maintenance, but it is not an ASAP7 result. Public pages show
**ASAP7: not placed and routed yet** until a valid placed-and-routed run exists; the routed result is the only public
ASAP7 score ([in full](RULES.md#scoring)).

## Start here

### Set up (once)

gemm2 needs what gemm needs ([gemm's set-up](../gemm/README.md#set-up-once)): Python 3.12, Verilator 5, a C++ compiler
and `make`, the pinned extractor and the ASAP7 liberty files.

### Checking an entry

Start from par. The cheap check takes about 8 minutes with two CPUs, the scored run about 50 minutes (fip's 35), and
the check says on stderr where the time goes ([what each step costs](RULES.md#what-each-step-costs)).

```bash
# start from par
cp tasks/gemm2/reference/par.sv design.sv; cp tasks/gemm2/reference/par.json design.json
# the cheap check
python3.12 check.py tasks/gemm2 design.sv --unproved --declare design.json --no-score

The symmetric mirror reference is generated and checked with:

```sh
python3 tasks/gemm2/reference/gen_mirror.py --write
python3 tasks/gemm2/reference/gen_mirror.py --check
```
# the scored run
python3.12 check.py tasks/gemm2 design.sv --unproved --declare design.json --json result.json
```

A pass exits with status 0 and says `"stage": "unproved"`, `"unproved_ok": true` and `"accepted": false`; a failure
exits with status 1, its stage in `"stage"` and the reason in `"errors"`.

`design.json` is the entry's **declaration**:

```json
{"cycles": "<formula>", "data": "<formula>", "weights": null}
```

`cycles` is the number of cycles from one job's `job_done` to the next job's, identical jobs back to back, as a
formula in `n`, `batch`, `e`, `r`, `period`, `tlat`, `tbeat` and `lat`, true at every legal job and memory timing (the
check draws jobs at random); `data` and `weights` are the layouts. par's [`par.json`](reference/par.json) is one;
[the declaration](RULES.md#the-declaration) in full adds an optional slower clock and ABC script.

### Submitting an entry

As in gemm ([gemm's rules](../gemm/RULES.md#submitting-an-entry)): the design, its declaration and a writeup in a
pull request; the maintainers re-make every score on the rating setup before an entry is listed.

## What the check does not show

No entry of this task is proved. The check simulates a design against [`oracle.py`](oracle.py) and a wrong design can
pass it: gemm's limits hold here too, the unwritten result rows are random in each run rather than every value, and
the layouts are verified at the checked job sizes, not at every size ([in full](RULES.md#what-the-check-does-not-show)).

## The rules

[The rules](RULES.md) hold everything else, for lookup:

- [the interface](RULES.md#the-interface) signal by signal, [the layouts](RULES.md#the-layouts) and
  [the declaration](RULES.md#the-declaration), with the formula language;
- [what a design may use](RULES.md#what-a-design-may-use) and [checking an entry](RULES.md#checking-an-entry);
- [scoring](RULES.md#scoring) in full;
- [what a proof will have to show](RULES.md#what-a-proof-will-have-to-show);
- [the first entries](RULES.md#the-first-entries).
