#!/usr/bin/env python3
"""svGolf leaderboard: records, verification, the ranked boards and the Pareto frontier.

Records of accepted submissions, their verification and the ranked boards: ranked
by area x time (decided 2026-11-05: the sky130 A0' area in um^2 times the time in
ps, the critical-path delay or cycles x the clock period of a clocked task;
`combined.py` defines it once), the one ranked number, lower is better. The
Pareto frontier of the two factors (`pareto`, the board's `layer` column) is an
exploration view, like the extra columns area in GE and depth: it ranks nothing.

    leaderboard.py add --task T --player P [--assisted-by X ...] --sv solution.sv --lean Solution.lean
                       [--notes TEXT] [--from-check RESULT.json] [--date YYYY-MM-DD]
                       [--postsynth full|light]
    leaderboard.py verify [--task T] [--offline | --full]
    leaderboard.py pareto --task T [--format text|json] [--unassisted] [--axes A,B,...]
    leaderboard.py board  --task T [--format md|json] [--unassisted] [--all-flows]
    leaderboard.py export --out FILE.md [--all-flows]
    leaderboard.py seed-references [--task T]
    leaderboard.py submit --task T --record HASH [--dry-run] [--repo URL]
    leaderboard.py sizes [--task T ...] [--write [--jobs 1|2]]     # the designs at other sizes (leaderboard/sizes.py)

One record per ACCEPTED submission, written to
`leaderboard/data/<task>/<record_hash>.json` next to copies of the two
submitted files (`<record_hash>.sv`, `<record_hash>.lean`), so an entry can be
re-verified. The record format, the policies (the ranked number, the Pareto
frontier, optional depth budget, staleness) and the verification levels are documented in
`leaderboard/README.md`; svgolf/README.md has the short version.

Everything that decides anything is a PURE function of its arguments (record
building, validation, hashing, dominance, ranking, rendering). The clock, git,
the file system and the subprocesses (check.py, score.py) are touched only by
the `cmd_*` functions and the small helpers under "environment". In
particular the submission date is never read inside a pure function: it is a
`--date` argument, defaulting to today's UTC date in `cmd_add` only.

Python 3, standard library only. check.py and score.py are run as
subprocesses (they need python3.12 with pyslang; `$SVGOLF_PYTHON` or
`python3.12` on PATH is used for them, this file runs on any Python 3.9+).
Exit status: 0 success, 1 refused / verification failed, 2 usage or
infrastructure error.
"""

import argparse
import copy
import datetime
import hashlib
import html
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))


def _load_combined():
    """leaderboard/combined.py (the area x time product, defined once), by path: this file is also loaded by path
    (site/build.py, check.py, the tests), with its directory not on sys.path."""
    spec = importlib.util.spec_from_file_location("svgolf_combined", os.path.join(HERE, "combined.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


combined = _load_combined()
SVGOLF = os.path.dirname(HERE)
DEFAULT_DATA = os.path.join(HERE, "data")
DEFAULT_TASKS = os.path.join(SVGOLF, "tasks")
CHECK_PY = os.path.join(SVGOLF, "check.py")
SCORE_PY = os.path.join(SVGOLF, "score", "score.py")
PPA_PY = os.path.join(SVGOLF, "score", "ppa.py")
PPA_PINS = os.path.join(SVGOLF, "score", "ppa_pins.json")
PPA_MAPPED_PINS = os.path.join(SVGOLF, "score", "ppa_mapped_pins.json")
PPA_MAPPED_SCRIPT = os.path.join(SVGOLF, "score", "ppa_mapped.ys")
# THE ASAP7 VIEW (decided 2026-11-09: a dropdown on the front page lets the reader see the golf scores on sky130 or on
# ASAP7). sky130 stays the default and the records' own columns; the ASAP7 A0' columns of every
# record, proved reference and baseline (score/ppa.py --pdk asap7 on the same scored netlist) are DERIVED data kept
# beside the records, one file per task (leaderboard/asap7/<task>.json, `asap7 --write`), bound to each record by its
# design's sha256, canonical text, canonical RTLIL and scored netlist, and re-derived by `verify` and `asap7
# --rescore`. Not in the records: adding a column after the fact would change every record's hash (its identity and its
# page's address) and need every record re-checked, a player's included, for numbers that are a pure function of
# the scored netlist the record already pins. See "The ASAP7 view" below and leaderboard/README.md.
# THE ROUTED COURSE (decided 2026-11-11/12: the front page's course is sky130 or ASAP7 placed and routed): `asap7pnr`
# ranks on each design's ASAP7 netlist placed and routed by OpenROAD-flow-scripts (leaderboard/asap7pnr/<task>.json,
# bound to the ASAP7 view's entries above; see "the routed course" below). `asap7` stays a CLI view and the routed
# course's input and cells-only column.
PDKS = ("sky130", "asap7pnr")
DEFAULT_PDK = "sky130"
A7_UNIT_PDKS = ("asap7", "asap7pnr")                 # rows whose area is in 1e-5 um^2, the ASAP7 unit
PPA_PINS_ASAP7 = os.path.join(SVGOLF, "score", "ppa_pins_asap7.json")
ASAP7_DIR = os.path.join(HERE, "asap7")
ASAP7PNR_DIR = os.path.join(HERE, "asap7pnr")
PNR_PINS = os.path.join(SVGOLF, "score", "pnr", "pins.json")
EXPECTED_JSON = os.path.join(SVGOLF, "tests", "expected.json")

SCHEMA = "svgolf-leaderboard-record/1"

# The post-synthesis check runs in one of two modes (check/postsynth.py, "TWO
# MODES"). OFFICIAL artifacts are always FULL: `add` and `verify --full` run
# check.py with `--postsynth full` unless `add --postsynth light` says
# otherwise, and then the record is marked `postsynth.mode: "light"` and shown
# so on the board. A record without `postsynth.mode` was made by a checker
# that had only the full check: it reads as "full".
POSTSYNTH_MODES = ("light", "full")
DEFAULT_POSTSYNTH_MODE = "full"

# The sky130 PPA columns (WP-X3, score/ppa.py) are the RANKED score (decided 11/03: sky130 A0' ranks,
# area um^2 and time ps; GE and depth are extra columns): an official `add` / `verify --full` runs
# check.py with `--ppa require` and the record carries check.py's `ppa` object as the optional
# top-level key `ppa` (additive, like `postsynth.mode`: the schema string is unchanged, and a record
# without the key, every record made before the columns existed, stays valid and verifies as it did,
# but is NOT RANKED until it is backfilled: checked again, which gives a record with the columns).
PPA_KEY = "ppa"
# Flow A1' (WP-X4): a real `abc -liberty` mapping of the same run's canonical RTLIL, recorded as the optional SUB-object
# `ppa.mapped` (an unranked research column set beside A0''s, with its own field names, version and hashes: A0' is the
# ranked flow, A1' an extra column). A record without it, every record made before WP-X4, stays valid and verifies as it did.
PPA_MAPPED_KEY = "mapped"
# The player whose records are PAR, the bar to beat (`seed-references`; site/config.json's `reference_player` names
# the same player). Only par's design is recorded under it (decided 2026-11-12, `PAR_FILE`).
REFERENCE_PLAYER = "svgolf-reference"
# PAR IS ONE DESIGN PER TASK (decided 2026-11-12: only the simplest algorithm is par; every other proved design is an
# entry, recorded under a player's handle like any submission). leaderboard/par.json names it, one line per task: the
# stem of one of task.json's references (`par_names`). A task without a line has no par. The file sits beside the tasks
# directory's tree, in leaderboard/ (`par_path`; tasks/ holds task directories only).
PAR_FILE = "par.json"
OFFICIAL_PPA_MODE = "require"
# Every check an official artifact comes from runs its untrusted processes in the OS sandbox (WP-S): the
# mechanism missing, or failing its self-test, is an infrastructure error, never a record made without it.
OFFICIAL_SANDBOX_MODE = "require"

# THE CLOCKED RECORD FORMAT (decided 2026-11-07). A task whose kind is one of CLOCKED_KINDS is scored by the clocked
# flow and checked after synthesis at EVERY point of its task.json `postsynth.points` (check.py `score_clocked`), so:
# acceptance requires `stages.postsynth.points` (every point of the task, in full mode, every seed run, 0 mismatches);
# the record's `postsynth` keeps those points (`clocked_postsynth_record`); the record carries the flow of its kind
# (`checker.flow: "seq"`, and the hashes of svgolf_seq.ys and ge_seq.json); and the board, the rescore (`score.py
# --seq`) and the site's flow pin compare a record only with the current flow of its own kind (`task_flow`,
# `current_flow(svgolf, flow)`). A combinational record is unchanged: no `checker.flow` (it reads as "comb"), the
# vectors form of `postsynth`, the hashes of svgolf.ys and ge.json. check.py, check/postsynth.py and score/points.py
# name the same kinds; the tests hold the classification of every kind check.py knows to check.py's. `react-family` is
# the arbiter's kind (tasks/arbiter).
CLOCKED_KINDS = ("seq-family", "tx-family", "stream-family", "react-family")
COMB_FLOW, SEQ_FLOW = "comb", "seq"
# The scoring flows by name: the files whose sha256 are a record's `checker.script_sha256` and `checker.ge_table_sha256`
# (score/score.py `FLOWS`; canon.ys and the Yosys build are shared). Relative to score/.
FLOW_FILES = {COMB_FLOW: ("svgolf.ys", "ge.json"), SEQ_FLOW: ("svgolf_seq.ys", "ge_seq.json")}
# The seeds per point of the clocked post-synthesis check when task.json `postsynth.seeds` names none
# (check/postsynth.py `CLOCKED_DEFAULTS["seeds"]`; the tests compare the two)
CLOCKED_SEEDS_DEFAULT = 8
# What one seed of the clocked check counts besides its cycles, per kind (check/postsynth.py `clocked_seed`): the
# transactions of a tx-family or stream-family run, the segments of a react-family one; a seq-family run counts only
# its cycles
CLOCKED_SEED_UNIT = {"tx-family": "transactions", "stream-family": "transactions", "react-family": "segments"}

# The files whose content is the checker (and the pinned flow): their sha256
# go into every record (`checker.files`), so "which checker accepted this" is
# answerable even from a dirty working tree, and `verify` can say whether
# they have changed since. Paths relative to svgolf/.
CHECKER_FILES = (
    "check.py", "check/envelope.py", "check/postsynth.py", "check/Comparator.lean",
    "check/SvEval.lean", "score/score.py", "score/srcgate.py", "score/banlist.py",
    "score/fourstate.py", "score/canon.ys", "score/svgolf.ys", "score/ge.json",
    "score/ppa.py", "score/ppa_pins.json", "score/ppa_mapped.ys", "score/ppa_mapped_pins.json",
    "lean-toolchain", "lakefile.toml",
    # the clocked kinds' (2026-11-07): the clocked flow, its GE table, the clocked source rules (check.py
    # CLOCKED_TRUSTED, fingerprinted by its integrity tripwire too)
    "score/svgolf_seq.ys", "score/ge_seq.json", "check/clocked_rules.py",
    # the rating build's launcher (2026-11-24): it checks the WebAssembly module's sha256 and runs it
    "score/yosys_wasm.py",
)
# THE STATEMENT A RECORD WAS CHECKED UNDER (decided 2026-11-07, round 7b review M1). A record's `checker.statement`
# maps each trusted statement file it was checked under to its sha256: the task's statement module
# (task.json `statement.module`, e.g. tasks/add/Spec.lean) and every module of svgolf/ it imports, transitively
# (`statement_files`): SvGolf/Task.lean for every task, SvGolf/TaskSeq.lean and SvGolf/TaskReact.lean for the clocked
# kinds that rest on them (until 2026-11-14 also fdivp's own helper, tasks/fdivp/IEEE754.lean). A module outside
# svgolf/ (ls-sv's LeanModels, Proglib's IEEE 754 library LeanModels.SoftFloat.Binary, which the fdivp statement names
# since 2026-11-14, Mathlib) is not in it: the Proglib revision is `lean_surfaces_revision`. The board, the site and `verify`
# compare a record only with the task's statement as it is now (`current_statement`): a record checked under
# another statement, or made before records named theirs, is stale and not ranked, whatever its score.
# The paths whose uncommitted changes mark a revision `+dirty` (the trusted
# base; the leaderboard's own files and the player material are not it).
DIRTY_PATHSPEC = ("check.py", "check", "score", "SvGolf", "lakefile.toml",
                  "lean-toolchain", "lake-manifest.json", "tasks/*/Spec.lean",
                  "tasks/*/task.json")

PLAYER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}")
SHA_RE = re.compile(r"[0-9a-f]{64}")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z)?")
MAX_ASSISTED = 32
MAX_ASSIST_LEN = 120
MAX_NOTES = 2000

# Tactics and proof tools whose use is recorded when they occur in the Lean
# source (comments and string literals stripped). Detection is lexical: a
# convenience for readers of the board, not a claim about the proof term.
TACTIC_WATCH = (
    "sv_comb", "sv_cover", "sv_eq_norm", "sv_eq_norm_at", "sv_equations", "sv_interface",
    "sv_norm", "sv_norm_core", "sv_prove", "sv_rowmajor", "sv_simp", "sv_structure",
    "omega", "grind", "decide", "induction", "simp", "bv_decide", "native_decide",
)


class Refused(Exception):
    """A submission or record that must not be accepted; `.problems` lists why."""

    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = list(problems)


# ---------------------------------------------------------------------------
# hashing and canonical JSON
# ---------------------------------------------------------------------------

def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(obj):
    """The canonical text a record is hashed as: sorted keys, no whitespace,
    ASCII only, no NaN/Infinity. (Floats are Python's shortest round-trip repr.)"""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False)


def compute_record_hash(rec):
    """sha256 of the canonical JSON of the record without its `record_hash`."""
    body = {k: v for k, v in rec.items() if k != "record_hash"}
    return sha256_bytes(canonical_json(body).encode("ascii"))


# ---------------------------------------------------------------------------
# Lean source facts (pure)
# ---------------------------------------------------------------------------

_CHAR_LIT = re.compile(r"'(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F]+\}|.)|[^\\'\n])'")


def strip_lean(text):
    """`text` with Lean comments removed (nested block comments, `--` line
    comments, doc comments are block comments) and string-literal contents
    emptied. Line structure is kept: every newline survives, so a line is
    blank in the result iff it carried no code."""
    out, i, n, depth = [], 0, len(text), 0
    while i < n:
        c = text[i]
        if depth:
            if text.startswith("/-", i):
                depth += 1
                i += 2
            elif text.startswith("-/", i):
                depth -= 1
                i += 2
            else:
                if c == "\n":
                    out.append("\n")
                i += 1
        elif text.startswith("/-", i):
            depth = 1
            i += 2
        elif text.startswith("--", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append('""' + "\n" * text[i:j + 1].count("\n"))
            i = j + 1
        elif c == "'" and not (i > 0 and (text[i - 1].isalnum() or text[i - 1] in "_'")):
            m = _CHAR_LIT.match(text, i)
            if m:
                out.append("' '")
                i = m.end()
            else:
                out.append(c)
                i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def lean_code_lines(text):
    """The number of lines of `text` that carry code: comments (line, block,
    doc) and blank lines stripped. `import` and `namespace` lines count."""
    return sum(1 for ln in strip_lean(text).split("\n") if ln.strip())


def lean_imports(text):
    """The modules the file imports, from its header (comments stripped)."""
    toks = strip_lean(text).split()
    imports, i = [], 0
    while i < len(toks):
        t = toks[i]
        if t in ("public", "meta", "private") and i + 1 < len(toks) and toks[i + 1] == "import":
            i += 1
            continue
        if t != "import" or i + 1 >= len(toks):
            break
        mod = toks[i + 1]
        if mod == "all" and i + 2 < len(toks):
            mod = toks[i + 2]
            i += 1
        imports.append(mod)
        i += 2
    return imports


def lean_tactics(text):
    """The watched tactics that occur in the code (sorted)."""
    code = strip_lean(text)
    found = [t for t in TACTIC_WATCH
             if re.search(r"(?<![\w.'])" + re.escape(t) + r"(?![\w'])", code)]
    return sorted(found)


# ---------------------------------------------------------------------------
# normalization of the human-supplied fields (pure)
# ---------------------------------------------------------------------------

def _no_control(s):
    return not any(ord(c) < 32 or ord(c) == 127 for c in s)


def normalize_player(player):
    if not isinstance(player, str) or not PLAYER_RE.fullmatch(player):
        raise Refused([f"player handle {player!r} must match {PLAYER_RE.pattern} "
                       "(1 to 32 characters: letters, digits, `.`, `_`, `-`)"])
    return player


def normalize_assisted_by(items):
    """`assisted_by`: a list of free-text strings naming the tools and AI
    systems that helped write the design or the proof. Surrounding blanks are
    stripped, empty and duplicate entries are dropped (order kept), control
    characters are refused. An empty list is allowed (an unassisted claim)."""
    if items is None:
        return []
    if isinstance(items, str) or not isinstance(items, (list, tuple)):
        raise Refused(["assisted_by must be a list of strings"])
    out, problems = [], []
    for x in items:
        if not isinstance(x, str):
            problems.append(f"assisted_by entry {x!r} is not a string")
            continue
        s = " ".join(x.split()) if _no_control(x.replace("\t", " ")) else None
        if s is None:
            problems.append(f"assisted_by entry {x!r} contains control characters")
        elif len(s) > MAX_ASSIST_LEN:
            problems.append(f"assisted_by entry {s[:30]!r}... is longer than {MAX_ASSIST_LEN}")
        elif s and s not in out:
            out.append(s)
    if len(out) > MAX_ASSISTED:
        problems.append(f"assisted_by lists {len(out)} entries; at most {MAX_ASSISTED}")
    if problems:
        raise Refused(problems)
    return out


def normalize_notes(notes):
    if notes is None:
        return ""
    if not isinstance(notes, str) or len(notes) > MAX_NOTES:
        raise Refused([f"notes must be a string of at most {MAX_NOTES} characters"])
    return notes.strip()


def normalize_date(submitted_at):
    if not isinstance(submitted_at, str) or not DATE_RE.fullmatch(submitted_at):
        raise Refused([f"submitted_at {submitted_at!r} must be an ISO date YYYY-MM-DD "
                       "(or YYYY-MM-DDTHH:MM:SSZ)"])
    try:
        datetime.date.fromisoformat(submitted_at[:10])
    except ValueError:
        raise Refused([f"submitted_at {submitted_at!r} is not a calendar date"])
    return submitted_at


# ---------------------------------------------------------------------------
# tasks (pure)
# ---------------------------------------------------------------------------

def scoring_point(task):
    return {k: int(v) for k, v in task["scoring"]["params"].items()}


def effective_depth_budget(task):
    """The depth budget the board ranks under: the task's optional
    `leaderboard.depth_budget` (a ranking-only, "soft" budget) and/or its
    `scoring.depth_budget` (the checker's hard gate), the smaller one; None
    if neither is set."""
    vals = [v for v in ((task.get("leaderboard") or {}).get("depth_budget"),
                        (task.get("scoring") or {}).get("depth_budget")) if v is not None]
    return min(vals) if vals else None


def is_clocked_task(task):
    """Whether `task` (a task.json) is of a CLOCKED_KINDS kind."""
    return isinstance(task, dict) and task.get("kind") in CLOCKED_KINDS


def task_flow(task):
    """The scoring flow of `task`'s kind (FLOW_FILES): "seq" for a clocked kind, else "comb"."""
    return SEQ_FLOW if is_clocked_task(task) else COMB_FLOW


def record_flow(rec):
    """The flow a record says it was scored under: its `checker.flow`, "comb" when it names none (every
    combinational record, and every record made before the clocked format)."""
    c = rec.get("checker") if isinstance(rec, dict) else None
    return c.get("flow", COMB_FLOW) if isinstance(c, dict) else COMB_FLOW


def point_text(params):
    """A point as check.py names it ({"N": 3} -> "N=3"; check/envelope.py `point_str`), "default" for a
    parameterless top (the clocked check's name for it, check/postsynth.py `run_clocked`)."""
    return ",".join(f"{k}={v}" for k, v in params.items()) or "default"


def clocked_points(task):
    """The points of a clocked task's post-synthesis check, in check.py's order (`score_clocked`): the scoring point
    first unless the task's `postsynth.points` lists it, then those points; each {param: int}."""
    sp = scoring_point(task)
    pts = [{k: int(v) for k, v in p.items()} for p in ((task.get("postsynth") or {}).get("points") or [])]
    return ([] if sp in pts else [sp]) + pts


def clocked_seeds(task):
    """The seeds the clocked check runs per point: task.json `postsynth.seeds`, else the checker's default."""
    return (task.get("postsynth") or {}).get("seeds", CLOCKED_SEEDS_DEFAULT)


def task_leaderboard_problems(task):
    """Schema problems of the optional `leaderboard` field of a task.json."""
    lb = task.get("leaderboard")
    if lb is None:
        return []
    if not isinstance(lb, dict):
        return ["`leaderboard` must be an object"]
    problems = []
    for k, v in lb.items():
        if k.startswith("_"):
            continue
        if k != "depth_budget":
            problems.append(f"`leaderboard` has the unknown key {k!r} (known: depth_budget)")
        elif v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 1):
            problems.append("`leaderboard.depth_budget` must be a positive integer or null")
    return problems


# ---------------------------------------------------------------------------
# acceptance and record building (pure)
# ---------------------------------------------------------------------------

def _get(d, *path, default=None):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def record_mode(ps):
    """The post-synthesis mode of a `postsynth` object (a check result's stage
    or a record's): its `mode`, "full" when it has none (a checker from before
    the light mode existed ran only the full check)."""
    return ps.get("mode", "full") if isinstance(ps, dict) else "full"


def acceptance_problems(res, task, sv_sha256, postsynth="full"):
    """Why `res` (check.py's result JSON) does not entitle the submission whose
    .sv has sha256 `sv_sha256` to a record for `task`. Empty list: it does.
    `postsynth` is the mode the record was asked for: a result whose
    post-synthesis check ran LIGHT is acceptable only for "light" (an official
    record needs the full check). Besides the verdict of every stage: the run
    built the trusted modules itself (`stages.trusted`), the solution stage ran
    under the task's own CPU limit and was not stopped, and check.py does not
    report the check INCOMPLETE (`incomplete`)."""
    if not isinstance(res, dict):
        return ["the check result is not a JSON object"]
    p = []
    if res.get("unproved_ok") or res.get("stage") == "unproved":
        p.append("this is the result of a `check.py --unproved` run: it checked no proof (its exit status 0 says "
                 "the design is admissible), and only a run with the Lean file can be recorded")
    if ("banlist_lifted" in res or res.get("lifted_ok") or res.get("stage") == "lifted"
            or _get(res, "stages", "banlist", "lifted") is not None):
        p.append("this is the result of a `check.py --lift-banlist` run: the task's operator banlist was lifted "
                 "(banned operator: proved, not an entry), so it can never be recorded")
    # the banlist stage checked every operator the task bans (a lifted run checks fewer, whatever its keys say)
    checked = _get(res, "stages", "banlist", "operators")
    want = (task.get("banlist") or {}).get("operators") or []
    if isinstance(checked, list) and any(op not in checked for op in want):
        p.append("the banlist stage did not check every operator the task bans (stages.banlist.operators "
                 f"{checked!r}, the task's {want!r}): the banlist was lifted, and such a result is never recorded")
    if res.get("accepted") is not True:
        p.append(f"check.py did not accept the submission (accepted={res.get('accepted')!r}, "
                 f"stage {res.get('stage')!r})")
    if res.get("stage") != "done":
        p.append(f"the check stopped at stage {res.get('stage')!r}, not `done`")
    if res.get("errors"):
        p.append("the check reports errors: " + str(res["errors"][0])[:200])
    if res.get("task") != task.get("name"):
        p.append(f"the check result is for task {res.get('task')!r}, not {task.get('name')!r}")
    if _get(res, "stages", "source", "sha256") != sv_sha256:
        p.append("the check result is not about this .sv (stages.source.sha256 differs from "
                 "the sha256 of the submitted file)")
    if _get(res, "stages", "source", "findings"):
        p.append("the source gate reported findings")
    if not SHA_RE.fullmatch(str(_get(res, "stages", "source", "canonical_sha256", default=""))):
        p.append("the result has no canonical text hash (stages.source.canonical_sha256)")
    sc = res.get("score")
    if not (isinstance(sc, dict) and isinstance(sc.get("area_mge"), int)
            and isinstance(sc.get("depth"), int) and isinstance(sc.get("gates"), dict)):
        p.append("the result has no score (a check run with --no-score cannot be recorded)")
    else:
        if sc.get("params") != scoring_point(task):
            p.append(f"scored at {sc.get('params')}, not at the task's scoring point "
                     f"{scoring_point(task)}")
        budget = _get(task, "scoring", "depth_budget")
        if budget is not None and sc["depth"] > budget:
            p.append(f"depth {sc['depth']} exceeds the task's depth budget {budget}")
    if _get(res, "stages", "score", "gated") is not True:
        p.append("the score is not gated (an ungated score is not an svGolf score)")
    if not is_clocked_task(task) and (_get(res, "stages", "score", "flow", default=COMB_FLOW) != COMB_FLOW
                                      or (isinstance(sc, dict) and any(k in sc for k in CLOCKED_SCORE_KEYS))):
        p.append("the result carries the clocked flow's score, and a combinational task is scored by the "
                 "combinational flow (score/svgolf.ys, ge.json)")
    ps = _get(res, "stages", "postsynth")
    if is_clocked_task(task):
        p += clocked_acceptance_problems(res, task, postsynth)
    elif not (isinstance(ps, dict) and isinstance(ps.get("vectors"), int)
              and ps["vectors"] > 0 and ps.get("mismatches") == 0):
        p.append("the post-synthesis check did not pass (no `stages.postsynth` record with "
                 "mismatches 0: a result of an older checker, or a run without scoring)")
    elif record_mode(ps) not in POSTSYNTH_MODES:
        p.append(f"stages.postsynth.mode {record_mode(ps)!r} is neither 'light' nor 'full'")
    elif record_mode(ps) == "light" and postsynth != "light":
        p.append("the post-synthesis check ran in LIGHT mode (a subset of the vectors, for local "
                 "feedback): an official record needs the full check. Rerun check.py with "
                 "--postsynth full (or SVGOLF_POSTSYNTH=full), or record it as a light record "
                 "with `add --postsynth light`")
    comp = _get(res, "stages", "comparator", "result")
    allowed = set(task.get("allowed_axioms", ["propext", "Classical.choice", "Quot.sound"]))
    if not (isinstance(comp, dict) and comp.get("accepted") is True
            and isinstance(comp.get("axioms"), list)):
        p.append("the comparator did not accept (no `stages.comparator.result`)")
    else:
        extra = sorted(set(comp["axioms"]) - allowed)
        if extra:
            p.append(f"axioms outside the task's allowed set: {extra}")
    if _get(res, "stages", "solution", "exit") != 0:
        p.append("the solution stage did not succeed")
    # the board's own kernel check: the run built the trusted modules itself (else the comparator checked the goal
    # against whatever statement module was on disk), and the solution stage's own verdict is the task's limit's
    trusted = _get(res, "stages", "trusted")
    if not (isinstance(trusted, dict) and trusted.get("exit") == 0):
        p.append("the result has no `stages.trusted` with exit 0: the check did not build the trusted modules "
                 "(`check.py --no-trusted-build`), so its comparator checked the goal against whatever statement "
                 "module was on disk")
    sol = _get(res, "stages", "solution")
    if isinstance(sol, dict):
        limit = task.get("time_limit_s", 600)
        if sol.get("time_limit_s") != limit:
            p.append(f"the proof was checked under a time limit of {sol.get('time_limit_s')!r} s, not the task's "
                     f"{limit} CPU s (`check.py --time-limit`, or a checker from before the limit was recorded)")
        if sol.get("time_limit_counts") not in (None, "cpu"):
            p.append(f"the solution stage's limit counted {sol.get('time_limit_counts')!r}, not CPU seconds")
        cpu = sol.get("cpu_seconds")
        if isinstance(cpu, (int, float)) and isinstance(limit, (int, float)) and cpu > limit:
            p.append(f"the solution stage used {cpu} CPU s, over the task's {limit} s limit")
        if sol.get("stopped_by"):
            p.append(f"the solution stage was stopped at its {sol['stopped_by']} limit")
    # check.py's own completeness verdict (`incomplete_reasons`): a light check is acceptable only for a light record
    for why in res.get("incomplete") or []:
        if postsynth == "light" and str(why).startswith("the post-synthesis check ran LIGHT"):
            continue
        p.append("check.py reports the check INCOMPLETE: " + str(why)[:300])
    if res.get("complete") is False and not res.get("incomplete"):
        p.append("check.py reports the check INCOMPLETE")
    integ = _get(res, "stages", "integrity")
    if not isinstance(integ, dict) or integ.get("changed") or integ.get("changed_by_end"):
        p.append("the integrity stage is missing or reports changed files")
    if _get(res, "stages", "leanchecker", "exit") != 0:
        p.append("the leanchecker stage did not succeed")
    p += ppa_acceptance_problems(res)
    return p


def ppa_acceptance_problems(res):
    """Why the `ppa` object of a check result cannot enter a record. A result WITHOUT the key
    (a checker from before the columns, or `--ppa off`) is acceptable: its record has no PPA
    columns. A result that carries the key must carry a well-formed object, and an unavailable
    one (`{"available": false, "reason": ...}`) only if the run was `--ppa require`: under `auto`
    the pinned liberty may merely have been absent on that machine, and an official record is
    never the record of a missing file. (Under `require` an unavailable object is a design the
    pinned flow cannot weigh, with the loud reason: recorded as it is.)"""
    if "ppa" not in res:
        return []
    block = res["ppa"]
    bad = validate_ppa(block)
    if bad:
        return ["the result's `ppa` object is malformed: " + "; ".join(bad)]
    if block.get("available") is False and _get(res, "stages", "ppa", "mode") != "require":
        return ["the PPA columns were not computed (" + str(block.get("reason"))[:200] + "): an "
                "official record needs `check.py --ppa require` (fetch the pinned liberty with "
                "`python3.12 score/ppa.py --fetch-liberty`); a record WITHOUT the columns comes "
                "from a result made with `--ppa off`"]
    return []


def _isint(v, least=0):
    return isinstance(v, int) and not isinstance(v, bool) and v >= least


def _zero(v):
    """`v` is the integer 0 (not False, not 0.0)."""
    return _isint(v) and v == 0


def clocked_acceptance_problems(res, task, postsynth="full"):
    """Why the clocked half of `res` does not entitle a submission to a record for `task`, a task of a CLOCKED_KINDS
    kind (the clocked record format, decided 2026-11-07); [] when it does. The clocked flow scored it
    (`stages.score.flow` "seq") with the clocked score (check.py `score_clocked`: CLOCKED_SCORE_KEYS), and
    `stages.postsynth.points` holds EVERY point of the task (`clocked_points`) once, each of the task's kind, in full
    mode (light only for a light record), with every seed of the task (`clocked_seeds`: seeds 0 to S-1, each with its
    cycles and the count its kind's check makes, CLOCKED_SEED_UNIT), 0 mismatches, its netlist's sha256 and its
    latency: the point's own `lat p` from the result's `latency_at` (F8, decided 2026-11-08: check.py has the kernel
    evaluate the proved latency function at every point; the scoring point's is the declared n), or the declared n at
    every point for a result without `latency_at` (an older checker); the stage's `netlist_sha256` is the scoring
    point's, the netlist the `ppa` block weighed."""
    p = []
    sc = res.get("score") if isinstance(res.get("score"), dict) else {}
    if _get(res, "stages", "score", "flow") != SEQ_FLOW:
        p.append(f"a {task.get('kind')} task is scored by the clocked flow (score/svgolf_seq.ys, ge_seq.json): the "
                 f"result's stages.score.flow is {_get(res, 'stages', 'score', 'flow')!r}, not 'seq'")
    if sc and not all(k in sc for k in CLOCKED_SCORE_KEYS):
        p.append(f"a {task.get('kind')} task's score is the clocked one (check.py `score_clocked`): the result's score "
                 f"lacks {[k for k in CLOCKED_SCORE_KEYS if k not in sc]}")
    ps = _get(res, "stages", "postsynth")
    pts = ps.get("points") if isinstance(ps, dict) else None
    if not (isinstance(pts, list) and pts and all(isinstance(x, dict) for x in pts)):
        return p + ["the clocked post-synthesis check did not pass: the result has no `stages.postsynth.points` (a "
                    "result of an older checker, or a run without scoring)"]
    want = [point_text(q) for q in clocked_points(task)]
    got = [x.get("point") for x in pts]
    missing = [w for w in want if w not in got]
    if missing:
        p.append(f"the clocked post-synthesis check did not run at every point of the task: {missing} missing (the "
                 f"task's points are {want})")
    extra = sorted({str(g) for g in got if g not in want})
    if extra:
        p.append(f"the clocked post-synthesis check ran at points the task does not list: {extra}")
    twice = sorted({str(g) for g in got if got.count(g) > 1})
    if twice:
        p.append(f"the clocked post-synthesis check lists the points {twice} more than once")
    seeds, unit = clocked_seeds(task), CLOCKED_SEED_UNIT.get(task.get("kind"))
    latency = res.get("latency")
    # F8 (decided 2026-11-08): a latency kind's every point is checked against its OWN latency, the kernel's `lat p`
    # (check.py `latency_at`, the scoring point's the declared n); a result without `latency_at` (an older checker)
    # used the declared n at every point
    lat_at = res.get("latency_at")
    if latency is not None and lat_at is not None:
        if not (isinstance(lat_at, dict) and sorted(lat_at) == sorted(want)
                and all(_isint(v, 1) for v in lat_at.values())):
            p.append(f"the result's latency_at {lat_at!r} does not give a latency for each clocked point {want}")
            lat_at = {}
        elif lat_at.get(point_text(scoring_point(task))) != latency:
            p.append(f"latency_at gives the scoring point {lat_at.get(point_text(scoring_point(task)))!r}, not the "
                     f"declared {latency!r}")
    for x in pts:
        at = f"stages.postsynth.points[{x.get('point')!r}]"
        if x.get("kind") != task.get("kind"):
            p.append(f"{at} is a check of the kind {x.get('kind')!r}, not the task's {task.get('kind')!r}")
        if not _zero(x.get("mismatches")) or x.get("report"):
            p.append(f"{at} did not pass: mismatches {x.get('mismatches')!r}")
        if x.get("mode") not in POSTSYNTH_MODES:
            p.append(f"{at}.mode {x.get('mode')!r} is neither 'light' nor 'full'")
        elif x["mode"] == "light" and postsynth != "light":
            p.append(f"{at} ran in LIGHT mode (local feedback): an official record needs the full check at every "
                     "point. Rerun check.py with --postsynth full, or record it as a light record with `add "
                     "--postsynth light`")
        if not SHA_RE.fullmatch(str(x.get("netlist_sha256", ""))):
            p.append(f"{at} has no netlist sha256")
        want_lat = latency if latency is None or lat_at is None else lat_at.get(x.get("point"))
        if x.get("latency") != want_lat:
            p.append(f"{at} checked the latency {x.get('latency')!r}, not the point's {want_lat!r}")
        ss = x.get("seeds")
        ran = ([s.get("seed") for s in ss] if isinstance(ss, list) and all(isinstance(s, dict) for s in ss)
               else None)
        if ran != list(range(seeds)):
            p.append(f"{at} did not run every seed of the task: seeds {ran if ran is not None else ss!r}, not the "
                     f"task's 0 to {seeds - 1}")
            continue
        for s in ss:
            if not _isint(s.get("cycles"), 1):
                p.append(f"{at} seed {s.get('seed')} does not record its cycles")
            if unit is not None and unit not in s:
                p.append(f"{at} seed {s.get('seed')} does not record its {unit}")
    if p:
        return p
    first = pts[got.index(point_text(scoring_point(task)))]       # the scoring point's check
    if ps.get("netlist_sha256") != first["netlist_sha256"]:
        p.append("stages.postsynth.netlist_sha256 is not the netlist checked at the scoring point")
    pb = res.get("ppa")
    if isinstance(pb, dict) and pb.get("available") is True and pb.get("netlist_sha256") != ps.get("netlist_sha256"):
        p.append("the `ppa` block weighed another netlist (ppa.netlist_sha256) than the one checked at the scoring "
                 "point (stages.postsynth.netlist_sha256)")
    if _isint(sc.get("cycles"), 1) and sc["cycles"] != (latency or 1):
        p.append(f"score.cycles {sc['cycles']} is not the declared latency {latency!r} (1 when none is declared)")
    return p


def clocked_postsynth_record(task, ps):
    """The `postsynth` of a clocked record, from the result's `stages.postsynth` (`clocked_acceptance_problems` passed
    it): `mode` ("light" if one point ran light, else "full"), `mismatches` (0), `netlist_sha256` (the scored netlist,
    the scoring point's) and `points`, in `clocked_points` order: each with `point` (check.py's name), `params`,
    `mode`, `mismatches`, `netlist_sha256`, `latency` and `seeds`, each seed's `seed` and `cycles`, its `segments`
    (react-family) or `transactions` (tx-family, stream-family) as a count (CLOCKED_SEED_UNIT; a seq-family seed counts
    neither), and `reset_cycles`, `salted`, `seed_sha256` and, since F5 (2026-11-07), the power-ups' draws
    `netlist_randseed` (Verilator's randSeed) and `lssv_start` (`zeros` or ls-sv's `seed:<k>`) where the check
    recorded them. Timings are not kept (they are not a fact about the design)."""
    order = {point_text(q): (k, q) for k, q in enumerate(clocked_points(task))}
    points = []
    for x in sorted(ps["points"], key=lambda x: order[x["point"]][0]):
        seeds = []
        for s in x["seeds"]:
            e = {"seed": s["seed"], "cycles": s["cycles"]}
            for k in ("reset_cycles", "salted", "seed_sha256", "netlist_randseed", "lssv_start"):
                if k in s:
                    e[k] = s[k]
            for k in ("segments", "transactions"):
                if k in s:
                    e[k] = len(s[k]) if isinstance(s[k], list) else s[k]
            seeds.append(e)
        points.append({"point": x["point"], "params": dict(order[x["point"]][1]), "mode": x["mode"],
                       "mismatches": x["mismatches"], "netlist_sha256": x["netlist_sha256"],
                       "latency": x.get("latency"), "seeds": seeds})
    return {"mode": "light" if any(q["mode"] == "light" for q in points) else "full", "mismatches": 0,
            "netlist_sha256": ps["netlist_sha256"], "points": points}


def build_record(task, res, *, player, assisted_by, notes, submitted_at, sv_name, sv_bytes,
                 lean_name, lean_bytes, environment, postsynth="full"):
    """The record of one accepted submission. Pure: everything it records is an
    argument. `task` is the task's task.json, `res` check.py's result JSON,
    `environment` {svgolf_revision, lean_toolchain, files} as `collect_environment`
    returns it. `postsynth` is the mode the record was asked for ("full", or
    "light" to allow a light record). Raises Refused (all problems at once) if the
    submission is not accepted or a human-supplied field is malformed."""
    problems = []
    try:
        player = normalize_player(player)
    except Refused as e:
        problems += e.problems
    try:
        assisted = normalize_assisted_by(assisted_by)
    except Refused as e:
        problems += e.problems
    try:
        notes = normalize_notes(notes)
    except Refused as e:
        problems += e.problems
    try:
        submitted_at = normalize_date(submitted_at)
    except Refused as e:
        problems += e.problems
    sv_sha, lean_sha = sha256_bytes(sv_bytes), sha256_bytes(lean_bytes)
    if postsynth not in POSTSYNTH_MODES:
        problems.append(f"postsynth {postsynth!r} is neither 'light' nor 'full'")
    problems += acceptance_problems(res, task, sv_sha, postsynth)
    try:
        lean_text = lean_bytes.decode("utf-8")
    except UnicodeDecodeError:
        lean_text = ""
        problems.append("the .lean file is not UTF-8")
    if problems:
        raise Refused(problems)

    st, sc = res["stages"], res["score"]
    imports = _get(st, "imports", "imports")
    if not isinstance(imports, list):
        imports = lean_imports(lean_text)
    ps, comp = st["postsynth"], st["comparator"]["result"]
    clocked = is_clocked_task(task)
    if clocked:
        # the Verilator of the clocked check: the scoring point's
        first = point_text(scoring_point(task))
        verilator = next(x.get("verilator") for x in ps["points"] if x["point"] == first)
    else:
        verilator = ps.get("verilator")
    rec = {
        "schema": SCHEMA,
        "task": task["name"],
        "player": player,
        "assisted_by": assisted,
        "submitted_at": submitted_at,
        "files": {"sv": {"name": os.path.basename(sv_name), "sha256": sv_sha},
                  "lean": {"name": os.path.basename(lean_name), "sha256": lean_sha}},
        "canonical_sha256": st["source"]["canonical_sha256"],
        "score": {
            "area_mge": sc["area_mge"],
            "area_ge": round(sc["area_mge"] / 1000, 3),
            "depth": sc["depth"],
            "num_gates": sc.get("num_gates", sum(sc["gates"].values())),
            "gates": dict(sorted(sc["gates"].items())),
            "top": _get(st, "score", "top", default=task.get("top")),
            "scoring_point": dict(sorted(sc["params"].items())),
            "rtlil_sha256": _get(st, "score", "rtlil_sha256"),
        },
        "checker": {
            "svgolf_revision": environment.get("svgolf_revision"),
            "lean_surfaces_revision": _get(st, "extract", "lean_surfaces"),
            "lean_toolchain": environment.get("lean_toolchain"),
            "yosys": _get(st, "score", "yosys_version"),
            "verilator": verilator,
            "extractor_sha256": _get(st, "extract", "extractor_sha256"),
            "canon_script_sha256": _get(st, "score", "canon_script_sha256"),
            "script_sha256": _get(st, "score", "script_sha256"),
            "ge_table_sha256": _get(st, "score", "ge_table_sha256"),
            "files": dict(sorted((environment.get("files") or {}).items())),
        },
        "proof": {
            "axioms": sorted(comp["axioms"]),
            "build_seconds": _get(st, "solution", "seconds"),
            "lines": lean_code_lines(lean_text),
            "imports": list(imports),
            "tactics": lean_tactics(lean_text),
            "uses_comb_view": any(m.startswith("LeanModels.Sv.CombView") for m in imports),
            "uses_comb_eq": any(m.startswith("LeanModels.Sv.CombEq") for m in imports),
        },
        "postsynth": (clocked_postsynth_record(task, ps) if clocked else
                      {"point": ps.get("point"), "vectors": ps["vectors"],
                       "mismatches": ps["mismatches"], "salted": bool(ps.get("salted")),
                       "seed": ps.get("seed"), "mode": record_mode(ps),
                       "full_vectors": ps.get("full_vectors", ps["vectors"])}),
        "notes": notes,
    }
    if res.get("ppa") is not None:
        rec[PPA_KEY] = copy.deepcopy(res["ppa"])
    if clocked:
        # a clocked result's ranked score (check.py `score_clocked`): validate_record holds it to the `ppa` block; and
        # the record names the flow of its kind (a combinational record names none: it stays as it was)
        rec["score"].update({k: sc[k] for k in CLOCKED_SCORE_KEYS + ("ffs",) if k in sc})
        rec["checker"]["flow"] = SEQ_FLOW
    if isinstance(environment.get("statement"), dict) and environment["statement"]:
        rec["checker"]["statement"] = dict(sorted(environment["statement"].items()))
    rec["record_hash"] = compute_record_hash(rec)
    bad = validate_record(rec)
    if bad:
        raise Refused(["the built record is invalid: " + "; ".join(bad)])
    return rec


# ---------------------------------------------------------------------------
# record validation (pure)
# ---------------------------------------------------------------------------

_TOP_KEYS = {"schema", "task", "player", "assisted_by", "submitted_at", "files",
             "canonical_sha256", "score", "checker", "proof", "postsynth", "notes",
             "record_hash"}
_OPTIONAL_KEYS = {PPA_KEY, "remade"}   # additive: `ppa` absent in every record made before the PPA columns, `remade`
                                       # present only in a record `remake` made (decided 2026-11-16)


def validate_ppa(block):
    """Structural problems of a `ppa` object (a check result's, or a record's); [] if it is
    well-formed. Two shapes: `{"available": false, "reason": "..."}` (the pinned flow could not
    weigh the design, or the liberty was absent), or the columns of score/ppa.py with
    `available: true`. Internal arithmetic is checked (area in um^2 is area_e4um2 / 10^4, the
    histogram sums to the cell count); consistency with the record's own score is
    `ppa_score_problems`'s. Unknown extra keys are allowed (additive evolution is what
    `ppa_version` is for)."""
    if not isinstance(block, dict):
        return ["ppa must be an object"]
    avail = block.get("available")
    if avail is True and PPA_MAPPED_KEY in block:
        bad = validate_mapped(block[PPA_MAPPED_KEY])
        if bad:
            return bad
    if avail is False:
        extra = sorted(set(block) - {"available", "reason"})
        ok = isinstance(block.get("reason"), str) and block["reason"] and not extra
        return [] if ok else ["an unavailable ppa object is exactly {available: false, reason: "
                              "<non-empty text>}"]
    if avail is not True:
        return ["ppa.available must be true or false"]
    p = []

    def isint(v):
        return isinstance(v, int) and not isinstance(v, bool) and v >= 0

    for k in ("area_e4um2_sky130", "delay_ps_sky130", "unit_depth", "cells_sky130"):
        if not isint(block.get(k)):
            p.append(f"ppa.{k} must be a non-negative integer")
    for k in ("liberty_sha256", "ppa_pins_sha256", "ppa_script_sha256", "netlist_sha256"):
        if not (isinstance(block.get(k), str) and SHA_RE.fullmatch(block[k])):
            p.append(f"ppa.{k} must be a sha256 hex digest")
    if not (isinstance(block.get("ppa_version"), str) and block["ppa_version"]):
        p.append("ppa.ppa_version must be a non-empty string")
    if not isinstance(block.get("constants"), bool):
        p.append("ppa.constants must be a boolean")
    hist = block.get("cell_hist_sky130")
    if not (isinstance(hist, dict) and all(isinstance(k, str) and isint(v) for k, v in hist.items())):
        p.append("ppa.cell_hist_sky130 must map cell names to counts")
    elif isint(block.get("cells_sky130")) and sum(hist.values()) != block["cells_sky130"]:
        p.append("ppa.cells_sky130 is not the sum of ppa.cell_hist_sky130")
    if isint(block.get("area_e4um2_sky130")) and block.get("area_um2_sky130") != \
            block["area_e4um2_sky130"] / 10000:
        p.append("ppa.area_um2_sky130 is not area_e4um2_sky130 / 10000")
    return p


def validate_mapped(m):
    """Structural problems of a `ppa.mapped` object (flow A1'): `{"available": false, "reason": "..."}` or the columns of
    score/ppa.py's `mapped_columns` with `available: true`; [] if well-formed. Internal arithmetic is checked (area in um^2 is
    area_e4um2 / 10^4, the histogram sums to the cell count, the buffer and inverter counts are those of the histogram);
    consistency with the record's own score is `ppa_score_problems`'s. Unknown extra keys are allowed."""
    if not isinstance(m, dict):
        return ["ppa.mapped must be an object"]
    if m.get("available") is False:
        ok = isinstance(m.get("reason"), str) and m["reason"] and not (set(m) - {"available", "reason"})
        return [] if ok else ["an unavailable ppa.mapped is exactly {available: false, reason: <non-empty text>}"]
    if m.get("available") is not True:
        return ["ppa.mapped.available must be true or false"]
    p = []

    def isint(v):
        return isinstance(v, int) and not isinstance(v, bool) and v >= 0

    for k in ("area_e4um2_sky130_mapped_v1", "mapped_delay_sky130_v1", "mapped_cells_sky130_v1", "mapped_levels_sky130_v1",
              "mapped_buffers_sky130_v1", "mapped_inverters_sky130_v1"):
        if not isint(m.get(k)):
            p.append(f"ppa.mapped.{k} must be a non-negative integer")
    for k in ("liberty_sha256", "ppa_pins_sha256", "ppa_mapped_pins_sha256", "ppa_mapped_script_sha256",
              "ppa_script_sha256", "rtlil_sha256", "netlist_sha256"):
        if not (isinstance(m.get(k), str) and SHA_RE.fullmatch(m[k])):
            p.append(f"ppa.mapped.{k} must be a sha256 hex digest")
    for k in ("ppa_mapped_version", "yosys_version"):
        if not (isinstance(m.get(k), str) and m[k]):
            p.append(f"ppa.mapped.{k} must be a non-empty text")
    if not (m.get("abc_version") is None or isinstance(m.get("abc_version"), str)):
        p.append("ppa.mapped.abc_version must be a text or null")
    if not isinstance(m.get("constants"), bool):
        p.append("ppa.mapped.constants must be a boolean")
    hist = m.get("mapped_cell_hist_sky130_v1")
    if not (isinstance(hist, dict) and all(isinstance(k, str) and isint(v) for k, v in hist.items())):
        p.append("ppa.mapped.mapped_cell_hist_sky130_v1 must map cell names to counts")
    else:
        if isint(m.get("mapped_cells_sky130_v1")) and sum(hist.values()) != m["mapped_cells_sky130_v1"]:
            p.append("ppa.mapped.mapped_cells_sky130_v1 is not the sum of mapped_cell_hist_sky130_v1")
        bufs = sum(n for c, n in hist.items() if c.startswith(("buf_", "bufbuf_", "bufinv_")))
        invs = sum(n for c, n in hist.items() if c.startswith("inv_"))
        if (m.get("mapped_buffers_sky130_v1"), m.get("mapped_inverters_sky130_v1")) != (bufs, invs):
            p.append("ppa.mapped buffer and inverter counts are not those of the histogram")
    if isint(m.get("area_e4um2_sky130_mapped_v1")) and m.get("area_um2_sky130_mapped_v1") != \
            m["area_e4um2_sky130_mapped_v1"] / 10000:
        p.append("ppa.mapped.area_um2_sky130_mapped_v1 is not area_e4um2_sky130_mapped_v1 / 10000")
    eq = m.get("equivalence")
    if not (isinstance(eq, dict) and isint(eq.get("vectors")) and eq["vectors"] > 0):
        p.append("ppa.mapped.equivalence must record the number of vectors the mapped netlist was compared on")
    return p


def ppa_score_problems(rec):
    """The `ppa` columns of a record against the record's OWN score, which they must agree
    with exactly (the scorer's `ltp -noff` depth is the weighed netlist's unit depth; its gate
    count is the weighed cell count, plus the one tie cell when a constant is priced; under the
    buffering repair of sky130_a0_v2, `repair.cells_before` plus the repair's buffers and tie
    cells). [] when the record has no numeric `ppa` block."""
    b = rec.get(PPA_KEY)
    if not (isinstance(b, dict) and b.get("available") is True):
        return []
    p = []
    sc = rec.get("score", {})
    if b.get("unit_depth") != sc.get("depth"):
        p.append(f"ppa.unit_depth {b.get('unit_depth')!r} is not score.depth {sc.get('depth')!r}")
    rep = b.get("repair")
    if isinstance(rep, dict) and rep.get("method") == "buffer_trees_v1":
        # sky130_a0_v2 (buffering only): the scored gates, plus the repair's buffers and tie cells, nothing resized
        if rep.get("cells_before") != sc.get("num_gates"):
            p.append(f"ppa.repair.cells_before {rep.get('cells_before')!r} is not score.num_gates {sc.get('num_gates')!r}")
        want = sum(x for x in (rep.get("cells_before"), rep.get("buffers"), rep.get("tie_cells")) if isinstance(x, int))
        if b.get("cells_sky130") != want:
            p.append(f"ppa.cells_sky130 {b.get('cells_sky130')!r} is not repair.cells_before + buffers + tie_cells = {want}")
    else:
        want = sc.get("num_gates", 0) + (1 if b.get("constants") else 0)
        if b.get("cells_sky130") != want:
            p.append(f"ppa.cells_sky130 {b.get('cells_sky130')!r} is not score.num_gates"
                     + (" + 1 (the priced tie cell)" if b.get("constants") else "") + f" = {want}")
    m = b.get(PPA_MAPPED_KEY)
    if isinstance(m, dict) and m.get("available") is True and sc.get("rtlil_sha256") \
            and m.get("rtlil_sha256") != sc["rtlil_sha256"]:
        p.append("ppa.mapped.rtlil_sha256 is not the canonical RTLIL the score was computed from "
                 "(score.rtlil_sha256): the mapping did not read this design")
    return p


def validate_record(rec):
    """Structural problems of a record (types, shapes, internal consistency);
    [] if it is well-formed. Does not look at files or recompute the hash."""
    if not isinstance(rec, dict):
        return ["the record is not a JSON object"]
    p = []
    if rec.get("schema") != SCHEMA:
        p.append(f"schema {rec.get('schema')!r} is not {SCHEMA!r}")
    unknown = sorted(set(rec) - _TOP_KEYS - _OPTIONAL_KEYS)
    missing = sorted(_TOP_KEYS - set(rec))
    if unknown:
        p.append(f"unknown keys {unknown}")
    if missing:
        p.append(f"missing keys {missing}")
    if missing:
        return p

    def need(cond, msg):
        if not cond:
            p.append(msg)

    need(isinstance(rec["task"], str) and rec["task"], "task must be a non-empty string")
    need(isinstance(rec["player"], str) and PLAYER_RE.fullmatch(rec["player"]),
         "player is not a valid handle")
    need(isinstance(rec["assisted_by"], list)
         and all(isinstance(x, str) and x and len(x) <= MAX_ASSIST_LEN for x in rec["assisted_by"]),
         "assisted_by must be a list of non-empty strings")
    need(isinstance(rec["submitted_at"], str) and DATE_RE.fullmatch(rec["submitted_at"]),
         "submitted_at must be an ISO date")
    need(isinstance(rec["notes"], str), "notes must be a string")
    need(isinstance(rec["canonical_sha256"], str) and SHA_RE.fullmatch(rec["canonical_sha256"]),
         "canonical_sha256 must be a sha256 hex digest")
    need(isinstance(rec["record_hash"], str) and SHA_RE.fullmatch(rec["record_hash"]),
         "record_hash must be a sha256 hex digest")
    f = rec["files"]
    if isinstance(f, dict) and set(f) == {"sv", "lean"}:
        for k in ("sv", "lean"):
            e = f[k]
            need(isinstance(e, dict) and set(e) == {"name", "sha256"}
                 and isinstance(e["name"], str) and e["name"]
                 and isinstance(e["sha256"], str) and SHA_RE.fullmatch(e["sha256"]),
                 f"files.{k} must be {{name, sha256}}")
    else:
        p.append("files must be {sv, lean}")
    s = rec["score"]
    if isinstance(s, dict):
        ints = all(isinstance(s.get(k), int) and not isinstance(s.get(k), bool) and s[k] >= 0
                   for k in ("area_mge", "depth", "num_gates"))
        need(ints, "score.area_mge, depth and num_gates must be non-negative integers")
        need(isinstance(s.get("gates"), dict) and all(isinstance(v, int) and v >= 0
                                                       for v in s["gates"].values()),
             "score.gates must map gate types to counts")
        need(isinstance(s.get("scoring_point"), dict), "score.scoring_point must be an object")
        if ints:
            need(s.get("area_ge") == round(s["area_mge"] / 1000, 3),
                 "score.area_ge is not area_mge / 1000")
            if isinstance(s.get("gates"), dict):
                need(sum(s["gates"].values()) == s["num_gates"],
                     "score.num_gates is not the sum of score.gates")
    else:
        p.append("score must be an object")
    c = rec["checker"]
    if isinstance(c, dict):
        for k in ("canon_script_sha256", "script_sha256", "ge_table_sha256"):
            need(isinstance(c.get(k), str) and SHA_RE.fullmatch(c[k]),
                 f"checker.{k} must be a sha256 hex digest")
        need(isinstance(c.get("yosys"), str) and c["yosys"], "checker.yosys must be a string")
        need(isinstance(c.get("files"), dict), "checker.files must be an object")
        need(c.get("flow", SEQ_FLOW) == SEQ_FLOW,
             "checker.flow must be 'seq' (a clocked record) or absent (a combinational one)")
        st = c.get("statement")
        need(st is None or (isinstance(st, dict) and st and all(
            isinstance(f, str) and f.endswith(".lean") and isinstance(h, str) and SHA_RE.fullmatch(h)
            for f, h in st.items())),
             "checker.statement must map the trusted statement files (svgolf/-relative .lean paths) to their sha256, "
             "or be absent (a record made before 2026-11-07)")
    else:
        p.append("checker must be an object")
    clocked = record_flow(rec) == SEQ_FLOW
    pr = rec["proof"]
    if isinstance(pr, dict):
        need(isinstance(pr.get("axioms"), list) and pr["axioms"] == sorted(pr["axioms"]),
             "proof.axioms must be a sorted list")
        need(isinstance(pr.get("lines"), int) and pr["lines"] >= 0,
             "proof.lines must be a non-negative integer")
        need(isinstance(pr.get("imports"), list), "proof.imports must be a list")
        need(isinstance(pr.get("tactics"), list), "proof.tactics must be a list")
        need(isinstance(pr.get("uses_comb_view"), bool) and isinstance(pr.get("uses_comb_eq"), bool),
             "proof.uses_comb_view / uses_comb_eq must be booleans")
    else:
        p.append("proof must be an object")
    ps = rec["postsynth"]
    if clocked:
        p += clocked_postsynth_problems(rec)
    else:
        need(isinstance(ps, dict) and ps.get("mismatches") == 0 and isinstance(ps.get("vectors"), int),
             "postsynth must record vectors and mismatches 0")
    if isinstance(ps, dict) and not clocked:
        need(record_mode(ps) in POSTSYNTH_MODES, "postsynth.mode must be 'light' or 'full'")
        need(ps.get("full_vectors") is None or (isinstance(ps["full_vectors"], int)
                                                and not isinstance(ps["full_vectors"], bool)
                                                and ps["full_vectors"] >= 0),
             "postsynth.full_vectors must be a non-negative integer")
        need("points" not in ps, "postsynth.points is the post-synthesis check of a clocked record (checker.flow "
             "'seq')")
    if PPA_KEY in rec:
        bad = validate_ppa(rec[PPA_KEY])
        p += bad
        if not bad:
            p += ppa_score_problems(rec)
    if clocked or (isinstance(s, dict) and any(k in s for k in CLOCKED_SCORE_KEYS)):
        p += clocked_score_problems(rec)
        need(clocked, "a clocked score (score.time_ps = cycles x period_ps) is the score of a record of the clocked "
             "flow (checker.flow 'seq')")
    if REMADE_KEY in rec:
        p += remade_problems(rec)
    return p


_CLOCKED_PS_KEYS = {"mode", "mismatches", "netlist_sha256", "points"}
_CLOCKED_POINT_KEYS = {"point", "params", "mode", "mismatches", "netlist_sha256", "latency", "seeds"}
_CLOCKED_SEED_KEYS = {"seed", "cycles", "reset_cycles", "salted", "seed_sha256", "segments", "transactions",
                      "netlist_randseed", "lssv_start"}
LSSV_START_RE = re.compile(r"zeros|seed:\d{1,20}")


def clocked_postsynth_problems(rec):
    """Structural problems of a clocked record's `postsynth` (`clocked_postsynth_record`'s shape), and its agreement
    with the record's own score and `ppa` block: the points are distinct, each named after its params, passed (0
    mismatches) with its seeds 0 to n-1; the top-level mode is "light" exactly when a point ran light; one point is the
    scoring point, and its netlist is `postsynth.netlist_sha256`, the netlist the `ppa` block weighed; the scoring
    point used the latency `score.cycles` counts (1 when none is declared), and the points declare a latency all or
    none (F8, 2026-11-08: another point's is its own `lat p`, which only the kernel gives: acceptance holds it to the
    result's `latency_at`, `verify --full` to a fresh check's). Whether the points and seeds are the TASK's is
    acceptance (`clocked_acceptance_problems`), which needs the task.json. [] when well-formed."""
    ps = rec.get("postsynth")
    if not isinstance(ps, dict):
        return ["postsynth must be an object"]
    p = []
    extra = sorted(set(ps) - _CLOCKED_PS_KEYS)
    if extra:
        p.append(f"a clocked record's postsynth has the unknown keys {extra}")
    if not _zero(ps.get("mismatches")):
        p.append("postsynth.mismatches must be 0")
    if ps.get("mode") not in POSTSYNTH_MODES:
        p.append("postsynth.mode must be 'light' or 'full'")
    if not SHA_RE.fullmatch(str(ps.get("netlist_sha256", ""))):
        p.append("postsynth.netlist_sha256 must be a sha256 hex digest")
    pts = ps.get("points")
    if not (isinstance(pts, list) and pts and all(isinstance(x, dict) for x in pts)):
        return p + ["a clocked record's postsynth.points must be a non-empty list of points"]
    for k, x in enumerate(pts):
        at = f"postsynth.points[{k}]"
        if set(x) != _CLOCKED_POINT_KEYS:
            p.append(f"{at} must have exactly the keys {sorted(_CLOCKED_POINT_KEYS)}")
            continue
        params = x["params"]
        if not (isinstance(params, dict) and all(isinstance(n, str) and isinstance(v, int) and not isinstance(v, bool)
                                                 for n, v in params.items())):
            p.append(f"{at}.params must map parameter names to integers")
            continue
        # the same name=value pairs in any order: check.py names a point in the task's parameter order (N, W, AccW),
        # and a stored record's params come back in sorted key order (the file is written with sorted keys)
        if sorted(str(x["point"]).split(",")) != sorted(point_text(params).split(",")):
            p.append(f"{at}.point {x['point']!r} is not the name of its params {params}")
        if x["mode"] not in POSTSYNTH_MODES:
            p.append(f"{at}.mode must be 'light' or 'full'")
        if not _zero(x["mismatches"]):
            p.append(f"{at}.mismatches must be 0")
        if not SHA_RE.fullmatch(str(x["netlist_sha256"])):
            p.append(f"{at}.netlist_sha256 must be a sha256 hex digest")
        if not (x["latency"] is None or _isint(x["latency"], 1)):
            p.append(f"{at}.latency must be a positive integer or null")
        seeds = x["seeds"]
        if not (isinstance(seeds, list) and seeds and all(isinstance(s, dict) for s in seeds)):
            p.append(f"{at}.seeds must be a non-empty list of seeds")
            continue
        if [s.get("seed") for s in seeds] != list(range(len(seeds))):
            p.append(f"{at}.seeds must be the seeds 0 to {len(seeds) - 1}, in order")
        for s in seeds:
            sat = f"{at}.seeds[{s.get('seed')!r}]"
            extra = sorted(set(s) - _CLOCKED_SEED_KEYS)
            if extra:
                p.append(f"{sat} has the unknown keys {extra}")
            if not _isint(s.get("cycles"), 1):
                p.append(f"{sat}.cycles must be a positive integer")
            counts = [c for c in ("segments", "transactions") if c in s]
            if len(counts) > 1 or (counts and not _isint(s[counts[0]])):
                p.append(f"{sat} counts at most one of segments, transactions (a non-negative integer)")
            if "reset_cycles" in s and not _isint(s["reset_cycles"]):
                p.append(f"{sat}.reset_cycles must be a non-negative integer")
            if "salted" in s and not isinstance(s["salted"], bool):
                p.append(f"{sat}.salted must be a boolean")
            if "seed_sha256" in s and not SHA_RE.fullmatch(str(s["seed_sha256"])):
                p.append(f"{sat}.seed_sha256 must be a sha256 hex digest")
            if "netlist_randseed" in s and not (_isint(s["netlist_randseed"], 1) and s["netlist_randseed"] < 2 ** 31):
                p.append(f"{sat}.netlist_randseed must be an integer in 1 .. 2^31 - 1 (Verilator's randSeed)")
            if "lssv_start" in s and not (isinstance(s["lssv_start"], str) and LSSV_START_RE.fullmatch(s["lssv_start"])):
                p.append(f"{sat}.lssv_start must be `zeros` or `seed:<k>` (ls-sv's power-up)")
    if p:
        return p
    names = [x["point"] for x in pts]
    if len(set(names)) != len(names):
        p.append(f"postsynth.points lists a point twice: {names}")
    if ps["mode"] != ("light" if any(x["mode"] == "light" for x in pts) else "full"):
        p.append("postsynth.mode must be 'light' exactly when one of its points ran light")
    sc = rec.get("score") if isinstance(rec.get("score"), dict) else {}
    at_sp = [x for x in pts if x["params"] == sc.get("scoring_point")]
    if not at_sp:
        p.append("postsynth.points has no check at the scoring point (score.scoring_point)")
    elif at_sp[0]["netlist_sha256"] != ps["netlist_sha256"]:
        p.append("postsynth.netlist_sha256 is not the netlist checked at the scoring point")
    b = rec.get(PPA_KEY)
    if isinstance(b, dict) and b.get("available") is True and b.get("netlist_sha256") != ps["netlist_sha256"]:
        p.append("ppa.netlist_sha256 is not postsynth.netlist_sha256: the sky130 columns weighed another netlist than "
                 "the one checked at the scoring point")
    if _isint(sc.get("cycles"), 1):
        # F8 (2026-11-08): the scoring point's latency is the score's cycles; another point's is its own `lat p`
        off = [x["point"] for x in pts if x["params"] == sc.get("scoring_point") and (x["latency"] or 1) != sc["cycles"]]
        if off:
            p.append(f"score.cycles {sc['cycles']} is not the latency the check used at {off} (1 when none is "
                     "declared)")
    if len({x["latency"] is None for x in pts}) > 1:
        p.append("postsynth.points declare a latency at some points and none at others: "
                 + ", ".join(f"{x['point']}: {x['latency']!r}" for x in pts))
    return p


# a clocked check result's ranked score (check.py `score_clocked`, C7): the sky130 area with the flops, and
# time_ps = cycles x period_ps, the register-to-register period of the `ppa` block
CLOCKED_SCORE_KEYS = ("area_um2", "period_ps", "cycles", "time_ps")


def clocked_score_problems(rec):
    """A clocked record's `score.area_um2`, `period_ps`, `cycles` and `time_ps` (the time the board ranks)
    against its own `ppa` block, which they must agree with exactly: the area is the block's `area_um2_sky130`,
    the period its `delay_ps_sky130` and the time cycles x period. [] when they agree."""
    s, b = rec.get("score") or {}, rec.get(PPA_KEY)
    if not all(k in s for k in CLOCKED_SCORE_KEYS):
        return [f"a clocked score has all of {', '.join(CLOCKED_SCORE_KEYS)} (score has "
                f"{', '.join(k for k in CLOCKED_SCORE_KEYS if k in s)})"]
    if not (isinstance(b, dict) and b.get("available") is True):
        return ["a clocked score is the sky130 one: the record needs its numeric `ppa` block"]
    p = []
    for k in ("period_ps", "cycles", "time_ps"):
        if not (isinstance(s[k], int) and not isinstance(s[k], bool) and s[k] >= (1 if k == "cycles" else 0)):
            p.append(f"score.{k} must be a{' positive' if k == 'cycles' else ' non-negative'} integer")
    if p:
        return p
    if s["period_ps"] != b.get("delay_ps_sky130"):
        p.append(f"score.period_ps {s['period_ps']} is not ppa.delay_ps_sky130 {b.get('delay_ps_sky130')!r}")
    if s["time_ps"] != s["cycles"] * s["period_ps"]:
        p.append(f"score.time_ps {s['time_ps']} is not cycles x period_ps = {s['cycles'] * s['period_ps']}")
    if s["area_um2"] != b.get("area_um2_sky130"):
        p.append(f"score.area_um2 {s['area_um2']!r} is not ppa.area_um2_sky130 {b.get('area_um2_sky130')!r}")
    return p


# ---------------------------------------------------------------------------
# ranking: area x time, the board; the Pareto frontier and layers (pure)
# ---------------------------------------------------------------------------

# The ranked axes (decided 11/03: sky130 A0' is the ranked metric), the two factors of the ONE ranked number,
# area x time (decided 2026-11-05; `combined.py`): the board orders by their product (`score_key`), and their
# Pareto frontier and layers are an exploration view. Both "lower is better", both exact integers: the A0'
# area in 1e-4 um^2 (`ppa.area_e4um2_sky130`) and the time in ps, which is the critical-path delay of a
# combinational design (`ppa.delay_ps_sky130`) and cycles x the register-to-register period of a clocked
# one (`score.time_ps`, check.py's clocked score). Area in GE (`score.area_mge`) and depth (`score.depth`)
# are extra columns; they rank nothing.
RANKED_AXES = ("area_um2_sky130", "time_ps")
RANKED_BY = "area_x_time"


def ranked_columns(rec, pdk=DEFAULT_PDK, asap7=None, asap7pnr=None, pnr_identity=None, task=None):
    """{area_e4um2, time_ps, cycles, period_ps} of a record's ranked score, or None if it has no numeric
    `ppa` block (a record made before the columns, or of a design the pinned flow could not weigh).
    `cycles` and `period_ps` are None for a combinational record. With `pdk` "asap7": {area_e5um2, time_ps, cycles,
    period_ps} from the record's entry in `asap7` (the task's leaderboard/asap7/<task>.json, `load_asap7`), or None
    without one (`asap7_columns`). With `pdk` "asap7pnr" (the routed course): the same keys from the record's BOUND
    entry in `asap7pnr` (leaderboard/asap7pnr/<task>.json, `load_asap7pnr`; `asap7pnr_columns`, under `task`), else
    None."""
    if pdk == "asap7":
        return asap7_columns(rec, asap7)
    if pdk == "asap7pnr":
        return asap7pnr_columns(rec, asap7, asap7pnr, pins=pnr_identity, task=task)
    b = rec.get(PPA_KEY)
    if not (isinstance(b, dict) and b.get("available") is True):
        return None
    s = rec.get("score") or {}
    if "time_ps" in s:          # a clocked record: cycles x period (validate_record checks it against the block)
        return {"area_e4um2": b.get("area_e4um2_sky130"), "time_ps": s["time_ps"], "cycles": s.get("cycles"),
                "period_ps": s.get("period_ps")}
    return {"area_e4um2": b.get("area_e4um2_sky130"), "time_ps": b.get("delay_ps_sky130"), "cycles": None,
            "period_ps": None}


def row_of(rec, pdk=DEFAULT_PDK, asap7=None, asap7pnr=None, pnr_identity=None, task=None):
    """The flat row the ranking works on: the ranked number (`exact`, area x time in 1e-4 um^2 x ps, and
    `um2ns`, the same in the display unit um^2 x ns; `combined.of_record`), its two factors (`area_e4um2`,
    `time_ps`), all None without sky130 columns, and the extra columns (`area_mge`, `depth`, ...). With `pdk` "asap7"
    (the ASAP7 view; `asap7` the task's table, `load_asap7`): the ASAP7 factors instead, `area_e5um2` (1e-5 um^2, the
    library's own unit) in place of `area_e4um2`, `exact` in 1e-5 um^2 x ps, and `pdk: "asap7"` (`row_area`). With
    `pdk` "asap7pnr" (the routed course; `asap7pnr` the task's routed table, `pnr_identity` the course pins, `task` the
    task): the same on the routed columns of an entry BOUND under the full rule (`asap7pnr_columns`), all None
    otherwise (and without `task`), and `pdk: "asap7pnr"`."""
    if pdk in A7_UNIT_PDKS:
        ranked = (asap7_columns(rec, asap7) if pdk == "asap7"
                  else asap7pnr_columns(rec, asap7, asap7pnr, pins=pnr_identity, task=task))
        cols = ranked or {"area_e5um2": None, "time_ps": None, "cycles": None, "period_ps": None}
        exact = combined.exact(cols["area_e5um2"], cols["time_ps"]) if ranked else None
        um2ns = combined.um2ns(exact, pdk)
        cols = dict(cols, pdk=pdk)
    else:
        ranked = ranked_columns(rec)
        cols = ranked or {"area_e4um2": None, "time_ps": None, "cycles": None, "period_ps": None}
        exact = combined.of_record(rec) if ranked else None
        um2ns = combined.um2ns(exact)
    return {"record_hash": rec["record_hash"], "task": rec["task"], "player": rec["player"],
            "assisted_by": list(rec["assisted_by"]), "exact": exact, "um2ns": um2ns, **cols,
            "area_mge": rec["score"]["area_mge"], "depth": rec["score"]["depth"],
            "proof_lines": rec["proof"]["lines"], "submitted_at": rec["submitted_at"],
            "postsynth": record_mode(rec["postsynth"])}


def row_pdk(r):
    """The library a row's ranked columns are of: "asap7" for a row of the ASAP7 view, "asap7pnr" for one of the
    routed course, else sky130."""
    return r.get("pdk") or DEFAULT_PDK


def row_area(r):
    """A row's area in its library's integer unit: `area_e4um2` (sky130) or `area_e5um2` (asap7, asap7pnr)."""
    return r.get("area_e5um2") if row_pdk(r) in A7_UNIT_PDKS else r.get("area_e4um2")


def has_ranked_columns(r):
    """A row carries both ranked numbers (a record without sky130 columns does not: it is not ranked)."""
    return all(isinstance(v, int) and not isinstance(v, bool) for v in (row_area(r), r.get("time_ps")))


def score_key(r):
    """The board's order (decided 2026-11-05: area x time is the one ranked number), the site's
    (site/build.py `score_key`): area x time (`exact`), then area in GE, then depth, then the earlier
    date first, then record hash, so equal scores are ordered the same way on every machine and on the
    site. A row without the ranked number sorts after every row with it."""
    return (r["exact"] is None, r["exact"] or 0, r["area_mge"], r["depth"], r["submitted_at"], r["record_hash"])


def row_key(r):
    """The order of the Pareto views (exploration; the board orders by `score_key`): sky130 area, then
    time, then the earlier date first (on a tie in both the earlier record stands), then player, then
    record hash (so equal scores are ordered the same way on every machine). A row
    without the sky130 columns sorts after every row with them, by area in GE then
    depth."""
    if not has_ranked_columns(r):
        return (1, r["area_mge"], r["depth"], r["submitted_at"], r["player"], r["record_hash"])
    return (0, row_area(r), r["time_ps"], r["submitted_at"], r["player"], r["record_hash"])


def dominates(a, b):
    """`a` beats `b`: no worse on both ranked axes (sky130 area, time; the ASAP7 view's on its rows) and strictly
    better on one. Equal scores do not dominate each other (ties are kept)."""
    aa, ba = row_area(a), row_area(b)
    return (aa <= ba and a["time_ps"] <= b["time_ps"]
            and (aa < ba or a["time_ps"] < b["time_ps"]))


def pareto_layers(rows):
    """Non-dominated sorting (exploration: the board ranks by area x time): layer 1 is the Pareto
    frontier, layer 2 the frontier of the rest, and so on. Each layer is in `row_key` order. Every
    row carries the ranked columns (`has_ranked_columns`)."""
    remaining, layers = sorted(rows, key=row_key), []
    while remaining:
        front = [r for r in remaining if not any(dominates(o, r) for o in remaining)]
        assert front, "dominance must be a strict partial order"
        layers.append(front)
        gone = {id(r) for r in front}
        remaining = [r for r in remaining if id(r) not in gone]
    return layers


def pareto(rows):
    """The (sky130 area, time) Pareto frontier of `rows`: non-dominated rows,
    ties kept, in `row_key` order."""
    layers = pareto_layers(rows)
    return layers[0] if layers else []


def flow_of(rec):
    """The flow a record was scored under: the flow's name (`record_flow`: "comb" or "seq"), Yosys's version line
    and the hashes of canon.ys and of the flow's script and GE table (FLOW_FILES)."""
    c = rec["checker"]
    return {"flow": record_flow(rec), "yosys": c.get("yosys"), "canon_script_sha256": c.get("canon_script_sha256"),
            "script_sha256": c.get("script_sha256"), "ge_table_sha256": c.get("ge_table_sha256")}


def kind_flow_mismatch(rec, task):
    """Why `rec` is not of the flow of `task`'s kind (a combinational record on a clocked task's board, or the
    reverse: a task whose kind changed), or None. A record is compared only with the current flow of its own kind."""
    want, got = task_flow(task), record_flow(rec)
    if got == want:
        return None
    return (f"scored under the {got} flow, and a {task.get('kind') or 'combinational'} task is scored under the "
            f"{want} flow ({', '.join(FLOW_FILES[want])})")


def flow_mismatch(rec_flow, flow):
    """The keys in which a record's flow differs from `flow` (the current one);
    keys `flow` leaves None are not compared."""
    return sorted(k for k, v in flow.items() if v is not None and rec_flow.get(k) != v)


def _competition_ranks(rows):
    """The ranks of `rows` (in `score_key` order) by area x time, equal scores sharing a rank (1, 1, 3, ...),
    as on the site."""
    ranks, prev, rank = [], None, 0
    for i, r in enumerate(rows):
        if r["exact"] != prev:
            rank, prev = i + 1, r["exact"]
        ranks.append(rank)
    return ranks


def unranked_reason(rec, task, *, flow=None, identity=None, input_drive=None, statement=None, pdk=DEFAULT_PDK,
                    asap7=None, asap7_identity=None, asap7pnr=None, pnr_identity=None):
    """Why `rec` is not ranked on `task`'s board, or None if it is. Pure. In order: scored at another
    point; a LIGHT post-synthesis check (incomplete: never ranked); scored under another flow than the one of the
    task's kind (`kind_flow_mismatch`); checked under another flow than `flow` (given: the current flow of the task's
    kind, `current_flow(svgolf, task_flow(task))`); no sky130 columns (a record made before them: not
    ranked until it is backfilled, i.e. checked again) or columns that were not computed; columns of
    another `ppa_version`/liberty/pins than `identity` (given); weighed under another input drive than
    the task's `input_drive` (given); checked under another trusted statement than `statement` (given: the task's
    `current_statement`), or before records named theirs (`statement_mismatch`). The ASAP7 view (`pdk` "asap7"): the
    same up to the flow, then the ASAP7 columns instead of the sky130 ones (`asap7_mismatch` against `asap7`, the
    task's table, and `asap7_identity`, `asap7_identity()`; `identity` and `input_drive` are not used). The routed
    course (`pdk` "asap7pnr"): the same up to the flow, then the record's routed entry must be bound
    (`asap7pnr_mismatch` against `asap7`, `asap7pnr` and the course pins `pnr_identity`, `asap7pnr_identity()`)."""
    point = scoring_point(task)
    if rec["score"]["scoring_point"] != point:
        return f"scored at {rec['score']['scoring_point']}, not at {point}"
    if statement is not None and statement_mismatch(rec, statement):
        return statement_mismatch(rec, statement)
    if record_mode(rec.get("postsynth")) == "light":
        return ("its post-synthesis check ran LIGHT (a subset of the vectors): an incomplete check, which never "
                "ranks (a light record is for local use)")
    if kind_flow_mismatch(rec, task):
        return kind_flow_mismatch(rec, task)
    if flow is not None and flow_mismatch(flow_of(rec), flow):
        return "checked under another flow (" + ", ".join(flow_mismatch(flow_of(rec), flow)) + " differ)"
    if pdk == "asap7":
        return asap7_mismatch(rec, task, asap7, identity=asap7_identity, flow=flow)
    if pdk == "asap7pnr":
        return asap7pnr_mismatch(rec, task, asap7, asap7pnr, a7_identity=asap7_identity, pins=pnr_identity, flow=flow)
    b = rec.get(PPA_KEY)
    if b is None:
        return ("no sky130 columns (a record made before them): not ranked until it is backfilled "
                "(checked again, which records them)")
    if not (isinstance(b, dict) and b.get("available") is True):
        return "the sky130 columns were not computed: " + str((b or {}).get("reason", "?"))[:120]
    row = row_of(rec)
    if not has_ranked_columns(row) or row["exact"] is None:
        return "the sky130 columns lack a ranked number"
    if identity is not None and any(b.get(k) != identity.get(k) for k in PPA_IDENTITY):
        return ("sky130 columns computed under another version ("
                + ", ".join(k for k in PPA_IDENTITY if b.get(k) != identity.get(k)) + " differ)")
    return ppa_drive_mismatch(b, input_drive)


def build_board(task, records, *, flow=None, unassisted=False, identity=None, input_drive=None, statement=None,
                pdk=DEFAULT_PDK, asap7=None, asap7_identity=None, asap7pnr=None, pnr_identity=None):
    """The board of one task, ranked by area x time (decided 2026-11-05: the one ranked number,
    `combined.py`; the product of RANKED_AXES, the sky130 A0' area and time). With `pdk` "asap7" (the ASAP7 view,
    decided 2026-11-09): the same board on the ASAP7 columns (`asap7`, the task's table, `load_asap7`; `asap7_identity`,
    `asap7_identity()`), its rows carrying `area_e5um2` (`row_of`), its `ranked_axes` ASAP7_RANKED_AXES. With `pdk`
    "asap7pnr" (the routed course): the same on the routed columns (`asap7pnr`, the task's routed table,
    `load_asap7pnr`, bound through `asap7`; `pnr_identity`, `asap7pnr_identity()`), its `ranked_axes`
    ASAP7PNR_RANKED_AXES; a record without a bound routed entry is unranked with the reason. `records` are
    its records (others are ignored); `flow`, if given, is the current pinned flow OF THE TASK'S KIND
    (`current_flow(svgolf, task_flow(task))`: {flow, yosys, canon_script_sha256, script_sha256,
    ge_table_sha256}; a key it lacks is not compared); `identity` (`ppa_identity()`) and
    `input_drive` (`ppa_setup_now(task)["input_drive"]`), if given, are what the sky130 columns must
    have been computed under. A record that is not comparable (`unranked_reason`: another point, flow,
    PPA identity or input drive, or no sky130 columns) is listed as `unranked` with the reason instead
    of ranked. With `unassisted`, only records with an empty `assisted_by` are considered.

    `ranking` is the board: the ranked rows in `score_key` order, each with its `rank` (equal area x
    time shares a rank: 1, 1, 3, as on the site) and its `layer`, the Pareto layer of (area, time) it is
    on (exploration: layer 1 is the frontier, 2 the frontier of the rest, ...). `frontier` and
    `dominated` are the same rows by layer (layer 1, then the rest by layer; `row_key` order within one),
    the exploration view `pareto` prints."""
    point = scoring_point(task)
    budget = effective_depth_budget(task)
    ranked, unranked = [], []
    for rec in sorted((r for r in records if r["task"] == task["name"]),
                      key=lambda r: score_key(row_of(r, pdk, asap7, asap7pnr, pnr_identity, task=task))):
        if unassisted and rec["assisted_by"]:
            continue
        row = row_of(rec, pdk, asap7, asap7pnr, pnr_identity, task=task)
        why = unranked_reason(rec, task, flow=flow, identity=identity, input_drive=input_drive, statement=statement,
                              pdk=pdk, asap7=asap7, asap7_identity=asap7_identity, asap7pnr=asap7pnr,
                              pnr_identity=pnr_identity)
        if why:
            unranked.append(dict(row, reason=why))
        else:
            ranked.append(row)
    layers = pareto_layers(ranked)
    for k, layer in enumerate(layers, 1):
        for r in layer:
            r["layer"] = k
    ranking = sorted(ranked, key=score_key)
    for r, k in zip(ranking, _competition_ranks(ranking)):
        r["rank"] = k
        r["over_budget"] = budget is not None and r["depth"] > budget
    a7 = pdk in A7_UNIT_PDKS
    board = {"task": task["name"], "title": task.get("title", ""), "scoring_point": point, "pdk": pdk,
             "ranked_by": RANKED_BY,
             "ranked_axes": list(ASAP7PNR_RANKED_AXES if pdk == "asap7pnr" else ASAP7_RANKED_AXES if a7
                                 else RANKED_AXES),
             "unit": combined.UNIT_ASCII,
             "depth_budget": budget, "flow_checked": flow is not None,
             "ppa_identity": asap7_identity if a7 else identity,
             "input_drive": ((asap7 or {}).get("identity") or {}).get("input_drive") if a7 else input_drive,
             "statement_checked": statement is not None,
             **({"pnr_identity": pnr_identity} if pdk == "asap7pnr" else {}),
             "ranking": [dict(r) for r in ranking],
             "frontier": [dict(r) for r in (layers[0] if layers else [])],
             "dominated": [dict(r) for layer in layers[1:] for r in layer],
             "budget_ranking": None, "unranked": unranked,
             "unassisted_only": bool(unassisted)}
    if budget is not None:
        within = [r for r in ranking if not r["over_budget"]]
        over = [r for r in ranking if r["over_budget"]]
        board["budget_ranking"] = (
            [dict(r, rank=k) for r, k in zip(within, _competition_ranks(within))]
            + [dict(r, rank=None) for r in over])
    return board


def par_of(task, records, *, flow=None, identity=None, input_drive=None, names=None,
           reference_player=REFERENCE_PLAYER, statement=None, pdk=DEFAULT_PDK, asap7=None, asap7_identity=None,
           asap7pnr=None, pnr_identity=None):
    """PAR of `task`, the bar to beat: the reference player's record of par's design (`names`: design sha256 ->
    (index, stem), `par_names`: the one design leaderboard/par.json names, decided 2026-11-12) that ranks under `flow`,
    `identity` and `input_drive` (`unranked_reason`, as on the board), with its area x time (leaderboard/combined.py:
    the ONE ranked number); None when there is none. Pure. Two records of that design (two proofs of it) have the same
    product; a tie goes to the index `names` gives, then to `row_key`. Returns the record's row plus `name` (the
    stem `names` gives), `exact` (in 1e-4 um^2 x ps) and `um2ns` (the display unit). With `pdk` "asap7": par of the
    ASAP7 view, by the ASAP7 product (`exact` in 1e-5 um^2 x ps; `unranked_reason`'s ASAP7 rule); with "asap7pnr", par of
    the routed course: the same design's routed product, None while it has no bound routed entry. Only a design in
    `names` counts: a record of the reference player of any other design is never par, and without `names` there is
    none."""
    names = names or {}
    best = None
    for rec in records:
        if rec.get("task") != task["name"] or rec.get("player") != reference_player:
            continue
        if _get(rec, "files", "sv", "sha256") not in names:
            continue
        if unranked_reason(rec, task, flow=flow, identity=identity, input_drive=input_drive, statement=statement,
                           pdk=pdk, asap7=asap7, asap7_identity=asap7_identity, asap7pnr=asap7pnr,
                           pnr_identity=pnr_identity):
            continue
        row = row_of(rec, pdk, asap7, asap7pnr, pnr_identity, task=task)
        exact = row["exact"]
        if exact is None:
            continue
        idx, stem = names[rec["files"]["sv"]["sha256"]]
        key = (exact, idx, row_key(row))
        if best is None or key < best[0]:
            name = stem
            best = (key, dict(row, name=name, exact=exact, um2ns=row["um2ns"]))
    return best[1] if best else None


def fmt_par(par):
    """A par row as one line of text: '`mul_tree_h`: 8563.2000 um^2 x 5992 ps = 51311.23 um2*ns (record
    `0123456789ab`)'."""
    return (f"`{par['name']}`: {fmt_area(par)} um^2 x {fmt_time(par)} ps = {fmt_adp(par)} "
            f"{combined.UNIT_ASCII} (record `{par['record_hash'][:12]}`)")


# ---------------------------------------------------------------------------
# rendering (pure)
# ---------------------------------------------------------------------------

def fmt_ge(mge):
    """Milli-GE as exact decimal GE text: 112000 -> '112.000'."""
    sign, mge = ("-", -mge) if mge < 0 else ("", mge)
    return f"{sign}{mge // 1000}.{mge % 1000:03d}"


def md_escape(s):
    """Free text safe inside a Markdown table cell."""
    s = " ".join(s.split())
    for ch in "\\|`*_<>[]":
        s = s.replace(ch, "\\" + ch)
    return s


LIGHT_NOTE = ("Rows marked `light` were checked with the light post-synthesis check (a subset "
              "of the vectors, local feedback): an incomplete check, which never ranks; the others with the "
              "full check.")


def _record_cell(row):
    """The record column: the hash prefix, and `light` after it for a record
    whose post-synthesis check ran in light mode."""
    return f"`{row['record_hash'][:12]}`" + (" light" if row.get("postsynth") == "light" else "")


def _has_light(board):
    rows = board["ranking"] + (board["budget_ranking"] or []) + board["unranked"]
    return any(r.get("postsynth") == "light" for r in rows)


def _assist_cell(row):
    return md_escape("; ".join(row["assisted_by"])) if row["assisted_by"] else "none"


def _md_table(header, aligns, rows):
    out = ["| " + " | ".join(header) + " |",
           "|" + "|".join({"l": "---", "r": "--:"}[a] for a in aligns) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


def fmt_um2(e4):
    """1e-4 um^2 as exact decimal um^2 text ('460.4416'); '-' for None."""
    return "-" if e4 is None else _fmt_e4(e4)


def fmt_um2_e5(e5):
    """1e-5 um^2 (the ASAP7 columns' unit) as exact decimal um^2 text ('6.99840'); '-' for None."""
    return "-" if e5 is None else f"{e5 // 100000}.{e5 % 100000:05d}"


def fmt_area(r):
    """A row's area as exact decimal um^2 text, in its library's unit (`row_area`); '-' without it."""
    return fmt_um2_e5(r.get("area_e5um2")) if row_pdk(r) in A7_UNIT_PDKS else fmt_um2(r.get("area_e4um2"))


def fmt_time(r):
    """A row's ranked time as text: the delay in ps ('2611'), or for a clocked record the time and how it is
    made ('42784 (4 x 10696)'); '-' without sky130 columns."""
    if r.get("time_ps") is None:
        return "-"
    if r.get("cycles") is not None:
        return f"{r['time_ps']} ({r['cycles']} x {r['period_ps']})"
    return str(r["time_ps"])


def fmt_adp(r):
    """A row's ranked number, area x time in um^2 x ns, as text ('12022.21', as `fmt_par` and check.py's
    headline print it); '-' without it."""
    if r.get("exact") is None:
        return "-"
    v = combined.um2ns(r["exact"], row_pdk(r))
    return f"{v:.2f}" if row_pdk(r) not in A7_UNIT_PDKS else f"{v:.4f}"   # ASAP7 scores are ~250x smaller: 4 decimals


ADP_HEAD = f"area x time ({combined.UNIT_ASCII})"
LAYER_NOTE = ("`layer` is the entry's Pareto layer of (area, time), an exploration column like area in GE and "
              "depth: layer 1 is the frontier (no other entry is at least as good on both and better on one), "
              "layer 2 the frontier of the rest, and so on. It ranks nothing.")


def render_markdown(board, level=2):
    """The board of one task as Markdown (headings at `level`)."""
    h = "#" * level
    budget = board["depth_budget"]
    lines = [f"{h} `{board['task']}`" + (f" - {md_escape(board['title'])}" if board["title"] else ""),
             ""]
    point = ", ".join(f"{k} = {v}" for k, v in board["scoring_point"].items()) or "fixed size"
    lines.append(f"Scoring point: {point}. Depth budget: "
                 + (f"depth <= {budget}" if budget is not None else "none")
                 + (f". Input drive: `{board['input_drive']}`" if board.get("input_drive") else "")
                 + (". Unassisted entries only" if board["unassisted_only"] else "") + ".")
    lines.append("")
    if board.get("pdk") == "asap7":
        lines += [ASAP7_BOARD_NOTE, ""]
    if board.get("pdk") == "asap7pnr":
        lines += [ASAP7PNR_BOARD_NOTE, ""]
    if "par" in board:          # (`_boards` sets it; a board built by `build_board` alone has no par line)
        lines += [par_line(board["par"]), ""]
    if not board["ranking"]:
        lines += ["No ranked records.", ""]
    else:
        header = ["#", "player", "assisted by", ADP_HEAD, "area (um^2)", "time (ps)", "layer", "area (GE)",
                  "depth", "proof lines", "date", "record"]
        aligns = ["r", "l", "l", "r", "r", "r", "r", "r", "r", "r", "l", "l"]
        if budget is not None:
            header.insert(9, "budget")
            aligns.insert(9, "l")
        trs = []
        for r in board["ranking"]:
            cells = [str(r["rank"]), md_escape(r["player"]), _assist_cell(r), fmt_adp(r),
                     fmt_area(r), fmt_time(r), str(r["layer"]), fmt_ge(r["area_mge"]),
                     str(r["depth"]), str(r["proof_lines"]), r["submitted_at"], _record_cell(r)]
            if budget is not None:
                cells.insert(9, "over" if r["over_budget"] else "ok")
            trs.append(cells)
        lines += [f"{h}# Ranked by area x time (lower is better; equal scores share a rank)", ""]
        lines += _md_table(header, aligns, trs) + ["", LAYER_NOTE, ""]
    if board["budget_ranking"] is not None:
        lines += [f"{h}# Best area x time under the depth budget (depth <= {budget})", ""]
        trs = [[("-" if r["rank"] is None else str(r["rank"])), md_escape(r["player"]),
                _assist_cell(r), fmt_adp(r), fmt_area(r), fmt_time(r), fmt_ge(r["area_mge"]),
                str(r["depth"]), "over budget" if r["rank"] is None else "ok", r["submitted_at"],
                _record_cell(r)] for r in board["budget_ranking"]]
        lines += _md_table(["rank", "player", "assisted by", ADP_HEAD, "area (um^2)", "time (ps)", "area (GE)",
                            "depth", "budget", "date", "record"],
                           ["r", "l", "l", "r", "r", "r", "r", "r", "l", "l", "l"], trs)
        lines.append("")
    if board["unranked"]:
        lines += [f"{h}# Not ranked", ""]
        trs = [[md_escape(r["player"]), fmt_area(r), fmt_time(r), fmt_ge(r["area_mge"]),
                str(r["depth"]), _record_cell(r), md_escape(r["reason"])] for r in board["unranked"]]
        lines += _md_table(["player", "area (um^2)", "time (ps)", "area (GE)", "depth", "record", "why"],
                           ["l", "r", "r", "r", "r", "l", "l"], trs) + [""]
    if _has_light(board):
        lines += [LIGHT_NOTE, ""]
    return "\n".join(lines)


def render_export(boards, pdk=DEFAULT_PDK):
    """All tasks' boards as one Markdown document (`pdk` "asap7": the boards of the ASAP7 view)."""
    parts = ["# svGolf leaderboard", "",
             "Generated by `leaderboard/leaderboard.py export` from the records under "
             "`leaderboard/data/`. Ranked by area x time (`leaderboard/combined.py`), lower is better: "
             "the sky130 A0' area in um^2 (`score/ppa.py`) times the time (the critical-path delay; on a "
             "clocked task, cycles x the clock period), in um^2 x ns. The Pareto layer of the two factors, "
             "area in GE and depth are extra columns; they rank nothing. A record without sky130 columns "
             "is not ranked until it is backfilled.", ""]
    if pdk == "asap7":
        parts = ["# svGolf leaderboard: the ASAP7 view", "",
                 "Generated by `leaderboard/leaderboard.py export --pdk asap7` from the records under "
                 "`leaderboard/data/` and their ASAP7 columns under `leaderboard/asap7/`. The same boards ranked by "
                 "area x time on the ASAP7 library instead of sky130 (a view a reader may choose; sky130 is the "
                 "default and the records' own columns).", ""]
    if pdk == "asap7pnr":
        parts = ["# svGolf leaderboard: the routed course, ASAP7 placed and routed", "",
                 "Generated by `leaderboard/leaderboard.py export --pdk asap7pnr` from the records under "
                 "`leaderboard/data/` and their routed results under `leaderboard/asap7pnr/`. The boards of the second "
                 "course, ranked by area x time of each design's ASAP7 netlist placed and routed; a record without a "
                 "bound routed result is not ranked here until its run is made.", ""]
    parts += [render_markdown(b, 2) for b in boards]
    return "\n".join(parts).rstrip("\n") + "\n"


def par_line(par):
    """The board's par line (`par`: `par_of`'s row, or None)."""
    if par is None:
        return (f"Par: none recorded (no record of `{REFERENCE_PLAYER}` ranks here; `leaderboard.py seed-references "
                "--task <task>` records par's design).")
    return ("Par, the task's par design (the simplest algorithm, leaderboard/par.json) by area x time (the ranked "
            "number; lower is better): " + fmt_par(par) + ".")


PARETO_EXPLORATION = "exploration: the board ranks area x time; # is the entry's rank there"
ADP_TEXT_HEAD = f"area x time {combined.UNIT_ASCII}"


def render_pareto_text(board):
    lines = []
    point = ", ".join(f"{k}={v}" for k, v in board["scoring_point"].items()) or "fixed size"
    lib = {"asap7": "ASAP7", "asap7pnr": "ASAP7 placed and routed"}.get(board.get("pdk"), "sky130")
    lines.append(f"{board['task']}: Pareto frontier of ({lib} area, time) at {point} "
                 f"({len(board['frontier'])} of {len(board['ranking'])} ranked records), {PARETO_EXPLORATION}")
    if "par" in board:
        lines.append("  " + par_line(board["par"]))
    if not board["frontier"]:
        lines.append("  (no ranked records)")
    else:
        heads = ("#", ADP_TEXT_HEAD, "area um^2", "time ps", "area GE", "depth")
        rows = [(str(r["rank"]), fmt_adp(r), fmt_area(r), fmt_time(r), fmt_ge(r["area_mge"]),
                 str(r["depth"]), r) for r in board["frontier"]]
        w = [max(len(head), *(len(x[k]) for x in rows)) for k, head in enumerate(heads)]
        lines.append("  " + " ".join(f"{head:>{n}}" for head, n in zip(heads, w))
                     + f"  {'player':<20} {'record':<12}  assisted by")
        for *cells, r in rows:
            lines.append("  " + " ".join(f"{c:>{n}}" for c, n in zip(cells, w))
                         + f"  {r['player']:<20} {r['record_hash'][:12]:<12}  "
                         + ("; ".join(r["assisted_by"]) or "none")
                         + ("  [light post-synthesis check]" if r.get("postsynth") == "light"
                            else ""))
    if board["unranked"]:
        lines.append(f"  not ranked ({len(board['unranked'])}):")
        for r in board["unranked"]:
            lines.append(f"    {r['record_hash'][:12]} {r['player']}: {r['reason']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# the n-dimensional Pareto view over chosen axes (opt-in: `pareto --axes ...`)
# ---------------------------------------------------------------------------
#
# Exploration, like the default `pareto` (the board ranks area x time, `score_key`, and nothing here changes
# it): `pareto` without `--axes` prints the frontier of RANKED_AXES (sky130 A0' area, time). With `--axes`
# the frontier is taken over the named axes only, for the records that carry all of them
# (`--axes area_um2_sky130,time_ps` is the default `pareto` frontier). Every axis is "lower is better"
# and an exact integer (areas in um^2 are compared as integers in 1e-4 um^2, the unit the columns are
# exact in); a record is on the frontier iff no other record is at least as good on every axis and
# strictly better on one (ties are kept, as in the default `pareto`).

def _fmt_e4(v):
    """1e-4 um^2 as exact decimal text: 4604416 -> '460.4416'."""
    return f"{v // 10000}.{v % 10000:04d}"


# axis name -> (where, key, formatter of the exact integer)
AXES = {
    "area_mge": ("score", "area_mge", fmt_ge),
    "depth": ("score", "depth", str),
    "area_um2_sky130": ("ppa", "area_e4um2_sky130", _fmt_e4),
    # the ranked time: the delay of a combinational record, cycles x period of a clocked one (`ranked_columns`)
    "time_ps": ("ppa", "time_ps", str),
    "delay_ps_sky130": ("ppa", "delay_ps_sky130", str),
    "unit_depth": ("ppa", "unit_depth", str),
    "cells_sky130": ("ppa", "cells_sky130", str),
    # flow A1' (the `ppa.mapped` sub-object): a real abc -liberty mapping, an unranked research column set
    "area_um2_sky130_mapped_v1": ("mapped", "area_e4um2_sky130_mapped_v1", _fmt_e4),
    "mapped_delay_sky130_v1": ("mapped", "mapped_delay_sky130_v1", str),
    "mapped_cells_sky130_v1": ("mapped", "mapped_cells_sky130_v1", str),
    "mapped_levels_sky130_v1": ("mapped", "mapped_levels_sky130_v1", str),
}


def parse_axes(text):
    """`--axes a,b,c` -> ["a", "b", "c"]; Refused on an unknown or repeated axis or an empty list."""
    names = [x.strip() for x in str(text).split(",") if x.strip()]
    problems = []
    unknown = [n for n in names if n not in AXES]
    if unknown:
        problems.append(f"unknown axes {unknown} (known: {', '.join(AXES)})")
    if len(set(names)) != len(names):
        problems.append("an axis is named twice")
    if not names:
        problems.append("--axes needs at least one axis")
    if problems:
        raise Refused(problems)
    return names


def axis_values(rec, axes):
    """{axis: exact integer} of a record, or None if it lacks one of them (a record made before the
    PPA columns, or whose design the pinned flow could not weigh)."""
    out = {}
    for a in axes:
        where, key, _ = AXES[a]
        block = rec.get(where) if where == "score" else rec.get(PPA_KEY)
        if where in ("ppa", "mapped") and not (isinstance(block, dict) and block.get("available") is True):
            return None
        if where == "mapped":
            block = block.get(PPA_MAPPED_KEY)
            if not (isinstance(block, dict) and block.get("available") is True):
                return None
        v = ((ranked_columns(rec) or {}).get("time_ps") if a == "time_ps"
             else block.get(key) if isinstance(block, dict) else None)
        if not isinstance(v, int) or isinstance(v, bool):
            return None
        out[a] = v
    return out


def dominates_on(a, b, axes):
    """`a` beats `b` on `axes`: no worse on every one, strictly better on one."""
    return (all(a["values"][x] <= b["values"][x] for x in axes)
            and any(a["values"][x] < b["values"][x] for x in axes))


def axes_key(r, axes):
    return tuple(r["values"][x] for x in axes) + (r["submitted_at"], r["player"], r["record_hash"])


def pareto_on(rows, axes):
    """The non-dominated rows over `axes` (each row carries `values`), ties kept, in `axes_key` order."""
    rows = sorted(rows, key=lambda r: axes_key(r, axes))
    return [r for r in rows if not any(dominates_on(o, r, axes) for o in rows)]


def ppa_identity(pins_path=PPA_PINS):
    """What a record's PPA columns must have been computed under to be comparable with the current
    ones: the pins file's ppa_version, its sha256 and the pinned liberty's sha256 (read from the
    pins file; no liberty and no ppa.py needed). None if the pins file cannot be read."""
    try:
        with open(pins_path, "rb") as fh:
            raw = fh.read()
        pins = json.loads(raw.decode("utf-8"))
        return {"ppa_version": pins["ppa_version"], "ppa_pins_sha256": sha256_bytes(raw),
                "liberty_sha256": pins["liberty"]["sha256"]}
    except (OSError, ValueError, KeyError):
        return None


def ppa_setup_now(task, pins_path=PPA_PINS):
    """The timing setup a record's `ppa.setup` must name to be comparable with columns computed now for `task`
    (sky130_a0_v3): `input_drive`, the cell in front of every primary input (the task.json's `input_drive`, else the pins
    file's `timing.input_drive.default`: what score/ppa.py's `input_drive_of` gives, read here without ppa.py or the
    liberty), and the pins' `pi_slew_ps` and `po_load_ff`. A key the files cannot say is absent (it is then not compared);
    {} if nothing can be read."""
    out = {}
    try:
        with open(pins_path, "rb") as fh:
            timing = json.loads(fh.read().decode("utf-8"))["timing"]
        for k in ("pi_slew_ps", "po_load_ff"):
            if k in timing:
                out[k] = timing[k]
        out["input_drive"] = timing["input_drive"]["default"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if isinstance(task, dict) and "input_drive" in task:
        out["input_drive"] = task["input_drive"]
    return out


def ppa_input_drive(block):
    """The cell a `ppa` block says drove its primary inputs (`setup.input_drive`, sky130_a0_v3), or None if it names
    none (a block of an earlier ppa_version, or not a block)."""
    s = block.get("setup") if isinstance(block, dict) else None
    d = s.get("input_drive") if isinstance(s, dict) else None
    return d if isinstance(d, str) else None


def ppa_drive_mismatch(block, input_drive):
    """Why the numeric `ppa` block is not comparable with columns weighed now under the task's `input_drive` (None if
    it is, or if `input_drive` is None: not compared). The drive is a task field, outside the pins file and so outside
    PPA_IDENTITY: a task that changes it makes its earlier records incomparable, not wrong. Pure."""
    got = ppa_input_drive(block)
    if input_drive is None or got == input_drive:
        return None
    return (f"PPA columns computed under another input drive ({got or 'none named'}; "
            f"the task's input drive is now {input_drive})")


def ppa_mapped_identity(pins_path=PPA_MAPPED_PINS, script_path=PPA_MAPPED_SCRIPT, a0_pins_path=PPA_PINS):
    """What a record's `ppa.mapped` columns must have been computed under to be comparable with the current ones (flow A1'):
    the mapped pins file's `ppa_mapped_version`, its sha256, the sha256 of the Yosys script, and the pinned liberty's sha256
    (from the mapped pins file). The Yosys/ABC build is compared through the flow (`flow_of`). None if a file cannot be read."""
    try:
        with open(pins_path, "rb") as fh:
            raw = fh.read()
        with open(script_path, "rb") as fh:
            script = fh.read()
        pins = json.loads(raw.decode("utf-8"))
        return {"ppa_mapped_version": pins["ppa_mapped_version"], "ppa_mapped_pins_sha256": sha256_bytes(raw),
                "ppa_mapped_script_sha256": sha256_bytes(script), "liberty_sha256": pins["liberty_sha256"]}
    except (OSError, ValueError, KeyError):
        return None


# ---------------------------------------------------------------------------
# the ASAP7 view (decided 2026-11-09)
# ---------------------------------------------------------------------------
#
# A reader may see the golf scores on ASAP7 instead of sky130 (the site's library selector; `board --pdk asap7`).
# The ASAP7 columns are flow A0' of `score/ppa.py --pdk asap7` (asap7_a0_v1: the same scored netlist, each gate its
# least-area ASAP7 build, repaired by buffering, timed under the ASAP7 setup; score/PPA.md, "ASAP7: an alternative
# library"). They live in leaderboard/asap7/<task>.json (ASAP7_SCHEMA), one entry per design FILE (its sha256) that the
# task's views show at the scoring point: every record (the players' and the reference player's), every proved
# reference and every baseline with a score there (`asap7_designs`). Each entry is BOUND to the sky130 side: its
# canonical text, canonical RTLIL, GE columns, cycles and scored netlist are the record's (for a reference or a
# baseline, tests/expected.json's GE columns and cycles), so an ASAP7 number is always about the netlist the record's
# sky130 numbers weigh (`asap7_binding_problems`). `asap7 --write` measures (Yosys and the five pinned ASAP7 liberty
# files), `asap7` checks the files offline, `asap7 --rescore` and plain `verify` re-derive them bit for bit.
# Deterministic: ppa.py's A0' is bit-exact run to run on either library (score/PPA.md), keys and lists are sorted, and
# nothing in the file is a clock reading.

ASAP7_SCHEMA = "svgolf-asap7/1"
ASAP7_RANKED_AXES = ("area_um2_asap7", "time_ps")
# what makes ASAP7 columns comparable with the ones weighed now: the pins' version and hash, the liberty SET's
# identity (score/ppa.py `set_sha256`) and the input drive (the asap7 pins' default: no task names one)
ASAP7_IDENTITY = ("ppa_version", "liberty_sha256", "ppa_pins_sha256", "input_drive")
ASAP7_TOP_KEYS = {"schema", "task", "scoring_point", "flow", "identity", "ppa_script_sha256", "designs"}
# an entry: the design file it is of and who shows it (`of`), its binding to the sky130 side, the ASAP7 columns
ASAP7_ENTRY_KEYS = ("sv_sha256", "of", "canonical_sha256", "rtlil_sha256", "netlist_sha256", "area_mge", "depth",
                    "area_e5um2", "delay_ps", "cycles", "time_ps", "cells", "flops", "buffers", "tie_cells",
                    "repaired_sha256", "table_reads_floored")
ASAP7_COMPARED = ASAP7_ENTRY_KEYS[2:]            # what a fresh weighing must reproduce exactly
ASAP7_OF_RE = re.compile(r"(record:[0-9a-f]{64}|reference:[A-Za-z0-9_.-]+|baseline:[A-Za-z0-9_.-]+)")
ASAP7_BOARD_NOTE = ("Library: ASAP7 (asap7sc7p5t rev 28, RVT, TT; predictive 7 nm, never fabricated; wire-free like "
                    "sky130's A0'), the view a reader may choose (decided 2026-11-09). The default and the records' own "
                    "columns are sky130; the ASAP7 columns are `score/ppa.py --pdk asap7` on the same scored netlist "
                    "(`leaderboard/asap7/<task>.json`), area in um^2 to 5 decimals.")


def asap7_identity(pins_path=PPA_PINS_ASAP7):
    """What ASAP7 columns must have been computed under to be comparable with the ones weighed now (ASAP7_IDENTITY):
    the pins' `ppa_version`, the pins file's sha256, the identity of the pinned liberty SET (score/ppa.py `set_sha256`:
    SHA-256 over `<file> <sha256>\\n` per file, in the pins' order) and the pins' default input drive. Read from the
    pins file alone (no liberty, no ppa.py). None if it cannot be read."""
    try:
        with open(pins_path, "rb") as fh:
            raw = fh.read()
        pins = json.loads(raw.decode("utf-8"))
        files = pins["liberty"]["files"]
        lib = sha256_bytes("".join(f"{f['file']} {f['sha256']}\n" for f in files).encode())
        return {"ppa_version": pins["ppa_version"], "ppa_pins_sha256": sha256_bytes(raw), "liberty_sha256": lib,
                "input_drive": pins["timing"]["input_drive"]["default"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def asap7_path(task_name, asap7_dir=ASAP7_DIR):
    return os.path.join(asap7_dir, f"{task_name}.json")


def point_key(point):
    """A scoring point as tests/expected.json keys it: 'N=16', 'W=5,P=11', 'default' (task.json's order)."""
    return ",".join(f"{k}={v}" for k, v in point.items()) or "default"


def _nat(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def asap7_file_problems(data, task_name=None):
    """What is wrong with the contents of a leaderboard/asap7/<task>.json (a list of strings; [] for a good file).
    Pure. Checks the shape and the arithmetic (time = delay, or cycles x delay); whether the entries are the task's
    designs and bound to them is `asap7_check`'s."""
    if not isinstance(data, dict):
        return ["not a JSON object"]
    p = []
    keys = {k for k in data if not k.startswith("_")}
    if keys != ASAP7_TOP_KEYS:
        p.append(f"keys {sorted(keys ^ ASAP7_TOP_KEYS)} unexpected or missing")
    if data.get("schema") != ASAP7_SCHEMA:
        p.append(f"schema is {data.get('schema')!r}, not {ASAP7_SCHEMA!r}")
    if task_name is not None and data.get("task") != task_name:
        p.append(f"task is {data.get('task')!r}, not {task_name!r}")
    ident = data.get("identity")
    if not (isinstance(ident, dict) and set(ident) == set(ASAP7_IDENTITY)
            and all(isinstance(ident[k], str) for k in ASAP7_IDENTITY)):
        p.append(f"identity must name exactly {', '.join(ASAP7_IDENTITY)}")
    if not isinstance(data.get("scoring_point"), dict) or not isinstance(data.get("flow"), dict):
        p.append("scoring_point and flow must be objects")
    designs = data.get("designs")
    if not isinstance(designs, list):
        return p + ["designs is not a list"]
    seen = set()
    for k, e in enumerate(designs):
        where = f"designs[{k}]"
        if not isinstance(e, dict) or set(e) != set(ASAP7_ENTRY_KEYS):
            p.append(f"{where}: keys must be exactly {', '.join(ASAP7_ENTRY_KEYS)}")
            continue
        if not (isinstance(e["sv_sha256"], str) and SHA_RE.fullmatch(e["sv_sha256"])) or e["sv_sha256"] in seen:
            p.append(f"{where}: sv_sha256 is not a sha256, or not unique")
        seen.add(e["sv_sha256"])
        of = e["of"]
        if not (isinstance(of, list) and of and all(isinstance(x, str) and ASAP7_OF_RE.fullmatch(x) for x in of)
                and of == sorted(set(of))):
            p.append(f"{where}: `of` must be a sorted, non-empty list of record:<hash>, reference:<stem>, baseline:<stem>")
        for h in ("canonical_sha256", "rtlil_sha256", "netlist_sha256", "repaired_sha256"):
            if not (isinstance(e[h], str) and SHA_RE.fullmatch(e[h])):
                p.append(f"{where}: {h} is not a sha256")
        for n in ("area_mge", "depth", "area_e5um2", "delay_ps", "time_ps", "cells", "buffers", "tie_cells",
                  "table_reads_floored"):
            if not _nat(e[n]):
                p.append(f"{where}: {n} is not a non-negative integer")
        for n in ("cycles", "flops"):
            if e[n] is not None and not _nat(e[n]):
                p.append(f"{where}: {n} is neither null nor a non-negative integer")
        if _nat(e["delay_ps"]) and _nat(e["time_ps"]) and (e["cycles"] is None or _nat(e["cycles"])):
            want = e["delay_ps"] * (e["cycles"] if e["cycles"] is not None else 1)
            if e["time_ps"] != want:
                p.append(f"{where}: time_ps {e['time_ps']} is not " + ("cycles x delay_ps" if e["cycles"] is not None
                                                                      else "delay_ps") + f" ({want})")
    if [e.get("sv_sha256") for e in designs if isinstance(e, dict)] != sorted(
            e.get("sv_sha256") for e in designs if isinstance(e, dict) and isinstance(e.get("sv_sha256"), str)):
        p.append("designs are not in sv_sha256 order")
    return p


def read_asap7(task_name, asap7_dir=ASAP7_DIR):
    """(the task's ASAP7 table, None), (None, why) for a file that cannot be read or is malformed, or (None, None) when
    the task has none."""
    path = asap7_path(task_name, asap7_dir)
    if not os.path.isfile(path):
        return None, None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        return None, f"{os.path.relpath(path, SVGOLF)}: not JSON: {e}"
    bad = asap7_file_problems(data, task_name)
    if bad:
        return None, f"{os.path.relpath(path, SVGOLF)}: " + "; ".join(bad[:5])
    return data, None


def load_asap7(task_name, asap7_dir=ASAP7_DIR, warn=None):
    """The task's ASAP7 table (`read_asap7`), or None (`warn` is told why, for a file that is there but bad)."""
    data, why = read_asap7(task_name, asap7_dir)
    if why and warn:
        warn(f"{why}: its ASAP7 columns are not used")
    return data


def asap7_entry(table, sv_sha256):
    """The entry of `table` for the design file with this sha256, or None."""
    if not isinstance(table, dict):
        return None
    return next((e for e in table.get("designs") or [] if e.get("sv_sha256") == sv_sha256), None)


def asap7_binding_problems(entry, rec):
    """Where an ASAP7 entry is not about the record's own netlist: its canonical text, canonical RTLIL, GE columns,
    cycles (a clocked record's) and scored netlist (the record's `ppa.netlist_sha256`, when it has sky130 columns: the
    scored netlist does not depend on the library) against the record's. [] when it is bound. Pure."""
    sc = rec.get("score") or {}
    p = []
    if entry.get("canonical_sha256") != rec.get("canonical_sha256"):
        p.append("canonical text sha256 differs")
    if sc.get("rtlil_sha256") and entry.get("rtlil_sha256") != sc["rtlil_sha256"]:
        p.append("canonical RTLIL sha256 differs")
    for k in ("area_mge", "depth"):
        if entry.get(k) != sc.get(k):
            p.append(f"{k} {entry.get(k)!r}, the record's {sc.get(k)!r}")
    if entry.get("cycles") != sc.get("cycles"):
        p.append(f"cycles {entry.get('cycles')!r}, the record's {sc.get('cycles')!r}")
    b = rec.get(PPA_KEY)
    if isinstance(b, dict) and b.get("available") is True and b.get("netlist_sha256") \
            and entry.get("netlist_sha256") != b["netlist_sha256"]:
        p.append("scored netlist sha256 differs from the record's ppa.netlist_sha256")
    return p


def asap7_columns(rec, table):
    """{area_e5um2, time_ps, cycles, period_ps} of a record in the ASAP7 view (`cycles`, `period_ps` None for a
    combinational record, as `ranked_columns`), from its entry in `table`; None without an entry bound to it."""
    e = asap7_entry(table, ((rec.get("files") or {}).get("sv") or {}).get("sha256"))
    if e is None or asap7_binding_problems(e, rec):
        return None
    clocked = e["cycles"] is not None
    return {"area_e5um2": e["area_e5um2"], "time_ps": e["time_ps"], "cycles": e["cycles"] if clocked else None,
            "period_ps": e["delay_ps"] if clocked else None}


def asap7_table_mismatch(table, task, *, identity=None, flow=None):
    """Why a task's ASAP7 table as a whole is not comparable with columns weighed now (another scoring point, another
    ASAP7 version or input drive than `identity`, measured under another flow than `flow`, the current flow of the
    task's kind), or None. Pure."""
    if table.get("scoring_point") != scoring_point(task):
        return f"ASAP7 columns measured at {table.get('scoring_point')}, the task's scoring point is {scoring_point(task)}"
    ident = table.get("identity") or {}
    if identity is not None:
        other = [k for k in ASAP7_IDENTITY if ident.get(k) != identity.get(k)]
        if other:
            return "ASAP7 columns computed under another version (" + ", ".join(other) + " differ)"
    if flow is not None:
        diff = flow_mismatch(table.get("flow") or {}, flow)
        if diff:
            return "ASAP7 columns measured under another flow (" + ", ".join(diff) + " differ)"
    return None


def asap7_mismatch(rec, task, table, *, identity=None, flow=None):
    """Why `rec` has no comparable ASAP7 columns (the ASAP7 view's half of `unranked_reason`), or None. Pure."""
    if table is None:
        return (f"no ASAP7 columns for task {task['name']} yet (leaderboard/asap7/{task['name']}.json; "
                "`leaderboard.py asap7 --write` measures them)")
    why = asap7_table_mismatch(table, task, identity=identity, flow=flow)
    if why:
        return why
    e = asap7_entry(table, rec["files"]["sv"]["sha256"])
    if e is None:
        return "no ASAP7 columns for its design yet (`leaderboard.py asap7 --write` measures them)"
    bad = asap7_binding_problems(e, rec)
    if bad:
        return "its ASAP7 columns are not of its netlist (" + "; ".join(bad) + ")"
    return None


def asap7_designs(task, records, expected, *, tasks_dir=DEFAULT_TASKS, data_dir=DEFAULT_DATA, svgolf=SVGOLF):
    """The design files the ASAP7 view of `task` shows at its scoring point, by sha256: {sv_sha256: {"src" (a path),
    "of" (sorted: record:<hash>, reference:<stem>, baseline:<stem>), "want" (what the entry must be bound to: the GE
    columns and cycles from every source, and a record's canonical text, RTLIL and scored netlist), "conflicts" (two
    sources that disagree on one of them)}}. The records are `records` of the task at its scoring point (every player,
    the reference player's too); the references are task.json's, the baselines tests/expected.json's, each with a
    score at the scoring point (`expected`: tests/expected.json). Reads the design files (their sha256), nothing else."""
    name = task["name"]
    point = scoring_point(task)
    key = point_key(point)
    exp = (expected.get("tasks") or {}).get(name, {})
    out = {}

    def add(sha, src, tag, want):
        d = out.setdefault(sha, {"src": src, "of": set(), "want": {}, "conflicts": []})
        d["of"].add(tag)
        for k, v in want.items():
            if v is None:
                continue
            if k in d["want"] and d["want"][k] != v:
                d["conflicts"].append(f"{k}: {tag} says {v!r}, another source {d['want'][k]!r}")
            d["want"].setdefault(k, v)

    def from_scores(e):
        s = (e.get("scores") or {}).get(key) or {}
        if "area_mge" not in s:
            return None
        return {"area_mge": s["area_mge"], "depth": s["depth"], "cycles": s.get("cycles")}

    for ref in task.get("references") or []:
        stem = os.path.splitext(os.path.basename(ref["sv"]))[0]
        want = from_scores((exp.get("references") or {}).get(stem, {}))
        if want is None:
            continue
        src = os.path.join(tasks_dir, name, ref["sv"])
        add(sha256_file(src), src, f"reference:{stem}", want)
    for stem, e in sorted((exp.get("baselines") or {}).items()):
        want = from_scores(e)
        if want is None:
            continue
        src = os.path.join(svgolf, "tests", name, e.get("sv", f"baselines/{stem}.sv"))
        add(sha256_file(src), src, f"baseline:{stem}", want)
    for rec in sorted(records, key=lambda r: r["record_hash"]):
        if rec.get("task") != name or rec["score"]["scoring_point"] != point:
            continue
        sc = rec["score"]
        b = rec.get(PPA_KEY)
        net = b.get("netlist_sha256") if isinstance(b, dict) and b.get("available") is True else None
        src = record_paths(data_dir, name, rec["record_hash"])[1]
        add(rec["files"]["sv"]["sha256"], src, f"record:{rec['record_hash']}",
            {"area_mge": sc["area_mge"], "depth": sc["depth"], "cycles": sc.get("cycles"),
             "canonical_sha256": rec["canonical_sha256"], "rtlil_sha256": sc.get("rtlil_sha256"),
             "netlist_sha256": net})
    for d in out.values():
        d["of"] = sorted(d["of"])
    return out


def asap7_want_problems(entry, want):
    """Where an entry differs from what its design's sources say (`asap7_designs`' `want`). Pure."""
    out = [f"{k}: the entry has {entry.get(k)!r}, the design's sources {v!r}" for k, v in sorted(want.items())
           if k != "cycles" and entry.get(k) != v]
    if entry.get("cycles") != want.get("cycles"):
        out.append(f"cycles: the entry has {entry.get('cycles')!r}, the design's sources {want.get('cycles')!r}")
    return out


def run_asap7(sv, task_dir, *, ppa_py=PPA_PY, seq=False, timeout=3600):
    """score/ppa.py --pdk asap7 --no-mapped (and --seq for the clocked flow) on one design at the task's scoring point:
    (score.py's result, the ASAP7 `ppa` block). RuntimeError with the reason if it cannot weigh (no ASAP7 liberty here,
    a flow failure, an illegal netlist)."""
    cmd = [checker_python(), ppa_py, sv, "--task", task_dir, "--pdk", "asap7", "--no-mapped"] + (["--seq"] if seq else [])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        out = {}
    if proc.returncode == 0 and isinstance(out.get("score"), dict) and isinstance(out.get("ppa"), dict):
        return out["score"], out["ppa"]
    why = " ".join(str(out.get("error") or proc.stderr[-400:] or f"exit {proc.returncode}").split())
    raise RuntimeError(f"ppa.py --pdk asap7: {why[:400]}")


def asap7_columns_of(score, ppa, cycles):
    """An entry's measured part (ASAP7_COMPARED) from ppa.py's result; `cycles` is the design's latency at the scoring
    point (a clocked design; None for a combinational one), which the time multiplies."""
    if ppa.get("pdk") != "asap7":
        raise RuntimeError(f"ppa.py weighed on {ppa.get('pdk')!r}, not asap7")
    rp = ppa.get("repair") or {}
    delay = ppa["delay_ps_asap7"]
    return {"canonical_sha256": ((score.get("sources") or [{}])[0]).get("canonical_sha256"),
            "rtlil_sha256": score.get("rtlil_sha256"), "netlist_sha256": ppa["netlist_sha256"],
            "area_mge": score["area_mge"], "depth": score["depth"],
            "area_e5um2": ppa["area_e5um2_asap7"], "delay_ps": delay, "cycles": cycles,
            "time_ps": delay * (cycles if cycles is not None else 1), "cells": ppa["cells_asap7"],
            "flops": ppa.get("flops"), "buffers": rp.get("buffers"), "tie_cells": rp.get("tie_cells"),
            "repaired_sha256": rp.get("netlist_sha256"),
            "table_reads_floored": (ppa.get("legality") or {}).get("table_reads_floored")}


def asap7_check(task, table, designs, *, identity=None, flow=None, rescore=None):
    """Check a task's ASAP7 table against the designs it must cover (`asap7_designs`): (fails, notes). FAIL: a design
    of the task without an entry, an entry for no design or with another `of`, an entry not bound to its design's
    sources (GE columns, cycles, a record's canonical text, RTLIL and scored netlist), two sources of one design that
    disagree; with `rescore(entry)` (it returns the fresh ASAP7_COMPARED columns, or raises), a column that a fresh
    weighing does not reproduce. Notes (not failures): a table of another ASAP7 version, scoring point or flow than now
    (it is then not compared with a rescore)."""
    fails, notes = [], []
    entries = {e["sv_sha256"]: e for e in table["designs"]}
    for sha in sorted(set(designs) - set(entries)):
        fails.append(f"no entry for {', '.join(designs[sha]['of'])} ({sha[:12]})")
    for sha in sorted(set(entries) - set(designs)):
        fails.append(f"an entry for no design of the task now: {', '.join(entries[sha]['of'])} ({sha[:12]})")
    stale = asap7_table_mismatch(table, task, identity=identity, flow=flow)
    if stale:
        notes.append(stale + ": not comparable (measure again with `asap7 --write`)")
    for sha in sorted(set(designs) & set(entries)):
        d, e = designs[sha], entries[sha]
        who = ", ".join(d["of"])
        fails += [f"{who}: {c}" for c in d["conflicts"]]
        if e["of"] != d["of"]:
            fails.append(f"{sha[:12]}: `of` is {e['of']}, the design is now {d['of']}")
        if not stale:
            fails += [f"{who}: {p}" for p in asap7_want_problems(e, d["want"])]
        if rescore is not None and not stale:
            try:
                got = rescore(e, d)
            except Exception as ex:   # infrastructure (no ASAP7 liberty) or a flow failure
                notes.append(f"{who}: not re-weighed ({ex})")
                continue
            diffs = [f"{who}: {k} recorded {e.get(k)!r}, now {got.get(k)!r}" for k in ASAP7_COMPARED
                     if e.get(k) != got.get(k)]
            fails += diffs
    return fails, notes


ASAP7_FILE_COMMENT = ("GENERATED by `leaderboard.py asap7 --write`; do not edit (measure again instead). "
                      "The ASAP7 view's columns (decided 2026-11-09): score/ppa.py --pdk asap7 --no-mapped "
                      "(flow A0', asap7_a0_v1) on every design the task's pages show at its scoring point, "
                      "one entry per design file, bound to the sky130 side by the canonical text, RTLIL, GE "
                      "columns, cycles and scored netlist. Areas in 1e-5 um^2, times in ps (time = cycles x "
                      "delay on a clocked task, the delay being the register-to-register period). Derived "
                      "data, outside every record hash; `leaderboard.py verify` and `asap7 --rescore` "
                      "re-derive it. See leaderboard/README.md, \"The ASAP7 view\".")


def asap7_table_data(task, flow, identity, script, entries):
    """The contents of a task's leaderboard/asap7/<task>.json: `asap7 --write`'s, and `add`'s binding of one record
    (`bind_asap7`), the entries in sv_sha256 order. Pure."""
    return {"_comment": ASAP7_FILE_COMMENT, "schema": ASAP7_SCHEMA, "task": task["name"],
            "scoring_point": scoring_point(task), "flow": flow, "identity": identity, "ppa_script_sha256": script,
            "designs": sorted(entries, key=lambda e: e["sv_sha256"])}


def write_asap7_table(path, data):
    """Write a task's ASAP7 table (sorted keys, one space of indent, as `asap7 --write` always has), through a
    temporary file in the same directory renamed over it, so that a reader never sees half a file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)


def weigh_asap7(sha, d, task, task_dir, identity, *, ppa_py=PPA_PY):
    """One design of `asap7_designs` (`sha`, `d`) measured on ASAP7 now: (its entry, ppa.py's script sha256,
    [problems: weighed at another point or under another identity than the pins', the file changed while it was
    weighed, an entry not bound to the design's sources]). Raises RuntimeError (with the reason), OSError, KeyError or
    subprocess.TimeoutExpired when it cannot be weighed (no ASAP7 liberty here, a flow failure)."""
    score, ppa = run_asap7(d["src"], task_dir, ppa_py=ppa_py, seq=task_flow(task) == SEQ_FLOW)
    cols = asap7_columns_of(score, ppa, d["want"].get("cycles"))
    who = ", ".join(d["of"])
    bad = []
    if score.get("params") != scoring_point(task):
        bad.append(f"{who}: weighed at {score.get('params')}, not at {scoring_point(task)}")
    if any(ppa.get(k) != identity.get(k) for k in ASAP7_IDENTITY if k != "input_drive") \
            or (ppa.get("setup") or {}).get("input_drive") != identity["input_drive"]:
        bad.append(f"{who}: weighed under another ASAP7 identity than the pins file's")
    if sha256_file(d["src"]) != sha:
        bad.append(f"{who}: the design file changed while it was weighed")
    bad += [f"{who}: {p}" for p in asap7_want_problems(cols, d["want"])]
    return dict(cols, sv_sha256=sha, of=d["of"]), ppa.get("ppa_script_sha256"), bad


# ---------------------------------------------------------------------------
# the ASAP7 columns in everyone's flow (decided 2026-11-25; the owner: "I would like all agents to run asap7 as well
# as sky130")
# ---------------------------------------------------------------------------
#
# `add` measures a new record's ASAP7 columns and binds them in its task's table itself (`bind_asap7`), `submit`
# measures them where they are missing, and the pull request's check measures every added record's
# (leaderboard/pr_check.py), each after fetching the five pinned liberty files (score/ppa.py --pdk asap7
# --fetch-liberty: each file's size and sha256 checked; files already in place with their pinned sha256 are kept). This
# is the cells-only view above (flow A0' on ASAP7, a few seconds a design); the routed course stays the maintainers'
# run on its course host. `add --no-asap7` leaves the measurement out (offline; `asap7 --write` or `submit` makes it).

ASAP7_FETCH_CMD = "python3.12 score/ppa.py --pdk asap7 --fetch-liberty"


def fetch_asap7_liberty(ppa_py=PPA_PY, timeout=900):
    """Fetch the pinned ASAP7 liberty files (ASAP7_FETCH_CMD, into score/lib/asap7/, or $SVGOLF_ASAP7_LIB when it names
    the directory): None when they are in place, else why not, in one sentence that names the command."""
    cmd = [checker_python(), ppa_py, "--pdk", "asap7", "--fetch-liberty"]
    if os.environ.get("SVGOLF_ASAP7_LIB"):
        cmd += ["--liberty", os.environ["SVGOLF_ASAP7_LIB"]]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"the pinned ASAP7 liberty could not be fetched (`{ASAP7_FETCH_CMD}` did not finish: {e})"
    if proc.returncode == 0:
        return None
    try:
        why = json.loads(proc.stdout).get("error")
    except (ValueError, AttributeError):
        why = None
    why = " ".join(str(why or proc.stderr[-400:] or f"exit {proc.returncode}").split())
    return (f"the pinned ASAP7 liberty could not be fetched (`{ASAP7_FETCH_CMD}`: {why[:400]}); check the network "
            "connection to raw.githubusercontent.com and run it again")


def bind_asap7(task, rec, *, data_dir, tasks_dir=DEFAULT_TASKS, asap7_dir=ASAP7_DIR, ppa_py=PPA_PY, write=True):
    """Measure the ASAP7 columns of `rec`'s design (a record of `data_dir`) and, with `write`, bind them in the task's
    table, `asap7_dir`/<task>.json. When that table is comparable with a weighing now (the ASAP7 version, the scoring
    point, the flow and ppa.py's script) it gains or updates that one design's entry, and only if no check of the table
    fails that did not fail before (`asap7_check`); otherwise (no table, or one measured under another version) every
    design of the task is measured and the table written whole, as `asap7 --write` writes it. Returns (the entry or
    None, whether the table was written, why not: None when it was measured and, with `write`, bound)."""
    why = fetch_asap7_liberty(ppa_py)
    if why:
        return None, False, why
    name = task["name"]
    try:
        expected = load_expected()
    except (OSError, ValueError) as e:
        return None, False, f"tests/expected.json cannot be read: {e}"
    designs = asap7_designs(task, good_records(load_records(data_dir)), expected, tasks_dir=tasks_dir,
                            data_dir=data_dir)
    sha = rec["files"]["sv"]["sha256"]
    d = designs.get(sha)
    if d is None:
        return None, False, (f"its design is not one the task's ASAP7 view shows (scored at "
                             f"{rec['score']['scoring_point']}, the task at {scoring_point(task)})")
    if d["conflicts"]:
        return None, False, "; ".join(d["conflicts"])
    identity = asap7_identity()
    if identity is None:
        return None, False, f"{os.path.relpath(PPA_PINS_ASAP7, SVGOLF)} cannot be read"
    flow = current_flow(SVGOLF, task_flow(task))
    task_dir = os.path.join(tasks_dir, name)
    try:
        entry, script, bad = weigh_asap7(sha, d, task, task_dir, identity, ppa_py=ppa_py)
    except (RuntimeError, OSError, KeyError, subprocess.TimeoutExpired) as e:
        return None, False, str(e)
    if bad:
        return None, False, "; ".join(bad)
    if not write:
        return entry, False, None
    path = asap7_path(name, asap7_dir)
    table, _ = read_asap7(name, asap7_dir)
    if (table is not None and asap7_table_mismatch(table, task, identity=identity, flow=flow) is None
            and table.get("ppa_script_sha256") == script):
        entries = {e["sv_sha256"]: e for e in table["designs"]}
        entries[sha] = entry
        data = asap7_table_data(task, flow, identity, script, list(entries.values()))
        before = set(asap7_check(task, table, designs, identity=identity, flow=flow)[0])
        worse = [f for f in asap7_check(task, data, designs, identity=identity, flow=flow)[0] if f not in before]
        if worse:
            return entry, False, f"not bound: {os.path.relpath(path, SVGOLF)} would fail a check: " + "; ".join(worse)
    else:
        entries = [entry]
        for other in sorted(designs):
            if other == sha:
                continue
            if designs[other]["conflicts"]:
                return entry, False, "not bound: " + "; ".join(designs[other]["conflicts"])
            try:
                e, s, bad = weigh_asap7(other, designs[other], task, task_dir, identity, ppa_py=ppa_py)
            except (RuntimeError, OSError, KeyError, subprocess.TimeoutExpired) as ex:
                return entry, False, f"not bound: the task's other designs cannot be measured: {ex}"
            if bad or s != script:
                return entry, False, "not bound: " + ("; ".join(bad) or "ppa.py's script changed while it ran")
            entries.append(e)
        data = asap7_table_data(task, flow, identity, script, entries)
    write_asap7_table(path, data)
    return entry, True, None


def asap7_entry_text(entry):
    """An ASAP7 entry's ranked columns in one line: area um^2, time ps (cycles x period on a clocked design) and their
    product in um2*ns. Pure."""
    row = {"pdk": "asap7", "area_e5um2": entry["area_e5um2"], "time_ps": entry["time_ps"], "cycles": entry["cycles"],
           "period_ps": entry["delay_ps"] if entry["cycles"] is not None else None,
           "exact": combined.exact(entry["area_e5um2"], entry["time_ps"])}
    return f"{fmt_area(row)} um^2, {fmt_time(row)} ps (area x time {fmt_adp(row)} {combined.UNIT_ASCII})"


# ---------------------------------------------------------------------------
# the routed course: ASAP7 placed and routed (decided 2026-11-11/12)
# ---------------------------------------------------------------------------
#
# The front page's second course (2026-11-11: "a dropdown on the front page, to choose your 'The course' between sky130
# and asap7 with pnr"; 2026-11-12: "with Asap7 we should be using PNR ... show the generated images in the schematic
# section of each submission"). Each design's ASAP7 netlist (the ASAP7 view's repaired netlist above, `repaired_sha256`)
# is placed and routed by OpenROAD-flow-scripts from one pinned image (score/pnr/pins.json: the image digests, the flow
# `min_v1` and its variables, threads, memory cap, the renderers' sha256), ONE run per design at the seed its request
# names (2026-11-11: "one random seed, unless a fixed seed is supplied"; every design measured so far: seed 1). The
# score is that run's area (the routed netlist's cells by the liberty, exact in 1e-5 um^2) times its time (the clock
# period minus the worst setup slack with the wires extracted, half-even to ps; cycles x that on a clocked task).
#
# The results live in leaderboard/asap7pnr/<task>.json (ASAP7PNR_SCHEMA), one entry per design file, derived data
# outside every record hash like leaderboard/asap7/ (written by `asap7pnr --import`; the run itself happens on a course
# host and is not part of this file). An entry is shown only when BOUND (`asap7pnr_status`): its design file's sha256 is
# the design's, its placed netlist is the ASAP7 view entry's repaired netlist (and that entry is bound to the record,
# `asap7_binding_problems`), the file's `asap7_view` is the current ASAP7 view's identity and ppa.py hash, its course
# block equals the pins, and its scoring run is valid. Otherwise the design is "pending" (no run yet), "failed",
# "stale" or "unbound", with the reason, and NO routed number is shown for it: never a stale one, never a cell-level one
# in its place. Its layout picture (site/layouts/<task>/<sv16>.webp, a 640 px thumbnail beside it) is the scoring run's.
#
# A VALID run (decided 2026-11-13: the reference-against-routed equivalence check is a step of every routed run and a
# validity condition): ORFS exit 0, detailed-route DRC 0, the flow's own equivalence check IDENTICAL (it compares the
# routed netlist with the run's own input), AND the reference-against-routed check IDENTICAL against the BOUND netlist
# (score/pnr/lec.py: the same tool in the same image, the reference being the netlist file whose sha256 is the entry's
# `netlist_sha256`, the other side the run's routed `6_final_lec.v`). Every valid run records the second check as
# `lec_reference` (PNR_LEC_REF_KEYS: its verdict and the sha256 of its log, its configuration, the reference netlist and
# the routed netlist). Schema 3 is schema 2 with that field; a table of schema 2 was made under the old rule and is
# refused as stale (`asap7pnr_file_problems`), never read as valid.

ASAP7PNR_SCHEMA = "svgolf-asap7pnr/3"
ASAP7PNR_PREVIOUS_SCHEMA = "svgolf-asap7pnr/2"   # before the reference-against-routed check (2026-11-13): stale
ASAP7PNR_RANKED_AXES = ("area_um2_asap7pnr", "time_ps")
PNR_LAYOUTS = "site/layouts"                     # the pictures, relative to svgolf/: site/layouts/<task>/<sv16>.webp
PNR_TOP_KEYS = {"schema", "task", "scoring_point", "asap7_view", "course", "designs"}
# what makes a routed result comparable with one made now (score/pnr/pins.json `course`); the other course keys
# (`scoring_host`, `ranked`, `variants`, `pictures`) describe it
PNR_PINNED = ("area_rule", "cpu_affinity", "flow", "image", "memory_cap_gb", "orfs_variables", "platform", "renderers",
              "threads", "time_rule", "validity_rule")
PNR_COURSE_KEYS = set(PNR_PINNED) | {"scoring_host", "ranked", "variants", "pictures"}
PNR_ENTRY_KEYS = {"sv_sha256", "of", "record", "netlist_sha256", "scored_netlist_sha256", "cycles", "a0_asap7",
                  "request", "runs", "scores", "status", "layout"}
PNR_REQUEST_KEYS = {"source", "seed", "settings", "settings_sha256"}
# A PENDING entry may also say since when it waits (decided 2026-11-27, after designs had waited two weeks unnoticed):
# `queued`, the UTC date (YYYY-MM-DD) its request was stored (`asap7pnr --request --write`) or `asap7pnr --rebind
# --write` made it pending again. The site says "queued for place and route since DATE" for it; a routed entry has none
# (the course host's import replaces the pending entry). An entry without one (made before the key) still reads as
# queued, without a date.
PNR_QUEUED_KEY = "queued"
PNR_QUEUED_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
PNR_QUEUE_WARN_DAYS = 2          # `asap7pnr` and `verify` warn about a design queued longer than this (2026-11-27)
# ONE RUN PER NETLIST (decided 2026-11-27): the routed course measures a NETLIST, so design files whose ASAP7 netlists
# are one file (the same `netlist_sha256`, the same cycles) are one physical object with ONE routed result: the run of
# the netlist's FIRST stored request (the earliest, by the repository's history). A later design file with that netlist
# is bound to that run and shows its numbers and picture; its entry keeps its own stored request, unchanged, and is
# marked as not run: `shares`, the sv_sha256 of the design whose entry holds the run, status "shared", no run, no
# scores, no picture. Nobody chooses among runs: the first request decides. `asap7pnr --request` for a design whose
# netlist already has a request replays that request (the same seed and source) and stores the entry as sharing it;
# `asap7pnr --share` marks an entry stored before the rule (its own seed, never run) as sharing the netlist's first
# request. Before the rule two entries of one netlist each carried the same request and run (the same seed, the same
# files: `_example`'s band and band_tactics); that form is still read.
PNR_SHARES_KEY = "shares"
PNR_SHARED = "shared"
PNR_REQUEST_SOURCES = ("default", "record", "drawn")     # seed 1 for the designs measured before seeds were named
PNR_RUN_KEYS = {"seed", "role", "status", "settings_sha256", "config_mk_sha256", "sdc_sha256", "io_tcl_sha256", "host",
                "measured_at", "seconds", "peak_mb"}
PNR_RUN_OK_KEYS = PNR_RUN_KEYS | {"orfs", "area_e5um2", "delay_ps", "time_ps", "exact", "drc", "lec", "drv",
                                  "hold_violations", "artifacts", "cells_in", "cells_out", "wire_um", "lec_reference"}
# a valid run's reference-against-routed check (score/pnr/lec.py): its verdict ("IDENTICAL" on a valid run) and the
# sha256 of its log, of its configuration, of the reference netlist (the entry's netlist_sha256) and of the routed
# netlist it compared (the run's 6_final_lec.v)
PNR_LEC_REF_KEYS = {"verdict", "log_sha256", "config_sha256", "reference_sha256", "routed_lec_sha256"}
PNR_LEC_REF_OK = "IDENTICAL"
PNR_ROLES = {"scoring": 0, "spread": 1, "verification": 2}
PNR_ARTIFACTS = {"1_2_yosys.v", "6_final.def", "6_final.v", "6_final.spef(normalized)", "6_final.odb",
                 "2_floorplan.odb", "3_place.odb", "4_cts.odb", "5_route.odb"}
PNR_LAYOUT_KEYS = {"image", "image_sha256", "image_px", "image_bytes", "webp_quality", "thumb", "thumb_sha256",
                   "thumb_px", "thumb_bytes", "render_png_sha256", "render_png_px", "run_seed", "odb_sha256", "die_um",
                   "core_um", "view", "caption"}
PNR_LEC_OK = "6_final:IDENTICAL"                 # the flow's equivalence check, its positive line (never its absence)
PNR_SEED_MAX = 2 ** 31 - 1
PNR_PICTURE_MAX_BYTES = 300_000
PNR_PICTURE_MAX_SIDE = 1600
PNR_THUMB_SIDE = 640
# the words a design without a bound routed result shows, by its status (public text: the site shows them)
PNR_PENDING = "not routed yet: place and route pending"
PNR_FAILED = "place and route failed: its run did not finish with DRC 0 and an identical netlist"
PNR_FAILED_REF = ("place and route failed: its routed netlist is not shown equal to the design's netlist by the "
                  "reference-against-routed equivalence check: ")
ASAP7PNR_BOARD_NOTE = ("Course: ASAP7 placed and routed (decided 2026-11-11/12): each design's ASAP7 netlist placed and "
                       "routed by OpenROAD-flow-scripts from one pinned image (score/pnr/pins.json), one run at the "
                       "seed its request names; area = the routed netlist's cells, time = the clock period minus the "
                       "worst setup slack with the wires extracted (x cycles on a clocked task). The results are "
                       "`leaderboard/asap7pnr/<task>.json`; a record without a bound result is not ranked here.")


def asap7pnr_identity(pins_path=PNR_PINS):
    """The routed course's pins (score/pnr/pins.json `course`: exactly PNR_PINNED), or None if they cannot be read."""
    try:
        with open(pins_path, encoding="utf-8") as fh:
            course = json.load(fh)["course"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return course if isinstance(course, dict) and set(course) == set(PNR_PINNED) else None


def asap7pnr_path(task_name, pnr_dir=ASAP7PNR_DIR):
    return os.path.join(pnr_dir, f"{task_name}.json")


def pnr_settings_sha256(settings):
    """The sha256 of a request's settings as the course records it (sorted keys, no spaces)."""
    return sha256_bytes(json.dumps(settings, sort_keys=True, separators=(",", ":")).encode())


def _half_even(x):
    from decimal import ROUND_HALF_EVEN, Decimal
    return int(Decimal(x).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


def webp_size(data):
    """(width, height) of a WebP picture from its header (VP8, VP8L or VP8X), or None for anything else."""
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    kind = data[12:16]
    if kind == b"VP8X":
        return (1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little"))
    if kind == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
        return (int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF)
    if kind == b"VP8L" and data[20] == 0x2F:
        b = int.from_bytes(data[21:25], "little")
        return (1 + (b & 0x3FFF), 1 + ((b >> 14) & 0x3FFF))
    return None


def pnr_lec_reference_problems(lr, netlist_sha256):
    """Why a run's `lec_reference` (the reference-against-routed check) does not make it valid: not the record
    (PNR_LEC_REF_KEYS, sha256s), a verdict other than IDENTICAL, or a reference that is not the entry's netlist
    (`netlist_sha256`, the bound netlist). [] for a valid one. Pure."""
    if not (isinstance(lr, dict) and set(lr) == PNR_LEC_REF_KEYS
            and all(isinstance(lr[k], str) and SHA_RE.fullmatch(lr[k]) for k in PNR_LEC_REF_KEYS - {"verdict"})):
        return ["lec_reference must be the reference-against-routed check's record: {verdict, log_sha256, "
                "config_sha256, reference_sha256, routed_lec_sha256}"]
    p = []
    if lr["verdict"] != PNR_LEC_REF_OK:
        p.append(f"a valid run has the reference-against-routed check's {PNR_LEC_REF_OK} (its verdict is "
                 f"{lr['verdict']!r})")
    if lr["reference_sha256"] != netlist_sha256:
        p.append("the reference-against-routed check's reference is not the entry's netlist_sha256")
    return p


def _pnr_run_problems(r, e):
    """What is wrong with one run of an entry (`asap7pnr_file_problems`). Pure."""
    from decimal import Decimal, InvalidOperation
    want = PNR_RUN_OK_KEYS if r.get("status") == "ok" else PNR_RUN_KEYS | {"error"}
    if set(r) != want:
        return [f"keys {sorted(set(r) ^ want)} unexpected or missing"]
    p = []
    if r["role"] not in PNR_ROLES:
        p.append(f"role {r['role']!r} is not scoring, spread or verification")
    if not (_nat(r["seed"]) and 1 <= r["seed"] <= PNR_SEED_MAX):
        p.append("seed is not an integer in 1..2^31-1")
    for h in ("settings_sha256", "config_mk_sha256", "sdc_sha256"):
        if not (isinstance(r[h], str) and SHA_RE.fullmatch(r[h])):
            p.append(f"{h} is not a sha256")
    if r["settings_sha256"] != (e.get("request") or {}).get("settings_sha256"):
        p.append("settings_sha256 is not the request's")
    if r["status"] != "ok":
        return p
    if r["drc"] != 0 or r["lec"] != [PNR_LEC_OK]:
        p.append(f"a valid run has detailed-route DRC 0 and the equivalence check's {PNR_LEC_OK}")
    p += pnr_lec_reference_problems(r.get("lec_reference"), e.get("netlist_sha256"))
    if not all(_nat(r[k]) for k in ("area_e5um2", "delay_ps", "time_ps", "exact")):
        return p + ["area_e5um2, delay_ps, time_ps and exact must be non-negative integers"]
    o, a0 = r["orfs"], e.get("a0_asap7") or {}
    try:
        period, ws, pmin = Decimal(o["sdc_period"]), Decimal(o["setup_ws"]), Decimal(o["period_min"])
        std, tap = Decimal(o["area_stdcell"]), Decimal(o["area_tap_cell"] or "0")
    except (KeyError, TypeError, InvalidOperation):
        return p + ["orfs must carry sdc_period, setup_ws, period_min, area_stdcell and area_tap_cell as decimal text"]
    if period != Decimal(a0.get("delay_ps", -1)):
        p.append("the SDC period is not the ASAP7 view's delay (a0_asap7.delay_ps)")
    if _half_even(period - ws) != r["delay_ps"] or abs(period - ws - pmin) > Decimal("0.01"):
        p.append("delay_ps is not half-even(sdc_period - setup_ws), or that is not ORFS's period_min")
    half = Decimal(1).scaleb(std.as_tuple().exponent) / 2
    if abs(Decimal(r["area_e5um2"]) / 100000 - (std - tap)) > half + Decimal("0.000005"):
        p.append("area_e5um2 is beyond ORFS's printed precision of area_stdcell - area_tap_cell")
    if r["time_ps"] != r["delay_ps"] * (e.get("cycles") or 1) or r["exact"] != r["area_e5um2"] * r["time_ps"]:
        p.append("time_ps is not cycles x delay_ps, or exact is not area_e5um2 x time_ps")
    arts = r["artifacts"]
    if not (isinstance(arts, dict) and set(arts) == PNR_ARTIFACTS
            and all(isinstance(v, str) and SHA_RE.fullmatch(v) for v in arts.values())):
        p.append("artifacts must be the nine files' sha256")
    elif arts["1_2_yosys.v"] != e.get("netlist_sha256"):
        p.append("the placed netlist (1_2_yosys.v) is not the entry's netlist_sha256")
    return p


def _pnr_scores(e):
    """An entry's scores as its runs give them: {v_owner: the run at the request's seed (THE score), v_median: the
    middle of seeds 1-3 by (exact, seed) where three valid runs exist (an unranked extra)}, and its status."""
    from decimal import ROUND_HALF_EVEN, Decimal
    runs = [r for r in e.get("runs") or [] if isinstance(r, dict)]
    scoring = next((r for r in runs if r.get("role") == "scoring"), None)
    status = "pending" if scoring is None else ("measured" if scoring.get("status") == "ok" else "failed")
    vo = None
    if status == "measured":
        vo = {"seed": scoring["seed"], "area_e5um2": scoring["area_e5um2"], "time_ps": scoring["time_ps"],
              "exact": scoring["exact"], "um2ns": scoring["exact"] / 1e8}
    ok = [r for r in runs if r.get("role") in ("scoring", "spread") and r.get("status") == "ok"]
    vm = None
    if len(ok) == 3:
        o3 = sorted(ok, key=lambda r: (r["exact"], r["seed"]))
        spread = (Decimal(o3[2]["exact"] - o3[0]["exact"]) * 100 / o3[1]["exact"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_EVEN)
        vm = {"seeds": sorted(r["seed"] for r in ok), "median_seed": o3[1]["seed"],
              "area_e5um2": o3[1]["area_e5um2"], "time_ps": o3[1]["time_ps"], "exact": o3[1]["exact"],
              "um2ns": o3[1]["exact"] / 1e8, "spread_pct": f"{spread:.2f}"}
    return {"v_owner": vo, "v_median": vm}, status


def _pnr_entry_problems(e, task):
    """What is wrong with one entry of a routed table (`asap7pnr_file_problems`). Pure."""
    p = []
    for h in ("sv_sha256", "netlist_sha256", "scored_netlist_sha256"):
        if not (isinstance(e[h], str) and SHA_RE.fullmatch(e[h])):
            p.append(f"{h} is not a sha256")
    of = e["of"]
    if not (isinstance(of, list) and of and all(isinstance(x, str) and ASAP7_OF_RE.fullmatch(x) for x in of)
            and of == sorted(set(of))):
        p.append("`of` must be a sorted, non-empty list of record:<hash>, reference:<stem>, baseline:<stem>")
    else:
        recs = [x[len("record:"):] for x in of if x.startswith("record:")]
        if e["record"] != (recs[0] if recs else None):
            p.append("`record` is not the record `of` names")
    cycles = e["cycles"]
    if cycles is not None and not (_nat(cycles) and cycles >= 1):
        p.append("cycles is neither null nor a positive integer")
    a0 = e["a0_asap7"]
    if not (isinstance(a0, dict) and set(a0) == {"area_e5um2", "delay_ps", "time_ps"} and all(_nat(v) for v in a0.values())):
        p.append("a0_asap7 must be {area_e5um2, delay_ps, time_ps}, non-negative integers")
    elif a0["time_ps"] != a0["delay_ps"] * (cycles or 1):
        p.append("a0_asap7.time_ps is not cycles x delay_ps")
    if PNR_QUEUED_KEY in e and not (e.get("status") == "pending" and e.get("runs") == []
                                    and isinstance(e[PNR_QUEUED_KEY], str)
                                    and PNR_QUEUED_RE.fullmatch(e[PNR_QUEUED_KEY])):
        p.append(f"`{PNR_QUEUED_KEY}` is a date (YYYY-MM-DD) on a pending entry only (one with no run)")
    shares = e.get(PNR_SHARES_KEY)
    if PNR_SHARES_KEY in e:
        if not (isinstance(shares, str) and SHA_RE.fullmatch(shares)) or shares == e["sv_sha256"]:
            p.append(f"`{PNR_SHARES_KEY}` is the sv_sha256 of another design's entry")
        if (e["runs"], e["scores"], e["status"], e["layout"]) != ([], {"v_owner": None, "v_median": None}, PNR_SHARED,
                                                                 None) or PNR_QUEUED_KEY in e:
            p.append(f"an entry that shares another design's run has status {PNR_SHARED!r}, no run, no scores, no "
                     f"layout and no `{PNR_QUEUED_KEY}`")
    rq, seed = e["request"], None
    if not (isinstance(rq, dict) and set(rq) == PNR_REQUEST_KEYS):
        p.append("request must be exactly {source, seed, settings, settings_sha256}")
    else:
        seed = rq["seed"] if _nat(rq["seed"]) and 1 <= rq["seed"] <= PNR_SEED_MAX else None
        if seed is None:
            p.append("the request's seed is not an integer in 1..2^31-1")
        if rq["source"] not in PNR_REQUEST_SOURCES or (rq["source"] == "default" and rq["seed"] != 1):
            p.append("the request's source is not default (seed 1), record or drawn")
        if not isinstance(rq["settings"], dict) or rq["settings_sha256"] != pnr_settings_sha256(rq["settings"]):
            p.append("the request's settings_sha256 is not its settings' sha256")
    runs = e["runs"]
    if not (isinstance(runs, list) and all(isinstance(r, dict) for r in runs)):
        return p + ["runs is not a list of objects"]
    roles = [(r.get("role"), r.get("seed")) for r in runs]
    if any(role not in PNR_ROLES or not _nat(s) for role, s in roles) or roles != sorted(
            roles, key=lambda x: (PNR_ROLES[x[0]], x[1])):
        p.append("runs are not in order: the scoring run, the spread runs by seed, then the verification runs")
    if sum(1 for role, _ in roles if role == "scoring") > 1:
        p.append("more than one scoring run")
    for i, r in enumerate(runs):
        p += [f"runs[{i}]: {x}" for x in _pnr_run_problems(r, e)]
        if r.get("role") == "spread" and seed is not None and r.get("seed") == seed:
            p.append(f"runs[{i}]: a spread run at the request's seed")
        if r.get("role") == "scoring" and seed is not None and r.get("seed") != seed:
            p.append(f"runs[{i}]: the scoring run is not at the request's seed")
    if p:
        return p
    if PNR_SHARES_KEY in e:
        return p
    scores, status = _pnr_scores(e)
    if e["status"] != status:
        p.append(f"status is {e['status']!r}, its runs make it {status!r}")
    if e["scores"] != scores:
        p.append("scores are not the ones its runs give (v_owner: the run at the request's seed; v_median: the middle "
                 "of three seeds)")
    L = e["layout"]
    if L is None:
        if status == "measured":
            p.append("a measured design without its layout picture")
        return p
    if not (isinstance(L, dict) and set(L) == PNR_LAYOUT_KEYS):
        return p + [f"layout keys must be exactly {', '.join(sorted(PNR_LAYOUT_KEYS))}"]
    scoring = next(r for r in runs if r["role"] == "scoring")
    if status != "measured" or L["run_seed"] != scoring["seed"] or L["odb_sha256"] != scoring["artifacts"]["6_final.odb"]:
        p.append("the picture is not of the scoring run (its seed, its 6_final.odb)")
    if f"seed {scoring['seed']}" not in str(L["caption"]) or "scored" not in str(L["caption"]):
        p.append("the caption does not name the scored run and its seed")
    sv16 = e["sv_sha256"][:16]
    for key, want in (("image", f"{PNR_LAYOUTS}/{task}/{sv16}.webp"), ("thumb", f"{PNR_LAYOUTS}/{task}/{sv16}.thumb.webp")):
        if L[key] != want:
            p.append(f"layout.{key} is {L[key]!r}, not {want!r}")
        px, size = L[f"{key}_px"], L[f"{key}_bytes"]
        if not (isinstance(L[f"{key}_sha256"], str) and SHA_RE.fullmatch(L[f"{key}_sha256"])):
            p.append(f"layout.{key}_sha256 is not a sha256")
        if not (isinstance(px, list) and len(px) == 2 and all(_nat(v) and v > 0 for v in px)):
            p.append(f"layout.{key}_px is not [width, height]")
        elif max(px) > (PNR_THUMB_SIDE if key == "thumb" else PNR_PICTURE_MAX_SIDE) or (key == "thumb" and max(px) != PNR_THUMB_SIDE):
            p.append(f"layout.{key}_px {px}: the long side must be {PNR_THUMB_SIDE} for a thumbnail, at most "
                     f"{PNR_PICTURE_MAX_SIDE} for the picture")
        if not (_nat(size) and 0 < size <= PNR_PICTURE_MAX_BYTES):
            p.append(f"layout.{key}_bytes is not 1..{PNR_PICTURE_MAX_BYTES:,}")
    return p


def asap7pnr_file_problems(data, task_name=None):
    """What is wrong with the contents of a leaderboard/asap7pnr/<task>.json (a list of strings; [] for a good file).
    Pure: the shape, the order, and every number that the file itself determines (the delay from ORFS's raw texts,
    half-even; the area within ORFS's printed precision; time, exact; the scores from the runs; the picture of the
    scoring run, its in-tree path and sizes; one picture per netlist). Whether the entries are bound to the task's designs
    is `asap7pnr_status`'s, the picture files' bytes `asap7pnr_picture_problems`'s."""
    if not isinstance(data, dict):
        return ["not a JSON object"]
    p = []
    keys = {k for k in data if not k.startswith("_")}
    if keys != PNR_TOP_KEYS:
        p.append(f"keys {sorted(keys ^ PNR_TOP_KEYS)} unexpected or missing")
    if data.get("schema") == ASAP7PNR_PREVIOUS_SCHEMA:
        return [f"stale: schema {ASAP7PNR_PREVIOUS_SCHEMA!r}, not {ASAP7PNR_SCHEMA!r}: made before the reference-"
                "against-routed equivalence check was a validity condition (decided 2026-11-13); its runs must be "
                "checked and collected again"]
    if data.get("schema") != ASAP7PNR_SCHEMA:
        p.append(f"schema is {data.get('schema')!r}, not {ASAP7PNR_SCHEMA!r}")
    if task_name is not None and data.get("task") != task_name:
        p.append(f"task is {data.get('task')!r}, not {task_name!r}")
    if not isinstance(data.get("scoring_point"), dict):
        p.append("scoring_point must be an object")
    av = data.get("asap7_view")
    if not (isinstance(av, dict) and set(av) == {"identity", "ppa_script_sha256"} and isinstance(av["identity"], dict)
            and set(av["identity"]) == set(ASAP7_IDENTITY) and all(isinstance(v, str) for v in av["identity"].values())
            and isinstance(av["ppa_script_sha256"], str) and SHA_RE.fullmatch(av["ppa_script_sha256"])):
        p.append("asap7_view must be {identity: the ASAP7 view's identity, ppa_script_sha256}")
    course = data.get("course")
    if not (isinstance(course, dict) and set(course) == PNR_COURSE_KEYS and course.get("ranked") == "v_owner"):
        p.append(f"course must name exactly {', '.join(sorted(PNR_COURSE_KEYS))}, ranked v_owner")
    designs = data.get("designs")
    if not isinstance(designs, list):
        return p + ["designs is not a list"]
    shas = [e.get("sv_sha256") for e in designs if isinstance(e, dict)]
    if shas != sorted(x for x in shas if isinstance(x, str)) or len(set(shas)) != len(shas):
        p.append("designs are not in sv_sha256 order, or a design file is listed twice")
    picture, firsts, by_sha = {}, {}, {}
    for k, e in enumerate(designs):
        if not isinstance(e, dict) or set(e) - {PNR_QUEUED_KEY, PNR_SHARES_KEY} != PNR_ENTRY_KEYS:
            p.append(f"designs[{k}]: keys must be exactly {', '.join(sorted(PNR_ENTRY_KEYS))} (and, on a pending entry, "
                     f"{PNR_QUEUED_KEY}; on one that shares another design's run, {PNR_SHARES_KEY})")
            continue
        where = f"designs[{k}] ({str(e['sv_sha256'])[:12]})"
        by_sha[e["sv_sha256"]] = e
        p += [f"{where}: {x}" for x in _pnr_entry_problems(e, data.get("task"))]
        if isinstance(e["layout"], dict) and isinstance(e["netlist_sha256"], str):
            if picture.setdefault(e["netlist_sha256"], e["layout"].get("render_png_sha256")) \
                    != e["layout"].get("render_png_sha256"):
                p.append(f"{where}: two pictures for one netlist")
        if PNR_SHARES_KEY not in e and isinstance(e["netlist_sha256"], str):
            firsts.setdefault(e["netlist_sha256"], []).append(e)
    # one run per netlist: each entry that shares names the entry of its netlist that holds the run
    for k, e in enumerate(designs):
        if not isinstance(e, dict) or not isinstance(e.get(PNR_SHARES_KEY), str):
            continue
        first = by_sha.get(e[PNR_SHARES_KEY])
        if first is None or PNR_SHARES_KEY in first or (first.get("netlist_sha256"), first.get("cycles")) != (
                e.get("netlist_sha256"), e.get("cycles")):
            p.append(f"designs[{k}] ({str(e['sv_sha256'])[:12]}): `{PNR_SHARES_KEY}` names no entry of this table "
                     "that holds the run of the same netlist (the same netlist_sha256 and cycles, no `shares` itself)")
    for netlist, es in firsts.items():       # the form before the rule: one request, one run, recorded in each entry
        if len(es) < 2:
            continue
        seeds = {(e.get("request") or {}).get("seed") for e in es}
        runs = {(r.get("seed"), json.dumps(r.get("artifacts"), sort_keys=True)) for e in es for r in e["runs"]
                if isinstance(r, dict) and r.get("role") == "scoring" and r.get("status") == "ok"}
        if len(seeds) != 1 or len(runs) > 1:
            p.append(f"netlist {netlist[:12]}: {len(es)} entries hold runs or requests of it ("
                     + ", ".join(e["sv_sha256"][:12] for e in es) + ") at different seeds or with different runs: one "
                     f"run per netlist, the first request's; a later design file shares it (`{PNR_SHARES_KEY}`, "
                     "`asap7pnr --share`)")
    return p


def read_asap7pnr(task_name, pnr_dir=ASAP7PNR_DIR):
    """(the task's routed table, None), (None, why) for a file that cannot be read, is not in its deterministic form
    (`json.dumps(indent=1, sort_keys=True)` + newline, as written) or is malformed, or (None, None) when the task has
    none."""
    path = asap7pnr_path(task_name, pnr_dir)
    if not os.path.isfile(path):
        return None, None
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        data = json.loads(text)
    except (OSError, ValueError) as e:
        return None, f"{os.path.relpath(path, SVGOLF)}: not JSON: {e}"
    bad = asap7pnr_file_problems(data, task_name)
    if text != json.dumps(data, indent=1, sort_keys=True) + "\n":
        bad = ["not in its written form (json.dumps(indent=1, sort_keys=True) and a newline)"] + bad
    if bad:
        return None, f"{os.path.relpath(path, SVGOLF)}: " + "; ".join(bad[:5])
    return data, None


def load_asap7pnr(task_name, pnr_dir=ASAP7PNR_DIR, warn=None):
    """The task's routed table (`read_asap7pnr`), or None (`warn` is told why, for a file that is there but bad)."""
    data, why = read_asap7pnr(task_name, pnr_dir)
    if why and warn:
        warn(f"{why}: its routed results are not used")
    return data


def asap7pnr_entry(table, sv_sha256):
    """The entry of a routed table for the design file with this sha256, or None."""
    if not isinstance(table, dict):
        return None
    return next((e for e in table.get("designs") or [] if e.get("sv_sha256") == sv_sha256), None)


def asap7pnr_table_mismatch(table, a7_table, *, task=None, pins=None):
    """Why a routed table as a whole is STALE (another scoring point than `task`'s, another ASAP7 view than `a7_table`'s
    identity and ppa.py hash, another course than the pins `pins`), or None. Pure."""
    if task is not None and table.get("scoring_point") != scoring_point(task):
        return f"stale: routed at {table.get('scoring_point')}, the task's scoring point is {scoring_point(task)}"
    view = {"identity": (a7_table or {}).get("identity"), "ppa_script_sha256": (a7_table or {}).get("ppa_script_sha256")}
    if a7_table is not None and table.get("asap7_view") != view:
        return "stale: routed from another ASAP7 view (identity or ppa.py) than the current one"
    if pins is not None:
        diff = sorted(k for k in PNR_PINNED if (table.get("course") or {}).get(k) != pins.get(k))
        if diff:
            return "stale: routed under another image, flow or settings than the pinned ones (" + ", ".join(diff) + ")"
    return None


def asap7pnr_rebind(table, a7_table, *, today=None):
    """A routed table bound again to the current ASAP7 view `a7_table` (`asap7pnr --rebind`, decided 2026-11-24, when
    the rating build changed): a run places the design's ASAP7 netlist (the entry's `netlist_sha256`, the view's
    `repaired_sha256`, which ppa.py writes itself), so an entry whose placed netlist, cycles and ASAP7 A0' columns are
    still the view's entry's is the same run of the same netlist, and only the scored sky130 netlist it was derived
    from is named anew (`scored_netlist_sha256`: Yosys's file, whose first line names the build). An entry whose ASAP7
    netlist changed is no run of the design any more: it becomes PENDING again, with its stored request (the seed is
    never changed) and the view's new netlist, until the course host routes it again (its old run stays in the
    repository's history). An entry that shares another design's run (`shares`) still shares it while the two have one
    netlist; otherwise it is pending, at its own stored request. An entry of a design the view does not weigh is left
    as it is. The table's `asap7_view`
    becomes the view's. Returns (the new table, the sv_sha256 of the entries named anew, the sv_sha256 of the entries
    made pending again). Pure."""
    new = copy.deepcopy(table)
    new["asap7_view"] = {"identity": (a7_table or {}).get("identity"),
                         "ppa_script_sha256": (a7_table or {}).get("ppa_script_sha256")}
    rebound, pending, was_shared = [], [], {}
    for i, e in enumerate(new.get("designs") or []):
        a7 = asap7_entry(a7_table, e.get("sv_sha256"))
        if a7 is None:
            continue
        a0 = {"area_e5um2": a7.get("area_e5um2"), "delay_ps": a7.get("delay_ps"), "time_ps": a7.get("time_ps")}
        if (e.get("netlist_sha256"), e.get("cycles"), e.get("a0_asap7")) == (a7.get("repaired_sha256"),
                                                                             a7.get("cycles"), a0):
            if e.get("scored_netlist_sha256") != a7.get("netlist_sha256"):
                e["scored_netlist_sha256"] = a7.get("netlist_sha256")
                rebound.append(e.get("sv_sha256"))
            continue
        new["designs"][i] = {"sv_sha256": e.get("sv_sha256"), "of": e.get("of"), "record": e.get("record"),
                             "netlist_sha256": a7.get("repaired_sha256"), "scored_netlist_sha256": a7.get("netlist_sha256"),
                             "cycles": a7.get("cycles"), "a0_asap7": a0, "request": copy.deepcopy(e.get("request")),
                             "runs": [], "scores": {"v_owner": None, "v_median": None}, "status": "pending",
                             "layout": None, PNR_QUEUED_KEY: today or pnr_today()}
        if PNR_SHARES_KEY in e:
            was_shared[e.get("sv_sha256")] = e[PNR_SHARES_KEY]
        pending.append(e.get("sv_sha256"))
    # one run per netlist: an entry that shared a run still shares it when it and the run's entry have one netlist
    # again; one whose netlist is no longer that entry's waits for a run of its own, at its own stored request
    for i, e in enumerate(new.get("designs") or []):
        sv = e.get("sv_sha256")
        target = e.get(PNR_SHARES_KEY) or was_shared.get(sv)
        if target is None:
            continue
        first = asap7pnr_entry(new, target)
        same = first is not None and PNR_SHARES_KEY not in first and (first.get("netlist_sha256"), first.get("cycles")) \
            == (e.get("netlist_sha256"), e.get("cycles"))
        if same:
            e.pop(PNR_QUEUED_KEY, None)
            e.update({"status": PNR_SHARED, PNR_SHARES_KEY: target})
            if sv in pending:
                pending.remove(sv)
        elif PNR_SHARES_KEY in e:
            e.pop(PNR_SHARES_KEY)
            e.update(status="pending", **{PNR_QUEUED_KEY: today or pnr_today()})
            pending.append(sv)
    return new, rebound, pending


def asap7pnr_run_entry(table, sv_sha256):
    """The entry that holds the run of a design file's netlist: its own, or, for an entry that shares another design's
    run (`shares`, decided 2026-11-27: one run per netlist), that design's entry when it is of the same netlist and
    cycles and shares nothing itself; None without an entry, or when the one it names is not such an entry. Pure."""
    e = asap7pnr_entry(table, sv_sha256)
    if e is None or PNR_SHARES_KEY not in e:
        return e
    first = asap7pnr_entry(table, e[PNR_SHARES_KEY])
    if first is None or PNR_SHARES_KEY in first or (first.get("netlist_sha256"), first.get("cycles")) != (
            e.get("netlist_sha256"), e.get("cycles")):
        return None
    return first


def asap7pnr_status(table, a7_table, sv_sha256, *, task=None, pins=None):
    """(status, reason, entry) of one design file on the routed course. "bound" (reason None): its entry is shown.
    A design whose entry shares another design's run (`shares`: one run per netlist) is given that run's status, and
    the entry returned is the one that holds the run (its numbers, its picture), after its own binding is checked.
    Else no routed number is shown: "pending" (no routed table or no entry for the file: PNR_PENDING; or an entry whose
    scoring run is not made yet), "failed" (its scoring run did not pass, or, whatever its status says, it has no
    reference-against-routed check IDENTICAL against the entry's netlist: `lec_reference`), "stale"
    (`asap7pnr_table_mismatch`, or a request with settings the course does not take yet) or "unbound" (the ASAP7 view
    has no entry for the file, or the entry's placed or scored netlist or cycles are not that entry's). Pure."""
    if table is None:
        return "pending", PNR_PENDING, None
    e = asap7pnr_entry(table, sv_sha256)
    if e is None:
        return "pending", PNR_PENDING, None
    stale = asap7pnr_table_mismatch(table, a7_table, task=task, pins=pins)
    if stale:
        return "stale", stale, e
    a7 = asap7_entry(a7_table, sv_sha256)
    if a7 is None:
        return "unbound", "unbound: the ASAP7 view has no netlist of this design to bind its routed result to", e
    if (e.get("netlist_sha256"), e.get("scored_netlist_sha256"), e.get("cycles")) != (
            a7.get("repaired_sha256"), a7.get("netlist_sha256"), a7.get("cycles")):
        return "unbound", "unbound: its routed netlist is not this design's ASAP7 netlist", e
    if PNR_SHARES_KEY in e:                 # one run per netlist: the run of the netlist's first request is its result
        first = asap7pnr_run_entry(table, sv_sha256)
        if first is None:
            return "unbound", ("unbound: it shares the run of a design whose entry does not hold a run of this "
                               "netlist"), e
        e = first
    if (e.get("request") or {}).get("settings") != {}:
        return "stale", "stale: routed with layout settings the course does not take yet", e
    if e.get("status") == "pending":
        return "pending", PNR_PENDING, e
    vo = (e.get("scores") or {}).get("v_owner")
    if e.get("status") != "measured" or vo is None:
        return "failed", PNR_FAILED, e
    scoring = next((r for r in e.get("runs") or [] if isinstance(r, dict) and r.get("role") == "scoring"), None)
    lr = (scoring or {}).get("lec_reference")
    if pnr_lec_reference_problems(lr, e.get("netlist_sha256")):
        said = lr.get("verdict") if isinstance(lr, dict) else None
        if not isinstance(said, str) or not said:
            what = "not made: the run has no record of it"
        elif said != PNR_LEC_REF_OK:
            what = f"its verdict is {said}"
        else:
            what = "its record names another reference netlist than the design's"
        return "failed", PNR_FAILED_REF + what, e
    return "bound", None, e


def asap7pnr_columns(rec, a7_table, table, pins=None, task=None):
    """{area_e5um2, time_ps, cycles, period_ps} of a record on the routed course (`cycles`, `period_ps` None for a
    combinational record, as `ranked_columns`): its scoring run's, from its entry in `table` when the record's ASAP7
    view entry is bound to it (`asap7_binding_problems`) and its routed entry is BOUND under the full rule
    (`asap7pnr_status` with `task`, the table's scoring point included, as `unranked_reason` applies it); else None.
    Without `task` the rule cannot be applied in full, so there is no routed number."""
    if task is None:
        return None
    sha = ((rec.get("files") or {}).get("sv") or {}).get("sha256")
    a7 = asap7_entry(a7_table, sha)
    if a7 is None or asap7_binding_problems(a7, rec):
        return None
    status, _why, e = asap7pnr_status(table, a7_table, sha, task=task, pins=pins)
    if status != "bound":
        return None
    vo = e["scores"]["v_owner"]
    run = next(r for r in e["runs"] if r["role"] == "scoring")
    clocked = e["cycles"] is not None
    return {"area_e5um2": vo["area_e5um2"], "time_ps": vo["time_ps"], "cycles": e["cycles"] if clocked else None,
            "period_ps": run["delay_ps"] if clocked else None}


def asap7pnr_mismatch(rec, task, a7_table, table, *, a7_identity=None, pins=None, flow=None):
    """Why `rec` has no routed score on the routed course (the course's half of `unranked_reason`), or None. Pure."""
    why = asap7_mismatch(rec, task, a7_table, identity=a7_identity, flow=flow)
    if why:
        return f"not routed: no ASAP7 netlist bound to it ({why})"
    status, reason, _e = asap7pnr_status(table, a7_table, rec["files"]["sv"]["sha256"], task=task, pins=pins)
    return None if status == "bound" else reason


def asap7pnr_picture_problems(entry, root=SVGOLF):
    """Where an entry's layout picture and thumbnail (site/layouts/<task>/) are not the files it records: missing, or
    another sha256, size or pixel size (from the WebP header). [] for an entry without a picture."""
    L, p = entry.get("layout"), []
    if not isinstance(L, dict):
        return p
    for key in ("image", "thumb"):
        path = os.path.join(root, *str(L.get(key, "")).split("/"))
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            p.append(f"{L.get(key)}: missing")
            continue
        if sha256_bytes(data) != L.get(f"{key}_sha256") or len(data) != L.get(f"{key}_bytes") \
                or list(webp_size(data) or ()) != L.get(f"{key}_px"):
            p.append(f"{L.get(key)}: not the picture the entry records (sha256, bytes or pixel size)")
    return p


def asap7pnr_check(task, a7_table, table, designs, *, pins=None, root=SVGOLF):
    """Check a task's routed table against the designs the course shows (`asap7_designs`, the ASAP7 view's set):
    (fails, notes, {status: [design tags]}). FAIL: a design that is "failed", "stale" or "unbound", or a picture that is
    not its file. Notes (not failures): a design not routed yet ("pending": the course is filled after the record), an
    entry for no design of the task now (never shown)."""
    fails, notes, by = [], [], {}
    for sha in sorted(designs):
        who = ", ".join(designs[sha]["of"])
        status, why, e = asap7pnr_status(table, a7_table, sha, task=task, pins=pins)
        by.setdefault(status, []).append(who)
        own = asap7pnr_entry(table, sha) if table else None
        if own is not None and PNR_SHARES_KEY in own and e is not own:
            notes.append(f"{who}: shares the run of {', '.join(e['of'])} ({e['sv_sha256'][:12]}): one run per netlist")
        if status == "pending":
            q = asap7pnr_queued(table, sha)
            notes.append(f"{who}: {why}" + (f" (queued since {q})" if q else ""))
        elif status != "bound":
            fails.append(f"{who}: {why}")
        if status == "bound":
            fails += [f"{who}: {x}" for x in asap7pnr_picture_problems(e, root)]
    for e in (table or {}).get("designs") or []:
        if e["sv_sha256"] not in designs:
            notes.append(f"an entry for no design of the task now ({', '.join(e['of'])}, {e['sv_sha256'][:12]}): "
                         "never shown")
    return fails, notes, by


def _draw_seed():
    """A seed drawn from the operating system's random source, 1..2^31-1."""
    import secrets
    return secrets.randbelow(PNR_SEED_MAX) + 1


def pnr_today():
    """Today's UTC date, YYYY-MM-DD: what a pending entry's `queued` says when it is written."""
    return datetime.datetime.now(datetime.timezone.utc).date().isoformat()


def asap7pnr_queued(table, sv_sha256):
    """Since when a design file waits for its run (its pending entry's `queued` date; for one that shares another
    design's run, that design's), or None: no entry, a routed one, or a pending one made before the key. Pure."""
    e = asap7pnr_run_entry(table, sv_sha256) if table else None
    if e is None or e.get("status") != "pending":
        return None
    return e.get(PNR_QUEUED_KEY)


def asap7pnr_late(table, today=None, days=PNR_QUEUE_WARN_DAYS):
    """[(sv_sha256, queued date, days waited)] of the pending entries of a routed table queued more than `days` days
    before `today` (default: today's UTC date): what `asap7pnr` and `verify` warn about (decided 2026-11-27: a round
    routes its designs, CONTRIBUTING.md section 11). Pure but for the default date."""
    now = datetime.date.fromisoformat(today or pnr_today())
    late = []
    for e in (table or {}).get("designs") or []:
        q = e.get(PNR_QUEUED_KEY) if e.get("status") == "pending" else None
        if isinstance(q, str) and PNR_QUEUED_RE.fullmatch(q):
            waited = (now - datetime.date.fromisoformat(q)).days
            if waited > days:
                late.append((e["sv_sha256"], q, waited))
    return late


def pnr_request(seed=None, *, draw=None):
    """The request of a design not routed yet (schema svgolf-asap7pnr/3 `request`): source "record" with the seed it
    names, or, without one, source "drawn" with a seed drawn once (`draw`, default the operating system's random source:
    `secrets`); settings {} (the course takes none yet). ValueError for a seed outside 1..2^31-1."""
    source = "record" if seed is not None else "drawn"
    if seed is None:
        seed = (draw or _draw_seed)()
    if not (_nat(seed) and 1 <= seed <= PNR_SEED_MAX):
        raise ValueError(f"seed {seed!r} is not an integer in 1..2^31-1")
    return {"source": source, "seed": seed, "settings": {}, "settings_sha256": pnr_settings_sha256({})}


def asap7pnr_request(table, a7_table, designs, sv_sha256, seed=None, *, draw=None, today=None):
    """The request of a design file on the routed course, made or read (`asap7pnr --request`). Returns (new table or
    None, request, what happened, refusal or None); pure but for the draw. A design file with an entry keeps its
    request: asked without a seed, or with the seed its `record` request names, the stored request is returned
    unchanged (new table None); asked for anything else it is REFUSED (an entry with a scoring run: its run stands; a
    pending one: a stored request is never changed, so a drawn seed cannot be drawn again). A design file without an
    entry gets a PENDING entry (no run; `of`, netlists, cycles and the cells-only numbers from the ASAP7 view) with the
    request: source "record" and the named seed, or "drawn" and a seed drawn now. Refused: a file the task's pages do
    not show, one the ASAP7 view has no netlist for, a task without a routed table."""
    if table is None:
        return None, None, None, "the task has no routed table (leaderboard/asap7pnr/<task>.json) yet"
    if sv_sha256 not in designs:
        return None, None, None, "not a design file the task's pages show (a record, a proved reference or a baseline)"
    a7 = asap7_entry(a7_table, sv_sha256)
    if a7 is None:
        return None, None, None, ("the ASAP7 view has no netlist of it yet: `leaderboard.py asap7 --write --task T` "
                                  "weighs it first")
    old = asap7pnr_entry(table, sv_sha256)
    if old is not None:
        rq = old.get("request") or {}
        routed = any(r.get("role") == "scoring" for r in old.get("runs") or [])
        if PNR_SHARES_KEY in old:
            if seed is None or (rq.get("source") == "record" and rq.get("seed") == seed):
                return None, copy.deepcopy(rq), (f"shared: its stored request; it shares the run of "
                                                 f"{old[PNR_SHARES_KEY][:12]} (one run per netlist)"), None
            return None, copy.deepcopy(rq), None, (f"it shares the run of {old[PNR_SHARES_KEY][:12]} (one run per "
                                                   "netlist): its stored request is not changed and makes no run")
        if seed is None or (rq.get("source") == "record" and rq.get("seed") == seed):
            what = "routed: its stored request" if routed else "pending: its stored request"
            return None, copy.deepcopy(rq), what, None
        if routed:
            return None, copy.deepcopy(rq), None, (f"already routed at the request's seed {rq.get('seed')} "
                                                   f"({rq.get('source')}): its request is not changed")
        return None, copy.deepcopy(rq), None, (f"its request is stored (seed {rq.get('seed')}, {rq.get('source')}): a "
                                               "stored request is never changed")
    first = next((e for e in table.get("designs") or [] if PNR_SHARES_KEY not in e
                  and (e.get("netlist_sha256"), e.get("cycles")) == (a7["repaired_sha256"], a7["cycles"])), None)
    if first is not None:                 # one run per netlist: the netlist's first request is replayed, not drawn again
        frq = first["request"]
        if seed is not None and seed != frq.get("seed"):
            return None, copy.deepcopy(frq), None, (
                f"its netlist already has a request (seed {frq.get('seed')}, {frq.get('source')}, of "
                f"{first['sv_sha256'][:12]}): a design with the same netlist shares that run, at that seed")
        request = copy.deepcopy(frq)
    else:
        request = pnr_request(seed, draw=draw)
    recs = [x[len("record:"):] for x in designs[sv_sha256]["of"] if x.startswith("record:")]
    entry = {"sv_sha256": sv_sha256, "of": list(designs[sv_sha256]["of"]), "record": recs[0] if recs else None,
             "netlist_sha256": a7["repaired_sha256"], "scored_netlist_sha256": a7["netlist_sha256"],
             "cycles": a7["cycles"], "a0_asap7": {"area_e5um2": a7["area_e5um2"], "delay_ps": a7["delay_ps"],
                                                  "time_ps": a7["time_ps"]},
             "request": request, "runs": [], "scores": {"v_owner": None, "v_median": None}, "status": "pending",
             "layout": None}
    if first is not None:
        entry.update({"status": PNR_SHARED, PNR_SHARES_KEY: first["sv_sha256"]})
    else:
        entry[PNR_QUEUED_KEY] = today or pnr_today()
    new = copy.deepcopy(table)
    new["designs"] = sorted(new["designs"] + [entry], key=lambda e: e["sv_sha256"])
    bad = asap7pnr_file_problems(new, table.get("task"))
    if bad:
        return None, request, None, "the new entry would not be well-formed: " + "; ".join(bad[:3])
    if first is not None:
        return new, request, (f"new: its netlist's first request, replayed (the entry shares the run of "
                              f"{first['sv_sha256'][:12]}: one run per netlist)"), None
    return new, request, "new: a pending entry", None


def asap7pnr_share(table, sv_sha256):
    """The table with the PENDING entry of `sv_sha256` marked as sharing the run of its netlist's first request
    (`asap7pnr --share`, decided 2026-11-27: one run per netlist), for an entry stored before the rule with a seed of
    its own: its request is kept, unchanged, and makes no run. The first request is the other entry of the same netlist
    and cycles that shares nothing (it must be the only one; which request came first is the repository's history);
    refused when that entry is pending and queued after this one, or when the entry has a run, shares already or is
    not there.
    Returns (new table or None, what happened, refusal or None). Pure."""
    e = asap7pnr_entry(table, sv_sha256)
    if e is None:
        return None, None, "the table has no entry for this design file"
    if PNR_SHARES_KEY in e:
        return None, f"shared already: it shares the run of {e[PNR_SHARES_KEY][:12]}", None
    if e.get("runs") or e.get("status") != "pending":
        return None, None, "it has a run: an entry with a run is its netlist's run, it shares nothing"
    firsts = [x for x in table.get("designs") or [] if x is not e and PNR_SHARES_KEY not in x
              and (x.get("netlist_sha256"), x.get("cycles")) == (e.get("netlist_sha256"), e.get("cycles"))]
    if len(firsts) != 1:
        return None, None, (f"{len(firsts)} other entries hold a request of its netlist: one is the first request, "
                            "whose run it shares")
    first = firsts[0]
    when = first.get(PNR_QUEUED_KEY) if first.get("status") == "pending" else None   # a routed one's request is older
    mine = e.get(PNR_QUEUED_KEY)                                                      # than its run: no date to compare
    if isinstance(when, str) and isinstance(mine, str) and when > mine:
        return None, None, (f"the other entry's request ({first['sv_sha256'][:12]}, queued {when}) is later than this "
                            f"one's ({mine}): the first request decides")
    new = copy.deepcopy(table)
    ne = asap7pnr_entry(new, sv_sha256)
    ne.pop(PNR_QUEUED_KEY, None)
    ne.update({"status": PNR_SHARED, PNR_SHARES_KEY: first["sv_sha256"]})
    bad = asap7pnr_file_problems(new, table.get("task"))
    if bad:
        return None, None, "the table would not be well-formed: " + "; ".join(bad[:3])
    return new, f"shares the run of {', '.join(first['of'])} ({first['sv_sha256'][:12]}): its request kept, not run", None


def build_axes_view(task, records, axes, *, flow=None, identity=None, mapped_identity=None, unassisted=False,
                    input_drive=None, statement=None):
    """The Pareto view of one task over `axes` (names of AXES). `records` are its records. Records
    scored at another point, or under another flow (when `flow` is given), or whose PPA columns
    were computed under another `ppa_version`/liberty/pins than `identity` (when given, and an axis
    is a PPA axis), or under another input drive than the task's `input_drive` (when given, and an
    axis is an A0' axis: `ppa_setup_now(task)["input_drive"]`; a block that names none is another
    drive) are `not_shown` with the reason, like the default board's "Not ranked"; so are records
    that lack an axis. Pure."""
    point = scoring_point(task)
    uses_ppa = any(AXES[a][0] == "ppa" for a in axes)
    uses_mapped = any(AXES[a][0] == "mapped" for a in axes)
    shown, hidden = [], []
    for rec in sorted((r for r in records if r["task"] == task["name"]),
                      key=lambda r: row_key(row_of(r))):
        if unassisted and rec["assisted_by"]:
            continue
        row = row_of(rec)
        vals = axis_values(rec, axes)
        why = None
        if rec["score"]["scoring_point"] != point:
            why = f"scored at {rec['score']['scoring_point']}, not at {point}"
        elif statement is not None and statement_mismatch(rec, statement):
            why = statement_mismatch(rec, statement)
        elif kind_flow_mismatch(rec, task):
            why = kind_flow_mismatch(rec, task)
        elif flow is not None and flow_mismatch(flow_of(rec), flow):
            why = "checked under another flow (" + ", ".join(flow_mismatch(flow_of(rec), flow)) + " differ)"
        elif vals is None:
            b = rec.get(PPA_KEY)
            mb = b.get(PPA_MAPPED_KEY) if isinstance(b, dict) else None
            why = ("no PPA columns (a record made before them)" if b is None
                   else "the PPA columns were not computed: " + str((b or {}).get("reason", "?"))[:120]
                   if isinstance(b, dict) and b.get("available") is False
                   else "the mapped (A1') columns were not computed: " + str(mb.get("reason", "?"))[:120]
                   if uses_mapped and isinstance(mb, dict) and mb.get("available") is False
                   else "no mapped (A1') columns (a record made before them)" if uses_mapped and mb is None
                   else "lacks an axis")
        elif uses_ppa and identity is not None and any(rec[PPA_KEY].get(k) != identity.get(k)
                                                       for k in PPA_IDENTITY):
            why = ("PPA columns computed under another version ("
                   + ", ".join(k for k in PPA_IDENTITY if rec[PPA_KEY].get(k) != identity.get(k)) + " differ)")
        elif uses_ppa and ppa_drive_mismatch(rec[PPA_KEY], input_drive):
            why = ppa_drive_mismatch(rec[PPA_KEY], input_drive)
        elif uses_mapped and mapped_identity is not None and any(
                rec[PPA_KEY][PPA_MAPPED_KEY].get(k) != mapped_identity.get(k) for k in PPA_MAPPED_IDENTITY):
            why = ("mapped (A1') columns computed under another version ("
                   + ", ".join(k for k in PPA_MAPPED_IDENTITY
                               if rec[PPA_KEY][PPA_MAPPED_KEY].get(k) != mapped_identity.get(k)) + " differ)")
        if why:
            hidden.append(dict(row, reason=why))
        else:
            shown.append(dict(row, values=vals))
    front = pareto_on(shown, axes)
    gone = {id(r) for r in front}
    rest = [r for r in sorted(shown, key=lambda r: axes_key(r, axes)) if id(r) not in gone]

    def keyed(r):
        # each value is named after the RECORD FIELD it was read from, so the unit is in the name:
        # axis `area_um2_sky130` is `values.area_e4um2_sky130` (an integer in 1e-4 um^2), the record's own key
        return dict(r, values={AXES[a][1]: r["values"][a] for a in axes})
    return {"task": task["name"], "axes": list(axes), "axis_fields": {a: AXES[a][1] for a in axes},
            "scoring_point": point,
            "ppa_identity": identity if uses_ppa else None,
            "input_drive": input_drive if uses_ppa else None,
            "ppa_mapped_identity": mapped_identity if uses_mapped else None, "flow_checked": flow is not None,
            "frontier": [keyed(r) for r in front], "dominated": [keyed(r) for r in rest],
            "not_shown": hidden, "unassisted_only": bool(unassisted)}


def render_axes_text(view):
    axes = view["axes"]
    point = ", ".join(f"{k}={v}" for k, v in view["scoring_point"].items()) or "fixed size"
    n = len(view["frontier"]) + len(view["dominated"])
    lines = [f"{view['task']}: Pareto frontier over ({', '.join(axes)}) at {point} "
             f"({len(view['frontier'])} of {n} records that carry the axes), exploration: the board ranks "
             "area x time"]
    if not view["frontier"]:
        lines.append("  (no record carries all the axes)")
    else:
        fld = view["axis_fields"]
        cols = [max(len(a), *(len(AXES[a][2](r["values"][fld[a]])) for r in view["frontier"])) for a in axes]
        lines.append("  " + " ".join(f"{a:>{w}}" for a, w in zip(axes, cols))
                     + f"  {'player':<20} {'record':<12}  assisted by")
        for r in view["frontier"]:
            lines.append("  " + " ".join(f"{AXES[a][2](r['values'][fld[a]]):>{w}}" for a, w in zip(axes, cols))
                         + f"  {r['player']:<20} {r['record_hash'][:12]:<12}  "
                         + ("; ".join(r["assisted_by"]) or "none")
                         + ("  [light post-synthesis check]" if r.get("postsynth") == "light" else ""))
    if view["not_shown"]:
        lines.append(f"  not shown ({len(view['not_shown'])}):")
        for r in view["not_shown"]:
            lines.append(f"    {r['record_hash'][:12]} {r['player']}: {r['reason']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# storage
# ---------------------------------------------------------------------------

def record_paths(data_dir, task, record_hash):
    base = os.path.join(data_dir, task, record_hash)
    return base + ".json", base + ".sv", base + ".lean"


def store_record(data_dir, rec, sv_bytes, lean_bytes):
    """Write the record and the two submitted files; returns the record's path.
    Refuses to overwrite."""
    jpath, spath, lpath = record_paths(data_dir, rec["task"], rec["record_hash"])
    if any(os.path.exists(x) for x in (jpath, spath, lpath)):
        raise Refused([f"{os.path.relpath(jpath)} already exists"])
    os.makedirs(os.path.dirname(jpath), exist_ok=True)
    for path, data in ((spath, sv_bytes), (lpath, lean_bytes)):
        with open(path, "wb") as fh:
            fh.write(data)
    with open(jpath, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, indent=2, sort_keys=True) + "\n")
    return jpath


def load_records(data_dir, task=None):
    """[(path, record-or-None, error-or-None)] in file-name order. A file that
    is not valid JSON comes back with its error (verify reports it)."""
    out = []
    tasks = [task] if task else (sorted(os.listdir(data_dir)) if os.path.isdir(data_dir) else [])
    for t in tasks:
        d = os.path.join(data_dir, t)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if not name.endswith(".json"):
                continue
            path = os.path.join(d, name)
            try:
                with open(path, encoding="utf-8") as fh:
                    out.append((path, json.load(fh), None))
            except (OSError, ValueError) as e:
                out.append((path, None, str(e)))
    return out


# WRITEUPS (decided 2026-11-13, the owner's UI feedback items 3 and 6; HTML since 2026-11-16, the owner's request "Can
# you make the write-ups html, so they can contain inline svg figures?"): a record may have a writeup, the HTML file
# leaderboard/writeups/<record_hash>.html, its first line `<h1>title</h1>` (the submission's short title, plain text,
# at most WRITEUP_TITLE_MAX characters), the rest an HTML fragment, a blog-post-style account of the design and its
# proof. It lies OUTSIDE the record: no field of the record and none of its hashes name it, so adding or improving a
# writeup never changes a record, its hash or its rank. `verify` accepts a record without one (the board's older
# records), while `submit` and the pull request's check require it since 2026-11-25 ("THE RULES FOR A RECORD", below).
# `verify` checks every writeup's shape (`writeup_problems`) and that the site's allowlist sanitizer accepts its HTML
# (`writeup_renderer`: site/writeup.py and site/safehtml.py, which refuse rather than strip, naming the line); the
# site renders it from the checked tree on the record's page and shows the title in the submissions list and the
# charts' tooltips. leaderboard/writeups/TEMPLATE.html is the template, not a writeup. Markdown writeups (`.md`, the
# format until 2026-11-16) are no longer read: one is refused with the advice to convert it.
WRITEUPS_DIR = os.path.join(HERE, "writeups")
WRITEUP_TEMPLATE = "TEMPLATE.html"
WRITEUP_TITLE_MAX = 60                     # characters (site/writeup.py TITLE_MAX)
WRITEUP_SIZE_MAX = 200_000                 # bytes
WRITEUP_NAME_RE = re.compile(r"([0-9a-f]{64})\.html")
WRITEUP_MD_RE = re.compile(r"([0-9a-f]{64})\.md")      # the old format's name: refused, with the advice
WRITEUP_TITLE_RE = re.compile(r"<h1>([^<>]*)</h1>")
# a control character (a tab or a carriage return included: Unix newlines, spaces), DEL, a byte-order mark, or a
# bidirectional override or isolate, which can make the text shown differ from the text checked
_WRITEUP_BAD_CHAR = re.compile("[\x00-\x09\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069\ufeff]")


def writeup_title(text):
    """The title of a writeup's text (the text of its line 1 `<h1>title</h1>`, character references decoded: plain
    text, not empty, no space at either end, no control character), or None."""
    m = WRITEUP_TITLE_RE.fullmatch(text.split("\n", 1)[0])
    title = html.unescape(m.group(1)) if m else ""
    return title if re.fullmatch(r"\S(?:.*\S)?", title) and not _WRITEUP_BAD_CHAR.search(title) else None


def writeup_problems(name, data, known, deny=(), render=None):
    """The problems of one file of leaderboard/writeups/ (pure): `name` its file name, `data` its bytes, `known` the
    record hashes there are, `deny` the internal markers no maintainer text may carry (site/config.json's denylist:
    a writeup is shown as the site's own text, never exempted as a player's record fields are), `render` (optional) a
    function of the text that raises ValueError for a body the site cannot render. [] when it is a good writeup."""
    m = WRITEUP_NAME_RE.fullmatch(name)
    if not m and WRITEUP_MD_RE.fullmatch(name):
        return ["a Markdown writeup: writeups are HTML since 2026-11-16, so name it <record_hash>.html and write it in "
                "HTML (README.md, \"Writeups\"; leaderboard/writeups/TEMPLATE.html)"]
    if not m:
        return ["not named <record_hash>.html (the record's 64 lowercase hex digits)"]
    out = []
    if m.group(1) not in known:
        out.append("names no record (a writeup is named by the hash of a record in leaderboard/data/)")
    return out + writeup_text_problems(data, deny, render)


def writeup_text_problems(data, deny=(), render=None):
    """The problems of a writeup's bytes `data`, whatever its name (pure; `writeup_problems` without the name's rules,
    and the check of an exploration entry's writeup, leaderboard/exploreboard.py): its size, UTF-8, its characters,
    the title line, the denylist's markers, and whether the site can render it. [] when it is a good writeup."""
    out = []
    if len(data) > WRITEUP_SIZE_MAX:
        out.append(f"{len(data)} bytes, over the cap of {WRITEUP_SIZE_MAX}")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        return out + [f"not UTF-8 ({e.reason} at byte {e.start})"]
    bad = _WRITEUP_BAD_CHAR.search(text)
    if bad:
        line = text.count("\n", 0, bad.start()) + 1
        out.append(f"line {line}: the character U+{ord(bad.group(0)):04X} (a control character, a byte-order mark or a "
                   "bidirectional override; tabs and carriage returns included: use spaces and Unix newlines)")
    title = writeup_title(text)
    if title is None:
        out.append("line 1 is not the title line `<h1>title</h1>` (plain text, not empty; write & as &amp;)")
    elif len(title) > WRITEUP_TITLE_MAX:
        out.append(f"the title has {len(title)} characters, over the cap of {WRITEUP_TITLE_MAX}")
    low = text.lower()
    for w in deny:
        if w and w.lower() in low:
            out.append(f"contains the internal marker {w!r} (site/config.json's denylist)")
    if render is not None and title is not None and not bad:
        try:
            render(text)
        except ValueError as e:
            out.append(f"the site cannot render it: {e}")
    return out


def site_denylist(svgolf=None):
    """The texts of site/config.json's denylist (plain strings and internal markers): what a writeup may not carry;
    () without the file."""
    path = os.path.join(svgolf or SVGOLF, "site", "config.json")
    try:
        with open(path, encoding="utf-8") as fh:
            deny = json.load(fh).get("denylist") or []
    except (OSError, ValueError):
        return ()
    return tuple(e if isinstance(e, str) else e.get("text", "") for e in deny if isinstance(e, (str, dict)))


def writeup_renderer(svgolf=None):
    """The site's renderer of a writeup (site/writeup.py `render`, loaded by path: its HTML through site/safehtml.py's
    allowlists, its formulas typeset by KaTeX under node: site/texmath.py), as a function of the text that raises
    ValueError ("line N: what was refused") for a body the site refuses, a formula that does not parse among them, and
    for a writeup with a formula where node is missing (its formulas cannot be checked: never passed unchecked); None
    without the site's files."""
    site_dir = os.path.join(svgolf or SVGOLF, "site")
    path = os.path.join(site_dir, "writeup.py")
    if not os.path.isfile(path):
        return None
    sys.path.insert(0, site_dir)
    try:
        spec = importlib.util.spec_from_file_location("svgolf_writeup", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(site_dir)

    def render(text):
        try:
            mod.render(text, source="writeup")
        except mod.safehtml.HtmlError as e:
            raise ValueError(f"line {e.line}: {e.message}") from None
        except mod.texmath.ToolError as e:
            raise ValueError(f"its formulas cannot be checked here: {e}") from None
    return render


def _texmath(svgolf=None):
    """site/texmath.py (the formulas' syntax, loaded by path), or None without the site's files."""
    path = os.path.join(svgolf or SVGOLF, "site", "texmath.py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("svgolf_texmath", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_writeups(wdir, records, *, task=None, deny=(), render=None):
    """[(file name, title or None, task or None, problems)] of every writeup in `wdir` (TEMPLATE.html and hidden files
    left out): `records` are all the records of the data directory, {record_hash: record}; with `task`, only the
    writeups of that task's records."""
    out = []
    if not os.path.isdir(wdir):
        return out
    for name in sorted(os.listdir(wdir)):
        if name == WRITEUP_TEMPLATE or name.startswith("."):
            continue
        m = WRITEUP_NAME_RE.fullmatch(name) or WRITEUP_MD_RE.fullmatch(name)
        rec = records.get(m.group(1)) if m else None
        if task and (rec or {}).get("task") != task:
            continue
        path = os.path.join(wdir, name)
        if not os.path.isfile(path) or os.path.islink(path):
            out.append((name, None, None, ["not a plain file"]))
            continue
        with open(path, "rb") as fh:
            data = fh.read(WRITEUP_SIZE_MAX + 1)
        problems = writeup_problems(name, data, set(records), deny, render)
        try:
            title = writeup_title(data.decode("utf-8"))
        except UnicodeDecodeError:
            title = None
        out.append((name, title, (rec or {}).get("task"), problems))
    return out


# ---------------------------------------------------------------------------
# THE RULES FOR A RECORD (decided 2026-11-25; the owner: "if there are things the user is doing wrong, it might be
# that our guide/rules require an update", and on a writeup as a hard requirement "Sounds good to me")
# ---------------------------------------------------------------------------
#
# What the first outside records got wrong is a gap in the guide or the tool, so the tool checks it where it can
# (CONTRIBUTING.md, "The rules for a record", says each in words):
#   (a) a record goes in with its writeup, and the writeup is more than TEMPLATE.html (`writeup_required_problems`);
#   (b) no score number typed by hand where the tool cannot verify it: none in the notes or in the design's comments
#       (the record's columns carry its numbers, measured), and every score number in a writeup is a measurement the
#       tree holds (`score_numbers`, `writeup_number_problems`);
#   (c) a design or a proof built on a board record or a reference design names it (`credit_problems`);
#   (d) a design built on a file that carries a licence notice keeps the notice (`licence_problems`);
#   (e) the header comment describes the design submitted, not the one it was built on (`header_problems`).
# None of them is a checker rule: they read the record's text and its relation to the board, never the design's
# function or score, and they live here, outside every record hash. `add` refuses (b), (d) and (e) before the check
# runs and asks for (a) and (c) (the writeup, named by the hash `add` makes, may hold the credit); `submit` and the
# pull request's check (leaderboard/pr_check.py) refuse all five. Records already on the board are not re-judged:
# records are append-only, and their notes are part of their hashes.

# (b) a score number: digits (thousands may be grouped by commas or thin spaces), an optional magnitude word, and a
# unit of a score column: an area (um^2 and its spellings), a time (ps, ns), an area x time (um^2 x ns) or a GE area
_SCORE_NUM = r"(?<![\w.,   ])(\d{1,3}(?:[,   ]\d{3})+|\d+)(?:\.(\d+))?"
_AREA_UNIT = r"(?:µm²|μm²|um²|µm\^2|um\^2|um2|square microns?)"
SCORE_NUMBER_RE = re.compile(
    _SCORE_NUM + r"\s*(million|thousand|k)?\s*"
    r"(?:(?P<axt>" + _AREA_UNIT + r"\s*(?:·|\*|×|x)?\s*ns)|(?P<area>" + _AREA_UNIT + r")|(?P<ps>ps)|(?P<ns>ns)"
    r"|(?P<mge>mGE)|(?P<ge>GE))(?![\w^²])")
_MAGNITUDE = {None: 1, "thousand": 1000, "k": 1000, "million": 1000000}


def score_numbers(text):
    """[(line, the text matched, kind, value, tolerance)] of every score number in `text` (pure): kind "area" (um^2),
    "time" (ps; a number in ns is converted), "axt" (um^2 x ns) or "ge" (GE; mGE converted), the value as a Decimal
    and the tolerance its written precision allows (half a unit of its last digit; an integer's trailing zeros may be
    rounding while two significant digits remain: "137,100" is 137,100 within 50, "2,000" is 2,000 within 50)."""
    from decimal import Decimal
    out = []
    for no, line in enumerate(text.split("\n"), 1):
        for m in SCORE_NUMBER_RE.finditer(line):
            digits = re.sub(r"[,   ]", "", m.group(1))
            frac = m.group(2) or ""
            value = Decimal(digits + ("." + frac if frac else ""))
            if frac:
                tol = Decimal(5).scaleb(-len(frac) - 1)
            else:
                zeros = len(digits) - len(digits.rstrip("0")) if digits.strip("0") else 0
                tol = Decimal(5).scaleb(max(min(zeros, len(digits) - 2), 0) - 1)
            mult = _MAGNITUDE[m.group(3)]
            value, tol = value * mult, tol * mult
            kind = next(k for k in ("axt", "area", "ps", "ns", "mge", "ge") if m.group(k))
            if kind == "ns":
                kind, value, tol = "time", value * 1000, tol * 1000
            elif kind == "ps":
                kind = "time"
            elif kind == "mge":
                kind, value, tol = "ge", value / 1000, tol / 1000
            out.append((no, m.group(0), kind, value, tol))
    return out


# (f) short notes (decided 2026-11-25; the owner, of a board record with a note of about 2000 characters and no writeup:
# "it has a very long notes section but no writeup. That could probably be moved"): the notes say in one line what the
# design is, at most NOTES_SHORT_MAX characters, and the story goes in the writeup. A record submitted before
# NOTES_SHORT_FROM keeps its notes (records are append-only, and the notes are part of the record's hash); the site
# shows such a long note's first sentence with a link to its writeup, the whole note folded under it.
NOTES_SHORT_MAX = 300
NOTES_SHORT_FROM = "2026-11-25"


def notes_problems(notes, date=None):
    """(b), (f): the problems of a record's notes (pure): a score number in them; and, for a record submitted on or
    after NOTES_SHORT_FROM (`date`, YYYY-MM-DD...; None: today's rule), more than NOTES_SHORT_MAX characters."""
    out = []
    notes = (notes or "").strip()                 # as the record stores them (`normalize_notes`)
    nums = score_numbers(notes)
    if nums:
        out.append("the notes carry a score number (" + ", ".join(f"`{n[1]}`" for n in nums[:3]) + "): leave the "
                   "numbers out, the record's own columns carry them, measured (CONTRIBUTING.md, \"The rules for a "
                   "record\"); the notes say in one line what the design is")
    if len(notes) > NOTES_SHORT_MAX and (date is None or str(date)[:10] >= NOTES_SHORT_FROM):
        out.append(f"the notes are {len(notes)} characters, more than {NOTES_SHORT_MAX} (the rule since "
                   f"{NOTES_SHORT_FROM}): the notes say in one line what the design is, and the rest goes in the "
                   "record's writeup, leaderboard/writeups/<record_hash>.html (README.md, \"Writeups\"; "
                   "CONTRIBUTING.md, \"The rules for a record\")")
    return out


def sv_comments(text):
    """The comments of a design's text, in order (`//` and `/* */`), each without its markers (pure)."""
    out = []
    for m in re.finditer(r"//([^\n]*)|/\*(.*?)\*/", text, re.S):
        out.append(m.group(1) if m.group(1) is not None else m.group(2))
    return out


def lean_comments(text):
    """The comments of a proof's text (`--` and `/- -/`, unnested), each without its markers (pure)."""
    return [m.group(1) if m.group(1) is not None else m.group(2)
            for m in re.finditer(r"--([^\n]*)|/-(.*?)-/", text, re.S)]


def leading_comment(text):
    """The comment text before a design's first line of code, its whitespace collapsed, or "" (pure)."""
    parts, rest = [], text.lstrip()
    while True:
        m = re.match(r"//([^\n]*)\n?|/\*(.*?)\*/", rest, re.S)
        if not m:
            break
        parts.append(m.group(1) if m.group(1) is not None else m.group(2))
        rest = rest[m.end():].lstrip()
    return " ".join(" ".join(parts).split())


def design_comment_problems(sv_text):
    """(b), (e): the problems of a design's comments (pure): a score number in them."""
    in_comment = score_numbers("\n".join(sv_comments(sv_text)))
    if not in_comment:
        return []
    shown = ", ".join(f"`{t}`" for _, t, *_ in in_comment[:3])
    return [f"the design's comments carry a score number ({shown}): a comment describes the design, and its "
            "numbers are the record's columns, measured (CONTRIBUTING.md, \"The rules for a record\")"]


# (d) the licence notices a design can carry: SPDX identifiers, and these notices in full (the site's Files card and
# How to submit name them too)
LICENCE_NOTICES = {
    "MIT": ("Permission is hereby granted, free of charge, to any person obtaining a copy of this software and "
            "associated documentation files",
            "The above copyright notice and this permission notice shall be included in all copies or substantial "
            "portions of the Software."),
}


def licence_ids(sv_text):
    """The licences a design's source declares: its SPDX identifiers, and the identifier of every notice of
    LICENCE_NOTICES it carries in full (pure)."""
    ids = set(re.findall(r"SPDX-License-Identifier:\s*([^\n]+?)\s*$", sv_text, re.M))
    prose = " ".join(" ".join(re.sub(r"^\s*(//+|/\*+|\*+/?)", "", ln) for ln in sv_text.split("\n")).split())
    ids |= {i for i, sentences in LICENCE_NOTICES.items() if all(x in prose for x in sentences)}
    return sorted(ids)


# (c) "built on": the share of a file's own code (its runs of NEAR_K tokens, comments left out, less the runs that
# most designs of the task share: the module header and the like) found in another file. A third or more is "near"
# (measured on the first outside records: the designs their reviews found built on a record or a reference were at
# 0.41 to 0.72, the others at 0.23 or less); the nearest files (within NEAR_TIE of the nearest) are the candidates for
# what it was built on, and naming one of them is enough. Par's design and proof are what the guide tells everyone to
# start from, so they need no credit; their licence notice is kept all the same.
NEAR_K = 8
NEAR_SHARE = 1 / 3
NEAR_TIE = 0.05
NEAR_BOILERPLATE = 0.6
_TOKEN_RE = re.compile(r"[A-Za-z_$][\w$']*|\d+'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+|\d+|<<<|>>>|<=|>=|==|!=|&&|\|\||<<|>>"
                       r"|:=|->|<-|\S")


def code_shingles(text, lang):
    """The set of runs of NEAR_K tokens of `text`'s code, comments left out (`lang` "sv" or "lean"; pure)."""
    if lang == "lean":
        text = re.sub(r"--[^\n]*", "", re.sub(r"/-.*?-/", " ", text, flags=re.S))
    else:
        text = re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", " ", text, flags=re.S))
    t = _TOKEN_RE.findall(text)
    return {tuple(t[i:i + NEAR_K]) for i in range(max(len(t) - NEAR_K + 1, 0))}


def _read_text(path):
    """A file's text (UTF-8, undecodable bytes replaced), or None when it is not there."""
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def rule_candidates(task, tasks_dir, data_dirs, *, exclude=(), before=None):
    """What a new record of `task` may be built on (pure but for reading files): every record of the task in
    `data_dirs` (hash not in `exclude`, submitted no later than `before` when given) and every reference design of
    `tasks/<task>/reference/`, each {"label", "hashes" (a record's hash and its predecessor's, `remade.from_record`:
    12 or more of their first characters name it), "names" (the words that name it: a reference's stem; a record of a
    reference file's bytes is named by that stem too), "par" (par's design: no credit needed), "sv", "lean" (texts;
    None if missing), "licences"}."""
    name = task["name"]
    refs, par = {}, par_stem(tasks_dir, task)
    rdir = os.path.join(tasks_dir, name, "reference")
    out = []
    if os.path.isdir(rdir):
        for f in sorted(os.listdir(rdir)):
            if not f.endswith(".sv"):
                continue
            stem = f[:-3]
            with open(os.path.join(rdir, f), "rb") as fh:
                raw = fh.read()
            refs[sha256_bytes(raw)] = stem
            lean = _read_text(os.path.join(rdir, stem + ".lean"))
            sv = raw.decode("utf-8", errors="replace")
            out.append({"label": f"reference design `{f}`", "hashes": set(), "names": {stem}, "par": stem == par,
                        "sv": sv, "lean": lean, "licences": licence_ids(sv)})
    seen = set()
    for d in data_dirs:
        for path, rec, _ in load_records(d, name):
            if not isinstance(rec, dict) or not isinstance(rec.get("record_hash"), str):
                continue
            h = rec["record_hash"]
            if h in exclude or h in seen or (before and str(rec.get("submitted_at", ""))[:10] > before[:10]):
                continue
            seen.add(h)
            base = path[:-len(".json")]
            try:
                with open(base + ".sv", "rb") as fh:
                    raw = fh.read()
            except OSError:
                continue
            lean = _read_text(base + ".lean")
            hashes = {h}
            prev = (rec.get(REMADE_KEY) or {}).get("from_record")
            if isinstance(prev, str) and re.fullmatch(r"[0-9a-f]{64}", prev):
                hashes.add(prev)
            stem = refs.get(sha256_bytes(raw))
            sv = raw.decode("utf-8", errors="replace")
            out.append({"label": f"record `{h[:12]}` ({rec.get('player')})", "hashes": hashes,
                        "names": {stem} if stem else set(),
                        "par": rec.get("player") == REFERENCE_PLAYER or (stem is not None and stem == par),
                        "sv": sv, "lean": lean, "licences": licence_ids(sv)})
    return out


def _boilerplate(sets):
    """The runs most of the distinct `sets` share (NEAR_BOILERPLATE of them, and at least three; none with fewer than
    three distinct designs): byte-identical copies (a reference design and its record) count once, so that a copy never
    makes its own code look like everyone's."""
    distinct = {frozenset(x) for x in sets}
    count = {}
    for s in distinct:
        for x in s:
            count[x] = count.get(x, 0) + 1
    need = max(3, -(-int(NEAR_BOILERPLATE * 100) * len(distinct) // 100))
    return {x for x, n in count.items() if n >= need}


def nearest(text, lang, candidates):
    """[(share, candidate)] of the candidates `text` is built on (pure): its share of its own code (`code_shingles`,
    less the task's boilerplate) found in each, nearest first, kept when at least NEAR_SHARE and within NEAR_TIE of the
    nearest. [] when none is near."""
    key = "sv" if lang == "sv" else "lean"
    pool = [(c, code_shingles(c[key], lang)) for c in candidates if c.get(key)]
    if not pool:
        return []
    own = code_shingles(text, lang) - _boilerplate([s for _, s in pool])
    if not own:
        return []
    scored = sorted(((len(own & s) / len(own), c) for c, s in pool), key=lambda x: -x[0])
    top = scored[0][0]
    return [(sh, c) for sh, c in scored if sh >= NEAR_SHARE and sh >= top - NEAR_TIE]


def names_it(text, cand):
    """Whether `text` names the candidate `cand` (`rule_candidates`): 12 or more of the first characters of one of its
    record hashes, as a run of hex digits of its own (a whole hash in a link included), or one of its names as a
    word."""
    runs = re.findall(r"(?<![0-9a-f])[0-9a-f]{12,64}(?![0-9a-f])", text)
    if any(full.startswith(r) for r in runs for full in cand.get("hashes", ())):
        return True
    return any(re.search(r"(?<![\w])" + re.escape(n) + r"(?![\w])", text) for n in cand.get("names", ()))


def _near_words(near):
    return " and ".join(f"{c['label']} ({round(100 * sh)}% of its code)" for sh, c in near[:3])


def credit_problems(sv_text, lean_text, credit_text, candidates):
    """(c): the problems of a record that is built on a board record or a reference design without naming it (pure).
    `credit_text`: everything that can name it (assisted_by, the notes, the two files' comments, the writeup)."""
    out = []
    for what, text, lang in (("design", sv_text, "sv"), ("proof", lean_text, "lean")):
        near = nearest(text, lang, candidates)
        if not near or any(c["par"] for _, c in near):
            continue
        if not any(names_it(credit_text, c) for _, c in near):
            out.append(f"the {what} is built on {_near_words(near)}, which the record does not name: name it in "
                       "the writeup (its parent: the hash, a link and a diff), in --assisted-by or in the file's "
                       "header (CONTRIBUTING.md, \"The rules for a record\"); a design of your own that only looks "
                       "alike: say so, naming it")
    return out


def credit_text_of(rec_fields, sv_text, lean_text, writeup_text=""):
    """The text that can credit a base: assisted_by, the notes, the comments of both files, the writeup."""
    return "\n".join(list(rec_fields.get("assisted_by") or []) + [rec_fields.get("notes") or ""]
                     + sv_comments(sv_text) + lean_comments(lean_text or "") + [writeup_text or ""])


def licence_problems(sv_text, candidates):
    """(d): the problems of a design built on a file with a licence notice that it does not keep (pure)."""
    have = set(licence_ids(sv_text))
    lost = {}                                     # the notices lost -> the near files that carry them
    for sh, c in nearest(sv_text, "sv", candidates):
        key = tuple(i for i in c["licences"] if i not in have)
        if key:
            lost.setdefault(key, []).append((sh, c))
    return [f"the design is built on {_near_words(near)}, whose header carries a licence notice ({', '.join(ids)}) "
            "that this file does not: keep the notice, word for word, and list the changes you made "
            "(CONTRIBUTING.md, \"The rules for a record\"; NOTICE)" for ids, near in sorted(lost.items())]


HEADER_MIN = 120          # characters of a leading comment worth comparing (a short line may coincide)


def header_problems(sv_text, candidates):
    """(e): the problems of a design whose header comment is another design's word for word while its code is not
    (pure)."""
    head = leading_comment(sv_text)
    if len(head) < HEADER_MIN:
        return []
    mine = code_shingles(sv_text, "sv")
    for c in candidates:
        if leading_comment(c["sv"]) == head and code_shingles(c["sv"], "sv") != mine:
            return [f"the header comment is {c['label']}'s word for word, but the design is not: describe the design "
                    "you submit (what it is, what it was built on, any licence notice kept with your changes "
                    "listed; CONTRIBUTING.md, \"The rules for a record\")"]
    return []


def file_rule_problems(sv_text, lean_text, notes, candidates, date=None):
    """(b), (d), (e), (f): what `add` refuses before the check runs (pure); `date` the record's (`notes_problems`)."""
    return (notes_problems(notes, date) + design_comment_problems(sv_text) + licence_problems(sv_text, candidates)
            + header_problems(sv_text, candidates))


def near_note(sv_text, lean_text, candidates):
    """(c) as `add` asks it: the bases the design and the proof are near, in one sentence, or None (pure)."""
    parts = []
    for what, text, lang in (("design", sv_text, "sv"), ("proof", lean_text, "lean")):
        near = nearest(text, lang, candidates)
        if near and not any(c["par"] for _, c in near):
            parts.append(f"the {what} is near {_near_words(near)}")
    return "; ".join(parts) or None


def writeup_required_problems(record_hash, writeups_dir):
    """(a): the problems of a record's writeup being missing, or TEMPLATE.html's text unchanged (reads the files)."""
    path = os.path.join(writeups_dir, f"{record_hash}.html")
    if not os.path.isfile(path):
        return [f"no writeup: a record goes in with its writeup, leaderboard/writeups/{record_hash}.html (copy "
                "leaderboard/writeups/TEMPLATE.html and replace every part; README.md, \"Writeups\")"]
    with open(path, "rb") as fh:
        text = fh.read(WRITEUP_SIZE_MAX + 1).decode("utf-8", errors="replace")
    template = _read_text(os.path.join(writeups_dir, WRITEUP_TEMPLATE)) or ""
    placeholders = [p for p in re.findall(r"<(?:p|caption)>([^<]{40,})", template)]   # (its example table's caption)
    if template and (text.strip() == template.strip()
                     or writeup_title(text) == writeup_title(template)
                     or any(p in text for p in placeholders)):
        return [f"the writeup leaderboard/writeups/{record_hash[:12]}….html still holds TEMPLATE.html's text: "
                "replace every part with your own"]
    return []


def _measure_walk(o, vals):
    from decimal import Decimal

    def dec(x):
        return Decimal(str(x))
    if isinstance(o, dict):
        area = None
        for k, v in o.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                continue
            if k.startswith("area_e4um2"):
                area = dec(v) / 10000
                vals["area"].add(area)
            elif k.startswith("area_e5um2"):
                area = dec(v) / 100000
                vals["area"].add(area)
            elif k.startswith("area_um2"):
                vals["area"].add(dec(v))
            elif k.startswith(("delay_ps", "time_ps", "mapped_delay", "pi_slew_ps")):
                vals["time"].add(dec(v))
            elif k == "area_x_time":
                vals["axt"].add(dec(v) / 10000000)
            elif k == "area_mge":
                vals["ge"].add(dec(v) / 1000)
            elif k == "area_ge":
                vals["ge"].add(dec(v))
        t = o.get("time_ps", o.get("delay_ps"))
        if area is not None and isinstance(t, int) and not isinstance(t, bool):
            vals["axt"].add(area * dec(t) / 1000)
        for v in o.values():
            _measure_walk(v, vals)
    elif isinstance(o, list):
        for v in o:
            _measure_walk(v, vals)


def tree_measurements(data_dirs=(DEFAULT_DATA,), svgolf=SVGOLF):
    """{"area", "time", "axt", "ge": set of Decimal} of every measurement the tree holds, every task's: the records'
    columns (and each record's ranked area x time), the ASAP7 view, the routed course, the other sizes and the PPA
    goldens of the references and baselines. What a writeup's numbers are compared with (reads the files)."""
    from decimal import Decimal
    vals = {"area": set(), "time": set(), "axt": set(), "ge": set()}
    for d in data_dirs:
        for _, rec, _ in load_records(d):
            if not isinstance(rec, dict):
                continue
            _measure_walk({"score": rec.get("score"), "ppa": rec.get(PPA_KEY)}, vals)
            pb, sc = rec.get(PPA_KEY) or {}, rec.get("score") or {}
            t = sc.get("time_ps") or pb.get("delay_ps_sky130")
            if isinstance(pb.get("area_e4um2_sky130"), int) and isinstance(t, int):
                a = Decimal(pb["area_e4um2_sky130"]) / 10000
                vals["time"].add(Decimal(t))
                vals["axt"].add(a * Decimal(t) / 1000)
    for sub in ("asap7", "asap7pnr", "sizes"):
        d = os.path.join(svgolf, "leaderboard", sub)
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if f.endswith(".json"):
                try:
                    with open(os.path.join(d, f), encoding="utf-8") as fh:
                        _measure_walk(json.load(fh), vals)
                except (OSError, ValueError):
                    pass
    for rel in ("score/tests/ppa/expected_ppa.json", "score/tests/ppa/expected_ppa_mapped.json", "tests/expected.json"):
        try:
            with open(os.path.join(svgolf, rel), encoding="utf-8") as fh:
                _measure_walk(json.load(fh), vals)
        except (OSError, ValueError):
            pass
    return vals


_TEXMATH = []
# A TABLE'S UNITS (2026-12-01, tables in writeups): a table writes a unit once, in a column's head ("area, µm²") or in
# a row's first cell, and bare numbers in the cells it heads, so (b) reads each number of such a cell with that unit,
# as if written beside it (`_table_units`); a cell that writes a unit of its own is read as it is.
_TABLE = re.compile(r"<table\b.*?</table>", re.S | re.I)
_TABLE_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_TABLE_CELL = re.compile(r"(<t[hd]\b([^>]*)>)(.*?)(</t[hd]>)", re.S | re.I)
_UNIT = re.compile(r"(?<![\w])(?:" + _AREA_UNIT + r"\s*(?:·|\*|×|x)?\s*ns|" + _AREA_UNIT + r"|ps|ns|mGE|GE)(?![\w^²])")


def _tag_free(s):
    """`s` with its tags as spaces, its newlines kept (a tag may span lines)."""
    return re.sub(r"<[^>]*>", lambda m: " " + "\n" * m.group(0).count("\n"), s)


def _cell_unit(inner):
    """The score unit a head cell names (its text holds a unit and no number), or None."""
    t = html.unescape(_tag_free(inner))
    u = _UNIT.search(t)
    return u.group(0) if u and not re.search(_SCORE_NUM, t) else None


def _table_units(text):
    """`text` with every number of a table cell headed by a score unit (its column's head in the table's first row;
    in a table whose heads name none, its row's first cell) followed by that unit, the cell's tags out and its lines
    kept: what (b) reads in a table."""
    def table(m):
        t = m.group(0)
        first = _TABLE_ROW.search(t)
        if first is None:
            return t
        cols = []
        if "<th" in first.group(1).lower():
            for c in _TABLE_CELL.finditer(first.group(1)):
                span = re.search(r'colspan="?([0-9]+)', c.group(2))
                cols += [_cell_unit(c.group(3))] * (int(span.group(1)) if span else 1)

        def row(r):
            cells = list(_TABLE_CELL.finditer(r.group(0)))
            own = _cell_unit(cells[0].group(3)) if cells else None
            out, at, col = [], 0, 0
            for k, c in enumerate(cells):
                span = re.search(r'colspan="?([0-9]+)', c.group(2))
                unit = (cols[col] if col < len(cols) else None) if any(cols) else (own if k else None)
                col += int(span.group(1)) if span else 1
                out.append(r.group(0)[at:c.start()])
                at = c.end()
                inner = _tag_free(c.group(3))
                if unit is None or _UNIT.search(html.unescape(inner)):
                    out.append(c.group(0))
                else:
                    out.append(_tag_free(c.group(1)) + re.sub(_SCORE_NUM, lambda n: n.group(0) + " " + unit, inner)
                               + _tag_free(c.group(4)))
            return "".join(out) + r.group(0)[at:]
        return t[:first.end()] + _TABLE_ROW.sub(row, t[first.end():])
    return _TABLE.sub(table, text)


def _writeup_lines(text):
    """A writeup's text as plain lines (tags out, character references decoded), line numbers kept; a number in a
    table cell with its column head's unit (`_table_units`); a formula on a line as the plain text it shows
    (site/texmath.py `plain_text`: `$631.856\\,\\mu\\mathrm{m}^2$` reads `631.856 µm²`), so a score number is checked
    in a formula as in the text."""
    if not _TEXMATH:
        _TEXMATH.append(_texmath())
    tm = _TEXMATH[0]
    lines = (html.unescape(re.sub(r"<[^>]*>", " ", ln)) for ln in _table_units(text).split("\n"))
    return "\n".join(tm.plain_text(ln) if tm and ("$" in ln or "\\(" in ln or "\\[" in ln) else ln for ln in lines)


def writeup_number_problems(text, measurements):
    """(b): the problems of a writeup's score numbers (pure): each must be a measurement of `measurements`
    (`tree_measurements`) within the precision it is written in."""
    out = []
    for no, shown, kind, value, tol in score_numbers(_writeup_lines(text)):
        if not any(abs(v - value) <= tol for v in measurements.get(kind, ())):
            out.append(f"line {no}: `{shown.strip()}` is no measurement the tree holds (the records, par, the ASAP7 "
                       "view, the routed course, the other sizes): give a record's numbers as measured, and a "
                       "variant that is not a record, or a difference, as a relation (a ratio, a percentage)")
    return out


def record_rule_problems(rec, sv_text, lean_text, candidates, *, writeups_dir, measurements):
    """(a) to (e) for one record, as `submit` and the pull request's check refuse them (reads its writeup)."""
    problems = writeup_required_problems(rec["record_hash"], writeups_dir)
    wtext = _read_text(os.path.join(writeups_dir, f"{rec['record_hash']}.html")) or ""
    if wtext:
        problems += writeup_number_problems(wtext, measurements)
    problems += file_rule_problems(sv_text, lean_text, rec.get("notes"), candidates, rec.get("submitted_at"))
    problems += credit_problems(sv_text, lean_text, credit_text_of(rec, sv_text, lean_text, wtext), candidates)
    return problems


def intact(path, rec):
    """The cheap tamper tripwire the boards apply before trusting a record: it
    is well-formed, its record_hash is the hash of its content and the name
    of its file. (A forger who recomputes the hash and renames the file gets
    past this; `verify` and a re-check are the defence against that.)"""
    return (rec is not None and not validate_record(rec)
            and compute_record_hash(rec) == rec["record_hash"]
            and os.path.basename(path) == rec["record_hash"] + ".json")


def good_records(loaded, warn=None):
    """The intact records among `load_records`' results; `warn(msg)` is told
    about the rest."""
    out = []
    for path, rec, _ in loaded:
        if intact(path, rec):
            out.append(rec)
        elif warn:
            warn(f"skipping {os.path.basename(os.path.dirname(path))}/{os.path.basename(path)}: "
                 "not an intact record (run `leaderboard.py verify`)")
    return out


# ---------------------------------------------------------------------------
# verification
# ---------------------------------------------------------------------------

class VerifyResult:
    def __init__(self, label):
        self.label, self.fails, self.stale, self.notes = label, [], [], []

    @property
    def status(self):
        return "FAIL" if self.fails else ("stale" if self.stale else "ok")


def verify_record(path, rec, task=None, *, flow=None, current_files=None, rescore=None,
                  recheck=None, ppa_identity=None, ppa_setup=None, statement=None, asap7_view=None):
    """Verify one stored record at `path` (a `.json` next to its two files).

    Always: the record is well-formed, its `record_hash` is the hash of its
    canonical JSON and the file's name, the two stored files exist and have the
    recorded sha256, the score arithmetic is consistent (area = sum of the gate
    weights of the GE table of the record's flow, `score/ge.json` or, for a clocked
    record, `score/ge_seq.json`, when that table is the recorded one), the axioms
    are within the task's allowed set.

    `rescore(sv_path)` (optional): returns score.py's result for the stored
    design; the score, gate mix, canonical text hash and canonical RTLIL hash
    must equal the record's (skipped, with a note, if the flow has changed).
    `recheck(sv_path, lean_path)` (optional): returns check.py's full result;
    it must accept, with the same canonical hash, axioms and (same flow) score.

    A record checked under another flow than the current `flow` (the current flow
    of the task's kind, `current_flow(svgolf, task_flow(task))`), or of another
    flow than its task's kind is scored under (`kind_flow_mismatch`), is `stale`
    (not a failure): its score can no longer be reproduced or compared.

    `ppa_identity` (`ppa_identity()`) and `ppa_setup` (`ppa_setup_now(task)`, optional): a record
    whose sky130 columns are of the current identity must name the timing setup the task's
    configuration gives now. Its `setup.input_drive` another than the task's (`task.json`
    `input_drive`, a task field outside the pins file): `stale`, the columns are not compared
    (rescore, recheck) and the views do not rank them. Its `pi_slew_ps` / `po_load_ff` other than
    the pins file it names: FAIL (that file cannot have given them). A rescore or recheck compares
    the whole `setup` with the fresh weighing's (PPA_COMPARED).

    `asap7_view` (optional, the ASAP7 view, decided 2026-11-09): {"table": the task's leaderboard/asap7/<task>.json or
    None, "error": why that file is unreadable or malformed (FAIL), "identity": `asap7_identity()`, "rescore":
    sv_path -> the fresh ASAP7_COMPARED columns, or None}. The record's entry must be bound to it (canonical text,
    RTLIL, GE columns, cycles, scored netlist: FAIL otherwise, `asap7_binding_problems`); no entry, or a table of
    another ASAP7 version or flow, is a note (the view lacks the record; the record is no less valid); with
    `rescore` a fresh weighing must reproduce the entry exactly (FAIL)."""
    res = VerifyResult(os.path.basename(path))
    bad = validate_record(rec)
    if bad:
        res.fails += [f"malformed record: {b}" for b in bad]
        return res
    stem = os.path.basename(path)[:-5]
    if compute_record_hash(rec) != rec["record_hash"]:
        res.fails.append("record_hash does not match the record's content (edited?)")
    if stem != rec["record_hash"]:
        res.fails.append(f"file name {stem} is not the record_hash")
    if os.path.basename(os.path.dirname(path)) != rec["task"]:
        res.fails.append(f"stored under {os.path.basename(os.path.dirname(path))!r}, "
                         f"record says task {rec['task']!r}")
    d = os.path.dirname(path)
    stored = {}
    for kind, ext in (("sv", ".sv"), ("lean", ".lean")):
        fpath = os.path.join(d, stem + ext)
        stored[kind] = fpath
        if not os.path.isfile(fpath):
            res.fails.append(f"stored {kind} file {stem + ext} is missing")
        elif sha256_file(fpath) != rec["files"][kind]["sha256"]:
            res.fails.append(f"stored {kind} file {stem + ext} does not have the recorded sha256")
    if record_mode(rec["postsynth"]) == "light":
        res.notes.append("postsynth: this record's check ran in LIGHT mode (a local record; "
                         "`verify --full` rechecks it in full mode)")
    sc, ck = rec["score"], rec["checker"]
    ge_name = FLOW_FILES[record_flow(rec)][1]       # the GE table of the record's own flow
    ge_path = os.path.join(SVGOLF, "score", ge_name)
    if os.path.isfile(ge_path) and sha256_file(ge_path) == ck["ge_table_sha256"]:
        with open(ge_path, encoding="utf-8") as fh:
            ge = {k: round(v * 1000) for k, v in json.load(fh).items() if not k.startswith("_")}
        unknown = sorted(set(sc["gates"]) - set(ge))
        if unknown:
            res.fails.append(f"gate types the GE table does not price: {unknown}")
        elif sum(ge[g] * n for g, n in sc["gates"].items()) != sc["area_mge"]:
            res.fails.append(f"score.area_mge is not the sum of the gate weights in score/{ge_name}")
    else:
        res.notes.append("GE table differs from the recorded one: area arithmetic not rechecked")
    if task is not None:
        allowed = set(task.get("allowed_axioms", ["propext", "Classical.choice", "Quot.sound"]))
        extra = sorted(set(rec["proof"]["axioms"]) - allowed)
        if extra:
            res.fails.append(f"axioms outside the task's allowed set: {extra}")
        if sc["scoring_point"] != scoring_point(task):
            res.stale.append(f"scored at {sc['scoring_point']}, the task's scoring point is now "
                             f"{scoring_point(task)}")
    same_flow = True
    if task is not None and kind_flow_mismatch(rec, task):
        same_flow = False
        res.stale.append(kind_flow_mismatch(rec, task) + ": the score is not comparable with the task's")
    if flow is not None:
        diff = flow_mismatch(flow_of(rec), flow)
        if diff:
            same_flow = False
            res.stale.append("checked under another flow (" + ", ".join(diff)
                             + " differ): the score is no longer reproducible or comparable")
    if statement is not None and statement_mismatch(rec, statement):
        res.stale.append(statement_mismatch(rec, statement) + ": not ranked")
    if current_files is not None:
        changed = sorted(k for k, v in ck["files"].items() if current_files.get(k) != v)
        if changed:
            res.notes.append("checker files changed since this record: " + ", ".join(changed))
    # the sky130 columns' timing setup against what the task's configuration gives now (sky130_a0_v3); a block of
    # another identity is not comparable anyway (the rescore says so) and is not looked at here
    drive_stale = False
    pb = rec.get(PPA_KEY)
    if (ppa_identity is not None and ppa_setup and isinstance(pb, dict) and pb.get("available") is True
            and all(pb.get(k) == ppa_identity.get(k) for k in PPA_IDENTITY)):
        setup = pb.get("setup") if isinstance(pb.get("setup"), dict) else {}
        for k in ("pi_slew_ps", "po_load_ff"):
            if k in ppa_setup and setup.get(k) != ppa_setup[k]:
                res.fails.append(f"ppa.setup.{k} is {setup.get(k)!r}, but the pins file the block names "
                                 f"(ppa_pins_sha256) gives {ppa_setup[k]!r}")
        why = ppa_drive_mismatch(pb, ppa_setup.get("input_drive"))
        if why:
            drive_stale = True
            res.stale.append(why + ": not comparable with columns weighed now, and not ranked with them")
    if res.fails:
        return res
    if rescore is not None:
        if not same_flow:
            res.notes.append("rescore skipped: the flow has changed")
        else:
            try:
                got = rescore(stored["sv"])
            except Exception as e:  # infrastructure or a scoring refusal
                res.fails.append(f"rescore failed: {e}")
                got = None
            if got is not None:
                want = {"area_mge": sc["area_mge"], "depth": sc["depth"], "gates": sc["gates"],
                        "num_gates": sc["num_gates"]}
                diffs = [f"{k}: recorded {want[k]!r}, rescored {got.get(k)!r}"
                         for k in want if got.get(k) != want[k]]
                gcanon = ((got.get("sources") or [{}])[0]).get("canonical_sha256")
                if gcanon != rec["canonical_sha256"]:
                    diffs.append("canonical text sha256 differs")
                if sc.get("rtlil_sha256") and got.get("rtlil_sha256") != sc["rtlil_sha256"]:
                    diffs.append("canonical RTLIL sha256 differs")
                res.fails += [f"rescore: {d}" for d in diffs]
                if not diffs:
                    res.notes.append("rescored: same score")
                _compare_ppa(res, rec, got.get("ppa"), "rescore", strict=False, drive_stale=drive_stale)
    if recheck is not None:
        try:
            got = recheck(stored["sv"], stored["lean"])
        except Exception as e:
            res.fails.append(f"recheck failed: {e}")
            got = None
        if got is not None:
            if got.get("accepted") is not True:
                res.fails.append(f"recheck: check.py no longer accepts it (stage "
                                 f"{got.get('stage')!r}: {str((got.get('errors') or ['?'])[0])[:200]})")
            else:
                if _get(got, "stages", "source", "canonical_sha256") != rec["canonical_sha256"]:
                    res.fails.append("recheck: canonical text sha256 differs")
                axioms = sorted(_get(got, "stages", "comparator", "result", "axioms", default=[]))
                if axioms != rec["proof"]["axioms"]:
                    res.fails.append(f"recheck: axioms {axioms} differ from the recorded "
                                     f"{rec['proof']['axioms']}")
                # a clocked record's latency at each point (F8, 2026-11-08: the kernel's `lat p`, which validation
                # cannot re-derive) against the fresh check's: a proof fact, so compared whatever the flow
                if record_flow(rec) == SEQ_FLOW:
                    now = {x.get("point"): x.get("latency")
                           for x in (_get(got, "stages", "postsynth", "points", default=None) or [])
                           if isinstance(x, dict)}
                    for q in rec["postsynth"]["points"]:
                        if q["point"] not in now:
                            res.fails.append(f"recheck: no post-synthesis check at {q['point']}")
                        elif now[q["point"]] != q["latency"]:
                            res.fails.append(f"recheck: the latency at {q['point']} recorded {q['latency']!r}, now "
                                             f"{now[q['point']]!r}")
                if same_flow:
                    gs = got.get("score") or {}
                    for k in ("area_mge", "depth", "gates"):
                        if gs.get(k) != sc[k]:
                            res.fails.append(f"recheck: {k} recorded {sc[k]!r}, now {gs.get(k)!r}")
                else:
                    res.notes.append("recheck: accepted; score not compared (the flow has changed)")
                if same_flow:
                    _compare_ppa(res, rec, got.get("ppa"), "recheck", strict=True, drive_stale=drive_stale)
                elif isinstance(rec.get(PPA_KEY), dict) and rec[PPA_KEY].get("available") is True:
                    # the netlist, its area and its hash legitimately differ under another Yosys/flow: STALE
                    # (above), never FAIL; the identity hashes of PPA_IDENTITY do not cover the flow
                    res.notes.append("recheck: ppa columns not compared (the flow has changed)")
                if not any(f.startswith("recheck") for f in res.fails):
                    res.notes.append("rechecked: accepted, same canonical text and axioms")
    if asap7_view is not None and task is not None:
        _verify_asap7(res, rec, task, asap7_view, stored["sv"])
    return res


def _verify_asap7(res, rec, task, view, sv_path):
    """`verify_record`'s ASAP7 part (its docstring)."""
    if view.get("error"):
        res.fails.append(f"asap7: {view['error']}")
        return
    table = view.get("table")
    if table is None:
        res.notes.append("ASAP7: not placed and routed yet")
        return
    e = asap7_entry(table, rec["files"]["sv"]["sha256"])
    if e is None:
        res.notes.append("ASAP7: not placed and routed yet")
        return
    other_flow = flow_mismatch(table.get("flow") or {}, flow_of(rec))
    if other_flow:
        res.notes.append("ASAP7: not placed and routed yet (maintenance data is stale and not used)")
        return
    bad = asap7_binding_problems(e, rec)
    res.fails += [f"asap7: the entry for this design is not of its netlist: {b}" for b in bad]
    if bad:
        return
    stale = asap7_table_mismatch(table, task, identity=view.get("identity"))
    if stale:
        res.notes.append(stale + ": not re-weighed")
        return
    if view.get("rescore") is None:
        res.notes.append("ASAP7: not placed and routed yet")
        return
    try:
        got = view["rescore"](sv_path)
    except Exception as ex:     # infrastructure (no ASAP7 liberty here) or a flow failure
        res.notes.append(f"ASAP7: not placed and routed yet ({ex})")
        return
    diffs = [f"asap7: {k} recorded {e.get(k)!r}, now {got.get(k)!r}" for k in ASAP7_COMPARED if e.get(k) != got.get(k)]
    res.fails += diffs
    if not diffs:
        res.notes.append("ASAP7: not placed and routed yet")


# the columns a fresh weighing must reproduce exactly (the provenance hashes, and the input drive, decide whether it may be
# compared); `setup` is the timing setup the block says it was weighed under (sky130_a0_v3: its `input_drive` included)
PPA_COMPARED = ("area_e4um2_sky130", "delay_ps_sky130", "unit_depth", "cells_sky130",
                "cell_hist_sky130", "constants", "netlist_sha256", "setup")
PPA_IDENTITY = ("ppa_version", "liberty_sha256", "ppa_pins_sha256")
# flow A1': the mapped columns a fresh mapping must reproduce exactly, and what decides whether it may be compared (the Yosys/
# ABC build is part of it too: it is compared here, as the tool builds are recorded in the block)
PPA_MAPPED_COMPARED = ("area_e4um2_sky130_mapped_v1", "mapped_delay_sky130_v1", "mapped_cells_sky130_v1",
                       "mapped_cell_hist_sky130_v1", "mapped_levels_sky130_v1", "constants", "rtlil_sha256", "netlist_sha256")
PPA_MAPPED_IDENTITY = ("ppa_mapped_version", "liberty_sha256", "ppa_mapped_pins_sha256", "ppa_mapped_script_sha256")
PPA_MAPPED_TOOLS = ("yosys_version", "abc_version")


def _compare_ppa(res, rec, got, what, strict, drive_stale=False):
    """A record's `ppa` columns against a fresh weighing `got` (`what` = "rescore" | "recheck"):
    exactly equal when the weighing is the same (`ppa_version`, liberty and pins hashes equal,
    and the same input drive), a note when it cannot be compared (another version, or no liberty
    here: the record is no less valid for that). Under another input drive (`setup.input_drive`:
    the fresh weighing is under the task's drive now, so the task changed it) the A0' columns are
    not compared and the record is `stale` (a note if `drive_stale`: verify_record said so
    already); the A1' columns, which have no driving cell, still are. A record with no numeric
    `ppa` is not compared. `strict`: a fresh weighing that is missing or unavailable is a failure
    (a recheck runs `--ppa require`); otherwise a note (the default rescore must not need the
    liberty)."""
    old = rec.get(PPA_KEY)
    if not (isinstance(old, dict) and old.get("available") is True):
        return
    if not isinstance(got, dict) or got.get("available") is not True:
        why = (got or {}).get("reason", "no `ppa` in the result") if isinstance(got, dict) else "no `ppa` in the result"
        if strict:
            res.fails.append(f"{what}: ppa columns recorded, not weighed now: {why}")
        else:
            res.notes.append(f"ppa columns not re-weighed ({why})")
        return
    other = [k for k in PPA_IDENTITY if old.get(k) != got.get(k)]
    if other:
        res.notes.append(f"ppa columns not compared: recorded under another {', '.join(other)} "
                         "(ppa_version / liberty / pins)")
        return
    od, nd = ppa_input_drive(old), ppa_input_drive(got)
    if od != nd:
        (res.notes if drive_stale else res.stale).append(
            f"{what}: ppa columns not compared: recorded under the input drive {od or '(none named)'}, weighed now "
            f"under {nd or '(none named)'}, the task's: not comparable")
        _compare_mapped(res, old.get(PPA_MAPPED_KEY), got.get(PPA_MAPPED_KEY), what, strict)
        return
    diffs = [f"{what}: ppa.{k} recorded {old.get(k)!r}, now {got.get(k)!r}"
             for k in PPA_COMPARED if old.get(k) != got.get(k)]
    res.fails += diffs
    if not diffs:
        res.notes.append("ppa columns reproduced")
    _compare_mapped(res, old.get(PPA_MAPPED_KEY), got.get(PPA_MAPPED_KEY), what, strict)


def _compare_mapped(res, old, got, what, strict):
    """The `ppa.mapped` columns (flow A1') of a record against a fresh mapping: exactly equal when the mapping is the same
    (version, liberty, mapped pins, script, Yosys and ABC builds equal), a note when it cannot be compared. A record whose design
    the mapping could not weigh (`available: false`), or with no `mapped` object (made before WP-X4), is not compared."""
    if not (isinstance(old, dict) and old.get("available") is True):
        return
    if not isinstance(got, dict) or got.get("available") is not True:
        why = got.get("reason", "no `mapped` in the result") if isinstance(got, dict) else "no `mapped` in the result"
        if strict:
            res.fails.append(f"{what}: ppa.mapped columns recorded, not mapped now: {why}")
        else:
            res.notes.append(f"ppa.mapped columns not re-weighed ({why})")
        return
    other = [k for k in PPA_MAPPED_IDENTITY + PPA_MAPPED_TOOLS if old.get(k) != got.get(k)]
    if other:
        res.notes.append(f"ppa.mapped columns not compared: recorded under another {', '.join(other)}")
        return
    diffs = [f"{what}: ppa.mapped.{k} recorded {old.get(k)!r}, now {got.get(k)!r}"
             for k in PPA_MAPPED_COMPARED if old.get(k) != got.get(k)]
    res.fails += diffs
    if not diffs:
        res.notes.append("ppa.mapped columns reproduced")


# ---------------------------------------------------------------------------
# environment: git, files, subprocesses (not pure)
# ---------------------------------------------------------------------------

def checker_python():
    return os.environ.get("SVGOLF_PYTHON") or shutil.which("python3.12") or sys.executable


def git_revision(path):
    """HEAD of the repository containing `path`, with `+dirty` if the trusted
    base (DIRTY_PATHSPEC) has uncommitted changes; None if git cannot say."""
    try:
        rev = subprocess.run(["git", "-C", path, "rev-parse", "HEAD"], capture_output=True,
                             text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", path, "status", "--porcelain", "--"]
                               + list(DIRTY_PATHSPEC), capture_output=True, text=True).stdout.strip()
        return rev + ("+dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return None


def statement_files(task, svgolf=SVGOLF):
    """The trusted statement files of `task` (above), relative to `svgolf`, in import order: the module task.json
    `statement.module` names and every svgolf/ module it imports, transitively (read from each file's header,
    `lean_imports`). Raises Refused if the statement module is not a file of `svgolf`."""
    mod = _get(task, "statement", "module")
    if not isinstance(mod, str) or not mod:
        raise Refused([f"task {task.get('name')!r} names no statement module (task.json `statement.module`)"])
    out, todo = [], [mod]
    while todo:
        m = todo.pop(0)
        rel = m.replace(".", "/") + ".lean"
        path = os.path.join(svgolf, rel)
        if rel in out or not os.path.isfile(path):
            if m == mod:
                raise Refused([f"the statement module {mod} is not a file of svgolf/ ({rel})"])
            continue        # outside svgolf/: ls-sv's LeanModels, a package
        out.append(rel)
        with open(path, encoding="utf-8") as fh:
            todo += lean_imports(fh.read())
    return out


def current_statement(task, svgolf=SVGOLF):
    """{file: sha256} of `task`'s trusted statement files as they are now (`statement_files`): what a record's
    `checker.statement` is compared with."""
    return {rel: sha256_file(os.path.join(svgolf, rel)) for rel in statement_files(task, svgolf)}


def current_statement_or_none(task, svgolf=SVGOLF):
    """`current_statement` of `task`, or None (not compared) for no task or a task without a statement module (a
    test's toy task)."""
    if task is None:
        return None
    try:
        return current_statement(task, svgolf)
    except Refused:
        return None


def statement_mismatch(rec, statement):
    """Why `rec` was not checked under `statement` (`current_statement` of its task), or None."""
    got = _get(rec, "checker", "statement")
    if not isinstance(got, dict):
        return "checked before records named the statement they were checked under (2026-11-07)"
    diff = sorted(k for k in set(got) | set(statement) if got.get(k) != statement.get(k))
    if diff:
        return "checked under another statement (" + ", ".join(diff) + " differ)"
    return None


def checker_file_hashes(svgolf=SVGOLF):
    out = {}
    for rel in CHECKER_FILES:
        p = os.path.join(svgolf, rel)
        if os.path.isfile(p):
            out[rel] = sha256_file(p)
    return out


def collect_environment(svgolf=SVGOLF, task=None):
    tc = os.path.join(svgolf, "lean-toolchain")
    toolchain = None
    if os.path.isfile(tc):
        with open(tc, encoding="utf-8") as fh:
            toolchain = fh.read().strip() or None
    env = {"svgolf_revision": git_revision(svgolf), "lean_toolchain": toolchain,
           "files": checker_file_hashes(svgolf)}
    if task is not None:
        try:
            env["statement"] = current_statement(task, svgolf)
        except Refused:
            env["statement"] = None        # a task without a statement module (a test's toy task): none recorded
    return env


def current_flow(svgolf=SVGOLF, flow=COMB_FLOW):
    """The pinned flow `flow` ("comb" or "seq", FLOW_FILES) as it is now: its name, the sha256 of canon.ys and of
    the flow's script and GE table (svgolf.ys and ge.json, or svgolf_seq.ys and ge_seq.json), and Yosys's version
    line (None if Yosys cannot be run). A record is compared with the flow of its task's kind (`task_flow`).
    The Yosys is the one score.py runs: the rating build (score/yosys_wasm.py, the pinned WebAssembly Yosys, through
    `checker_python`) unless $SVGOLF_YOSYS names another; a launcher whose module is not the pinned one exits non-zero,
    so it has no version line here. Read once per process."""
    sc = os.path.join(svgolf, "score")
    script, table = FLOW_FILES[flow]
    ver = yosys_version_line(svgolf)

    def sha(name):
        p = os.path.join(sc, name)
        return sha256_file(p) if os.path.isfile(p) else None

    return {"flow": flow, "yosys": ver, "canon_script_sha256": sha("canon.ys"),
            "script_sha256": sha(script), "ge_table_sha256": sha(table)}


_YOSYS_LINES = {}


def yosys_version_line(svgolf=SVGOLF):
    """`yosys -V` of the Yosys the flow runs (`current_flow`), or None when it cannot be run."""
    yosys = os.environ.get("SVGOLF_YOSYS")
    cmd = [yosys, "-V"] if yosys else [checker_python(), "-B", os.path.join(svgolf, "score", "yosys_wasm.py"), "-V"]
    key = tuple(cmd)
    if key not in _YOSYS_LINES:
        try:
            _YOSYS_LINES[key] = subprocess.run(cmd, capture_output=True, text=True,
                                               check=True).stdout.strip() or None
        except (OSError, subprocess.CalledProcessError):
            _YOSYS_LINES[key] = None
    return _YOSYS_LINES[key]


def current_flows(svgolf=SVGOLF):
    """{flow name: `current_flow(svgolf, name)`} for every flow of FLOW_FILES."""
    return {name: current_flow(svgolf, name) for name in FLOW_FILES}


def run_check(task_dir, sv, lean, *, check_py=CHECK_PY, lean_wrap=None,
              postsynth=DEFAULT_POSTSYNTH_MODE, ppa=OFFICIAL_PPA_MODE, sandbox=OFFICIAL_SANDBOX_MODE):
    """check.py on one submission; returns (exit status, result JSON). Raises
    RuntimeError if it produced no JSON. check.py runs with `--postsynth
    <postsynth>`: the leaderboard's artifacts are FULL unless a light record
    was asked for (check.py's own default, light, is for local feedback); and with
    `--ppa require`: the sky130 PPA columns are part of an official artifact, so an
    absent liberty is an infrastructure error (exit status 2: never a verdict, never
    a record), not a record without the columns. And with `--sandbox require` (WP-S): the submission's
    Lean, the extractor, Yosys and Verilator run under the OS sandbox, or the check is an infrastructure
    error."""
    env = dict(os.environ)
    if lean_wrap is not None:
        env["SVGOLF_LEAN_WRAP"] = lean_wrap
    proc = subprocess.run([checker_python(), check_py, task_dir, sv, lean, "--sandbox", sandbox,
                           "--ppa", ppa, "--postsynth", postsynth], capture_output=True, text=True, env=env)
    try:
        return proc.returncode, json.loads(proc.stdout)
    except ValueError:
        raise RuntimeError(f"check.py (exit {proc.returncode}) printed no JSON:\n"
                           + (proc.stdout + proc.stderr)[-1500:])


def run_rescore(sv, task_dir, *, score_py=SCORE_PY, timeout=3600, ppa_py=None, mapped=True, seq=False):
    """score.py on the stored design at the task's scoring point. With `ppa_py` (score/ppa.py,
    for a record that carries PPA columns) the same pinned flow runs ONCE through ppa.py, whose
    `score` is score.py's result unchanged, and the result carries the weighed columns as
    `ppa`; if ppa.py cannot weigh (the pinned liberty is absent here, say), score.py runs
    alone and `ppa` is `{"available": false, "reason": ...}`: the rescore itself never
    depends on the liberty. `mapped` False passes `--no-mapped` (no flow A1' mapping, for a
    record that has no mapped columns to reproduce). `seq` (a clocked record, `checker.flow`
    "seq") passes `--seq` to both: the clocked flow, svgolf_seq.ys and ge_seq.json (ppa.py maps
    nothing then)."""
    flow_arg = ["--seq"] if seq else []
    if ppa_py:
        proc = subprocess.run([checker_python(), ppa_py, sv, "--task", task_dir] + flow_arg
                              + ([] if mapped and not seq else ["--no-mapped"]),
                              capture_output=True, text=True, timeout=timeout)
        try:
            out = json.loads(proc.stdout)
        except ValueError:
            out = {}
        if proc.returncode == 0 and "score" in out and "ppa" in out:
            return dict(out["score"], ppa=dict(out["ppa"], available=True))
        why = " ".join(str(out.get("error", proc.stderr[-300:] or proc.returncode)).split())
        return dict(run_rescore(sv, task_dir, score_py=score_py, timeout=timeout, seq=seq),
                    ppa={"available": False, "reason": why[:400]})
    proc = subprocess.run([checker_python(), score_py, sv, "--task", task_dir] + flow_arg,
                          capture_output=True, text=True, timeout=timeout)
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        raise RuntimeError("score.py printed no JSON:\n" + (proc.stdout + proc.stderr)[-1000:])
    if proc.returncode != 0 or "error" in out:
        raise RuntimeError(str(out.get("error", proc.returncode))[:400])
    return out


def today_utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------

# a task's name: its directory under tasks/ (never a path: `../x` or `a/../b` is no task)
TASK_NAME_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}")


def load_task(tasks_dir, name):
    if not isinstance(name, str) or not TASK_NAME_RE.fullmatch(name):
        raise FileNotFoundError(f"no such task: {name!r} (a task is named by its directory under tasks/: letters, "
                                "digits, `_` and `-`)")
    path = os.path.join(tasks_dir, name, "task.json")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"no such task: {name} ({path})")
    with open(path, encoding="utf-8") as fh:
        task = json.load(fh)
    bad = task_leaderboard_problems(task)
    if bad:
        raise ValueError(f"{path}: " + "; ".join(bad))
    return task


# A task of this kind has no trusted statement yet (README.md, "Exploration tasks"): it has no records, no par and
# no board here. Its unproved entries are on an exploration board of their own (leaderboard/exploreboard.py).
EXPLORE_KIND = "explore-stream"


def is_explore_task(tasks_dir, name):
    try:
        with open(os.path.join(tasks_dir, name, "task.json")) as fh:
            return json.load(fh).get("kind") == EXPLORE_KIND
    except (OSError, ValueError):
        return False


def all_task_names(tasks_dir):
    """The tasks with a statement (every board, record and par is of one of these); an exploration task is not one."""
    return sorted(t for t in os.listdir(tasks_dir)
                  if os.path.isfile(os.path.join(tasks_dir, t, "task.json")) and not is_explore_task(tasks_dir, t))


RESERVED_HANDLE = (f"the handle `{REFERENCE_PLAYER}` is par's own (its records are par, not entries; "
                   "`seed-references` makes them): a player's record needs a handle of its own")


def not_par_design(task_name, stem):
    """Why a design that is not par's is never recorded under REFERENCE_PLAYER (decided 2026-11-12)."""
    stem = stem or "none: the task has no par line in leaderboard/" + PAR_FILE
    return (f"only par's design ({stem}) is recorded under `{REFERENCE_PLAYER}`; every other design of {task_name} is "
            "an entry, recorded under a player's handle")


def add_submission(args, *, sv, lean, player, assisted_by, notes, date, from_check=None, reference=False):
    """Check (or read the result of) one submission and record it. Returns the
    record's path. Raises Refused (not accepted / malformed / duplicate) or
    RuntimeError (infrastructure). Only `seed-references` (`reference`) records
    under REFERENCE_PLAYER, and only par's design (decided 2026-11-12)."""
    task = load_task(args.tasks_dir, args.task)
    mode = getattr(args, "postsynth", None) or DEFAULT_POSTSYNTH_MODE
    # The board's own data directory takes only a record whose kernel check `add` ran itself, in the sandbox: a
    # stored result (`--from-check`) and an unsandboxed run (`--sandbox off`) are for a `--data-dir` trial
    official = is_official_data_dir(args.data_dir)
    if official and from_check:
        raise Refused(["--from-check records a stored check.py result without running the check: the board's own "
                       "data directory (leaderboard/data) takes only a record whose check `add` runs itself (use "
                       "--data-dir DIR for a trial with a stored result)"])
    if official and getattr(args, "sandbox", OFFICIAL_SANDBOX_MODE) == "off":
        raise Refused(["--sandbox off: the board's own data directory (leaderboard/data) takes only a record whose "
                       "check ran in the OS sandbox (use --data-dir DIR for an unsandboxed trial)"])
    with open(sv, "rb") as fh:
        sv_bytes = fh.read()
    with open(lean, "rb") as fh:
        lean_bytes = fh.read()
    task_dir = os.path.join(args.tasks_dir, args.task)
    # Fail fast, before minutes of Lean: malformed human fields, and a duplicate.
    problems = []
    for fn, arg in ((normalize_player, player), (normalize_assisted_by, assisted_by),
                    (normalize_notes, notes), (normalize_date, date)):
        try:
            fn(arg)
        except Refused as e:
            problems += e.problems
    if player == REFERENCE_PLAYER and not reference:
        problems.append(RESERVED_HANDLE)
    elif player == REFERENCE_PLAYER and sha256_file(sv) not in par_names(args.tasks_dir, task):
        problems.append(not_par_design(task["name"], par_stem(args.tasks_dir, task)))
    if problems:
        raise Refused(problems)
    for _, other, _ in load_records(args.data_dir, args.task):
        if (isinstance(other, dict) and other.get("player") == player
                and _get(other, "files", "sv", "sha256") == sha256_bytes(sv_bytes)
                and _get(other, "files", "lean", "sha256") == sha256_bytes(lean_bytes)):
            raise Refused([f"already recorded: {other.get('record_hash')} (same player, same "
                           "files)"])
    if not reference:
        # the rules for a record (decided 2026-11-25) that the files and the notes decide, before minutes of Lean: no
        # score number in the notes or the design's comments, a licence notice of what the design is built on kept,
        # a header comment of its own (`file_rule_problems`); the writeup and the credit are asked for after
        problems = file_rule_problems(sv_bytes.decode("utf-8", errors="replace"),
                                      lean_bytes.decode("utf-8", errors="replace"), notes,
                                      add_candidates(args, task, date), date)
        if problems:
            raise Refused(problems)
    env_before = collect_environment(task=task)    # read BEFORE the check: the checker and the statement as it ran
    if from_check:
        with open(from_check, encoding="utf-8") as fh:
            res = json.load(fh)
    else:
        # check.py reads a snapshot of exactly the bytes that are hashed and stored
        with tempfile.TemporaryDirectory(prefix="svgolf-lb-") as snap:
            sv_snap = os.path.join(snap, os.path.basename(sv))
            lean_snap = os.path.join(snap, os.path.basename(lean))
            with open(sv_snap, "wb") as fh:
                fh.write(sv_bytes)
            with open(lean_snap, "wb") as fh:
                fh.write(lean_bytes)
            rc, res = run_check(task_dir, sv_snap, lean_snap, check_py=args.check_py,
                                lean_wrap=args.lean_wrap, postsynth=mode, sandbox=args.sandbox)
        if rc == 2 or res.get("stage") == "infrastructure":
            raise RuntimeError("check.py reports an infrastructure error (not a verdict on the "
                               "submission): " + str((res.get("errors") or ["?"])[0])[:600])
        env_after = collect_environment(task=task)
        changed = sorted(k for k, v in env_after["files"].items() if env_before["files"].get(k) != v)
        changed += sorted(k for k, v in (env_after.get("statement") or {}).items()
                          if (env_before.get("statement") or {}).get(k) != v)
        if changed:
            raise Refused([f"checker or statement files changed while the check ran ({', '.join(changed)}): "
                           "the result cannot be attributed to one checker; run it again"])
        if official and (res.get("sandbox") or {}).get("active") is not True:
            raise Refused(["the check did not run in the OS sandbox (`sandbox.active` is not true; `--sandbox auto` "
                           "on a machine without a working mechanism): the board's own data directory "
                           "(leaderboard/data) takes only a sandboxed check (use --data-dir DIR for a trial)"])
    rec = build_record(task, res, player=player, assisted_by=assisted_by, notes=notes,
                       submitted_at=date, sv_name=sv, sv_bytes=sv_bytes, lean_name=lean,
                       lean_bytes=lean_bytes, environment=env_before, postsynth=mode)
    if args.require_clean:
        dirty = [k for k in ("svgolf_revision", "lean_surfaces_revision")
                 if not rec["checker"][k] or str(rec["checker"][k]).endswith("+dirty")]
        if dirty:
            raise Refused([f"--require-clean: {dirty} unknown or dirty in "
                           f"{ {k: rec['checker'][k] for k in dirty} }"])
    return store_record(args.data_dir, rec, sv_bytes, lean_bytes)


def is_official_data_dir(data_dir):
    """Whether `data_dir` is the board's own data directory, `leaderboard/data` (DEFAULT_DATA), by real path."""
    return os.path.realpath(data_dir) == os.path.realpath(DEFAULT_DATA)


def add_candidates(args, task, date, exclude=()):
    """What a record `add` makes may be built on (`rule_candidates`): the task's reference designs and the records of
    the board (leaderboard/data) and of `--data-dir`, submitted no later than `date`."""
    dirs = [DEFAULT_DATA] + ([args.data_dir] if not is_official_data_dir(args.data_dir) else [])
    return rule_candidates(task, args.tasks_dir, dirs, exclude=set(exclude), before=date)


def cmd_add(args):
    try:
        path = add_submission(args, sv=args.sv, lean=args.lean, player=args.player,
                              assisted_by=args.assisted_by, notes=args.notes,
                              date=args.date or today_utc(), from_check=args.from_check)
    except Refused as e:
        print("REFUSED: the submission was not added:", file=sys.stderr)
        for p in e.problems:
            print(f"  - {p}", file=sys.stderr)
        return 1
    except (RuntimeError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    with open(path, encoding="utf-8") as fh:
        rec = json.load(fh)
    print(f"added {args.task}/{rec['record_hash'][:12]}: {rec['player']}, {score_text(rec)}, "
          f"{rec['proof']['lines']} proof lines -> {os.path.relpath(path)}")
    ps = rec["postsynth"]
    if record_flow(rec) == SEQ_FLOW:
        pts = ps["points"]
        print(f"  post-synthesis check (clocked): {record_mode(ps)} mode at {len(pts)} point(s), "
              + ", ".join(f"{q['point']} ({len(q['seeds'])} seeds, {sum(s['cycles'] for s in q['seeds'])} cycles)"
                          for q in pts) + ", 0 mismatches"
              + ("; a LIGHT record, marked so on the board, for local use: an official record needs `add` without "
                 "`--postsynth light` (the full check)" if record_mode(ps) == "light" else ""))
    elif record_mode(ps) == "light":
        print(f"  NOTE: the post-synthesis check ran in LIGHT mode ({ps['vectors']} of "
              f"{ps.get('full_vectors', ps['vectors'])} vectors): this is a light record, marked "
              "so on the board, for local use; an official record needs `add` without "
              "`--postsynth light` (the full check)")
    else:
        print(f"  post-synthesis check: full mode ({ps['vectors']} vectors)")
    pb = rec.get(PPA_KEY)
    if isinstance(pb, dict) and pb.get("available") is True:
        cols = ranked_columns(rec)
        exact = combined.of_record(rec)
        print(f"  the ranked sky130 score (A0', {pb['ppa_version']}): {pb['area_um2_sky130']} um^2, "
              f"{fmt_time(cols)} ps" + (f" (area x time {combined.um2ns(exact):.2f} {combined.UNIT_ASCII})"
                                        if exact is not None else "")
              + f"; input drive {ppa_input_drive(pb) or '(none named)'}")
        mb = pb.get(PPA_MAPPED_KEY)
        if isinstance(mb, dict) and mb.get("available") is True:
            print(f"  sky130 mapped columns (A1', real abc -liberty; extra and unranked): "
                  f"{mb['area_um2_sky130_mapped_v1']} um^2, {mb['mapped_delay_sky130_v1']} ps, "
                  f"{mb['mapped_cells_sky130_v1']} cells ({mb['ppa_mapped_version']})")
        elif isinstance(mb, dict):
            print(f"  NOTE: the sky130 mapped (A1') columns were not computed: {mb.get('reason')}")
    elif isinstance(pb, dict):
        print(f"  NOTE: the sky130 columns were not computed: {pb.get('reason')}; the record is not ranked")
    else:
        print("  NOTE: this record carries no sky130 columns (the check result has no `ppa` key: "
              "`check.py --ppa off`, or a checker from before them): the boards rank the sky130 score, "
              "so it is NOT RANKED until it is backfilled (checked again with `--ppa require`)")
    # the ASAP7 view (decided 2026-11-09) ranks a record once its columns are measured beside it; since 2026-11-25
    # `add` measures them itself and binds them in the task's table (`bind_asap7`), unless --no-asap7
    later = (f"`leaderboard.py asap7 --write --task {args.task}` measures them (the five pinned liberty files first: "
             f"`{ASAP7_FETCH_CMD}`), and `submit` measures them before it hands the record in")
    if args.no_asap7:
        print(f"  NOTE: the ASAP7 columns were not measured (--no-asap7): {later}")
    else:
        # bound in the board's table only for a record of the board (or in the table --asap7-dir names): a --data-dir
        # trial's design is measured and shown, never written into the board's ASAP7 view
        write = (is_official_data_dir(args.data_dir)
                 or os.path.realpath(args.asap7_dir) != os.path.realpath(ASAP7_DIR))
        try:
            entry, written, why = bind_asap7(load_task(args.tasks_dir, args.task), rec, data_dir=args.data_dir,
                                             tasks_dir=args.tasks_dir, asap7_dir=args.asap7_dir, ppa_py=args.ppa_py,
                                             write=write)
        except (OSError, ValueError, KeyError) as e:
            entry, written, why = None, False, str(e)
        if entry is not None:
            print("  ASAP7: not placed and routed yet (cells-only maintenance data retained internally)"
                  + (f"; bound in {os.path.relpath(asap7_path(args.task, args.asap7_dir))}" if written else
                     "; a --data-dir trial: not written into the maintenance table" if not write else ""))
        if why:
            print(f"  NOTE: the ASAP7 columns were NOT {'measured' if entry is None else 'bound'}: {why}. {later}")
    # the rules for a record (decided 2026-11-25) that `add` asks for rather than refuses: what the design and the
    # proof are near (the writeup may name it), and the writeup itself, which `submit` and the pull request's check
    # require
    try:
        with open(args.sv, encoding="utf-8", errors="replace") as fh:
            sv_text = fh.read()
        with open(args.lean, encoding="utf-8", errors="replace") as fh:
            lean_text = fh.read()
        task = load_task(args.tasks_dir, args.task)
        cands = add_candidates(args, task, rec["submitted_at"], exclude={rec["record_hash"]})
        near = near_note(sv_text, lean_text, cands)
        if near and credit_problems(sv_text, lean_text, credit_text_of(rec, sv_text, lean_text), cands):
            print(f"  ASK: {near}: name the one it was built on in the writeup (its parent: the hash, a link and a "
                  "diff), or, if it is your own, say so there naming it; `submit` and the pull request's check refuse "
                  "a record that leaves it unnamed (CONTRIBUTING.md, \"The rules for a record\")")
    except (OSError, ValueError, KeyError, TypeError):
        pass                                # the record is written: a question that cannot be asked is no failure
    print(f"  NEXT: the writeup, leaderboard/writeups/{rec['record_hash']}.html (copy "
          "leaderboard/writeups/TEMPLATE.html): a record goes in with it, so `submit` and the pull request's check "
          "refuse one without it (README.md, \"Writeups\")")
    return 0


# ---------------------------------------------------------------------------
# re-making a record (decided 2026-11-16): the proof checked again, the scores carried
# ---------------------------------------------------------------------------
#
# A change of the checker, of the library pin or of a task's statement leaves a stored record unranked (another
# `checker.statement`) or its proof no longer compiling, while its design and its score are what they were. `remake`
# replaces such a record by a new one: the PROOF is checked again under the current checker (a check.py result of the
# stored design and of a proof: the stored one, or the maintainers' port of it when the stored one no longer compiles;
# never a changed design), and the SCORES are carried from the old record unchanged. Carrying is right exactly when
# the design file is the same and the score was measured under the scoring flow that is pinned now (Yosys, the
# canonicalization and scoring scripts, the GE table, the sky130 pins, liberty, script and input drive): `remake`
# refuses otherwise, and such a record must be measured again on the rating build (`add`). The new record says what
# was done in its key `remade`; the player, `assisted_by`, the date and the notes stay the player's. The old record
# leaves the data directory (the git history keeps its three files, the player's proof among them), its writeup
# moves to the new hash, and the derived tables (the ASAP7 view, the routed course, the other sizes), whose
# measurements are of the design file, name the new record instead of the old one; nothing is measured again.

REMADE_KEY = "remade"
REMADE_FIELDS = ("date", "from_record", "proof", "original_lean_sha256", "scores", "reason")
REMADE_PROOFS = ("original", "maintainer port")
REMADE_CARRIED = ("canonical_sha256", "score", "postsynth", PPA_KEY)   # what `remade.scores` "carried" means
# `remade.scores`: "carried" (`remake`: the scoring flow is the one the record was measured under) or "measured"
# (decided 2026-11-24, `remake --measure`: the scoring flow changed, so the re-make's own check measured them again on
# the rating build, as `add` would; the player, `assisted_by`, the date and the notes stay the player's)
REMADE_SCORES = ("carried", "measured")


def remade_problems(rec):
    """Structural problems of a record's `remade` object ([] when it is well-formed). Pure."""
    m = rec.get(REMADE_KEY)
    if not isinstance(m, dict) or set(m) != set(REMADE_FIELDS):
        return [f"remade must be an object with exactly the keys {list(REMADE_FIELDS)}"]
    p = []
    if not (isinstance(m["date"], str) and DATE_RE.fullmatch(m["date"])):
        p.append("remade.date must be an ISO date")
    if not (isinstance(m["from_record"], str) and SHA_RE.fullmatch(m["from_record"])):
        p.append("remade.from_record must be the hash of the record this one replaces")
    elif m["from_record"] == rec.get("record_hash"):
        p.append("remade.from_record is the record's own hash")
    if not (isinstance(m["original_lean_sha256"], str) and SHA_RE.fullmatch(m["original_lean_sha256"])):
        p.append("remade.original_lean_sha256 must be a sha256 hex digest (the player's proof as first recorded)")
    lean = _get(rec, "files", "lean", "sha256")
    want = "original" if m["original_lean_sha256"] == lean else "maintainer port"
    if m["proof"] not in REMADE_PROOFS:
        p.append(f"remade.proof must be one of {list(REMADE_PROOFS)}")
    elif m["proof"] != want:
        p.append(f"remade.proof is {m['proof']!r}, but the stored proof is {'' if want == 'original' else 'not '}the "
                 "player's (remade.original_lean_sha256)")
    if m["scores"] not in REMADE_SCORES:
        p.append(f"remade.scores must be one of {list(REMADE_SCORES)}")
    if not (isinstance(m["reason"], str) and m["reason"].strip() and len(m["reason"]) <= MAX_NOTES):
        p.append(f"remade.reason must be a non-empty string of at most {MAX_NOTES} characters")
    return p


def pinned_flow(task, expected=None, svgolf=SVGOLF):
    """The scoring flow of `task`'s kind as the tree pins it: tests/expected.json's `flow` (a combinational task) or
    `flow_seq` (a clocked one), the Yosys build the boards are measured under and the hashes of the flow's files,
    checked against the files themselves. Returns (flow, problems); `flow` in `flow_of`'s shape."""
    if expected is None:
        expected = load_expected()
    name = task_flow(task)
    pins = expected.get("flow_seq" if name == SEQ_FLOW else "flow") or {}
    now = current_flow(svgolf, name)
    flow = {"flow": name, "yosys": pins.get("yosys_version"), "canon_script_sha256": pins.get("canon_script_sha256"),
            "script_sha256": pins.get("script_sha256"), "ge_table_sha256": pins.get("ge_table_sha256")}
    bad = [f"tests/expected.json pins {k} {flow[k]!r} but the file is {now[k]!r}"
           for k in ("canon_script_sha256", "script_sha256", "ge_table_sha256") if flow[k] != now[k]]
    if not flow["yosys"]:
        bad.append("tests/expected.json pins no Yosys build for the flow")
    return flow, bad


def load_expected(path=EXPECTED_JSON):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def ls_revision(svgolf=SVGOLF):
    """The library's revision as check.py records it (`stages.extract.lean_surfaces`): git HEAD of the library's
    checkout (the parent directory in the development layout, .lake/packages/lean-models standalone), `+dirty` when
    LeanModels/Sv or extractors/sv has uncommitted changes; None if git cannot say."""
    spec = importlib.util.spec_from_file_location("svgolf_layout", os.path.join(svgolf, "check", "layout.py"))
    layout = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(layout)
    root = layout.detect(svgolf)["ls_root"]
    try:
        rev = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True,
                             check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", root, "status", "--porcelain", "--", "LeanModels/Sv", "extractors/sv"],
                               capture_output=True, text=True).stdout.strip()
        return rev + ("+dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return None


LAT_LINE_RE = re.compile(r"^def lat\b.*$", re.M)


def build_remade_record(old, res, task, *, lean_bytes, reason, date, environment, lean_surfaces_revision, flow,
                        ppa_now=None, mapped_now=None, input_drive=None, old_lean_bytes=None):
    """The record that replaces `old` (an intact record of `task`): `res` is check.py's result for the stored design
    and the proof `lean_bytes`, `environment` `collect_environment(task=task)` read where the result is recorded
    (the checker files, the statement, the toolchain, the svGolf revision), `lean_surfaces_revision` the library's
    (`ls_revision`), `flow` the pinned scoring flow of the task's kind (`pinned_flow`), `ppa_now`/`mapped_now` the
    current sky130 identities (`ppa_identity`, `ppa_mapped_identity`) and `input_drive` the task's drive now. The score,
    the `ppa` columns, the post-synthesis record and the canonical text's hash are carried; the proof, the checker and
    the statement are the new check's. A clocked record's carried `cycles` must be the latency the new check proved
    (`stages.latency.declared`), and the proof's `def lat` line, which the carried post-synthesis points were checked
    against, must be the stored proof's (`old_lean_bytes`). Raises Refused with every problem at once. Pure."""
    p = []
    st = res.get("stages") if isinstance(res, dict) else None
    st = st if isinstance(st, dict) else {}
    if not isinstance(res, dict) or res.get("accepted") is not True or res.get("stage") != "done":
        p.append("the check result is not an accepted check (`accepted` true, stage `done`)")
    if isinstance(res, dict) and res.get("task") != task["name"]:
        p.append(f"the check is of task {res.get('task')!r}, not {task['name']!r}")
    if _get(st, "source", "sha256") != old["files"]["sv"]["sha256"]:
        p.append("the check is not of the record's design (stages.source.sha256 is not files.sv.sha256): a re-made "
                 "record keeps the player's design byte for byte")
    if _get(st, "source", "canonical_sha256") != old["canonical_sha256"]:
        p.append("the source gate's canonical text of the design is not the record's (stages.source.canonical_sha256):"
                 " what the scoring flow reads changed, so the score cannot be carried")
    lean_sha = sha256_bytes(lean_bytes)
    if _get(st, "solution", "sha256") != lean_sha:
        p.append("the check did not compile this proof (stages.solution.sha256 is not its sha256)")
    axioms = _get(st, "comparator", "result", "axioms")
    allowed = set(task.get("allowed_axioms", ["propext", "Classical.choice", "Quot.sound"]))
    if not isinstance(axioms, list) or not set(axioms) <= allowed:
        p.append(f"the proof's axioms {axioms!r} are not within the task's allowed set {sorted(allowed)}")
    mism = flow_mismatch(flow_of(old), flow)
    if mism:
        p.append(f"the scoring flow pinned now differs from the record's ({', '.join(mism)}): the score must be "
                 "measured again on the rating build (`add`), not carried")
    if record_flow(old) != task_flow(task):
        p.append("the record's flow is not its task's kind's")
    declared, cycles = _get(st, "latency", "declared"), old["score"].get("cycles")
    if (declared is not None or (cycles or 1) > 1) and declared != cycles:
        p.append(f"the check proved latency {declared!r}, the record's score counts {cycles!r} cycles: the score "
                 "cannot be carried")
    if old_lean_bytes is not None:
        was = LAT_LINE_RE.search(old_lean_bytes.decode("utf-8", "replace"))
        now = LAT_LINE_RE.search(lean_bytes.decode("utf-8", "replace"))
        if (was.group(0) if was else None) != (now.group(0) if now else None):
            p.append("the proof's `def lat` line is not the stored proof's: the carried post-synthesis points were "
                     "checked against the stored latency function")
    pb = old.get(PPA_KEY)
    if isinstance(pb, dict) and pb.get("available") is True:
        for k, v in (ppa_now or {}).items():
            if pb.get(k) != v:
                p.append(f"the sky130 columns were weighed under another {k} than the pinned one: they must be weighed "
                         "again, not carried")
        drift = ppa_drive_mismatch(pb, input_drive)
        if drift:
            p.append(drift + ": the columns must be weighed again, not carried")
        mb = pb.get(PPA_MAPPED_KEY)
        if isinstance(mb, dict) and mb.get("available") is True:
            for k, v in (mapped_now or {}).items():
                if mb.get(k) != v:
                    p.append(f"the mapped (A1') columns were computed under another {k} than the pinned one")
    if not isinstance(environment.get("svgolf_revision"), str) or environment["svgolf_revision"].endswith("+dirty"):
        p.append(f"the svGolf revision is unknown or dirty ({environment.get('svgolf_revision')!r}): a re-made record "
                 "names a committed checker")
    if not isinstance(lean_surfaces_revision, str) or lean_surfaces_revision.endswith("+dirty"):
        p.append(f"the library revision is unknown or dirty ({lean_surfaces_revision!r})")
    for fn, arg in ((normalize_date, date),):
        try:
            fn(arg)
        except Refused as e:
            p += e.problems
    try:
        lean_text = lean_bytes.decode("utf-8")
    except UnicodeDecodeError:
        lean_text = ""
        p.append("the .lean file is not UTF-8")
    if p:
        raise Refused(p)
    rec = copy.deepcopy(old)
    rec.pop("record_hash", None)
    rec.pop(REMADE_KEY, None)
    rec["files"]["lean"]["sha256"] = lean_sha
    imports = _get(st, "imports", "imports")
    if not isinstance(imports, list):
        imports = lean_imports(lean_text)
    rec["proof"] = {
        "axioms": sorted(axioms),
        "build_seconds": _get(st, "solution", "seconds"),
        "lines": lean_code_lines(lean_text),
        "imports": list(imports),
        "tactics": lean_tactics(lean_text),
        "uses_comb_view": any(m.startswith("LeanModels.Sv.CombView") for m in imports),
        "uses_comb_eq": any(m.startswith("LeanModels.Sv.CombEq") for m in imports),
    }
    chk = rec["checker"]
    chk.update({"svgolf_revision": environment["svgolf_revision"], "lean_surfaces_revision": lean_surfaces_revision,
                "lean_toolchain": environment.get("lean_toolchain"),
                "extractor_sha256": _get(st, "extract", "extractor_sha256"),
                "files": dict(sorted((environment.get("files") or {}).items()))})
    if isinstance(environment.get("statement"), dict) and environment["statement"]:
        chk["statement"] = dict(sorted(environment["statement"].items()))
    original = _get(old, REMADE_KEY, "original_lean_sha256") or old["files"]["lean"]["sha256"]
    rec[REMADE_KEY] = {"date": normalize_date(date), "from_record": old["record_hash"],
                       "proof": "original" if lean_sha == original else "maintainer port",
                       "original_lean_sha256": original, "scores": "carried", "reason": str(reason).strip()}
    rec["record_hash"] = compute_record_hash(rec)
    bad = validate_record(rec)
    if bad:
        raise Refused(["the re-made record is invalid: " + "; ".join(bad)])
    return rec


def build_remeasured_record(old, res, task, *, sv_bytes, lean_bytes, reason, date, environment,
                            lean_surfaces_revision, flow):
    """The record that replaces `old` (an intact record of `task`) when the SCORING FLOW changed (`remake --measure`,
    decided 2026-11-24): `res` is check.py's full result for the stored design and the proof `lean_bytes`, run under
    the flow pinned now, and the new record is exactly what `add` would build from it (`build_record`: the score, the
    `ppa` columns, the post-synthesis record, the proof and the checker are the new check's), with the player,
    `assisted_by`, the submission date, the notes and the file names of `old`, plus `remade` (`scores` "measured",
    `original_lean_sha256` carried along the chain as `remake` carries it). Refused unless the check is of the record's
    design byte for byte with the same canonical text, compiled that proof, and ran under the pinned flow (`flow`,
    `pinned_flow`); a clocked record's latency is the one the new check proved, whatever it was. Pure."""
    p = []
    st = res.get("stages") if isinstance(res, dict) else None
    st = st if isinstance(st, dict) else {}
    if _get(st, "source", "sha256") != old["files"]["sv"]["sha256"] or sha256_bytes(sv_bytes) != old["files"]["sv"]["sha256"]:
        p.append("the check is not of the record's design (stages.source.sha256 is not files.sv.sha256): a re-made "
                 "record keeps the player's design byte for byte")
    if _get(st, "source", "canonical_sha256") != old["canonical_sha256"]:
        p.append("the source gate's canonical text of the design is not the record's (stages.source.canonical_sha256)")
    lean_sha = sha256_bytes(lean_bytes)
    if _get(st, "solution", "sha256") != lean_sha:
        p.append("the check did not compile this proof (stages.solution.sha256 is not its sha256)")
    now = {"flow": task_flow(task), "yosys": _get(st, "score", "yosys_version"),
           "canon_script_sha256": _get(st, "score", "canon_script_sha256"),
           "script_sha256": _get(st, "score", "script_sha256"), "ge_table_sha256": _get(st, "score", "ge_table_sha256")}
    mism = flow_mismatch(now, flow)
    if mism:
        p.append(f"the check ran under another scoring flow than the pinned one ({', '.join(mism)}): a re-measured "
                 "record is measured on the rating build")
    if not isinstance(environment.get("svgolf_revision"), str) or environment["svgolf_revision"].endswith("+dirty"):
        p.append(f"the svGolf revision is unknown or dirty ({environment.get('svgolf_revision')!r}): a re-made record "
                 "names a committed checker")
    if not isinstance(lean_surfaces_revision, str) or lean_surfaces_revision.endswith("+dirty"):
        p.append(f"the library revision is unknown or dirty ({lean_surfaces_revision!r})")
    try:
        normalize_date(date)
    except Refused as e:
        p += e.problems
    if p:
        raise Refused(p)
    rec = build_record(task, res, player=old["player"], assisted_by=old["assisted_by"], notes=old["notes"],
                       submitted_at=old["submitted_at"], sv_name=old["files"]["sv"]["name"], sv_bytes=sv_bytes,
                       lean_name=old["files"]["lean"]["name"], lean_bytes=lean_bytes, environment=environment,
                       postsynth=record_mode(old.get("postsynth") or {}))
    rec.pop("record_hash", None)
    original = _get(old, REMADE_KEY, "original_lean_sha256") or old["files"]["lean"]["sha256"]
    rec[REMADE_KEY] = {"date": normalize_date(date), "from_record": old["record_hash"],
                       "proof": "original" if lean_sha == original else "maintainer port",
                       "original_lean_sha256": original, "scores": "measured", "reason": str(reason).strip()}
    rec["record_hash"] = compute_record_hash(rec)
    bad = validate_record(rec)
    if bad:
        raise Refused(["the re-made record is invalid: " + "; ".join(bad)])
    return rec


def _replace_tag(of, old_hash, new_hash):
    return sorted(new_hash if x == old_hash else x for x in of)


def repoint_tables(task_name, old_hash, new_hash, *, asap7_dir=ASAP7_DIR, pnr_dir=ASAP7PNR_DIR, sizes_dir=None,
                   writeups_dir=WRITEUPS_DIR, write=True):
    """Make the derived files that name record `old_hash` of `task_name` name `new_hash` instead (a re-made record):
    the ASAP7 view's and the routed course's `of` (and the routed `record`, the first record the sorted `of` names, as
    `asap7pnr_import` sets it), the other sizes' `records` (in hash order, as `sizes.plan_designs` lists them), and the
    writeup's file name. Each table is written back in its own written form; no measurement changes. Returns the
    paths it changed (with `write` False, the paths it would change)."""
    changed = []
    tag_old, tag_new = f"record:{old_hash}", f"record:{new_hash}"
    for d in (asap7_dir, pnr_dir):
        path = os.path.join(d, f"{task_name}.json")
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        hit = False
        for e in data.get("designs") or []:
            if tag_old in (e.get("of") or []):
                e["of"] = _replace_tag(e["of"], tag_old, tag_new)
                if "record" in e:
                    recs = [x[len("record:"):] for x in e["of"] if x.startswith("record:")]
                    e["record"] = recs[0] if recs else None
                hit = True
        if hit:
            changed.append(path)
            if write:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps(data, indent=1, sort_keys=True) + "\n")
    sizes = _load_sizes()
    path = sizes.data_path(task_name, sizes_dir or sizes.OUT_DIR)
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        hit = False
        for e in data.get("designs") or []:
            rs = e.get("records") or []
            if any(r.get("record_hash") == old_hash for r in rs):
                for r in rs:
                    if r.get("record_hash") == old_hash:
                        r["record_hash"] = new_hash
                e["records"] = sorted(rs, key=lambda r: r["record_hash"])
                hit = True
        if hit:
            changed.append(path)
            if write:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(sizes.data_text(data))
    src = os.path.join(writeups_dir, f"{old_hash}.html") if writeups_dir else None
    if src and os.path.isfile(src):
        dst = os.path.join(writeups_dir, f"{new_hash}.html")
        if os.path.exists(dst):
            raise Refused([f"{os.path.relpath(dst)} already exists"])
        changed.append(dst)
        if write:
            os.replace(src, dst)
    return changed


def cmd_remake(args):
    """`remake`: replace a record by one whose proof is checked again and whose scores are carried (above). Exit 0
    the record was re-made (or, with --dry-run, would be), 1 refused, 2 usage or infrastructure."""
    try:
        task = load_task(args.tasks_dir, args.task)
        old_path, old = find_record(args.data_dir, args.task, args.record)
        if not intact(old_path, old):
            raise Refused([f"{os.path.relpath(old_path)} is not an intact record (hash, name, shape): it cannot be "
                           "re-made"])
        with open(args.check, encoding="utf-8") as fh:
            res = json.load(fh)
        _, sv_path, stored_lean = record_paths(args.data_dir, args.task, old["record_hash"])
        with open(sv_path, "rb") as fh:
            sv_bytes = fh.read()
        if sha256_bytes(sv_bytes) != old["files"]["sv"]["sha256"]:
            raise Refused([f"{os.path.relpath(sv_path)} is not the record's design (sha256)"])
        with open(args.lean or stored_lean, "rb") as fh:
            lean_bytes = fh.read()
        with open(stored_lean, "rb") as fh:
            old_lean_bytes = fh.read()
        flow, bad = pinned_flow(task)
        if bad:
            raise Refused(bad)
        if getattr(args, "measure", False):
            # the scores are the check's own, so the check is held to `add`'s rules: on the board's own data
            # directory it ran in the OS sandbox
            if is_official_data_dir(args.data_dir) and (res.get("sandbox") or {}).get("active") is not True:
                raise Refused(["--measure: the check did not run in the OS sandbox (`sandbox.active` is not true): "
                               "the board's own data directory takes only a sandboxed check's numbers"])
            rec = build_remeasured_record(old, res, task, sv_bytes=sv_bytes, lean_bytes=lean_bytes,
                                          reason=args.reason, date=args.date or today_utc(),
                                          environment=collect_environment(task=task),
                                          lean_surfaces_revision=ls_revision(), flow=flow)
        else:
            rec = build_remade_record(old, res, task, lean_bytes=lean_bytes, reason=args.reason,
                                      date=args.date or today_utc(), environment=collect_environment(task=task),
                                      lean_surfaces_revision=ls_revision(), flow=flow, ppa_now=ppa_identity(),
                                      mapped_now=ppa_mapped_identity(),
                                      input_drive=ppa_setup_now(task).get("input_drive"),
                                      old_lean_bytes=old_lean_bytes)
        writeups = WRITEUPS_DIR if is_official_data_dir(args.data_dir) else None
        tables = dict(asap7_dir=args.asap7_dir, pnr_dir=args.asap7pnr_dir, writeups_dir=writeups) \
            if is_official_data_dir(args.data_dir) else None
        if args.dry_run:
            would = repoint_tables(args.task, old["record_hash"], rec["record_hash"], write=False, **tables) \
                if tables else []
            print(f"would re-make {args.task}/{old['record_hash'][:12]} as {rec['record_hash'][:12]} "
                  f"({rec[REMADE_KEY]['proof']}); would re-point: {', '.join(os.path.relpath(x) for x in would) or 'none'}")
            return 0
        path = store_record(args.data_dir, rec, sv_bytes, lean_bytes)
        for x in record_paths(args.data_dir, args.task, old["record_hash"]):
            os.remove(x)
        moved = repoint_tables(args.task, old["record_hash"], rec["record_hash"], **tables) if tables else []
    except Refused as e:
        print("REFUSED: the record was not re-made:", file=sys.stderr)
        for q in e.problems:
            print(f"  - {q}", file=sys.stderr)
        return 1
    except (RuntimeError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"re-made {args.task}/{old['record_hash'][:12]} -> {rec['record_hash'][:12]} ({rec[REMADE_KEY]['proof']}; "
          f"scores {rec[REMADE_KEY]['scores']}): {os.path.relpath(path)}" + (f"; re-pointed {', '.join(os.path.relpath(x) for x in moved)}"
                                                          if moved else ""))
    return 0


def score_text(rec):
    """'112.0896 um^2, 1234 ps (112.000 GE, depth 33)': the ranked sky130 score, then the GE columns."""
    cols = ranked_columns(rec)
    ge = f"{fmt_ge(rec['score']['area_mge'])} GE, depth {rec['score']['depth']}"
    if not cols or not has_ranked_columns(cols):
        return f"no sky130 score ({ge})"
    return f"{fmt_um2(cols['area_e4um2'])} um^2, {fmt_time(cols)} ps ({ge})"


def cmd_seed_references(args):
    names = [args.task] if args.task else all_task_names(args.tasks_dir)
    only = set(getattr(args, "ref", None) or [])
    if only and not args.task:
        print("error: --ref needs --task", file=sys.stderr)
        return 2
    status = 0
    for name in names:
        task = load_task(args.tasks_dir, name)
        refs = task.get("references") or []
        stems = {os.path.splitext(os.path.basename(r["sv"]))[0] for r in refs}
        if only - stems:
            print(f"error: {name} has no reference {sorted(only - stems)} (its references: {sorted(stems)})",
                  file=sys.stderr)
            return 2
        par = par_names(args.tasks_dir, task)
        for ref in refs:
            stem = os.path.splitext(os.path.basename(ref["sv"]))[0]
            if only and stem not in only:
                continue
            sv = os.path.join(args.tasks_dir, name, ref["sv"])
            if sha256_file(sv) not in par:              # only par's design is seeded (decided 2026-11-12)
                print(f"{name}: {ref['sv']}: not seeded: {not_par_design(name, par_stem(args.tasks_dir, task))}")
                if only:
                    status = 1
                continue
            lean = os.path.join(args.tasks_dir, name, ref["lean"])
            args.task = name
            try:
                path = add_submission(args, sv=sv, lean=lean, player=REFERENCE_PLAYER,
                                      assisted_by=["Claude (Anthropic)"],
                                      notes="reference solution", date=args.date or today_utc(), reference=True)
                print(f"seeded {name}: {ref['sv']} -> {os.path.relpath(path)}")
            except Refused as e:
                print(f"{name}: {ref['sv']}: not added: " + "; ".join(e.problems))
                if not any(p.startswith("already recorded") for p in e.problems):
                    status = 1
            except (RuntimeError, OSError, ValueError) as e:
                print(f"{name}: {ref['sv']}: error: {e}", file=sys.stderr)
                return 2
    return status


def verify_context():
    """What `verify_one` compares every record with, read once per run: the current flows, the checker's files, the
    sky130 and ASAP7 identities, and the ASAP7 tables as they are read (task -> (table, error))."""
    return {"flows": current_flows(), "files": checker_file_hashes(), "identity": ppa_identity(),
            "a7_identity": asap7_identity(), "a7_tables": {}}


def verify_one(args, path, rec, ctx):
    """`verify` of one stored record (a dict) at the level `args` asks for (`args.offline`, `args.full`), against
    `ctx` (`verify_context`): the VerifyResult."""
    task = None
    try:
        task = load_task(args.tasks_dir, rec.get("task", ""))
    except (FileNotFoundError, ValueError):
        pass
    task_dir = os.path.join(args.tasks_dir, rec.get("task", ""))
    has_ppa = (isinstance(rec.get(PPA_KEY), dict) and rec[PPA_KEY].get("available") is True)
    # flow A1' maps once more: only a record that HAS mapped columns to reproduce pays for it
    has_mapped = has_ppa and isinstance(rec[PPA_KEY].get(PPA_MAPPED_KEY), dict) \
        and rec[PPA_KEY][PPA_MAPPED_KEY].get("available") is True
    # compared with the current flow of the task's kind (the record's own when the task cannot be read); the
    # rescore runs the record's own flow (`score.py --seq` for a clocked record)
    flow = ctx["flows"][task_flow(task) if task is not None else record_flow(rec)]
    seq = record_flow(rec) == SEQ_FLOW
    rescore = (None if args.offline or args.full or task is None
               else (lambda sv, td=task_dir, w=has_ppa, m=has_mapped, q=seq: run_rescore(
                   sv, td, score_py=args.score_py, ppa_py=args.ppa_py if w else None, mapped=m, seq=q)))
    # a record WITH columns is rechecked under `--ppa require` (the official mode: the columns must
    # reproduce); a record made before them is rechecked as it always was, without needing the liberty
    recheck = (None if not args.full or task is None else
               (lambda sv, lean, td=task_dir, w=has_ppa: run_check(
                   td, sv, lean, check_py=args.check_py, lean_wrap=args.lean_wrap,
                   postsynth="full", ppa=OFFICIAL_PPA_MODE if w else "off", sandbox=args.sandbox)[1]))
    # the ASAP7 view: the record's entry must be bound to it; plain `verify` and `--full` also re-weigh it
    # (ppa.py --pdk asap7; `--full`'s check.py run weighs sky130 only)
    a7 = None
    if task is not None:
        if task["name"] not in ctx["a7_tables"]:
            ctx["a7_tables"][task["name"]] = read_asap7(task["name"], args.asap7_dir)
        table, why = ctx["a7_tables"][task["name"]]
        cyc = (rec.get("score") or {}).get("cycles")
        a7 = {"table": table, "error": why, "identity": ctx["a7_identity"],
              "rescore": None if args.offline else (lambda sv, td=task_dir, q=seq, c=cyc: asap7_columns_of(
                  *run_asap7(sv, td, ppa_py=args.ppa_py, seq=q), c))}
    return verify_record(path, rec, task, flow=flow, current_files=ctx["files"], rescore=rescore,
                         recheck=recheck, ppa_identity=ctx["identity"],
                         ppa_setup=ppa_setup_now(task) if task is not None else None,
                         statement=current_statement_or_none(task), asap7_view=a7)


def verify_line(label, rec, r):
    """`verify`'s line for one record: '[ok] add/8c1f662e6f8c: alice 541.7696 um^2, ...: hashes and arithmetic ok'
    (`label`: the record's path under the data directory)."""
    who = f"{rec.get('player')} {score_text(rec)}" if not validate_record(rec) else "malformed"
    detail = "; ".join(r.fails + r.stale + r.notes)
    task_name, _, stem = label[:-len(".json")].partition(os.sep)
    return f"[{r.status}] {task_name}/{stem[:12]}: {who}: {detail or 'hashes and arithmetic ok'}"


def verify_routed(args):
    """`verify`'s check of the routed course's data, at every level (it is offline): each routed table
    (leaderboard/asap7pnr/<task>.json) of a task of the tree, or of `--task` alone, must be well-formed
    (`read_asap7pnr`: its written form, shape and arithmetic) and every picture it records must be its file
    (`asap7pnr_picture_problems`: sha256, bytes, pixel size). Returns (lines to print, tables checked, tables failed).
    Whether each design is bound is `asap7pnr`'s check; a design not routed yet is no failure of either."""
    names = [args.task] if args.task else all_task_names(args.tasks_dir)
    lines, n, bad = [], 0, 0
    for name in names:
        if not os.path.isfile(asap7pnr_path(name, args.asap7pnr_dir)):
            continue
        n += 1
        table, why = read_asap7pnr(name, args.asap7pnr_dir)
        problems = [why] if why else [x for e in table["designs"] for x in asap7pnr_picture_problems(e)]
        if problems:
            bad += 1
            lines.append(f"[FAIL] asap7pnr/{name}: " + "; ".join(problems[:5]))
        else:
            k = len(table["designs"])
            lines.append(f"[ok] asap7pnr/{name}: {k} entr{'y' if k == 1 else 'ies'} well-formed, every picture its file")
            lines += asap7pnr_late_lines(name, table)          # a warning, never a failure (2026-11-27)
    return lines, n, bad


def cmd_verify(args):
    if args.task:
        try:
            load_task(args.tasks_dir, args.task)
        except (FileNotFoundError, ValueError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
    loaded = load_records(args.data_dir, args.task)
    if not loaded:
        print("no records")
        return 0
    ctx = verify_context()
    failed = stale = 0
    for path, rec, err in loaded:
        label = os.path.relpath(path, args.data_dir)
        if not isinstance(rec, dict):
            print(f"[FAIL] {label}: not a JSON object" + (f": {err}" if err else ""))
            failed += 1
            continue
        r = verify_one(args, path, rec, ctx)
        print(verify_line(label, rec, r))
        failed += bool(r.fails)
        stale += bool(r.stale) and not r.fails
    routed, tables, tables_failed = verify_routed(args)
    for line in routed:
        print(line)
    level = "offline" if args.offline else ("full re-check" if args.full else "hashes + rescore")
    print(f"verify ({level}): {len(loaded)} records, {failed} failed, {stale} stale; "
          f"{tables} routed tables, {tables_failed} failed")
    # the writeups (decided 2026-11-13): of the default data directory's records, or of `--writeups-dir`'s
    wdir = args.writeups_dir if getattr(args, "writeups_dir", None) else (
        WRITEUPS_DIR if os.path.abspath(args.data_dir) == os.path.abspath(DEFAULT_DATA) else None)
    if wdir:
        every = {rec["record_hash"]: rec for _, rec, _ in load_records(args.data_dir)
                 if isinstance(rec, dict) and isinstance(rec.get("record_hash"), str)}
        checked = check_writeups(wdir, every, task=args.task, deny=site_denylist(), render=writeup_renderer())
        bad = 0
        for name, title, task_name, problems in checked:
            label = f"{task_name or '?'}/{name[:12]}"
            print(f"[{'FAIL' if problems else 'ok'}] writeup {label}: " + ("; ".join(problems) if problems else title))
            bad += bool(problems)
        print(f"writeups: {len(checked)} checked, {bad} failed")
        failed += bad
    return 1 if failed or tables_failed else 0


def _boards(args, names, unassisted=False):
    """The boards of `names`, ranked under the current flow and sky130 identity and each task's input drive
    (`--all-flows`: none of them checked; a record without sky130 columns is never ranked). `--pdk asap7`: the boards
    of the ASAP7 view (leaderboard/asap7/<task>.json, under the current ASAP7 identity unless `--all-flows`); `--pdk
    asap7pnr`: the routed course's (leaderboard/asap7pnr/<task>.json, under the course pins unless `--all-flows`)."""
    pdk = getattr(args, "pdk", DEFAULT_PDK)
    flows = None if args.all_flows else current_flows()
    identity = None if args.all_flows else ppa_identity()
    a7_identity = None if args.all_flows else asap7_identity()
    pins = None if args.all_flows else asap7pnr_identity()
    records = good_records(load_records(args.data_dir), warn=lambda m: print(m, file=sys.stderr))
    out = []
    for n in names:
        task = load_task(args.tasks_dir, n)
        flow = None if flows is None else flows[task_flow(task)]      # the current flow of the task's kind
        mine = [r for r in records if r["task"] == n]
        drive = None if args.all_flows else ppa_setup_now(task).get("input_drive")
        statement = None if args.all_flows else current_statement_or_none(task)
        a7 = (load_asap7(n, getattr(args, "asap7_dir", ASAP7_DIR), warn=lambda m: print(m, file=sys.stderr))
              if pdk in A7_UNIT_PDKS else None)
        pnr = (load_asap7pnr(n, getattr(args, "asap7pnr_dir", ASAP7PNR_DIR), warn=lambda m: print(m, file=sys.stderr))
               if pdk == "asap7pnr" else None)
        board = build_board(task, mine, flow=flow, unassisted=unassisted, identity=identity, input_drive=drive,
                            statement=statement, pdk=pdk, asap7=a7, asap7_identity=a7_identity, asap7pnr=pnr,
                            pnr_identity=pins)
        # par: the reference player's record of par's design, if it ranks here (whatever `unassisted` says: par is
        # the bar, not an entry)
        board["par"] = par_of(task, mine, flow=flow, identity=identity, input_drive=drive,
                              names=par_names(args.tasks_dir, task), statement=statement, pdk=pdk, asap7=a7,
                              asap7_identity=a7_identity, asap7pnr=pnr, pnr_identity=pins)
        out.append(board)
    return out


def reference_names(tasks_dir, task):
    """design sha256 -> (index, stem) of the proved references task.json lists, the first one for a design
    that two references share (a second proof of one design, `add_n_byhand`); a file that cannot be read is
    left out."""
    out = {}
    for i, ref in enumerate(task.get("references") or []):
        try:
            sha = sha256_file(os.path.join(tasks_dir, task["name"], ref["sv"]))
        except (OSError, KeyError, TypeError):
            continue
        out.setdefault(sha, (i, os.path.splitext(os.path.basename(ref["sv"]))[0]))
    return out


def par_path(tasks_dir=DEFAULT_TASKS):
    """The par table of the tree whose tasks are `tasks_dir`: leaderboard/par.json beside it."""
    return os.path.join(os.path.dirname(os.path.abspath(tasks_dir)), "leaderboard", PAR_FILE)


def load_par_table(tasks_dir=DEFAULT_TASKS):
    """leaderboard/par.json's `par` (task -> {design, algorithm}), or {} when there is no such file. Raises ValueError
    for a file that is not the table."""
    path = par_path(tasks_dir)
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        table = json.load(fh).get("par")
    if not isinstance(table, dict) or not all(isinstance(v, dict) and isinstance(v.get("design"), str)
                                              for v in table.values()):
        raise ValueError(f"{path}: `par` is not a table of task -> {{design, algorithm}}")
    return table


def par_stem(tasks_dir, task):
    """The stem of `task`'s par design (leaderboard/par.json), or None for a task without a line."""
    return (load_par_table(tasks_dir).get(task["name"]) or {}).get("design")


def par_names(tasks_dir, task):
    """design sha256 -> (index, stem) of PAR's design alone (`PAR_FILE`): the task.json reference named `par_stem`,
    at its index in the listing (a record of another proof of the same file is par's too: the key is the design's
    sha256). {} when the task has no par line, or its line names no reference the task lists (a file that cannot be
    read included): then the task has no par. What `par_of` takes as `names`."""
    stem = par_stem(tasks_dir, task)
    for i, ref in enumerate(task.get("references") or []):
        try:
            if os.path.splitext(os.path.basename(ref["sv"]))[0] == stem:
                return {sha256_file(os.path.join(tasks_dir, task["name"], ref["sv"])): (i, stem)}
        except (OSError, KeyError, TypeError):
            break
    return {}


def par_now(task_name, data_dir=DEFAULT_DATA, tasks_dir=DEFAULT_TASKS):
    """PAR of a task as its board shows it now (`par_of` over the records of `data_dir`, under the current
    flow, sky130 identity and the task's input drive), or None. What check.py's ranked headline names."""
    task = load_task(tasks_dir, task_name)
    records = good_records(load_records(data_dir, task_name))
    return par_of(task, records, flow=current_flow(SVGOLF, task_flow(task)), identity=ppa_identity(),
                  input_drive=ppa_setup_now(task).get("input_drive"), names=par_names(tasks_dir, task),
                  statement=current_statement_or_none(task))


def cmd_pareto_axes(args):
    """`pareto --axes A,B,...`: the opt-in n-D view (see "the n-dimensional Pareto view")."""
    try:
        axes = parse_axes(args.axes)
        task = load_task(args.tasks_dir, args.task)
    except Refused as e:
        print("error: " + "; ".join(e.problems), file=sys.stderr)
        return 2
    except (FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    records = [r for r in good_records(load_records(args.data_dir, args.task),
                                       warn=lambda m: print(m, file=sys.stderr))]
    view = build_axes_view(task, records, axes, flow=None if args.all_flows else current_flow(SVGOLF, task_flow(task)),
                           identity=None if args.all_flows else ppa_identity(),
                           mapped_identity=None if args.all_flows else ppa_mapped_identity(),
                           unassisted=args.unassisted,
                           input_drive=None if args.all_flows else ppa_setup_now(task).get("input_drive"),
                           statement=None if args.all_flows else current_statement_or_none(task))
    print(json.dumps(view, indent=2, sort_keys=True) if args.format == "json"
          else render_axes_text(view))
    return 0


def cmd_pareto(args):
    if getattr(args, "axes", None):
        if getattr(args, "pdk", DEFAULT_PDK) != DEFAULT_PDK:
            print("error: --axes names the records' own (sky130) columns; it does not take --pdk", file=sys.stderr)
            return 2
        return cmd_pareto_axes(args)
    try:
        (board,) = _boards(args, [args.task], args.unassisted)
    except (FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if args.format == "json":
        # exploration: each frontier row carries its board `rank` and its ranked number (`exact`, `um2ns`)
        print(json.dumps({"task": board["task"], "view": "exploration", "ranked_by": board["ranked_by"],
                          "frontier": board["frontier"]}, indent=2, sort_keys=True))
    else:
        print(render_pareto_text(board))
    return 0


def cmd_board(args):
    try:
        (board,) = _boards(args, [args.task], args.unassisted)
    except (FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(board, indent=2, sort_keys=True) if args.format == "json"
          else render_markdown(board, 2))
    return 0


def cmd_export(args):
    try:
        boards = _boards(args, all_task_names(args.tasks_dir))
    except (FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(render_export(boards, getattr(args, "pdk", DEFAULT_PDK)))
    print(f"wrote {args.out}: {len(boards)} tasks, "
          f"{sum(len(b['ranking']) for b in boards)} ranked records")
    return 0


def cmd_asap7(args):
    """`asap7`: the ASAP7 view's columns (see "the ASAP7 view"). Exit 0 all good, 1 a check or a measurement failed,
    2 usage or infrastructure."""
    names = [args.task] if args.task else all_task_names(args.tasks_dir)
    try:
        with open(EXPECTED_JSON, encoding="utf-8") as fh:
            expected = json.load(fh)
        tasks = {n: load_task(args.tasks_dir, n) for n in names}
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    identity = asap7_identity()
    if identity is None:
        print(f"error: {os.path.relpath(PPA_PINS_ASAP7, SVGOLF)} cannot be read", file=sys.stderr)
        return 2
    records = good_records(load_records(args.data_dir), warn=lambda m: print(m, file=sys.stderr))
    status = 0
    for name in names:
        task = tasks[name]
        designs = asap7_designs(task, records, expected, tasks_dir=args.tasks_dir, data_dir=args.data_dir)
        if not designs:
            continue
        seq = task_flow(task) == SEQ_FLOW
        task_dir = os.path.join(args.tasks_dir, name)
        flow = current_flow(SVGOLF, task_flow(task))

        def weigh(sv, cycles, td=task_dir, q=seq):
            return asap7_columns_of(*run_asap7(sv, td, ppa_py=args.ppa_py, seq=q), cycles)
        path = asap7_path(name, args.asap7_dir)
        if args.write:
            bad, entries, script = [], [], None
            for sha in sorted(designs):
                d = designs[sha]
                if d["conflicts"]:
                    bad += [f"{', '.join(d['of'])}: {c}" for c in d["conflicts"]]
                    continue
                try:
                    entry, s, problems = weigh_asap7(sha, d, task, task_dir, identity, ppa_py=args.ppa_py)
                except (RuntimeError, OSError, KeyError, subprocess.TimeoutExpired) as e:
                    print(f"error: {name}: {', '.join(d['of'])}: {e}", file=sys.stderr)
                    return 2
                bad += problems
                script = script or s
                entries.append(entry)
            if bad:
                print(f"[FAIL] {name}: not written: " + "; ".join(bad))
                status = 1
                continue
            write_asap7_table(path, asap7_table_data(task, flow, identity, script, entries))
            print(f"[ok] {name}: wrote {os.path.relpath(path)} ({len(entries)} designs)")
            continue
        table, why = read_asap7(name, args.asap7_dir)
        if why or table is None:
            print(f"[FAIL] {name}: {why or f'no {os.path.relpath(path, SVGOLF)}: `asap7 --write` measures it'}")
            status = 1
            continue
        rescore = (lambda e, d, w=weigh: w(d["src"], d["want"].get("cycles"))) if args.rescore else None
        fails, notes = asap7_check(task, table, designs, identity=identity, flow=flow, rescore=rescore)
        tag = "FAIL" if fails else ("stale" if notes and any("not comparable" in n for n in notes) else "ok")
        what = ("re-weighed, every maintenance column reproduced" if args.rescore and not fails else
                "bound to every design; cells-only values are maintenance data, not a public result")
        print(f"[{tag}] {name}: {len(table['designs'])} designs: " + ("; ".join(fails + notes) or what))
        status = status or (1 if fails else 0)
    return status


PNR_IMPORT_COMMENT = ("GENERATED by `leaderboard.py asap7pnr --import DIR --write`; do not edit (import or run again "
                      "instead). The routed course (decided 2026-11-11/12): each design's ASAP7 netlist placed and "
                      "routed by OpenROAD-flow-scripts from the pinned image (score/pnr/pins.json), one run per design "
                      "at its request's seed, measured and collected on a course host. This file keeps the results of "
                      "the design files the task's pages show now (`of` and `record` as the ASAP7 view names them), "
                      "each with its layout picture under site/layouts/<task>/. Areas in 1e-5 um^2, times in ps. "
                      "Derived data, outside every record hash; `leaderboard.py asap7pnr` checks it. See "
                      "leaderboard/README.md, \"The routed course\".")


def asap7pnr_import(src_dir, task, designs, *, layouts_root=SVGOLF):
    """The routed table of `task` from a course host's collected site data (DIR/sitedata/<task>.json, schema 3, its
    pictures under DIR/images/), as the tree keeps it: only the entries of design files the task's pages show now
    (`designs`, `asap7_designs`; the others are returned as dropped), `of` and `record` as the ASAP7 view names them now,
    each picture moved to site/layouts/<task>/<sv16>.webp (and .thumb.webp). Returns (data, pictures {tree path: bytes},
    dropped entries, problems); nothing is written. A picture whose bytes are not the ones its entry records is a
    problem, as is anything `asap7pnr_file_problems` finds in the result."""
    path = os.path.join(src_dir, "sitedata", f"{task}.json")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    src = json.loads(text)
    problems = [] if text == json.dumps(src, indent=1, sort_keys=True) + "\n" else [
        f"{path}: not in its written form"]
    keep, dropped, pictures = [], [], {}
    for e in src.get("designs") or []:
        d = designs.get(e.get("sv_sha256"))
        if d is None:
            dropped.append(e)
            continue
        e = copy.deepcopy(e)
        recs = [x[len("record:"):] for x in d["of"] if x.startswith("record:")]
        e["of"], e["record"] = list(d["of"]), recs[0] if recs else None
        L = e.get("layout")
        if isinstance(L, dict):
            sv16 = e["sv_sha256"][:16]
            for key, name in (("image", f"{sv16}.webp"), ("thumb", f"{sv16}.thumb.webp")):
                with open(os.path.join(src_dir, *str(L[key]).split("/")), "rb") as fh:
                    data = fh.read()
                if sha256_bytes(data) != L[f"{key}_sha256"] or len(data) != L[f"{key}_bytes"]:
                    problems.append(f"{L[key]}: not the picture its entry records")
                L[key] = f"{PNR_LAYOUTS}/{task}/{name}"
                pictures[L[key]] = data
        keep.append(e)
    out = dict(src, designs=keep, _comment=PNR_IMPORT_COMMENT)
    problems += asap7pnr_file_problems(out, task)
    for e in keep:
        L = e.get("layout")
        if isinstance(L, dict):
            for key in ("image", "thumb"):
                if list(webp_size(pictures[L[key]]) or ()) != L[f"{key}_px"]:
                    problems.append(f"{L[key]}: its pixel size is not the recorded one")
    return out, pictures, dropped, problems


def cmd_asap7pnr_request(args):
    """`asap7pnr --request --task T --design FILE [--seed N] [--write]`: the request of a design file not routed yet
    (`asap7pnr_request`), printed, and with --write stored as a pending entry of leaderboard/asap7pnr/<task>.json (every
    other entry byte for byte as it was). Exit 0: the request (new, or the one stored); 1: refused; 2: usage or
    infrastructure."""
    if args.seed is not None and not 1 <= args.seed <= PNR_SEED_MAX:
        print("error: --seed is an integer in 1..2^31-1", file=sys.stderr)
        return 2
    try:
        with open(EXPECTED_JSON, encoding="utf-8") as fh:
            expected = json.load(fh)
        task = load_task(args.tasks_dir, args.task)
        sv = sha256_file(args.design)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    records = good_records(load_records(args.data_dir), warn=lambda m: print(m, file=sys.stderr))
    designs = asap7_designs(task, records, expected, tasks_dir=args.tasks_dir, data_dir=args.data_dir)
    tag = f"{args.task}/{sv[:12]}"
    a7, why = read_asap7(args.task, args.asap7_dir)
    table, why2 = (None, None) if why else read_asap7pnr(args.task, args.asap7pnr_dir)
    if why or why2:
        print(f"[FAIL] {tag}: {why or why2}")
        return 1
    new, request, what, refusal = asap7pnr_request(table, a7, designs, sv, args.seed)
    if refusal:
        print(f"[refused] {tag}: {refusal}")
        return 1
    print(f"[ok] {tag}: {what}: seed {request['seed']} ({request['source']})")
    print(json.dumps(request, sort_keys=True))
    if new is None:
        return 0
    if not args.write:
        print("       not written: --write stores it" + ("; a seed is drawn again then" if request["source"] == "drawn"
                                                         else ""))
        return 0
    out = asap7pnr_path(args.task, args.asap7pnr_dir)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(new, indent=1, sort_keys=True) + "\n")
    q = asap7pnr_queued(new, sv)
    print(f"       wrote {os.path.relpath(out)}: its pending entry, queued since {q} (the run is made on the course host, "
          "at this seed, in the same round: CONTRIBUTING.md, section 11)")
    return 0


def asap7pnr_late_lines(name, table, today=None):
    """The WARNING lines `asap7pnr` and `verify` print for a task's designs queued more than PNR_QUEUE_WARN_DAYS days
    (`asap7pnr_late`); a warning, not a failure: the round that adds a design routes it (CONTRIBUTING.md, section 11)."""
    return [f"[WARNING] asap7pnr/{name}: {sv[:12]} queued for place and route since {q} ({n} days): the round that "
            "adds a design routes it (CONTRIBUTING.md, section 11; score/pnr/campaign/)"
            for sv, q, n in asap7pnr_late(table, today)]


def cmd_asap7pnr_share(args):
    """`asap7pnr --share --task T --design FILE [--write]`: a pending entry stored before the rule of one run per
    netlist (decided 2026-11-27) marked as sharing the run of its netlist's first request (`asap7pnr_share`); printed,
    written with --write (every other entry byte for byte as it was). The table is read as stored, since a table with
    two requests of one netlist is what this mends. Exit 0: shared (or shared already); 1: refused; 2: usage or
    infrastructure."""
    path = asap7pnr_path(args.task, args.asap7pnr_dir)
    try:
        load_task(args.tasks_dir, args.task)
        sv = sha256_file(args.design)
        with open(path, encoding="utf-8") as fh:
            table = json.load(fh)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    tag = f"{args.task}/{sv[:12]}"
    new, what, refusal = asap7pnr_share(table, sv)
    if refusal:
        print(f"[refused] {tag}: {refusal}")
        return 1
    print(f"[ok] {tag}: {what}")
    if new is None:
        return 0
    if not args.write:
        print("       not written: --write stores it")
        return 0
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(new, indent=1, sort_keys=True) + "\n")
    print(f"       wrote {os.path.relpath(path)}")
    return 0


def cmd_asap7pnr_rebind(args, names):
    """`asap7pnr --rebind [--task T] [--write]`: every routed table bound again to the current ASAP7 view
    (`asap7pnr_rebind`); prints what was named anew and what stays unbound; writes with --write. Exit 0, 2 on a table
    that cannot be read."""
    for name in names:
        path = asap7pnr_path(name, args.asap7pnr_dir)
        if not os.path.isfile(path):
            continue
        a7, why = read_asap7(name, args.asap7_dir)
        if why:
            print(f"error: {name}: {why}", file=sys.stderr)
            return 2
        try:
            with open(path, encoding="utf-8") as fh:
                table = json.load(fh)
        except (OSError, ValueError) as e:
            print(f"error: {path}: {e}", file=sys.stderr)
            return 2
        new, rebound, pending = asap7pnr_rebind(table, a7)
        print(f"[{'write' if args.write else 'dry-run'}] {name}: {len(rebound)} entries bound again to the ASAP7 view's "
              f"scored netlists, {len(pending)} pending again (their ASAP7 netlist changed: route them again, at "
              "their stored seed)" + "".join(f"\n       pending: {x[:12]}" for x in pending))
        bad = asap7pnr_file_problems(new, name)
        if bad:
            print(f"error: {name}: the table bound again would not be well-formed: " + "; ".join(bad[:3]),
                  file=sys.stderr)
            return 2
        if args.write and new != table:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(new, indent=1, sort_keys=True) + "\n")
    return 0


def cmd_asap7pnr(args):
    """`asap7pnr`: the routed course's results (see "the routed course"). Without --import: check every task's file
    offline (shape and arithmetic, the binding of every design the course shows, the pictures) and list what is not
    routed yet. --import DIR [--write]: take a course host's collected site data into the tree. --request: a design's
    request (`cmd_asap7pnr_request`). Exit 0 all good, 1 a check failed, 2 usage or infrastructure."""
    names = [args.task] if args.task else all_task_names(args.tasks_dir)
    if args.request and getattr(args, "share", False):
        print("error: --request and --share are two commands", file=sys.stderr)
        return 2
    if args.request:
        if args.import_dir or not args.task or not args.design:
            print("error: --request takes --task T and --design FILE (and not --import)", file=sys.stderr)
            return 2
        return cmd_asap7pnr_request(args)
    if getattr(args, "share", False):
        if args.import_dir or not args.task or not args.design or args.seed is not None:
            print("error: --share takes --task T and --design FILE (and not --import or --seed)", file=sys.stderr)
            return 2
        return cmd_asap7pnr_share(args)
    if args.design or args.seed is not None:
        print("error: --design and --seed go with --request (--design also with --share)", file=sys.stderr)
        return 2
    if getattr(args, "rebind", False):
        if args.import_dir:
            print("error: --rebind takes no --import", file=sys.stderr)
            return 2
        return cmd_asap7pnr_rebind(args, names)
    if args.write and not args.import_dir:
        print("error: --write writes what --import DIR reads (or, with --request, the request; with --rebind, the "
              "tables bound again)", file=sys.stderr)
        return 2
    try:
        with open(EXPECTED_JSON, encoding="utf-8") as fh:
            expected = json.load(fh)
        tasks = {n: load_task(args.tasks_dir, n) for n in names}
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    pins = asap7pnr_identity()
    if pins is None:
        print(f"error: {os.path.relpath(PNR_PINS, SVGOLF)} cannot be read", file=sys.stderr)
        return 2
    records = good_records(load_records(args.data_dir), warn=lambda m: print(m, file=sys.stderr))
    status, totals = 0, {}
    for name in names:
        task = tasks[name]
        designs = asap7_designs(task, records, expected, tasks_dir=args.tasks_dir, data_dir=args.data_dir)
        if not designs:
            continue
        a7, why = read_asap7(name, args.asap7_dir)
        if why:
            print(f"[FAIL] {name}: {why}")
            status = 1
            continue
        if args.import_dir:
            if not os.path.isfile(os.path.join(args.import_dir, "sitedata", f"{name}.json")):
                print(f"[skip] {name}: no {name}.json in {args.import_dir}/sitedata")
                continue
            data, pictures, dropped, bad = asap7pnr_import(args.import_dir, name, designs)
            bound = [e for e in data["designs"]
                     if asap7pnr_status(data, a7, e["sv_sha256"], task=task, pins=pins)[0] == "bound"]
            if bad:
                print(f"[FAIL] {name}: not imported: " + "; ".join(bad[:8]))
                status = 1
                continue
            print(f"[ok] {name}: {len(data['designs'])} entries ({len(bound)} bound), {len(pictures)} picture files; "
                  f"{len(dropped)} entries of design files the task no longer shows left out"
                  + "".join(f"\n       left out: {', '.join(e['of'])} ({e['sv_sha256'][:12]})" for e in dropped))
            if args.write:
                out = asap7pnr_path(name, args.asap7pnr_dir)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with open(out, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps(data, indent=1, sort_keys=True) + "\n")
                pdir = os.path.join(SVGOLF, PNR_LAYOUTS, name)
                os.makedirs(pdir, exist_ok=True)
                for rel, blob in sorted(pictures.items()):
                    with open(os.path.join(SVGOLF, *rel.split("/")), "wb") as fh:
                        fh.write(blob)
                for f in sorted(os.listdir(pdir)):          # a picture no entry names any more
                    if f"{PNR_LAYOUTS}/{name}/{f}" not in pictures:
                        os.remove(os.path.join(pdir, f))
                print(f"       wrote {os.path.relpath(out)} and {len(pictures)} files under {PNR_LAYOUTS}/{name}/")
            continue
        table, why = read_asap7pnr(name, args.asap7pnr_dir)
        if why:
            print(f"[FAIL] {name}: {why}")
            status = 1
            continue
        fails, notes, by = asap7pnr_check(task, a7, table, designs, pins=pins)
        for k, v in by.items():
            totals[k] = totals.get(k, 0) + len(v)
        tag = "FAIL" if fails else "ok"
        counts = ", ".join(f"{len(by[k])} {k}" for k in ("bound", "pending", "failed", "stale", "unbound") if by.get(k))
        print(f"[{tag}] {name}: {len(designs)} designs: {counts}" + "".join(f"\n       {x}" for x in fails + notes))
        for line in asap7pnr_late_lines(name, table):
            print(line)
        status = status or (1 if fails else 0)
    if totals:
        print("total: " + ", ".join(f"{totals[k]} {k}" for k in ("bound", "pending", "failed", "stale", "unbound")
                                     if totals.get(k)))
    return status


# ---------------------------------------------------------------------------
# handing a record in: `submit` (decided 2026-11-11)
# ---------------------------------------------------------------------------
# A record reaches the public board by a pull request that adds its three files (README.md, "Leaderboard"). `submit`
# opens it with the player's own git and GitHub command-line tool (`gh`, and its login): it checks the record at the
# offline level first, makes a commit of the three files on the public repository's main branch WITHOUT touching the
# player's working tree, index or branches (a temporary index; only git objects are written), pushes it to a branch of
# the player's fork and opens the pull request, whose text names the task, the handle, `assisted_by` and the record's
# board line. `--dry-run` prints the commands and the text and changes nothing; without `gh` it prints the steps to do
# by hand. The check every such pull request gets is leaderboard/pr_check.py.

SUBMIT_BRANCH = "main"            # the public repository's branch a record's pull request goes to
SITE_CONFIG = os.path.join(SVGOLF, "site", "config.json")      # its `repo_url`: the public repository, or null
# an owner is a letter or digit and up to 38 more of them or `-`; a repository is no `.` or `..`
GITHUB_REPO_RE = re.compile(r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/(?!\.\.?(?:\.git)?/?$)"
                            r"([A-Za-z0-9_.-]+?)(?:\.git)?/?")
RECORD_PREFIX_RE = re.compile(r"[0-9a-f]{12,64}")
# The parts of a record's pull request, in order: `submit_text` writes them, and .github/pull_request_template.md has
# the same headings (a test compares them)
PR_HEADINGS = ("Record", "Board line", "Checks")
PR_CHECK_NOTE = ("The check on this pull request runs `leaderboard.py verify --offline` on every record, the rules for "
                 "a record (CONTRIBUTING.md) and the full check (`verify --full`) on the records it adds, measures "
                 "their ASAP7 columns with the five pinned liberty files, and writes "
                 "what to fix, what it compared and their board lines to its summary. The maintainers then make the "
                 "record again on the rating machine, under its handle and with its files and writeup, publish it, "
                 "and merge or close the pull request with a link to it.")
PR_TEXT_END = "SVGOLF_PR_TEXT"    # the here-document delimiter of the printed steps


def pinned_flows(path=EXPECTED_JSON):
    """The rating build's flows as tests/expected.json pins them, {flow name: {yosys, canon_script_sha256,
    script_sha256, ge_table_sha256}}: what the site ranks the records under (site/build.py `collect`), whatever Yosys
    this machine has. Raises OSError or ValueError (KeyError) if the file cannot be read."""
    with open(path, encoding="utf-8") as fh:
        expected = json.load(fh)
    out = {}
    for name, key in ((COMB_FLOW, "flow"), (SEQ_FLOW, "flow_seq")):
        pin = expected.get(key)
        if isinstance(pin, dict):
            out[name] = {"yosys": pin["yosys_version"], "canon_script_sha256": pin["canon_script_sha256"],
                         "script_sha256": pin["script_sha256"], "ge_table_sha256": pin["ge_table_sha256"]}
    return out


def board_now(task, data_dir, tasks_dir=DEFAULT_TASKS, flows=None, pdk=DEFAULT_PDK, asap7_dir=ASAP7_DIR):
    """`task`'s board and par as the site shows them (site/build.py `collect_task`): the players' intact records of
    `data_dir` (the reference player's are par, not entries), ranked under the rating build's pinned flow of the
    task's kind (`pinned_flows`, or `flows`), the current sky130 identity and the task's input drive and statement now;
    with `pdk` "asap7", the ASAP7 view's board on the task's table in `asap7_dir` and the current ASAP7 identity.
    Returns (board, par). Raises ValueError when no flow of the task's kind is pinned."""
    flows = pinned_flows() if flows is None else flows
    flow = flows.get(task_flow(task))
    if flow is None:
        raise ValueError(f"tests/expected.json pins no {task_flow(task)} flow (task {task['name']})")
    records = good_records(load_records(data_dir, task["name"]))
    kw = dict(flow=flow, identity=ppa_identity(), input_drive=ppa_setup_now(task).get("input_drive"),
              statement=current_statement_or_none(task))
    if pdk == "asap7":
        kw.update(pdk="asap7", asap7=load_asap7(task["name"], asap7_dir), asap7_identity=asap7_identity())
    board = build_board(task, [r for r in records if r["player"] != REFERENCE_PLAYER], **kw)
    return board, par_of(task, records, names=par_names(tasks_dir, task), **kw)


def board_line(board, par, record_hash):
    """One record's place on its task's board (`board_now`'s board and par), as one line of Markdown: its area x time
    and its rank among the players' records, whether it is under par, and par; or why it is not ranked. Pure."""
    head = f"`{board['task']}` record `{record_hash[:12]}`"
    row = next((r for r in board["ranking"] if r["record_hash"] == record_hash), None)
    if row is not None:
        line = (f"{head} by `{row['player']}`: {fmt_area(row)} um^2 x {fmt_time(row)} ps = {fmt_adp(row)} "
                f"{combined.UNIT_ASCII}, rank {row['rank']} of {len(board['ranking'])}")
        if par is None:
            return line + "; par: none recorded"
        return line + ("; under par" if row["exact"] < par["exact"] else "; not under par") + "; par " + fmt_par(par)
    row = next((r for r in board["unranked"] if r["record_hash"] == record_hash), None)
    if row is not None:
        return f"{head} by `{row['player']}`: not ranked: {row['reason']}"
    return (f"{head}: not on the board (no intact player's record of that hash for this task; the proved "
            "references' records are par, not entries)")


def find_record(data_dir, task_name, prefix):
    """(path, record) of the one record of `task_name` in `data_dir` whose hash starts with `prefix` (12 to 64 hex
    characters: `add` prints 12). Raises Refused when there is none, or several, or the file is not a JSON object."""
    if not RECORD_PREFIX_RE.fullmatch(prefix or ""):
        raise Refused([f"--record {prefix!r}: the record's hash, or its first 12 characters or more, as `add` prints "
                       "it"])
    hits = [(p, r, e) for p, r, e in load_records(data_dir, task_name) if os.path.basename(p).startswith(prefix)]
    where = os.path.join(os.path.relpath(data_dir), task_name)
    if not hits:
        raise Refused([f"no record {prefix} of task {task_name} in {where}"])
    if len(hits) > 1:
        raise Refused([f"{prefix} names {len(hits)} records of task {task_name}: give more of the hash"])
    path, rec, err = hits[0]
    if not isinstance(rec, dict):
        raise Refused([f"{os.path.relpath(path)} is not a JSON object" + (f": {err}" if err else "")])
    return path, rec


def submit_text(rec, line, verified, writeup=False, routed_line=None):
    """The title and the text (Markdown) of `rec`'s pull request: the task, the handle, `assisted_by` and the files
    (Record), `line` (`board_line`) and `routed_line` (the routed ASAP7 result, when available), and `verified`
    (`verify_line` of the offline check `submit` ran) with what the pull request's own check does (Checks). The
    headings are PR_HEADINGS. Pure."""
    row = row_of(rec)
    score = (f"{fmt_area(row)} um^2 x {fmt_time(row)} ps = {fmt_adp(row)} {combined.UNIT_ASCII}"
             if row["exact"] is not None else "no sky130 score")
    title = f"record {rec['task']} {rec['player']} {rec['record_hash'][:12]}: {score}"
    files = f"leaderboard/data/{rec['task']}/{rec['record_hash']}"
    assisted = "; ".join(md_escape(a) for a in rec["assisted_by"]) if rec["assisted_by"] else "none (unassisted)"
    body = [f"## {PR_HEADINGS[0]}", "", f"- task: `{rec['task']}`", f"- handle: `{rec['player']}`",
            f"- assisted by: {assisted}", f"- files: `{files}.json`, `.sv` and `.lean`, as `leaderboard.py add` wrote "
            "them" + (f", and its writeup `leaderboard/writeups/{rec['record_hash']}.html`" if writeup else
                      "; no writeup (a record goes in with its writeup: leaderboard/writeups/TEMPLATE.html)"), "",
            f"## {PR_HEADINGS[1]}", "", line, "", *([routed_line, ""] if routed_line else []),
            f"## {PR_HEADINGS[2]}", "", "`leaderboard.py verify --offline` of this record before it was sent:", "",
            "```text", verified, "```", "", PR_CHECK_NOTE, ""]
    return title, "\n".join(body)


def submit_steps(rec, root, files, owner, repo, title):
    """The steps of `submit` for `rec`, in order, each {"var", "argv", "index", "gh"}: `argv` (with `$NAME` for the
    output of an earlier step), `var` the name its output is kept under (or None), `index` whether it runs with
    GIT_INDEX_FILE=$TMP/index (a temporary index, so the player's own index, working tree and branches are never
    touched), `gh` whether it needs the GitHub command-line tool. Two steps are not commands: TMP (a new temporary
    directory) and BODY (the pull request's text written to $TMP/body.md). `root`: the svgolf directory as `git -C`
    names it; `files`: the record's .json, .sv and .lean as paths from `root`; `owner`/`repo`: the public repository on
    GitHub. Pure."""
    task, h = rec["task"], rec["record_hash"]
    branch = f"record-{task}-{h[:12]}"
    git = ["git", "-C", root]
    names = [f"leaderboard/data/{task}/{h}{ext}" for ext in (".json", ".sv", ".lean")]
    blobs = ("JSON", "SV", "LEAN")
    if len(files) == 4:                   # and the record's writeup (decided 2026-11-13), when there is one
        names, blobs = names + [f"leaderboard/writeups/{h}.html"], blobs + ("WRITEUP",)
    step = lambda var, argv, index=False, gh=False: {"var": var, "argv": argv, "index": index, "gh": gh}  # noqa: E731
    out = [step("TMP", ["mktemp", "-d"]), step("BODY", []),
           step(None, git + ["fetch", "--no-tags", f"https://github.com/{owner}/{repo}.git", SUBMIT_BRANCH]),
           step("BASE", git + ["rev-parse", "FETCH_HEAD"])]
    out += [step(b, git + ["hash-object", "-w", "--", f]) for b, f in zip(blobs, files)]
    out += [step(None, git + ["read-tree", "$BASE"], index=True),
            step(None, git + ["update-index", "--add"]
                 + [x for b, n in zip(blobs, names) for x in ("--cacheinfo", f"100644,${b},{n}")], index=True),
            step("TREE", git + ["write-tree"], index=True),
            step("COMMIT", git + ["commit-tree", "$TREE", "-p", "$BASE", "-m", title]),
            step(None, ["gh", "repo", "fork", f"{owner}/{repo}", "--clone=false", "--remote=false"], gh=True),
            step("LOGIN", ["gh", "api", "user", "--jq", ".login"], gh=True),
            step(None, git + ["push", f"https://github.com/$LOGIN/{repo}.git", f"$COMMIT:refs/heads/{branch}"]),
            step(None, ["gh", "pr", "create", "--repo", f"{owner}/{repo}", "--base", SUBMIT_BRANCH, "--head",
                        f"$LOGIN:{branch}", "--title", title, "--body-file", "$TMP/body.md"], gh=True)]
    return out


# a word that may stand in double quotes: `$` only as an earlier step's output ($NAME), and none of `"`, `\`, `` ` ``, `!`
SHELL_DQ_SAFE = re.compile(r'(?:[^"\\`$!]|\$[A-Z]+)*')


def _shell_word(w):
    """One word of a printed command: double-quoted when it names an earlier step's output ($NAME) and holds nothing
    else the shell would read inside double quotes, else quoted as the shell needs (`shlex.quote`: nothing in it
    expands)."""
    return f'"{w}"' if "$" in w and SHELL_DQ_SAFE.fullmatch(w) else shlex.quote(w)


def submit_script(steps, body, manual=False, owner="", repo=""):
    """The steps as a shell script (what `--dry-run` prints). `manual`: without the GitHub command-line tool, its
    three steps become what to do on github.com, and LOGIN is typed by hand. Pure."""
    out = []
    for st in steps:
        if st["var"] == "TMP":
            out.append("TMP=$(mktemp -d)")
        elif st["var"] == "BODY":
            out += [f"cat > \"$TMP/body.md\" <<'{PR_TEXT_END}'", body.rstrip("\n"), PR_TEXT_END]
        elif manual and st["gh"]:
            if st["var"] == "LOGIN":
                out += [f"# fork https://github.com/{owner}/{repo} on github.com (once), then:",
                        "LOGIN=YOUR_GITHUB_LOGIN"]
            elif "create" in st["argv"]:
                branch = st["argv"][st["argv"].index("--head") + 1].split(":", 1)[1]
                out += [f"# open https://github.com/{owner}/{repo}/compare/{SUBMIT_BRANCH}...$LOGIN:{branch}?expand=1,",
                        "# give it the title of the commit and the text of $TMP/body.md (above), and create it"]
        else:
            cmd = ('GIT_INDEX_FILE="$TMP/index" ' if st["index"] else "") + " ".join(_shell_word(w) for w in st["argv"])
            out.append(f"{st['var']}=$({cmd})" if st["var"] else cmd)
    return "\n".join(out) + "\n"


def run_submit_steps(steps, body):
    """Run `submit_steps`' steps; returns the last command's output (`gh pr create` prints the pull request's
    address). Raises RuntimeError naming the step that failed; the temporary directory is removed either way."""
    names = {}

    def fill(w):
        return re.sub(r"\$([A-Z]+)", lambda m: names.get(m.group(1), m.group(0)), w)
    try:
        out = ""
        for st in steps:
            if st["var"] == "TMP":
                names["TMP"] = tempfile.mkdtemp(prefix="svgolf-submit-")
                continue
            if st["var"] == "BODY":
                with open(os.path.join(names["TMP"], "body.md"), "w", encoding="utf-8") as fh:
                    fh.write(body)
                continue
            argv = [fill(w) for w in st["argv"]]
            env = dict(os.environ)
            if st["index"]:
                env["GIT_INDEX_FILE"] = os.path.join(names["TMP"], "index")
            proc = subprocess.run(argv, capture_output=True, text=True, env=env)
            if proc.returncode != 0:
                hint = (" (git pushes with its own login for github.com: `gh auth setup-git` makes it gh's)"
                        if "push" in argv else "")
                raise RuntimeError(f"`{shlex.join(argv)}` failed (exit {proc.returncode}){hint}: "
                                   + " ".join((proc.stderr or proc.stdout).split())[-600:])
            out = proc.stdout.strip()
            if st["var"]:
                names[st["var"]] = out
        return out
    finally:
        if "TMP" in names:
            shutil.rmtree(names["TMP"], ignore_errors=True)


def site_repo_url(path=SITE_CONFIG):
    """site/config.json's `repo_url`: the public repository, or None (null, or the file cannot be read)."""
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh).get("repo_url")
    except (OSError, ValueError, AttributeError):
        return None


def cmd_submit(args):
    """`submit`: hand a record in (above). Exit 0 the pull request is open, or the steps were printed (`--dry-run`,
    or no `gh`); 1 the record is refused; 2 usage or a step that failed."""
    try:
        task = load_task(args.tasks_dir, args.task)
    except (FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    url = args.repo or site_repo_url()
    m = GITHUB_REPO_RE.fullmatch(url or "")
    if not m:
        print("error: " + (f"--repo {url!r} is not a GitHub repository (https://github.com/OWNER/REPO)" if url else
                           "no public repository is named here (site/config.json `repo_url` is null): pass --repo "
                           "https://github.com/OWNER/REPO"), file=sys.stderr)
        return 2
    owner, repo = m.group(1), m.group(2)
    try:
        if not is_official_data_dir(args.data_dir):
            raise Refused(["submit hands in a record of the board's own data directory, leaderboard/data, where `add` "
                           "writes without --data-dir; a record made with --data-dir is a private trial"])
        path, rec = find_record(args.data_dir, args.task, args.record)
        if rec.get("player") == REFERENCE_PLAYER:
            raise Refused([RESERVED_HANDLE])
        vargs = argparse.Namespace(**vars(args))
        vargs.offline, vargs.full = True, False
        r = verify_one(vargs, path, rec, verify_context())
        verified = verify_line(os.path.relpath(path, args.data_dir), rec, r)
        print(verified)
        problems = list(r.fails) + [f"stale: {s}: the board would not rank it; make it again with `add`"
                                    for s in r.stale]
        if not r.fails and record_mode(rec["postsynth"]) == "light":
            problems.append("a LIGHT record (its post-synthesis check ran light) never ranks: it is for local use; "
                            "`add` without --postsynth light makes one the board ranks")
        a7_entry = None
        if not r.fails and not problems:
            # its ASAP7 columns (decided 2026-11-25: every record is measured on both libraries): bound in the task's
            # table by `add`; where they are not (`add --no-asap7`, a fetch that failed, a table measured since), they
            # are measured and bound now, and a record whose ASAP7 columns cannot be measured is not handed in
            table = load_asap7(task["name"], args.asap7_dir)
            a7_flow = current_flow(SVGOLF, task_flow(task))
            if table is not None and asap7_mismatch(rec, task, table, identity=asap7_identity(), flow=a7_flow) is None:
                a7_entry = asap7_entry(table, rec["files"]["sv"]["sha256"])
            else:
                a7_entry, written, why = bind_asap7(task, rec, data_dir=args.data_dir, tasks_dir=args.tasks_dir,
                                                    asap7_dir=args.asap7_dir, ppa_py=args.ppa_py)
                if why:
                    problems.append(f"its internal ASAP7 maintenance data could not be refreshed ({why}); run "
                                    f"`leaderboard.py asap7 --write --task {task['name']}`, or submit again")
                else:
                    print("ASAP7: not placed and routed yet (maintenance data refreshed and bound internally); "
                          f"stored in {os.path.relpath(asap7_path(task['name'], args.asap7_dir))}")
        if not r.fails:
            # the rules for a record (decided 2026-11-25): its writeup, no score number typed where the tool cannot
            # verify it, the credit, the licence notice, a header of its own, short notes (`record_rule_problems`)
            _, spath, lpath = record_paths(args.data_dir, rec["task"], rec["record_hash"])
            with open(spath, encoding="utf-8", errors="replace") as fh:
                sv_text = fh.read()
            with open(lpath, encoding="utf-8", errors="replace") as fh:
                lean_text = fh.read()
            cands = rule_candidates(task, args.tasks_dir, [args.data_dir], exclude={rec["record_hash"]},
                                    before=rec["submitted_at"])
            meas = tree_measurements([args.data_dir])
            if a7_entry is not None:
                _measure_walk(a7_entry, meas)           # its own ASAP7 numbers, which its writeup may give
            problems += record_rule_problems(rec, sv_text, lean_text, cands, writeups_dir=WRITEUPS_DIR,
                                             measurements=meas)
        if problems:
            raise Refused(problems)
    except Refused as e:
        print("REFUSED: the record was not submitted:", file=sys.stderr)
        for p in e.problems:
            print(f"  - {p}", file=sys.stderr)
        return 1
    try:
        board, par = board_now(task, args.data_dir, args.tasks_dir)
    except (OSError, ValueError) as e:
        print(f"error: the board cannot be built: {e}", file=sys.stderr)
        return 2
    line = board_line(board, par, rec["record_hash"])
    routed_line = "ASAP7: not placed and routed yet"
    try:
        task_obj = load_task(args.tasks_dir, rec["task"])
        a7_table = load_asap7(rec["task"], args.asap7_dir)
        pnr_table, _pnr_why = read_asap7pnr(rec["task"], ASAP7PNR_DIR)
        status, _why, routed = asap7pnr_status(
            pnr_table, a7_table, rec["files"]["sv"]["sha256"], task=task_obj, pins=asap7pnr_identity())
        if status == "bound" and routed is not None:
            vo = routed["scores"]["v_owner"]
            run = next(r for r in routed["runs"] if r.get("role") == "scoring")
            routed_line = (f"ASAP7 routed: {vo['area_e5um2'] / 1e5:.4f} um^2 x {run['delay_ps']} ps"
                           + (f" x {routed['cycles']} cycles" if routed.get("cycles") is not None else ""))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    # the record's writeup goes with it (decided 2026-11-13; required since 2026-11-25, above), checked as `verify`
    # checks it
    wpath = os.path.join(WRITEUPS_DIR, f"{rec['record_hash']}.html")
    if os.path.isfile(wpath):
        with open(wpath, "rb") as fh:
            wproblems = writeup_problems(os.path.basename(wpath), fh.read(WRITEUP_SIZE_MAX + 1), {rec["record_hash"]},
                                         site_denylist(), writeup_renderer())
        if wproblems:
            print("REFUSED: the record was not submitted: its writeup "
                  f"{os.path.relpath(wpath, SVGOLF)} has problems (fix them):",
                  file=sys.stderr)
            for p in wproblems:
                print(f"  - {p}", file=sys.stderr)
            return 1
    title, body = submit_text(rec, line, verified, writeup=os.path.isfile(wpath), routed_line=routed_line)
    print(f"board line: {line}")
    print(routed_line)
    files = [os.path.relpath(p, SVGOLF) for p in record_paths(args.data_dir, rec["task"], rec["record_hash"])]
    if os.path.isfile(wpath):
        files.append(os.path.relpath(wpath, SVGOLF))
    gh = shutil.which("gh")
    if args.dry_run or not gh:
        steps = submit_steps(rec, os.path.relpath(SVGOLF), files, owner, repo, title)
        print(("submit --dry-run: nothing was changed or sent. The steps, from this directory:" if args.dry_run else
               "submit: the GitHub command-line tool (gh) is not on PATH, so nothing was changed or sent. The steps, "
               "from this directory, by hand:"))
        print(submit_script(steps, body, manual=not gh, owner=owner, repo=repo), end="")
        return 0
    try:
        out = run_submit_steps(submit_steps(rec, SVGOLF, files, owner, repo, title), body)
    except (RuntimeError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"opened: {out}")
    return 0


_SIZES = []


def _load_sizes():
    """leaderboard/sizes.py (the records' designs at other sizes; measured, not ranked), by path, once."""
    if not _SIZES:
        spec = importlib.util.spec_from_file_location("svgolf_sizes", os.path.join(HERE, "sizes.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _SIZES.append(mod)
    return _SIZES[0]


def cmd_sizes(args):
    """`sizes`: the records' designs at other sizes (leaderboard/sizes/<task>.json, leaderboard/sizes.py): check the
    files offline, or measure and write them (`--write`). Exit 0 good, 1 a check or a measurement failed, 2 usage."""
    return _load_sizes().run(args, sys.modules[__name__])


def make_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", default=os.environ.get("SVGOLF_LEADERBOARD_DATA",
                                                             DEFAULT_DATA),
                        help="where the records live (default: leaderboard/data)")
    common.add_argument("--tasks-dir", default=DEFAULT_TASKS, help=argparse.SUPPRESS)
    common.add_argument("--check-py", default=CHECK_PY, help=argparse.SUPPRESS)
    common.add_argument("--score-py", default=SCORE_PY, help=argparse.SUPPRESS)
    common.add_argument("--ppa-py", default=PPA_PY, help=argparse.SUPPRESS)
    common.add_argument("--asap7-dir", default=ASAP7_DIR, help=argparse.SUPPRESS)
    common.add_argument("--asap7pnr-dir", default=ASAP7PNR_DIR, help=argparse.SUPPRESS)
    common.add_argument("--sandbox", choices=("off", "auto", "require"), default=OFFICIAL_SANDBOX_MODE,
                        help="check.py's --sandbox for the checks `add` and `verify --full` run (default "
                        "`require`: an official record is made with the OS sandbox or not at all; `off` is refused "
                        "for the board's own data directory, leaderboard/data)")
    common.add_argument("--lean-wrap", default=None,
                        help="command prefix for every lake/lean call (default: "
                        "$SVGOLF_LEAN_WRAP, which check.py reads itself)")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", parents=[common], help="check a submission and record it")
    a.add_argument("--task", required=True)
    a.add_argument("--player", required=True)
    a.add_argument("--assisted-by", action="append", default=[], metavar="TOOL",
                   help="a tool or AI system that helped (repeatable; free text)")
    a.add_argument("--sv", required=True)
    a.add_argument("--lean", required=True)
    a.add_argument("--notes", default="")
    a.add_argument("--from-check", metavar="RESULT.json",
                   help="use this check.py result instead of running check.py (a --data-dir trial only: the "
                   "board's own data directory, leaderboard/data, takes only a check `add` runs itself)")
    a.add_argument("--date", help="submission date YYYY-MM-DD (default: today, UTC)")
    a.add_argument("--require-clean", action="store_true",
                   help="refuse if the svgolf or lean-surfaces revision is unknown or +dirty")
    a.add_argument("--postsynth", choices=POSTSYNTH_MODES, default=DEFAULT_POSTSYNTH_MODE,
                   help="the post-synthesis mode check.py runs in (default: full, the only "
                   "official one). `light` records a LIGHT record, marked so on the board; "
                   "with --from-check it names the mode the stored result may have run in")
    a.add_argument("--no-asap7", action="store_true",
                   help="offline: do not refresh the internal ASAP7 maintenance table (by default `add` refreshes "
                   "leaderboard/asap7/<task>.json; `asap7 --write` or `submit` refreshes it later)")
    a.set_defaults(fn=cmd_add)

    s = sub.add_parser("seed-references", parents=[common],
                       help="record par's design, every proof of it task.json lists (leaderboard/par.json; runs "
                            "check.py on each)")
    s.add_argument("--task")
    s.add_argument("--ref", action="append", default=[], metavar="STEM",
                   help="only this reference of --task (its .sv's stem, e.g. add_n; repeatable)")
    s.add_argument("--date")
    s.add_argument("--require-clean", action="store_true")
    s.set_defaults(fn=cmd_seed_references)

    v = sub.add_parser("verify", parents=[common], help="re-verify stored records")
    v.add_argument("--task")
    g = v.add_mutually_exclusive_group()
    g.add_argument("--offline", action="store_true",
                   help="hashes and arithmetic only: no Yosys, no Lean")
    g.add_argument("--full", action="store_true",
                   help="re-run check.py on every stored submission (hours of Lean), always "
                   "with --postsynth full")
    v.add_argument("--writeups-dir", default=None,
                   help="the records' writeups (default: leaderboard/writeups/ with the default data directory; none "
                   "checked with another --data-dir)")
    v.set_defaults(fn=cmd_verify)

    for name, fn, h in (("pareto", cmd_pareto, "the (sky130 area, time) Pareto frontier of a task (exploration: "
                                               "the board ranks area x time)"),
                        ("board", cmd_board, "the ranked board of a task, by area x time")):
        b = sub.add_parser(name, parents=[common], help=h)
        b.add_argument("--task", required=True)
        b.add_argument("--format", choices=("md", "json") if name == "board" else ("text", "json"),
                       default="md" if name == "board" else "text")
        b.add_argument("--unassisted", action="store_true",
                       help="only records with an empty assisted_by")
        b.add_argument("--all-flows", action="store_true",
                       help="rank records checked under another flow too")
        b.add_argument("--pdk", choices=PDKS, default=DEFAULT_PDK,
                       help="the library the board ranks on: sky130 (the default, the records' own columns) or "
                       "asap7pnr (ASAP7 placed and routed: leaderboard/asap7pnr/<task>.json)")
        if name == "pareto":
            b.add_argument("--axes", metavar="A,B,...",
                           help="opt-in: the n-dimensional Pareto frontier over these axes, for the "
                           "records that carry them (known: " + ", ".join(AXES) + "), e.g. "
                           "--axes area_mge,depth (the GE columns). Without --axes: the frontier of the "
                           "ranked number's two factors (area_um2_sky130, time_ps)")
        b.set_defaults(fn=fn)

    e = sub.add_parser("export", parents=[common], help="all tasks' boards as one Markdown file")
    e.add_argument("--out", required=True)
    e.add_argument("--all-flows", action="store_true")
    e.add_argument("--pdk", choices=PDKS, default=DEFAULT_PDK,
                   help="sky130 (default) or asap7pnr (ASAP7 placed and routed)")
    e.set_defaults(fn=cmd_export)

    x = sub.add_parser("asap7", parents=[common],
                       help="the ASAP7 view's columns (leaderboard/asap7/<task>.json): check them offline (default), "
                       "re-derive them (--rescore) or measure and write them (--write)")
    x.add_argument("--task")
    g = x.add_mutually_exclusive_group()
    g.add_argument("--rescore", action="store_true",
                   help="also re-weigh every entry (score/ppa.py --pdk asap7; Yosys and the ASAP7 liberty) and "
                   "require the same columns, bit for bit")
    g.add_argument("--write", action="store_true",
                   help="measure every design of the task(s) and write the file(s) (refused when an entry would not "
                   "be bound to its design's sources)")
    x.set_defaults(fn=cmd_asap7)

    _load_sizes().add_parser(sub, common).set_defaults(fn=cmd_sizes)

    y = sub.add_parser("asap7pnr", parents=[common],
                       help="the routed course's results (leaderboard/asap7pnr/<task>.json): check them offline "
                       "(default: every design's binding, the pictures, what is not routed yet) or take a course "
                       "host's collected site data into the tree (--import DIR, with --write)")
    y.add_argument("--task")
    y.add_argument("--import", dest="import_dir", metavar="DIR",
                   help="a course host's collected site data: DIR/sitedata/<task>.json (schema svgolf-asap7pnr/3) and "
                   "the pictures under DIR/images/; only the design files the task's pages show now are kept")
    y.add_argument("--write", action="store_true",
                   help="with --import: write leaderboard/asap7pnr/<task>.json and site/layouts/<task>/; with "
                   "--request: store the request as the design's pending entry")
    y.add_argument("--request", action="store_true",
                   help="the request of a design file not routed yet (with --task and --design): the seed --seed "
                   "names, else one drawn from the operating system's random source and stored with --write; a "
                   "stored request is printed and never changed")
    y.add_argument("--design", metavar="FILE", help="with --request: the design file (.sv) the task's pages show")
    y.add_argument("--seed", type=int, metavar="N", help="with --request: the seed to name, 1..2^31-1")
    y.add_argument("--rebind", action="store_true",
                   help="after a change of the rating build: bind every routed entry whose placed ASAP7 netlist, "
                   "cycles and ASAP7 columns are still the ASAP7 view's to the view's new scored netlist (and the "
                   "table to the view); the others become pending again at their stored seed; writes with --write")
    y.add_argument("--share", action="store_true",
                   help="one run per netlist (with --task and --design): mark the design's pending entry, stored "
                   "before the rule with a seed of its own, as sharing the run of its netlist's first request; its "
                   "request is kept and makes no run; writes with --write")
    y.set_defaults(fn=cmd_asap7pnr)

    r = sub.add_parser("remake", parents=[common],
                       help="the maintainers' re-make of a stored record after a checker, library or statement change: "
                       "its proof checked again (a check.py result you give), its scores carried (refused unless the "
                       "design and the scoring flow are unchanged) or, with --measure, measured again")
    r.add_argument("--task", required=True)
    r.add_argument("--record", required=True, metavar="HASH",
                   help="the record to re-make: its hash, or its first 12 characters or more")
    r.add_argument("--check", required=True, metavar="RESULT.json",
                   help="check.py's JSON result for the record's stored design and the proof (accepted; it names the "
                   "proof it compiled by sha256)")
    r.add_argument("--lean", metavar="FILE",
                   help="the proof that check compiled, when it is not the stored one (the maintainers' port of it)")
    r.add_argument("--reason", required=True,
                   help="why the record is re-made (the record's remade.reason), e.g. the new pin and statement")
    r.add_argument("--date", help="the date of the re-make, YYYY-MM-DD (default: today, UTC)")
    r.add_argument("--dry-run", action="store_true", help="say what would be done; write nothing")
    r.add_argument("--measure", action="store_true",
                   help="the scoring flow changed (another rating build): take the score, the columns and the "
                   "post-synthesis record from the check (a full, sandboxed `check.py --ppa require --postsynth full` "
                   "run), as `add` would, instead of carrying them (remade.scores 'measured')")
    r.set_defaults(fn=cmd_remake)

    u = sub.add_parser("submit", parents=[common],
                       help="hand a record in: open the pull request that adds its three files (with git and gh)")
    u.add_argument("--task", required=True)
    u.add_argument("--record", required=True, metavar="HASH",
                   help="the record's hash, or its first 12 characters or more, as `add` prints them")
    u.add_argument("--repo", metavar="URL",
                   help="the public repository on GitHub (default: site/config.json `repo_url`)")
    u.add_argument("--dry-run", action="store_true",
                   help="print the steps and the pull request's text; change and send nothing")
    u.set_defaults(fn=cmd_submit)
    return ap


def main(argv=None):
    args = make_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
