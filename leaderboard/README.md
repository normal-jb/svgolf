# svGolf leaderboard

One JSON **record** per accepted submission, its **ranked number** (area x time:
the sky130 A0' area in um^2 times the time, in um2*ns, decided 2026-11-05;
`combined.py`), **boards** that list the records by it, lowest first, with the
Pareto layer of the area and the time beside it (an exploration column, like the
GE area and depth; `pareto` prints the frontier), and a
**verification** that re-derives what a record claims. Everything is `leaderboard.py` (Python 3, standard library
only; it runs `check.py` and `score/score.py` as subprocesses). The short
version, with the rules of the game, is in [../README.md](../README.md),
"Leaderboard".

```
leaderboard/
  leaderboard.py                  the CLI and the library (pure functions + thin commands)
  pr_check.py                     the check of a pull request that adds records ("Handing a record in")
  README.md                       this file
  data/<task>/<record_hash>.json  the record
  data/<task>/<record_hash>.sv    the submitted design, byte for byte
  data/<task>/<record_hash>.lean  the submitted proof, byte for byte
  sizes.py, sizes.json            the designs at other sizes: the generator and checker, the sizes ("Other sizes")
  sizes/<task>.json               ... the measured columns (generated; measured, not ranked)
tests/leaderboard/                unit tests (synthetic check results; no Lean, no Yosys)
```

## Commands

```bash
# record a submission: runs check.py on it and REFUSES unless it is accepted. It writes into
# leaderboard/data/<task>/, the directory a pull request adds; --data-dir DIR is for a private trial
python3.12 leaderboard/leaderboard.py add --task add --player YOUR_HANDLE \
    --assisted-by "TOOL OR MODEL" --sv solution.sv --lean Solution.lean --notes "Sklansky prefix tree"

python3.12 leaderboard/leaderboard.py add ... --from-check RESULT.json   # use a stored check.py result instead
python3.12 leaderboard/leaderboard.py add ... --postsynth light          # a LIGHT record (local; marked), see below
python3.12 leaderboard/leaderboard.py verify [--task T] [--offline | --full]
python3.12 leaderboard/leaderboard.py board  --task T [--format md|json] [--unassisted] [--all-flows]   # by area x time
python3.12 leaderboard/leaderboard.py export --out LEADERBOARD.md        # every task's board
python3.12 leaderboard/leaderboard.py pareto --task T [--format text|json] [--unassisted]   # exploration: the frontier
python3.12 leaderboard/leaderboard.py pareto --task T --axes area_mge,depth   # opt-in: n-D frontier over chosen columns (here GE)
python3.12 leaderboard/leaderboard.py pareto --task T --axes area_um2_sky130_mapped_v1,mapped_delay_sky130_v1   # ... of flow A1' (mapped)
python3.12 leaderboard/leaderboard.py seed-references [--task T [--ref STEM ...]]   # par's design (leaderboard/par.json)
python3.12 leaderboard/leaderboard.py asap7 [--task T] [--rescore | --write]   # maintain the internal ASAP7 measurements
python3.12 leaderboard/leaderboard.py board  --task T --pdk asap7pnr  # the routed course (also pareto, export): below
python3.12 leaderboard/leaderboard.py asap7pnr [--task T]             # the routed course's results, checked offline
python3.12 leaderboard/leaderboard.py asap7pnr --request --task T --design FILE [--seed N] [--write]   # a design's seed: below
python3.12 leaderboard/leaderboard.py submit --task T --record HASH [--dry-run]   # hand a record in: below
python3.12 leaderboard/leaderboard.py sizes [--task T]                # the designs at other sizes, checked offline: below
nice -n 19 python3.12 leaderboard/leaderboard.py sizes --write [--task T] [--jobs 2]   # ... measured (Yosys)
```

`add` takes `--date YYYY-MM-DD` (default: today, UTC; this is the only place
the clock is read), `--require-clean` (refuse if the svgolf revision or the revision of Proglib,
formerly lean-surfaces, is unknown or `+dirty`), `--lean-wrap CMD` (else `$SVGOLF_LEAN_WRAP`,
which `check.py` reads itself), `--data-dir DIR`. Exit status: 0 success, 1
refused or verification failed, 2 usage or infrastructure error (an
infrastructure error of `check.py` is never a verdict and never a record).
As for `check.py`, set `SVGOLF_PYTHON` to choose the `python3.12` that runs
it; the leaderboard itself runs on any Python 3.9+.

**Official records are full.** `add` runs `check.py` with `--ppa require --postsynth full` (its
post-synthesis check on the task's whole vector budget; `check.py`'s own default is
the lighter `light` mode, a deterministic subset for local feedback), `verify --full`
re-runs it the same way, and `seed-references` records in full mode. `--ppa require`
is the sky130 columns of `score/ppa.py` (see "The sky130 PPA columns" below): the pinned liberty
must be present (and readable), else `check.py` answers with an infrastructure error (exit status 2) and a
live `add` writes nothing; a light record (`add --postsynth light`) asks for the columns too. `add --from-check RESULT.json`
records a STORED result and so cannot ask: a result made by `--ppa require` is recorded as it is (with the columns, or
with `{"available": false, "reason"}` for a design the pinned flow could not weigh); a result made by `--ppa auto` that
found no liberty is REFUSED (its `ppa` says `available: false` and the run was not `require`: an official record is never
the record of a missing file); and a result with NO `ppa` key (`--ppa off`, or a checker from before the columns) is
recorded WITHOUT the columns, which `add` says in a NOTE (such a record is "not shown" by `pareto --axes`). A check result
whose `stages.postsynth.mode` is `light` (a `--from-check` file made with the
default) is REFUSED unless `add --postsynth light` asks for a light record; a result
without a `mode` was made by a checker that had only the full check and reads as full.
A light record is a legitimate local record: it is marked (`postsynth.mode:
"light"`), `add` prints a NOTE saying so, `board` and `pareto` show it (`light` after
the record hash, `[light post-synthesis check]` in the text listing, a footnote under
the table, `postsynth` in the JSON rows), and `verify` notes it (`verify --full`
rechecks it in full mode). A light record NEVER RANKS (decided 2026-11-06: a light check is an incomplete
check, and an incomplete check establishes nothing): the boards list it under "Not ranked" with that reason,
whatever its score.

**The board's own data directory** (`leaderboard/data`, the default `--data-dir`) takes only a record whose
kernel check `add` ran itself, in the OS sandbox (decided 2026-11-06, the universal-correctness audit): there
`add` refuses `--from-check` and `--sandbox off`, and a live check whose result says the sandbox was not
active (`--sandbox auto` on a machine without a working mechanism). Both options stay available for a trial in
another `--data-dir`. Whatever the directory, `add` refuses a result `check.py` marks INCOMPLETE (`complete:
false`, the reasons in `incomplete`: `--no-score`, a light post-synthesis check unless `--postsynth light`
asks for a light record, `--no-trusted-build`, a `--time-limit` other than the task's), a result without
`stages.trusted` with exit 0, and a solution stage that did not run under the task's own CPU limit
(`stages.solution.time_limit_s`) or was stopped at a limit (`stopped_by`).

**The rules for a record** (decided 2026-11-25; ../README.md, "The rules for a record"). Before its check runs,
`add` refuses a player's record (any directory; not par's, which `seed-references` records) whose notes or design
comments carry a score number, whose notes are longer than 300 characters (a record submitted from 2026-11-25 on:
`NOTES_SHORT_MAX`, `NOTES_SHORT_FROM`), whose design is built on a file with a licence notice it does not keep, or whose
header comment is another design's word for word over code that is not (`file_rule_problems`, against the task's
reference designs and the records of `leaderboard/data` and of `--data-dir` submitted no later than it). After
writing the record it asks for the rest: `ASK:` names the record or reference design the design or the proof is
near, when nothing the record holds names it (the writeup may), and `NEXT:` names the writeup's file. `submit` and
the pull request's check refuse what is still missing then. The functions are pure and live in `leaderboard.py`
("THE RULES FOR A RECORD"), outside every record hash: none of them judges a design's function or score, and records
already on the board are not judged again.

`add` reads the two files once, hands `check.py` a snapshot of exactly those
bytes, hashes the same bytes into the record and stores them: the files in
`data/` are the files that were checked. It refuses a submission that
`check.py` did not accept (any stage), a result about another task, scored
anywhere but at the task's scoring point, ungated, without a passing
`postsynth` record, with an axiom outside the task's allowed set, over the
task's `scoring.depth_budget`, a duplicate (same player, same two files), and
a run during which the checker's own files changed (their sha256 are read
before and after).

