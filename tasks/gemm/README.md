# Task `gemm`: an inference layer beside its memories (exploration)

Build an accelerator for one neural-network layer. A job is a layer applied to a batch of activation vectors:

$$
\begin{aligned}
Y[i][b] &= \operatorname{clamp}\bigl(\operatorname{round}(\sigma M / 2^{s}) + \mathit{zp},\ \mathit{lo},\ \mathit{hi}\bigr),\\
\sigma &= \sum_{j=0}^{N-1} W[i][j] \, X[j][b],
\end{aligned}
$$

for $0 \le i < N$ and $0 \le b < \mathit{batch},$ where $\operatorname{round}(v) = \lfloor v + \tfrac{1}{2} \rfloor$
rounds half up and $\operatorname{clamp}(v, \mathit{lo}, \mathit{hi}) = \min(\max(v, \mathit{lo}), \mathit{hi}),$ as
[`oracle.py`](oracle.py)'s `scale` computes them in integers.

The design sits between three memories it does not build (decided 2026-12-02):

| matrix | where | the design may | timed | in the entry's area |
|---|---|---|---|---|
| `W`, signed 16-bit weights | an external memory, off chip | read, in bursts | in picoseconds: 40,000 ps to a burst's first beat, 1,875 ps a beat | no |
| `X`, unsigned 16-bit activations | an activation store | read only: any segment, any order, one a cycle | in cycles: the data one cycle after the read | no |
| `Y`, unsigned 16-bit results | a result store | write only: any segment, any order, one a cycle | in cycles: taken at the cycle's edge | no |

Everything else is the design's and counts in its area: the arrays, the weight registers, the accumulators that hold
partial sums between weight tiles, the output stage, every pipeline register. The design cannot read a result back,
so no partial sum can be kept anywhere but on the chip. The sums are exact for every weight matrix and every batch,
by any algorithm that gives them. The stores are free because in an inference chip the activations come from the
previous layer and the results go to the next, held in large on-chip memories sized for the whole model, not for one
layer's engine: the task measures the engine, how it schedules the weights, how much it keeps on chip, how fast and
how small its datapath is.

**Status: exploration, unproved entries.** The task has no trusted statement yet: entries are checked by simulation,
not proved, and shown on an exploration board apart from the proved records of the other tasks. This page is what a
first entry needs; [the rules](RULES.md) hold the rest.

## The interface