**A clocked task's record** (decided 2026-11-07, the clocked record format). For a task whose `kind` is one of
`CLOCKED_KINDS` (`seq-family`, `tx-family`, `stream-family`, `react-family`), acceptance requires the clocked flow's
result: `stages.score.flow` is `"seq"` (score/svgolf_seq.ys and ge_seq.json), the score is check.py's clocked one
(`area_um2`, `period_ps`, `cycles`, `time_ps`), and `stages.postsynth.points` holds EVERY point of the task (its
task.json `postsynth.points`, plus the scoring point if they do not list it), each once, of the task's kind, in full
mode (light only for `add --postsynth light`), with every seed the task asks for (task.json `postsynth.seeds`, else
check/postsynth.py's default 8, F5: seeds 0 to S-1), each seed with its cycles and its segments or transactions, 0
mismatches, its netlist's sha256 and its latency: the point's own `lat p` from the result's `latency_at` (decided
2026-11-08: check.py has the kernel evaluate the proved latency function at every point; the scoring point's is the
declared n, the score's cycles), or the declared n at every point for a result without `latency_at`;
`stages.postsynth.netlist_sha256` is the scoring point's
netlist, the one the `ppa` block weighed. A combinational task refuses a result of the clocked flow, and a clocked task
one of the combinational flow. With `--from-check`, the result must additionally be about
this very `.sv` (`stages.source.sha256` equals the sha256 of the file); it
cannot be bound to the `.lean` (check.py's result does not carry its hash), so
a competition host runs `add` without `--from-check`, and the board's own data
directory refuses it.

Real output (2026-11-05: ten proved references re-seeded from the same design and proof files after `check.py` and
`check/envelope.py` changed, one `check.py` run per Lean slot acquisition, from 66 s (`add_n_byhand`) to 5 min 18 s
(`fdivp_newton`); then `pareto` and `board` as they order since that day):

```
$ python3.12 leaderboard/leaderboard.py seed-references --task add --ref add_n_byhand
seeded add: reference/add_n_byhand.sv -> leaderboard/data/add/c3c7511d17e94c48df8fb16fb0385673b72bf0cdbe5cb2d803ccd099dfdce3e5.json
$ python3.12 leaderboard/leaderboard.py verify
[ok] _example/452e4ad868fd: svgolf-reference 100.0960 um^2, 280 ps (21.328 GE, depth 1): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
[ok] _example/a6b94132454f: svgolf-reference 100.0960 um^2, 280 ps (21.328 GE, depth 1): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
[ok] add/c3c7511d17e9: svgolf-reference 460.4416 um^2, 2611 ps (112.000 GE, depth 33): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
[ok] aes_sbox/b863f1c282ce: svgolf-reference 892.1056 um^2, 4297 ps (200.986 GE, depth 21): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
[ok] aes_sbox/c671f15e21c3: svgolf-reference 3445.8048 um^2, 2288 ps (786.894 GE, depth 11): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
[ok] clmul/6ce61496f878: svgolf-reference 3429.5392 um^2, 1114 ps (772.267 GE, depth 6): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
[ok] fdivp/9993e24c70ea: svgolf-reference 12356.8512 um^2, 27592 ps (2787.652 GE, depth 189): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
[ok] fdivp/a01cc92d4599: svgolf-reference 33824.9408 um^2, 40031 ps (7892.452 GE, depth 252): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
[ok] fdivp/d3c6b29f88e5: svgolf-reference 9675.5296 um^2, 37984 ps (2166.076 GE, depth 289): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
[ok] mul/4f925aec8e6e: svgolf-reference 8563.2128 um^2, 5992 ps (2025.905 GE, depth 62): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
[ok] mul/8cd856ed5b94: svgolf-reference 8290.4512 um^2, 10907 ps (1962.576 GE, depth 88): rescored: same score; ppa columns reproduced; ppa.mapped columns reproduced
verify (hashes + rescore): 11 records, 0 failed, 0 stale
$ python3.12 leaderboard/leaderboard.py pareto --task mul
mul: Pareto frontier of (sky130 area, time) at N=16 (2 of 2 ranked records), exploration: the board ranks area x time; # is the entry's rank there
  Par, the best proved reference by area x time (the ranked number; lower is better): `mul_tree_h`: 8563.2128 um^2 x 5992 ps = 51310.77 um2*ns (record `4f925aec8e6e`).
  # area x time um2*ns area um^2 time ps  area GE depth  player               record        assisted by
  2           90423.95 8290.4512   10907 1962.576    88  svgolf-reference     8cd856ed5b94  Claude (Anthropic)
  1           51310.77 8563.2128    5992 2025.905    62  svgolf-reference     4f925aec8e6e  Claude (Anthropic)
$ python3.12 leaderboard/leaderboard.py board --task mul
```

Both `mul` records are on the frontier (`mul_n_byhand` has the smaller area, `mul_tree_h` the shorter time); the board
ranks them by area x time (output of 2026-11-05: since 2026-11-12 par is one design per task, `leaderboard/par.json`, so
`mul`'s par is the array `mul_n`, whose record is `mul_n_byhand`'s, the par line reads "Par, the task's par design
(the simplest algorithm, leaderboard/par.json) by area x time ...", and the `mul_tree_h` record has left the board, to
come back as an entry under a handle of its own):

| # | player | assisted by | area x time (um2*ns) | area (um^2) | time (ps) | layer | area (GE) | depth | proof lines | date | record |
|--:|---|---|--:|--:|--:|--:|--:|--:|--:|---|---|
| 1 | svgolf-reference | Claude (Anthropic) | 51310.77 | 8563.2128 | 5992 | 1 | 2025.905 | 62 | 307 | 2026-11-05 | `4f925aec8e6e` |
| 2 | svgolf-reference | Claude (Anthropic) | 90423.95 | 8290.4512 | 10907 | 1 | 1962.576 | 88 | 1385 | 2026-11-05 | `8cd856ed5b94` |

## Handing a record in (decided 2026-11-11)

To hand in a record, `leaderboard.py submit` opens a pull request that adds its three files and its writeup; a check
on the pull request verifies every record and runs the full check on the added ones, and the maintainers then make
the record again on the rating machine, under your handle and with your files and writeup, publish it, and merge or
close the pull request with a link to it. There is no submission server: `add` sends nothing, and the pull request is
the hand-off. The rules a record must meet, and what each check measures, are ../README.md's "The rules for a
record" (writeup, score numbers, credit, licence notices, header comments; decided 2026-11-25).

```bash
python3.12 leaderboard/leaderboard.py submit --task add --record HASH --dry-run   # the steps and the text; changes nothing
python3.12 leaderboard/leaderboard.py submit --task add --record HASH             # opens the pull request
```

`submit` takes a record of the board's own data directory (`leaderboard/data`, where `add` writes without
`--data-dir`), named by its hash or the first 12 characters or more of it, as `add` prints it. It runs `verify
--offline` on it and refuses a failed or stale record and a light one (which never ranks), then the rules for a record
(`record_rule_problems`: its writeup, `leaderboard/writeups/<hash>.html`, is there and is more than the template, and
every score number in it is a measurement the tree holds; no score number in the notes or the design's comments; a
design or proof built on a board record or a reference design names it; a licence notice of that base is kept; the
header comment is not another design's word for word), and refuses a record that breaks one, then builds the record's
board line: its area x time and rank among the players' records, par and whether it is under par, as the site ranks
them (under the rating build's flows that `tests/expected.json` pins), or why it is not ranked. With your git and
the GitHub command-line tool `gh` (and its login) it then makes a commit of exactly the record's three files on the
public repository's `main`, through a temporary git index (your working tree, index and branches are not touched;
git writes only objects and `FETCH_HEAD`), forks the repository if you have no fork, pushes the commit to the branch
`record-<task>-<hash12>` of your fork (a fork under the repository's own name: one you renamed fails at the push,
with git's message), and opens the pull request; the commit holds the record's three files and its writeup. Its
title is the record and its score; its text
has the parts of `.github/pull_request_template.md` (Record: the task, your handle, `assisted_by`, the files; Board
line; Checks: the offline check's line). `--dry-run` prints all of it as a shell script and changes nothing; without
`gh` on PATH, `submit` prints the same steps for doing by hand (fork on github.com, push, open the pull request with
the printed text). The public repository is `site/config.json`'s `repo_url`, or `--repo URL`. Exit status: 0 the
pull request is open or the steps were printed, 1 the record is refused, 2 usage or a step that failed (named, with
git's or gh's message).

**The check on the pull request** is `leaderboard/pr_check.py`; the public repository's `records` workflow runs it
on every pull request that touches `leaderboard/data/`. From the merge commit and its first parent it reads what the
pull request changes and accepts only added records, each with its three files, and added or improved writeups: an
edited or removed record, or any other file, is refused, and the full check is not run (a pull request that changes
the checker would bring the checker it runs). Then it runs `verify --offline` on every record, the rules for a record
on each added one against the board the pull request goes to (the base's records of its task, submitted no later than
it, and the task's reference designs) and on the score numbers of every writeup it adds or changes, and `verify
--full` on the added records alone (`check.py` again, the whole check). The job summary is short first: the verdict
and each added record's board line, "What to fix", then "What was compared", one line per check (the files; the
offline check; the rules; the full check; for each added record whether its scores were compared with its own, and
why not; the tools it ran with: the rating build's Yosys version line, which its launcher prints only after checking
the module's sha256 and the package versions, Verilator, Lean and Python), then what the maintainers do next (the
commands are in ../CONTRIBUTING.md, "For the maintainers") and the two outputs. `--set-aside DIR` is the `unit`
workflow's: on a pull request that only adds records it moves them and their writeups to DIR, so that the tree's
tests run on the board the pull request goes to (a record's derived tables are made by the maintainers when they make
the record), and says so in the summary; on any other pull request it moves nothing.
A record's file must be a plain one (git's mode 100644: not a symbolic link, not an executable), a record under
`svgolf-reference`, par's handle, is refused, and the two refs are resolved to commits first (one
that begins with `-` is refused).
It informs and ranks nothing: it runs the pull request's own files, with no secret and a read-only token. The
workflow installs the rating build of Yosys from `requirements.txt` (the WebAssembly Yosys 0.53, the same program as on
the rating machine: ../README.md, "The build ratings use"), builds Verilator 5.042 from its release archive, and
runs the check with `--sandbox off`: the hosted machine is fresh for each job and holds no secret, Ubuntu 24.04
restricts the user namespaces bubblewrap needs, and Lean has not yet been run inside the Linux sandbox
(../README.md, "Sandbox"). Run by hand (Actions > records > Run workflow), the workflow checks a pull request by
its number, or a branch, tag or commit of the repository against its merge base with `main`, with the same script.
Its Yosys is the rating build, so `verify --full` there compares the score and the columns
too (a record made under another build is stale for the flow, not a failure, and its score is then not compared; the
summary says which records it compared). Run by hand: `python3.12 leaderboard/pr_check.py --base REF [--head REF]
[--summary FILE] [--set-aside DIR]`, in a checkout of the pull request. Exit status: 0 every check passed (and
always with `--set-aside`), 1 a check failed, a rule was broken or the pull request changes more than records, 2 usage
or git.

## The record (schema `svgolf-leaderboard-record/1`)

`record_hash` is the sha256 of the record's **canonical JSON** (sorted keys,
no whitespace, ASCII-only, no NaN) with `record_hash` itself removed. The
record's file name is its hash. Unknown or missing top-level keys are
errors, except the OPTIONAL keys `ppa` and `remade` (below). A different schema is a different `schema` string, never a
silent change; the optional keys are the exception that proves it, additive and
READER-FORWARD ONLY: a record that carries `ppa` (or `postsynth.mode`) is
invalid to a `leaderboard.py` from before that key, and a clocked record (`checker.flow`, `postsynth.points`) to one
from before the clocked format (2026-11-07), which skips it with one stderr line per record
(`not an intact record`), so update every reader before the first such record is shared.
(Floats, `area_ge`, `build_seconds` and, when the record has `ppa`, `ppa.area_um2_sky130`, are hashed as Python's
shortest round-trip text, which another implementation has to reproduce.)

| key | meaning |
|---|---|
| `schema` | `"svgolf-leaderboard-record/1"` |
| `task` | the task name (the directory under `tasks/`) |
| `player` | handle, `[A-Za-z0-9][A-Za-z0-9._-]{0,31}` |
| `assisted_by` | list of strings, free text, may be empty: the tools and AI systems that helped write the design or the proof (see "assisted_by") |
| `submitted_at` | ISO date `YYYY-MM-DD` (or `YYYY-MM-DDTHH:MM:SSZ`); passed in, never read by a pure function |
| `files` | `{sv: {name, sha256}, lean: {name, sha256}}`: base names as submitted, sha256 of the exact bytes (also the content of the stored copies) |
| `canonical_sha256` | sha256 of the source gate's canonical text (`stages.source.canonical_sha256`): what the extractor, the banlist and Yosys all read |
| `score` | the extra GE columns: `area_mge` (integer milli-GE, the exact value), `area_ge` (= `area_mge / 1000`), `depth`, `num_gates`, `gates` (count per gate type), `top`, `scoring_point` (the parameter values, e.g. `{"N": 16}`), `rtlil_sha256` (the canonical RTLIL: equal RTLIL, equal score); for a CLOCKED result also check.py's clocked ranked score `area_um2`, `period_ps`, `cycles`, `time_ps` (= `cycles` x `period_ps`, the time the boards rank) and `ffs`, checked against the `ppa` block (`period_ps` its `delay_ps_sky130`, `area_um2` its `area_um2_sky130`) |
| `checker` | who judged: `svgolf_revision` (git HEAD of the svgolf checkout: for a record made in the development tree, where svGolf is the `svgolf/` directory of Proglib's repository, a commit of that repository, possibly unpublished (on 2026-11-10 none of those the stored records name was), and not a commit of the public svGolf repository; `+dirty` if the trusted base has uncommitted changes: `check.py`, `check/`, `score/`, `SvGolf/`, the lake files, the tasks' `Spec.lean`, `IEEE754.lean` and `task.json`; read before the check ran), `lean_surfaces_revision` (as `check.py` records it, `+dirty` if `LeanModels/Sv` or `extractors/sv` has uncommitted changes; the records in `leaderboard/data` name development commits whose `LeanModels/Sv` and `extractors/sv` equal those of the revision `lakefile.toml` pins, MEASURED 2026-11-10), `lean_toolchain` (the `lean-toolchain` file), `yosys` (version line), `verilator` (version line; of a clocked record, the scoring point's check), `extractor_sha256` (the extractor program: `extract.py` alone for a checkout from before `lower_proc.py`, else the digest of both files, `check/envelope.py` `extractor_sha256`), `canon_script_sha256`, `script_sha256`, `ge_table_sha256` (the pinned flow of the record's kind: `score/svgolf.ys` and `score/ge.json` for a combinational record, `score/svgolf_seq.ys` and `score/ge_seq.json` for a clocked one), `flow` (OPTIONAL, decided 2026-11-07: `"seq"` in a record of a clocked task, the clocked flow; absent in a combinational record, whose flow is `"comb"`, and in every record made before the clocked format), `files` (sha256 of the checker's own files: `check.py`, `check/*`, `score/*`, `lean-toolchain`, `lakefile.toml`), `statement` (OPTIONAL, decided 2026-11-07: the trusted statement the record was checked under, the sha256 of each file of it, read before the check ran: the task's statement module, task.json `statement.module`, and every svgolf/ module it imports transitively, e.g. `tasks/add/Spec.lean` and `SvGolf/Task.lean`, plus `SvGolf/TaskSeq.lean` and `SvGolf/TaskReact.lean` for a clocked kind that rests on them and `tasks/fdivp/IEEE754.lean` for fdivp; `leaderboard.py` `statement_files`; absent in a record made before 2026-11-07). The board, par, `pareto --axes`, the site and `verify` compare it with the task's statement as it is now (`current_statement`): a record checked under another statement, or one that names none, is stale and not ranked, whatever its score |
| `proof` | `axioms` (sorted; from the comparator, walked through kernel values), `build_seconds` (compiling `Solution.lean` only), `lines` (code lines: blank lines and comments, including doc comments and nested block comments, stripped; `import` lines count), `imports`, `tactics` (the watched tactics found in the code: `sv_*` tactics, `omega`, `grind`, `decide`, `induction`, `simp`, `bv_decide`, `native_decide`; lexical, not a claim about the proof term), `uses_comb_view` / `uses_comb_eq` (the proof imports `LeanModels.Sv.CombView*` / `CombEq*`) |
| `ppa` | OPTIONAL (absent in every record made before the sky130 columns, which stay valid; hashed when present; the schema string is unchanged: additive, like `postsynth.mode`). check.py's `ppa` object of the run: `available: true`, `ppa_version`, `area_um2_sky130` (= `area_e4um2_sky130` / 10^4), `area_e4um2_sky130` (integer, 1e-4 um^2), `delay_ps_sky130` (integer ps), `unit_depth` (= `score.depth`, checked), `cells_sky130` (= `score.num_gates`, plus 1 if `constants`: the priced tie cell; checked, and equal to the sum of `cell_hist_sky130`), `cell_hist_sky130`, `constants`, `critical`, `setup`, `liberty_file`, and the hashes `liberty_sha256`, `ppa_pins_sha256`, `ppa_script_sha256`, `netlist_sha256`, and (since 2026-11-01) the optional sub-object `mapped` (flow A1': `{"available": true, ...}` with `ppa_mapped_version`, `area_um2_sky130_mapped_v1` (= `area_e4um2_sky130_mapped_v1` / 10^4), `area_e4um2_sky130_mapped_v1`, `mapped_delay_sky130_v1`, `mapped_cells_sky130_v1` (= the sum of `mapped_cell_hist_sky130_v1`), `mapped_levels_sky130_v1`, `mapped_buffers_sky130_v1`, `mapped_inverters_sky130_v1`, `equivalence`, the hashes and the Yosys/ABC builds; its `rtlil_sha256` must be the record's `score.rtlil_sha256`; or `{"available": false, "reason": "..."}` for a design the mapping could not weigh; an old reader accepts the key, extra keys of `ppa` are allowed); or `{"available": false, "reason": "..."}` for a design the pinned flow could not weigh (recorded only from a `--ppa require` run: under `auto` a missing liberty would look the same). THE RANKED SCORE: the boards rank `area_e4um2_sky130` and the time (`delay_ps_sky130`; a clocked record's `score.time_ps`); a record without the key, or with an unavailable one, is not ranked |
| `postsynth` | the post-synthesis check that passed. A combinational record: `point`, `vectors` (those the run used), `mismatches` (0), `salted` (whether `$SVGOLF_POSTSYNTH_SALT` was set), `seed`, `mode` (`"full"` or `"light"`; absent in records made before the modes existed, which read as full) and `full_vectors` (what the full mode would have used; equal to `vectors` for a full record; absent in those same records). Additive: the schema is unchanged. A CLOCKED record (`checker.flow` `"seq"`, decided 2026-11-07) has exactly `mode` (`"light"` when one point ran light, else `"full"`), `mismatches` (0), `netlist_sha256` (the scored netlist: the scoring point's, and `ppa.netlist_sha256`) and `points`, one per point of the task in check.py's order, each exactly `point` (check.py's name, `N=8`, `default` for a parameterless top), `params` (`{"N": 8}`), `mode`, `mismatches` (0), `netlist_sha256` (that point's netlist), `latency` (the latency that point was checked at, `null` when the kind declares none: since 2026-11-08 (the rule `check.py` calls F8), each point's own `lat p`, the kernel's value of the proved latency function there; the scoring point's is the declared n, and `score.cycles` is it, or 1; the points declare one all or none) and `seeds`, the seeds 0 to n-1 in order, each with `seed`, `cycles` (stimulus entries), `segments` (react-family) or `transactions` (tx-family, stream-family) as a count (a seq-family seed counts only its cycles), and, where the check recorded them, `reset_cycles`, `salted`, `seed_sha256` and (F5, decided 2026-11-07: everything random in a seed's run derives from `$SVGOLF_POSTSYNTH_SALT` and is recorded) the power-ups' draws `netlist_randseed` (Verilator's `randSeed`, 1 to 2^31 - 1) and `lssv_start` (`zeros` or ls-sv's `seed:<k>`); the run's timings are not kept. `validate_record` holds the points to the record's own score and `ppa` block; acceptance holds them to the task. A netlist bit tied to an unknown value that nothing reads (accepted since 2026-11-11) is listed in `check.py`'s result (`netlist_unread_unknown`) and on its stderr, not in the record |
| `notes` | free text (at most 2000 characters; for a record submitted from 2026-11-25 on, `add`, `submit` and the pull request's check refuse more than 300: the notes say in one line what the design is, and the story goes in the writeup) |
| `remade` | OPTIONAL (decided 2026-11-16; present only in a record `remake` made, "Re-making a record" below; additive and reader-forward like `ppa`): exactly `date` (the re-make's ISO date), `from_record` (the hash of the record this one replaces; the repository's history keeps its three files), `proof` (`"original"`: the stored proof is the player's, `files.lean.sha256` = `original_lean_sha256`; `"maintainer port"`: the maintainers' port of the player's proof to the current checker, which differs from it), `original_lean_sha256` (the sha256 of the player's proof as first recorded, carried along a chain of re-makes), `scores` (`"carried"`: `canonical_sha256`, `score`, `postsynth` and `ppa` are the replaced record's, unchanged; `"measured"`, since 2026-11-24, `remake --measure`: they are the re-make's own full check's, under a changed scoring flow) and `reason` (free text, at most 2000 characters: the change that made the re-make necessary). `validate_record` checks the shape and that `proof` agrees with the hashes |
| `record_hash` | as above |

A real record is `data/_example/*.json` (every key above except the optional `ppa`, which that file predates, and nothing else).

## The sky130 PPA columns: the ranked score

The ranked number is flow A0''s area x time (A0' decided 2026-11-03, the product 2026-11-05): a record made since the wiring
carries the columns `score/ppa.py` computes on the scored netlist (flow A0': area in um^2, delay in ps; units and what
is NOT claimed in [../score/PPA.md](../score/PPA.md) and the README's "Scoring"), `combined.py` multiplies them,
`board` and `export` rank the records by the product, and `pareto` lists the Pareto frontier of the two factors
(`RANKED_AXES`: `area_um2_sky130`, `time_ps`), an exploration view, with the GE area and depth as extra columns; since 2026-11-01 the record also
carries the sub-object `ppa.mapped` (flow A1': the same design's canonical RTLIL mapped by a real `abc -liberty` run,
weighed by the same STA), an unranked research column. A record is ranked only when its columns are comparable with the
ones weighed now (`unranked_reason`: the task's scoring point, the current flow, the current `ppa_version`, liberty and
pins file, and the task's input drive); a record without them is not ranked until it is backfilled (checked again under
`--ppa require`). "Reproduce a score" in [../score/PPA.md](../score/PPA.md) re-derives every ranked number bit for bit.
Since 2026-11-04 (`ppa_version` `sky130_a0_v2`) A0' is weighed on the netlist REPAIRED by buffering only (balanced buffer trees
on every net over its driver's limits, replicated tie cells, nothing resized; the record's `ppa.repair` counts them, and
`cells_sky130` = `cells_before` + `buffers` + `tie_cells`), and `check.py` rejects a design the repair cannot make
electrically legal, so such a design never reaches a record (score/PPA.md, "The repair and the legality check"); since
`sky130_a0_v3` every primary input is driven by the task's input drive (default `sky130_fd_sc_hd__buf_8`), which the
record's `ppa.setup.input_drive` names and the record hash covers (score/PPA.md, "The input drive"; "Reproduce a score"
re-derives a record's numbers bit for bit). `pareto` has an opt-in view over any of the columns:

```bash
python3.12 leaderboard/leaderboard.py pareto --task add --axes area_um2_sky130,time_ps     # pareto's default frontier
python3.12 leaderboard/leaderboard.py pareto --task add --axes area_mge,depth              # the GE frontier, an extra view
python3.12 leaderboard/leaderboard.py pareto --task add --axes area_um2_sky130_mapped_v1,mapped_delay_sky130_v1
python3.12 leaderboard/leaderboard.py pareto --task aes_sbox --axes area_um2_sky130,delay_ps_sky130,depth --format json
```

The axes are `area_mge`, `depth` (the GE columns), `area_um2_sky130`, `time_ps` (the board's: the delay, or a clocked
record's cycles x period), `delay_ps_sky130`, `unit_depth`, `cells_sky130` (flow A0'), and `area_um2_sky130_mapped_v1`, `mapped_delay_sky130_v1`, `mapped_cells_sky130_v1`,
`mapped_levels_sky130_v1` (flow A1', mapped cell levels; axes of both flows may be mixed, each is read from its own flow); all "lower is better", all compared as exact integers (areas in 1e-4 um^2). In the JSON view each
row's `values` are keyed by the RECORD FIELD the number was read from, so the unit is in the name
(`"values": {"area_e4um2_sky130": 4604416, "delay_ps_sky130": 2611}` for the axes `area_um2_sky130,delay_ps_sky130`:
the area is the integer in 1e-4 um^2, 460.4416 um^2), and `axis_fields` maps each axis to its field; the text view prints um^2. The
frontier is the n-dimensional one, by the same rule as the default (no other record is at least as good on every
axis and strictly better on one; ties are kept) and in the same deterministic order. A record is listed under
"not shown" with the reason when it lacks a column (made before them, or its design could not be weighed), was
checked under another flow or scored at another point (as for the board; `--all-flows` shows them), or its columns
were computed under another `ppa_version`, liberty or pins file than the current `score/ppa_pins.json`, or (A0' axes) under another
input drive than the task's now (`ppa.setup.input_drive` against `task.json` `input_drive`, else the pins' default: a task
field, outside the pins file, so a task that changes it never has its old and new records ranked together) (for the mapped axes:
another `ppa_mapped_version`, liberty, `score/ppa_mapped_pins.json` or `score/ppa_mapped.ys`; the Yosys and ABC builds are part
of the flow check; a record whose design the mapping could not weigh, or that was made before 2026-11-01, has no mapped columns). The output
carries no noise band: the pinned flow is deterministic (the same design text gives the same integers on every run,
README "Scoring"), so the board compares the exact integers and a difference of any size is a difference between the
scored netlists. Without `--axes`, `pareto` prints the frontier of the ranked number's two factors, each row with its
board rank (`#`) and its area x time.

## Internal ASAP7 measurements (not a public course)

The site's public library selector shows sky130 (the default) and ASAP7 placed and routed. The cells-only ASAP7
measurements described here remain stored maintenance data used to bind routed runs; they are not a public board:
area x time (`exact` in 1e-5 um^2 x ps, `combined.py`'s `AREA_SCALE`), ties, par and the Pareto layers by the same rules,
a row carrying `area_e5um2` (um^2 to five decimals) where a sky130 row carries `area_e4um2`, the board `pdk: "asap7"`
and `ranked_axes` `["area_um2_asap7", "time_ps"]`. A record is ranked there under the same conditions up to the flow
(scoring point, statement, full post-synthesis check, the flow of its task's kind), then on its ASAP7 entry instead of
its sky130 columns (`asap7_mismatch`). The site's build ranks both views with these functions.

**Where the columns live: `leaderboard/asap7/<task>.json`, not the records.** The ASAP7 columns are a pure function of
the scored netlist each record already pins (`ppa.netlist_sha256`), of `score/ppa.py` and of the pinned ASAP7 files. Put
into the records they would change every record's hash, that is its identity and its page's address, and need every
record checked again, a player's included, for no new fact about the submission; and the next ASAP7 pins version would
do it again. So they are derived data beside the records (schema `svgolf-asap7/1`; `leaderboard.py`, "the ASAP7 view"),
like `score/measured/`: one entry per design FILE that the task's pages show at the scoring point (every record of the
task, players' and the reference player's, every proved reference of task.json and every baseline of
tests/expected.json with a score there), keyed by its sha256 and naming who shows it (`of`: `record:<hash>`,
`reference:<stem>`, `baseline:<stem>`). Each entry is BOUND to the sky130 side: its canonical text, canonical RTLIL,
GE columns, cycles and scored netlist are its record's (`asap7_binding_problems`), and a reference's or a baseline's GE
columns and cycles are tests/expected.json's; an entry that is not is never ranked and fails `verify`. The file names
the ASAP7 identity it was weighed under (`identity`: `ppa_version`, the pins' sha256, the liberty set's identity and the
input drive; `asap7_identity()`) and the flow (`flow`, `current_flow`): under another one the whole file is not
comparable, and the ASAP7 view shows no numbers for the task until it is measured again. A new record's entry is
measured and bound by `add` itself (decided 2026-11-25, every record on both libraries: `bind_asap7`, after fetching the
five pinned files; the table gains that one entry when it is comparable with a weighing now, else the whole task is
measured as `asap7 --write` measures it; a `--data-dir` trial's is measured and shown, never written into the board's
table; `--no-asap7` leaves it out), `submit` measures it where it is missing, and the pull request's check measures
every added record's again (`pr_check.py` step 5, nothing written). A re-seeded record, or a new version of the pins,
needs `asap7 --write`: until then the ASAP7 view lists it as not ranked, and the site's build warns, fatally under
`--strict`, about every design the view would show without a bound entry (`asap7`'s own check, `site/build.py`
`asap7_gaps`), so a published site never has a partial ASAP7 view.

| command | what | cost |
|---|---|---|
| `asap7 --write [--task T]` | `score/ppa.py --pdk asap7 --no-mapped` (`--seq` on a clocked task) on every design of the task(s), each checked against its sources before anything is written; writes the file(s), deterministic (sorted keys and entries, no clock) | about 2.5 minutes for every task (45 designs; fdivp 72 s, matmul 39 s, measured 2026-11-11); Yosys and the five ASAP7 files (`ppa.py --pdk asap7 --fetch-liberty`) |
| `asap7 [--task T]` | the files against the repository, offline: the shape and the arithmetic, every design of the task present and no other, each entry bound to its sources, the identity and the flow current (else a note: not comparable) | milliseconds; no tools |
| `asap7 --rescore [--task T]` | the offline check, then every entry weighed again: every column must reproduce, bit for bit | as `--write` |
| `verify` | per record, its entry: bound to it (else FAIL), or a note when there is none (the view lacks the record; the record is no less valid) or the file is of another version or flow; plain `verify` and `--full` also weigh the record again on ASAP7 and require its entry's columns exactly (a note when the ASAP7 files are not on the verifying machine) | +0.8 to 17 s per record, 61 s for the largest fdivp record (median 1.6 s, measured 2026-11-11) |

A record made with `add --no-asap7` (or while the liberty could not be fetched) has no maintenance entry until
`asap7 --write` measures it; this does not affect its public sky130 rank, and its public ASAP7 status remains
“ASAP7: not placed and routed yet” until a routed result exists.

## The routed course (decided 2026-11-11 and 2026-11-12)

The site's second course, "ASAP7 · placed and routed" (`?pdk=asap7pnr`), ranks each design's ASAP7 netlist (the ASAP7
view's repaired netlist, above) placed and routed by OpenROAD-flow-scripts from one pinned image: area = the routed
netlist's cells, time = the clock period minus the worst setup slack with the wires extracted (cycles x that on a
clocked task), one run per design at the seed its request names (seed 1 for every design measured so far). `board`,
`pareto` and `export` take `--pdk asap7pnr`: the same rules (area x time in 1e-5 um^2 x ps, ties, par, Pareto layers),
the board `pdk: "asap7pnr"`, `ranked_axes` `["area_um2_asap7pnr", "time_ps"]` and `pnr_identity` (the pins). Par is the
par design's routed score (leaderboard/par.json), none while that design is not routed. README.md, "How the routed
course is scored", is the rule; score/PPA.md, "ASAP7 placed and routed", the flow and its measurements.

**Where the results live: `leaderboard/asap7pnr/<task>.json`, not the records** (schema `svgolf-asap7pnr/3`), for the
reason the ASAP7 columns are not in them, and because a run is made after the record, on a course host. One entry per
design file: the placed and scored netlists' sha256, the request (`source`, `seed`, `settings`), every run (the scoring
run at the request's seed; on the 2026-11-11 records two more seeds, `spread`, never ranked; re-runs, `verification`)
with ORFS's raw texts, the sha256 of the files it wrote and the config.mk and SDC it ran, its reference-against-routed
check (`lec_reference`, below), the scores (`v_owner`, THE
score: the request's run; `v_median`, an unranked extra) and the layout picture (`site/layouts/<task>/<sv16>.webp` and a
640 px `.thumb.webp`, their sha256, sizes and caption); or, for a design file that shares another design's run,
`shares` (below). The file names the ASAP7 view it was routed from
(`asap7_view`: identity and ppa.py hash) and its course (`course`: the pinned part must equal `score/pnr/pins.json`).

**One run per netlist** (decided 2026-11-27). The course measures a netlist: design files whose ASAP7 netlists are one
file (the same `netlist_sha256` and cycles) are one physical object and have ONE routed result, the run of the
netlist's first stored request (the earliest, by the repository's history). A later design file with that netlist is
bound to that run and shows its numbers and its picture; its entry keeps its own stored request, unchanged, and is
marked as not run: `shares` (the sv_sha256 of the design whose entry holds the run), status `shared`, no run, no
scores, no picture. This changes no seed and chooses none: nobody chooses among runs, the first request decides.
`asap7pnr --request` for a design whose netlist already has a request replays that request (the same seed and source)
and stores the new entry as sharing it, instead of drawing a seed; `asap7pnr --share` marks an entry stored before the
rule as sharing. It was applied on 2026-11-27 to clockwork-otter's arbiter record 767c523bfebf, whose netlist is par
rr_mask's (routed at seed 1 since 2026-11-11), and to its matmul cube record 4f458ed4f2cb, whose netlist is its cube
record a06f2ff0e1f5's (requested five hours earlier, on 2026-11-23); the two runs made at their own seeds are not
ranked and are not in the tree. `asap7pnr_file_problems` refuses a `shares` that names no entry of the same netlist
that holds the run, and two entries that hold requests or runs of one netlist at different seeds or with different
runs (the form before the rule, one request and its run recorded in each entry, is read: `_example`'s band and
band_tactics).

**An entry is shown only when bound** (`asap7pnr_status`): its design file is the design's, its placed and scored
netlists and cycles are its ASAP7 view entry's (and that entry is the record's, `asap7_binding_problems`), the file's
scoring point is the task's, its view and pins are the current ones, its settings are none, and its scoring run passed
(exit 0, DRC 0, the flow's equivalence check IDENTICAL, and the reference-against-routed check IDENTICAL against the
entry's netlist); a design that shares a run has that run's status, after its own binding. Otherwise the design is
`pending` (no run yet: "not routed yet:
place and route pending"), `failed`, `stale` or `unbound`, with the reason, and carries no routed number anywhere (the
board rows take theirs from `asap7pnr_columns`, which applies the same rule with the task): never a stale one, never a
cells-only one in its place. The site's build notes a pending design (the page says so) and warns, fatally under
`--strict`, about a failed, stale or unbound one (`asap7pnr_gaps`).

**Two equivalence checks per run** (the second decided 2026-11-13). The flow's own check compares the routed netlist
with the netlist the run was given, so it only shows that place and route preserved the run's input. Every run
therefore has a second step: the same tool in the same image compares the routed netlist with the design's netlist
file, the one the entry binds by sha256 (`score/pnr/lec.py`, run by `run_job.py run` after the flow). A run counts only
when both say IDENTICAL. A valid run records the second check as `lec_reference` (its verdict and the sha256 of its
log, its configuration, the reference netlist, which must be the entry's `netlist_sha256`, and the routed netlist);
`asap7pnr_file_problems` refuses a valid run without it, and `asap7pnr_status` shows a design whose scoring run lacks an
IDENTICAL one as failed, with the reason. A table of schema 2, made before the rule, is refused as stale as a whole.
Every committed run was checked on 2026-11-13 from the runs stored on the course host (97 runs, 97 IDENTICAL; no number
changed) and its record added with `score/pnr/collect.py add-lec`.

| command | what | cost |
|---|---|---|
| `asap7pnr [--task T]` | the files against the repository, offline: the shape and every number the file determines (the delay from ORFS's raw texts, half-even; the area within ORFS's printed precision; time, exact, the scores from the runs; the picture of the scoring run), the binding of every design the task's pages show (pending ones listed: the work list of the next run), every picture's sha256, size and pixel size | milliseconds; no tools |
| `asap7pnr --request --task T --design FILE [--seed N] [--write]` | the request of a design file the task shows that is not routed yet (the seed rule, decided 2026-11-11): source `record` with the seed `--seed` names, else source `drawn` with a seed drawn from the operating system's random source (1..2^31-1); printed, and with `--write` stored as the design's pending entry (no run; every other entry byte for byte as it was), from which the course host's run takes its seed and the collector its request. A stored request is printed and never changed: asked again it is replayed, and another seed is refused, for a pending design as for a routed one. A design whose netlist already has a request gets that request, replayed, and an entry that shares its run (one run per netlist, above); another seed is refused. Records and `add` are unchanged: the request lives in this file, outside every record hash | milliseconds; no tools |
| `asap7pnr --share --task T --design FILE [--write]` | one run per netlist (decided 2026-11-27): the pending entry of a design file, stored before the rule with a seed of its own, marked as sharing the run of its netlist's first request (the other entry of that netlist, which must be the only one, and whose request is not dated later); its request is kept and makes no run | milliseconds; no tools |
| `asap7pnr --rebind [--task T] [--write]` | after a change of the rating build (decided 2026-11-24): every routed entry whose placed ASAP7 netlist, cycles and ASAP7 columns are still the (re-weighed) ASAP7 view's names the view's new scored netlist (`scored_netlist_sha256`, the file Yosys wrote, whose first line names the build), and the table the view's identity; an entry whose ASAP7 netlist changed is no run of the design any more and becomes pending again, with its stored request (the seed never changes) and the view's new netlist, until the course host routes it again (listed; its old run stays in the history) | milliseconds; no tools |
| `asap7pnr --import DIR [--task T] --write` | a course host's collected site data (`DIR/sitedata/<task>.json`, pictures under `DIR/images/`) into the tree: only the design files the task shows now, `of` as the ASAP7 view names it, the pictures moved under `site/layouts/<task>/` and checked against their sha256; refused on any problem | seconds |

The run itself (place and route, the picture, the collection) happens on an x86-64 Linux host with the pinned image,
with the tools of `score/pnr/` ([../score/pnr/README.md](../score/pnr/README.md): `job.py`, `run_job.py`, `encode.py`,
`collect.py`, then `check_sitedata.py` before the import): a design added since the last run is pending until the next
one, which the round that added it makes (CONTRIBUTING.md, section 11: a round is not finished until its designs are
routed, or named as queued with their date). **A pending entry says since when it waits** (decided 2026-11-27):
`queued`, the UTC date its request was stored (`--request --write`) or `--rebind --write` made it pending again, on a
pending entry only (`asap7pnr_file_problems`); `asap7pnr` notes it ("queued since DATE"), and the site says "queued for
place and route since DATE" where the routed number would be. An entry made before the key reads as queued without a
date; a routed entry has none, since the import replaces the pending one. `asap7pnr` and `verify` print a WARNING for
every design queued more than two days (PNR_QUEUE_WARN_DAYS), a warning and not a failure; the three steps of
score/pnr/campaign/ route whatever waits (score/pnr/README.md, "A round's runs, in one sequence").

## Other sizes (2026-11-13; measured, not ranked)

The board ranks each task at ONE size, task.json's `scoring.params`. To see which designs scale better ("we should
still synthesize for more N (or other parametrics) and make it possible to choose in the graph", 2026-11-13), every
record's design file is also synthesized at the other sizes of `leaderboard/sizes.json`: `leaderboard/sizes/<task>.json`
(schema `svgolf-sizes/1`), written by `leaderboard.py sizes --write` (`sizes.py`). **These numbers rank nothing**: the
board, par, "under par" and every record keep the scoring size alone, and a size other than the scoring one is shown as
measured, never as a score. Every size lies inside the task's parameter range (checked), where each record's proof
holds: a size is the same proved design at other parameters.

**What is measured.** One entry per design FILE that the task's pages show as a record (players' records and par's,
at the task's scoring point; keyed by its sha256, naming its records and whether it is par's design), and per size the
sky130 columns of the scoring flow itself, `score/ppa.py SV --task tasks/<t> --param ... --no-mapped` (`--seq` on a
clocked task): the A0' area (`area_e4um2`, `area_um2`), the delay (on a clocked task the register-to-register period),
the cycles (a clocked design's own proved latency function, `def lat` in its proof, read as score/points.py reads it,
the library's `clog2` included; a latency that reading does not evaluate fails the task, never a guess; 1
on the reactive kind), the time (the delay, or cycles x period), the product (`area_x_time`, 1e-4 um^2 x ps, as
`combined.py`), the GE columns, cells, buffers, the scored, repaired and RTLIL hashes and the run's seconds; and the
ASAP7 view's cells-only columns on the same scored netlist (`ppa.py --netlist-in --pdk asap7`, no second synthesis). The
routed course has no data at other sizes and nothing is estimated for it. The references and baselines that are no
record are measured at other points by `score/points.py` (score/PPA.md, "Measured at several points").

**The control.** At the scoring size every column must equal what the record itself stores (its `ppa` and `score`
blocks: area, delay or period, cycles, time, the product, cells, buffers, unit depth, GE, the three hashes) and, when the
task's ASAP7 table is current, that table's entry: `--write` keeps nothing of a design whose scoring size differs, and
the check fails on it. That equality is the evidence that the sizes come from the scoring flow.

**Limits.** Each run has `limits.timeout_s` (900) seconds and `limits.memory_gb` (6) GiB for its whole process tree
(a watchdog in `sizes.py`, since macOS enforces no memory ulimit; Yosys runs in a session of its own, so the tree is
followed by parent PID). A run that reaches a limit is `"not measured"` with `"why": "limit"` and is not retried under
the same pins; a size the flow refuses is `"why": "flow"` with the flow's reason. The pins of a file are the flow of the
task's kind (`current_flow`), the sky130 identity with the task's input drive, the ASAP7 identity and the limits: under
other pins the file is stale (a note) and `--write` measures it again; with the same pins it resumes, measuring only
what is missing.

| command | what | cost |
|---|---|---|
| `sizes --write [--task T] [--jobs 2]` | every missing (design, size) of the task(s), at most two runs at a time, the scoring sizes first (the control), the file rewritten after each run; `--size KEY`, `--design PREFIX` narrow it, `--timings OUT.jsonl` logs each run's wall time and peak memory | every task from nothing: 168 runs, 38 minutes of run time in all, at most two at a time (2026-11-13, nice 19, the rating build); most runs take under 5 s, matmul at N = 16 74 to 175 s, the two limits 79 s (memory) and 900 s (time); a file already complete under the same pins: seconds, nothing run |
| `sizes [--task T]` | the files against the repository, offline: the shape and the deterministic form, the sizes and series of sizes.json, every record's design file present and no other, every size measured or not measured with a reason, the arithmetic (time, product, cycles against the latency function), the control at the scoring size; stale pins are a note | under a second; no tools |

**The data of 2026-11-13**: 8 tasks (aes_sbox has no size parameter and is left out), 45 design files (the 45 records of
those tasks: 32, then the 13 matmul architecture records, measured the same day), 246 (design, size) points: 243
measured, 3 not measured, all at a limit (the Newton divider at binary32, 900 s; the fully parallel matrix multiplier
and the multiplier cube at N = 16, 6 GiB). The scoring size equals every record's own columns for all 45 designs, and
the ASAP7 view's entry for all 45. The 13 matmul records took 78 runs and 60 minutes of run time, at most two at a time
(N = 16: 18 to 368 s, up to 4.3 GB; the cube passed 6 GiB after 71 s). Where a record's design file is also a reference
or baseline of `score/measured/` (score/points.py), the 84 shared (file, point) pairs agree on every column. A new
record has no sizes until `sizes --write --task T` runs; until then `sizes` fails for that task, as `asap7` does.

**On the site.** A task page's "Compare the designs" and a record's "Area against time" offer these sizes under **Size**
(sky130 only: on the routed course the selector holds the scoring size, disabled), each design drawn at the size chosen
and one not measured there counted under the chart; the explorer's X axis "Size" draws each design's number against the
size, one line per design, named by the submission's short title (the player in its tooltip). `site/build.py`
`load_sizes` reads the file as it is and draws nothing from a file measured under other pins than the page's (a
warning, fatal under `--strict`).

## Policy

**The ranked number is area x time** (decided 2026-11-05): the sky130 A0' area
times the time, exact in 1e-4 um^2 x ps (`combined.py`), lower is better; par,
the record and "under par" on the site use it, and so do `board` and `export`.
Both factors are exact integers: the area `ppa.area_e4um2_sky130` in 1e-4 um^2,
the time in ps (`ppa.delay_ps_sky130` for a combinational record,
`score.time_ps` = cycles x period for a clocked one). **The board lists the
records by area x time, lowest first** (`score_key`, the site's order): the `#`
column is the rank, equal products share one (1, 1, 3), and they are listed by
the smaller GE area, then the smaller depth, then the earlier `submitted_at`,
then the record hash, so the order is the same on every machine and on the
site. In the JSON (`board --format json`) the board is `ranking`, each row with
its `rank`, `exact` (area x time in 1e-4 um^2 x ps) and `um2ns` (the same in
um^2 x ns). **The Pareto frontier of the two factors is for exploring** (decided
2026-11-03 as the ranking, an exploration view since 2026-11-05): every row of
the board names its `layer`, the Pareto layer it is on, and `pareto` prints
layer 1. A record is on the frontier iff no other record is at least as good on
both factors and strictly better on one: equal scores do not dominate each other,
ties are kept; layer 2 is the frontier of what is left, and so on (the JSON
keeps them as `frontier` and `dominated`, layer by layer, each layer in area,
time, date, player, hash order). The GE area and depth are shown beside them and rank nothing. A
player's old submissions stay on the board as entries of their own;
records are append-only and never edited.

**There is no depth budget by default.** A task author may add one of two:

* `leaderboard.depth_budget` in `task.json` (positive integer, absent or
  `null` = none): a **ranking-only** budget on the unit depth. The board then
  also ranks "best area x time under the depth budget" (records within the budget,
  ordered by area x time as the board is, ties sharing a rank: 1, 1, 3), and lists the records over it
  after those, flagged `over budget`. The board's own ranking and the frontier are not changed by it; their
  rows carry an `over`/`ok` flag. Nothing is rejected.
* `scoring.depth_budget` (already in `task.json`): the checker's **hard**
  budget, a depth over it rejects the submission at the `score` stage, so a
  fresh record is always within it. The board uses it for the same ranking,
  so records made before the budget was set or lowered are flagged.

With both, the smaller one ranks. The value for `mul` is not set; no task has a budget today.

**Scores are comparable exactly when the flow, the point, the sky130 pins and
the input drive agree.** The board ranks only records whose `canon_script_sha256`,
`script_sha256`, `ge_table_sha256` and `yosys` equal the current pinned flow
OF THE TASK'S KIND (decided 2026-11-07: `current_flow(svgolf, task_flow(task))`, the
hashes of `score/svgolf.ys` and `score/ge.json` for a combinational task, of
`score/svgolf_seq.ys` and `score/ge_seq.json` for a clocked one, and the flow's
name, so a record of the other kind's flow is never ranked; the site compares
with the pins `flow` and `flow_seq` of `tests/expected.json` the same way),
whose `scoring_point` is the task's current one, and whose `ppa` block is
numeric, of the current `ppa_version`, liberty and pins file
(`ppa_identity`), and weighed under the task's input drive now
(`ppa_setup_now`); the others are listed under "Not ranked" with the reason
(a record without sky130 columns: until it is backfilled), until the same files are submitted again (`add
--sv data/<task>/<hash>.sv --lean data/<task>/<hash>.lean ...` makes a new
record under the new flow; the stale one stays as history). `--all-flows`
ranks every record that carries sky130 columns (nothing is compared: flow,
pins or drive). A bump of the flow or of Proglib therefore re-checks
the leaderboard: the stale list is the to-do list.

**`assisted_by`** names the tools and AI systems that helped write the design
or the proof: a model and version, a prover service, a search script ("Claude
Opus 4.1 (design)", "PROVER-SERVICE (proof)", "ABC scripts"). Free text,
stripped, duplicates dropped, order kept; an empty list is an unassisted
claim. It is **not verified** (nothing can verify it) and it does not split
the board: it is printed next to every entry, and `--unassisted` ranks only
the entries with an empty list. A host that wants separate tracks filters on
it; the format already carries what they need.

## Verification

`verify` re-checks stored records at three levels. It exits 1 if any record
fails; a record checked under another flow is `stale`, not a failure. At every level it also checks the routed course's
data (`verify_routed`, offline, milliseconds): each `leaderboard/asap7pnr/<task>.json` (of `--task` alone with
`--task`) must be well-formed, as `asap7pnr` reads it (its written form, the shape and every number the file determines),
and every picture it records must be its file under `site/layouts/<task>/` (sha256, size, pixel size); a table that is
not FAILS `verify` (exit 1, `[FAIL] asap7pnr/<task>: ...`; the summary line counts the tables checked and failed). Whether
each design is bound to its record is `asap7pnr`'s check; a design not routed yet fails neither.

| level | what | cost |
|---|---|---|
| `--offline` | the record is well-formed (a clocked record's points, seeds and netlist held to its own score and `ppa` block, the scoring point's latency to the score's cycles, and the points declaring a latency all or none; another point's latency is held to the kernel's `lat p` only by acceptance and `--full`); `record_hash` is the hash of its canonical JSON and its file name; both stored files exist with the recorded sha256; the area equals the sum of the gate weights of the GE table of the record's flow, `score/ge.json` or, for a clocked record, `score/ge_seq.json` (when that is the recorded table); a record whose flow is not its task's kind's is `stale`; so is one checked under another trusted statement than the task's now, or made before records named theirs (`checker.statement`); the axioms are within the task's allowed set; a `ppa` object agrees with the record's own score (unit depth, cell count, histogram, area arithmetic); a `ppa` object of the current `ppa_version`, liberty and pins names the timing setup the task's configuration gives now: its `setup.input_drive` another than the task's (`task.json` `input_drive`, else the pins' default) makes the record `stale`, not comparable and not ranked (the task changed its drive: the record is not wrong), and a `pi_slew_ps` or `po_load_ff` other than the pins file's is a failure. Also notes which checker files have changed since the record | milliseconds; no tools |
| default | `--offline`, plus a rescore: `score/score.py` on the stored design at the task's scoring point (source gate, then the two-stage Yosys flow; `score.py --seq`, the clocked flow, for a clocked record, and `ppa.py --seq` for its columns): area, depth, gate mix, canonical text hash and canonical RTLIL hash must equal the record's. For a record with a `ppa` object the same single flow runs through `score/ppa.py` (its `score` is `score.py`'s result unchanged) and the columns must reproduce exactly (`area_e4um2_sky130`, `delay_ps_sky130`, `unit_depth`, `cells_sky130`, the histogram, `netlist_sha256`, the whole `setup`, and, when the record has `ppa.mapped`, the mapped area, delay, cells, histogram, levels and mapped netlist hash: the same flow also maps once, +0.3 to 1.4 s); without the pinned liberty on the verifying machine, or when the record was weighed under another `ppa_version`/liberty/pins, that comparison is a NOTE, never a failure; weighed under another input drive than the fresh weighing's (the task's now), the record is `stale` and its A0' columns are not compared (a record that claims a drive its numbers were not weighed under is therefore never "reproduced": stale under the task's drive, a failure once the task's drive is the claimed one) | one Yosys run per record (7 s for the five seeded records, the `mul` one and the sky130 columns and the A1' mapping of each included, 2026-11-04); no Lean, no Verilator |
| `--full` | `check.py --ppa require` again on the stored `.sv` and `.lean`, every stage: it must accept, with the same canonical text and axioms, a clocked record the same latency at every point (the kernel's `lat p`, whatever the flow), and (same flow) the same score and (same flow, `ppa_version`, liberty, pins) the same `ppa` columns; the pinned liberty must be present. Under another flow (Yosys or script hashes differ) the record is `stale` and neither the score nor the columns are compared: the netlist, its area and its hash legitimately differ. A record made before the columns has nothing to reproduce: it is rechecked with `--ppa off` and never needs the liberty | the cost of the original check (10 to 90 s per record on a free Lean slot, plus waiting for it; hours for a large board) |

`check.py` has no "cheap stages only" flag (`--unproved` still builds the
generated design module with Lean), which is why the default level calls
`score.py` itself. The postsynth check is part of `--full` only.

What a record is worth: it is **tamper-evident, not tamper-proof**. Editing a
record, or a stored file, breaks `verify --offline`. Someone who also
recomputes `record_hash` and renames the file passes `--offline`; the default
level catches a changed score and `--full` an invalid proof or a changed
axiom set; the git history is the ledger. The boards skip a record that is
not intact (hash, name, shape) and say so. `submitted_at`, `player`,
`assisted_by` and `notes` are the submitter's word.

## Re-making a record (decided 2026-11-16)

A change of the checker, of the library pin or of a task's statement leaves a stored record unranked (its
`checker.statement` is not the task's now) or its proof no longer compiling, while its design and its score are what
they were. The maintainers then RE-MAKE it:

```bash
python3.12 check.py tasks/T leaderboard/data/T/HASH.sv PROOF.lean --json RESULT.json   # the proof, checked now
python3.12 leaderboard/leaderboard.py remake --task T --record HASH --check RESULT.json [--lean PROOF.lean] \
    --reason "why" [--date YYYY-MM-DD] [--dry-run]
```

`PROOF.lean` is the stored proof, or, when that no longer compiles, the maintainers' port of it (the design is never
changed; the port's first line says what it changes). A par record (`svgolf-reference`) is re-made with the tree's
reference proof, byte for byte, as `seed-references` records it: the boards and the site tie par to its reference by
the design and the proof. `remake` refuses unless the check accepted the record's design
(`stages.source.sha256`, byte for byte) and that proof (`stages.solution.sha256`), with the canonical text the record
names, axioms within the task's set, and the scoring flow unchanged: the record's Yosys build and flow hashes are
`tests/expected.json`'s pins (which match the files), its sky130 columns were weighed under the pinned
`ppa_version`, pins, liberty and input drive, and its mapped columns under the pinned mapping; a clocked record's
`score.cycles` must be the latency the new check proved (`stages.latency.declared`) and the proof's `def lat` line the
stored proof's (the carried post-synthesis points were checked against it). Then the new record is
the old one with the proof's facts (`proof`), the checker (revisions, toolchain, extractor, checker files, statement)
and `files.lean` of the new check, and `remade` (above); `score`, `ppa`, `postsynth` and `canonical_sha256` are
CARRIED, not measured again, which is sound exactly because the design file and the flow are the same. The svGolf and
library revisions it names must be clean. The old record's three files are removed (the git history keeps them, the
player's proof among them), its writeup moves to the new hash, and the derived tables that name it (the ASAP7 view's
and the routed course's `of` and `record`, the other sizes' `records`) name the new record, each written back in its
written form; their measurements are of the design file and do not change. A record whose scoring flow changed is
not re-made this way: it is measured again on the rating build, with `--measure` (below). The check may run unsandboxed (the
maintainers' re-check of files already on the board); a player's submission still goes through `add`.

**`remake --measure`** (decided 2026-11-24, when the rating build changed): the same command with `--measure` and the
result of a FULL, sandboxed check of the record's stored design and proof (`check.py ... --sandbox require --ppa
require --postsynth full`, as `add` runs it) builds the record `add` would build from that result (`build_record`: the
score, the `ppa` columns, the post-synthesis record, the proof and the checker are the new check's), keeps the
player, `assisted_by`, `submitted_at`, the notes and the file names, and adds `remade` with `scores` `"measured"` (the
proof's provenance, `original` or `maintainer port` with `original_lean_sha256`, carried along the chain as
above). It refuses a check of another design or another canonical text, of another proof, under another scoring flow
than the pinned one, a check outside the OS sandbox on the board's own data directory, and a dirty svGolf or library
revision. The tables are re-pointed as above; the ASAP7 view and the other sizes, whose numbers are of the scoring
flow, are then made again (`asap7 --write`, `sizes --write`), and the routed course is bound again
(`asap7pnr --rebind --write`).

## Records in the tree

`data/<task>/` holds the board's records: par's design, as player `svgolf-reference` (`assisted_by`
`["Claude (Anthropic)"]`, notes `reference solution`, each from a real `check.py --ppa require` run, their stored
files byte-identical to `tasks/<task>/reference/` when they were recorded), and the players' records. The record
fingerprint is strict (a score is tied to an exact checker and statement), so after a change to a checker file or a
statement the references are re-seeded as a routine step, from the same files, with the same score, `ppa` columns
and post-synthesis vectors (new: the checker hashes and revisions, the statement, the build time, the date and the
record hash). A player's record made before such a change is not ranked until it is made again; the maintainers
have re-recorded such records with the design, the player, the assistance and the date kept (`add
--require-clean`; a proof ported to a changed statement says so in its notes), and since 2026-11-16 re-make them
with `remake` when the design and the scoring flow are unchanged ("Re-making a record": the proof checked again,
the scores carried, `remade` in the record says so; on 2026-11-16 every record was re-made at the new library pin, and on 2026-11-19 every matmul record under matmul's new range), and since 2026-11-24 with `remake --measure` when the scoring flow changed (the scores measured again; on 2026-11-24 every record, on the new rating build). The git history keeps every earlier record and says when each was made; the site shows what the board
ranks now. Par is ONE design per task, the simplest algorithm (decided 2026-11-12: `leaderboard/par.json`, one line per
task, `par_names`), and only its records are under `svgolf-reference`: only `seed-references` records under the handle
(`add`, `submit` and the pull-request check refuse it), and only par's design (`add` refuses any other design under
it, and `seed-references` passes over the other references: "not seeded: only par's design ... is recorded under
`svgolf-reference`"). Par is the score of that record; a record of another design under the handle is never par.
`seed-references` records par's design for every `ready` task (`--task T --ref STEM` for one proof of it): it runs
`check.py` on each proof of it that is not already recorded (same player, same two files), so after the design or a
proof changes it adds a new record for the new files and leaves the old one; with nothing changed it is instant.
Every other design the maintainers proved (the other references task.json lists, the baselines of
`tests/<task>/baselines/` without a banned operator) is an entry: `add` under a handle of its own, ranked with the
players' records. The records of the other references (`band_lp`, `sbox_bp`, `fdivp_newton`, `fdivp_srt`,
`mul_tree_h`) left the board on 2026-11-12, to come back that way. A baseline with a banned operator is **not** a
record: a proved comparison design (its proof beside it in `tests/<task>/baselines/`, checked by `tests/run.py`, step
`baseline-proofs`) proved with `check.py --lift-banlist`, whose result `add` refuses (and `add`'s own check never
lifts the banlist), never an entry and never par. They live in `tests/expected.json` (`baselines`) and in the
README's task table (Yosys's own `+` and `*`, the comparison-carry adder).

## Tests

`python3.12 tests/leaderboard/test_leaderboard.py` (also the `leaderboard` step
of `tests/run.py`, with `leaderboard.py verify --offline` on `data/`): the
ranked board (area x time ranks, above the Pareto layer: a dominated record
with the smaller product ranks above a frontier one; equal products share a rank
and are listed as on the site, which `tests/site/test_units.py` cross-checks
against site/build.py; the sky130 area and time rank where GE says otherwise; records
without sky130 columns, of another PPA identity or under another input drive
are not ranked, with the reason; a clocked record's time is cycles x period,
held to its `ppa` block); record
round trip; `record_hash` canonicality and a pinned hash; tamper detection
(record, `.sv`, `.lean`, a hash recomputed without renaming, a forgery that is
fully consistent and is caught by the rescore); refusal of every kind of
rejected or mismatched check result; Pareto dominance, ties, determinism under
permutation, agreement with `score.py --pareto`; layers; the budget ranking;
stale flows and off-point records; `assisted_by`; the Markdown golden file
(`tests/leaderboard/golden_board.md`, rewritten with `UPDATE_GOLDEN=1`); the
`add` path against a fake `check.py`; the committed records' integrity; the `ppa` key (optional,
additive, validated against the record's own score, hashed; `add` and `verify --full` run `check.py --ppa
require`; an unavailable block only from a `require` run; a stored result without the key is recorded with a NOTE;
rescore and recheck compare the columns exactly under the same flow and degrade to a note without the liberty or
under another flow; the input drive: a record under another drive than the task's is stale and not shown, never failed,
and the review's two attack records, rebuilt from `tests/leaderboard/drive_records.json`, never pass as reproduced; the sub-object `ppa.mapped` of flow A1' likewise, under its own identity: version, script, pins, liberty,
Yosys and ABC builds) and the `pareto --axes` view (n-D dominance, ties, permutation
determinism, records without columns or under another version listed as not shown, `--axes area_um2_sky130,time_ps` is the default board's frontier, the mapped axes); and
the clocked record format (decided 2026-11-07) on the arbiter's real accepted check result
(`tests/leaderboard/clocked_arbiter/`: the reference `rr_mask`, react-family, `check.py --postsynth full --ppa require`,
its task.json and design; only the run's temporary paths changed): the result is accepted and its record keeps
the three points and their seeds; it ranks, and is par, under the clocked flow and not under the combinational one;
it verifies offline and by rescore, `--seq` on the command line; every way a clocked result can fall short (a point,
a seed, a light point, a mismatch, a latency, a netlist, the flow) is refused, a latency kind's result is held to its
own latency at each point (`latency_at`; a result without it to the declared n everywhere) and `verify --full`
to a fresh check's, and every way a stored clocked record
can be inconsistent is invalid; each clocked kind keeps its own count (transactions, segments, none); and the kinds,
flow files and seed default agree with `check.py`, `check/postsynth.py`, `score/score.py` and `score/points.py`; and
the record route (decided 2026-11-11): `submit --dry-run`'s script and text with nothing changed, the steps without
`gh`, its refusals, its steps run with git on a test repository of their own (the fork's branch is `main` plus
exactly the three files; the clone's branch, index and working tree unchanged), the board line and the template's
parts; `pr_check.py` on a test repository with the two commits (an added record passes, a failed full check and an
edited record fail, an edit, a removal, another file and half a record are refused without running `check.py`). The
tests inject the check and rescore results; none runs Lean or Yosys.

`python3.12 tests/leaderboard/test_sizes.py` (also in the `leaderboard` step of `tests/run.py`, with `leaderboard.py
sizes` on `sizes/`): the designs at other sizes ("Other sizes"): a clean synthetic file of each kind passes, and every
planted fault fails the check (a column or hash at the scoring size against the record, the ASAP7 view's entry, the
time, product, area and cycles arithmetic, a missing or extra size or design, the scoring size not measured, a malformed
not-measured entry, the sizes or series against sizes.json, the par flag and records list, the deterministic form),
stale pins are a note that skips the control; the configuration against the tasks' ranges; the run watchdog's time and
memory limits over a process tree whose child is in a session of its own. No Lean, no Yosys.

## Exploration boards (2026-11-25)

A task without a statement (kind `explore-stream`: `gemm`) is not a task of this leaderboard: `all_task_names`
leaves it out, and it has no record, no par and no board here. Its UNPROVED entries are on an exploration board,
`leaderboard/explore/<task>.json`, kept by `leaderboard/exploreboard.py`:

```bash
python3.12 check.py tasks/gemm design.sv --unproved --declare design.json --json result.json
python3.12 leaderboard/exploreboard.py add --task gemm --name NAME --sv design.sv --declare design.json \
    --result result.json --title "..." [--note "..."] [--par] [--player HANDLE --assisted-by "..." ...]
python3.12 leaderboard/exploreboard.py verify        # every entry's files are the ones it was checked on
python3.12 leaderboard/exploreboard.py show --task gemm
python3.12 leaderboard/exploreboard.py dates --check  # every entry has the date it entered its board
```

`add` takes only a clean exploration run with a composed score, of exactly these files. An entry holds the files'
hashes, the composed columns (area, the effective period it was made with, the composed period, the declared one if
any, cycles; README.md, "Exploration tasks"), the memory's timing it ran under (`memory`), the ABC script it was
mapped with when it declares one (`abc_script` and its sha256; none: the pinned script), the summary of the check
that every module's netlist is equivalent to the module before the script (`checked.equivalence`) and where it was
simulated. Its cycles are the count measured by running the scored job (`cycles_measured`, equal to the declared
formula there); `add` and `verify` refuse an entry without it, and `verify` reports an entry checked under another
memory than the task's `scoring.memory` (the memory timed in picoseconds since 2026-11-30), or under another composed
score's version than the task's `scoring.version` (`composed_asap7_v3` since 2026-12-02), as one to check again: its
record stands, and the site marks it. An entry whose design fails a rule its record was made before, and that the
check now enforces, is NOT RANKED (2026-12-01; the first such rule: the memory buffers nothing): `exploreboard.py
unrank --task T --name N --rule ... --why ... [--count C --bound B]` marks it; it stays listed with its record, after
every ranked entry, never the best, out of the other entries' field, its row and page marked with the reason and the
measured number against the rule's bound; par is never marked (it is made again instead), and an entry added again
from a clean run is ranked again. It says `proved: false`, and the site shows it apart from every
proved record. A player's entry (2026-11-26) names its `player` and what helped (`assisted_by`, as a record does),
and keeps the records' rules: a note of at most 300 characters and a writeup,
`leaderboard/explore/writeups/<task>/<name>.html`, of a record's writeup's form, which the site shows on the entry's
own page (every entry has one, drawn as a record's page). Since 2026-12-01 `add` also keeps the check's hierarchy
columns of each module (`checked.modules`: module, instances, own cells and flip-flops, own area, own period), the
entry page's per-module table. Its files sit in the task's `reference/` beside the maintainers' entries, marked `player` in `task.json`,
as submitted (the generators leave them alone). Tests: `tests/leaderboard/test_exploreboard.py`.

When each entry entered its board (2026-11-30; the site's Score card on the task's page plots the entries by it) is
in `leaderboard/explore/entered.json`: `add` records the moment it adds a new name (an entry it replaces keeps its
first date); the entries on the boards before that have the commit date (UTC) of the commit that first added their
name to the board file, read once from the git history by `exploreboard.py dates`, which fails for an entry whose
commit it cannot find (no date is made up). `dates --check` and the tests hold the file to the history.