The table groups the ports as the task's package [`gemm_pkg.sv`](gemm_pkg.sv) does; the module header and the
protocol signal by signal are in [the rules](RULES.md#the-interface). A **segment** is `E = 2^LGE` consecutive entries
of one vector, `16 E` bits (2,048 at the scored `LGE = 7`); a beat of the weights' memory is as wide.

| group | direction | what it carries |
|---|---|---|
| clock | in: `clk`, `rst` | one clock, a synchronous reset |
| the job | in: `job_valid`, `job` (`job_t`); out: `job_ready` | $N = 2^{\mathit{lgn}}$, the batch, and the output stage's $M$, $s$, $\mathit{zp}$, $\mathit{lo}$, $\mathit{hi}$ |
| done | out: `job_done` | one cycle per job: its last result is written |
| the weights: a request | out: `rq_valid`, `rq` (`burst_t`); in: `rq_ready` | `len` beats from beat `addr` of the job's weights |
| the weights: a beat | in: `rd_valid`, `rd_data`; out: `rd_ready` | one beat of the burst |
| the activation store | out: `x_rd`, `x_addr` (`seg_t`); in: `x_data` | read segment `seg` of vector `vec` |
| the result store | out: `y_wr`, `y_addr` (`seg_t`), `y_data` | write segment `seg` of vector `vec` |

- **Jobs.** A transfer on a channel happens in a cycle where valid and ready are both 1. The next job is offered
  only after `job_done` (one cycle, at or after the job's last write): jobs do not overlap.
- **The weights.** Beat $k$ of a request transferred at the edge at time $cP$, $P$ the clock period, is valid no
  earlier than the first edge at or after $cP + T_\mathit{LAT} + k\,T_\mathit{BEAT},$ with $T_\mathit{LAT}$ = 40,000
  ps and $T_\mathit{BEAT}$ = 1,875 ps; bursts are sequential, at most a beat a cycle. The memory buffers nothing: the
  design takes each beat in the cycle it is offered (more than 2 due and not taken refuses the run), so it paces its
  reads by when it requests them.
- **The stores.** One read and one write a cycle, any segment of the job, in any order, never paused; `x_data` is the
  segment read in the previous cycle, garbage in every other.
- **Every design.** Every output is a register, the power-up state is arbitrary, the job channel and the weights'
  memory may pause, and the schedule (requests, reads, the writes' places, every valid, ready and done) must not
  depend on the weights or the activations.

## Scoring

$$
\text{score} = \text{area} \times \text{cycles} \times P
$$

The repository retains an internal composed estimate for maintenance, but it is not an ASAP7 result. Public pages show
**ASAP7: not placed and routed yet** until the design has a valid placed-and-routed run. The routed score, when present,
is the reference point for ASAP7; see [scoring](RULES.md#scoring) for the flow and binding rules.

## Start here

### Set up (once)

gemm needs no Lean: skip `lake build`. It needs Python 3.12, Verilator 5, a C++ compiler and `make`; on Linux or
macOS these lines fetch the rest ([what each does](RULES.md#setting-up)):

```bash
git clone https://github.com/thomasnormal/svgolf && cd svgolf
python3.12 -m venv .venv && . .venv/bin/activate
python3.12 -m pip install -r requirements.txt
python3.12 score/yosys_wasm.py --self-check
verilator --version; c++ --version; make --version
# the pinned extractor alone, as the unit workflow fetches it
rev=$(python3.12 -c 'import json; print(next(p["rev"] for p in json.load(open("lake-manifest.json"))["packages"] if p["name"].strip("\u00ab\u00bb") == "lean-models"))')
dep=.lake/packages/lean-models
git init -q "$dep"
git -C "$dep" remote add origin https://github.com/thomasnormal/lean-surfaces
git -C "$dep" sparse-checkout set --no-cone /LeanModels/ /docs/sv-refusals.json /extractors/sv/ /tools/gen_sv_refusals.py
git -C "$dep" fetch -q --depth 1 --filter=blob:none origin "$rev"
git -C "$dep" checkout -q FETCH_HEAD
```

### Checking an entry

Start from par. With two free CPUs the cheap check takes about 7 minutes and the scored run about 40, and the check
says on stderr where the time goes ([what each step costs](RULES.md#what-each-step-costs)); on Linux, add
`--sandbox off` for now ([why](RULES.md#checking-an-entry)).

```bash
# start from par
cp tasks/gemm/reference/par.sv design.sv; cp tasks/gemm/reference/par.json design.json
# the cheap check
python3.12 check.py tasks/gemm design.sv --unproved --declare design.json --no-score
# the scored run
python3.12 check.py tasks/gemm design.sv --unproved --declare design.json --json result.json
```

**What a pass looks like.** A pass exits with status 0 and its JSON result (on stdout, and in the `--json` file) says
`"stage": "unproved"`, `"unproved_ok": true` and `"accepted": false`: no gemm entry is accepted without a proof. A
scored run has no public ASAP7 number until place and route completes.
A failure exits with status 1, its stage in `"stage"` and the reason in `"errors"`.

`design.json` is the entry's **declaration**; the smallest is

```json
{"cycles": "<formula>", "layout": null}
```

`cycles` is the number of cycles from one job's `job_done` to the next job's, identical jobs back to back, as a
formula in `n`, `batch`, `e`, `period`, `tlat`, `tbeat` and `lat`, true at every legal job and memory timing (the
check draws jobs at random); `"layout": null` keeps the memory's [default layout](RULES.md#the-memory-layout).
`layout` may instead be `{"where": F}` for a bijective placement or `{"image": G}` for an exactly `N*N`-word
preprocessed image; the full restrictions are in [the memory layout](RULES.md#the-memory-layout). par's
[`par.json`](reference/par.json) is one; [the declaration](RULES.md#the-declaration) in full adds an optional slower
clock and ABC script.

### Submitting an entry

```bash
# the design and its declaration
cp design.sv tasks/gemm/reference/<name>.sv; cp design.json tasks/gemm/reference/<name>.json
# its writeup, to write
cp leaderboard/writeups/TEMPLATE.html leaderboard/explore/writeups/gemm/<name>.html
```

Open a pull request with these three files: the writeup's first line is `<h1>title</h1>`, then the idea, why it
scores as it does and what did not work; the pull request's text gives your handle, a note of at most 300 characters
and the tools or AI systems that helped. The cheap check's output is enough: the maintainers re-make every score on
the rating setup before an entry is listed ([in full](RULES.md#submitting-an-entry)).

## What the check does not show

No entry of this task is proved. The check simulates a design against [`oracle.py`](oracle.py) (every result, the
declared cycles, the same schedule on other data), and a wrong design can pass it: at the scored parameters dense
weights run only on short jobs, the scored job with identity weights; the stimulus is fixed, so a design can be fitted
to it; data-independence is checked on two data sets per run; the gate netlist is simulated at `LGE = 2` only; and
the composed period is not a routed one. A proof will close the first four, a placed-and-routed score the last
([in full](RULES.md#what-the-check-does-not-show)).

## The rules

[The rules](RULES.md) hold everything else, for lookup:

- [the interface](RULES.md#the-interface) signal by signal, and [what a design may use](RULES.md#what-a-design-may-use);
- [checking an entry](RULES.md#checking-an-entry) step by step, and [the golfing loop](RULES.md#the-golfing-loop);
- [scoring](RULES.md#scoring) in full, with [the ABC script](RULES.md#the-abc-script);
- [what a proof will have to show](RULES.md#what-a-proof-will-have-to-show);
- [the first entries](RULES.md#the-first-entries): the rule changes with their dates.
