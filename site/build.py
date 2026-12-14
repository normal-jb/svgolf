#!/usr/bin/env python3
"""svGolf's static site generator.

    python3.12 site/build.py [--out DIR] [--offline] [--strict] [--revision REV] [--denylist FILE]

Run from svgolf/ (any directory works; paths are taken from this file). Any
Python 3.9 or later, standard library only, and node for the formulas (KaTeX,
vendored: site/texmath.py; without node a page with a formula fails the
build). It writes the whole site to `site/_out/` (git-ignored) or to `--out`:

  index.html                      what svGolf is, a card per task (par, record), the five newest records, the loop
  latest.html                     every record on every task, newest first, under a heading per day
  tasks/<t>/index.html            a listed task: par, record and how far under par on the score
                                  (area x time on sky130: leaderboard/combined.py); the score card
                                  (the score of each entry over time; its caption the one definition of
                                  the score and of par, record and under par; its last line a link to
                                  how to submit); then two columns: the task (statement,
                                  interface, the trusted statement folded: a panel of property cards, the
                                  definitions they use (props.py) and what does not count, with
                                  Spec.lean and its trusted import closure), how to
                                  submit (the path of a first submission: the two files, the copy of par's
                                  pair, the four commands, what "done" is, the Lean file, the record;
                                  last, proving a new design: the README's card, the route of a design
                                  of your own) beside the leaderboard (by score); under the two
                                  columns, the designs compared (any two numbers
                                  against each other, with the Pareto front, at the scored point or,
                                  measured, not ranked, at any other point of score/points.json; and
                                  how the designs scale: one number against the task's parameter, a
                                  line per design); the baselines (par is the
                                  leaderboard's par row: no Par card since 2026-11-13); the files it offers
                                  (Spec.lean, Properties.lean, reference/, baselines/) next to it,
                                  byte-identical
  tasks/<t>/properties.html       the task's Properties.lean verbatim, an anchor per line and per
                                  declaration (where a property card's "Open in code" lands)
  tasks/<t>/records/<hash>.html   one page per record, with its .json, .sv and .lean (byte-identical): the
                                  overview (Area, Performance and Score cards, with "beats / matches" over
                                  the task's other players' ranked records once there are any: standing.py);
                                  the sources across the page (the code first); then two columns: the
                                  netlist card, whose tabs are the schematic of a small display instance,
                                  the critical path node by node and the cells (the committed data of
                                  site/schematics/, written by site/gen_schematics.py) and, on the routed
                                  course, the layout; beside it the record and the proof, then folded the
                                  checker and a combinational record's post-synthesis check; then the
                                  design among the task's designs on an area-time plot, reproduce and
                                  verify, and a clocked record's post-synthesis check
  tasks/<t>/reference/<stem>.html the same page for a proved reference that has no record (a preview's
                                  references have none: they are rows of its task page)
  trusted/<module>.html           every module of the statements' trusted import closure, verbatim,
                                  an anchor per line and per declaration (leansrc.py)
  rules.html refusals.html proving.html roadmap.html about.html
  reproduce.html                  score/PPA.md's "Reproduce a score": the pinned tools, files and commands
  llms.txt llms-full.txt          what an agent reads: the commands, the Lean contract, the tasks; the
                                  proving guide in plain text
  data/site.json data/tasks/<t>.json style.css site.js charts.js pdk.js
  katex/                          KaTeX's stylesheet, fonts and licences, linked only by a page with a formula
                                  (`math_assets`)
  favicon.svg favicon-32.png      the browser tab's mark (pixelart.FAVICON), as SVG and as a 32 px PNG
  og.png                          the link preview's picture, 1200 x 630 (pixelart.preview_png): every page's og:image
  404.html                        what the host serves for an address with no page: links from the root
  sitemap.xml                     every page's published address (config.json `site_url`); robots.txt too
                                  where the site is a host's root, the only place crawlers read it

Every golf score is shown on sky130, the default, or on the routed course, ASAP7 placed and routed (decided 2026-11-09
and 2026-11-11/12: the course selector, in every page's header; `dual`, `both`): a page carries
both views, ranked here at build time from the records' sky130 columns and from leaderboard/asap7pnr/<task>.json, and
pdk.js (loaded first, in the head) shows the reader's choice, kept in the URL (?pdk=asap7pnr; an old ?pdk=asap7 is
taken as it, with a notice) and, where the browser allows it, in its storage. Without JavaScript: sky130.

The look is style.css's design system (a pixel golf course), page.py's components and pixelart.py's
drawings (inline SVG, decorative: the home page's hero art and icons, the logo, the flag at the
end of a page head's rule); every page reads without JavaScript (site.js adds the copy buttons
of code blocks and the property panel's tabs; pdk.js the library selector). A task page's charts are drawn here as SVG
(svgplot.py; the numbers come from metrics.py) and its data is embedded as inert JSON; charts.js
adds the score chart's linear/log switch, tooltips, the explorer's point selector and axis menus,
and the scaling view's metric menu and switches.

Inputs, all from the repository: tasks/<t>/ (task.json, README.md, Spec.lean,
reference/, and properties.json + Properties.lean: the statement as named
properties, the Lean text of each cut from its file by declaration name),
tests/expected.json (scores, baselines, attacks, negatives and the
pinned flow), score/measured/<t>.json (the designs measured at every
point of score/points.json by score/points.py), site/schematics/ (each page's schematic and
critical-path data, generated by site/gen_schematics.py and only read here: no Yosys, no netlistsvg), the
records under leaderboard/data/, the ASAP7 view's columns under leaderboard/asap7/, the routed course's results under
leaderboard/asap7pnr/ and their layout pictures under site/layouts/ (read and ranked by
leaderboard.py's own pure functions), README.md, PROVING.md, the refusal
register docs/sv-refusals.json of lean-surfaces, and site/config.json +
site/content/. Nothing is deployed, pushed or uploaded: the output is a
directory. Preview: `python3 -m http.server -d site/_out -b 127.0.0.1`.

The public texts of a task are curated, never copied from the internal notes:
`content/tasks/<t>.md` (the statement), `content/tasks/<t>.json` (the display
title and subtitle, one sentence per proof of par's design and per baseline with a banned operator, an optional
banlist note) and `content/attacks/<t>.json` (one sentence per rejected
negative or attack). The `why` and `note` strings of tests/expected.json and
task.json are internal and are not rendered; a rejected design is shown with its
comments left out (they are development notes). PAR is one design per task, the simplest algorithm (decided
2026-11-12: leaderboard/par.json, leaderboard.py `par_names`), shown with every proof of it; the records of
`config.json`'s `reference_player` are par's, shown with it, never ranked among the players. Every other proved design of the task (a
task.json reference that is not par's design, a baseline of tests/expected.json without a banned operator) is an
entry: shown once a player's record holds it, never as a reference or baseline line (`Task.waiting`). A baseline
with a banned operator is a proved comparison line, not rankable, never par and never an entry.

How to submit: until `config.json` names the public repository (`repo_url`),
a task page says that public submissions open when it is published and shows
the local flow only; with a `repo_url`, it shows the clone, and the pull request
of `leaderboard.py submit` when both programs of the record route are in the
tree (ROUTE_FILES; HANDOFF_MD is the sentence every page says).

Boards are built under the flow pinned in tests/expected.json, so the output
is a function of the repository alone: a task's board under the pin of its
kind's flow (decided 2026-11-07: `flow`, svgolf.ys and ge.json, for a
combinational task; `flow_seq`, svgolf_seq.ys and ge_seq.json, for a clocked
one; leaderboard.py's `task_flow`). Unless `--offline`, the build first
checks that the machine's flows (leaderboard.py's `current_flow(svgolf, flow)`:
the Yosys version and the hashes of canon.ys and of the flow's script and GE
table) match those pins on every key; a missing Yosys counts as a mismatch. Deterministic: no clock is
read, iteration is sorted, areas stay integer milli-GE until printed, and
chart coordinates are rounded to 0.1, so two builds are byte-identical.

Guards, each fatal: every relative link and anchor of the output resolves;
no `config.json` denylist entry occurs in it (a plain string anywhere, an
internal marker in the site's own text: see `check_denylist`); a stale
redaction (its text no longer in the source) fails; an unsupported Markdown
construct fails with file:line. `--denylist FILE` adds entries (a JSON list in config.json's format)
kept outside the repository. `--strict` makes the warnings fatal too (today:
a task with no `content/tasks/<t>.md`, whose README intro is used instead, a
task that `config.json` does not list, a missing or stale curated text in
`content/tasks/<t>.json` or `content/attacks/<t>.json`, a design the ASAP7
view would show without a bound entry in `leaderboard/asap7/<t>.json`, and a routed entry that is failed, stale or
unbound; a design not routed yet is a note, not a warning: the page says so).

Exit status: 0 built, 1 a guard or check failed, 2 usage error.
"""

import argparse
import contextlib
import hashlib
import html.parser
import importlib.util
import json
import os
import posixpath
import re
import shutil
import sys
import types
import urllib.parse

sys.dont_write_bytecode = True
SITE = os.path.dirname(os.path.abspath(__file__))
SVGOLF = os.path.dirname(SITE)
sys.path.insert(0, SITE)


def _load_layout():
    """check/layout.py (where lean-surfaces is, in either layout), loaded by path."""
    spec = importlib.util.spec_from_file_location("svgolf_layout", os.path.join(SVGOLF, "check", "layout.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


layout = _load_layout()
LAYOUT = layout.LAYOUT                            # "inside" lean-surfaces, or "standalone"
LS_ROOT = layout.LS_ROOT                          # lean-surfaces: docs/, LeanModels/

import leansrc                                    # noqa: E402  (the site's own modules)
import md                                         # noqa: E402
import metrics                                    # noqa: E402
import page                                       # noqa: E402
import pixelart                                   # noqa: E402
import explorepage                                # noqa: E402  (the pages of an exploration task)
import figs                                       # noqa: E402  (the figures the site draws: writeups, task pages)
import props                                      # noqa: E402
import standing                                   # noqa: E402
import svgplot                                    # noqa: E402
import texmath                                    # noqa: E402  (formulas: KaTeX at build time, under node)
import writeup                                    # noqa: E402
from metrics import combined                      # noqa: E402  (leaderboard/combined.py: the score)
from highlight import highlight, language_of, tokens   # noqa: E402
from page import esc, code, shown_path            # noqa: E402

OUT_DEFAULT = os.path.join(SITE, "_out")
CONTENT = "svgolf/site/content"                   # the site's own texts (a repository path: `repo_file`)
MARKER = ".svgolf-site"                           # marks a directory this script may replace
SCHEMA = "svgolf-site/1"
TOOLCHAIN_ROOTS = ("Init", "Std", "Lean", "Lake")
KIND_SHORT = {"comb-family": "parametric", "comb-fixed": "fixed size", "react-family": "clocked, reactive",
              "tx-family": "clocked, transaction", "stream-family": "clocked, stream"}
# THE COURSE SELECTOR (decided 2026-11-09: a dropdown on the front page; 2026-11-11/12: its two courses are sky130 and
# ASAP7 placed and routed). Every golf score the site shows (the boards and their order, par and the record, the
# ranks, the score and Pareto charts, a task page's score card, a detail page's overview) is built twice here: on sky130,
# the default and the records' own columns, and on the routed course, the bound entries of
# leaderboard/asap7pnr/<task>.json; both ranked by leaderboard.py's own functions at build time (`asap7pnr_state`). A
# page carries both, each in an element of class `pdk-sky130` or `pdk-asap7pnr` (`dual`, `both`), and style.css shows
# the one <html data-pdk> names: pdk.js sets it from the URL's ?pdk= (a shared link), else the reader's stored choice,
# before the page is drawn, and the selector (on the home page and in every page's header) changes it, the stored
# choice and the URL. Without JavaScript the page shows sky130 and says the routed course needs the selector. Nothing
# else on the site changes with it but the layout picture, which a detail page shows in both (a fact of the design).
# THE ROUTED COURSE (decided 2026-11-11/12: "a dropdown on the front page, to choose your 'The course' between sky130
# and asap7 with pnr"): the selector's second value is COURSE2, "asap7pnr", ASAP7 placed and routed, in place of the
# cells-only ASAP7 view (its numbers stay: the routed course's input, and a column of its record pages). A new value, so
# that an old ?pdk=asap7 link never shows another number under the old name without being told (pdk.js maps it, with a
# notice). Its numbers are leaderboard/asap7pnr/<task>.json's BOUND entries (leaderboard.py `asap7pnr_status`); a design
# without one shows a dash and why, never a cell-level or stale number.
COURSE2 = "asap7pnr"
A7_PDKS = ("asap7", COURSE2)                     # the libraries whose areas are ASAP7's (1e-5 µm², three decimals)
PDK_NAME = {"sky130": "sky130", "asap7": "ASAP7", COURSE2: "ASAP7 · placed and routed"}
PDK_A = {"sky130": "a sky130", "asap7": "an ASAP7", COURSE2: "a routed ASAP7"}   # with its article ("an ASAP7 weighing")
PDK_AXIS = {"sky130": "sky130", "asap7": "ASAP7", COURSE2: "routed ASAP7"}     # before "area", "time" on a chart
ASAP7_ANCHOR = "the-asap7-view"            # README.md's "### The ASAP7 view": how it is scored, its quirks (rules.html)
ASAP7PNR_ANCHOR = "how-the-routed-course-is-scored"   # README.md's "### How the routed course is scored" (rules.html)
PNR_MOVED = "ASAP7 means placed and routed."
VIEW_ATTRS = ("pdk", "designs", "board", "full_board", "par", "views", "lines")
# "What does not count", grouped by where the checker stops (the stages of the refusal register):
# a stage before `solution` refuses the design before any proof is tried, the proof stages reject
# the proof that comes with it, and the stages after them reject the scored netlist.
PROOF_STAGES = ("solution", "integrity", "comparator", "leanchecker")
REJECT_GROUPS = (
    ("before-proof", "Refused before any proof is tried",
     "The checker's static stages read the text itself and refuse it: an operator the task bans, a "
     "construct that two tools read differently, an unknown (<code>x</code> or <code>z</code>) value "
     "that could arise, or a program the language forbids."),
    ("at-proof", "Rejected at the proof",
     "These pass every static check. The proof that comes with each one does not compile, or does "
     "not prove the statement: a design that is wrong somewhere in the task's range (or has other "
     "ports) has no proof at all, and a proof that leaves a goal unproved is never accepted."),
    ("after-proof", "Rejected after scoring",
     "These get through the proof stages and are rejected by scoring or by the post-synthesis check."),
)


def load_leaderboard():
    """leaderboard/leaderboard.py as a module (it is a script, not a package)."""
    path = os.path.join(SVGOLF, "leaderboard", "leaderboard.py")
    spec = importlib.util.spec_from_file_location("svgolf_leaderboard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lb = load_leaderboard()


def load_exploreboard():
    """leaderboard/exploreboard.py as a module: the exploration boards (unproved entries; never a leaderboard)."""
    path = os.path.join(SVGOLF, "leaderboard", "exploreboard.py")
    spec = importlib.util.spec_from_file_location("svgolf_exploreboard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lbx = load_exploreboard()


def load_abc_script():
    """score/abc_script.py as a module: an exploration entry's declared ABC script (its commands as ABC runs them)."""
    spec = importlib.util.spec_from_file_location("svgolf_abc_script", os.path.join(SVGOLF, "score", "abc_script.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


abcs = load_abc_script()


class BuildError(Exception):
    pass


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def repo_file(rel):
    """The file of a repository path. Repository paths are written as in the layout inside
    lean-surfaces, in both layouts: `svgolf/...` is svGolf's own tree, anything else
    (`docs/sv-refusals.json`, `LeanModels/...`) is lean-surfaces' (the parent directory inside
    it, the Lake dependency standalone: check/layout.py)."""
    if rel == "svgolf" or rel.startswith("svgolf/"):
        return os.path.join(SVGOLF, *rel.split("/")[1:])
    return os.path.join(LS_ROOT, rel)


def read_bytes(rel):
    """A repository file (a repository path: `repo_file`)."""
    with open(repo_file(rel), "rb") as fh:
        return fh.read()


def read_text(rel):
    return read_bytes(rel).decode("utf-8")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def rel_link(here, target):
    """`target` (a site path, maybe with #fragment) relative to the page `here`."""
    path, hash_, frag = target.partition("#")
    if not path:
        return "#" + frag
    out = posixpath.relpath(path, posixpath.dirname(here) or ".")
    return out + (hash_ + frag if frag else "")


def root_of(here):
    """The relative prefix from page `here` to the site root."""
    depth = here.count("/")
    return "../" * depth


def ge(mge):
    return f"{lb.fmt_ge(mge)} GE"


def vs_par(area_mge, par_mge):
    """The change of an area against par, as text: '-12.3%', '+0.4%', '±0.0%'."""
    if area_mge is None or not par_mge:
        return "–"
    if area_mge == par_mge:
        return "±0.0%"
    return f"{(area_mge - par_mge) * 100 / par_mge:+.1f}%".replace("-", "−")


def point_key(point):
    """The scoring point as tests/expected.json writes it: 'N=16', 'W=5,P=11', 'default'."""
    return ",".join(f"{k}={v}" for k, v in point.items()) or "default"


def point_text(point):
    return ", ".join(f"{k} = {v}" for k, v in point.items()) or "the one fixed size"


_ID_ATTR = re.compile(r'(?<![\w-])id="([^"]+)"')
_ID_REF = re.compile(r'(?<![\w-])(href|for|aria-labelledby|aria-describedby|aria-controls)="([^"]*)"')


def suffix_ids(html_, suffix):
    """`html_` with every id it defines suffixed (and the references to them inside it: in-page links, `for`, the
    aria relations), so that a second copy of a fragment (the ASAP7 view's, `both`) keeps the page's ids unique.
    A link to an id the fragment does not define is left alone."""
    ids = set(_ID_ATTR.findall(html_))
    if not ids:
        return html_
    out = _ID_ATTR.sub(lambda m: f'id="{m.group(1)}{suffix}"', html_)

    def ref(m):
        attr, val = m.group(1), m.group(2)
        if attr == "href":
            return f'href="#{val[1:]}{suffix}"' if val.startswith("#") and val[1:] in ids else m.group(0)
        return f'{attr}="' + " ".join(v + suffix if v in ids else v for v in val.split()) + '"'
    return _ID_REF.sub(ref, out)


def dual(sky_html, a7_html, *, inline=False):
    """The two views of one piece of a page (the course selector): the sky130 one first, then the routed one, each in
    an element of class `pdk-<library>` (`span`s for `inline` text); style.css shows the chosen one."""
    tag = "span" if inline else "div"
    return f'<{tag} class="pdk pdk-sky130">{sky_html}</{tag}><{tag} class="pdk pdk-{COURSE2}">{a7_html}</{tag}>'


def both(t, fn, *, inline=False):
    """`fn()` drawn in both views of task `t` (`Task.view`), the routed course's copy's ids suffixed (`suffix_ids`):
    `dual`."""
    sky = fn()
    with t.view(COURSE2):
        a7 = suffix_ids(fn(), f"-{COURSE2}")
    return dual(sky, a7, inline=inline)


def pdk_text(sky_html, a7_html):
    """Inline text that names the library: `dual` of two spans."""
    return dual(sky_html, a7_html, inline=True)


def md_inline(text, resolve=None):
    return md.render_inline(text, resolve_link=resolve or (lambda t: t if re.match(r"^[a-z]+:", t) else None))


def library_md(config):
    """The Lean library svGolf's statements, semantics and tactics come from, as a Markdown link: config.json
    `library`, the one place its name and address are written (decided 2026-11-11)."""
    lib = config["library"]
    return f"[{lib['name']}]({lib['url']})"


# How a record reaches the board (decided 2026-11-11: by pull request), as ONE sentence that every page says where it
# says how (How to submit, About, the roadmap, the front page, llms.txt) and the docs repeat word for word (README,
# CONTRIBUTING, leaderboard/README.md: a test compares them). It is said only where it holds: the public repository is
# named (config.json `repo_url`) and both programs of the route are in this tree (ROUTE_FILES: the submit command,
# `leaderboard.py submit`, and the check of every record's pull request, leaderboard/pr_check.py, which the public
# repository's `records` workflow runs). Without them the pages say the sentence of that state instead, and a ready
# task's badge says "ready to play", not "open for submissions" (`status_badge`).
HANDOFF_MD = ("To hand in a record, `leaderboard.py submit` opens a pull request that adds its three files and its "
              "writeup; a check on the pull request verifies every record and runs the full check on the added ones, "
              "and the maintainers then make the record again on the rating machine, under your handle and with your "
              "files and writeup, publish it, and merge or close the pull request with a link to it.")
# The rest of the route (decided 2026-11-25, PLAN item h): what a record is, and how a newer version of one's own
# record goes in; said where HANDOFF_MD is said in full (README's Leaderboard, CONTRIBUTING, llms.txt)
NEWER_VERSION_MD = ("A record is what `leaderboard.py add` writes: to change its notes, credits or files, run `add` "
                    "again, and never edit its JSON by hand. A newer version of your own record is a new record: "
                    "before the first is published, put the new record's files in the same pull request instead of "
                    "the old ones; after it is published, submit the new one in a pull request of its own, naming the "
                    "older record as what it was built on.")
# THE RULES FOR A RECORD (decided 2026-11-25; the owner: "You should also put this in the rules the agents read and
# follow"): what the first outside records got wrong, each a gap in the guide or the tool, said in these words in
# README's "The rules for a record" (so on the rules page, RULES_ANCHOR), CONTRIBUTING and llms.txt (a test compares
# them), and checked by leaderboard.py (`add`, `submit`) and the pull request's check (leaderboard/pr_check.py)
RULES_ANCHOR = "the-rules-for-a-record"            # README.md's "### The rules for a record" on the rules page
RECORD_RULES = (
    "**A writeup with every record.** A record goes in with its writeup, `leaderboard/writeups/<record_hash>.html`, "
    "copied from `leaderboard/writeups/TEMPLATE.html`: the idea, why it scores as it does, how the proof goes, what "
    "did not work and what it was built on. `submit` and the pull request's check refuse a record without one.",
    "**No score number the tool cannot verify.** None in the notes or in the design's comments: the record's columns "
    "carry its numbers, measured. A number with a unit of area or time in a writeup must be a measurement the tree "
    "holds (a record's, par's, the ASAP7 view's, the routed course's, another size's) within the precision written; "
    "a variant that is not a record, or a difference, is written as a ratio or a percentage.",
    "**Credit what you built on.** A design or a proof built on a board record or a reference design names it: the "
    "record's hash (12 characters or more) or the design's file name, in the writeup's parent part (with a link and a "
    "diff), in `--assisted-by` or in the file's header. The check finds the nearest records and designs by shared "
    "code; par's design and proof, where everyone starts, need no credit.",
    "**Keep licence notices.** A design built on a file that carries a licence notice (an SPDX line, a copyright and "
    "permission text) keeps the notice word for word and lists the changes made; the check refuses a record whose base "
    "has a notice that its design lacks.",
    "**A header of your own.** The design's header comment describes the design you submit: what it is, what it was "
    "built on, any licence notice kept. A header copied word for word from another design is refused.",
    "**The pinned tools, one command.** `python3.12 score/yosys_wasm.py --self-check` checks the rating build of "
    "Yosys, the same program on every machine, so the numbers you make are the board's; `add` stops when it is not "
    "the pinned one, and the pull request's check prints the versions it ran with.",
    "**Keep routed ASAP7 distinct.** The historical ASAP7 table is internal maintenance data used to bind routed runs; "
    "public pages and tools show only a placed-and-routed result, or `ASAP7: not placed and routed yet`.",
    # decided 2026-11-25, the owner, of a record with a note of about 2000 characters and no writeup: "That could
    # probably be moved"
    f"**Short notes, the story in the writeup.** The notes say in one line what the design is, in at most "
    f"{lb.NOTES_SHORT_MAX} characters: `add`, `submit` and the pull request's check refuse a longer note on a record "
    f"submitted from {lb.NOTES_SHORT_FROM} on. The idea, the proof and the dead ends go in the writeup.",
)
HANDOFF_UNPUBLISHED_MD = ("Public submissions open when the svGolf repository is published; until then you check and "
                          "record on your own machine.")
HANDOFF_NONE_MD = ("There is no way to hand in a record yet: `leaderboard.py add` writes it on your machine and sends "
                   "nothing, and the board shows the records the maintainers added.")
ROUTE_FILES = ("svgolf/leaderboard/leaderboard.py", "svgolf/leaderboard/pr_check.py")
# who made the board's records so far: README's Leaderboard, which the rules page shows (since 2026-11-13 no longer the
# front page, whose block over the task cards is its heading alone); a test compares the words and checks the claim
# against the records
FIRST_ENTRIES_MD = ("The board is seeded with entries the maintainers made with AI assistance (each record names the "
                    "tools), each proved and scored like any entry: they are ordinary entries and can be beaten. Outside "
                    "entries come in by pull request; the first came on 2026-11-24.")
# the board's provenance, said plainly (decided 2026-11-17): one sentence on the front page under the task cards, and
# About's section "Who made the records" (`provenance_md`), each count computed from the records (`provenance`)
PROVENANCE_ANCHOR = "who-made-the-records"          # about.md's "## Who made the records"
# the handles of the players outside the maintainers (their records came in by pull request, and the maintainers made
# each again on the rating machine under the player's handle: CONTRIBUTING.md section 11); the maintainers add a handle
# with that player's first record. The provenance sentences count their records (first: casper-hansen, 2026-11-24).
OUTSIDE_PLAYERS = ("casper-hansen", "normal-jb")
PROVENANCE_PLACEHOLDER = "{{provenance}}"           # in about.md: that section's text


def reference_designs():
    """sha256 -> repository path of every design file under `tasks/*/reference/`, every task's, the first path in
    sorted order where two are byte for byte the same: what a record's "reference design" mark compares its design
    file with (decided 2026-11-17)."""
    out = {}
    root = repo_file("svgolf/tasks")
    for name in sorted(os.listdir(root)):
        ref_dir = os.path.join(root, name, "reference")
        if not os.path.isdir(ref_dir):
            continue
        for f in sorted(os.listdir(ref_dir)):
            if f.endswith(".sv"):
                rel = f"svgolf/tasks/{name}/reference/{f}"
                out.setdefault(sha256(read_bytes(rel)), rel)
    return out


def reference_mark(path):
    """The "reference design" mark of an entry whose design file is byte for byte the reference design at `path`
    (a repository path); the file is named on hover."""
    return (f'<span class="badge badge-reference" title="{esc("byte for byte " + shown_path(path))}">'
            "reference design</span>")


def provenance(site, tasks):
    """What the records of the shown tasks say about who made them: how many there are, how many name the AI systems
    or tools that helped (`assisted_by`), how many proofs are the maintainers' ports (`remade`), and how many of the
    players' entries are a reference design byte for byte (`reference_designs`)."""
    recs = [r for t in tasks for r in t.records]
    entries = [r for r in recs if r["player"] != site.config["reference_player"]]
    outside = [r for r in recs if r["player"] in OUTSIDE_PLAYERS]
    return {"records": len(recs), "assisted": sum(1 for r in recs if r.get("assisted_by")),
            "ported": sum(1 for r in recs if (r.get(lb.REMADE_KEY) or {}).get("proof") == "maintainer port"),
            "entries": len(entries),
            "copies": sum(1 for r in entries if r["files"]["sv"]["sha256"] in site.reference_designs),
            "outside": len(outside), "outside_players": sorted({r["player"] for r in outside})}


def outside_words(p):
    """'8 of the 73 records come from a player outside the maintainers' (or players, when there are several), or None
    while there is none."""
    if not p.get("outside"):
        return None
    k = len(p["outside_players"])
    return (f"{p['outside']} of the {p['records']} records come from "
            + ("a player" if k == 1 else f"{k} players") + " outside the maintainers")


def assisted_words(p):
    """'all 49 records were made with AI assistance', or 'm of the n records name the AI systems or tools that
    helped' when some name none."""
    if p["assisted"] == p["records"]:
        return f"all {p['records']} records were made with AI assistance"
    return f"{p['assisted']} of the {p['records']} records name the AI systems or tools that helped"


def provenance_front_html(p, here):
    """The front page's one sentence under the task cards."""
    out = outside_words(p)
    head = (f"The board was seeded by the maintainers, and {out}" if out else
            "The board so far was seeded by the maintainers")
    return (f'<p class="board-note">{esc(head)}: {esc(assisted_words(p))}, each '
            "naming its assistant (" + page.link(rel_link(here, f"about.html#{PROVENANCE_ANCHOR}"),
                                                 "who made the records") + ").</p>")


def provenance_md(p):
    """About's section "Who made the records" (Markdown): who seeded the board, the AI assistance, the newcomer
    study, the ported proofs and the reference designs, with the counts of `provenance`."""
    words = assisted_words(p)
    copies = (f"{p['copies']} of the {p['entries']} entries carry the mark \"reference design\": their design file "
              "is byte for byte one of the reference designs under `tasks/<task>/reference/` (the mark names it). "
              "They are entries like any other and are ranked as usual." if p["copies"] else "")
    out = outside_words(p)
    outside = (f"The board was seeded by the maintainers. {out[:1].upper()}{out[1:]} "
               f"({', '.join('`' + h + '`' for h in p['outside_players'])}): handed in by pull request, each was made "
               "again by the maintainers on the rating machine under the player's handle, with the player's design, "
               "proof, notes and writeup. " if out else "The board so far was seeded by the maintainers. ")
    return (f"{outside}{words[:1].upper()}{words[1:]}: each record's page "
            "names the systems that helped, under \"assisted by\". Several came from a newcomer study run by the "
            "maintainers; those records' notes say so.\n\n"
            f"{p['ported']} of the {p['records']} proofs are marked as ported: the maintainers re-made them, porting "
            "the player's proof to the current checker, while the design file stays the player's, byte for byte. Such "
            "a record's page says so under \"re-made\", and the player's own proof is in the repository's history. "
            + copies)


def record_salts(rec):
    """Whether each post-synthesis run of a record was salted: the combinational record's one, a clocked record's
    every seed."""
    ps = rec.get("postsynth") or {}
    if "salted" in ps:
        return [ps["salted"]]
    return [sd.get("salted") for pt in ps.get("points", []) for sd in pt.get("seeds", [])]


def salt_md(records):
    """The front page's clause on the random vectors' salt, as the records have it (decided 2026-11-12: a claim the
    records make true, so that a salted record cannot make the page wrong)."""
    salted = sum(1 for r in records if any(record_salts(r)))
    if not salted:
        return "the board's records so far were checked without one"
    return ("one of the board's records was checked with one" if salted == 1 else
            "some of the board's records were checked with one") + " (its page says so)"


def route_ready():
    """Whether both programs of the record route are in this tree: the submit command (leaderboard.py, with its
    `submit`) and the check of a record's pull request (leaderboard/pr_check.py)."""
    return all(os.path.isfile(repo_file(p)) for p in ROUTE_FILES) and callable(getattr(lb, "cmd_submit", None))


def submissions_open(config):
    """Whether a record can be handed in from this tree: the public repository is named and the route is here."""
    return bool(config.get("repo_url")) and route_ready()


def handoff_md(config):
    """The sentence on how a record reaches the board (HANDOFF_MD), or the one of the state the tree is in."""
    if submissions_open(config):
        return HANDOFF_MD
    return HANDOFF_NONE_MD if config.get("repo_url") else HANDOFF_UNPUBLISHED_MD


def site_headline(config):
    """config.json `headline` as (title, accent, sub_html, sub_text): the front page's headline, the end of it shown
    on the highlighter, and its sub-line as HTML (the library's name linked) and as plain text. The one source of the
    front page's h1, title and description, every page's footer line and llms.txt's summary (decided 2026-11-11)."""
    hl = config.get("headline") or {}
    title, accent, sub = hl.get("title") or "", hl.get("accent") or "", hl.get("sub") or ""
    if not title or not sub:
        raise BuildError("svgolf/site/config.json: `headline` needs its `title` and its `sub`")
    if accent and not title.endswith(accent):
        raise BuildError(f"svgolf/site/config.json: `headline.accent` {accent!r} is not the end of its title {title!r}")
    if sub.count("{library}") > 1:
        raise BuildError("svgolf/site/config.json: `headline.sub` names `{library}` once at most")
    return (title, accent, md_inline(sub.replace("{library}", library_md(config))),
            sub.replace("{library}", config["library"]["name"]))


def json_text(obj):
    return json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def without_comment_keys(obj):
    """A JSON value without the `_comment`-style keys (any key starting with `_`) of its objects:
    they are notes for the maintainers, not data."""
    if isinstance(obj, dict):
        return {k: without_comment_keys(v) for k, v in obj.items() if not k.startswith("_")}
    if isinstance(obj, list):
        return [without_comment_keys(v) for v in obj]
    return obj


def strip_sv_comments(text):
    """A SystemVerilog design without its comments (the highlighter's tokens decide what is one): a
    line that held only a comment goes, a trailing comment goes with the spaces before it, runs of
    blank lines shrink to one. The code is unchanged (the checker strips the comments too)."""
    out = "".join("\0" if kind == "com" else s for kind, s in tokens(text, "sv"))
    lines = []
    for ln in out.split("\n"):
        if "\0" in ln:
            ln = ln.replace("\0", "").rstrip()
            if not ln.strip():
                continue
        if not ln.strip() and (not lines or not lines[-1].strip()):
            continue
        lines.append(ln)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# the build context: output files, warnings, links into the repository
# ---------------------------------------------------------------------------

class Site:
    def __init__(self, config, *, strict=False, revision=None):
        self.config = config
        self.strict = strict
        self.revision = revision
        self.files = {}                           # output path -> bytes
        self.copies = set()                       # output paths that are a repository file, byte for byte
        self.player_text = set()                  # what players wrote in records (player, assisted_by, notes)
        self.warnings = []
        self.unlinked = set()                     # repository paths shown as text (no public URL yet)
        self.task_pages = {}                      # repository path -> site path (filled by collect)
        self.flow = None                          # the pinned combinational flow (tests/expected.json `flow`)
        self.flows = {}                           # flow name -> its pin (`flow`, `flow_seq`): `flow_for`
        self.ppa_identity = None                  # the sky130 identity they are built under (lb.ppa_identity)
        self.a7_identity = None                   # the ASAP7 view's (lb.asap7_identity)
        self.pnr_identity = None                  # the routed course's pins (lb.asap7pnr_identity)
        self.notes = []                           # what the build says without failing (a design not routed yet)
        self.stages = []                          # the checker's stages, in order (the refusal register)
        self.reference_designs = {}               # sha256 -> every tasks/*/reference/*.sv (`reference_designs`)
        self.provenance = None                    # the records' counts on who made them (`provenance`)
        self.explore_tasks = []                   # the exploration tasks (explorepage.ExploreTask): no statement yet
        self.math_pages = []                      # the pages that hold a formula (`page`; `math_assets`)
        self._sky = None

    def warn(self, msg):
        self.warnings.append(msg)

    def flow_for(self, task):
        """The pinned flow of `task`'s kind (leaderboard.py `task_flow`): the one its records are compared with."""
        pin = self.flows.get(lb.task_flow(task))
        if pin is None:
            raise BuildError(f"{task['name']}: a {task.get('kind')} task's records are compared with the clocked "
                             "flow, and tests/expected.json has no `flow_seq` pin for it")
        return pin

    def sky130(self):
        """The sky130 and energy goldens (metrics.Sky130), read once."""
        if self._sky is None:
            self._sky = metrics.Sky130(SVGOLF, warn=self.warn)
        return self._sky

    def add(self, path, data):
        if path in self.files:
            raise BuildError(f"two outputs at {path}")
        self.files[path] = data.encode("utf-8") if isinstance(data, str) else data

    def copy(self, path, repo_rel):
        """Offer the repository file `repo_rel` at `path`, byte for byte."""
        self.add(path, read_bytes(repo_rel))
        self.copies.add(path)

    def content(self, rel):
        """A JSON file of site/content/ (`rel` relative to it), or None if there is none."""
        path = f"{CONTENT}/{rel}"
        if not os.path.isfile(repo_file(path)):
            return None
        try:
            return json.loads(read_text(path))
        except ValueError as e:
            raise BuildError(f"{path}: not JSON: {e}")

    def page(self, path, title, body_html, *, active=None, description="", scripts=(), scores=False, header_pdk=True,
             not_found=False, course=None):
        """A page; `scores`: it shows golf scores, so a reader who came by an old ?pdk=asap7 link is told at its top that
        the routed course replaced that view (`moved_note`; decided 2026-11-13: no banner for every reader);
        `header_pdk`: the header carries the course selector (every page but the 404 page, which has no scores; since
        2026-11-13 the front page's too);
        `not_found`: the 404 page (no published address of its own, links from the site's root, not indexed);
        `course`: the one course the page's numbers are on, in the selector's place (an exploration task's pages:
        EXPLORE_COURSE; page.pdk_fixed).
        A page that holds a formula (texmath's output) links the KaTeX stylesheet; no other page does
        (`math_assets`)."""
        url = site_url(self.config)
        math = MATH_MARK in body_html
        if math:
            self.math_pages.append(path)
        self.add(path, page.layout(title=title, body_html=body_html, root=root_of(path), active=active,
                                   description=description, revision=self.revision,
                                   site_name=self.config["site_name"], tagline=site_headline(self.config)[0],
                                   library=self.config["library"], foot_repo=foot_repo(self.config.get("repo_url")),
                                   scripts=scripts,
                                   banner_html=moved_note(path) if scores and not course else "",
                                   header_pdk=header_pdk,
                                   url=None if not_found else page_url(url, path),
                                   base_href=urllib.parse.urlsplit(url).path if not_found and url else None,
                                   skip_link=not not_found, robots="noindex" if not_found else None,
                                   image=preview_image(url), stylesheets=(MATH_CSS,) if math else (),
                                   course=course))

    # -- links from documents --------------------------------------------

    def site_path_of(self, repo_path):
        """Where the site shows a repository file, or None."""
        mapped = self.config["link_map"]
        if repo_path in mapped:
            return mapped[repo_path]
        return self.task_pages.get(repo_path)

    def resolver(self, doc, here):
        """A link resolver for Markdown from repository file `doc` rendered
        into the page `here`."""
        repo_url = self.config.get("repo_url")

        def resolve(target):
            if target.startswith("site:"):        # site/content/ files link to pages directly
                return rel_link(here, target[len("site:"):])
            if re.match(r"^[a-z][a-z0-9+.-]*:", target):
                return target                     # https:, mailto:
            path, _, frag = target.partition("#")
            if not path:
                return "#" + frag
            repo = posixpath.normpath(posixpath.join(posixpath.dirname(doc), path))
            site_path = self.site_path_of(repo)
            if site_path is not None:
                return rel_link(here, site_path + ("#" + frag if frag else ""))
            self.unlinked.add(repo)
            url = repo_link(repo_url, repo)
            if url:
                return url + ("#" + frag if frag else "")
            return None
        return resolve

    def doc_text(self, rel):
        """A repository document with config.json's redactions applied, in
        order. A redaction whose text is not in the document exactly once (with
        `"all": true`: at least once, every occurrence replaced) is stale and
        fails the build."""
        text = read_text(rel)
        for r in self.config.get("redact", []):
            if r["file"] != rel:
                continue
            n = text.count(r["text"])
            if n == 0 or (n != 1 and not r.get("all")):
                raise BuildError(f"config.json redaction for {rel} is stale: its text occurs {n} times "
                                 f"(expected {'at least once' if r.get('all') else 'once'}): {r['text']!r}")
            text = text.replace(r["text"], r["with"])
        return text

    def render_md(self, text, *, source, here, first_line=1, slugger=None, heading_shift=0):
        """A Markdown document of the repository as HTML, its formulas typeset (texmath; md.py's `math`)."""
        return md.render(text, source=source, first_line=first_line, resolve_link=self.resolver(source, here),
                         highlight=_md_highlight, slugger=slugger, heading_shift=heading_shift, math=texmath.render)


def _md_highlight(code_text, lang):
    return highlight(code_text, language_of(lang))   # an unknown language comes back escaped, plain


def omit_sections(text, omit):
    """`text` with the sections whose heading is in `omit` blanked out
    (blanked, not removed, so that line numbers in errors stay right)."""
    lines = text.split("\n")
    for level, title, start, end in md.split_sections(text):
        if title in omit:
            lines[start:end] = [""] * (end - start)
    return "\n".join(lines)


def doc_sections(text, titles, omit=()):
    """The level-2 sections `titles` of a Markdown document, each as (title,
    text, first line number), without the sections named in `omit`."""
    secs = md.split_sections(text)
    lines = omit_sections(text, omit).split("\n")
    out = []
    for want in titles:
        hit = [s for s in secs if s[0] == 2 and s[1] == want]
        if len(hit) != 1:
            raise BuildError(f"expected one section '## {want}', found {len(hit)}")
        _, title, start, end = hit[0]
        out.append((title, "\n".join(lines[start:end]), start + 1))
    return out


# ---------------------------------------------------------------------------
# the data: tasks, references, baselines, attacks, records
# ---------------------------------------------------------------------------

def module_file(mod):
    """The repository path of a Lean module of the trusted closure, or None
    for a toolchain module (Init, Std, Lean, Lake)."""
    head = mod.split(".")[0]
    if head in ("SvGolf", "spec", "tasks"):
        return "svgolf/" + mod.replace(".", "/") + ".lean"
    if head == "LeanModels":
        return mod.replace(".", "/") + ".lean"
    if head in TOOLCHAIN_ROOTS:
        return None
    raise BuildError(f"the trusted closure reaches {mod}, which belongs to no known root")


def import_closure(module):
    """[(module, repository path or None)] reachable from `module` through
    `import`, computed from the sources (leaderboard.py's `lean_imports`
    reads the header the way Lean does). The module itself first, then the
    others by name; toolchain modules are not followed."""
    seen, todo = {}, [module]
    while todo:
        mod = todo.pop()
        if mod in seen:
            continue
        path = module_file(mod)
        seen[mod] = path
        if path is None:
            continue
        if not os.path.isfile(repo_file(path)):
            raise BuildError(f"{mod}: no source at {path}")
        todo.extend(lb.lean_imports(read_text(path)))
    rest = sorted(m for m in seen if m != module)
    return [(module, seen[module])] + [(m, seen[m]) for m in rest]


def module_role(mod):
    if mod.startswith("LeanModels.SoftFloat."):             # the library's IEEE 754 floats (its name: config.json)
        return "IEEE 754 library"
    head = mod.split(".")[0]
    return {"tasks": "task statement", "SvGolf": "svGolf statement helpers", "spec": "IEEE 754 specification",
            "LeanModels": "ls-sv semantics"}.get(head, "Lean toolchain")


class Task:
    """Everything one task page shows."""

    def __init__(self, name, task, listing):
        self.name, self.task, self.listing = name, task, listing
        self.dir = f"svgolf/tasks/{name}"
        self.page = f"tasks/{name}/index.html"
        self.point = lb.scoring_point(task)
        self.point_key = point_key(self.point)
        self.spec = f"{self.dir}/Spec.lean"
        self.closure = import_closure(task["statement"]["module"])
        self.title, self.subtitle, self.banlist_note = task.get("title", name), "", None
        self.flow = None                            # the pin of the task's kind's flow (`Site.flow_for`)
        self.refs, self.baselines, self.rejects = [], [], []
        # the task's other proved designs (decided 2026-11-12): entries, shown once a player's record holds them;
        # never a reference or baseline line. {kind (reference | baseline), stem, sv}
        self.waiting = []
        self.par_stem = None                      # leaderboard/par.json's design of the task (lb.par_stem)
        self.ref_files = {}                       # design sha256 -> the .sv of each task.json reference (licence_html)
        # records: all of the task's; the players' (ranked on `board`); the reference player's (par)
        self.records, self.player_records, self.ref_records = [], [], []
        self.board, self.full_board, self.par = None, None, None
        self.drive = None                         # the cell in front of every input of the sky130 score
        self.ref_of_record = {}                   # a reference player's record hash -> its reference
        self.number = None                        # "01".. the listed tasks (`collect`); the tutorial has none (TUTORIAL_MARK)
        self.designs = []                         # every design the page compares (`task_designs`)
        self.props = None                         # properties.json, resolved (props.TaskProperties), or None
        self.preview_note = None                  # a preview's status line (content/tasks/<t>.json `preview_note`)
        self.measured = None                      # score/measured/<task>.json (metrics.load_measured), or None
        self.sizes = None                         # leaderboard/sizes/<task>.json (`load_sizes`), or None
        self.views = []                           # the explorer's points (`point_views`), the scored one first-class
        self.lines = []                           # the scaling view's lines (`scaling_lines`)
        self.pdk = "sky130"                       # the library the attributes of VIEW_ATTRS are of now (`view`)
        self.states = {}                          # pdk -> {VIEW_ATTRS: values}: sky130's, and the routed course's
        self.a7_table = None                      # leaderboard/asap7/<task>.json (lb.load_asap7), or None
        self.pnr_table = None                     # leaderboard/asap7pnr/<task>.json (lb.load_asap7pnr), or None

    @property
    def preview(self):
        """A preview: listed, its designs shown and measured, nothing ranked (no par, no record, no board)."""
        return self.listing == "preview"

    @property
    def kind(self):
        return self.task.get("kind", "")

    @contextlib.contextmanager
    def view(self, pdk):
        """The task as the ASAP7 (or sky130) view shows it: VIEW_ATTRS (its designs, boards, par, the explorer's
        points and the scaling lines) swapped for that library's while the block runs, so that every renderer draws
        that library's numbers through the same code."""
        saved = {k: getattr(self, k) for k in VIEW_ATTRS}
        for k, v in self.states[pdk].items():
            setattr(self, k, v)
        try:
            yield self
        finally:
            for k, v in saved.items():
                setattr(self, k, v)

    def ranked(self):
        """The players' ranked records (the reference player's are par, not entries)."""
        return self.board["frontier"] + self.board["dominated"]

    def best(self):
        """(the players' best record, the first row of their board's ranking by area × time; the fastest time among
        their ranked records), or (None, None). Not the frontier's first row: that is the smallest area, which is the
        best score only while the frontier has one record."""
        ranking = self.board["ranking"]
        if not ranking:
            return None, None
        return ranking[0], min(r["time_ps"] for r in ranking)

    def solvers(self):
        return len({r["player"] for r in self.ranked()})


def score_at(entry, key):
    s = (entry.get("scores") or {}).get(key)
    return s if s and "area_mge" in s else None


def curated(site, t, table, key, what):
    """The curated public sentence `table[key]` for `what`, or "" (with a
    warning, fatal under --strict) when there is none."""
    text = (table or {}).get(key)
    if isinstance(text, str) and text.strip():
        return text.strip()
    site.warn(f"{t.name}: no public description of {what} in {CONTENT}/"
              + ("attacks" if what.startswith(("negative", "attack")) else "tasks") + f"/{t.name}.json")
    return ""


def stale_curated(site, t, table, known, where):
    for key in sorted(set(table or {}) - set(known)):
        site.warn(f"{t.name}: {CONTENT}/{where} describes {key!r}, which the task does not have")


def collect_task(site, name, task, listing, expected, records):
    t = Task(name, task, listing)
    exp = expected["tasks"].get(name, {})
    ref_player = site.config["reference_player"]
    # the public texts (never the internal notes of task.json and tests/expected.json)
    info = site.content(f"tasks/{name}.json")
    if info is None:
        site.warn(f"{name}: no {CONTENT}/tasks/{name}.json (display title, descriptions); "
                  "the task.json title is used")
        info = {}
    t.title = info.get("title") or task.get("title", name)
    t.subtitle = info.get("subtitle", "")
    t.banlist_note = info.get("banlist_note")
    if t.preview:
        note = info.get("preview_note")
        if not (isinstance(note, str) and note.strip()):
            raise BuildError(f"{name}: a preview needs `preview_note` in {CONTENT}/tasks/{name}.json, the status "
                             "line its pages show (why it is not ranked yet)")
        t.preview_note = note.strip()
    # records and the boards, under the pinned flow: the players' records are ranked, the reference
    # player's are par (shown with the proved references); `full_board` is leaderboard.py's own board
    # of every record, for the machine-readable output
    t.records = sorted((r for r in records if r["task"] == name), key=lambda r: lb.row_key(lb.row_of(r)))
    t.player_records = [r for r in t.records if r["player"] != ref_player]
    t.ref_records = [r for r in t.records if r["player"] == ref_player]
    # ranked by area x time (the boards' `ranking`; `frontier`/`dominated` are the Pareto layers, for exploring),
    # under the pinned flow, the repository's sky130 identity (score/ppa_pins.json) and the task's input drive:
    # leaderboard.py's own comparability rule
    t.drive = lb.ppa_setup_now(task).get("input_drive")
    t.flow = site.flow_for(task)                   # the pin of the task's kind's flow
    # the task's trusted statement as the repository has it: a record checked under another one (or made before
    # records named theirs) is not ranked (leaderboard.py `statement_mismatch`, decided 2026-11-07)
    t.statement = lb.current_statement_or_none(task, SVGOLF)
    t.board = lb.build_board(task, t.player_records, flow=t.flow, identity=site.ppa_identity, input_drive=t.drive,
                             statement=t.statement)
    t.full_board = lb.build_board(task, t.records, flow=t.flow, identity=site.ppa_identity, input_drive=t.drive,
                                  statement=t.statement)
    for r in t.records:
        # the notes, and their first sentence, which a record page with a writeup shows alone (`notes_html`)
        site.player_text.update([r["player"], *r.get("assisted_by", []), r.get("notes") or "",
                                 note_parts(r.get("notes") or "")[0]])
    # PAR (decided 2026-11-12): one design per task, the simplest algorithm, named in leaderboard/par.json; the page
    # shows the task.json references that are that design file (par and every other proof of it). Each is scored by
    # expected.json and matched to the reference player's record of it by the sha256 of its design AND of its proof,
    # never by file name. Every other reference is an entry: shown once a player's record holds it (`t.waiting`)
    tasks_dir = os.path.join(SVGOLF, "tasks")
    t.par_stem = lb.par_stem(tasks_dir, task)
    par_sha = next(iter(lb.par_names(tasks_dir, task)), None)
    if par_sha is None and not t.preview:
        site.warn(f"{name}: leaderboard/{lb.PAR_FILE} names no par design among the task's references "
                  f"({t.par_stem or 'no line'}): the task has no par")
    for ref in task.get("references", []):
        stem = posixpath.splitext(posixpath.basename(ref["sv"]))[0]
        sv_rel, lean_rel = f"{t.dir}/{ref['sv']}", f"{t.dir}/{ref['lean']}"
        sv_bytes, lean_bytes = read_bytes(sv_rel), read_bytes(lean_rel)
        sha, lean_sha = sha256(sv_bytes), sha256(lean_bytes)
        t.ref_files.setdefault(sha, sv_rel)
        if sha != par_sha:
            t.waiting.append({"kind": "reference", "stem": stem, "sv": sv_rel})
            continue
        lean_text = lean_bytes.decode("utf-8")
        e = exp.get("references", {}).get(stem, {})
        s = score_at(e, t.point_key)
        record = next((r for r in t.ref_records if r["files"]["sv"]["sha256"] == sha
                       and r["files"]["lean"]["sha256"] == lean_sha), None)
        t.refs.append({
            "stem": stem, "sv": sv_rel, "lean": lean_rel,
            "description": curated(site, t, info.get("references"), stem, f"the reference {stem}"),
            "sha256": sha, "same_design_as": e.get("same_design_as"), "score": s,
            "proof_lines": lb.lean_code_lines(lean_text), "tactics": lb.lean_tactics(lean_text),
            "record_hash": record["record_hash"] if record else None,
            "row": None if s is None else {"record_hash": sha, "player": "", "submitted_at": "",
                                           "area_mge": s["area_mge"], "depth": s["depth"]}})
        if record:
            t.ref_of_record[record["record_hash"]] = t.refs[-1]
    stale_curated(site, t, info.get("references"), [r["stem"] for r in t.refs], f"tasks/{name}.json (references)")
    for r in t.ref_records:
        if r["record_hash"] not in t.ref_of_record:
            site.warn(f"{name}: record {r['record_hash'][:12]} of the reference player is not a proof of par's design "
                      "(design and proof, leaderboard/par.json): only par's design is recorded under that handle; "
                      "it is shown on no table")
    # baselines with a banned operator: proved comparison lines, never par and never entries, not rankable (decided
    # 2026-11-12: every design the site shows has a kernel-checked proof). Each names its proof (tests/expected.json
    # `lean`); one without a proof file is not shown, and that is a warning, fatal under --strict (`unproved_design`).
    # A baseline without a banned operator is an entry: shown once a player's record holds it (`t.waiting`)
    for stem, e in exp.get("baselines", {}).items():
        if not e.get("banned"):
            t.waiting.append({"kind": "baseline", "stem": stem,
                              "sv": f"svgolf/tests/{name}/" + e.get("sv", f"baselines/{stem}.sv")})
            continue
        lean = f"svgolf/tests/{name}/{e['lean']}" if e.get("lean") else None
        if lean is None or not os.path.isfile(repo_file(lean)):
            unproved_design(site, name, f"the baseline {stem}", lean)
            continue
        t.baselines.append({"stem": stem, "sv": f"svgolf/tests/{name}/" + e.get("sv", f"baselines/{stem}.sv"),
                            "lean": lean, "proof_lines": lb.lean_code_lines(read_text(lean)),
                            "banned": bool(e.get("banned")),
                            "description": curated(site, t, info.get("baselines"), stem, f"the baseline {stem}"),
                            "score": score_at(e, t.point_key),
                            "points": sorted(k for k in (e.get("scores") or {}) if k != t.point_key)})
    t.baselines.sort(key=lambda b: (b["score"] is None, (b["score"] or {}).get("area_mge", 0),
                                    (b["score"] or {}).get("depth", 0), b["stem"]))
    stale_curated(site, t, info.get("baselines"), [b["stem"] for b in t.baselines], f"tasks/{name}.json (baselines)")
    # par: the reference leaderboard/par.json names (decided 2026-11-12: one design per task, the simplest algorithm),
    # when it has a score at the scoring point
    t.measured = proved_measured(site, t, metrics.load_measured(name, site.ppa_identity, t.drive, warn=site.warn))
    t.designs = task_designs(site, t)
    scored = [r for r in t.refs if r["row"]]
    if t.preview:
        pass                                     # a preview has no par: nothing of it is ranked
    elif any(r["stem"] == t.par_stem for r in scored):
        t.par = next(r for r in scored if r["stem"] == t.par_stem)
    elif task.get("status") == "ready":
        site.warn(f"{name}: par's design ({t.par_stem}) has no score at {t.point_key} in tests/expected.json")
    for d in t.designs:
        d["par"] = bool(t.par) and d["kind"] == "reference" and d["stem"] == t.par["stem"]
    # the other sizes the designs are measured at (leaderboard/sizes/<task>.json: the records' design files;
    # score/measured/<task>.json: the references and baselines): the charts' Size selector and the scaling views;
    # measured, never ranked
    t.sizes = load_sizes(site, t)
    t.views, t.lines = point_views(t), scaling_lines(t)
    t.states["sky130"] = {k: getattr(t, k) for k in VIEW_ATTRS}
    t.states[COURSE2] = asap7pnr_state(site, t, expected)
    # what does not count: negatives and the attacks that are not advisory checks, each with its
    # curated sentence (content/attacks/<t>.json)
    said = site.content(f"attacks/{name}.json") or {}
    for kind, section, subdir in (("negative", "negatives", "negative"), ("attack", "attacks", "attacks")):
        mine = []
        for stem, e in sorted(exp.get(section, {}).items()):
            if e.get("advisory") or e.get("stage") == "unproved":
                continue                         # not rejected: a check of the checker, or a correct design
            mine.append(stem)
            t.rejects.append({"kind": kind, "stem": stem, "stage": e["stage"],
                              "description": curated(site, t, said.get(section), stem, f"{kind} {stem}"),
                              "sv": f"svgolf/tests/{name}/" + e.get("sv", f"{subdir}/{stem}.sv")})
        stale_curated(site, t, said.get(section), mine, f"attacks/{name}.json ({section})")
    order = {s: k for k, s in enumerate(site.stages)}
    t.rejects.sort(key=lambda r: (order.get(r["stage"], len(order)), r["kind"], r["stem"]))
    t.props = load_properties(t)
    return t


def unproved_design(site, task, what, lean):
    """A design the data would show without a proof file: it is left out, with a warning (fatal under --strict, so a
    publish build never ships it). Decided 2026-11-12: every design the site shows has a kernel-checked proof."""
    site.warn(f"{task}: {what} has no proof file ({lean or 'none named'}): it is not shown (every design on the site "
              "has a kernel-checked proof; tests/expected.json `lean`, checked by tests/run.py, step `baseline-proofs`)")


def proved_measured(site, t, data):
    """score/measured/<task>.json with the task's waiting entries left out (`Task.waiting`: proved designs that are
    neither par's design nor a baseline with a banned operator; shown once a player's record holds them, never as a
    reference or baseline line) and every design that has no proof file left out (`unproved_design`): a reference's
    is its task.json `lean`, a baseline's its `lean` (score/points.py writes it, with `proved`; and the baseline must
    be one the task page shows, with the proof tests/expected.json names), a record's the stored `.lean` beside its
    design."""
    if not data:
        return data
    refs = {posixpath.splitext(posixpath.basename(r["sv"]))[0]: f"{t.dir}/{r['lean']}"
            for r in t.task.get("references", [])}
    shown = {b["stem"] for b in t.baselines}         # the baselines with a proof file (`collect_task`)
    waiting = {(w["kind"], w["stem"]) for w in t.waiting}
    keep = []
    for e in data["designs"]:
        if (e["kind"], e["name"]) in waiting:
            continue
        if e["kind"] == "reference":
            lean = refs.get(e["name"])
        elif e["kind"] == "baseline":
            lean = (f"svgolf/{e['lean']}" if e.get("lean") and e.get("proved") is True and e["name"] in shown
                    else None)
        else:
            lean = "svgolf/" + posixpath.splitext(e["src"])[0] + ".lean"
        if lean is None or not os.path.isfile(repo_file(lean)):
            unproved_design(site, t.name, f"the measured design {e['id']} (score/measured/{t.name}.json)", lean)
            continue
        keep.append(e)
    return dict(data, designs=keep)


def properties_page(t):
    """The source view of a task's Properties.lean."""
    return f"tasks/{t.name}/properties.html"


def load_properties(t):
    """The task's properties.json and Properties.lean, resolved and checked (props.load), or None."""
    by_path = {p: m for m, p in t.closure if p}

    def source_page(path, decl):
        if path == f"{t.dir}/Properties.lean":
            return f"{properties_page(t)}#{decl}"
        return f"{trusted_page(by_path[path])}#{decl}"

    try:
        return props.load(t.name, t.dir, t.task["statement"]["constant"], t.closure, read_text, source_page,
                          lambda rel: os.path.isfile(repo_file(rel)))
    except props.PropsError as e:
        raise BuildError(str(e))


def collect(site, offline):
    """All listed tasks, in display order: the order of config.json's `tasks`."""
    expected = json.loads(read_text("svgolf/tests/expected.json"))

    def as_flow(pin):
        return {"yosys": pin["yosys_version"], "canon_script_sha256": pin["canon_script_sha256"],
                "script_sha256": pin["script_sha256"], "ge_table_sha256": pin["ge_table_sha256"]}
    # the pin of each flow: a task's records are compared with its kind's (`Site.flow_for`, decided 2026-11-07)
    site.flow = as_flow(expected["flow"])
    site.flows = {lb.COMB_FLOW: site.flow}
    if expected.get("flow_seq"):
        site.flows[lb.SEQ_FLOW] = as_flow(expected["flow_seq"])
    site.ppa_identity = lb.ppa_identity()          # score/ppa_pins.json: a repository file, no liberty needed
    site.a7_identity = lb.asap7_identity()          # score/ppa_pins_asap7.json: likewise
    site.pnr_identity = lb.asap7pnr_identity()       # score/pnr/pins.json: the routed course's pins
    if not offline:
        for name, want in site.flows.items():
            now = lb.current_flow(SVGOLF, name)
            bad = sorted(k for k, v in want.items() if now.get(k) is None or now[k] != v)
            if bad:
                raise BuildError(f"the machine's {'clocked ' if name == lb.SEQ_FLOW else ''}scoring flow differs from "
                                 f"the pin in tests/expected.json{' (`flow_seq`)' if name == lb.SEQ_FLOW else ''} on "
                                 + ", ".join(f"{k} ({now.get(k)!r} here)" for k in bad)
                                 + "; build with --offline to skip this check")
    loaded = lb.load_records(os.path.join(SVGOLF, "leaderboard", "data"))
    records = lb.good_records(loaded, warn=site.warn)
    load_writeups(site, records)
    site.abc_scripts = abc_scripts(site)
    site.reference_designs = reference_designs()
    listing = site.config["tasks"]                 # (task names may start with `_`: `_example`)
    tasks_dir = os.path.join(SVGOLF, "tasks")
    on_disk = lb.all_task_names(tasks_dir)
    # the exploration tasks (no statement yet): pages of their own kind (explorepage.py), never among `tasks`
    exploring = lbx.task_names(tasks_dir)
    xlisting = site.config.get("explore_tasks") or {}
    gone = sorted(set(xlisting) - set(exploring))
    if gone:
        raise BuildError(f"config.json `explore_tasks` lists tasks that are not exploration tasks: {', '.join(gone)}")
    site.explore_tasks = explorepage.collect(site, lbx, [n for n in xlisting] + [n for n in exploring if n not in xlisting],
                                             tasks_dir, xlisting, BuildError)
    unknown = sorted(set(listing) - set(on_disk))
    if unknown:
        raise BuildError(f"config.json lists tasks that do not exist: {', '.join(unknown)}")
    order = {name: k for k, name in enumerate(listing)}
    out = []
    for name in sorted(on_disk, key=lambda n: (order.get(n, len(order)), n)):
        how = listing.get(name)
        if how is None:
            site.warn(f"task {name} is not in config.json `tasks`: hidden")
            how = "hidden"
        if how not in ("tutorial", "listed", "preview", "hidden"):
            raise BuildError(f"config.json: task {name}: listing {how!r} is not tutorial, listed, preview or hidden")
        if how == "hidden":
            continue
        out.append(collect_task(site, name, lb.load_task(tasks_dir, name), how, expected, records))
    listed = [t for t in out if t.listing == "listed"] + [t for t in out if t.listing == "preview"]
    for k, t in enumerate(listed, 1):
        t.number = f"{k:02d}"
    for t in out:
        site.task_pages[f"{t.dir}/README.md"] = t.page
        site.task_pages[t.spec] = t.page + "#spec"
        if t.props:
            site.task_pages[t.props.file] = properties_page(t)
    return out


WRITEUPS = "svgolf/leaderboard/writeups"          # the records' writeups (leaderboard.py WRITEUPS_DIR)
WRITEUPS_ANCHOR = "writeups"                      # README.md's "### Writeups" on the rules page: how to write one
FIGURES_ANCHOR = "figures-in-a-writeup"           # README.md's "#### Figures in a writeup": how the site draws them


def load_writeups(site, records):
    """The records' writeups (decided 2026-11-13, the owner's UI feedback items 3 and 6; HTML since 2026-11-16):
    {record_hash: (title, the body as HTML)} in `site.writeups`, each file checked as `leaderboard.py verify` checks
    it (`lb.writeup_problems`: a bad one fails the build, which a pull request's check would have refused) and
    rendered safely (site/writeup.py: the HTML through site/safehtml.py's allowlists, refused rather than stripped,
    and the page written from the checked tree). A writeup that names no record is not shown: a warning (fatal under
    --strict). Its generated figures (decided 2026-11-16) must be drawn from its record's design file, and their
    captions link how figures are made."""
    site.writeups = {}
    hashes = {r["record_hash"] for r in records}
    by_hash = {r["record_hash"]: r for r in records}
    site.records_by_hash = by_hash
    d = repo_file(WRITEUPS)
    if not os.path.isdir(d):
        return
    for name in sorted(os.listdir(d)):
        if name == lb.WRITEUP_TEMPLATE or name.startswith("."):
            continue
        data = read_bytes(f"{WRITEUPS}/{name}")
        m = lb.WRITEUP_NAME_RE.fullmatch(name)
        if m and m.group(1) not in hashes:
            site.warn(f"{WRITEUPS}/{name}: names no record of the board: not shown")
            continue
        problems = lb.writeup_problems(name, data, hashes)
        if problems:
            raise BuildError(f"{WRITEUPS}/{name}: " + "; ".join(problems))
        rec = by_hash[m.group(1)]
        here = f"tasks/{rec['task']}/records/{rec['record_hash']}.html"
        try:
            title, body = writeup.render(data.decode("utf-8"), source=f"{WRITEUPS}/{name}", highlight=_md_highlight,
                                         design_sha256=rec["files"]["sv"]["sha256"],
                                         rules_href=rel_link(here, f"rules.html#{FIGURES_ANCHOR}"),
                                         resolve_link=writeup_links(site, rec, here, by_hash))
        except ValueError as e:                   # safehtml.HtmlError: the file, the line and what was refused
            raise BuildError(str(e)) from None
        site.writeups[m.group(1)] = (title, body)


RECORD_PAGE_RE = re.compile(r"tasks/([^/]+)/records/([0-9a-f]{64})\.html")
TASK_REFERENCE_RE = re.compile(r"tasks/[^/]+/reference/[^/]+\.(?:sv|lean)")


def repo_html(site, repo, label_html):
    """`label_html` linked to the repository file `repo` the site's way (`repo_link`), or, while the site has no
    public repository address, shown as md.py shows such a link: `<span class="unlinked">` naming the file."""
    href = repo_link(site.config.get("repo_url"), repo)
    if href is None:
        site.unlinked.add(repo)
        return f'<span class="unlinked" title="{esc(shown_path(repo))}">{label_html}</span>'
    return page.link(href, label_html)


def record_link_html(here, rec, other, label_html):
    """A link from the page of `rec` to the page of record `other`; when `other` was submitted after `rec`, the link
    carries writeup.BOARD_SINCE and "(on the board since <date>)" follows it (decided 2026-11-23: a page names a later
    record only so, never as a predecessor)."""
    href = rel_link(here, f"tasks/{other['task']}/records/{other['record_hash']}.html")
    later = other["submitted_at"][:10] > rec["submitted_at"][:10]
    if not later:
        return page.link(href, label_html)
    return (page.link(href, label_html, cls=writeup.BOARD_SINCE)
            + esc(writeup.board_since_text(other["submitted_at"][:10])))


def writeup_links(site, rec, here, by_hash):
    """The resolver of a writeup's relative links (writeup.render's `resolve_link`; decided 2026-11-23, the owner's
    feedback on the best mul record's writeup: a writeup links the designs and records it names, and shows a record
    submitted after its own only as "on the board since <date>"). Another record's page (`<record_hash>.html`, the
    full hash) is kept, with writeup.BOARD_SINCE when that record is later (`rec` None: a baseline's writeup, which
    has no date, links every record plainly); a reference design's file
    (`../reference/<stem>.sv` or `.lean`, as the task's directory has it) links the file in the repository
    (`repo_html`'s rule: a `writeup.Link` without `href` while there is no public address); any other relative path
    is kept, and check_links checks that it names an output file. A record page or a repository file that does not
    exist is refused (ValueError)."""
    def resolve(href):
        path, _, frag = href.partition("#")
        target = posixpath.normpath(posixpath.join(posixpath.dirname(here), path)) if path else here
        m = RECORD_PAGE_RE.fullmatch(target)
        if m:
            other = by_hash.get(m.group(2))
            if other is None or other["task"] != m.group(1):
                raise ValueError("names no record's page (a record's page is <record_hash>.html, its full hash)")
            if rec is None:                       # a baseline's writeup: no date of its own to compare with
                return writeup.Link(href)
            mine, theirs = rec["submitted_at"][:10], other["submitted_at"][:10]
            return writeup.Link(href, later=theirs if theirs > mine else None)
        if TASK_REFERENCE_RE.fullmatch(target):
            repo = f"svgolf/{target}"
            if not os.path.isfile(repo_file(repo)):
                raise ValueError(f"names no file of the repository ({shown_path(repo)})")
            url = repo_link(site.config.get("repo_url"), repo)
            if url is None:
                site.unlinked.add(repo)
                return writeup.Link(None, title=shown_path(repo))
            return writeup.Link(url + ("#" + frag if frag else ""))
        return writeup.Link(href)
    return resolve


# player-written text on a record page (its notes, its assisted-by entries): what it names is linked as the page is
# written (decided 2026-11-23), since the record's fields are never edited (that would change its hash)
_HASH_RE = re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{12,64}(?![0-9A-Za-z])")
_PAR_PHRASE_RE = re.compile(r"(?:\b[Tt]he (?:[\w-]+ ){0,3}|^)[Rr]eference\b(?! variant)|\bpar's design\b")


def linked_text(site, t, rec, text, here, *, names=True):
    """`text` escaped, with what it names linked: a record hash (12 to 64 hex digits, a prefix of one record's hash
    but this one's, or of the hash of the record one record replaced, `remade.from_record`) links that record's page
    (`record_link_html`: marked when it is later); with `names`, a reference
    design of the task (its stem, alone or with .sv or .lean) links par's page when it is par's design, else the file
    in the repository (`repo_html`), and, in a text that names no reference design, its first "the ... reference"
    (or a leading "reference", as in "reference architecture with ...") or "par's design" links par's page."""
    by_hash = getattr(site, "records_by_hash", {})
    pats = [("hash", _HASH_RE.pattern)]
    stems = {}
    if names:
        ref_dir = repo_file(f"{t.dir}/reference")
        if os.path.isdir(ref_dir):
            for f in sorted(os.listdir(ref_dir)):
                if f.endswith(".sv"):
                    stems[f[:-3]] = sha256(read_bytes(f"{t.dir}/reference/{f}"))
        if stems:
            alts = "|".join(re.escape(x) for x in sorted(stems, key=len, reverse=True))
            pats.append(("stem", rf"(?<![\w.-])(?:{alts})(?:\.sv|\.lean)?(?![\w-])"))
    rx = re.compile("|".join(f"(?P<{k}>{p})" for k, p in pats))
    par_page = reference_page(t, t.par) if t.par else None
    par_rec = by_hash.get((t.par or {}).get("record_hash") or "")

    def par_html(label_html):
        if par_rec is not None:
            return record_link_html(here, rec, par_rec, label_html)
        return page.link(rel_link(here, par_page), label_html) if par_page else label_html
    out, at, named = [], 0, False
    for m in rx.finditer(text):
        tok = m.group(0)
        if m.lastgroup == "hash":
            hit = [h for h in by_hash if h.startswith(tok) and h != rec["record_hash"]]
            if not hit:
                # a record that has since been re-made (`remade.from_record`, decided 2026-11-24 when every record
                # was measured again): the hash the player wrote links the record that replaced it
                hit = [h for h, r in by_hash.items() if h != rec["record_hash"]
                       and str((r.get(lb.REMADE_KEY) or {}).get("from_record", "")).startswith(tok)]
            if len(hit) != 1:
                continue
            html_ = record_link_html(here, rec, by_hash[hit[0]], esc(tok))
        else:
            stem, ext = (tok[:-5], ".lean") if tok.endswith(".lean") else ((tok[:-3], ".sv") if tok.endswith(".sv")
                                                                           else (tok, ".sv"))
            if stem == rec["files"]["sv"]["name"][:-3] or stems[stem] == rec["files"]["sv"]["sha256"]:
                continue                                     # the record's own design
            named = True
            if t.par and stems[stem] == t.par["sha256"] and ext == ".sv":
                html_ = par_html(esc(tok))
            else:
                html_ = repo_html(site, f"{t.dir}/reference/{stem}{ext}", esc(tok))
        out += [esc(text[at:m.start()]), html_]
        at = m.end()
    out.append(esc(text[at:]))
    html_ = "".join(out)
    if names and not named and t.par and rec["player"] != site.config["reference_player"]:
        m = _PAR_PHRASE_RE.search(html_)
        # (the phrase holds no markup and no character `esc` changes but the apostrophe, written &#x27;)
        m = m or re.search(r"\bpar&#x27;s design\b", html_)
        if m and "<" not in html_[:m.start()].rsplit(">", 1)[-1]:
            html_ = html_[:m.start()] + par_html(m.group(0)) + html_[m.end():]
    if html_ != esc(text):
        # what the player wrote stays exempt from the internal markers as a whole (check_denylist's `player_text`,
        # which removes each such text in its forms), here in its linked form
        site.player_text.add(html_)
    return html_


def remade_rows(rec):
    """The record card's "re-made" row of a record `leaderboard.py remake` made (decided 2026-11-16): when, whose
    proof, that the scores are carried and from which record, and why; [] for any other record."""
    m = rec.get(lb.REMADE_KEY)
    if not isinstance(m, dict):
        return []
    whose = ("the player's proof, checked again unchanged" if m.get("proof") == "original" else
             "the proof is the maintainers' port of the player's to the current checker (the design is the "
             "player's, byte for byte)")
    old = code(str(m.get('from_record', ''))[:12])
    scores = (f"the scores are measured again on the rating build (the scoring flow changed), replacing record {old}"
              if m.get("scores") == "measured" else
              f"the scores are carried from record {old} (the same design under the same scoring flow)")
    return [("re-made", f"{esc(m.get('date', ''))}: {whose}; {scores}. {esc(m.get('reason', ''))}")]


BASELINE_WRITEUPS = f"{CONTENT}/baselines"     # a baseline's writeup: content/baselines/<task>/<stem>.html


def baseline_writeup(site, t, b, here, sha):
    """A baseline's writeup (decided 2026-12-01, the owner of yosys_mul's page: "The writeup should talk about what
    kind of multiplier this actually is"): content/baselines/<task>/<stem>.html, the maintainers' text about a
    comparison design, held to a record's writeup rules: its form (lb.writeup_text_problems: the title line, the
    characters, the denylist), its numbers (lb.writeup_number_problems: every score number a measurement the tree
    holds) and the site's renderer (site/writeup.py: the HTML through the allowlists, the formulas, a generated figure
    drawn from the baseline's own design file `sha`, the links to records and reference files resolved). (title, body
    HTML, source) or None without one; BuildError for a writeup the rules refuse."""
    src = f"{BASELINE_WRITEUPS}/{t.name}/{b['stem']}.html"
    if not os.path.isfile(repo_file(src)):
        return None
    data = read_bytes(src)
    problems = lb.writeup_text_problems(data, lb.site_denylist())
    if not problems:
        if getattr(site, "measurements", None) is None:
            site.measurements = lb.tree_measurements()
        problems = lb.writeup_number_problems(data.decode("utf-8"), site.measurements)
    if problems:
        raise BuildError(f"{src}: " + "; ".join(problems))
    try:
        title, body = writeup.render(data.decode("utf-8"), source=src, highlight=_md_highlight, design_sha256=sha,
                                     rules_href=rel_link(here, f"rules.html#{FIGURES_ANCHOR}"),
                                     resolve_link=writeup_links(site, None, here, site.records_by_hash))
    except ValueError as e:                       # safehtml.HtmlError: the file, the line and what was refused
        raise BuildError(str(e)) from None
    return title, body, src


def record_title(site, rec):
    """A record's short title: its writeup's, else its design file's stem (`writeup.fallback_title`)."""
    w = getattr(site, "writeups", {}).get(rec["record_hash"])
    return w[0] if w else writeup.fallback_title(rec["files"]["sv"]["name"])


# a sentence ends at `.`, `!` or `?` right after a word (not " . ", a dot product), before a capital or an opening mark
_SENTENCE_END_RE = re.compile(r"(?<=\S[.!?])\s+(?=[A-Z(\"'`])")
NOTE_MORE = "the whole note"                      # the disclosure's summary on a record page
# A record whose note's first sentence names an architecture the design does not have at the scored size: its notes
# row leads with the maintainers' words instead, marked as theirs, and the whole note stays under the fold (decided
# 2026-11-25: the owner agreed to re-label record 2ca5fe4fe656, which stores the seven Strassen products only at N = 2
# and is the shift-register multiply-accumulate schedule at every other N, as what it is at the scored size; its title
# is its writeup's). Site text only: the record and its design file are unchanged.
NOTE_LEADS = {
    "2ca5fe4fe656cebf452cf12fcbcc8eab490e9a3d0bc5560a1275b2b6a4c54942":
        "At the scored size, N = 4, a schoolbook multiply-accumulate schedule; its seven-product (Strassen) tile "
        "applies only at N = 2.",
}
NOTE_LEAD_MARK = "(the maintainers' summary; the record's note is below)"


def note_parts(text):
    """(the first sentence, the rest) of a record's note (`_SENTENCE_END_RE`); the rest is "" for a note of one
    sentence. Pure."""
    parts = _SENTENCE_END_RE.split((text or "").strip(), maxsplit=1)
    return parts[0], (parts[1] if len(parts) > 1 else "")


def notes_html(site, t, rec, here):
    """The record page's notes row (decided 2026-11-25; the owner, of a record page with a note of about 2000 characters
    and no writeup: "That could probably be moved"): when the record has a writeup, its note's first sentence and a link
    to the Writeup tab, the whole note folded under them (records are append-only and the notes are part of the hash,
    so the note itself stays); without a writeup, the whole note, as before. Player text, linked as `linked_text`
    links it."""
    notes = (rec.get("notes") or "").strip()
    if not notes:
        return '<span class="muted">none</span>'
    if rec["record_hash"] not in getattr(site, "writeups", {}):
        return linked_text(site, t, rec, notes, here)
    first, rest = note_parts(notes)
    more = ' <span class="note-more">More in ' + page.link("#writeup", "the writeup") + ".</span>"
    if rec["record_hash"] in NOTE_LEADS:
        lead = (f'{esc(NOTE_LEADS[rec["record_hash"]])} <span class="note-lead-mark">{esc(NOTE_LEAD_MARK)}</span>'
                + more)
        return lead + page.details(esc(NOTE_MORE), f'<p class="note-full">{linked_text(site, t, rec, notes, here)}'
                                   "</p>", cls="reveal note-whole")
    lead = linked_text(site, t, rec, first, here) + more
    if not rest:
        return lead
    return lead + page.details(esc(NOTE_MORE), f'<p class="note-full">{linked_text(site, t, rec, notes, here)}</p>',
                               cls="reveal note-whole")


# ---------------------------------------------------------------------------
# task pages
# ---------------------------------------------------------------------------

def compact_ge(mge):
    """An area for a big number: GE without trailing zeros ('112', '127.658')."""
    s = lb.fmt_ge(mge)
    return s.rstrip("0").rstrip(".") if "." in s else s


# The tutorial is shown as a tutorial (2026-11-12; display only: the slug `_example` stays, as its directory, its
# page's path and every command name it): its page is headed "Tutorial: <title>" (`page_title`), with no task-id chip
# and no number, its crumbs say "tutorial", and its home card has TUTORIAL_MARK where a listed task has its number
TUTORIAL_MARK = "start here"


def tutorial_title(title):
    """'Tutorial: ' and the title, its first word in lower case unless the word is an acronym: 'Bitwise AND' becomes
    'Tutorial: bitwise AND', 'AES S-box' 'Tutorial: AES S-box'."""
    first, sep, rest = title.partition(" ")
    if first[1:].islower():
        first = first[0].lower() + first[1:]
    return f"Tutorial: {first}{sep}{rest}"


def page_title(t):
    """A task's title as its page heads it (the h1's text and the <title>): the tutorial's `tutorial_title`, any other
    task's own."""
    return tutorial_title(t.title) if t.listing == "tutorial" else t.title


def task_word(t):
    """How a page's crumbs and titles name its task: the tutorial "tutorial" (decided 2026-11-12: a visitor sees the
    tutorial called one on its every page; the slug stays in paths and commands), any other task its name."""
    return "tutorial" if t.listing == "tutorial" else t.name


def task_ref_html(t):
    """A task named in a sentence: "the tutorial", or the task's name as code."""
    return "the tutorial" if t.listing == "tutorial" else code(t.name)


def status_badge(task, listing=None, open_=False):
    """The badge of a task whose statement and checker are final (status `ready`), worded by the repository's state
    (decided 2026-11-11): "open for submissions" when a record can be handed in (`open_`: `submissions_open`, the
    public repository named and both programs of the route in the tree); else "ready to play", as How to submit
    says. Else the task's status; a preview's says that it is not ranked."""
    if listing == "preview":
        return page.badge("preview: not ranked", "draft")
    if task.get("status") == "ready":
        return page.badge("open for submissions" if open_ else "ready to play", "open")
    return page.badge(task.get("status", "unknown"), "draft")


def file_links(here, base, exts):
    """Download links to `base` + each extension, labelled by the extension."""
    return " ".join(page.link(rel_link(here, base + ext), ext) for ext in exts)


def players(n):
    return f"{n} player" + ("" if n == 1 else "s")


# ---------------------------------------------------------------------------
# the designs a task page compares, and the combined score
# ---------------------------------------------------------------------------

KIND_TEXT = {"record": "submission", "reference": "par design", "baseline": "proved baseline"}
# a baseline with an operator the task bans: proved with the task's operator banlist lifted (check.py --lift-banlist),
# which still rejects it, so it can never be ranked (decided 2026-11-12)
BANNED_TEXT = "proved baseline with a banned operator (not rankable)"


def kind_name(kind, banned):
    """The words for a design's kind on the charts: the legend's states (par design: par's, with every proof of it;
    proved baseline with a banned operator (not rankable)) and a player's submission."""
    return BANNED_TEXT if kind == "baseline" and banned else KIND_TEXT[kind]


def measured_at_scored(t, ref, kind="reference"):
    """A reference's (or with `kind` "baseline", a baseline's) sky130 columns at the scoring point from
    score/measured/<task>.json (score/points.py: the same pinned flow, equal to the goldens bit for bit where both
    exist, score/test_points.py), in Sky130's form; or None. For a reference with neither a golden nor a comparable
    record of its own, and a baseline with no golden."""
    if not t.measured:
        return None
    e = next((e for e in t.measured["designs"] if e["kind"] == kind and e["name"] == ref["stem"]
              and e["sha256"] == ref["sha256"]), None)
    r = (e or {}).get("at", {}).get(t.point_key)
    if not r or r.get("time_ps") is None:
        return None
    return {"area_e4um2": r["area_e4um2"], "delay_ps": r["time_ps"], "cells": r.get("cells"), "area_mge": r["area_mge"],
            "depth": r["depth"]}


REFERENCE_DATES = f"{CONTENT}/reference_dates.json"   # when each reference joined its task (gen_reference_dates.py)


def reference_date(t, ref, rec):
    """When a proved reference joined its task (UTC, to the second): `REFERENCE_DATES`, which keeps
    the dates a fresh-history copy of the repository no longer has; else the date of the last commit
    that changed its design, else its own record's submission date."""
    if not hasattr(reference_date, "table"):
        try:
            reference_date.table = json.loads(read_text(REFERENCE_DATES))
        except FileNotFoundError:
            reference_date.table = {}
    return (reference_date.table.get(t.name, {}).get(ref["stem"]) or metrics.commit_date(repo_file(ref["sv"]))
            or (rec or {}).get("submitted_at"))


def task_designs(site, t):
    """Every design the task page compares, one dict each: the proved references, the players'
    ranked records and the baselines that have a score at the scoring point. Keys: id (unique on
    the page), kind (reference | record | baseline), stem (a reference's or baseline's name), name,
    sha (of the design file), date (a record's submission date; a reference's is when it joined its
    task, `reference_date`; a baseline has none), href (where
    its mark links: a record's page, a reference's or baseline's row on the page), banned, layer (a
    record's Pareto layer of (sky130 area, time), an exploration column), m (its metrics, `metrics.design_metrics`: the sky130
    columns of its golden, else of its own comparable record, else for a reference or a baseline its measured numbers at
    the scoring point, `measured_at_scored`) and
    exact (its combined score as an exact integer, or None without a sky130 weighing). `par` is set
    by `collect_task` once par is known."""
    sky = site.sky130()
    out = []
    for ref in t.refs:
        s = ref["score"]
        if not s:
            continue
        rec = next((r for r in t.ref_records if r["record_hash"] == ref["record_hash"]), None)
        gold = sky.of_file(t.name, t.point, repo_file(ref["sv"]))
        # no golden: the sky130 columns of the reference's own record, when they are comparable (the
        # current flow, point, sky130 identity and the task's input drive: leaderboard.py's rule). A second proof of
        # par's design has no record of its own: its design file's numbers are those of the record of the same file
        # (the score reads the design file alone; decided 2026-11-17: the tutorial's band_tactics, the pair its
        # walk-through copies, showed a dash at the scoring point where band, the same file, has numbers)
        weighed = rec or next((r for r in t.ref_records if r["files"]["sv"]["sha256"] == ref["sha256"]), None)
        own = (weighed.get("ppa") if gold is None and weighed is not None and not lb.unranked_reason(
            weighed, t.task, flow=t.flow, identity=site.ppa_identity, input_drive=t.drive, statement=t.statement)
               else None)
        if gold is None and own is None:
            gold = measured_at_scored(t, ref)
        m, exact = metrics.design_metrics(s, sky=gold, ppa=own,
                                          energy=sky.energy_of(t.name, ref["stem"], t.point_key),
                                          proof_lines=ref["proof_lines"])
        dest = reference_page(t, ref)
        title = record_title(site, rec) if rec is not None and rec["record_hash"] in site.writeups else None
        out.append({"id": f"reference/{ref['stem']}", "kind": "reference", "stem": ref["stem"], "name": ref["stem"],
                    "title": title,
                    "sha": ref["sha256"], "date": reference_date(t, ref, rec),
                    "href": rel_link(t.page, dest) if dest else None, "banned": False, "m": m, "exact": exact,
                    "par": False, "player": None})
    for r in t.ranked():
        rec = next(x for x in t.player_records if x["record_hash"] == r["record_hash"])
        m, exact = metrics.design_metrics(rec["score"], ppa=rec.get("ppa"), proof_lines=r["proof_lines"],
                                          sky=sky.of_rtlil(t.name, t.point, rec["score"].get("rtlil_sha256")))
        out.append({"id": r["record_hash"], "kind": "record", "stem": None, "name": r["player"],
                    "title": record_title(site, rec),
                    "sha": rec["files"]["sv"]["sha256"], "date": r["submitted_at"], "layer": r["layer"],
                    "href": f"records/{r['record_hash']}.html", "banned": False, "m": m, "exact": exact,
                    "par": False, "light": r.get("postsynth") == "light", "player": r["player"]})
    for b in t.baselines:
        if not b["score"]:
            continue
        sha = sha256(read_bytes(b["sv"]))
        gold = sky.of_file(t.name, t.point, repo_file(b["sv"]))
        if gold is None:                    # no golden: its measured numbers at the scoring point (the same flow)
            gold = measured_at_scored(t, {"stem": b["stem"], "sha256": sha}, kind="baseline")
        m, exact = metrics.design_metrics(b["score"], sky=gold, energy=sky.energy_of(t.name, b["stem"], t.point_key),
                                          proof_lines=b["proof_lines"])
        out.append({"id": f"baseline/{b['stem']}", "kind": "baseline", "stem": b["stem"], "name": b["stem"],
                    "sha": sha, "date": None, "href": rel_link(t.page, baseline_page(t, b)),
                    "banned": b["banned"], "m": m, "exact": exact, "par": False, "player": None})
    # a design file shared by two entries (a second proof of a reference) has one energy figure
    energy = {}
    for d in out:
        for k in ("energy_fj", "energy_cycle_fj", "leakage_nw"):
            if k in d["m"]:
                energy.setdefault(d["sha"], {}).setdefault(k, d["m"][k])
    for d in out:
        for k, v in energy.get(d["sha"], {}).items():
            d["m"].setdefault(k, v)
    return out


LIBRARY_FREE = ("area_ge", "depth", "gates", "ffs", "proof_lines")   # a design's numbers that no library changes


def asap7_gaps(site, t, table, expected):
    """A design the task's pages show at the scoring point (a record, the reference player's too, a proved reference
    or a baseline with a score there) without a bound entry in leaderboard/asap7/<task>.json, or an entry for a design
    the task no longer has: a warning, fatal under --strict, so that a publish build never ships a partial ASAP7 view
    (the view itself then says "not ranked" or "–", and never shows a sky130 number in its place). The check is
    `leaderboard.py asap7`'s own (`asap7_designs`, `asap7_check`, offline); a new or re-seeded record needs
    `leaderboard.py asap7 --write`."""
    designs = lb.asap7_designs(t.task, t.records, expected)
    if not designs:
        return
    where = f"leaderboard/asap7/{t.name}.json"
    if table is None:
        if not os.path.isfile(lb.asap7_path(t.name, lb.ASAP7_DIR)):   # a file there but bad: load_asap7 said why
            site.warn(f"{t.name}: no {where}: the ASAP7 view shows no numbers for this task "
                      "(`leaderboard.py asap7 --write` measures them)")
        return
    fails, _notes = lb.asap7_check(t.task, table, designs, identity=site.a7_identity, flow=t.flow)
    for f in fails:
        site.warn(f"{t.name}: {where}: {f}: the ASAP7 view is partial (`leaderboard.py asap7 --write`)")


def pnr_metrics(m0, e):
    """A design's metrics on the routed course, and its exact routed score (1e-5 µm² × ps), or None: the numbers no
    library changes (LIBRARY_FREE) from `m0`, and the area, time (and a clocked design's period and cycles) of `e`, its
    BOUND entry in leaderboard/asap7pnr/<task>.json (its scoring run, `v_owner`; None: no routed numbers)."""
    m = {k: m0[k] for k in LIBRARY_FREE if k in m0}
    if e is None:
        return m, None
    vo = e["scores"]["v_owner"]
    exact = combined.exact(vo["area_e5um2"], vo["time_ps"])
    m.update(area_um2=vo["area_e5um2"] / 100000, time_ps=vo["time_ps"])
    if e["cycles"] is not None:
        run = next(r for r in e["runs"] if r["role"] == "scoring")
        m.update(period_ps=run["delay_ps"], cycles=e["cycles"])
    m["adp"] = combined.um2ns(exact, COURSE2)
    return m, exact


def pnr_of(site, t, sha, rec=None):
    """(status, reason, entry) of the design file `sha` on the routed course (leaderboard.py `asap7pnr_status`, under
    the pins and the task's scoring point); a record's ASAP7 view entry must also be bound to the record itself."""
    if rec is not None:
        a7 = lb.asap7_entry(t.a7_table, sha)
        if a7 is not None and lb.asap7_binding_problems(a7, rec):
            return "unbound", "unbound: its ASAP7 netlist is not this record's", None
    return lb.asap7pnr_status(t.pnr_table, t.a7_table, sha, task=t.task, pins=site.pnr_identity)


def asap7pnr_state(site, t, expected):
    """The task on the routed course (VIEW_ATTRS; `Task.view`), computed from the repository at build time like
    sky130's: the boards are leaderboard.py's (`build_board` with pdk "asap7pnr": a record ranks once its routed entry is
    bound, `asap7pnr_columns`), the designs are `task_designs`' with their routed numbers (a reference's and a baseline's
    entry found by its file's sha256 and bound through the ASAP7 view, `pnr_of`), each design without a bound entry
    keeping its reason (`why`: no number is shown for it), par is the same design as sky130's (leaderboard/par.json)
    when it has routed numbers (decided 2026-11-12: par is one design), and the explorer has the scoring point only
    (the course runs there alone: no scaling lines). Gaps (`asap7pnr_gaps`): a design not routed yet is a note, a
    failed, stale or unbound one a warning (fatal under --strict)."""
    a7 = t.a7_table = lb.load_asap7(t.name, warn=site.warn)
    stale = None if a7 is None else lb.asap7_table_mismatch(a7, t.task, identity=site.a7_identity, flow=t.flow)
    if stale:
        site.warn(f"{t.name}: leaderboard/asap7/{t.name}.json: {stale}: the routed course has no ASAP7 netlists to bind "
                  "this task's results to (`leaderboard.py asap7 --write`)")
        a7 = t.a7_table = None
    asap7_gaps(site, t, a7, expected)
    pnr = t.pnr_table = lb.load_asap7pnr(t.name, warn=site.warn)
    asap7pnr_gaps(site, t, a7, pnr, expected)
    kw = dict(flow=t.flow, statement=t.statement, pdk=COURSE2, asap7=a7, asap7_identity=site.a7_identity,
              asap7pnr=pnr, pnr_identity=site.pnr_identity)
    board = lb.build_board(t.task, t.player_records, **kw)
    full_board = lb.build_board(t.task, t.records, **kw)
    sky = {d["id"]: d for d in t.designs}

    def routed(d, sha, rec=None):
        status, why, e = pnr_of(site, t, sha, rec)
        m, exact = pnr_metrics(d["m"], e if status == "bound" else None)
        return dict(d, m=m, exact=exact, par=False, why=why if status != "bound" else None,
                    a0=a0_of(d, lb.asap7_entry(a7, sha)))
    out = []
    for ref in t.refs:
        d = sky.get(f"reference/{ref['stem']}")
        if d is not None:
            out.append(routed(d, ref["sha256"]))
    recs = {r["record_hash"]: r for r in t.player_records}
    for r in board["frontier"] + board["dominated"]:
        rec = recs[r["record_hash"]]
        m0, _ = metrics.design_metrics(rec["score"], proof_lines=r["proof_lines"])
        d = {"id": r["record_hash"], "kind": "record", "stem": None, "name": r["player"],
             "title": record_title(site, rec),
             "sha": rec["files"]["sv"]["sha256"], "date": r["submitted_at"], "layer": r["layer"],
             "href": f"records/{r['record_hash']}.html", "banned": False, "m": m0, "exact": None,
             "par": False, "light": r.get("postsynth") == "light", "player": r["player"]}
        out.append(routed(d, d["sha"], rec))
    for b in t.baselines:
        d = sky.get(f"baseline/{b['stem']}")
        if d is not None:
            out.append(routed(d, d["sha"]))
    exact = {d["stem"]: d["exact"] for d in out if d["kind"] == "reference"}
    # par: sky130's par design (a preview has none in either view), when it has routed numbers
    par = t.par if t.par and exact.get(t.par["stem"]) is not None else None
    for d in out:
        d["par"] = bool(par) and d["kind"] == "reference" and d["stem"] == par["stem"]
    view = {"key": t.point_key, "short": point_text(t.point), "full": point_text(t.point), "x": None, "scored": True,
            "designs": out}
    return {"pdk": COURSE2, "designs": out, "board": board, "full_board": full_board, "par": par, "views": [view],
            "lines": []}


def a0_of(d, e):
    """The cells-only ASAP7 numbers of a design (its ASAP7 view entry `e`, A0′, no wires), the routed course's extra
    column: {area_um2, time_ps, adp, exact}, or None."""
    if e is None:
        return None
    exact = combined.exact(e["area_e5um2"], e["time_ps"])
    return {"area_um2": e["area_e5um2"] / 100000, "time_ps": e["time_ps"], "exact": exact,
            "adp": combined.um2ns(exact, "asap7")}


def asap7pnr_gaps(site, t, a7, pnr, expected):
    """The routed course's state for every design its pages may show (the ASAP7 view's design set, `asap7_designs`):
    leaderboard.py's own check (`asap7pnr_check`, offline). A design not routed yet is a NOTE (the course is filled after
    the record: the page says "not routed yet"); a failed, stale or unbound one, or a picture that is not its file, is a
    warning, fatal under --strict (the page shows no number for it either way)."""
    designs = lb.asap7_designs(t.task, t.records, expected)
    if not designs:
        return
    fails, notes, _by = lb.asap7pnr_check(t.task, a7, pnr, designs, pins=site.pnr_identity)
    for f in fails:
        site.warn(f"{t.name}: leaderboard/asap7pnr/{t.name}.json: {f}")
    for n in notes:
        site.notes.append(f"{t.name}: routed course: {n}")


MEASURED = "measured, not ranked"
DESIGN_ORDER = {"reference": 0, "baseline": 1, "record": 2}


SIZES = "svgolf/leaderboard/sizes"               # `leaderboard.py sizes --write` (leaderboard/sizes.py), svgolf-sizes/1
SIZES_ANCHOR = "other-sizes"                     # README.md's "### Other sizes" (rules.html)
SKY130_SIZES_ONLY = "other sizes are measured on sky130 only"


def load_sizes(site, t):
    """leaderboard/sizes/<task>.json: every record's design file of the task (the players' and par's) synthesized by
    the pinned scoring flow at the sizes of leaderboard/sizes.json (README "Other sizes"), MEASURED, NOT RANKED; the
    file `leaderboard.py sizes --write` writes (leaderboard/sizes.py, schema svgolf-sizes/1), read as it is: the one
    loader of it, its shape checked by `leaderboard.py sizes` (tests/run.py). None without the file (aes_sbox has no
    size parameter), or when it was measured under other pins than the page's (the flow of the task's kind, the sky130
    identity with the task's input drive, the ASAP7 view's identity, the limits: the generator's own `stale_keys`):
    then a warning, fatal under --strict, and no other size is drawn. A record added since the last `--write` has no
    entry: it is drawn at the scoring size only."""
    rel = f"{SIZES}/{t.name}.json"
    if not os.path.isfile(repo_file(rel)):
        return None
    try:
        data = json.loads(read_text(rel))
    except ValueError as e:
        raise BuildError(f"{rel}: not JSON: {e}")
    sz = lb._load_sizes()
    if not (isinstance(data, dict) and data.get("schema") == sz.SCHEMA and data.get("task") == t.name
            and isinstance(data.get("sizes"), list) and isinstance(data.get("designs"), list)):
        raise BuildError(f"{rel}: not a {sz.SCHEMA} file of {t.name} (`leaderboard.py sizes --write` writes it)")
    if data.get("scored") != t.point_key:
        site.warn(f"{t.name}: {rel} has another scoring size ({data.get('scored')}) than the task ({t.point_key}): its "
                  f"sizes are not drawn (`leaderboard.py sizes --write --task {t.name}`)")
        return None
    now = {"flow": dict(t.flow, flow=lb.task_flow(t.task)), "sky130": dict(site.ppa_identity or {}, input_drive=t.drive),
           "asap7": site.a7_identity, "limits": sz.limits_of(sz.load_json(sz.CONFIG))}
    stale = sz.stale_keys(data.get("pins"), now)
    if stale:
        site.warn(f"{t.name}: {rel} was measured under other pins than now ({', '.join(stale)} differ): its sizes are "
                  f"not drawn (`leaderboard.py sizes --write --task {t.name}`)")
        return None
    return data


def size_points(t):
    """The sizes the task's designs are drawn at: the sizes file's (`load_sizes`, in its order: by the parameters in
    task.json's order), then any point of score/measured/<task>.json it lacks (the references and baselines that are no
    record); each {key, params, label (a name, 'binary16', or None), x (score/measured's scaling value, or None)}."""
    out, seen = [], set()
    for p in (t.sizes or {}).get("sizes", []):
        out.append({"key": p["key"], "params": p["params"], "label": p.get("label"), "x": None})
        seen.add(p["key"])
    for p in (t.measured or {}).get("points", []):
        if p["key"] in seen:
            next(q for q in out if q["key"] == p["key"])["x"] = p.get("x")
            continue
        out.append({"key": p["key"], "params": p["params"], "label": p.get("label"), "x": p.get("x")})
    return out


def point_names(t, p, vary=None):
    """(short, full) names of a size, its parameters in task.json's order: ('N = 8', 'N = 8'), ('binary32',
    'binary32 (W = 8, P = 24)'). With `vary` (the parameters that differ between the task's sizes) the short name
    leaves out the ones that do not: matmul's ('N = 2, W = 8', 'N = 2, W = 8, AccW = 32')."""
    text = point_text({k: p["params"][k] for k in t.point if k in p["params"]})
    short = point_text({k: p["params"][k] for k in t.point if k in p["params"] and (vary is None or k in vary)})
    return (p["label"], f"{p['label']} ({text})") if p.get("label") else (short, text)


def measured_design(t, e, key):
    """The design `e` of score/measured/<task>.json at the point `key`, as `task_designs` writes a
    design: its metrics from the measured row (`metrics.measured_metrics`), its link the same as at
    the scored point, `measured` set."""
    refs = {r["stem"]: r for r in t.refs}
    if e["kind"] == "reference":
        ref = refs.get(e["name"])
        dest = reference_page(t, ref) if ref else None
        href = rel_link(t.page, dest) if dest else None
        proof = (ref or {}).get("proof_lines")
    elif e["kind"] == "baseline":
        b = next((b for b in t.baselines if b["stem"] == e["name"]), None)
        href = rel_link(t.page, baseline_page(t, b)) if b else f"#baseline-{e['name']}"
        proof = (b or {}).get("proof_lines")
    else:
        pages = {r["record_hash"] for r in t.player_records}
        href, proof = (f"records/{e['id']}.html" if e["id"] in pages else None), None
    m, exact = metrics.measured_metrics(e["at"][key], proof_lines=proof)
    return {"id": e["id"], "kind": e["kind"], "stem": e["name"] if e["kind"] != "record" else None,
            "name": e["name"], "sha": e["sha256"], "date": None, "href": href, "banned": e["banned"], "m": m,
            "exact": exact, "par": False, "measured": True}


def sizes_metrics(x, proof_lines=None):
    """The metrics of one design at one size of the sizes file (an entry `x` with status `measured`), as
    `metrics.measured_metrics` names them (the same columns: area, GE, depth, gates, time; a clocked design's period,
    cycles and flip-flops), and its exact combined score (area_e4um2 x time_ps, the file's `area_x_time`)."""
    row = {"area_e4um2": x["area_e4um2"], "area_mge": x["area_mge"], "depth": x["depth"], "num_gates": x["num_gates"],
           "time_ps": x["time_ps"]}
    if x.get("cycles") is not None:
        row.update(cycles=x["cycles"], period_ps=x["delay_ps"])
    if x.get("flops") is not None:
        row["ffs"] = x["flops"]
    return metrics.measured_metrics(row, proof_lines=proof_lines)


def designs_at(t, key):
    """Every design of the page (`task_designs`) at the size `key`, not the scoring one: (the designs with numbers
    there, [(design, why)] for the others). A design's numbers there are its design file's in the sizes file (a record's,
    par's: by the file's sha256), else its row of score/measured/<task>.json (a reference's, a baseline's: by id); each
    keeps its kind, title, link and par mark (par's point at that size is par's design), its metrics are the size's,
    `measured` set. A design measured at neither is left out with the reason: the sizes file's ("the pinned flow's
    processes passed the memory limit of 6 GiB"), score/measured's drop, or "not measured at this size" (a record
    added since the last `leaderboard.py sizes --write`, a baseline score/points.py does not cover there)."""
    by_sha = {e["sv_sha256"]: e for e in (t.sizes or {}).get("designs", [])}
    by_id = {e["id"]: e for e in (t.measured or {}).get("designs", [])}
    out, missing = [], []
    for d in t.designs:
        x = (by_sha.get(d["sha"]) or {}).get("at", {}).get(key)
        e = by_id.get(d["id"])
        proof = d["m"].get("proof_lines")
        if x and x.get("status") == "measured":
            m, exact = sizes_metrics(x, proof_lines=proof)
        elif e is not None and key in e["at"]:
            m, exact = metrics.measured_metrics(e["at"][key], proof_lines=proof)
        else:
            why = (x or {}).get("reason") or ((e or {}).get("dropped") or {}).get(key) or "not measured at this size"
            missing.append((d, why))
            continue
        out.append(dict(d, m=m, exact=exact, measured=True))
    ids = {d["id"] for d in t.designs}
    out += [measured_design(t, e, key) for e in (t.measured or {}).get("designs", [])
            if e["id"] not in ids and key in e["at"]]
    return out, missing


def point_views(t):
    """The sizes the explorer and the area-time plots offer (`size_points`): {key, short, full, x, scored, designs,
    missing}. The scoring size's designs are the page's own (`task_designs`: the ranked numbers); every other size's
    are measured (`designs_at`: the sizes file and score/measured/, the same pinned flow at other parameters), never
    ranked. One view (the scoring size) without other sizes."""
    own = {"key": t.point_key, "short": point_text(t.point), "full": point_text(t.point), "x": None, "scored": True,
           "designs": t.designs, "missing": []}
    pts = size_points(t)
    if len(pts) < 2:
        return [own]
    vary = {k for k in t.point if len({p["params"].get(k) for p in pts}) > 1}
    views = []
    for p in pts:
        short, full = point_names(t, p, vary)
        if p["key"] == t.point_key:
            views.append(dict(own, short=short, full=full, x=p["x"]))
            continue
        ds, missing = designs_at(t, p["key"])
        if ds:
            views.append({"key": p["key"], "short": short, "full": full, "x": p["x"], "scored": False, "designs": ds,
                          "missing": missing})
    return views if len(views) > 1 else [own]


def size_axes(t):
    """The explorer's Size axes (X axis "Size"): one per scaling line through the scoring size, the sizes file's
    `series` (sorter: N at W = 8, and W at N = 8), else score/measured's one `scale`: {param, option (the menu's words),
    axis (the axis title), keys (in order), x (key -> the parameter's value), ticks [{x, label}]} over the sizes the
    explorer has. [] for a task of one size."""
    have = {v["key"]: v for v in t.views}
    if len(have) < 2:
        return []
    pts = {p["key"]: p for p in size_points(t)}
    if t.sizes and t.sizes.get("series"):
        lines = [(s["param"], s.get("fixed") or {}, s["keys"]) for s in t.sizes["series"]]
    elif t.measured and (t.measured.get("scale") or {}).get("param"):
        lines = [(t.measured["scale"]["param"], {}, [p["key"] for p in t.measured["points"]])]
    else:
        return []
    vary = {k for k in t.point if len({p["params"].get(k) for p in pts.values()}) > 1}
    out = []
    for param, fixed, keys in lines:
        keys = [k for k in keys if k in have and k in pts]
        if len(keys) < 2:
            continue
        held = {k: v for k, v in fixed.items() if k in vary and k != param}
        option = f"Size ({param}" + (f", at {point_text(held)}" if held and len(lines) > 1 else "") + ")"
        named = all(pts[k].get("label") for k in keys)
        out.append({"param": param, "option": option,
                    "axis": param + (f" ({point_text(held)})" if held else "") + (", the format" if named else ""),
                    "keys": keys, "x": {k: pts[k]["params"][param] for k in keys},
                    "ticks": [{"x": pts[k]["params"][param],
                               "label": pts[k]["label"] or svgplot.tick(pts[k]["params"][param])} for k in keys]})
    return out


def scaling_lines(t):
    """The scaling view's lines, one per design, from score/measured/<task>.json: {id, kind, banned,
    name (the label), names (every design the line stands for), href, pts: [{key, x, m}] by x}. A
    family of fixed-size baselines (points.json `families`, one file per size) is one line under the
    family's name; designs with the same numbers at every point (a reference with a second proof, or
    written another way that the flow makes the same circuit) share one line, named by the first in
    task.json's order with the count of the others. The scored point's numbers are the measured ones there (score/test_points.py:
    equal to the goldens)."""
    if not t.measured or len(t.measured["points"]) < 2:
        return []
    xs = {p["key"]: p["x"] for p in t.measured["points"]}
    ref_order = {r["stem"]: k for k, r in enumerate(t.refs)}
    groups = {}
    for e in sorted(t.measured["designs"], key=lambda e: (DESIGN_ORDER[e["kind"]], ref_order.get(e["name"], 99),
                                                           e["name"], e["id"])):
        if not e["at"]:
            continue
        if e["kind"] == "baseline" and e["family"] != e["name"]:
            gk = ("family", e["family"])
        else:
            gk = ("same", e["kind"], e["banned"], tuple((k, r["area_e4um2"], r.get("time_ps"), r["area_mge"], r["depth"],
                                                         r["num_gates"]) for k, r in sorted(e["at"].items())))
        groups.setdefault(gk, []).append(e)
    lines = []
    for gk, members in groups.items():
        first = members[0]
        pts = {}
        for e in members:
            for key in e["at"]:
                pts.setdefault(key, measured_design(t, e, key))
        family = gk[0] == "family"
        names = [e["name"] for e in members]
        lines.append({"id": f"line/{first['id']}", "ids": [e["id"] for e in members], "kind": first["kind"],
                      "banned": first["banned"],
                      "name": first["family"] if family else first["name"] + (f" +{len(names) - 1}" if len(names) > 1 else ""),
                      "names": names, "family": family, "href": pts[min(pts, key=lambda k: xs[k])]["href"],
                      "pts": [{"key": k, "x": xs[k], "m": pts[k]["m"]} for k in sorted(pts, key=lambda k: xs[k])]})
    return lines


def score_key(d):
    """The leaderboard's order: the combined score (a design without one after every design with
    it), then area and depth in GE, then the earlier date, then the id."""
    return (d["exact"] is None, d["exact"] or 0, d["m"]["area_ge"], d["m"]["depth"], d["date"] or "~", d["id"])


def entries(t):
    """The entries the record is taken over, with a score: par's design (the first entry, so that the record is par
    while nothing beats it; one per design, a second proof of the same design is not a new score) and the players'
    ranked records."""
    out, seen = [], set()
    for d in sorted((d for d in t.designs if d["kind"] == "reference" and d["exact"] is not None),
                    key=lambda d: (d["date"] or "~", [r["stem"] for r in t.refs].index(d["stem"]))):
        if d["sha"] not in seen:
            seen.add(d["sha"])
            out.append(d)
    return out + [d for d in t.designs if d["kind"] == "record" and d["exact"] is not None]


def par_design(t):
    return next((d for d in t.designs if d["par"]), None)


def headline(t):
    """A task's three big numbers (the page head, the home page's task cards): {"par", "record",
    "under", "unit", "par_name", "record_name"}, scores in the display unit (combined.UNIT). PAR is
    the score of par's design (leaderboard/par.json); RECORD the best entry's (`entries`: par's design
    counts as the first entry, so with no submission the record is par, and an entry that only ties
    par's score leaves the record at par, named so); UNDER how far the record
    is below par, as a fraction. All None when par has no sky130 weighing."""
    p = par_design(t)
    es = entries(t)
    if p is None or p["exact"] is None or not es:
        return {"par": None, "record": None, "under": None, "unit": combined.UNIT, "par_name": None,
                "record_name": None, "par_design": None, "record_design": None}
    best = min(es, key=lambda d: (d["exact"], d["date"] or "~", d["id"]))
    if best["exact"] == p["exact"]:
        best = p                                  # a tie with par is no record: the Record shows par itself
    return {"par": p["m"]["adp"], "record": best["m"]["adp"], "under": (p["exact"] - best["exact"]) / p["exact"],
            "unit": combined.UNIT, "par_name": p["name"], "record_name": best["name"], "par_design": p,
            "record_design": best}


def under_text(under):
    """'68%' for a record 68% under par (the label says under: no minus sign, decided 2026-11-11, since "under par
    −68%" read as a double negative); '0%' at par; a record above par, which the board cannot make, '5% over par'.
    A difference that would round to 0% shows two significant digits, '0.35%' (decided 2026-11-17: "0%" under a
    record that beats par read as no record)."""
    if under is None:
        return "–"
    return pct_text(under) if under >= 0 else f"{pct_text(-under)} over par"


def pct_text(share):
    """A share (0 or more) as a whole percentage, '68%'; one that is not 0 but would round to 0% with two significant
    digits, '0.35%' (`under_text`'s rule since 2026-11-17, also at exactly half a percent, which rounds to 0)."""
    pct = share * 100
    if pct > 0 and round(pct) == 0:
        return f"{pct:.2g}%"
    return f"{round(pct)}%"


OPEN_WORD = "OPEN"
OPEN_TITLE = "No record is under par yet: the record is par itself, and the first design under it sets one."


def big_numbers(t, *, notes=True):
    """The big numbers of `headline`: PAR, RECORD, UNDER PAR (zk.golf's three). `notes` (the task page's head): each
    with its design and factors, and each label a link to the score card's closed note that defines it (decided
    2026-11-11; `SCORE_TERMS`, its routed copy's id suffixed), Par and Record naming the routed course there. The link
    names the note's paragraph (`SCORE_TERMS_TEXT`), not the note: a browser opens a closed <details> for a fragment
    inside it, also without JavaScript, and not for one that names the <details> itself. The front page's cards (no
    `notes`) are links as a whole, so their labels stay plain."""
    h = headline(t)
    a7 = t.pdk == COURSE2
    href = (f"#{SCORE_TERMS_TEXT}-{COURSE2}" if a7 else f"#{SCORE_TERMS_TEXT}") if notes else None
    lab = {k: (f"{k} · ASAP7 routed" if a7 and notes and k != "Under par" else k) for k in ("Par", "Record", "Under par")}
    if h["par"] is None:
        return page.stats([page.Stat(lab["Par"], "–", kind="empty", label_href=href),
                           page.Stat(lab["Record"], "–", kind="empty", label_href=href),
                           page.Stat(lab["Under par"], "–", kind="empty", label_href=href)])

    def note(name, d):
        """The design's name and its ranked factors, area × time ('add_n · 460.4 µm² × 2.59 ns'; a latency kind's
        time with its factors named, 'matmul_g1 · 87 174 µm² × 4 cycles × 10.7 ns period')."""
        return f"{name} · {breakdown(d, t, labels=True)}" if d and breakdown(d, t) else name
    # a front page card of a task where no record is under par says so: OPEN (decided 2026-11-17, computed: the record
    # is par itself), its meaning on hover
    open_ = not notes and h["under"] is not None and h["under"] <= 0
    under = (page.Stat(lab["Under par"], OPEN_WORD, kind="open", title=OPEN_TITLE) if open_ else
             page.Stat(lab["Under par"], under_text(h["under"]), kind="good" if h["under"] and h["under"] > 0 else None,
                       label_href=href))
    return page.stats([
        page.Stat(lab["Par"], combined.fmt(h["par"]), unit=h["unit"],
                  note=note(h["par_name"], h["par_design"]) if notes else None, label_href=href),
        page.Stat(lab["Record"], combined.fmt(h["record"]), unit=h["unit"],
                  note=note(h["record_name"], h["record_design"]) if notes else None, label_href=href),
        under])


def ns(ps, pdk="sky130"):
    """Picoseconds as nanoseconds with three significant digits: '2.60', '10.7', '378'; on ASAP7 (`pdk`, either view),
    whose times are mostly under a nanosecond, '0.563'."""
    v = ps / 1000
    if pdk in A7_PDKS and v < 1:
        return f"{v:.3f}"
    return f"{v:.2f}" if v < 10 else f"{v:.1f}" if v < 100 else f"{v:.0f}"


def area_short(um2, pdk="sky130"):
    """An area in µm² for a score's factors: '460.4', '87 174' (thin-space groups from 10 000); on ASAP7 (`pdk`),
    whose areas are about 65 times smaller, three decimals as in the ASAP7 tables: '6.998', '131.204'."""
    if um2 >= 10000:
        return f"{um2:,.0f}".replace(",", "\u202f")
    return f"{um2:.3f}" if pdk in A7_PDKS else f"{um2:.1f}"


def breakdown(d, t=None, *, labels=False):
    """A score's factors as text: '460.4 µm² × 2.60 ns', a clocked one '87 174 µm² × 4 × 10.7 ns'; a design of
    a reactive task `t` (one decision per cycle, no latency) '769.5 µm² × 2.83 ns', its time being the period.
    `labels` names a latency kind's two time factors, '... µm² × 4 cycles × 10.7 ns period' (the page head's big
    numbers). In the ASAP7 view (`t.pdk`) the same with ASAP7's sizes: '6.998 µm² × 0.563 ns'."""
    m = d["m"]
    if "area_um2" not in m or "time_ps" not in m:
        return ""
    pdk = getattr(t, "pdk", "sky130")
    area = area_short(m["area_um2"], pdk)
    if "cycles" in m and "period_ps" in m and (t is None or metrics.has_latency(t.task)):
        if labels:
            return f"{area} µm² × {counted(m['cycles'], 'cycle')} × {ns(m['period_ps'], pdk)} ns period"
        return f"{area} µm² × {m['cycles']} × {ns(m['period_ps'], pdk)} ns"
    return f"{area} µm² × {ns(m['time_ps'], pdk)} ns"


# A task's curated text (content/tasks/<t>.md) never types a measured number: it writes a placeholder,
# `{{DESIGN.FIELD}}`, and the build fills it from the same data the page's tables show. DESIGN is a
# proved reference's or a baseline's stem, or `par`; FIELD is `area` ('460.4 µm²'), `time` ('2.61 ns'),
# `score` ('1202 µm²·ns'), `ge` ('112 GE') or `depth` ('33'). A number typed next to a unit (µm², ns, ps,
# GE) is a warning, fatal under --strict: it would go stale the next time the flow or a design changes.
PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\.([a-z]+)\s*\}\}")
HAND_TYPED = re.compile(r"(?<![\w.{])\d[\d., ]*\s?(?:µm²|um\^2|ns|ps|GE)(?![\w²^])")
PLACEHOLDER_FIELDS = ("area", "time", "score", "ge", "depth")
LIBRARY_FIELDS = ("area", "time", "score")      # the fields that are sky130's numbers (GE and depth: either library's)


def area_text(um2):
    """An area in µm² as the page writes it: '460.4', '12 357' (thin-space groups from 10 000)."""
    return f"{um2:,.0f}".replace(",", " ") if um2 >= 10000 else f"{um2:.1f}"


def placeholder_metrics(t, stem):
    """The metrics a placeholder reads: the design's on the task page (a reference first, then a
    baseline), the sky130 columns completed from score/measured/<task>.json at the scoring point (the
    same pinned flow, equal to the goldens where both exist) for a design with no golden."""
    if stem == "par":
        d = par_design(t)
    else:
        d = next((d for kind in ("reference", "baseline") for d in t.designs
                  if d["kind"] == kind and d["stem"] == stem), None)
    if d is None:
        return None
    m = dict(d["m"])
    if ("area_um2" not in m or "time_ps" not in m) and t.measured:
        e = next((e for e in t.measured["designs"] if e["kind"] == d["kind"] and e["name"] == d["stem"]
                  and e["sha256"] == d["sha"]), None)
        r = (e or {}).get("at", {}).get(t.point_key) or {}
        if r.get("area_um2") is not None and r.get("time_ps") is not None:
            m.update(area_um2=r["area_um2"], time_ps=r["time_ps"],
                     adp=combined.um2ns(combined.of_columns(area_um2=r["area_um2"], time=r["time_ps"])))
    return m


GE_GLOSS = "NAND2 gate equivalents"


def fill_placeholders(site, t, text, source, *, gloss_ge=False):
    """`text` (content/tasks/<t>.md) with its `{{DESIGN.FIELD}}` placeholders filled (PLACEHOLDER); an
    unknown design or field, or one the data has no number for, fails the build. A hand-typed number
    with a unit is a warning (HAND_TYPED). With `gloss_ge` (the task text, the page's first GE), the first
    `.ge` says what GE is: "1962.576 GE (NAND2 gate equivalents)" (2026-11-11)."""
    for i, line in enumerate(text.split("\n"), 1):
        for m in HAND_TYPED.finditer(PLACEHOLDER.sub("", line)):
            site.warn(f"{source}:{i}: the hand-typed number {m.group(0)!r}: write a placeholder "
                      "({{DESIGN.area}}, {{DESIGN.time}}, ...) so that the build fills it from the data")
    glossed = [not gloss_ge]

    def fill(m):
        stem, field = m.group(1), m.group(2)
        if field not in PLACEHOLDER_FIELDS:
            raise BuildError(f"{source}: {m.group(0)}: the field is one of {', '.join(PLACEHOLDER_FIELDS)}")
        ms = placeholder_metrics(t, stem)
        if ms is None:
            raise BuildError(f"{source}: {m.group(0)}: task {t.name} has no reference or baseline {stem!r}")
        key = {"area": "area_um2", "time": "time_ps", "score": "adp", "ge": "area_ge", "depth": "depth"}[field]
        v = ms.get(key)
        if v is None:
            raise BuildError(f"{source}: {m.group(0)}: no {key} for {stem} at the scoring point")
        if field == "area":
            return f"{area_text(v)} µm²"
        if field == "time":
            return f"{ns(v)} ns"
        if field == "score":
            return f"{combined.fmt(v)} {combined.UNIT}"
        if field == "ge":
            gloss = "" if glossed[0] else f" ({GE_GLOSS})"
            glossed[0] = True
            return lb.fmt_ge(round(v * 1000)).rstrip("0").rstrip(".") + " GE" + gloss
        return str(v)
    return PLACEHOLDER.sub(fill, text)


def check_headline(t, d):
    """The last stderr line `check.py` prints for design `d` of task `t` (check.py's `ranked_headline`, the same
    format): its sky130 area and time, area x time, and par as the page shows it."""
    m, p = d["m"], par_design(t)
    if d.get("exact") is None or "area_um2" not in m or "time_ps" not in m:
        raise BuildError(f"{t.name}: {d['name']} has no sky130 weighing: no ranked line")
    if "cycles" in m and "period_ps" in m:        # a clocked design: cycles x period, as check.py shows them
        factors = f"{m['cycles']} cycle{'' if m['cycles'] == 1 else 's'} x {m['period_ps']} ps"
    else:
        factors = f"{m['time_ps']} ps"
    line = (f"ranked (sky130 A0'): {m['area_um2']} um^2 x {factors} = "
            f"{combined.um2ns(d['exact']):.2f} {combined.UNIT_ASCII}")
    if p is None or p["exact"] is None:
        return line + "; par: none recorded"
    return line + f"; par {combined.um2ns(p['exact']):.2f} ({p['name']})"


# home.md types no measured number either: `{{TASK/DESIGN.FIELD}}` is a task's placeholder (FIELD as above), or
# `{{TASK/DESIGN.headline}}`, the last line check.py prints for that design (`check_headline`), or, alone on its
# line, `{{TASK/DESIGN.sv}}`, the design's source without its comments (`strip_sv_comments`), indented as the line.
HOME_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_]+)/([A-Za-z0-9_]+)\.([a-z]+)\s*\}\}")
HOME_RANGE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\.range\s*\}\}")     # `{{TASK.range}}` (`param_range_md`)


def fill_home(site, tasks, text, source):
    """home.md with its `{{TASK/DESIGN.FIELD}}` placeholders filled (HOME_PLACEHOLDER); an unknown task, design
    or field fails the build, a hand-typed number with a unit is a warning (fatal under --strict)."""
    by_name = {t.name: t for t in tasks}

    def task_range(m):
        """`{{TASK.range}}`: the parameters the task's statement is proved for (`param_range_md`)."""
        if m.group(1) not in by_name:
            raise BuildError(f"{source}: {m.group(0)}: no listed task {m.group(1)!r}")
        return param_range_md(by_name[m.group(1)], tex=False)      # the home page holds no formula (test_math)
    text = HOME_RANGE.sub(task_range, text)
    for i, line in enumerate(text.split("\n"), 1):
        for m in HAND_TYPED.finditer(HOME_PLACEHOLDER.sub("", line)):
            site.warn(f"{source}:{i}: the hand-typed number {m.group(0)!r}: write a placeholder "
                      "({{add/add_n.area}}, {{add/add_n.headline}}, ...) so that the build fills it from the data")

    def design(m):
        t = by_name.get(m.group(1))
        if t is None:
            raise BuildError(f"{source}: {m.group(0)}: no listed task {m.group(1)!r}")
        d = next((d for d in t.designs if d["kind"] in ("reference", "baseline") and d["stem"] == m.group(2)), None)
        if d is None and m.group(2) == "par":
            d = par_design(t)
        if d is None:
            raise BuildError(f"{source}: {m.group(0)}: task {t.name} has no reference or baseline {m.group(2)!r}")
        return t, d

    out = []
    for line in text.split("\n"):
        whole = HOME_PLACEHOLDER.fullmatch(line.strip())
        if whole and whole.group(3) == "sv":
            t, d = design(whole)
            path = next(x["sv"] for x in (t.refs if d["kind"] == "reference" else t.baselines) if x["stem"] == d["stem"])
            indent = line[:len(line) - len(line.lstrip())]
            out += [indent + ln if ln else ln for ln in strip_sv_comments(read_text(path)).rstrip("\n").split("\n")]
            continue

        def fill(m):
            t, d = design(m)
            if m.group(3) == "headline":
                return check_headline(t, d)
            if m.group(3) == "sv":
                raise BuildError(f"{source}: {m.group(0)}: a design's source stands alone on its line")
            return fill_placeholders(site, t, "{{" + d["stem"] + "." + m.group(3) + "}}", source)
        out.append(HOME_PLACEHOLDER.sub(fill, line))
    return "\n".join(out)


ORDER_COMPARISONS = ("<", "<=", ">", ">=")


def bans_order_comparisons(ops):
    """score/banlist.py's bans_order_comparisons (decided 2026-11-05): a task that bans `+` or `-` bans the run-time
    ordering comparisons too (Yosys builds each as its own adder)."""
    return bool(set(ops) & {"+", "-"})


def banned_operators(task):
    """Every run-time operator task `task` bans: its banlist's, and the ordering comparisons when they go with it."""
    ops = list(task.get("banlist", {}).get("operators", []))
    return ops + (list(ORDER_COMPARISONS) if bans_order_comparisons(ops) else [])


def statement_html(site, t, here, slugger):
    """The task section's text, content/tasks/<t>.md: the one statement of the task on its page (what to build, the
    range, the bans, the clocking rules). The build checks that it names every banned operator in a code span
    (2026-11-09: the add, mul and clmul texts had left out the ordering comparisons)."""
    path = f"{CONTENT}/tasks/{t.name}.md"
    if os.path.isfile(repo_file(path)):
        raw = read_text(path)
        spans = [s.split() for s in re.findall(r"`([^`]+)`", raw)]
        named = {tok for s in spans if all(re.fullmatch(r"[^\w\s]+", x) for x in s) for tok in s}   # operator lists
        missing = [o for o in banned_operators(t.task) if o not in named]
        if missing:
            site.warn(f"{path}: the task text does not name the banned run-time operator"
                      f"{'s' if len(missing) > 1 else ''} {' '.join(missing)} (in a code span); it is the page's one "
                      "statement of the bans")
        # `{{range}}`: the parameters the statement is proved for, from task.json (`param_range_md`), typeset; a comma,
        # full stop, colon or semicolon right after it goes inside its last formula
        text = fill_placeholders(site, t, RANGE_PLACEHOLDER.sub(lambda m: param_range_md(t, tail=m.group(1)), raw),
                                 path, gloss_ge=True)
        # the text quotes sky130's numbers (area, time, score; GE and depth are the same on either library) and
        # compares designs by them: the ASAP7 view says so above it, as it does on the netlist card
        quotes = any(m.group(2) in LIBRARY_FIELDS for m in PLACEHOLDER.finditer(raw))
        note = (f'<p class="pdk-{COURSE2} pdk-note small">This text quotes sky130 numbers and compares the designs on '
                "sky130, the default course; the score, the boards and the charts of this page are on ASAP7 placed and "
                "routed, where the order of the designs can differ.</p>") if quotes else ""
        return note + site.render_md(text, source=path, here=here, slugger=slugger, heading_shift=1).html
    msg = f"{t.name}: no {path}; the task page uses the README's introduction instead"
    if site.strict:
        raise BuildError(msg)
    site.warn(msg)
    readme = f"{t.dir}/README.md"
    text = site.doc_text(readme)
    secs = md.split_sections(text)
    start = secs[0][2] + 1 if secs and secs[0][0] == 1 else 0
    end = next((s[2] for s in secs if s[0] == 2), len(text.split("\n")))
    intro = "\n".join(text.split("\n")[start:end])
    return site.render_md(intro, source=readme, here=here, first_line=start + 1, slugger=slugger).html


def task_figures_html(site, t, here, designs=None):
    """The figures under a task's statement (decided 2026-11-30, the owner's request for figures on the task pages):
    content/tasks/<t>.json `figures`, a list of {"name", "alt", "caption"}: `name` a figure the site draws from a
    design of this task on the board (site/figs, as a writeup's; never a picture the content supplies), `alt` its text
    alternative, `caption` Markdown inline. As in a writeup, the caption ends with a line made from the figure's
    registration: the size it is drawn at against the task's scoring point, the design file, and how figures are
    made. `designs` ({sv sha256: file name}) are the designs on the task's board: a ranked task's records unless
    given; an exploration task's page (explorepage.task_page, the same hook since 2026-11-30) gives its entries'.

    A FIGURE OF THE TASK (2026-12-03, site/figs "A FIGURE OF THE TASK"): drawn from the task's own files, not from a
    design; it stands here when the files it is bound to (its `designs`) are the task's as they are and its `check`
    finds nothing against the others, and its last line names its files. Since 2026-12-03 an exploration task's
    content may also name figures of its entries' designs for their own pages (`entry_figures`, the same form:
    `entry_figure`); they are checked here, where the board's designs are known."""
    path = f"{CONTENT}/tasks/{t.name}.json"
    info = site.content(f"tasks/{t.name}.json") or {}
    files = designs if designs is not None else \
        {r["files"]["sv"]["sha256"]: r["files"]["sv"]["name"] for r in t.records}
    for f in info.get("entry_figures", []):
        fig = figs.get(f.get("name"))
        if designs is None or fig is None or fig.task != t.name or fig.files or not any(s in files for s in fig.designs):
            raise BuildError(f"{path}: entry_figures: {f.get('name')!r} is no figure drawn from the design of an entry "
                             f"of {t.name}'s exploration board (site/figs)")
        if not (f.get("alt") and f.get("caption")):
            raise BuildError(f"{path}: entry_figures: {fig.name} needs `alt` and `caption`")
    out = []
    for k, f in enumerate(info.get("figures", []), 1):
        fig = figs.get(f.get("name"))
        if fig is not None and fig.task == t.name and fig.files:
            name = list(fig.files)
            task_dir = repo_file(f"svgolf/tasks/{t.name}")
            bound = {sha256(read_bytes(f"svgolf/tasks/{t.name}/{x}")): x for x in fig.files
                     if os.path.isfile(os.path.join(task_dir, *x.split("/")))}
            if len(bound) != len(fig.files) or not all(s in bound for s in fig.designs):
                raise BuildError(f"{path}: figures: {fig.name} is a figure of the task drawn from "
                                 f"{', '.join(fig.files)} as they were (sha256 {', '.join(fig.designs)}): check the "
                                 f"figure against the task's files and register it again (site/figs)")
            bad = fig.check(task_dir)
            if bad:
                raise BuildError(f"{path}: figures: {fig.name} disagrees with the task's files: " + "; ".join(bad))
        elif fig is None or fig.task != t.name or not any(s in files for s in fig.designs):
            raise BuildError(f"{path}: figures: {f.get('name')!r} is no figure drawn from a design of {t.name} on the "
                             "board (site/figs)")
        else:
            name = next(files[s] for s in fig.designs if s in files)
        if not (f.get("alt") and f.get("caption")):
            raise BuildError(f"{path}: figures: {fig.name} needs `alt` and `caption`")
        out.append(figure_html(fig, f["alt"], md_inline(f["caption"], site.resolver(path, here)), f"task-figure-{k}",
                               k, name, here))
    return "".join(out)


def figure_html(fig, alt, caption_html, fid, n, name, here):
    """A figure the site draws (site/figs) with its caption and the line made from its registration (the size it is
    drawn at against the scoring point, who made it, the design file `name`, or a figure of the task's files, a list,
    how figures are made): a task page's (`task_figures_html`) and an exploration entry page's Schematics tab
    (`entry_schematics_html`)."""
    size = (f"Drawn at the scoring size, {fig.drawn_at}" if fig.drawn_at == fig.scored_at else
            f"Drawn at {fig.drawn_at}; the task is scored at {fig.scored_at}")
    how = page.link(rel_link(here, f"rules.html#{FIGURES_ANCHOR}"), "how")
    names = and_list(code(x) for x in ([name] if isinstance(name, str) else name))
    return (f'<figure class="wfig" id="{fid}"><div class="wfig-box">{figs.svg_of(fig, alt=alt, uid=fid)}'
            f'</div><figcaption><span class="wfig-n">Figure {n}.</span> '
            f'{caption_html} <span class="wfig-credit">{esc(size)}. '
            f"Figure by {esc(fig.by)}, generated from {names} ({how}).</span></figcaption></figure>")


def circuit_header(site, t):
    """The first SystemVerilog block of the README's `## The circuit` section."""
    readme = f"{t.dir}/README.md"
    text = site.doc_text(readme)
    for level, title, start, end in md.split_sections(text):
        if level == 2 and title == "The circuit":
            body = "\n".join(text.split("\n")[start:end])
            m = re.search(r"^```(?:systemverilog|sv|verilog)[ \t]*\n(.*?)\n```", body, re.S | re.M)
            if m:
                return m.group(1)
    site.warn(f"{t.name}: no SystemVerilog block under '## The circuit' in {readme}")
    return None


def interface_html(site, t):
    """The module header the design must have (the README's), or, for a task whose README has none, the ports as a
    table (2026-11-11: not both; the header holds the same ports, directions and widths)."""
    task = t.task
    parts = []
    header = circuit_header(site, t)
    if header:
        parts.append("<p>Write a module with exactly this header: port names, directions, widths and order "
                     "matter, and so do the module's name and its parameters.</p>")
        parts.append(page.code_block(header, "sv", name=f"{task['top']}.sv"))
        return "\n".join(parts)
    ports = task.get("ports", {})
    rows = [[code(p["name"]), "input", esc(p["width"])] for p in ports.get("inputs", [])]
    rows += [[code(p["name"]), "output", esc(p["width"])] for p in ports.get("outputs", [])]
    parts.append(page.table(["port", "direction", "width (bits)"], rows))
    return "\n".join(parts)


def solution_wall_factor():
    """check.py's SOLUTION_WALL_FACTOR (the solution compile's wall-clock backstop, in multiples of the task's CPU
    limit), read from its text: the site never imports the checker."""
    m = re.search(r"^SOLUTION_WALL_FACTOR = (\d+)$", read_text("svgolf/check.py"), re.M)
    if not m:
        raise BuildError("svgolf/check.py has no `SOLUTION_WALL_FACTOR = <n>` line")
    return int(m.group(1))


def facts_html(t):
    """The task at a glance: top module, parameters, scoring point, a depth budget (only when the task has one), the
    banned operators (why: folded), axioms, the proof time limit (2026-11-11: no "depth budget: none" row)."""
    task = t.task
    facts = [("top module", code(task["top"]))]
    if task.get("parameters"):
        facts.append(("parameters", ", ".join(f"{code(p['name'])} in range {code(p['range'])}"
                                              for p in task["parameters"])))
    else:
        facts.append(("parameters", "none: one fixed size"))
    facts.append(("scoring point", esc(point_text(t.point))))
    budget = lb.effective_depth_budget(task)
    if budget is not None:
        facts.append(("depth budget", esc(budget)))
    ops = task.get("banlist", {}).get("operators", [])
    banned = " ".join(code(o) for o in ops) if ops else "none"
    if bans_order_comparisons(ops):
        banned += (", and the run-time ordering comparisons " + " ".join(code(o) for o in ORDER_COMPARISONS)
                   + " (Yosys builds each as its own adder, an " + code("$alu") + "; equality stays allowed)")
    comment = t.banlist_note or task.get("banlist", {}).get("_comment")
    why = page.details("why", f'<p class="muted">{md_inline(comment)}</p>', cls="reveal") if comment else ""
    facts.append(("banned run-time operators", banned + why))
    facts.append(("allowed axioms", ", ".join(code(a) for a in task.get("allowed_axioms", []))))
    # the limit counts CPU seconds (decided 2026-11-05); check.py's SOLUTION_WALL_FACTOR gives the wall-clock backstop
    limit = task.get("time_limit_s")
    facts.append(("proof time limit", esc(f"{limit} s of CPU time (wall-clock backstop "
                                          f"{solution_wall_factor() * limit:g} s)")
                  if isinstance(limit, (int, float)) else esc(f"{limit}")))
    return page.dl(facts)


def line_count(text):
    return text.count("\n") + (0 if text.endswith("\n") or not text else 1)


def spec_summary(spec_text):
    """The parts of a Spec.lean the statement card shows: the `Statement:` paragraph of its module
    docstring (prose) and the declaration of `Statement` with its docstring (Lean), each or None."""
    lines = spec_text.split("\n")
    prose = None
    for k, ln in enumerate(lines):
        if ln.startswith("Statement:"):
            end = next((j for j in range(k, len(lines)) if not lines[j].strip() or lines[j].startswith("-/")), len(lines))
            prose = " ".join(x.strip() for x in lines[k:end])[len("Statement:"):].strip()
            break
    decl = None
    at = next((k for k, ln in enumerate(lines) if re.match(r"^(abbrev|def) Statement\b", ln)), None)
    if at is not None:
        start = at
        if at > 0 and lines[at - 1].rstrip().endswith("-/"):
            start = next((j for j in range(at - 1, -1, -1) if lines[j].lstrip().startswith("/--")), at)
        end = next((j for j in range(at, len(lines)) if not lines[j].strip()), len(lines))
        decl = "\n".join(lines[start:end])
    return prose, decl


def properties_html(site, t, here):
    """The property panel (props.py): one card per property a circuit must have (a plain-English
    paragraph, its Lean text cut from Properties.lean, its file and a link into the source view),
    the definitions they use, and the theorem that makes the cards exactly the trusted statement.
    A task without a properties.json gets one card, the statement as a whole (its own prose and
    declaration, from Spec.lean). The last tab is "What does not count" (2026-11-09; before, a card at the
    bottom of the page): the designs the checker rejects, next to the properties they break."""
    rejects = ("does-not-count", "What does not count", len(t.rejects),
               f'<div class="props-text">{rejects_html(site, t, here)}</div>')
    if t.props:
        return props.panel(t.props, task_dir=t.dir, proved=None, rejected=0, extra_panes=[rejects], title_tag="h4",
                           link=lambda target: rel_link(here, target), md_inline=md_inline)
    prose, decl = spec_summary(read_text(t.spec))
    name = t.task["statement"]["constant"].rsplit(".", 1)[-1]
    body = (f"<p>{md_inline(prose[:1].upper() + prose[1:])}</p>" if prose else "")
    if decl:
        body += page.code_block(decl, "lean", name=name, cls="code excerpt")
    href = rel_link(here, trusted_page(t.task["statement"]["module"]))
    body += (f'<div class="prop-path"><span>{esc(shown_path(t.spec))}</span>'
             + page.button(href, "Open in code", "quiet sm", arrow=True) + "</div>")
    card = page.prop_card(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).upper(),
                          status=None, body_html=body, id_="prop-statement", open_=True)
    return page.props_panel([("props-properties", "Properties", 1, card), rejects], hook="properties", title_tag="h4")


SPEC_FOLD = "spec-detail"                             # the id of the trusted statement's fold


def spec_fold_summary(t):
    """The fold's summary, from the counts of what it holds: '11 properties · 36 definitions · what does not count
    (7) · Spec.lean, verbatim · its trusted text' (a task without a properties.json: 'the statement · ...')."""
    if t.props:
        n_props = sum(1 for p in t.props.properties if p.kind == "property")
        head = [f"{n_props} propert{'y' if n_props == 1 else 'ies'}", counted(len(t.props.definitions), "definition")]
    else:
        head = ["the statement"]
    return " · ".join(head + [f"what does not count ({len(t.rejects)})", f"{code('Spec.lean')}, verbatim",
                              "its trusted text"])


def spec_html(site, t, here):
    """The trusted statement: a lead naming the constant and its file, then ONE closed fold (2026-11-11: about this
    task, for checking) holding the property cards, the definitions and "What does not count" (the tabs),
    Spec.lean verbatim and its trusted text. A link into it (#does-not-count, #prop-*, #def-*, #reject-*, #closure)
    opens it (site.js)."""
    spec_text = read_text(t.spec)
    spec_link = page.link(rel_link(here, f"tasks/{t.name}/Spec.lean"), code("Spec.lean"))
    held = ("the statement split into its properties, in plain words and in Lean, the definitions they use,"
            if t.props else "the statement in plain words and in Lean,")
    lead = (f"<p>A proof must establish the task's trusted statement, the constant "
            f"{code(t.task['statement']['constant'])} of {spec_link} (module {code(t.task['statement']['module'])})."
            f" Par's design meets it, and so does every accepted record. Below, closed: {held} and "
            f"{page.link('#does-not-count', 'what does not count')}, the designs the "
            "checker rejects.</p>")
    parts = [properties_html(site, t, here),
             page.details(f"{code('Spec.lean')}, verbatim ({line_count(spec_text)} lines)",
                          page.code_block(spec_text, "lean", src=t.spec))]
    own = [(mod, path) for mod, path in t.closure if path is not None and not is_shared_trusted(mod)]
    rows = []
    for mod, path in own:            # the file under the module's name: the task column is narrow
        cells = trusted_row(mod, path, here)
        rows.append([design_cell(cells[0], "", f'<span class="cell-meta">{esc(shown_path(path))}</span>')]
                    + cells[1:2] + cells[3:])
    parts.append("<h4 id=\"closure\">Its trusted text</h4>")
    # (decided 2026-11-17: no "Nothing else is trusted": the kernel, the front end and the scoring flow are trusted too,
    # and the page that says so is linked)
    parts.append("<p>The modules specific to this task. Like every task, it also rests on the "
                 + page.link(rel_link(here, f"{SHARED_TRUSTED_PAGE}#{TRUST_MODULES}"), "shared trusted modules")
                 + " (the ls-sv semantics of SystemVerilog and svGolf's statement helpers), and a proof may "
                 "import any module of the ls-sv library. Proof helpers are not trusted: the kernel checks every "
                 "proof term they make. What else a record rests on, the Lean kernel, the SystemVerilog front end "
                 "and, for the score, the synthesis flow, is on "
                 + page.link(rel_link(here, f"{SHARED_TRUSTED_PAGE}#{TRUST_TRUSTED}"), esc(TRUST_TITLE)) + ".</p>")
    parts.append(page.table(["module", "role", "lines", "sha256 (first 12)"], rows, numeric=(2,), cls="closure",
                            stack=True))
    return lead + "\n" + page.details(spec_fold_summary(t), "\n".join(parts), cls="spec-fold", id_=SPEC_FOLD)


SHARED_TRUSTED_PAGE = "trusted/index.html"
# the page on what a record proves and what it trusts (decided 2026-11-17: the one such page, made exact and complete,
# linked from every page's footer; before, "The shared trusted base", linked from the task pages' closed folds only)
TRUST_TITLE = "What is proved, and what is trusted"
TRUST_CRUMB = "what is trusted"
TRUST_FOOT = "What is trusted"                       # its link in every footer (page.py `layout`)
TRUST_PROVED, TRUST_TRUSTED, TRUST_MEASURED, TRUST_SAMPLED, TRUST_MODULES = (
    "what-is-proved", "what-is-trusted", "only-measured", "only-sanity-checked", "the-trusted-modules")


def trust_html(site, tasks, here):
    """The cards of TRUST_TITLE's page: what an accepted record proves (each task's statement and the parameters it
    is proved for, from task.json: `param_range_html`), what is trusted for it (each part with what it does, read from
    the checker's code: check/Comparator.lean, check.py, check/envelope.py, the library's extractor and loader,
    score/srcgate.py, the scoring flow), what is only measured (the scores) and what is only a sanity check (the
    post-synthesis check, the 4-state rules, the oracle, the library's differential tests)."""
    v = prerequisites(site)
    lib = site.config["library"]
    lib_link = page.link(lib["url"], esc(lib["name"]))
    shown = [t for t in tasks if not t.preview]
    # the statement's constant under the task's name (a phone stacks the row: no long name in a narrow column)
    rows = [[design_cell(page.link(rel_link(here, f"{t.page}#spec"),
                                   esc(page_title(t)) if t.listing == "tutorial" else code(t.name)), "",
                         f'<span class="cell-meta">{code(t.task["statement"]["constant"])}</span>'),
             param_range_html(t).removeprefix("for ").removeprefix("at "), esc(point_text(t.point))]
            for t in shown]
    lat = [t.name for t in shown if t.kind in LATENCY_KINDS]
    proved = ("<p>An accepted record proves, in Lean, that its design meets its task's trusted statement for every "
              "parameter value in the range below (the score is taken at one point), and the Lean kernel checks the "
              "proof. The statement is about the design as ls-sv, the SystemVerilog semantics of " + lib_link + ", runs "
              "it: it says nothing directly about the netlist that is scored, which the checker only samples "
              "(below).</p>"
              + page.table(["task and its statement", "proved for", "scored at"], rows, stack=True)
              + (f"<p>On {and_list([code(n) for n in lat])} the proof also proves the latency in cycles that the record "
                 "declares.</p>" if lat else ""))
    rb = rating_build()
    img = ((site.pnr_identity or {}).get("image") or {})
    routed = (f"; on the routed course, OpenROAD-flow-scripts in the pinned image "
              f"{code(str(img.get('repo')) + ':' + str(img.get('tag')))}, used by its digest, places and routes it"
              if img.get("repo") else "")
    items = [
        ("The Lean kernel", "It checks the proof. " + code("check/Comparator.lean") + " loads the compiled modules "
         "without running their code and asks the kernel to accept " + code("theorem _ : Submission.Goal := "
                                                                           "Submission.solution") + "; it refuses "
         "every axiom outside the task's list (" + code("propext") + ", " + code("Classical.choice") + ", "
         + code("Quot.sound") + "), found by walking the dependencies through their kernel values, refuses "
         + code("extern") + " and " + code("implemented_by") + ", and sends every dependency outside the Lean "
         "toolchain through the kernel again; " + code("leanchecker") + " replays the submission's own modules. The "
         "comparator is trusted with the kernel, and so is the Lean toolchain svGolf pins (" + code(v["lean"]) + ")."),
        ("The statements", "Each task's " + code("Spec.lean") + " (its task page shows it and the modules of its own) "
         "and the shared modules " + page.link(f"#{TRUST_MODULES}", "below") + ": the ls-sv semantics, svGolf's "
         "statement helpers and the IEEE 754 library. The maintainers wrote and reviewed them; they are what you "
         "read to know what a record proves."),
        ("The SystemVerilog front end", "It turns the " + code(".sv") + " into the Lean constant " + code("design")
         + " the statement is about. slang (" + code(v["pyslang"]) + ") parses and elaborates the text; the pinned "
         "extractor of " + lib_link + " (" + code("extractors/sv/extract.py") + ", run by " + code("check/envelope.py")
         + ") writes the elaborated design as an envelope, with slang's own values at several parameter points; the "
         "loader, " + code("load_design_sv2") + " (" + code("LeanModels.Sv.Ingest2") + "), reads the envelope into "
         + code("design") + " and compares its own reading with slang's values at those points; and " + code("check.py")
         + " writes the module " + code("Submission.Design") + " that holds " + code("design") + " and " + code("Goal")
         + ", the task's statement of " + code("design.sem") + ". If they misread a design, the proof is about "
         "another circuit; the loader's comparison with slang and the post-synthesis check (below) are what would "
         "show it."),
        ("The source gate", code("score/srcgate.py") + " refuses preprocessor directives, attributes, synthesis "
         "pragmas, " + code("unique") + " and " + code("priority") + ", " + code("x") + " and " + code("z")
         + " literal digits and every use of the host, strips the comments, and hands one canonical text to the "
         "extractor, the banlist and Yosys, so that the proof and the score read one program."),
        ("For the score only, the synthesis and timing flow", f"Yosys {esc(rb['yosys']['version'])} and its ABC, "
         "one WebAssembly program on every machine ("
         + code("score/canon.ys") + ", " + code("score/svgolf.ys") + ", or " + code("score/svgolf_seq.ys") + " on a "
         "clocked task) make the scored netlist, and " + code("score/ppa.py") + ", with " + code("score/ppa_pins.json")
         + " and the pinned sky130 liberty, weighs its area and time (" + page.link(
             rel_link(here, f"rules.html#{RATING_BUILD_ANCHOR}"), "the build ratings use") + ")" + routed + ". They "
         "decide the number a record is ranked by, never what its proof says."),
    ]
    trusted = ("<p>A record is worth what these parts are worth. None of them is proved; each says how it is "
               "checked.</p><ul class=\"trust-list\">"
               + "".join(f"<li><strong>{esc(k)}.</strong> {v_}</li>" for k, v_ in items) + "</ul>"
               + "<p>Not trusted: proof helpers, the " + code("sv_comb") + " tactics and the proof library, which only "
               "make proof terms the kernel checks; and the references, oracles and tests, where a mistake gives a "
               "wrong warning, never a wrong verdict.</p>")
    measured = ("<p>Area, time and the score, area × time, are measured by the pinned flow on one build of the tools, "
                "not proved. That build is one WebAssembly program, the same on every machine, so anyone gets the "
                "board's numbers byte for byte; a native build of the same Yosys can give other numbers (" + page.link(
                    rel_link(here, REPRODUCE_PAGE), "reproduce a score") + "). The routed course's numbers come from "
                "one place-and-route run per design. Area in gate equivalents and depth are extra columns of the same "
                "netlist.</p>")
    sampled = [
        ("The post-synthesis check", code("check/postsynth.py") + " runs ls-sv's evaluator and a Verilator model of "
         "the scored netlist on the same input vectors at the scoring point and refuses any disagreement (on a "
         "clocked task, seeded input traces from several power-up states). That is sampling, not a proof."),
        ("The 4-state rules", code("score/fourstate.py") + " refuses a design in which an unknown value could arise "
         "(an undriven net, a select out of range, a logic loop, ...), at the parameter points the checker probes, "
         "not at every point of the range."),
        ("The task's oracle", code("tasks/<task>/oracle.py") + ": ls-sv's outputs on those vectors are compared with "
         "it, and a mismatch is a warning, never a verdict."),
        ("The library's differential tests", lib_link + " compares ls-sv with simulators case by case, a reference "
         "simulator's traces kept as data; that is evidence that ls-sv follows the language, outside svGolf's check."),
    ]
    sanity = ("<ul class=\"trust-list\">" + "".join(f"<li><strong>{esc(k)}.</strong> {v_}</li>" for k, v_ in sampled)
              + "</ul>")
    cards = [(TRUST_PROVED, "What is proved", proved), (TRUST_TRUSTED, "What is trusted", trusted),
             (TRUST_MEASURED, "What is only measured", measured),
             (TRUST_SAMPLED, "What is only a sanity check", sanity)]
    return "".join(page.card(body, tag="section", id_=i, title_html=esc(title)) for i, title, body in cards)


def is_shared_trusted(mod):
    """The trusted modules every task shares (the ls-sv semantics, svGolf's statement helpers), as opposed to a
    task's own statement and specification."""
    return mod.split(".")[0] in ("LeanModels", "SvGolf")


def trusted_row(mod, path, here):
    text = read_text(path)
    return [page.link(rel_link(here, trusted_page(mod)), code(mod)), esc(module_role(mod)),
            code(shown_path(path)), str(line_count(text)), code(sha256(text.encode("utf-8"))[:12])]


def trusted_page(mod):
    return f"trusted/{mod}.html"


def legend_html(kinds, *, front=None, par=False, levels=False, extra="", words=None):
    """A chart's legend: the kinds of mark it shows (`kinds`: a set of record, reference, baseline,
    banned) and its lines (`front`: the step line's meaning, `par`, `levels`); `extra`: list items after them (the
    count of the designs not measured at a size, `size_missing_item`); `words`: the record and reference marks'
    words where they are not a ranked page's (an exploration task's page: "entry", "par, the plain design")."""
    words = {"record": "submission", "reference": KIND_TEXT["reference"], **(words or {})}
    items = []
    if "record" in kinds:
        items.append(svgplot.legend_icon("record") + esc(words["record"]))
    if "reference" in kinds:
        items.append(svgplot.legend_icon("reference") + esc(words["reference"]))
    if "baseline" in kinds:
        items.append(svgplot.legend_icon("baseline") + KIND_TEXT["baseline"])
    if "banned" in kinds:
        items.append(svgplot.legend_icon("baseline", banned=True) + BANNED_TEXT)
    if front:
        items.append(svgplot.line_icon("frontier") + esc(front))
    if par:
        items.append(svgplot.line_icon("par-line") + "par")
    if levels:
        items.append(svgplot.line_icon("level") + "a banned-operator baseline's score")
    return '<ul class="legend">' + "".join(f"<li>{k}</li>" for k in items) + extra + "</ul>"


def record_link(t, here, h, text_html=None):
    return page.link(rel_link(here, f"tasks/{t.name}/records/{h}.html"), text_html or code(h[:12]))


def assisted(row):
    return esc("; ".join(row["assisted_by"])) if row["assisted_by"] else '<span class="muted">none</span>'


def task_metrics(t):
    """The metrics (metrics.Metric) the task's designs have, at the scored point or a measured one,
    in the explorer's order."""
    have = {k for d in t.designs for k in d["m"]} | {k for v in t.views for d in v["designs"] for k in d["m"]}
    return [m for m in metric_table(t) if m.key in have]


def metric_table(t):
    """metrics.metric_table for the task: a reactive task's time is the period (no latency column). In the view
    `t.pdk` (the ASAP7 view: its columns, its input drive)."""
    clocked = metrics.is_clocked(t.task)
    pdk = getattr(t, "pdk", "sky130")
    drive = metrics.asap7_input_drive() if pdk in A7_PDKS else metrics.input_drive(t.task)
    return metrics.metric_table(clocked, drive, latency=not clocked or metrics.has_latency(t.task), pdk=pdk)


def kind_text(d):
    text = kind_name(d["kind"], d["banned"])
    if d["kind"] == "reference" and not d["par"]:
        text += " · another proof"           # par's design with a second proof (`add_n_byhand`)
    if d["banned"] and d["kind"] != "baseline":
        text += " · banned operator"
    if d.get("measured"):
        text += " · " + MEASURED
    return text


def tip_lines(d, ms):
    """A design's tooltip: its title (decided 2026-11-13: a record's writeup title, else its design file's stem;
    a reference's record's writeup title), then its name and kind, then `ms` (metrics.Metric) with their values; a
    design without a title (a baseline) starts with its name."""
    kind = kind_text(d) + (f" · {d['date']}" if d["date"] else "")
    title = d.get("title")
    out = [title, f"{d['name']} · {kind}"] if title and title != d["name"] else [d["name"], kind]
    for m in ms:
        if m.key in d["m"]:
            out.append(f"{m.label}: {m.fmt(d['m'][m.key])}" + (f" {m.unit}" if m.unit else ""))
    return out


def mark_attrs(d):
    """The data attributes of a design's mark: its id, and a record's board numbers (the tests
    compare them with leaderboard.py's board)."""
    a = {"id": d["id"]}
    if d["kind"] == "record":
        a.update({"hash": d["id"], "area-mge": round(d["m"]["area_ge"] * 1000), "depth": d["m"]["depth"],
                  "frontier": "true" if d.get("layer") == 1 else "false"})
    return a


def design_label(d, among=()):
    """A design as one line of text: its title, then its name ('Wallace tree as a queue of rows · wickthresher').
    With `among` (the task's designs), a design whose line another of them shares (two records of one player without
    writeups, both titled by their file's stem) has its record's short id in the name's place, as charts.js names its
    line in the Size view (2026-11-20; here since 2026-11-23, when a not-measured list first held such a twin)."""
    title = f"{d['title']} · " if d.get("title") and d["title"] != d["name"] else ""
    if sum(1 for e in among if design_label(e) == title + d["name"]) > 1:
        return (title or f"{d['name']} · ") + (d["id"][:12] if d["kind"] == "record" else d["id"])
    return title + d["name"]


def page_data(t):
    """The task page's data for charts.js (inert JSON in `#task-data`): the metrics, every design
    with its metrics, and the explorer's first axes. Sorted keys, so two builds are identical."""
    ms = task_metrics(t)
    x, y = explorer_axes(t, ms)

    def one(d):
        return {"id": d["id"], "kind": d["kind"], "name": d["name"], "title": d.get("title"), "href": d["href"],
                "date": d["date"],
                "par": d["par"], "banned": d["banned"], "m": d["m"], **({"measured": True} if d.get("measured") else {})}
    out = {"task": t.name, "point": t.point, "unit": combined.UNIT,
           "metrics": [m.data() for m in ms], "axes": {"x": x, "y": y},
           "designs": [one(d) for d in t.designs]}
    if len(t.views) > 1:
        # the Size selector's sizes; at each other size every design measured there, and the ones that are not, with
        # the reason (charts.js counts them in the legend line, the reasons on hover)
        out["points"] = [{"key": v["key"], "short": v["short"], "full": v["full"], "scored": v["scored"],
                          "missing": [[design_label(d, t.designs), why] for d, why in v.get("missing", [])]}
                         for v in t.views]
        if t.preview:
            out["preview"] = True                 # nothing of it is ranked: charts.js's tag says "not scored"
        out["at"] = {v["key"]: [one(d) for d in v["designs"]] for v in t.views if not v["scored"]}
        axes = size_axes(t)
        if axes:
            out["sizes"] = axes                   # the explorer's X axis "Size": one line per design along each
    if t.lines:
        sm = scaling_metrics(t)
        pl = par_line(t)
        out["scaling"] = {"x_label": t.measured["scale"]["label"], "x_param": t.measured["scale"]["param"],
                          "ticks": scale_ticks(t), "metrics": [m.key for m in sm], "y": sm[0].key,
                          "par": pl["id"] if pl else None, "par_name": t.par["stem"] if pl else None,
                          "scored": t.point_key, "points": {v["key"]: v["full"] for v in t.views},
                          "lines": [{k: ln[k] for k in ("id", "kind", "banned", "name", "names", "family", "href")}
                                    | {"pts": [{"key": p["key"], "x": p["x"], "m": p["m"]} for p in ln["pts"]]}
                                    for ln in t.lines]}
    return out


def data_script(obj, id_):
    """JSON data for a page's script, inert as HTML (`</` cannot close the element)."""
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/json" id="{esc(id_)}">{text}</script>'


RATING_BUILD = "svgolf/score/reference_build.json"
RATING_BUILD_ANCHOR = "rating-build"


def rating_build():
    """The build the ranked numbers are rated with (decided 2026-11-24: the WebAssembly Yosys), from data:
    score/reference_build.json (the module, its packages, the build before it and the determinism measurements), the
    liberty's sha256 from score/ppa_pins.json,
    and the sha256 of score/ppa.py, score/ppa_pins.json and the flow scripts computed from the files themselves."""
    rb = json.loads(read_text(RATING_BUILD))
    pins = json.loads(read_text("svgolf/score/ppa_pins.json"))
    return {"yosys": rb["yosys"], "abc": rb["abc"], "determinism": rb["determinism"], "decided": rb["decided"],
            "previous": rb.get("previous"),
            "liberty": {"file": pins["liberty"]["file"], "sha256": pins["liberty"]["sha256"]},
            "ppa_version": pins["ppa_version"],
            "files": [(f"score/{n}", sha256(read_bytes(f"svgolf/score/{n}")))
                      for n in ("ppa.py", "ppa_pins.json", "canon.ys", "svgolf.ys", "svgolf_seq.ys")]}


def score_line(t):
    """The score card's one line under the plot (task pages; decided 2026-11-11, in place of the long caption): the
    build the numbers are rated with (`rating_build()`'s Yosys version, linked to the rules page's section on it, which
    holds every version, hash and the determinism measurements), how the score is measured and how to reproduce one;
    on the routed course, first, what that course is (and the rules' section on it in place of the rating build: its
    numbers come from a place-and-route run, not from the rating build alone)."""
    here = t.page
    if t.pdk == COURSE2:
        parts = ["ASAP7 placed and routed: wires included, one run per design",
                 page.link(rel_link(here, f"rules.html#{ASAP7PNR_ANCHOR}"), "How the routed course is scored"),
                 page.link(rel_link(here, REPRODUCE_PAGE), "Reproduce a score")]
        return '<p class="small score-links">' + "\u00a0· ".join(parts) + "</p>"
    how = page.link(rel_link(here, "rules.html#scoring"), "How the score is measured")
    parts = [
        "Rated with " + page.link(rel_link(here, f"rules.html#{RATING_BUILD_ANCHOR}"),
                                  f"Yosys {esc(rating_build()['yosys']['version'])}"),
        how, page.link(rel_link(here, REPRODUCE_PAGE), "Reproduce a score")]
    # a line never starts with the dot: it stays with the item before it (a no-break space)
    return '<p class="small score-links">' + " · ".join(parts) + "</p>"


def rating_build_html():
    """The rules page's section on the build the ranked numbers are rated with, from `rating_build()`: the module, its
    packages and every pinned file with its sha256, what was measured across machines, and the build before it."""
    b = rating_build()
    y, a, d = b["yosys"], b["abc"], b["determinism"]
    o, prev = d["other_build"], b.get("previous") or {}
    rows = [page.Row(["Yosys", f"{code(y['version_line'])}<br>{esc(y['build'])}, Yosys git sha1 "
                               f"{code(y['git_sha1'])}, {esc(y['compiler'])}; "
                               f"{code(y['package'])} with {', '.join(code(r) for r in y['runtime'])}",
                      code(y["sha256"])]),
            page.Row(["ABC", f"{esc(a['version'])}<br>{esc(a['build'])}", code(a["sha256"])]),
            page.Row(["liberty", code(b["liberty"]["file"]), code(b["liberty"]["sha256"])])]
    rows += [page.Row([code(f), "the file as in the repository" + (f" ({code(b['ppa_version'])})"
                                                                   if f.endswith("ppa_pins.json") else ""), code(h)])
             for f, h in b["files"]]
    machines = " and ".join(esc(m) for m in d["machines"])
    native = code('"rating_build": false')
    before = (f"<p>Until {esc(prev['until'])} the rating build was {esc(prev['build'])} "
              f"({code(prev['version_line'])}); every record was measured again on this one on {esc(prev['until'])}: "
              f"{esc(prev['moved'])}.</p>") if prev else ""
    return (f'<section><h2 id="{RATING_BUILD_ANCHOR}">The build ratings use <a class="anchor" '
            f'href="#{RATING_BUILD_ANCHOR}" aria-label="link to this section">#</a></h2>'
            f"<p>Every ranked number on the board and on this site (the sky130 A0′ area and time, and with them par, "
            f"the record and under par) is made by ONE program (decided {esc(b['decided'])}): {esc(y['build'])}, "
            f"which {code('pip install -r requirements.txt')} installs on macOS and on Linux alike. Its C++ library, "
            f"its C library, its allocator and its floating point are inside the module, so every machine runs the "
            f"same program and the same design text gives the same netlist, byte for byte: measured "
            f"{esc(d['measured'])} on {d['designs']} designs, {esc(d['what'])}, on {machines}. "
            f"{code(y['launcher'])} checks the module's sha256 before every run and refuses any other module, and "
            f"{code(y['self_check'])} prints the sha256, the package versions and the module's version line. The module "
            f"addresses at most {y['memory_ceiling_gib']} GiB of memory (WebAssembly's 32-bit address space): a design "
            f"whose synthesis needs more stops with Yosys's allocation failure and is not rated, on any machine.</p>"
            f"<p>Native builds of the same Yosys version do not agree with each other ({esc(o['cause'])}): under "
            f"{esc(o['build'])}, {o['designs_differing']} of the {d['designs']} records scored differently, all "
            f"{esc(o['task'])}, by up to {o['max_score_change_pct']:g}% (up to {o['max_delay_change_pct']:g}% in "
            f"delay and {o['max_area_change_pct']:g}% in area). A native Yosys still runs the flow "
            f"({code('$SVGOLF_YOSYS')}), for research: its results say {native}, and its "
            f"numbers can differ from the board's.</p>" + before
            + page.table(["what", "version, build", "sha256"], rows) + "</section>")


TASK_PAGE_NUMBERS = "task-page-numbers"
TASK_PAGE_IDS = (TASK_PAGE_NUMBERS, "par-record-under-par", "clock-period", "score-chart")


def anchored_heading(level, id_, title):
    """A rules-page heading with its own `#` link, as md.py writes the README's."""
    return (f'<h{level} id="{id_}">{esc(title)} <a class="anchor" href="#{id_}" '
            f'aria-label="link to this section">#</a></h{level}>')


def score_terms_html(tasks):
    """The rules page's section on the numbers of a task page (decided 2026-11-11: the task page's score card keeps
    one line and a closed note, and links here for the rest): par, record and under par; the time of each kind of task
    and the clock period; how to read the score chart. The task names of each kind are the listed tasks' (the tutorial
    is not one), each kind's time in `time_words`' words."""
    kinds = {}
    for t in tasks:
        if t.listing != "tutorial":
            kinds.setdefault((metrics.is_clocked(t.task), metrics.has_latency(t.task)), []).append(t)

    def item(key, lead, tail=""):
        ts = kinds.get(key)
        if not ts:
            return None
        names = ", ".join(esc(n) for n in sorted(t.name for t in ts))
        return f"{lead} ({names}): {time_words(ts[0], ' in ns')}{tail}"

    items = [i for i in (
        item((False, False), "a combinational task"),
        item((True, True), "a task with a latency",
             f". The latency is the n of the solution's line {code('-- svgolf-latency: n')}, which the checker reads "
             f"from the Lean file, never from the {code('.sv')}. The proof holds the design to it: after every start, "
             f"the design has answered at most that many cycles after the cycle that samples {code('start')} (cycle "
             "0); the task's property cards say what answering is. The post-synthesis check holds the netlist to it "
             "too"),
        item((True, False), "a reactive task")) if i]
    kinds_html = "<ul>" + "".join(f"<li>{i}{'.' if k == len(items) - 1 else ';'}</li>"
                                  for k, i in enumerate(items)) + "</ul>"
    return ("<section>" + anchored_heading(2, TASK_PAGE_NUMBERS, "The numbers on a task page")
            + anchored_heading(3, "par-record-under-par", "Par, record and under par")
            + "<p>Par is the score of the task's par design: one design per task, the simplest algorithm for it, "
              "written or adapted and proved by the maintainers (" + par_list_html(tasks) + "). It is the bar to "
              "beat: a design beats par when it is accepted with a score below par's. It stands on the board as a row "
              "of its own, marked par, and is no player's entry. Every other design is an entry: the maintainers' "
              "other proved designs are recorded under a handle like any player's and ranked with them. A proved "
              "design that uses an operator the task bans (proved with that banlist lifted) is drawn as a baseline "
              "for comparison: it is never ranked, never par and never an entry. Record is the best accepted score "
              "so far: par while no submission beats it, so a tie with par leaves the record at par.</p>"
              + ("<p>A task marked Preview has a statement that is still being revised: its designs are shown and "
                 "measured, and its submissions are not ranked until then.</p>"
                 if any(t.preview for t in tasks) else "")
            + "<p>Under par is how far the record is "
              "below par, as a share of par's score: 30% under par means that the record's score is 30% lower than "
              "par's; it is 0% while par is the record.</p>"
              "<p>A design without a weighing on the chosen course has no "
              "score: the tables list it after the scored designs, by its GE columns, and on the routed course a "
              "design waiting for its run says so, and since when it is queued for place and route. A dash in place "
              "of par, record or under par means that par's "
              "design has no score on that course yet. Each course (sky130, ASAP7 placed and routed) has its own par, "
              "record and board, and a score on one is never compared with a score on the other.</p>"
            + anchored_heading(3, "clock-period", "The time, and the clock period")
            + "<p>The time in a score depends on the task's kind (its badge on the task page):</p>" + kinds_html
            + "<p>On a clocked task the area includes the flip-flops. The clock period (what "
            + code("score/ppa.py") + " calls the register-to-register period) is the longest path from an input or a "
              "flip-flop to an output or a flip-flop (clock-to-Q and setup included), so paths from the inputs and to "
              "the outputs count too, not only the paths between two flip-flops. The clock is ideal: no clock tree "
              "and no skew, on sky130. The inputs are driven and the outputs loaded as " + page.link("#scoring", "Scoring")
            + " says: on sky130 the task's input drive behind a 50 ps ramp and 10 fF on each output bit. The sky130 "
              "score counts the cells only: no wires, no place and route. On the routed course the wires and the "
              "clock tree the flow builds count: " + page.link(f"#{ASAP7PNR_ANCHOR}", "How the routed course is scored")
            + ".</p>"
            + anchored_heading(3, "score-chart", "Reading the score chart")
            + "<p>The chart on a task page draws every entry by the date it entered and by its score: the players' "
              "records and par's design, the first entry, dated by when it joined the task. "
              "The step line is the best score so far, the dashed line is par, and a dotted level is the score of a "
              "baseline with a banned operator: a comparison design, never an entry. An entry without a date is not "
              "drawn. The same numbers are in the page's "
              "tables: the Leaderboard (the records, each with its date, and par, with the date it joined the task) "
              "and Baselines.</p></section>")


def par_list_html(tasks):
    """The par design of each listed task, in the rules page's words: '<code>add</code>: <code>add_n</code>, the
    ripple-carry adder; ...' (leaderboard/par.json, leaderboard.py `load_par_table`); the tutorial and a task without a
    par line are left out."""
    table = lb.load_par_table(os.path.join(SVGOLF, "tasks"))
    items = [f"{code(t.name)}: {code(table[t.name]['design'])}, {esc(table[t.name].get('algorithm', ''))}"
             for t in tasks if t.listing == "listed" and t.name in table]
    return "; ".join(items) if items else "none yet"


def time_words(t, unit=""):
    """What the ranked time of task `t` is, with `unit` (' in ns') after the quantity: the critical-path delay
    (combinational), the latency in cycles times the period (a latency kind), the period itself (a reactive task:
    one decision per cycle)."""
    if not metrics.is_clocked(t.task):
        return f"the critical-path delay{unit}"
    if metrics.has_latency(t.task):
        return f"the latency in cycles × the register-to-register clock period{unit}"
    return f"the register-to-register clock period{unit}, one decision per cycle"


def moved_note(here):
    """The one line left of the routed course's banner (decided 2026-11-13: no banner on every page; the course is named
    by the top bar's chooser, and what the banner said is the rules page's "The courses", `courses_html`): what a
    reader who came by an old ?pdk=asap7 link or choice is told, shown only to that reader (pdk.js sets
    `html[data-pdk-moved]`; hidden otherwise), so that the routed numbers are never shown under the old name unsaid."""
    return (f'<p class="pdk-moved-note">{esc(PNR_MOVED)} '
            + page.link(rel_link(here, f"rules.html#{COURSES_ANCHOR}"), "The courses") + ".</p>")


COURSES_ANCHOR = "courses"                  # the rules page's section on the two courses (`courses_html`)


def courses_html():
    """The rules page's section "The courses" (decided 2026-11-13, when the routed course's banner left every page and
    the course's helper lines left the front page): the two courses, where a reader chooses one, what each counts, the
    dash of a design not routed yet, and the old link's notice."""
    return ("<section>" + anchored_heading(2, COURSES_ANCHOR, "The courses")
            + "<p>Every golf score on the site is shown on one of two courses, chosen with the Course menu in the top "
              "bar of every page. The page's address keeps the choice (" + code("?pdk=asap7pnr") + "), and so does the "
              "browser where it allows it; without JavaScript the scores are sky130's.</p><ul>"
            + "<li><strong>sky130</strong>: SkyWater's open 130 nm process, the default course. Its scores count the "
              "cells only: no wires, no place and route (" + page.link("#scoring", "Scoring") + ").</li>"
            + "<li><strong>ASAP7 · placed and routed</strong>: a predictive 7 nm library, never fabricated; each design "
              "placed and routed by OpenROAD, wires included (" + page.link(f"#{ASAP7PNR_ANCHOR}", "How the routed "
                                                                             "course is scored")
            + "). A design not routed yet shows a dash where its number would be, and the reason: one waiting for "
              "its run says \"queued for place and route since\" the date it joined the queue.</li></ul>"
            + "<p>Each course has its own par, record and board, and a score on one is never compared with a score on "
              "the other. Historical ASAP7 measurements remain internal data for binding and estimates; they are not "
              "a public course. " + esc(PNR_MOVED) + "</p></section>")


def pnr_words(here):
    """What the routed course's numbers are, said where they appear (a record's measuring note), with a link to how it
    is scored (the rules page)."""
    link = page.link(rel_link(here, f"rules.html#{ASAP7PNR_ANCHOR}"), "how the routed course is scored")
    return (f"ASAP7 placed and routed: a predictive 7 nm library, never fabricated; the design's ASAP7 netlist placed "
            f"and routed by OpenROAD-flow-scripts, one run, the wires extracted from the layout ({link}).")


SCORE_TERMS = "score-terms"                 # the score card's closed note (its routed copy: "score-terms-asap7pnr")
SCORE_TERMS_TEXT = "score-terms-text"       # its paragraph, which the page head's labels link


def score_definition(t, *, levels=False, undated=0, chart=True):
    """The body of the score card's closed note (decided 2026-11-11): the page's one definition of the score and of
    Par, Record and Under par, in the view's library, with links to the rules page's "The numbers on a task page" for
    the rest. The clock period, the rating build and how to reproduce a score are the rules page's (the card's line
    links them). `levels`: the chart draws baselines; `undated`: how many entries it cannot draw; `chart`: a chart is
    drawn (a preview's card and a card with no weighed design have none)."""
    clocked = metrics.is_clocked(t.task)
    time = time_words(t, " in ns")
    lib = PDK_NAME[t.pdk]
    rules = rel_link(t.page, "rules.html")
    more = " · ".join((page.link(f"{rules}#par-record-under-par", "par, record and under par"),
                       page.link(f"{rules}#clock-period", "the clock period" if clocked else "the time"),
                       page.link(f"{rules}#score-chart", "reading this chart" if chart else "reading the score chart")))
    if t.pdk == COURSE2:
        what = (f"<strong>Score</strong> = area × time on ASAP7 placed and routed: the ASAP7 cell area of the design's "
                f"netlist after place and route in µm² {'(flip-flops and the clock tree included) ' if clocked else ''}"
                f"times {time}, with the wires extracted from the layout, so {esc(combined.UNIT)}. Lower is better. "
                "One run per design; a design not routed yet has no score here. It is this course's ranked number: ")
    else:
        what = (f"<strong>Score</strong> = area × time: the {lib} cell area of the scored netlist in µm² "
                f"{'(flip-flops included) ' if clocked else ''}times {time}, from the pinned flow, so "
                f"{esc(combined.UNIT)}. Lower is better. It counts the cells only: no wires, no place and route. "
                "It is the one ranked number: ")
    return (what
            + "Par (the score of the task's par design, the simplest algorithm: the bar to beat), Record (the best "
            "accepted score so far, par "
            "while no submission beats it), Under par (how far the record is below par, as a share of par's score) and "
            "the leaderboard use it. "
            + "The Pareto "
            "front, area in GE (NAND2 gate equivalents), depth and the other numbers are for exploring, "
            f"under {page.link('#explore', 'compare the designs')}."
            + (" The dotted levels are proved baselines with a banned operator: comparison designs, not rankable, "
               "never entries." if levels else "")
            + ((f" {undated} undated entry is not drawn; the tables below list it." if undated == 1 else
                f" {undated} undated entries are not drawn; the tables below list them.") if undated else "")
            + f" In full on the rules page: {more}.")


def score_note(t, **kw):
    """The score card's line and its closed note under the plot (`score_line`, `score_definition`); the note's id is
    `SCORE_TERMS` and its paragraph's `SCORE_TERMS_TEXT` (the page head's labels link it), both suffixed in the routed
    copy by `both`."""
    return (score_line(t) + page.details("What the score, Par, Record and Under par mean",
                                         f'<p id="{SCORE_TERMS_TEXT}">{score_definition(t, **kw)}</p>', cls="note",
                                         id_=SCORE_TERMS))


def score_desc_tail(t):
    """The score chart's description ends by naming the tables that hold its numbers: Baselines only on a task that
    has that card (a task without baselines has none, 2026-11-11)."""
    if t.baselines:
        return ("The same entries as numbers: the Leaderboard (the records with their dates, and par with the date it "
                "joined the task) and Baselines.")
    return ("The same entries as numbers: the Leaderboard (the records with their dates, and par with the date it "
            "joined the task).")


def score_html(site, t, here):
    """The score card's body: the combined score over time (svgplot.score_chart, on a linear and a
    log axis; charts.js switches), its legend, then one line and a closed note (`score_note`; the entries' numbers are
    the page's tables: the Leaderboard, Par with the date it joined, Baselines).
    With no weighed design, what the score will start from."""
    if t.preview:
        return (f'<div class="chart-slot empty" id="over-time" data-hook="score-chart"><p>This task is a preview: '
                f"nothing of it is ranked yet, so no score history is drawn. Its designs are measured under "
                f"{page.link('#explore', 'compare the designs')}.</p>{score_note(t, chart=False)}</div>")
    es = entries(t)
    lv = [d for d in t.designs if d["kind"] == "baseline" and d["exact"] is not None]
    ms = [m for m in task_metrics(t) if m.key in ("adp", "area_um2", "time_ps")]
    if not es:
        p = par_design(t)
        start = (f"Par is the design {code(t.par['stem'])}, with no {PDK_AXIS[t.pdk]} weighing yet (its extra GE "
                 f"columns: {esc(ge(t.par['score']['area_mge']))}, depth {t.par['score']['depth']})." if p
                 else "There is no par yet.")
        return (f'<div class="chart-slot empty" id="over-time" data-hook="score-chart"><p>No design of this task '
                f"has {PDK_A[t.pdk]} weighing yet, so the chart has nothing to draw: the score needs the "
                f"{PDK_AXIS[t.pdk]} area and time. {start}</p>{score_note(t, chart=False)}</div>")
    p = par_design(t)
    par = {"value": p["m"]["adp"], "label": f"par: {p['name']}, {combined.fmt(p['m']['adp'])} {combined.UNIT}"} \
        if p and p["exact"] is not None else None
    # `brief`: an entry's line in the tooltip of a stack (entries set side by side at one point, svgplot.stacked_entries); a
    # record's names its hash, since one player's records may tie
    pts = [{"id": d["id"], "kind": d["kind"], "date": d["date"], "value": d["m"]["adp"], "score": d["exact"],
            "tip": tip_lines(d, ms), "href": d["href"], "attrs": mark_attrs(d),
            "brief": (f"{d['title']} · " if d.get("title") and d["title"] != d["name"] else "")
            + f"{d['name']} · {kind_text(d)}" + (f" {d['id'][:12]}" if d["kind"] == "record" else "")}
           for d in es]
    levels = [{"id": d["id"], "name": d["name"], "value": d["m"]["adp"], "banned": d["banned"],
               "tip": tip_lines(d, ms), "href": d["href"]} for d in lv]
    until = max([d["date"] for d in t.designs if d["date"]] + [as_of() or ""])
    undated = [d for d in es if not d["date"]]
    named = ""
    if lv:
        named = ('<ul class="levels-list compact-only" aria-label="the baselines drawn as levels">'
                 + "".join(f'<li>{svgplot.legend_icon("baseline", banned=d["banned"])}'
                           f'{page.link(d["href"], code(d["name"]))} {esc(combined.fmt(d["m"]["adp"]))} '
                           f'<span class="muted">{"banned operator, not rankable" if d["banned"] else "proved baseline"}'
                           "</span></li>"
                           for d in sorted(lv, key=lambda d: (-d["exact"], d["id"])))
                 + "</ul>")
    slot = score_slot(pts, par=par, levels=levels, named=named, unit=combined.UNIT, value_fmt=combined.fmt,
                      until=until, title=f"{task_word(t)}: the score of each entry by date",
                      desc_tail=score_desc_tail(t),
                      legend=legend_html({d["kind"] for d in es}, front="the best score so far", par=bool(par),
                                         levels=bool(lv)),
                      note=score_note(t, levels=bool(lv), undated=len(undated)))
    if slot is None:
        return ('<div class="chart-slot empty" id="over-time" data-hook="score-chart"><p>No entry has a date: '
                f"the history of this task cannot be drawn here.</p>{score_note(t, chart=False)}</div>")
    return slot


def score_slot(pts, *, par, levels=(), named="", unit, value_fmt, until, title, desc_tail, legend, note,
               min_days=14):
    """The score card's drawing: the score of each entry by date (svgplot.score_chart; `pts`, `par`, `levels` as it
    takes them) on a linear and a log axis, a wide and a compact drawing of each (charts.js shows one: the scale
    switch, `scale_toggle`, and the page's width), the chart opening on the log axis; then `named` (the levels named
    under a phone's drawing), the `legend` and the `note` under it. A ranked task's page (`score_html`) and an
    exploration task's page (explorepage.score_card_html, which `build_site` hands this function) both draw their
    score card through it. None when no entry has a date (nothing to draw)."""
    svgs = {(log, compact): svgplot.score_chart(
                pts, par=par, levels=levels, log=log, unit=unit, value_fmt=value_fmt, until=until or None,
                compact=compact, min_days=min_days, title=title + (", log scale" if log else ""), desc_tail=desc_tail)
            for log in (False, True) for compact in (False, True)}
    if not svgs[(False, False)]:
        return None
    variants = "".join(
        f'<div class="chart-variant" data-scale="{"log" if log else "linear"}" '
        f'data-size="{"compact" if compact else "wide"}"{"" if log else " hidden"}>{svgs[(log, compact)]}</div>'
        for log in (False, True) for compact in (False, True))
    return (f'<div class="chart-slot" id="over-time" data-hook="score-chart">'
            f'<figure class="chart-figure"><div class="chart-box" data-score-chart>{variants}</div>{named}'
            + legend + "</figure>" + note + "</div>")


def scale_toggle():
    """The score card's linear/log switch, hidden until charts.js shows it; the chart opens on the log axis (decided
    2026-11-24)."""
    return (f'<div class="chart-tools" data-scale-toggle hidden>'
            f'{page.seg(["Linear", "Log"], 1, label_text="scale of the score axis")}</div>')


nocase = page.nocase          # units in small-caps text keep their case (a writeup's table heads too: site/writeup.py)


def heads(*names):
    """Table heads (set in small caps) with their units kept in case: `nocase`."""
    return [page.Html(nocase(esc(n))) if "µ" in n else n for n in names]


def as_of():
    """The date the site is as of: the last commit that changed svGolf (no clock is read), or None
    outside a git checkout."""
    return metrics.commit_date(os.path.join(SVGOLF, "."))


def score_actions(t):
    """The score card's head: the unit, and the linear/log switch (shown by charts.js); the chart opens on the log
    axis (decided 2026-11-24)."""
    tog = scale_toggle() if entries(t) else ""
    return (f'<span class="label">{pdk_text("", "ASAP7 routed · ")}area × time · {nocase(esc(combined.UNIT))} · lower is '
            f'better</span>{tog}')


def explorer_axes(t, ms):
    """The explorer's first pair (x, y): delay (or time) against sky130 area when two designs have
    both, else depth against area in GE."""
    have = lambda a, b: sum(1 for d in t.designs if a in d["m"] and b in d["m"]) >= 2   # noqa: E731
    keys = [m.key for m in ms]
    if "time_ps" in keys and "area_um2" in keys and have("time_ps", "area_um2"):
        return "time_ps", "area_um2"
    return "depth", "area_ge"


def pareto_ids(points):
    """The ids of the entries (par's design, records) that no other entry beats on both axes (lower is better; ties
    kept). A baseline with a banned operator is drawn, never an entry, so never on the front."""
    proved = [p for p in points if p["kind"] != "baseline"]
    return sorted(p["id"] for p in proved
                  if not any(q["x"] <= p["x"] and q["y"] <= p["y"] and (q["x"] < p["x"] or q["y"] < p["y"])
                             for q in proved))


def designs_table(t, ms, designs=None):
    """Every design of the page (or `designs`, a measured point's) with all its numbers, by score;
    the metrics `ms` that at least one of them has."""
    designs = t.designs if designs is None else designs
    ms = [m for m in ms if any(m.key in d["m"] for d in designs)]
    rows = []
    for d in sorted(designs, key=score_key):
        tag = {"reference": page.badge("par" if d["par"] else "par, another proof", "par" if d["par"] else "reference"),
               "record": page.badge("submission", "record"),
               "baseline": page.badge("banned operator, not rankable" if d["banned"] else "proved baseline",
                                      "banned" if d["banned"] else "baseline")}[d["kind"]]
        name = code(d["name"]) if d["kind"] != "record" else esc(d["name"])
        rows.append(page.Row([(page.link(d["href"], name) if d["href"] else name) + " " + tag]
                             + [esc(m.fmt(d["m"].get(m.key))) if m.key in d["m"] else '<span class="muted">–</span>'
                                for m in ms], cls="par-row" if d["par"] else None))
    return page.table(heads("design", *[m.axis() for m in ms]), rows, numeric=tuple(range(1, len(ms) + 1)),
                      cls="designs")


def scored_view(t):
    return next(v for v in t.views if v["scored"])


def scored_word(t):
    """What the scored point's numbers are: ranked, or for a preview (nothing of it ranked) scored."""
    return "scored" if t.preview else "ranked"


def sky_views(t):
    """The task's sizes as sky130 has them (the routed course is measured at the scoring size only)."""
    return (t.states.get("sky130") or {}).get("views") or t.views


def size_control(t, idp):
    """The charts' Size selector (decided 2026-11-13, the owner's UI feedback item 11), hidden with the chart's
    controls until charts.js shows them: the task's sizes in order (`point_views`), the scoring one marked "· scored"
    and chosen; charts.js redraws every design at the size chosen. On the routed course the scoring size alone,
    disabled: other sizes are measured on sky130 only. "" for a task of one size."""
    views = sky_views(t)
    if len(views) < 2:
        return ""
    if t.pdk == COURSE2:
        v = next(v for v in views if v["scored"])
        return (f'<div class="axis-control size-control" title="{esc(SKY130_SIZES_ONLY)}">'
                f'<label class="label" for="{idp}-size">Size</label>'
                f'<select id="{idp}-size" data-size-select disabled title="{esc(SKY130_SIZES_ONLY)}">'
                f'<option value="{esc(v["key"])}" selected>{esc(v["short"])} · scored</option></select></div>')
    opts = "".join(f'<option value="{esc(v["key"])}"{" selected" if v["scored"] else ""} title="{esc(v["full"])}">'
                   f'{esc(v["short"])}{" · scored" if v["scored"] else ""}</option>' for v in views)
    return (f'<div class="axis-control size-control"><label class="label" for="{idp}-size">Size</label>'
            f'<select id="{idp}-size" data-size-select>{opts}</select></div>')


def size_tag(t, here, sep=""):
    """The chart head's tag while charts.js draws another size than the scoring one: "not ranked · N = 64", a link to
    the rules page's "Other sizes" (what is measured there and why it is not ranked), hidden until then and on the
    routed course; `sep` follows it inside (" · " before the head's own words). "" for a task of one size."""
    views = sky_views(t)
    if len(views) < 2:
        return ""
    v = next(v for v in views if v["scored"])
    return (f'<span class="pdk-sky130 size-tag" data-size-tag hidden><a href="{rel_link(here, "rules.html")}#'
            f'{SIZES_ANCHOR}">not ranked · <span data-size-tag-at>{esc(v["short"])}</span></a>{sep}</span>')


def size_missing_item(t):
    """The legend line's item that charts.js fills at another size: how many of the page's designs are not measured
    there ("2 designs not measured at this size"; the reasons on hover). "" for a task of one size."""
    if len(sky_views(t)) < 2 or t.pdk == COURSE2:
        return ""
    return '<li class="size-missing" data-size-missing hidden tabindex="0"></li>'


def and_list(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def explorer_html(site, t, here):
    """The explorer: two metrics of every design against each other, the Pareto front of the
    entries (par's design, records) drawn as a step line. The server draws the first pair (`explorer_axes`) at the
    scored point, which is what a reader without JavaScript sees; charts.js shows the point
    selector, the axis menus and the log switches and redraws the chart from the page's data
    (`page_data`): at the scored point the ranked numbers, at any other size the measured ones
    (leaderboard/sizes/ and score/measured/, `point_views`), the chart head's tag saying "not ranked" (`size_tag`)
    and the legend line how many designs are not measured there; the X axis's "Size" options draw one line per
    design along the sizes instead (score against size on log axes, par's line marked). Under it: every design with
    all its numbers at each size, by score (the older scaling fold, `scaling_html`, follows it: sky130 only)."""
    ms = task_metrics(t)
    if not t.designs:
        return '<p class="empty">Nothing to compare yet.</p>'
    by = {m.key: m for m in ms}
    xk, yk = explorer_axes(t, ms)
    pts = [{"id": d["id"], "kind": d["kind"], "x": d["m"][xk], "y": d["m"][yk], "banned": d["banned"],
            "tip": tip_lines(d, [by[k] for k in ("adp", xk, yk) if k in by]), "href": d["href"],
            "brief": (f"{d['title']} · " if d.get("title") and d["title"] != d["name"] else "")
            + f"{d['name']} · {kind_text(d)}", "axis_tip": tip_lines(d, [by[xk], by[yk]])[2:],
            "attrs": mark_attrs(d)} for d in t.designs if xk in d["m"] and yk in d["m"]]
    xs = svgplot.Scale(min(p["x"] for p in pts), max(p["x"] for p in pts), 0, 1)
    ys = svgplot.Scale(min(p["y"] for p in pts), max(p["y"] for p in pts), 0, 1)
    svg = "".join(
        f'<div class="chart-variant" data-size="{"compact" if compact else "wide"}">'
        + svgplot.scatter_chart(pts, x_label=by[xk].axis(), y_label=by[yk].axis(), x_log=xs.log, y_log=ys.log,
                                x_integer=xk in metrics.INTEGER, y_integer=yk in metrics.INTEGER,
                                front=pareto_ids(pts), compact=compact,
                                title=f"{t.name}: {by[yk].label.lower()} against {by[xk].label.lower()}")
        + "</div>" for compact in (False, True))
    menu = "".join(f'<option value="{esc(m.key)}">{esc(m.axis())}</option>' for m in ms)
    # the X axis's Size options (one per scaling line through the scoring size): charts.js draws the lines
    sizes_menu = "".join(f'<option value="size:{k}">{esc(ax["option"])}</option>'
                         for k, ax in enumerate(size_axes(t))) if t.pdk != COURSE2 else ""

    def axis_control(a, key, log):
        sel = (menu + (sizes_menu if a == "x" else "")).replace(f'value="{esc(key)}"', f'value="{esc(key)}" selected', 1)
        # the Size axis's "÷ par" (charts.js shows it with that axis): each line over par's at the same size
        rel = (' <label class="log-toggle" hidden><input type="checkbox" data-size-rel> ÷ par</label>'
               if a == "y" and sizes_menu and t.par else "")
        return (f'<div class="axis-control"><label class="label" for="explore-{a}">{a.upper()} axis</label>'
                f'<select id="explore-{a}" data-axis="{a}">{sel}</select>'
                f'<span class="toggles"><label class="log-toggle"><input type="checkbox" data-log="{a}"'
                f'{" checked" if log else ""}> log</label>{rel}</span></div>')
    missing = len(t.designs) - len(pts)
    every = {d["kind"] for v in t.views for d in v["designs"]} | {d["kind"] for d in t.designs}
    banned = any(d["banned"] for v in t.views for d in v["designs"]) or any(d["banned"] for d in t.designs)
    kinds = {k for k in every if k != "baseline" or any(not d["banned"] for v in t.views for d in v["designs"]
                                                         if d["kind"] == "baseline")} | ({"banned"} if banned else set())
    tables = page.details("every design with all its numbers, by score"
                          + (f" (at {esc(scored_view(t)['full'])}, {scored_word(t)})" if len(t.views) > 1 else ""),
                          designs_table(t, ms))
    # the other sizes' numbers without JavaScript: one fold, a table per size (2026-11-13: up to seven sizes)
    others = [v for v in t.views if not v["scored"]]
    if others:
        tables += page.details(
            f"every design at the other sizes ({MEASURED}), by score",
            "".join(f'<h3 class="size-head">at {esc(v["full"])}</h3>'
                    + designs_table(t, ms, v["designs"]) for v in others), cls="sizes-fold")
    return (f'<div class="chart-slot" data-hook="explorer">'
            f'<div class="explorer-controls" data-explorer-controls hidden>{size_control(t, "explore")}'
            f'{axis_control("x", xk, xs.log)}{axis_control("y", yk, ys.log)}</div>'
            + f'<figure class="chart-figure"><div class="chart-box" data-explorer>{svg}</div>'
            + legend_html(kinds, front="the Pareto front of the entries", extra=size_missing_item(t))
            + "<figcaption><span data-explorer-caption>Lower is better on both axes. The step line joins the "
              "entries (par's design and the players' records) that no other entry beats on both; a baseline with a "
              "banned operator is shown for scale and never ranked.</span> "
              # the one sign that designs are missing from the plot: hidden while every design has both numbers
              # (charts.js sets `hidden` again when it rewrites the count for other axes)
              f'<span data-explorer-note{"" if missing else " hidden"}>{len(pts)} of {len(t.designs)} designs have '
              f"both numbers{'' if not missing else ' (the rest lack one)'}.</span></figcaption></figure></div>"
            + tables + data_script(page_data(t), "task-data"))


def scaling_metrics(t):
    """The metrics the scaling view offers (those its lines have; not the proof's length, which is one
    number for every point), in the explorer's order; the first is drawn by the server."""
    have = {k for ln in t.lines for p in ln["pts"] for k in p["m"]}
    return [m for m in metric_table(t) if m.key in have and m.key != "proof_lines"]


def scale_ticks(t):
    """The scaling view's x ticks: each point's parameter value, labelled by its name when the
    point has one ('binary16'), else by the value."""
    return [{"x": p["x"], "label": p["label"] or svgplot.tick(p["x"])} for p in t.measured["points"]]


def par_line(t):
    """The scaling line of par (par's design, leaderboard/par.json), or None."""
    if not t.par:
        return None
    return next((ln for ln in t.lines if f"reference/{t.par['stem']}" in ln["ids"]), None)


def line_values(t, ln, m, relative):
    """[(point, value)] of line `ln` for metric `m`: the metric, or with `relative` the metric over
    par's at the same point (points where par has none are left out)."""
    base = {p["key"]: p["m"].get(m.key) for p in par_line(t)["pts"]} if relative else {}
    out = []
    for p in ln["pts"]:
        v = p["m"].get(m.key)
        if v is None:
            continue
        if relative:
            if not base.get(p["key"]):
                continue
            v = v / base[p["key"]]
        out.append((p, v))
    return out


def line_tip(t, ln):
    names = ln["names"]
    what = (f"{len(names)} sizes of one generator: {', '.join(names)}" if ln["family"] else
            f"the same numbers at every point: {', '.join(names)}" if len(names) > 1 else None)
    return [ln["name"], kind_name(ln["kind"], ln["banned"]) + " · " + MEASURED] \
        + ([what] if what else [])


def point_tip(t, ln, p, m, rel=None):
    full = next((v["full"] for v in t.views if v["key"] == p["key"]), p["key"])
    return [ln["name"], full + (" · the scored point" if p["key"] == t.point_key else " · " + MEASURED),
            f"{m.label}: {m.fmt(p['m'][m.key])}" + (f" {m.unit}" if m.unit else "")
            + (f" (×{rel:.2f} par)" if rel is not None else "")]


def scaling_chart(t, m, relative, compact):
    """The scaling view's drawing for metric `m` (svgplot.line_chart), absolute or over par's."""
    ticks = scale_ticks(t)
    tick_label = {tk["x"]: tk["label"] for tk in ticks}
    xv = [p["x"] for p in t.measured["points"]]
    chart_lines = []
    for ln in t.lines:
        vals = line_values(t, ln, m, relative)
        if len(vals) >= 2:
            chart_lines.append({"id": ln["id"], "kind": ln["kind"], "banned": ln["banned"], "name": ln["name"],
                                "href": ln["href"], "tip": line_tip(t, ln),
                                "pts": [{"x": p["x"], "y": v, "tip": point_tip(t, ln, p, m, v if relative else None)}
                                        for p, v in vals]})
    y_label = f"{m.label} ÷ par's" if relative else m.axis()
    return svgplot.line_chart(
        chart_lines, x_label=t.measured["scale"]["label"], y_label=y_label, x_ticks=[tk["x"] for tk in ticks],
        x_fmt=lambda v: tick_label.get(v, svgplot.tick(v)), x_log=min(xv) > 0 and max(xv) / min(xv) >= 4,
        y_integer=m.key in metrics.INTEGER and not relative, compact=compact,
        guide={"y": 1, "label": f"par: {t.par['stem']}"} if relative else None,
        title=f"{t.name}: {m.label.lower()}{' over par' if relative else ''} against {t.measured['scale']['label']}, "
              "one line per design")


def scaling_html(t):
    """The scaling view: one metric against the task's scaling parameter (points.json `scale`), a
    line per design (`scaling_lines`). The server draws the first metric (`scaling_metrics`: the
    score when the designs have one) over par's at each point when par is measured at two points or
    more (1 is par; a line under 1 beats par at that size, so a crossing is where a design starts to
    pay off), with a table of every line at every point; charts.js adds the metric menu, the
    relative and log switches, and redraws it. "" for a task measured at one point."""
    if not t.lines:
        return ""
    sm = scaling_metrics(t)
    if not sm:
        return ""
    m = sm[0]
    pl = par_line(t)
    relative = bool(pl) and sum(1 for p in pl["pts"] if m.key in p["m"]) >= 2
    drawn = [ln for ln in t.lines if len(line_values(t, ln, m, relative)) >= 2]
    one = [ln for ln in t.lines if len(line_values(t, ln, m, False)) < 2]
    svg = "".join(f'<div class="chart-variant" data-size="{"compact" if compact else "wide"}">'
                  + scaling_chart(t, m, relative, compact) + "</div>" for compact in (False, True)) if drawn else ""
    menu = "".join(f'<option value="{esc(k.key)}"{" selected" if k.key == m.key else ""}>{esc(k.axis())}</option>'
                   for k in sm)
    xv = [p["x"] for p in t.measured["points"]]
    x_log = min(xv) > 0 and max(xv) / min(xv) >= 4
    controls = (f'<div class="explorer-controls" data-scaling-controls hidden>'
                f'<div class="axis-control"><label class="label" for="scaling-y">Number</label>'
                f'<select id="scaling-y" data-scaling-metric>{menu}</select>'
                + (f'<label class="log-toggle"><input type="checkbox" data-scaling-relative{" checked" if relative else ""}>'
                   f" ÷ par</label>" if pl else "")
                + f'</div><div class="axis-control"><span class="label">Axes</span>'
                f'<label class="log-toggle"><input type="checkbox" data-scaling-log="x"{" checked" if x_log else ""}> '
                f"log {esc(t.measured['scale']['param'] or 'x')}</label>"
                f'<label class="log-toggle"><input type="checkbox" data-scaling-log="y"> log y</label></div></div>')
    kinds = {ln["kind"] for ln in drawn if ln["kind"] != "baseline" or not ln["banned"]} \
        | ({"banned"} if any(ln["banned"] for ln in drawn) else set())
    scored = scored_view(t)
    heads_ = ["design"] + [v["full"] + (f" ({scored_word(t)})" if v["scored"] else "") for v in t.views]
    rows = []
    for ln in t.lines:
        at = {p["key"]: p for p in ln["pts"]}
        name = esc(ln["name"]) if ln["kind"] == "record" else code(ln["name"])
        if len(ln["names"]) > 1:
            name += f' <span class="cell-meta">{esc(", ".join(ln["names"]))}</span>'
        rows.append([(page.link(ln["href"], name) if ln["href"] else name)]
                    + [esc(m.fmt(at[v["key"]]["m"][m.key])) if v["key"] in at and m.key in at[v["key"]]["m"]
                       else '<span class="muted">–</span>' for v in t.views])
    single = (f" Measured at one point only, so not drawn: {and_list([code(ln['name']) for ln in one])} (in the table)."
              if one else "")
    shared = [ln for ln in t.lines if len(ln["names"]) > 1 and not ln["family"]]
    fams = [ln for ln in t.lines if ln["family"]]
    names_note = ((" A name with +1, +2, … stands for that many more designs with the same numbers at every point "
                   "(the table names them)." if shared else "")
                  + (f" {and_list([code(ln['name']) for ln in fams])} {'is a family' if len(fams) == 1 else 'are families'}"
                     " of fixed-size baselines, one file per size, each drawn as one line." if fams else ""))
    how = (f"{esc(m.label)} of each design over par's ({code(t.par['stem'])}) at the same point, against "
           f"{esc(t.measured['scale']['label'])}: 1 is par, and a line under it beats par at that size, so where two "
           "lines cross one design starts to pay off against the other." if relative else
           f"{esc(m.label)} of each design against {esc(t.measured['scale']['label'])}.")
    # one closed fold (2026-11-11): the measured, unranked numbers are for going deeper; the fold carries the id
    body = (f'<p class="pdk-{COURSE2} pdk-note small">On sky130 on either course: the designs are measured at the '
            "other points on sky130 alone (score/measured/), and the routed course places and routes each design at "
            "the scoring point only.</p>"
            f'<div class="chart-slot" data-hook="scaling">{controls}'
            f'<figure class="chart-figure"><div class="chart-box" data-scaling>{svg}</div>'
            + legend_html(kinds, par=relative)
            + f"<figcaption><span data-scaling-note>{how}</span> One line per design, lower is better: the same proved "
              f"design at each point, through the same pinned flow. {MEASURED.capitalize()}: "
              + ("this task is a preview, so nothing of it is ranked yet." if t.preview else
                 f"the board ranks at {esc(scored['full'])} only.")
              + dashed_note(drawn)
              + f"{names_note}{single}"
              f"{scaling_dropped(t)}"
              "</figcaption></figure></div>"
            + page.details(f"every design at every point: {esc(m.axis())}",
                           page.table(heads(*heads_), rows, numeric=tuple(range(1, len(heads_))), cls="designs")))
    return page.details(f"How the designs scale ({MEASURED})", body, cls="scaling-fold", id_="scaling")


def dashed_note(drawn):
    """The scaling caption's sentence on the baselines' lines (decided 2026-11-12: every baseline shown is proved and
    has a banned operator), "" when none is drawn."""
    base = [ln for ln in drawn if ln["kind"] == "baseline"]
    if not base:
        return ""
    return (" A dashed line with the crossed mark is a proved baseline that uses an operator the task bans, proved "
            "with that banlist lifted: a comparison design, not rankable, never an entry.")


def scaling_dropped(t):
    """The (design, point) pairs the measurement dropped, with the reason, as a sentence."""
    out = []
    names = {k: v["full"] for k, v in ((v["key"], v) for v in t.views)}
    for p in t.measured["points"]:
        names.setdefault(p["key"], point_names(t, p)[1])
    for e in t.measured["designs"]:
        for key, why in sorted((e.get("dropped") or {}).items()):
            out.append(f"{code(e['name'])} at {esc(names.get(key, key))} ({esc(why)})")
    return f" Not measured: {'; '.join(out)}." if out else ""


def leaderboard_html(site, t, here):
    """The leaderboard list (the right column of a task page): the players' ranked records by
    combined score (`score_key`; equal scores share a rank), with par's row (no rank) in its place
    by score: under the records that beat par, above the rest (a record that only ties par is no
    record). The first record is highlighted as the lead only when it beats par (else the record is
    par). With no par score, par's row comes last. The bar is the score against the worst one shown."""
    ranked = sorted((d for d in t.designs if d["kind"] == "record"), key=score_key)
    p = par_design(t)
    par_exact = p["exact"] if p else None
    shown = [d["exact"] for d in ranked + ([p] if p else []) if d["exact"] is not None]
    worst = max(shown) if shown else None

    def beats_par(d):
        return par_exact is None or (d["exact"] is not None and d["exact"] < par_exact)
    rows, prev, rank, par_at = [], None, 0, None
    for k, d in enumerate(ranked, 1):
        if par_at is None and par_exact is not None and not beats_par(d):
            par_at = len(rows)
        if d["exact"] is None or d["exact"] != prev:
            rank, prev = k, d["exact"]
        tags = []
        # an entry whose design file is byte for byte a reference design of tasks/*/reference/ (decided 2026-11-17:
        # marked, never removed or re-ranked)
        if d["sha"] in site.reference_designs:
            tags.append(reference_mark(site.reference_designs[d["sha"]]))
        if d.get("light"):
            tags.append(page.badge("light check", "light"))
        # the player and, under it, the submission's title (decided 2026-11-13: its writeup's, else its file's stem)
        title = f'<span class="board-title">{esc(d["title"])}</span>' if d.get("title") else ""
        rows.append(page.BoardRow(rank, page.link(d["href"], esc(d["name"])) + title,
                                  esc(d["date"]) + (" · " + " ".join(tags) if tags else ""),
                                  combined.fmt(d["m"].get("adp")),
                                  esc(breakdown(d, t) or f"{lb.fmt_ge(round(d['m']['area_ge'] * 1000))} GE, depth {d['m']['depth']}"),
                                  d["exact"] / worst if worst and d["exact"] is not None else None,
                                  "lead" if rank == 1 and d["exact"] is not None and beats_par(d) else None))
    if t.par:
        s = t.par["score"]
        # par's row links par's own page (decided 2026-11-13: no Par card on the task page, so the row is where par is
        # listed; it says when par joined the task, the date the score chart draws it at)
        dest = reference_page(t, t.par)
        name = page.link(rel_link(here, dest), code(t.par["stem"])) if dest else code(t.par["stem"])
        joined = (p or {}).get("date") or reference_date(
            t, t.par, next((r for r in t.ref_records if r["record_hash"] == t.par["record_hash"]), None))
        rows.insert(len(rows) if par_at is None else par_at,
                    page.BoardRow("", name, f"{page.badge('par', 'par')} simplest algorithm"
                                  + (f" · joined {esc(joined[:10])}" if joined else ""),
                                  combined.fmt(p["m"].get("adp")) if p else "–",
                                  esc((breakdown(p, t) if p else "") or f"{lb.fmt_ge(s['area_mge'])} GE, depth {s['depth']}"),
                                  p["exact"] / worst if p and worst and p["exact"] is not None else None, "par"))
    # the baselines with a banned operator (decided 2026-11-30): a row each in its place by score, marked, without a
    # rank (page.BoardRow kind "baseline"); never counted among the entries, never the lead; the bar is clipped at the
    # worst entry's
    exacts = [d["exact"] for d in ranked]
    if t.par:
        exacts.insert(len(exacts) if par_at is None else par_at, p["exact"] if p else None)
    for d in sorted((d for d in t.designs if d["kind"] == "baseline" and d["banned"] and d["exact"] is not None),
                    key=lambda d: (d["exact"], d["stem"])):
        at = next((k for k, x in enumerate(exacts) if x is not None and x > d["exact"]), len(rows))
        rows.insert(at, page.BoardRow("", page.link(d["href"], code(d["name"])),
                                      f"{page.badge('baseline', 'banned')} banned operator · not ranked",
                                      combined.fmt(d["m"].get("adp")), esc(breakdown(d, t)),
                                      min(1.0, d["exact"] / worst) if worst else None, "baseline"))
        exacts.insert(at, d["exact"])
    if t.par and p and p["exact"] is not None:
        par_text = (f"Par, the bar to beat, is the design {code(t.par['stem'])}, the simplest algorithm: "
                    f"{esc(combined.fmt(p['m']['adp']))} {esc(combined.UNIT)} ({esc(breakdown(p, t))}).")
    elif t.par:
        par_text = (f"Par is the design {code(t.par['stem'])}; no design of this task has {PDK_A[t.pdk]} "
                    "weighing yet, so there is no score to beat yet.")
    else:
        par_text = "There is no par yet."
    empty = None
    if not ranked:
        empty = f"<p><strong>No submissions yet.</strong> {par_text}</p>"
    elif not (p and p["exact"] is not None and any(d["exact"] is not None and d["exact"] < p["exact"] for d in ranked)):
        empty = f"<p>No submission beats par yet. {par_text}</p>"
    return page.board(rows, empty_html=empty)


def board_table_html(site, t, here):
    """Every ranked record with all its columns, by score, and the records not ranked (under the
    list)."""
    rows = []
    parts = []
    recs = {r["record_hash"]: r for r in t.ranked()}
    for k, d in enumerate(sorted((d for d in t.designs if d["kind"] == "record"), key=score_key), 1):
        r = recs[d["id"]]
        m = d["m"]
        base = f"tasks/{t.name}/records/{d['id']}"
        rows.append(page.Row([
            str(k), esc(r["player"]), esc(r["submitted_at"]), esc(combined.fmt(m.get("adp"))),
            esc(f"{m['area_um2']:.{3 if t.pdk in A7_PDKS else 1}f}") if "area_um2" in m else "–",
            esc(str(m.get("time_ps", "–"))),
            esc(lb.fmt_ge(r["area_mge"])), str(r["depth"]), str(r["proof_lines"]), assisted(r),
            record_link(t, here, d["id"]), file_links(here, base, (".sv", ".lean"))],
            cls="frontier-row" if k == 1 else None))
    if rows:
        parts.append(page.details("every column: area, time, proof lines, assisted by, files", page.table(
            heads("#", "player", "date", f"score ({combined.UNIT})", "area (µm²)", "time (ps)", "area (GE)", "depth",
                  "proof lines", "assisted by", "record", "files"), rows, numeric=(0, 3, 4, 5, 6, 7, 8))))
    if t.board["unranked"]:
        muted = '<span class="muted">–</span>'
        urows = [[esc(r["player"]), esc(lb.fmt_area(r)) if lb.row_area(r) is not None else muted,
                  esc(str(r["time_ps"])) if r["time_ps"] is not None else muted,
                  esc(lb.fmt_ge(r["area_mge"])), str(r["depth"]),
                  record_link(t, here, r["record_hash"]), esc(unranked_why(t, r))] for r in t.board["unranked"]]
        lib = PDK_AXIS[t.pdk]
        parts.append(page.details(f"not ranked: no {lib} score, or not comparable", (
            f"<p>A record ranks on its {lib} area and time, weighed under the pinned flow, the current {lib} "
            "pins and the task's input drive, at the task's scoring point. These are not comparable until they "
            "are checked again"
            + (" (or, on the routed course, until they are placed and routed: the reason says which)"
               if t.pdk == COURSE2 else "")
            + ".</p>"
            + page.table(heads("player", "area (µm²)", "time (ps)", "area (GE)", "depth", "record", "why"), urows,
                         numeric=(1, 2, 3, 4)))))
    return "\n".join(parts)


def design_of(t, kind, stem):
    return next((d for d in t.designs if d["kind"] == kind and d["stem"] == stem), None)


def vs_par_text(t, d, area_mge):
    """A design against par: on the combined score when both have one; on area in GE when par has
    none (a task without sky130 weighings); else '–'."""
    p = par_design(t)
    if p and p["exact"] is not None:
        if d is None or d["exact"] is None:
            return "–"
        return "±0.0%" if d["exact"] == p["exact"] else f"{(d['exact'] - p['exact']) * 100 / p['exact']:+.1f}%".replace("-", "−")
    return vs_par(area_mge, t.par["score"]["area_mge"]) if t.par and area_mge is not None else "–"


def pnr_waiting(t, sha):
    """What a page says for a design the routed course has no number for because it waits for its run (decided
    2026-11-27, after designs had waited two weeks with only "not placed and routed yet" to show for it): "queued for
    place and route since DATE" (its pending entry's `queued`, leaderboard.py PNR_QUEUED_KEY), "queued for place and
    route" (a pending entry made before the date was kept), or "not placed and routed yet" (no request stored: not in
    the queue). A design that shares another design's run (one run per netlist) waits for that run."""
    e = lb.asap7pnr_run_entry(t.pnr_table, sha) if getattr(t, "pnr_table", None) else None
    if e is None or e.get("status") != "pending":
        return "not placed and routed yet"
    q = lb.asap7pnr_queued(t.pnr_table, sha)
    return f"queued for place and route since {q}" if q else "queued for place and route"


def unranked_why(t, r):
    """The "why" of a row the board does not rank (`board["unranked"]`): its reason, and for a record waiting for its run
    on the routed course whose pending entry says since when, that date: "not routed yet: place and route pending
    (queued since DATE)" (decided 2026-11-27; leaderboard.py `asap7pnr_queued`, as `asap7pnr` notes it)."""
    if r["reason"] != lb.PNR_PENDING:
        return r["reason"]
    rec = next((x for x in getattr(t, "records", ()) if x["record_hash"] == r["record_hash"]), None)
    q = lb.asap7pnr_queued(t.pnr_table, rec["files"]["sv"]["sha256"]) \
        if rec is not None and getattr(t, "pnr_table", None) else None
    return f"{r['reason']} (queued since {q})" if q else r["reason"]


def waiting_html(short):
    """`short` (a reason under a dash) as HTML: "queued for place and route since DATE" on two lines, the date on the
    second, so that the score column stays as narrow as before on a phone (the latest list's score column does not
    wrap, style.css `.board-score`)."""
    head = "queued for place and route since "
    if short.startswith(head):
        return f"{esc(head[:-len('since ')].rstrip())}<br>{esc('since ' + short[len(head):])}"
    return esc(short)


def score_cell(d, t=None):
    """A design's score, or a dash; on the routed course a design without a bound routed result says why under the
    dash (a design waiting for its run: `pnr_waiting`, "queued for place and route since DATE")."""
    if d and "adp" in d["m"]:
        return esc(combined.fmt(d["m"]["adp"]))
    why = (d or {}).get("why")
    if why:
        short = (pnr_waiting(t, d["sha"]) if t is not None and d.get("sha") else "not placed and routed yet") \
            if why == lb.PNR_PENDING else why.split(":")[0]
        return f'<span class="muted">–</span><span class="cell-meta">{waiting_html(short)}</span>'
    return '<span class="muted">–</span>'


def ge_depth_cell(s):
    """The extra GE columns of a score as one cell: '112.000 · 33' (area in GE, depth in gates). The space after
    the dot is a plain one: a table cell does not wrap (td.num), a phone's stacked row may, after the dot."""
    return f"{esc(lb.fmt_ge(s['area_mge']))}\u00a0· {s['depth']}" if s else "–"


def sky_cells(t, d):
    """A design's sky130 area (µm²) and time (ps) cells, the ranked pair (metrics.Metric's format)."""
    by = {m.key: m for m in task_metrics(t)}
    return [esc(by[k].fmt(d["m"][k])) if d and k in d["m"] else '<span class="muted">–</span>'
            for k in ("area_um2", "time_ps")]


def design_cell(name_html, what_html, meta_html=""):
    """The first cell of a references or baselines row: the name with its badges, what the design
    is under it, and an optional muted line (the proof's tactics)."""
    what = f'<span class="cell-what">{what_html}</span>' if what_html else ""
    return f'<span class="cell-name">{name_html}</span>{what}{meta_html}'


def baselines_html(t, here):
    """The Baselines card's body: its lead and, folded, the table (2026-11-11); "" for a task without baselines, which
    then has no Baselines card. Every baseline shown has a banned operator (decided 2026-11-12: one without is an
    entry)."""
    if not t.baselines:
        return ""
    rows = []
    for b in t.baselines:
        s = b["score"]
        flag = page.badge("banned operator", "banned") if b["banned"] else ""
        if s:
            where = ge_depth_cell(s)
        else:
            where = '<span class="muted">' + (f'scored at {esc(", ".join(b["points"]))} only' if b["points"]
                                              else "not scored") + "</span>"
        def cells(b=b, s=s):
            d = design_of(t, "baseline", b["stem"])
            return [score_cell(d, t), *sky_cells(t, d), esc(vs_par_text(t, d, s["area_mge"])) if s and t.par else "–"]
        sky = cells()
        with t.view(COURSE2):
            a7 = cells()
        score, area, time, vsp = (dual(a, b_, inline=True) for a, b_ in zip(sky, a7))
        meta = f'<span class="cell-meta">proof: {b["proof_lines"]} lines</span>'
        dest = baseline_page(t, b) if s else None                  # its page (2026-11-30), when it has a score
        name = page.link(rel_link(here, dest), code(b["stem"])) if dest else code(b["stem"])
        rows.append(page.Row([design_cell(name + " " + flag, md_inline(b["description"]), meta), score,
                              area, time, where, vsp,
                              file_links(here, f"tasks/{t.name}/baselines/{b['stem']}", (".sv", ".lean"))],
                             id_=f"baseline-{b['stem']}"))
    return ("<p><strong>Not rankable.</strong> Proved designs that use an operator the task bans: each comes with a "
            "kernel-checked proof of the task's statement (its <code>.lean</code> beside it), checked with that "
            "banlist lifted (<code>check.py --lift-banlist</code>), which still rejects it, and is scored by the "
            "pinned flow. They show what the forbidden shortcut would score: none is an entry, ranked or par.</p>"
            + page.details("every baseline with its numbers",
                           page.table(heads("design", f"score ({combined.UNIT})", "area (µm²)", "time (ps)",
                                            "GE · depth", "vs par", "files"), rows, numeric=(1, 2, 3, 4, 5),
                                      cls="designs-list", stack=True)))


def reject_group(stage, stages):
    """Which group of REJECT_GROUPS a rejection at `stage` belongs to."""
    if stage in PROOF_STAGES:
        return "at-proof"
    if stage in stages and "solution" in stages and stages.index(stage) < stages.index("solution"):
        return "before-proof"
    return "after-proof"


def rejects_html(site, t, here):
    if not t.rejects:
        return "<p>No rejected designs are recorded for this task.</p>"
    groups = {gid: [] for gid, _, _ in REJECT_GROUPS}
    for r in t.rejects:
        groups[reject_group(r["stage"], site.stages)].append(r)
    summary, parts = [], []
    for gid, title, intro in REJECT_GROUPS:
        rs = groups[gid]
        if not rs:
            continue
        by_stage = {}
        for r in rs:
            by_stage[r["stage"]] = by_stage.get(r["stage"], 0) + 1
        stages = ", ".join(f"{code(s)} {n}" for s, n in by_stage.items())
        summary.append(f'<li>{page.link("#reject-" + gid, esc(title))}: {len(rs)} '
                       f'design{"" if len(rs) == 1 else "s"} <span class="muted">(by stage: {stages})</span></li>')
        items = []
        for r in rs:
            stage = page.link(rel_link(here, f"rules.html#stage-{r['stage']}"), code(r["stage"]))
            text = md_inline(r["description"]) if r["description"] else '<span class="muted">(no description yet)</span>'
            src = read_text(r["sv"])
            # a licence's notices (copyright, permission, changes) must stay with the code: an SPDX identifier
            # (the SRT attacks, Apache-2.0 WITH SHL-2.1) or the MIT grant (the sorter's attacks). The block is then
            # the file byte for byte, so it names the file (`data-src`, which the tests compare with it)
            if "SPDX-License-Identifier" in src or "Permission is hereby granted" in src:
                design = page.details("the design, with its licence and provenance notices",
                                      page.code_block(src, "sv", src=r["sv"]), cls="reveal")
            else:
                design = page.details("the design, with its comments left out",
                                      page.code_block(strip_sv_comments(src), "sv"), cls="reveal")
            items.append(f'<li><p class="reject-head">{code(r["stem"] + ".sv")} '
                         f'<span class="muted">({esc(r["kind"])}, stopped at {stage})</span>: {text}</p>{design}</li>')
        parts.append(f'<h5 id="reject-{gid}">{esc(title)}</h5><p class="muted">{intro}</p>'
                     f'<ul class="rejects">{"".join(items)}</ul>')
    return ("<p>Designs that try to score without meeting the statement (negatives), or that exploit a "
            "place where the proof's reading and the scored netlist could differ (attacks). The checker "
            "stops at the first stage that refuses; each design is listed with that stage.</p>"
            f'<ul class="reject-summary">{"".join(summary)}</ul>' + "".join(parts))


def repo_link(repo_url, repo):
    """The URL of repository path `repo` (see `repo_file`), or None. Inside lean-surfaces,
    `repo_url` is the repository that holds both trees. Standalone, svGolf's files are under
    `repo_url` and lean-surfaces' are not linked (they are the dependency's, at the revision
    lake-manifest.json pins)."""
    if not repo_url:
        return None
    if LAYOUT == "inside":
        return f"{repo_url}/{repo}"
    if repo == "svgolf" or repo.startswith("svgolf/"):
        return f"{repo_url}/blob/HEAD/{repo[len('svgolf/'):]}"
    return None


def site_url(config):
    """config.json `site_url`, the address the site is published at (https, ending in `/`), or None."""
    url = config.get("site_url")
    if url is not None and not (isinstance(url, str) and re.fullmatch(r"https://[^/?#\s]+/(?:[^?#\s]*/)?", url)):
        raise BuildError(f"config.json: site_url {url!r} is not an https address ending in /")
    return url


PREVIEW_IMAGE = "og.png"                    # the link preview's picture (decided 2026-11-17; pixelart.preview_png)
PREVIEW_ALT = ("svGolf: Hardware golf, with proofs. A pixel-art chip lettered SV stands on a golf green beside the "
               "ball and the flag.")


def preview_image(url):
    """Every page's link-preview picture (page.layout `image`): og.png at the site's published address, or None
    without a `site_url` (a preview's picture must be an absolute address)."""
    if not url:
        return None
    return {"url": url + PREVIEW_IMAGE, "type": "image/png", "width": pixelart.PREVIEW_W,
            "height": pixelart.PREVIEW_H, "alt": PREVIEW_ALT}


def page_url(url, path):
    """The published address of the output page `path` (`index.html` as its directory), or None without a
    `site_url`."""
    if not url:
        return None
    if path == "index.html" or path.endswith("/index.html"):
        path = path[:-len("index.html")]
    return url + path


def not_found_page(site):
    """404.html: what the host serves for an address with no page, at any depth, so its links go from the site's
    root (`<base>`, from `site_url`)."""
    web = repo_web(site.config.get("repo_url"))
    links = [("index.html#tasks", "the tasks"), ("rules.html", "the rules"), ("proving.html", "the proving guide")]
    items = "".join(f'<li><a href="{href}">{esc(text)}</a></li>' for href, text in links)
    if web:
        items += f'<li><a href="{esc(web)}">the repository</a></li>'
    body = (page.page_head(title_html="Page not found")
            + page.doc(f"<p>No page at this address. Try one of these:</p><ul>{items}</ul>"))
    site.page("404.html", "Page not found", body, description="No page at this address.", not_found=True,
              header_pdk=False)                    # no scores here, so no course selector (2026-11-12)


def sitemaps(site):
    """sitemap.xml: the published address of every page but the 404 page, in path order; robots.txt (allow all,
    and the sitemap) only where the site is a host's root, since crawlers read robots.txt there and nowhere else
    (RFC 9309, section 2.3). Nothing without a `site_url`."""
    url = site_url(site.config)
    if not url:
        return
    pages = sorted(p for p in site.files if p.endswith(".html") and p != "404.html")
    locs = "".join(f"<url><loc>{esc(page_url(url, p))}</loc></url>\n" for p in pages)
    site.add("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n'
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + locs + "</urlset>\n")
    if urllib.parse.urlsplit(url).path == "/":
        site.add("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {url}sitemap.xml\n")


def repo_web(repo_url):
    """The public repository's web address (no `.git`, no trailing slash), or None."""
    if not repo_url:
        return None
    url = repo_url.rstrip("/")
    return url[:-len(".git")] if url.endswith(".git") else url


def foot_repo(repo_url):
    """The footer's links into the public repository (decided 2026-11-11): the licence, the source, its issues and
    how to contribute; none without a public repository (`repo_url` null: the licence is then plain text)."""
    web = repo_web(repo_url)
    if not web:
        return []
    return [("Apache-2.0", repo_link(web, "svgolf/LICENSE" if LAYOUT == "standalone" else "LICENSE")),
            ("Source", web), ("Issues", f"{web}/issues"),
            ("Contributing", repo_link(web, "svgolf/CONTRIBUTING.md"))]


def issues_md(config):
    """About's "its issues": a link to the public repository's issues, plain words without one."""
    web = repo_web(config.get("repo_url"))
    return f"[its issues]({web}/issues)" if web else "its issues"


# Step 0 of every "How to submit", of the tutorial and of llms.txt: the tools, then the two one-time
# commands. The versions are read from the repository (lean-toolchain, requirements.txt, the flow pin).
# `{library}` is the library's name (config.json `library`, filled by lake_build_cost)
LAKE_BUILD_COST = ("about 6 minutes and 1 GB of disk the first time on a laptop that already had the Lean toolchain, "
                   "and about 20 minutes, plus 8 for elan's first download of the toolchain, on a slower Linux machine "
                   "(README.md's Step 0 says what was measured where): Lake clones {library} (formerly lean-surfaces) "
                   "and its packages from github.com, so it needs network access there, and builds the LeanModels.Sv "
                   "modules svGolf uses; Mathlib is cloned, never built")
# the task page's shorter form (2026-11-11; llms.txt keeps LAKE_BUILD_COST)
LAKE_BUILD_SHORT = ("about 6 minutes and 1 GB of disk the first time on a laptop that already had the Lean toolchain, "
                    "and about 20 minutes, plus 8 for elan's first download of the toolchain, on a slower Linux "
                    "machine, at a peak of 3.75 GB of memory there; it needs network access to github.com, since it "
                    "clones the Lean libraries svGolf builds on (Mathlib is cloned, never built)")


def lake_build_cost(config):
    """LAKE_BUILD_COST with the library's name (plain text: llms.txt)."""
    return LAKE_BUILD_COST.format(library=config["library"]["name"])
LATENCY_KINDS = metrics.LATENCY_KINDS               # check.py's: a clocked task's Goal takes the latency


def prerequisites(site):
    """{"lean", "yosys", "pyslang"}: the pinned versions Step 0 names."""
    lean = read_text("svgolf/lean-toolchain").strip()
    m = re.match(r"Yosys (\S+)", (site.flow or {}).get("yosys") or "")
    yosys = m.group(1) if m else None
    pin = next((ln.strip() for ln in read_text("svgolf/requirements.txt").split("\n")
                if ln.strip() and not ln.startswith("#")), None)
    if yosys is None or pin is None:
        raise BuildError("Step 0: no Yosys version in the flow pin, or no package in svgolf/requirements.txt")
    return {"lean": lean, "yosys": yosys, "pyslang": pin}


def clone_commands(repo_url):
    """How a command block gets to the root of svGolf: the clone (with a public repository), else
    `cd svgolf` from the repository's root."""
    if not repo_url:
        return "cd svgolf\n"
    top = posixpath.basename(repo_url.rstrip("/"))
    top = top[:-len(".git")] if top.endswith(".git") else top
    return f"git clone {repo_url}\ncd {top}" + ("/svgolf\n" if LAYOUT == "inside" else "\n")


YOSYS_RECIPE = "check-yosys"            # the id of Step 0's fold with the rating build's check (a link opens it: site.js)
ASAP7_FETCH = lb.ASAP7_FETCH_CMD        # Step 0's last command: the five pinned ASAP7 files (`add` measures both)


def yosys_recipe(site):
    """The commands that check the rating build after `pip install -r requirements.txt` (score/reference_build.json
    `yosys`): the launcher's self-check, which prints the module's sha256, the package versions and its version line,
    as a player copies it."""
    y = rating_build()["yosys"]
    return ("# once the requirements are installed (below): the module, its packages and its version line\n"
            f"{y['self_check']}\n"
            f"# sha256   {y['sha256']}\n"
            f"# version  {y['version_line']}\n"
            "# ok: the rating build (the same module on every machine)\n")


def step0_html(site, here, id_=None):
    """Step 0: the systems svGolf runs on, what to install (decided 2026-11-17, completed: the virtual environment, whose
    requirements bring the rating build of Yosys since 2026-11-24, bubblewrap on Linux, `gh` for handing a record in),
    then (from the clone) the
    virtual environment, `pyslang`, `lake build` and the liberty, once per machine, and what they cost. Only what the
    repository's own files say. `id_`: an anchor on its first line (`step-0`: How to submit's, or on the tutorial the
    walk-through's, which How to submit there points to)."""
    v = prerequisites(site)
    rating = page.link(rel_link(here, "rules.html") + "#" + RATING_BUILD_ANCHOR, "the rating build")
    sandbox = page.link(rel_link(here, "rules.html") + "#checker-stages", "the checker")
    recipe = page.details("Check the rating build (its module's sha256 and version line)",
                          page.code_block(yosys_recipe(site), "bash", name="yosys " + v["yosys"], term=True),
                          id_=YOSYS_RECIPE)
    tools = ("<ul>"
             f"<li>{page.link('https://github.com/leanprover/elan', 'elan')}, which installs the pinned Lean toolchain "
             f"(<code>{esc(v['lean'])}</code>) on first use;</li>"
             # check/postsynth.py tool(): "the postsynth stage needs Verilator 5, a C++ compiler and make"
             "<li>Verilator 5, a C++ compiler and <code>make</code>, for the post-synthesis check;</li>"
             f"<li>Python 3.12: the block below makes a virtual environment, since a system that manages its own "
             f"Python refuses <code>pip</code> into it, and installs <code>{esc(v['pyslang'])}</code>, the "
             f"SystemVerilog frontend, and Yosys {esc(v['yosys'])}: {rating}, a WebAssembly build that is the same "
             "program on macOS and on Linux, so your numbers are the board's, byte for byte (nothing to build, no "
             "Yosys on PATH needed). Run every later command in the environment. " + recipe + "</li>"
             # README.md "Sandbox": bwrap needs unprivileged user namespaces; not yet checked end to end with Lean
             "<li>on Linux, bubblewrap (<code>bwrap</code>) with unprivileged user namespaces (Debian: "
             "<code>kernel.unprivileged_userns_clone=1</code>; Ubuntu 24.04: an AppArmor profile for "
             f"<code>bwrap</code>): {sandbox} runs the proof and the tools inside it to make a record (on macOS the "
             "sandbox is built in). On Linux it has not yet been checked end to end with Lean.</li>"
             # leaderboard.py cmd_submit: `gh repo fork`, `gh pr create`; without gh it prints the steps (said only
             # where a record can be handed in: `submissions_open`)
             + ("<li>to hand a record in: git and the GitHub command-line tool <code>gh</code>, logged in "
                "(<code>gh auth login</code>). <code>leaderboard.py submit</code> forks the repository and opens the "
                "pull request with them; without <code>gh</code> it prints the steps to do by hand.</li>"
                if submissions_open(site.config) else "") + "</ul>")
    cmds = (clone_commands(site.config.get("repo_url"))
            + "# a virtual environment (pip refuses a system-managed Python)\n"
            "python3.12 -m venv .venv && . .venv/bin/activate\n"
            "python3.12 -m pip install -r requirements.txt\n"
            "# the trusted Lean and the checker's evaluator\n"
            "lake build\n"
            "# the pinned sky130 liberty, checked by its hash\n"
            "python3.12 score/ppa.py --fetch-liberty\n")
    anchor = f' id="{esc(id_)}"' if id_ else ""
    return (f"<p{anchor}><strong>Step 0, once per machine.</strong> svGolf runs on macOS and Linux; Windows is not "
            "supported. Install:</p>" + tools
            + page.code_block(cmds, "bash", name="step 0", term=True)
            + f"<p class=\"small muted\"><code>lake build</code> takes {esc(LAKE_BUILD_SHORT)}. Then the golfing "
            "loop, <code>score/ppa.py</code>, takes about 2 seconds, the check without a proof about 15 seconds and "
            "the whole check about a minute on a laptop; <code>leaderboard.py add</code> runs the whole check again "
            "in full mode, which on a clocked task can take an hour.</p>")


def design_module(t):
    """The `Submission.Design` the checker generates for task `t` (check.py's design_module_text, without
    its trailing unsupported-construct check)."""
    stmt = t.task["statement"]
    if t.kind in LATENCY_KINDS:
        goal = (f"abbrev Goal (lat : …) : Prop :=\n  {stmt['constant']} design.sem lat ∧ "
                "lat <scoring point> = <your latency>")
    else:
        goal = f"abbrev Goal : Prop := {stmt['constant']} design.sem"
    return (f"import LeanModels.Sv.Ingest2\nimport {stmt['module']}\n\nnamespace Submission\n"
            "load_design_sv2 design from \"<the envelope of your .sv>\"\n"
            f"{goal}\nend Submission\n")


# check.py's `-- svgolf-latency: n` header (LATENCY_HEADER, with its one decimal value) and the solution's latency
# definition `Submission.lat` (LATENCY_DEF), as a line of par's proof: the skeleton of a latency kind shows that pair
LATENCY_LINE = re.compile(r"^--[ \t]*svgolf-latency:[ \t]*([1-9][0-9]*)[ \t]*$", re.M)
LATENCY_DEF_LINE = re.compile(r"^def lat [^\n]*$", re.M)
# the v2 reduction a latency kind's proof ends in (SvGolf/SeqV2.lean) and the arguments it takes, in order
LATENCY_REDUCTION = {
    "tx-family": ("TxTask.satisfiedAtV2_of_phases",
                  ("interface, discipline, TerminatesPU, 1 ≤ lat, a", "PhaseModel, the shape at every power-up,",
                   "MooreOutDep (combDeps_of_ffOnly), XSafe; a complete one:")),
    "stream-family": ("StreamTask.satisfiedAtV2_of_phases",
                      ("interface, discipline, TerminatesPU, 1 ≤ count,", "count ≤ lat, spec keeps the length, a",
                       "PhaseModel, the shape at every power-up,", "MooreOutDep (combDeps_of_ffOnly), XSafe; a",
                       "complete one:")),
}


def latency_example(t):
    """(n, the `def lat …` line) of par's proof: the value of its `-- svgolf-latency:` header and its latency
    definition, the skeleton's example of the pair. None without par, or when par's proof has not exactly one of
    each (the skeleton then shows placeholders)."""
    if not t.par:
        return None
    src = read_text(t.par["lean"])
    n, d = LATENCY_LINE.findall(src), LATENCY_DEF_LINE.findall(src)
    return (int(n[0]), d[0]) if len(n) == 1 and len(d) == 1 else None


def latency_skeleton(t, ref):
    """The outline of a latency kind's `Solution.lean`: the header line, the latency definition `lat` (par's as the
    example), and the goal `Goal lat`, whose second conjunct `rfl` closes when the header is `lat` at the scoring
    point; the statement goes through the kind's v2 reduction (`LATENCY_REDUCTION`)."""
    names = [p["name"] for p in t.task["parameters"]]
    ex = latency_example(t)
    n, lat_def = ex if ex else ("<n>", f"def lat ({' '.join(names)} : Nat) : Nat := <your latency>")
    what = (f"-- your latency in cycles, one Nat per parameter (here the\n"
            f"-- reference's, {t.par['stem']}); the header line above is its\n"
            f"-- value at the scoring point, {point_text(t.point)}\n" if ex else
            "-- your latency in cycles, one Nat per parameter; the header\n"
            f"-- line above is its value at the scoring point, {point_text(t.point)}\n")
    reduction, args = LATENCY_REDUCTION[t.kind]
    return (f"-- svgolf-latency: {n}\n"
            "import Submission.Design\n"
            "import SvGolf.SeqV2   -- the v2 reductions, combDeps_of_ffOnly\n\n"
            "namespace Submission\n"
            "open LeanModels.Sv SvGolf\n\n"
            + what
            + f"{lat_def}\n\n"
            "-- in `namespace Submission`, this is\n"
            "-- `theorem Submission.solution : Submission.Goal Submission.lat`\n"
            "theorem solution : Goal lat := by\n"
            "  -- the statement at every in-range point, and `lat` at the\n"
            "  -- scoring point is the header's number (`rfl`)\n"
            "  refine ⟨fun p hp => ?_, rfl⟩\n"
            f"  -- {reduction}:\n"
            + "".join(f"  -- {a}\n" for a in args)
            + f"  -- {ref}\n\n"
            "end Submission\n")


def solution_skeleton(t):
    """The outline of a `Solution.lean` (a skeleton: the proof is the player's): the sv_comb tactics for a
    combinational task, the reactive reduction `ReactTask.satisfiedAt_of_rank` for a reactive one, the latency
    header, `lat` and the v2 phase reduction for a latency kind (`latency_skeleton`)."""
    ref = f"tasks/{t.name}/reference/{t.par['stem']}.lean" if t.par else "a reference proof"
    if t.kind in LATENCY_KINDS:
        return latency_skeleton(t, ref)
    if t.kind == "react-family":
        return ("import Submission.Design\n"
                "import SvGolf.React        -- the reduction, MooreOut\n"
                "import SvGolf.RoundRobin   -- lowest set bit, thermometer\n\n"
                "namespace Submission\n"
                "open LeanModels.Sv SvGolf\n\n"
                "-- in `namespace Submission`, this is\n"
                "-- `theorem Submission.solution : Submission.Goal`\n"
                "theorem solution : Goal := by\n"
                "  intro N hN\n"
                "  -- satisfiedAt_of_rank: interface, discipline, TerminatesPU,\n"
                "  -- a rank model, the power-up shape, XSafe; a complete one:\n"
                f"  -- {ref}\n\n"
                "end Submission\n")
    return ("import Submission.Design\n"
            "import SvGolf.Comb\n"
            "import LeanModels.Sv.CombEqTactic   -- the sv_comb tactics\n"
            "import LeanModels.Sv.CombLib        -- the plain-Lean library\n\n"
            "namespace Submission\n"
            "open LeanModels.Sv LeanModels.Sv.CombView LeanModels.Sv.CombLib\n"
            "open LeanModels.Sv.CombEq SvGolf\n\n"
            "-- in `namespace Submission`, this is\n"
            "-- `theorem Submission.solution : Submission.Goal`\n"
            "theorem solution : Goal := by\n"
            "  -- your proof; a complete one:\n"
            f"  -- {ref}\n\n"
            "end Submission\n")


SEQ_SECTION_NO = 19                                  # PROVING.md's section on the latency kinds (`proving_anchor`)
LIBRARY_SECTION_NO = 6                               # PROVING.md's tables of library lemmas by area (llms.txt links it)


def proving_anchor(number):
    """The anchor of PROVING.md's section `number` on proving.html: its `## <number>. ` heading, slugged as the
    page slugs it, so that a link to it follows the heading's text."""
    m = re.search(rf"^## ({number}\. .+)$", read_text("svgolf/PROVING.md"), re.M)
    if m is None:
        raise BuildError(f"svgolf/PROVING.md: no section '## {number}. …' (the clocked kinds' pages link it)")
    return md.Slugger().slug(m.group(1))


def lean_contract_html(t, here, skeleton=None, library=None):
    """What the Lean file must be: the generated module it imports, a skeleton, what is free. A latency kind's
    goal takes the solution's latency `lat`, pinned at the scoring point by its header line (check.py's
    goal_text). `skeleton`: (href, words) when How to submit's last part, "Proving a new design", shows a Solution.lean (the
    README's skeleton, or the whole file): the contract then points to it rather than show a second skeleton, and
    leaves the proving guide's section to that part's route, which names it (2026-11-09: one statement of each).
    `library`: config.json's, named under the generated module, whose `LeanModels.*` import is its (2026-11-11)."""
    stmt = t.task["statement"]
    first = rel_link(here, "proving.html") + "#0-the-loop"
    if t.kind in LATENCY_KINDS:
        p0 = " ".join(str(t.point[p["name"]]) for p in t.task["parameters"])     # check.py's goal_text order
        goal = (f"<code>Goal lat</code> unfolds to <code>{esc(stmt['constant'])} Submission.design.sem lat ∧ lat "
                f"{esc(p0)} = n</code>: the task's statement of your design at your latency <code>lat</code> (cycles, a "
                f"function of the parameters), and its value at the scoring point ({esc(point_text(t.point))}), the "
                "<code>n</code> of your header line <code>-- svgolf-latency: n</code>, which the score takes as the "
                # check.py parse_latency reads the solution's Lean text, never the .sv
                "cycles (the checker reads the latency from this file, never from the <code>.sv</code>)")
        proves = "<code>Goal lat</code>"
        qualified = "<code>theorem Submission.solution : Submission.Goal Submission.lat</code>"
        fixed = ("the module name <code>Submission</code>, the <code>import Submission.Design</code> header, the "
                 "definition <code>lat</code> (one <code>Nat</code> per parameter, in the task's order), the theorem "
                 "<code>solution : Goal lat</code>@Q and exactly one line <code>-- svgolf-latency: n</code> (n a decimal "
                 "number of cycles, at least 1) are fixed. ")
        seq = rel_link(here, "proving.html") + "#" + proving_anchor(SEQ_SECTION_NO)
        guide = (f"{page.link(seq, f'The proving guide, section {SEQ_SECTION_NO}')}, walks through the clocked route "
                 "on the two references.")
    else:
        goal = (f"<code>Goal</code> unfolds to <code>{esc(stmt['constant'])} Submission.design.sem</code>, the task's "
                "statement of your design")
        proves = "<code>Goal</code>"
        qualified = "<code>theorem Submission.solution : Submission.Goal</code>"
        fixed = ("the module name <code>Submission</code>, the <code>import Submission.Design</code> header and the "
                 "theorem <code>solution : Goal</code>@Q are fixed. ")
        guide = (f"{page.link(first, 'The proving guide, section 0')}, shows the loop: stage the design, print its "
                 "equations with a probe file, then prove." if t.kind != "react-family" else
                 f"{page.link(rel_link(here, 'proving.html') + '#' + REACT_SECTION, 'The proving guide, section 20')}, "
                 "walks through the reactive route on the reference.")
    head = (f"<p><strong>The Lean file.</strong> The checker extracts your <code>.sv</code> itself and writes "
            f"the trusted module <code>Submission.Design</code>; {goal}:</p>"
            + page.code_block(design_module(t), "lean", name="Submission.Design (generated: you never write it)"))
    free = "File names and paths are free (here <code>solution.sv</code> and <code>Solution.lean</code>); "
    # the library its `LeanModels.*` import comes from, named where the imports are shown (decided 2026-11-11)
    if library:
        head += (f"<p>The <code>LeanModels.*</code> modules are {page.link(library['url'], esc(library['name']))}'s, "
                 "the library of ls-sv and its tactics.</p>")
    if skeleton:
        href, words = skeleton
        return (head + f"<p>Your <code>Solution.lean</code> imports it and proves {proves}, as "
                f"{page.link(href, words)}, below, shows. " + free
                + fixed.replace("@Q", f" (in <code>namespace Submission</code>, {qualified})").rstrip() + "</p>")
    return (head + f"<p>Your <code>Solution.lean</code> imports it and proves {proves}:</p>"
            + page.code_block(solution_skeleton(t), "lean", name="Solution.lean (a skeleton)")
            + "<p>" + free + fixed.replace("@Q", "") + guide + "</p>")


def unproved_latency(t):
    """The `--latency` value of a latency kind's `--unproved` run in the commands shown (check.py refuses that run
    without one, a usage error): par's latency at the scoring point (`latency_example`), else a placeholder.
    None for a task whose goal takes no latency (check.py refuses `--latency` there)."""
    if t.kind not in LATENCY_KINDS:
        return None
    ex = latency_example(t)
    return str(ex[0]) if ex else "YOUR_LATENCY"


def wrap_command(cmd, width=58):
    """A one-line shell command as lines of at most `width` characters, each but the last ending in ` \\`, the
    next indented by four spaces (How to submit's code block sits in a column)."""
    lines = [""]
    for w in cmd.split(" "):
        if lines[-1].strip() and len(lines[-1]) + 1 + len(w) > width:
            lines.append("    " + w)
        else:
            lines[-1] = f"{lines[-1]} {w}" if lines[-1].strip() else lines[-1] + w
    return " \\\n".join(lines) + "\n"


def wrap_comment(text, width=60):
    """A `# comment` line of How to submit's code block as lines of at most `width` characters, the next ones
    starting `#    `, as the step comments are written."""
    lines = []
    for w in text.split(" "):
        if lines and len(lines[-1]) + 1 + len(w) <= width:
            lines[-1] += " " + w
        else:
            lines.append(("#    " if lines else "# ") + w)
    return "\n".join(lines) + "\n"


def submit_commands(t, card=None):
    """The four commands of a task's "How to submit", from the root of svGolf (Step 0 got there): the golfing loop,
    1. the run without a proof, 2. the real check, 3. the record. With `card` (the task's NewDesignCard) the first two
    are the card's own (`NewDesignCard.commands`: the README's, with the options its proof route uses), so the page
    shows one form of each command; without, a clocked task is weighed through the clocked flow (`--seq`; its time is
    the register-to-register period) and a latency kind's `--unproved` run takes the latency it means to claim
    (`--latency n`, par's as the example)."""
    name = t.name
    # check.py: incomplete_reasons (light postsynth), then "check: accepted, but the check was INCOMPLETE"
    real = ("# the real check: prints \"accepted\": true; its\n"
            "#    post-synthesis check is LIGHT by default (a subset of\n"
            "#    the vectors, for local feedback), so stderr also says\n"
            "#    \"accepted, but the check was INCOMPLETE ...\n"
            "#    leaderboard.py add runs the full check itself\":\n"
            "#    expected, step 3 is that command\n"
            f"python3.12 check.py tasks/{name} solution.sv Solution.lean\n")
    record = ("# record it: the whole check again, full and sandboxed\n"
              f"python3.12 leaderboard/leaderboard.py add --task {name} \\\n"
              "    --player YOUR_HANDLE --assisted-by \"TOOL OR MODEL\" \\\n"
              "    --sv solution.sv --lean Solution.lean \\\n"
              "    --notes \"YOUR DESIGN IN ONE LINE\"\n")
    par_n = unproved_latency(t)
    if card is not None:
        (golf_cmd, golf_note), (check_cmd, check_note) = card.commands(name)
        golf = (wrap_comment("the golfing loop, no Lean" + (f": {golf_note}" if golf_note else ""))
                + wrap_command(golf_cmd))
        given = re.findall(r"(?<!\S)--latency (\S+)", check_cmd)
        # check.py's usage rule: `--latency n` exactly on a latency kind's --unproved run
        if len(given) != (1 if par_n is not None else 0):
            raise BuildError(f"{card.where}: its run without a proof must give `--latency n` "
                             + ("once (the task's goal takes a latency)" if par_n is not None else
                                "never (the task's goal takes no latency)"))
        n = given[0] if given else None
        step1 = wrap_command(check_cmd)
        note = f"#    {check_note}\n" if check_note else ""
    else:
        golf = ("# the golfing loop: ranked area and period in seconds, no Lean\n"
                f"python3.12 score/ppa.py solution.sv --task tasks/{name} \\\n"
                "    --seq --path\n" if metrics.is_clocked(t.task) else
                "# the golfing loop: ranked area and delay, ~2 s, no Lean\n"
                f"python3.12 score/ppa.py solution.sv --task tasks/{name} \\\n"
                "    --no-mapped --path\n")
        n = par_n
        step1 = (f"python3.12 check.py tasks/{name} solution.sv --unproved\n" if n is None else
                 f"python3.12 check.py tasks/{name} solution.sv --unproved \\\n    --latency {n}\n")
        note = ""
    return (golf
            + "# 1. no proof needed; never accepts; exits 0 when every\n"
            + ("#    stage passed, ending with area x time and par\n" if n is None else
               "#    stage passed, ending with area x time and par;\n"
               "#    --latency: the cycles you mean to claim"
               + (f" ({n}: par's)\n" if n == par_n and n.isdigit() else "\n"))
            + note + step1
            + "# 2. " + real[2:]
            + "# 3. " + record[2:])


def handle_max():
    """The longest handle leaderboard.py takes, read from its PLAYER_RE (a first letter or digit, then up to n of
    letters, digits and `._-`): what "How to submit" says of YOUR_HANDLE. Another shape of the rule fails the build."""
    m = re.fullmatch(r"\[A-Za-z0-9\]\[A-Za-z0-9\._-\]\{0,(\d+)\}", lb.PLAYER_RE.pattern)
    if m is None:
        raise BuildError(f"leaderboard.py's PLAYER_RE {lb.PLAYER_RE.pattern!r} is not the rule How to submit states")
    return 1 + int(m.group(1))


def ppa_loop_html(t, step="step 1"):
    """What score/ppa.py does and does not check, under How to submit's commands on a page without a "Start a new
    design" card (the tutorial's); a page with one says it under the card's text on its two commands, NEW_DESIGN_PPA.
    `step`: the step that checks without a proof (the tutorial's walk-through numbers it 3)."""
    seq = " (with <code>--seq</code>, the clocked flow, the register-to-register period)" if metrics.is_clocked(t.task) \
        else ""
    return ("<p><code>score/ppa.py</code> is the inner loop of golfing: it runs the source gate and the pinned flow and "
            f"prints the ranked numbers, <code>area_um2_sky130</code> and <code>delay_ps_sky130</code>{seq}. "
            "The routed ASAP7 course is reported separately when a placed-and-routed result exists. It does "
            "not check the banlist, the 4-state rules, whether ls-sv can read the design, the post-synthesis simulation "
            f"or the task's function, and needs no proof: run {step} before you prove.</p>")


# the same facts under the "Proving a new design" card's text on its two commands (which How to submit shows first;
# that text says what the first one prints, and step 1's comment what the second ends with)
NEW_DESIGN_PPA = ("<code>score/ppa.py</code> is the inner loop of golfing; its ranked numbers are "
                  "<code>area_um2_sky130</code> and <code>delay_ps_sky130</code> in what it prints. "
                  "The routed ASAP7 course is reported separately when a placed-and-routed result exists. It runs only the "
                  "source gate and the pinned flow: it does not check the banlist, the 4-state rules, whether ls-sv can "
                  "read the design, the post-synthesis simulation or the task's function. Step 1 does, still without a "
                  "proof.")


def commands_once(t, body_html, cmds):
    """Each command How to submit shows (`cmds`, its code block, and the copy of par's pair) is on the task page once
    and in one form (2026-11-09: each fact once; 2026-11-11: How to submit holds all four): a command is known by its
    program and first arguments (`python3.12 check.py tasks/<t> solution.sv --unproved`), so a second form of it
    anywhere on the page fails the build. Not on the tutorial, whose walk-through runs them again on purpose."""
    if t.listing == "tutorial":
        return
    joined = lambda x: x.replace(" \\\n    ", " ")            # noqa: E731  (wrap_command's continuation lines)
    text = joined(html.unescape(re.sub(r"<[^>]+>", "", body_html)))
    for ln in (joined(cmds) + reference_copy(t)).split("\n"):
        if not ln or ln.startswith("#"):
            continue
        key = " ".join(ln.split()[:5])
        # the program and its arguments, also without the interpreter (`score/ppa.py solution.sv --task tasks/<t>`)
        bare = key.split(" ", 1)[1] if key.startswith("python3.12 ") else key
        for k in dict.fromkeys((key, bare)):
            n = len(re.findall(rf"{re.escape(k)}(?![\w/.-])", text))
            if n != 1:
                raise BuildError(f"{t.page}: How to submit's command `{k} ...` is on the page {n} times; each "
                                 "command is on a task page once, in How to submit")


def submit_html(site, t, repo_url, card=None, skeleton=None, checks="", fresh=""):
    """How to submit, the path of a first submission (2026-11-11): the two files;
    Step 0 (on the tutorial a pointer to the walk-through's); the copy of par's pair to start from; the four
    commands; what "done" is; where the record goes and the handle; then, folded, what the first two commands do,
    the Lean file and the sandbox (2026-11-11: what is needed to act stays visible, the explanations fold); last,
    on a task with a card, "Proving a new design" (decided 2026-11-11: the card's content is How to submit's last
    part, no card of its own). Without a public repository (`repo_url` null) only the local flow is shown; with
    one, the clone and the pull request. `card`: the task's "Proving a new design" card (NewDesignCard), whose two
    commands are the first two here and whose text on them (`checks`, new_design_parts) follows them; `skeleton`:
    (href, words) of the card's Solution.lean, which the Lean file then points to rather than show a second one;
    `fresh`: the card's own part as the page shows it (new_design_parts), or "" for none."""
    here = t.page
    data_dir = f"leaderboard/data/{t.name}/"
    lat = t.kind in LATENCY_KINDS
    cmds = submit_commands(t, card)
    if submissions_open(site.config):
        # the record route (HANDOFF_MD), then this task's submit command
        intro = ""
        where = f"<code>{esc(data_dir)}</code>, the directory a pull request adds."
        # the command that hands a record in is a block with a Copy button, as steps 0 to 3 are (decided 2026-11-12)
        submit_cmd = f"python3.12 leaderboard/leaderboard.py submit --task {t.name} --record HASH"
        hand = (f"<p><strong>Hand it in</strong>: {md_inline(HANDOFF_MD)} With <code>HASH</code> as step 3 prints it "
                "(<code>--dry-run</code> first shows the steps and the pull request's text, and changes nothing):</p>"
                + page.code_block(f"{submit_cmd} --dry-run\n{submit_cmd}\n", "bash", name="shell", term=True)
                + "<p>For a private trial, add <code>--data-dir DIR</code> to step 3: the record then goes to "
                "<code>DIR</code> and the board stays as it is.</p>")
    else:
        intro = f"<p>{md_inline(handoff_md(site.config))}</p>"
        where = f"<code>{esc(data_dir)}</code> on your machine; nothing is sent anywhere."
        hand = ""
    # the two files (interface_html, lean_contract_html), before Step 0; after it, par's pair as the start (the
    # tutorial's walk-through, above, copies its own pair)
    files = ("<p><strong>You hand in two files</strong>: <code>solution.sv</code>, a module with the exact header "
             f"under {page.link('#interface', 'Interface')}, and <code>Solution.lean</code>, a Lean 4 proof that it "
             f"meets {page.link('#spec', 'the trusted statement')}" + (", at the latency you declare" if lat else "")
             + ".</p>")
    copy = reference_copy(t) if t.listing != "tutorial" else ""
    # par's design adapted from licensed code (licence_ids, as the Files card says): the copy keeps its notice
    lic = licence_ids(read_text(t.par["sv"])) if copy else []
    keep = (f". Its header carries a licence notice ({', '.join(code(i) for i in lic)}): keep it in your copy. Copy it"
            if lic else ": copy it")
    start = (f"<p><strong>Start from the reference pair</strong> under {page.link('#files', 'Files')}, "
             f"{code(t.par['stem'])}, a complete and accepted one{keep}, from the same directory:</p>"
             + page.code_block(copy, "bash", name="shell", term=True)) if copy else ""
    proof = f"write its proof ({page.link('#new-design', NEW_DESIGN)}, below)" if card else \
        f"write its proof (the {page.link(rel_link(here, 'proving.html'), 'proving guide')} shows how)"
    then = (f"<p><strong>Then, for each design</strong>, from the same directory: find it without Lean and check it once "
            f"without a proof (the golfing loop and step 1), {proof}, then check the pair and record it (steps 2 and "
            "3):</p>")
    # leaderboard.py cmd_add: "added <task>/<hash12>: <player>, <score>, ..." once the record is written, else
    # "REFUSED: the submission was not added:" with the reasons; where to read a refusal: the checker's stages, the
    # refusal register, the task's rejected designs
    stages = page.link(rel_link(here, "rules.html") + "#checker-stages", "the checker's stages")
    done = (f"<p><strong>Done</strong>: step 3 prints <code>added {esc(t.name)}/HASH: YOUR_HANDLE, …</code> once the "
            "pair has passed the whole check, full and sandboxed, and its record is written; otherwise it prints "
            f"<code>REFUSED</code> with the reasons and records nothing (what each stage refuses: {stages}; what to "
            f"write instead: {page.link(rel_link(here, 'refusals.html'), 'Refusals')}; examples: "
            f"{page.link('#does-not-count', 'What does not count')}). Step 2's "
            "<code>\"accepted\": true</code>, with its INCOMPLETE line, is feedback for you, not a record.</p>")
    # the card's text on its two commands, under a lead-in that names them as How to submit's first two
    lead_in = "<strong>The golfing loop and step 1</strong>, the first two commands above. "
    checks = f"<p>{lead_in}{checks[3:]}" if checks.startswith("<p>") else (f"<p>{lead_in}</p>{checks}" if checks else "")
    loop = (checks + f"<p>{NEW_DESIGN_PPA}</p>") if card else ppa_loop_html(t)
    after = ("<p>Step 3 writes the record's three files (<code>.json</code>, <code>.sv</code>, <code>.lean</code>, "
             f"named by its hash) to {where} Repeat <code>--assisted-by</code> for each tool or AI system that "
             "helped, or leave it out.</p>"
             # leaderboard.py: PLAYER_RE (handle_max fails the build on another shape of it), MAX_NOTES; the record
             # page's "player" and "notes" rows, the board's player
             f"<p><code>YOUR_HANDLE</code> is your public name on the board and the record's page. It is 1 to "
             f"{handle_max()} characters: the letters a to z and A to Z, the digits, <code>.</code> <code>_</code> or "
             "<code>-</code>, the first a letter or a digit. <code>--notes</code> is one optional line (at most "
             f"{lb.NOTES_SHORT_MAX} characters since {lb.NOTES_SHORT_FROM}: what the design is; the story goes in the "
             "writeup) shown on the record's page."
             # leaderboard.py add_submission: --from-check only outside leaderboard/data; README "Official records"
             + (" In a private trial (<code>--data-dir DIR</code>), <code>add --from-check RESULT.json</code> records "
                "the JSON that a <code>check.py … --postsynth full --ppa require</code> run printed instead of "
                "checking again; the board's own <code>leaderboard/data/</code> refuses a stored result."
                if repo_url else "") + "</p>"
             # decided 2026-11-13 (the owner's UI feedback item 3): every golfer and agent is asked for a writeup
             + f"<p>{md_inline(writeup_ask(site.config).replace('Write it up:', '**Write it up**:', 1))} "
             + page.link(rel_link(t.page, f"rules.html#{WRITEUPS_ANCHOR}"), "What a good writeup holds") + ".</p>"
             # decided 2026-11-25: the rules for a record, behind one link (the task page shows the step, the rules
             # page the definitions), where a record can be handed in
             + ("<p><strong>Before you hand it in</strong>: "
                + page.link(rel_link(t.page, f"rules.html#{RULES_ANCHOR}"), "the rules for a record")
                + ": no score numbers in the notes or the design's comments, the record or reference design you built "
                "on named, with its copyright and licence lines kept, a header comment of your own. <code>add</code>, "
                "<code>submit</code> and the pull request's check enforce them.</p>"
                if submissions_open(site.config) else ""))
    sandbox = ("<p><code>leaderboard.py add</code> runs the check with <code>--sandbox require</code>: the "
               "proof's Lean, the extractor, Yosys and Verilator must run inside the operating system's "
               "sandbox (Seatbelt on macOS, bubblewrap on Linux). Where that sandbox is missing or fails its "
               "self-test, the check stops with an infrastructure error and nothing is recorded. On such a "
               "machine, <code>--sandbox auto</code> runs the check without it (and says so on stderr), and "
               "<code>--sandbox off</code> skips it: your proof file then runs with your own privileges, and "
               "the record is for your own use, since an official record is made with the sandbox or not at "
               "all. <code>add</code> also weighs the ranked sky130 numbers, which need the pinned liberty "
               "(Step 0). On a shared machine whose Lean calls go through a wrapper, set "
               "<code>SVGOLF_LEAN_WRAP</code>; <code>check.py</code> and <code>leaderboard.py</code> both read "
               "it, and <code>SVGOLF_LEAN_WRAP_ONCE=1</code> takes the wrapper once for a whole run.</p>")
    # the tutorial's walk-through, above, has Step 0 (its id), word for word the same: here a pointer to it
    step0 = (f'<p><strong>Step 0, once per machine</strong>: in {page.link("#step-0", "Your first submission")}, '
             "above.</p>" if t.listing == "tutorial" else step0_html(site, here, id_="step-0"))
    lean_parts = ("the module, the import, <code>def lat</code>, the theorem, the latency line; the latency is "
                  "declared here, never in the <code>.sv</code>" if lat else "the module, the import, the theorem")
    # the routed course only (2026-11-11/12): its par is a routed number, and the commands print sky130's
    a7_cmds = (f'<p class="pdk-{COURSE2} pdk-note small">The commands print sky130 numbers; a record\'s routed ASAP7 '
               "numbers come from one place-and-route run made after it is recorded (" + page.link(
                   rel_link(here, f"rules.html#{ASAP7PNR_ANCHOR}"), "how the routed course is scored")
               + ").</p>")
    # the last part, on a task with a card: the route of a design of your own (decided 2026-11-11)
    new = (f'<section id="new-design" class="nd-part"><h3>{esc(NEW_DESIGN)} <a class="anchor" href="#new-design" '
           f'aria-label="link to this section">#</a></h3>{fresh}</section>') if fresh else ""
    if t.listing == "tutorial":
        return go_public_html(site, t, here, intro=intro, files=files, a7_cmds=a7_cmds, done=done, after=after,
                              hand=hand, sandbox=sandbox, lean_parts=lean_parts, skeleton=skeleton)
    return (intro + files + step0 + start + then + a7_cmds
            + page.code_block(cmds, "bash", name="shell", term=True) + done + after + hand
            + page.details("What the golfing loop and step 1 check, and what only step 1 catches", loop)
            + page.details(f"The Lean file: what <code>Solution.lean</code> must contain ({lean_parts})",
                           lean_contract_html(t, here, skeleton=skeleton, library=site.config["library"]))
            + page.details("the sandbox, and machines without one", sandbox)
            + new)


GO_PUBLIC = "To go public"


def go_public_html(site, t, here, *, intro, files, a7_cmds, done, after, hand, sandbox, lean_parts, skeleton):
    """The tutorial's How to submit (decided 2026-11-17, one instruction set): its walk-through, above, runs every
    command with what it prints and ends in a private trial (the reference is par's design), so this, its last part,
    says only how a design of your own goes public: the record without `--data-dir`, naming the tools that helped and
    the design in one line, what "done" is, the handle and the writeup, the hand-in where a record can be handed in,
    and the folds of How to submit (what the golfing loop checks, the Lean file, the sandbox), each step named by
    the walk-through's number. The parts are How to submit's own (`submit_html`), renumbered."""
    n = t.name
    record = (f"python3.12 leaderboard/leaderboard.py add --task {n} \\\n"
              "    --player YOUR_HANDLE --assisted-by \"TOOL OR MODEL\" \\\n"
              "    --sv solution.sv --lean Solution.lean \\\n"
              "    --notes \"YOUR DESIGN IN ONE LINE\"\n")
    lead = ("<p>The reference is par's own design, so step 6 above is a private trial: it records nothing on the "
            "board. An entry is a design of your own, one that differs from par's: change <code>solution.sv</code> "
            "(Then golf, above), check it without a proof and then with your proof (steps 3 and 5), and record it "
            "without <code>--data-dir</code>, naming each tool or AI system that helped and the design in one line:</p>")
    renumber = (("step 3 prints", "it prints"), ("Step 2's", "Step 5's"), ("Step 3 writes", "It writes"),
                ("as step 3 prints it", "as the record prints it"), ("add <code>--data-dir DIR</code> to step 3",
                                                                    "add <code>--data-dir DIR</code>, as in step 6"))
    for old, new_ in renumber:
        done, after, hand = (x.replace(old, new_) for x in (done, after, hand))
    head = (f'<h3>{esc(GO_PUBLIC)} <a class="anchor" href="#submit" aria-label="link to this section">#</a></h3>')
    return (f'<section id="submit" class="go-public">{head}' + intro + files + lead + a7_cmds
            + page.code_block(record, "bash", name="shell", term=True) + done + after + hand
            + page.details("What the golfing loop and step 3 check, and what only step 3 catches",
                           ppa_loop_html(t, step="step 3"))
            + page.details(f"The Lean file: what <code>Solution.lean</code> must contain ({lean_parts})",
                           lean_contract_html(t, here, skeleton=skeleton, library=site.config["library"]))
            + page.details("the sandbox, and machines without one", sandbox) + "</section>")


def preview_html(t):
    """A preview's status line: why its submissions are not ranked yet (content/tasks/<t>.json)."""
    return f'<p class="preview-note"><strong>Preview.</strong> {md_inline(t.preview_note)}</p>'


PROBE_FILE = """\
import Submission.Design
import SvGolf.Comb
import LeanModels.Sv.CombEqTactic
import LeanModels.Sv.CombLib

namespace Submission
open LeanModels.Sv LeanModels.Sv.CombView LeanModels.Sv.CombLib LeanModels.Sv.CombEq SvGolf

example (N : Nat) (hN : 1 ≤ N) : CombDesign (design.sem N) := by
  sv_structure?
  sv_structure
  all_goals (intros; omega)

end Submission
"""

# What each step of the tutorial prints (tutorial_html), as measured on the tutorial's reference with the
# checker of this revision; `@KEY@` tokens are filled from the data (the numbers of the par design).
TUTORIAL_OUT = {
    "ppa": ("{\n"
            "  \"ppa\": {\n"
            "    ...\n"
            "    \"area_um2_sky130\": @AREA@,\n"
            "    ...\n"
            "    \"delay_ps_sky130\": @PS@,\n"
            "    ...\n"
            "  },\n"
            "  \"score\": {\n"
            "    \"area_ge\": @GE@,\n"
            "    ...\n"
            "    \"depth\": @DEPTH@,\n"
            "    ...\n"
            "}\n"),
    "unproved": ("stdout (excerpt):\n"
                 "{\"accepted\": false, \"stage\": \"unproved\", \"unproved_ok\": true,\n"
                 " \"notes\": [\"--unproved: every check that needs no proof passed (source, extract, banlist, "
                 "fourstate, design, score, postsynth); the proof stages were not run, so the design is not "
                 "accepted\"],\n"
                 " \"dev_hint\": \"cd ... && LEAN_PATH=stage/build lake env lean <YourFile>.lean ...\", ...}\n"
                 "stderr: one line as each long stage starts (check: <stage> ...), then last:\n"
                 "@HEADLINE@\n"),
    "probe_file": PROBE_FILE,
    "probe": None,                                # no listing measured for the tutorial: the text says what it shows
    "full": ("stdout (excerpt):\n"
             "{\"accepted\": true, \"stage\": \"done\", \"errors\": [],\n"
             " \"ppa\": {\"area_um2_sky130\": @AREA@, \"delay_ps_sky130\": @PS@, ...}, ...}\n"
             "stderr, last:\n"
             "@HEADLINE@\n"),
    "add": ("added @TASK@/<hash>: YOUR_HANDLE, @AREAX@ um^2, @PS@ ps (@GEX@ GE, depth @DEPTH@), @LINES@ proof lines "
            "-> my-records/@TASK@/<hash>.json\n"
            "  post-synthesis check: full mode (@VECTORS@ vectors)\n"
            "  the ranked sky130 score (A0', @PPAV@): @AREA@ um^2, @PS@ ps (area x time @AXT@ um2*ns); "
            "input drive @DRIVE@\n"
            "  ...\n"),
}


def fill_out(text, **values):
    """An expected output of the tutorial (`TUTORIAL_OUT`) with its `@KEY@` tokens filled from the data."""
    for k, v in values.items():
        text = text.replace(f"@{k}@", str(v))
    if re.search(r"@[A-Z0-9]+@", text):
        raise BuildError(f"TUTORIAL_OUT: an unfilled token in {text[:60]!r}")
    return text


def walk_reference(site, t):
    """The proved reference the tutorial's walk-through copies: content/tasks/<t>.json's `walk_through` (the stem of
    a reference whose design is par's, byte for byte, so that every number the steps print is its own; the tutorial
    names its shortest proof of that design there), else par itself."""
    src = f"{CONTENT}/tasks/{t.name}.json"
    stem = (site.content(f"tasks/{t.name}.json") or {}).get("walk_through")
    if not stem:
        return t.par
    ref = next((r for r in t.refs if r["stem"] == stem), None)
    if ref is None:
        raise BuildError(f"{src}: walk_through {stem!r} is not one of the task's proved references")
    if not t.par or ref["sha256"] != t.par["sha256"]:
        raise BuildError(f"{src}: walk_through {stem!r} is not par's design (the steps print par's numbers)")
    return ref


def tutorial_html(site, t, here):
    """The tutorial's walk-through: a first submission, every command with what it prints (`TUTORIAL_OUT`:
    the shape of each output, measured on the reference; the numbers come from the data). The pair it copies is
    `walk_reference`'s."""
    p = par_design(t)
    m = p["m"] if p else {}
    walk = walk_reference(site, t)
    stem = walk["stem"] if walk else "band"
    area, ps = m.get("area_um2"), m.get("time_ps")
    rec = next((r for r in t.ref_records if t.par and r["record_hash"] == t.par["record_hash"]), {})
    headline = check_headline(t, p)
    n = t.name

    def step(title, intro_html, cmd, out=None, out_name="what it prints", fold=None):
        """One numbered step; `fold`: the step is optional, and shows only this summary until opened."""
        body = intro_html + page.code_block(cmd, "bash", name="shell", term=True)
        if out:
            body += page.code_block(out, None, name=out_name)
        if fold:
            return f"<li>{page.details(fold, body, cls='walk-fold')}</li>"
        return f"<li><h3>{title}</h3>{body}</li>"
    out = TUTORIAL_OUT
    steps_html = "".join([
        step("Copy the reference pair",
             "<p>The task's own design and proof are a complete, accepted submission. Start from them.</p>",
             f"cp tasks/{n}/reference/{stem}.sv solution.sv\ncp tasks/{n}/reference/{stem}.lean Solution.lean\n"),
        step("Score it, no Lean",
             "<p>The golfing inner loop, about a second: the ranked area and delay of the pinned flow.</p>",
             f"python3.12 score/ppa.py solution.sv --task tasks/{n} --no-mapped\n",
             fill_out(out["ppa"], AREA=area, PS=ps, GE=m.get("area_ge"), DEPTH=m.get("depth"))),
        step("Check it without a proof",
             "<p>Every stage that needs no proof, the task's oracle included. It never accepts; it exits 0 "
             "when every stage passed, and leaves the staged design in <code>stage/</code>.</p>",
             f"python3.12 check.py tasks/{n} solution.sv --unproved --stage-dir stage\n",
             fill_out(out["unproved"], HEADLINE=headline), "what it prints (JSON on stdout, the last line on stderr)"),
        step("Probe the design",
             "<p>How the tactics read your design, before you write a proof: a probe file compiled against "
             "the staged design. It prints the design's declarations and its sites (here one, "
             "<code>plain#0</code>, the module-level <code>assign</code>) with the bits each drives and reads; "
             "the " + page.link(rel_link(here, "proving.html") + "#0-the-loop", "proving guide, section 0") +
             ", has a longer probe and its whole output for the adder.</p>",
             "cat > Probe.lean <<'EOF'\n" + out["probe_file"] + "EOF\nLEAN_PATH=stage/build lake env lean Probe.lean\n",
             out["probe"], fold="Probe the design (optional: how the tactics read it)"),     # folded, 2026-11-11
        step("Check it with the proof",
             "<p>Your proof, the comparator, the kernel replay, the score and the post-synthesis check: about "
             "a minute. The post-synthesis check runs LIGHT by default (a subset of the vectors, for local "
             "feedback), so stderr also says <code>accepted, but the check was INCOMPLETE</code> … <code>leaderboard.py "
             "add runs the full check itself</code>: expected, the next step is that command.</p>",
             f"python3.12 check.py tasks/{n} solution.sv Solution.lean\n",
             fill_out(out["full"], HEADLINE=headline, AREA=area, PS=ps), "what it prints (excerpt)"),
        step("Record it",
             "<p>The whole check again, in full mode and in the OS sandbox. The reference is par, so this is "
             "a private trial: <code>--data-dir</code> keeps the record out of the board.</p>",
             f"python3.12 leaderboard/leaderboard.py add --task {n} --player YOUR_HANDLE \\\n"
             "    --sv solution.sv --lean Solution.lean --data-dir my-records\n",
             fill_out(out["add"], TASK=n, AREA=area, PS=ps, AREAX=lb.fmt_um2(round(area * 10000)),
                      GEX=lb.fmt_ge(round(m["area_ge"] * 1000)), DEPTH=m.get("depth"), LINES=walk["proof_lines"],
                      VECTORS=(rec.get("postsynth") or {}).get("vectors"), PPAV=(rec.get("ppa") or {}).get("ppa_version"),
                      DRIVE=t.drive, AXT=(f"{m['adp']:.2f}" if m.get("adp") is not None else "–"))),
    ])
    # Step 0 carries the page's `step-0`: How to submit, below, points here rather than repeat it
    return (step0_html(site, here, id_="step-0")
            + f'<ol class="steps walk">{steps_html}</ol>'
            + "<p><strong>Then golf.</strong> Change <code>solution.sv</code>, score each variant with "
            "<code>score/ppa.py</code>, run the check without a proof before you prove, and prove it: "
            + page.link(rel_link(here, "proving.html"), "the proving guide") + " is the reference, and "
            + page.link(rel_link(here, "tasks/add/index.html"), "the adder") + " is the first real task.</p>")


# "Proving a new design": the from-scratch card of a task (decided 2026-11-05), the section of that name at the top
# of the task's README.md (one name on the page and in the README, decided 2026-11-11). The card is chosen by the
# task's kind, and the build checks that it names that kind's route. On the task page it is How to submit's last
# part (decided 2026-11-11; before, a card of its own after the two columns), which How to submit's steps link. The
# page shows each part of it once (new_design_parts): the README's opening restates the task for a reader of the README alone, so the page
# shows none of it (the task section states it); the two commands are the first two of How to submit, with what
# they do under them (2026-11-11: How to submit is the path of a first submission, every command in it); the card
# shows the route paragraph, and the rest of the README's card, its step list first, verbatim, folded.
NEW_DESIGN = "Proving a new design"
NEW_DESIGN_OPTION = re.compile(r"(?<![\w-])--[a-z][a-z-]*")
NEW_DESIGN_FOLD = "proof-in-detail"                  # the id of the card's folded part (How to submit links it)
NEW_DESIGN_ROUTE = {"comb-family": ("sv_structure", "sv_interface", "sv_equations", "Library lemmas"),
                    "comb-fixed": ("sv_exhaustive", "Library lemmas"),
                    "react-family": ("satisfiedAt_of_rank", "RankModel", "mooreOut_of_combTargets",
                                     "Library lemmas"),
                    "tx-family": ("satisfiedAtV2_of_phases", "PhaseModel", "combDeps_of_ffOnly", "XSafe",
                                  "Library lemmas"),
                    "stream-family": ("satisfiedAtV2_of_phases", "PhaseModel", "combDeps_of_ffOnly", "XSafe",
                                      "Library lemmas")}
REACT_SECTION = "20-a-reactive-task-the-arbiter-reacttask"   # PROVING.md's reactive section (its anchor)


def reviewed_hash(text):
    """The fingerprint `new_design_reviewed` pins: sha256 of the text with its whitespace collapsed, 12 hex digits."""
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()[:12]


class NewDesignCard:
    """The README's "Proving a new design" section, cut into the parts the page shows differently: `lines` (the
    section's lines), `blocks` (md.split_blocks), `fence` (the commands), `route` (the route paragraph), `shown` (the
    first block of the folded rest: a code block that follows the route, a whole Solution.lean, is shown with it),
    `steps` (the route's step list, the block at `shown` when it is a list, else None: since 2026-11-11 the first
    part of the fold), `first_line` (the README line of `lines[0]`)."""

    def __init__(self, readme, lines, first_line):
        self.readme, self.lines, self.first_line = readme, lines, first_line
        self.where = f"{readme}: '## {NEW_DESIGN}'"
        self.blocks = md.split_blocks("\n".join(lines))
        bl = self.blocks
        self.fence = next((k for k, b in enumerate(bl) if b[2] == "fence"), None)
        self.route = next((k for k, b in enumerate(bl) if self.fence is not None and k > self.fence
                           and lines[b[0]].startswith("**The route")), None)
        if self.fence is None or self.route is None:
            raise BuildError(f"{self.where}: the page shows its commands (its first code block) and its route (a "
                             "paragraph starting `**The route`, after the commands); "
                             + ("no code block" if self.fence is None else "no route paragraph"))
        k = self.route + 1
        if k < len(bl) and bl[k][2] == "fence":
            k += 1
        self.shown = k
        self.steps = k if k < len(bl) and bl[k][2] == "list" else None

    def src(self, a, b):
        """The README's lines of blocks a..b-1."""
        return "\n".join(self.lines[self.blocks[a][0]:self.blocks[b - 1][1]]) if b > a else ""

    def commands(self, task):
        """The card's two commands, [(command, its trailing `# comment` or "")]: the golfing loop
        (`python3.12 score/ppa.py solution.sv --task tasks/<t>`) and the run without a proof (`python3.12 check.py
        tasks/<t> solution.sv --unproved`), in that order; How to submit shows them as its first two (one form of
        each command on the page). Any other shape of the code block fails the build."""
        a, b, _ = self.blocks[self.fence]
        body = [ln for ln in self.lines[a + 1:b - 1] if ln.strip()]
        cmds = []
        for ln in body:
            m = re.fullmatch(r"(.*?\S)(?:\s{2,}#\s*(.*))?", ln.strip())
            cmds.append((m.group(1), (m.group(2) or "").strip()))
        want = (f"python3.12 score/ppa.py solution.sv --task tasks/{task} ",
                f"python3.12 check.py tasks/{task} solution.sv --unproved")
        if (len(cmds) != 2 or not all((c + " ").startswith(w) for (c, _), w in zip(cmds, want))
                or any(q in c for c, _ in cmds for q in "'\"\\$`;|&")):
            raise BuildError(f"{self.where}: its code block holds the two commands How to submit shows first, "
                             f"one per line: {want[0].strip()} ... (the golfing loop), then {want[1]} ... (the "
                             f"check without a proof); it holds {[c for c, _ in cmds]}")
        return cmds

    def skeleton(self):
        """Where the card's Solution.lean is (a Lean code block with `theorem solution`): "shown", "folded" or None."""
        for k, (a, b, kind) in enumerate(self.blocks):
            if kind == "fence" and "theorem solution" in "\n".join(self.lines[a:b]):
                return "shown" if k < self.shown else "folded"
        return None


def new_design_card(site, t):
    """The task's NewDesignCard, or None for a task with no card. A listed task of a kind in NEW_DESIGN_ROUTE without
    one is a warning (fatal under --strict); a card that does not name its kind's route fails the build."""
    readme = f"{t.dir}/README.md"
    text = site.doc_text(readme)
    hit = [s for s in md.split_sections(text) if s[0] == 2 and s[1] == NEW_DESIGN]
    if not hit:
        if t.listing == "listed" and t.kind in NEW_DESIGN_ROUTE:
            msg = f"{readme}: no '## {NEW_DESIGN}' section (the from-scratch card of a {t.kind} task)"
            if site.strict:
                raise BuildError(msg)
            site.warn(msg)
        return None
    _, _, s0, s1 = hit[0]
    lines = text.split("\n")[s0 + 1:s1]
    missing = [w for w in NEW_DESIGN_ROUTE.get(t.kind, ()) if w not in "\n".join(lines)]
    if missing:
        raise BuildError(f"{readme}: '## {NEW_DESIGN}' of a {t.kind} task does not name {', '.join(missing)}")
    return NewDesignCard(readme, lines, s0 + 2)


def new_design_skeleton(card):
    """How to submit's pointer to the card's Solution.lean, (href, words), or None when the card has none: the card is
    How to submit's last part, below the Lean file's fold that points there ("... in Proving a new design, below")."""
    where = card.skeleton() if card else None
    if where == "shown":
        return ("#new-design", f"the whole <code>Solution.lean</code> in {esc(NEW_DESIGN)}")
    if where == "folded":
        return (f"#{NEW_DESIGN_FOLD}", "the skeleton in The proof in detail")
    return None


def new_design_parts(site, t, here, slugger, card=None):
    """The README's "Proving a new design" section as the page shows it: (checks, card), the HTML How to submit
    shows under its first two commands (what they do) and the card's own, How to submit's last part; ("", "") for a task with no card (`card`: the
    task's NewDesignCard, else read here).

    The card's parts, in its order, and where the page shows each (the README itself is not changed):
    1. the opening, every block before the first code block: the task restated (files, header, bans, range,
       the freedom of design), which the task section states, and the sentence that announces the commands, which
       How to submit states. Not shown; content/tasks/<t>.json `new_design_lead` (Markdown) is the card's opening
       where the task has one (a fact of the route the opening gives first);
    2. the first code block, the two commands: How to submit's first two (`NewDesignCard.commands`, read by
       `submit_commands`);
    3. what they do, the blocks up to the route: verbatim, or content/tasks/<t>.json `new_design_checks`
       where the README's text restates the task's facts (it must name every option the README's names): `checks`,
       shown under How to submit's commands;
    4. the route, the first block that starts `**The route`: verbatim (where to start, the reduction, the
       reference proof), with the code block (a whole Solution.lean) that follows it;
    5. the rest (the route's step list, the layout, the skeleton, the library lemmas): verbatim, in one disclosure,
       "The proof in detail" (id NEW_DESIGN_FOLD), right after the route (2026-11-11: the step list too; the
       paragraph's closing colon is followed by the fold's summary), its summary "The route step by step" when it
       holds the step list, then the bold lead-ins it holds; then, shown, the size of every reference proof the
       route names whose size it does not give (from the References table's count).
    The page shows its own text in place of parts 1 and 3, so content/tasks/<t>.json `new_design_reviewed` pins
    what it last checked them against (`opening`, and `checks` with `new_design_checks`; reviewed_hash): a README
    edit there is a warning (fatal under --strict) that prints the new text, until the page says what it adds."""
    card = card or new_design_card(site, t)
    if card is None:
        return "", ""
    readme, where, fence, route = card.readme, card.where, card.fence, card.route

    def render(a, b):
        if b <= a:
            return ""
        return site.render_md(card.src(a, b), source=readme, here=here, first_line=card.first_line + card.blocks[a][0],
                              slugger=slugger, heading_shift=1).html

    info = site.content(f"tasks/{t.name}.json") or {}
    info_src = f"{CONTENT}/tasks/{t.name}.json"
    reviewed = info.get("new_design_reviewed") or {}

    def pin(key, text, what):
        h = reviewed_hash(text)
        if reviewed.get(key) != h:
            how = "changed since the page was last checked against it" if key in reviewed else "is not pinned"
            site.warn(f"{where}: {what} {how} (the page shows its own text there). Check that the page states every "
                      f"fact of it, then set {info_src} `new_design_reviewed.{key}` to {h!r}. The text now: "
                      f"{' '.join(text.split())!r}")

    # 1. the opening: the task section and How to submit state it; the task's own opening of the card, if any
    pin("opening", card.src(0, fence), "its opening (the text before the commands, which the task section and How "
                                       "to submit state)")
    lead_md = info.get("new_design_lead")
    parts = [site.render_md(lead_md, source=info_src, here=here, slugger=slugger).html] if lead_md else []
    # 2. the commands: How to submit's first two (checked here too, so that a card of another shape fails the build)
    card.commands(t.name)
    # 3. what the commands do, under them in How to submit
    checks_md = info.get("new_design_checks")
    if checks_md is None:
        checks = render(fence + 1, route)
    else:
        said = card.src(fence + 1, route)
        lost = sorted(set(NEW_DESIGN_OPTION.findall(said)) - set(NEW_DESIGN_OPTION.findall(checks_md)))
        if lost:
            raise BuildError(f"{info_src}: `new_design_checks` does not explain {', '.join(lost)}, which {where} "
                             "explains for its commands")
        pin("checks", said, "its text on what the two commands do")
        checks = site.render_md(checks_md, source=info_src, here=here, slugger=slugger).html
    # 4. the route: its paragraph, and the whole proof when it follows as code
    parts.append(render(route, card.shown))
    # 5. the rest, folded, its step list first
    bl = card.blocks
    if card.shown < len(bl):
        heads = (["The route step by step"] if card.steps is not None else []) + [
            md.render_inline(m.group(1), source=readme, line=card.first_line + b[0])
            for b in bl[card.shown:] if b[2] == "text" for m in [re.match(r"\*\*(.+?)\*\*", card.lines[b[0]])] if m]
        summary = ('The proof in detail<span class="nd-more">' + " · ".join(heads) + "</span>")
        parts.append(page.details(summary, render(card.shown, len(bl)), cls="nd-detail", id_=NEW_DESIGN_FOLD))
    # the size of each proof the route names, shown after the fold
    said = card.src(route, route + 1)
    sizes = []                                       # (path, code lines) of the proofs it names without a size
    for stem in dict.fromkeys(re.findall(r"reference/([\w-]+)\.lean", said)):
        ref = next((r for r in t.refs if r["stem"] == stem), None)
        if ref and not re.search(rf"(?<![\d,.]){ref['proof_lines']}(?![\d,.])", said):
            sizes.append((code(f"reference/{stem}.lean"), ref["proof_lines"]))
    if sizes and card.blocks[route + 1][2] != "fence":          # not when the whole proof is shown under it
        parts.append(f"<p>{' and '.join(p for p, _ in sizes)}, named above, "
                     f"{'is' if len(sizes) == 1 else 'are'} {' and '.join(str(n) for _, n in sizes)} code lines long.</p>")
    return checks, "\n".join(p for p in parts if p)


def new_design_html(site, t, here, slugger, card=None):
    """The "Proving a new design" card's body as the page shows it (How to submit's last part), or "" for a task with
    no card: the second part of `new_design_parts`."""
    return new_design_parts(site, t, here, slugger, card)[1]


def reference_copy(t):
    """The two `cp` lines that copy par's pair (the reference under Files) to solution.sv and Solution.lean, from the
    root of svGolf, or "" for a task without par: How to submit's starting point (2026-11-11)."""
    if not t.par:
        return ""
    sv, lean = (t.par[k][len("svgolf/"):] if t.par[k].startswith("svgolf/") else t.par[k] for k in ("sv", "lean"))
    return f"cp {sv} solution.sv\ncp {lean} Solution.lean\n"


def task_page(site, t):
    here = t.page
    task = t.task
    reserved = ("numbers", "score", "statement", "interface", "spec", "closure", SPEC_FOLD, "leaderboard",
                "over-time", "facts", "files", "explore", "scaling", "references", "baselines", "does-not-count",
                "submit", "first-submission", "props-properties",
                "props-definitions", "new-design", NEW_DESIGN_FOLD,
                "step-0", YOSYS_RECIPE) + tuple(f"reject-{g}" for g, _, _ in REJECT_GROUPS)
    slugger = md.Slugger(reserved)
    tutorial = t.listing == "tutorial"
    # (2026-11-12) the tutorial's title says "Tutorial" (`page_title`), so no badge says it a second time
    tags = [status_badge(task, t.listing, submissions_open(site.config))]
    tags.append(page.badge(KIND_SHORT.get(t.kind, t.kind), "plain"))
    tags.append(page.badge(f"scored at {point_text(t.point)}", "plain"))

    def h(i, title):
        """A section head of the task card; the anchor names the section."""
        return (f'<h3>{esc(title)} <a class="anchor" href="#{i}" '
                f'aria-label="link to this section">#</a></h3>')

    def sec(i, content_html):
        return f'<section id="{i}">{content_html}</section>'

    files = [page.button(rel_link(here, f"tasks/{t.name}/Spec.lean"), "Spec.lean", "quiet sm", download=True)]
    if t.props:
        files.append(page.button(rel_link(here, f"tasks/{t.name}/Properties.lean"), "Properties.lean", "quiet sm",
                                 download=True))
    def par_files():
        if not t.par:
            return ""
        base = f"tasks/{t.name}/reference/{t.par['stem']}"
        return "".join(page.button(rel_link(here, base + ext), f"{t.par['stem']}{ext}", "quiet sm", download=True)
                       for ext in (".sv", ".lean"))
    files.append(both(t, par_files, inline=True))
    # the tutorial (TUTORIAL_MARK): "Tutorial: <title>" with no task-id chip and no number, "tutorial" in the crumbs
    head = page.page_head(
        crumbs_html=(f'<a href="{rel_link(here, "index.html")}"><span class="back" aria-hidden="true">‹</span>Tasks</a>'
                     f" / {'tutorial' if tutorial else esc(t.name)}"),
        number=None if tutorial else t.number,
        title_html=esc(page_title(t)) if tutorial else f'{esc(t.title)} <span class="task-id">{code(t.name)}</span>',
        sub_html=esc(t.subtitle) if t.subtitle else None, tags_html=" ".join(tags),
        aside_html=f'<section id="numbers">{preview_html(t) if t.preview else both(t, lambda: big_numbers(t))}</section>')
    # one line to the path of a first submission (How to submit, across the page under the two columns); the
    # tutorial's walk-through follows the score card directly
    first = "" if t.listing == "tutorial" else \
        f'<p class="small first-link">First submission: {page.link("#submit", "How to submit")}</p>'
    score = page.card(both(t, lambda: score_html(site, t, here)) + first, tag="section", id_="score",
                      title_html="Score", actions_html=score_actions(t))
    statement = sec("statement", statement_html(site, t, here, slugger) + task_figures_html(site, t, here))
    interface = sec("interface", h("interface", "Interface") + interface_html(site, t))
    spec = sec("spec", h("spec", "The trusted statement") + spec_html(site, t, here))
    # the card is rendered after the statement, as before (the same heading ids), and shown as How to submit's last part
    card = new_design_card(site, t)
    checks, fresh = new_design_parts(site, t, here, slugger, card)
    # 2026-11-11: no "How to participate" (its four steps were How to submit's path a second time)
    task_card = page.card(
        statement + interface + spec,
        tag="article", label_html="This task",
        actions_html=page.button(rel_link(here, "proving.html"), "Proving guide", arrow=True))
    submit_body = submit_html(site, t, site.config.get("repo_url"), card=card if fresh else None,
                              skeleton=new_design_skeleton(card) if fresh else None, checks=checks, fresh=fresh)
    submit = page.card(submit_body, tag="section", id_="submit", label_html="How to submit")
    walk = ""
    if t.listing == "tutorial":
        # (decided 2026-11-17: one instruction set) the walk-through's last part is How to submit's ("To go public",
        # `go_public_html`), and the page has no How to submit card of its own
        walk = page.card(tutorial_html(site, t, here) + submit_body, tag="section", id_="first-submission",
                         title_html="Your first submission, step by step")
        submit = ""
    # the legend names a row's middle number on a task with a latency: its cycles (2026-11-11)
    legend = "area × cycles × clock period" if t.kind in LATENCY_KINDS else "area × time"
    if t.preview:
        board = page.card(preview_html(t), tag="section", id_="leaderboard", title_html="Not ranked yet")
    else:
        board = page.card(both(t, lambda: leaderboard_html(site, t, here) + board_table_html(site, t, here)),
                          tag="section", id_="leaderboard", title_html="Leaderboard", flush=True,
                          actions_html=f'<span class="label">by score{pdk_text("", " · ASAP7 routed")}</span>',
                          foot_html=(f'<div class="legend-row"><span>score: {legend}, {esc(combined.UNIT)}</span>'
                                     '<span class="lg-par">par</span></div>'))
    facts = page.card(facts_html(t), id_="facts", label_html="At a glance")
    # par's design adapted from licensed code (licence_ids: what its record page's sources card says): a copy keeps
    # the notices of its header (NOTICE: a file that came with a notice keeps it)
    lic = licence_ids(read_text(t.par["sv"])) if t.par else []
    lic_html = (f'<p class="small muted">{code(t.par["stem"] + ".sv")} is adapted from licensed code '
                f'({", ".join(code(i) for i in lic)}): a design derived from it keeps the copyright and licence '
                "notices of its header.</p>" if lic else "")
    # the cards that exist (2026-11-11: a task without baselines has no Baselines card)
    # par's design is the leaderboard's par row, which links its page (decided 2026-11-13: no Par card)
    par_dest = reference_page(t, t.par) if t.par else None
    par_note = (f"Par's design, {page.link(rel_link(here, par_dest), code(t.par['stem']))}, has its own page"
                if par_dest else "")
    files_note = "; ".join(x for x in (par_note, f'each baseline is under {page.link("#baselines", "Baselines")}'
                                       if t.baselines else "") if x)
    files_note = f"{files_note[:1].upper()}{files_note[1:]}." if files_note else ""
    downloads = page.card('<div class="btn-row">' + "".join(files) + "</div>" + lic_html
                          + (f'<p class="small muted">{files_note}</p>' if files_note else ""),
                          id_="files", label_html="Files")
    explore = page.card(both(t, lambda: explorer_html(site, t, here)) + scaling_html(t), tag="section", id_="explore",
                        title_html="Compare the designs",
                        actions_html=f'<span class="label">{pdk_text("", "ASAP7 routed · ")}'
                                     f'<span data-size-words>any two numbers</span>{size_tag(t, here)} · lower is '
                                     'better</span>')
    # a card with nothing in it is not shown (a task without baselines has no Baselines card, 2026-11-11); no Par card
    # (decided 2026-11-13, the owner's UI feedback item 7: par is the leaderboard's par row and the charts' par line)
    wide = [page.card(content, tag="section", id_=i, title_html=esc(title), title_id=None)
            for i, title, content in (("baselines", "Baselines", baselines_html(t, here)),) if content]
    # the card's content is How to submit's last part (decided 2026-11-11): no card of its own after the columns.
    # How to submit spans the page's width under the two columns (decided 2026-11-12): in the left column its last
    # part's code ran past the column's edge and the column ran long beside a blank half
    # the tutorial: its steps first, the charts after them (decided 2026-11-17: before, the page opened with a score
    # chart of one flat line, and the steps began below the fold)
    split = (f'<div class="split"><div class="col">{task_card}</div>'
             f'<div class="col">{board}{facts}{downloads}</div></div>')
    body = (head + walk + split + score + explore + "".join(wide) if tutorial
            else head + score + split + submit + explore + "".join(wide))
    commands_once(t, body, submit_commands(t, card if fresh else None))
    # the tutorial's <title> and description name it as one, not by its slug
    site.page(here, page_title(t) if tutorial else f"{t.title} ({t.name})", body, scripts=("charts.js",), scores=True,
              description=(f"svGolf tutorial: {page_title(t).split(': ', 1)[1]}." if tutorial
                           else f"svGolf task {t.name}: {t.title}.") + (f" {t.subtitle}" if t.subtitle else ""))
    # the files the page offers, byte-identical
    site.copy(f"tasks/{t.name}/Spec.lean", t.spec)
    if t.props:
        properties_source_page(site, t)
    for ref in t.refs:
        site.copy(f"tasks/{t.name}/reference/{ref['stem']}.sv", ref["sv"])
        site.copy(f"tasks/{t.name}/reference/{ref['stem']}.lean", ref["lean"])
    for b in t.baselines:
        site.copy(f"tasks/{t.name}/baselines/{b['stem']}.sv", b["sv"])
        site.copy(f"tasks/{t.name}/baselines/{b['stem']}.lean", b["lean"])


def properties_source_page(site, t):
    """tasks/<t>/properties.html: Properties.lean verbatim, an anchor on every line and every
    declaration (the cards' "Open in code" land there), its properties listed; and the file itself."""
    tp = t.props
    here = properties_page(t)
    data = read_bytes(tp.file)
    text = data.decode("utf-8")
    crumbs = (f'<a href="{rel_link(here, "index.html")}"><span class="back" aria-hidden="true">‹</span>Tasks</a>'
              f' / <a href="{rel_link(here, t.page)}">{esc(task_word(t))}</a> / Properties.lean')
    rows = [[page.link(f"#{p.decl}", code(p.name)), code(p.short), str(p.line),
             page.link(rel_link(here, t.page) + f"#prop-{p.name}", "the card")] for p in tp.properties]
    th = tp.theorem
    rows.append([page.link(f"#{th.decl}", code(th.short)), "the theorem", str(th.line), ""])
    dl_ = page.button(rel_link(here, f"tasks/{t.name}/Properties.lean"), "Properties.lean", "quiet sm", download=True)
    body = (page.page_head(crumbs_html=crumbs, title_html=code("Properties.lean"),
                           sub_html=f"The trusted statement of "
                                    f"{task_ref_html(t)} as named "
                                    "properties: proved, not trusted.",
                           aside_html=page.stats([page.Stat("Properties", str(sum(1 for p in tp.properties
                                                                                  if p.kind == "property"))),
                                                  page.Stat("Lines", str(line_count(text)))]))
            + page.card(
                f"<p>Each definition below is one property of the {page.link(rel_link(here, t.page + '#spec'), 'trusted statement')}"
                f" ({page.link(rel_link(here, tp.statement.source), code(tp.statement.short))}). The theorem "
                f"{page.link('#' + th.decl, code(th.short))} proves that the statement holds exactly when they all "
                "do, and Lean's kernel checks it, so this file adds nothing to what is trusted.</p>"
                + page.table(["property", "Lean name", "line", "on the task page"], rows, numeric=(2,))
                + page.dl([("file", code(shown_path(tp.file))), ("module", code(tp.module)),
                           ("sha256", code(sha256(data)))])
                + page.code_block(text, "lean", src=tp.file, name=shown_path(tp.file), actions_html=dl_,
                                  cls="code source",
                                  body_html=leansrc.anchored_html(text, leansrc.declarations(text)))))
    site.page(here, f"Properties.lean ({task_word(t)})", body,
              description=f"svGolf {'tutorial' if t.listing == 'tutorial' else 'task ' + t.name}: the trusted "
                          "statement as named properties, with the proof that they are exactly the statement")
    site.copy(f"tasks/{t.name}/Properties.lean", tp.file)


# ---------------------------------------------------------------------------
# record pages
# ---------------------------------------------------------------------------

def gates_html(score, ge_table):
    gates = score.get("gates") or {}
    rows = sorted(gates.items(), key=lambda kv: (-kv[1], kv[0]))
    bars = [(g, n, f"{lb.fmt_ge(round(ge_table.get(g, 0) * 1000) * n)} GE") for g, n in rows]
    # one cell type is a number, not a chart: the table alone says it
    svg = svgplot.bar_chart(bars, title="gate mix: cells of each type in the scored netlist",
                            unit="cells") if len(bars) > 1 else ""
    trows = [[code(g), str(n), esc(f"{ge_table.get(g, 0):.3f}"), esc(lb.fmt_ge(round(ge_table.get(g, 0) * 1000) * n))]
             for g, n in rows]
    trows.append(["<strong>total</strong>", f"<strong>{score.get('num_gates', sum(gates.values()))}</strong>", "",
                  f"<strong>{esc(lb.fmt_ge(score['area_mge']))}</strong>"])
    figure = (f'<figure class="chart-figure">{svg}<figcaption>Cells by type; area is the count weighted by '
              "the pinned GE table.</figcaption></figure>") if svg else ""
    return (figure + page.table(["cell", "count", "GE each", "GE total"], trows, numeric=(1, 2, 3)))


# ---------------------------------------------------------------------------
# detail pages (a record's, or a proof of par's design without a record): the overview (Area,
# Performance and Score cards, standing.py); the sources; two columns, the netlist card (the schematic,
# the critical-path data of site/schematics/ (gen_schematics.py) and the cells, as tabs) beside the
# record's or the reference's facts; the area-time plot, reproduce (the order decided 2026-11-09)
# ---------------------------------------------------------------------------

SCHEMATICS = "svgolf/site/schematics"
NETLISTSVG_LICENCE = "LICENSE-netlistsvg.txt"
AXIS_WORDS = {"area": ("smaller", "larger"), "time": ("faster", "slower"), "score": ("better", "worse")}


def reference_page(t, ref):
    """The site path of a proved reference's detail page: its record's page when it was recorded. A preview has no
    detail pages (they are the ranked numbers' pages: the cards, par, the board, and the schematic data and the
    reproduce command of site/gen_schematics.py's combinational flow), so None: its references are rows of the
    explorer's table (since 2026-11-13 the task page has no Par card to hold them)."""
    if ref.get("record_hash"):
        return f"tasks/{t.name}/records/{ref['record_hash']}.html"
    if t.preview:
        return None
    return f"tasks/{t.name}/reference/{ref['stem']}.html"


def design_page(t, d):
    """The site path of a design's detail page (a record's, a reference's, a baseline's with a banned operator), or
    None."""
    if d["kind"] == "record":
        return f"tasks/{t.name}/records/{d['id']}.html"
    if d["kind"] == "reference":
        ref = next((r for r in t.refs if r["stem"] == d["stem"]), None)
        return reference_page(t, ref) if ref else None
    if d["kind"] == "baseline":
        b = next((b for b in t.baselines if b["stem"] == d["stem"]), None)
        return baseline_page(t, b) if b else None
    return None


def baseline_page(t, b):
    """The detail page of a baseline with a banned operator (decided 2026-11-30, the owner: the baseline "should be
    listed as a normal solution where I can go and read the code"): tasks/<t>/baselines/<stem>.html, beside its
    downloads; a preview task has no detail pages."""
    if t.preview:
        return None
    return f"tasks/{t.name}/baselines/{b['stem']}.html"


def design_target(t, d):
    """Where a design's mark or name links, as a site path: its detail page, else its row on the task page."""
    return design_page(t, d) or f"{t.page}#baseline-{d['stem']}"


def thin(v):
    """An integer in thin-space groups ('37 984')."""
    return f"{v:,}".replace(",", " ")


def um2_text(e4, digits=2, pdk="sky130"):
    """An area in the integer unit of `pdk`'s columns (1e-4 µm² on sky130, 1e-5 µm² on ASAP7, whose areas get three
    decimals) as µm² text, thin-space groups."""
    digits = 3 if pdk in A7_PDKS else digits
    return f"{e4 / combined.AREA_SCALE[pdk]:,.{digits}f}".replace(",", " ")


def um2_exact(v, pdk="sky130"):
    """An area in `pdk`'s integer unit as its exact decimal text ('460.4416', on ASAP7 '6.99840')."""
    return lb.fmt_um2_e5(v) if pdk in A7_PDKS else lb.fmt_um2(v)


def signed_pct(rel):
    if rel == 0:
        return "±0%"
    return ("+" if rel > 0 else "−") + f"{abs(rel) * 100:.1f}%"


def counted(n, noun):
    """'1 buffer', '0 buffers', '1 450 cells' (thin-space groups)."""
    plural = "entries" if noun == "entry" and n != 1 else ("entry" if noun == "entry" else noun + ("" if n == 1 else "s"))
    return f"{thin(n)} {plural}"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def plotted(t):
    """The task's designs with both ranked numbers (the view's area and time) at the scoring point."""
    return [d for d in t.designs if "area_um2" in d["m"] and "time_ps" in d["m"]]


def st_point(d, pdk="sky130"):
    """A design as standing.py takes it: exact integers (area in `pdk`'s unit, 1e-4 µm² on sky130, 1e-5 µm² on
    ASAP7; time in ps)."""
    return {"id": d["id"], "kind": d["kind"], "player": d.get("player"),
            "area": combined.area_int(d["m"]["area_um2"], pdk), "time": d["m"]["time_ps"]}


class Subject:
    """What one detail page is about: the design (`d`, a dict of `task_designs`, or None when it has no ranked
    numbers), its record (`rec`) or reference (`ref`), the design and proof files, and the weighing the page shows
    (`ppa`: the record's own block, else the scored block of the design's site/schematics data)."""

    def __init__(self, t, here, *, rec=None, ref=None):
        self.t, self.here, self.rec, self.ref = t, here, rec, ref
        if rec is not None:
            base = f"svgolf/leaderboard/data/{t.name}/{rec['record_hash']}"
            self.sv_rel, self.lean_rel = base + ".sv", base + ".lean"
            self.sv_sha = rec["files"]["sv"]["sha256"]
            self.d = next((d for d in t.designs if d["id"] == rec["record_hash"]), None)
            if self.d is None and ref is not None:
                self.d = design_of(t, "reference", ref["stem"])
        else:
            self.sv_rel, self.lean_rel, self.sv_sha = ref["sv"], ref["lean"], ref["sha256"]
            self.d = design_of(t, ref.get("kind", "reference"), ref["stem"])
        if self.d is not None and not ("area_um2" in self.d["m"] and "time_ps" in self.d["m"]):
            self.d = None
        self.sch, self.svg, self.sch_note = None, None, None
        self.ppa = rec["ppa"] if rec is not None and isinstance(rec.get("ppa"), dict) and rec["ppa"].get("available") \
            else None

    @property
    def is_ref(self):
        return self.ref is not None

    @property
    def is_baseline(self):
        """A baseline's page (`baseline_detail_page`: its `ref` is the baseline's, `kind` "baseline")."""
        return self.ref is not None and self.ref.get("kind") == "baseline"


def load_schematic(site, s):
    """The site/schematics data of the subject's design (gen_schematics.py), checked against the numbers the page
    shows: used only when its scored area and delay are the page's and its weighing is the current ppa_version.
    A missing or stale file leaves the sections it feeds saying so, with a warning (fatal under --strict)."""
    key = s.sv_sha[:16]
    rel = f"{SCHEMATICS}/{s.t.name}/{key}.json"
    if not os.path.isfile(repo_file(rel)):
        s.sch_note = "not computed yet: site/gen_schematics.py has not been run since this design was added"
        site.warn(f"{s.t.name}: no {rel} for {s.sv_rel}: run site/gen_schematics.py")
        return
    data = json.loads(read_text(rel))
    sc = data.get("scored") or {}
    want = None
    if s.d is not None:
        m = s.d["m"]
        # the file's delay is the flow's: on a latency kind the register-to-register period, which the ranked time
        # multiplies by the cycles
        want = (combined.e4um2(m["area_um2"]),
                m["period_ps"] if metrics.has_latency(s.t.task) and "period_ps" in m else m["time_ps"])
    stale = []
    if data.get("sv_sha256") != s.sv_sha:
        stale.append("another design file")
    if sc.get("ppa_version") != (site.ppa_identity or {}).get("ppa_version"):
        stale.append(f"weighed under {sc.get('ppa_version')}")
    if want and (sc.get("area_e4um2_sky130"), sc.get("delay_ps_sky130")) != want:
        stale.append(f"its scored numbers ({sc.get('area_e4um2_sky130')}, {sc.get('delay_ps_sky130')} ps) are not the "
                     f"page's ({want[0]}, {want[1]} ps)")
    if stale:
        s.sch_note = "stale: " + "; ".join(stale) + " (site/gen_schematics.py regenerates it)"
        site.warn(f"{s.t.name}: {rel} is stale for {s.sv_rel}: " + "; ".join(stale))
        return
    s.sch = data
    if s.ppa is None and want:
        s.ppa = sc                                   # the same numbers, with the histogram and the path
    disp = data.get("display") or {}
    if disp.get("drawn"):
        svg_rel = f"{SCHEMATICS}/{s.t.name}/{key}.svg"
        raw = read_bytes(svg_rel)
        if sha256(raw) != disp.get("svg_sha256"):
            site.warn(f"{s.t.name}: {svg_rel} is not the drawing {rel} records")
            return
        s.svg = raw.decode("utf-8")
        if schematic_file(s) not in site.files:          # the file on its own (pages of one design share it)
            site.copy(schematic_file(s), svg_rel)
        if schematic_licence(s) not in site.files:       # netlistsvg's MIT notice, beside the drawings it covers
            site.copy(schematic_licence(s), f"{SCHEMATICS}/{NETLISTSVG_LICENCE}")


# -- the dashboard --------------------------------------------------------

def other_players(n):
    return f"{n} other player{'' if n == 1 else 's'}"


def grouped(text):
    """A decimal's whole part in thin-space groups, as every other number of the overview ('7 961.3856')."""
    whole, dot, frac = text.partition(".")
    return (thin(int(whole)) if whole.isdigit() else whole) + dot + frac


def big_html(number_text, unit_html):
    """A card's big number: its digit groups' narrow spaces set in the text face (the monospace face draws each a
    whole figure wide, so '2 479' read as two numbers), then the unit."""
    groups = esc(number_text).replace(" ", '<span class="g"> </span>')
    return f'{groups}<span class="unit">{unit_html}</span>'


def meter(ax, segs):
    """A beats/matches bar: one segment per class, in proportion (drawn only when there is a field)."""
    cls = {"beaten": "m-beat", "matched": "m-tie", "level": "m-tie", "tradeoff": "m-trade", "behind": "m-behind",
           "ahead": "m-behind"}
    words = {"beaten": "beaten", "matched": "equal", "behind": "behind", "level": "level", "tradeoff": "trade off",
             "ahead": "ahead"}
    label = ", ".join(f"{words[k]} {ax[k]}" for k in segs) + f" of {other_players(ax['n'])}"
    parts = "".join(f'<span class="{cls[k]}" style="flex-grow:{ax[k]}"></span>' for k in segs if ax[k])
    return f'<div class="meter" role="img" aria-label="{esc(label)}">{parts}</div>'


def beats_html(ax):
    """An axis's standing over the field: the meter and its count line ("1 of 1 other player beaten, 0 equal."); none
    for an empty field (said once, under the cards). The line "Beats x% · matches y%" said the count again in shares
    and went (2026-11-11)."""
    if ax["n"] == 0:
        return ""
    return (meter(ax, ("beaten", "matched", "behind"))
            + f'<p class="fine">{ax["beaten"]} of {other_players(ax["n"])} beaten, {ax["matched"]} equal.</p>')


def vs_par_row(s, st, axis, fmt_v, par):
    """The card's "vs par" row: the signed difference and its word, and under them, quietly, par's name (a link to
    its page) and its own number: two lines on every card, where par's name used to wrap onto a line of its own. Below
    par (smaller, faster, better) the difference and its word are in the good colour (decided 2026-11-25: better than
    par is good news, as Under par), equal or above par neutral."""
    if s.d is not None and s.d["par"]:
        return ("vs par", "this design <strong>is par</strong>")
    if par is None or st["vs_par"] is None:
        return ("vs par", f'<span class="muted">no par with {PDK_A[s.t.pdk]} score</span>')
    pd = par_design(s.t)
    name = esc(par["id"].split("/", 1)[-1])
    if pd is not None and pd["id"] == par["id"]:
        name = page.link(rel_link(s.here, design_target(s.t, pd)), name)
    return vs_par_html(st["vs_par"][axis], axis, name, fmt_v(standing.value(par, axis)))


def vs_par_html(vp, axis, name_html, value_text):
    """The "vs par" row of a card (`vs_par_row`; an exploration entry's page, `entry_dashboard_html`, draws it the same
    way): the signed difference `vp` (standing.vs_par's, on `axis`) and its word, in the good colour below par, and
    under them par's name (`name_html`, a link to its page) and its number."""
    good, bad = AXIS_WORDS[axis]
    word = "equal" if vp["delta"] == 0 else (good if vp["delta"] < 0 else bad)
    diff = good_if(vp["delta"] < 0, f'<strong>{esc(signed_pct(vp["rel"]))}</strong> {word}')
    return ("vs par", f'{diff}<span class="mpar">{name_html} · {esc(value_text)}</span>')


def good_if(good, html_):
    """`html_` in the good colour (class `good`, style.css) when `good`, else as it is (decided 2026-11-25: a design's
    lead over par or over another design, and a first place, are good news; the rest is neutral, never red)."""
    return f'<span class="good">{html_}</span>' if good else html_


def among_row(st, axis, noun="designs"):
    """The card's "on this page" row: the design's place among the designs of the page's area-time plot (what they
    are is said once, under the cards: not a ranking), the designs a link to the plot further down. None when the
    plot has this design alone: the note says it once, where each card said "the only design with sky130 numbers". A
    first place, tied or not, is in the good colour (`good_if`)."""
    a = st["among"][axis]
    if a["of"] == 1:
        return None
    best = {"area": "smallest", "time": "fastest", "score": "best"}[axis]
    place = best if a["place"] == 1 and not a["tied"] else ordinal(a["place"])
    tied = f' <span class="muted">(tied with {a["tied"]})</span>' if a["tied"] else ""
    of = page.link("#area-time", f"{a['of']} {noun}")
    return ("on this page", good_if(a["place"] == 1, f"<strong>{esc(place)}</strong>") + f" of {of}{tied}")


def rows_html(rows, cls="mrows"):
    """A card's rows: a quiet term beside its value (plain text, the values' figures tabular); a None row is left
    out."""
    return f'<dl class="{cls}">' + "".join(f"<dt>{esc(r[0])}</dt><dd>{r[1]}</dd>" for r in rows if r) + "</dl>"


def tag(text):
    """A secondary number's status beside it (extra, derived, research): shown, never ranked."""
    return f' <span class="tag">{esc(text)}</span>'


def board_rows(s, st, designs):
    """The Score card's rows: its place on the board (or par's), and on the area-time plot's Pareto front."""
    t, d = s.t, s.d
    if d["kind"] == "reference":
        where = ("<strong>par</strong>, the bar to beat: never ranked" if d["par"]
                 else "par's design with another proof, shown with par: never ranked")
    else:
        row = next((r for r in t.ranked() if r["record_hash"] == d["id"]), None)
        pos = st["position"]
        where = (f"layer {row['layer']}, rank {pos['rank']} of {pos['of']} by score" if row and pos else "not ranked")
    if len(designs) <= 1:
        return [("board", where)]       # alone on the plot, "on the front" says nothing (the note says it is alone)
    others = [o for o in designs if o["id"] != d["id"] and standing.dominates(st_point(o), st_point(d))]
    front = (page.link("#area-time", "on the front") if not others else
             f'dominated {page.link("#area-time", "on this page")} by '
             + and_list([page.link(rel_link(s.here, design_target(t, o)), esc(o["name"]))
                         for o in sorted(others, key=lambda o: o["id"])]))
    return [("board", where), ("Pareto", front)]          # the front of the designs on this page (the plot's, linked)


def board_field_words(st):
    """The board's standing against the field: beaten, level, trade off, ahead ("" for an empty field). Since
    2026-11-11 the first paragraph of the overview's closed note, which defines the four words (on the Score card it
    used "beaten" in another sense than the count line above it; a definition in brackets after "0 beaten" read as a
    claim)."""
    b = st["board"]
    if b["n"] == 0:
        return ""
    return (f'On the board, of {other_players(b["n"])}: {b["beaten"]} beaten, {b["level"]} level, '
            f'{b["tradeoff"]} trade off, {b["ahead"]} ahead.')


def critical_words(p):
    """Where a critical path ends, as words: the output bit, or on a clocked netlist the net a flip-flop samples
    at its D input (ppa.py names that endpoint `D:<net>`), and the edge."""
    c = (p or {}).get("critical") or {}
    if not c.get("output"):
        return ""
    edge = {"r": "rising", "f": "falling"}.get(c.get("edge"), "")
    if c["output"].startswith("D:"):
        return f"the flip-flop input {code(c['output'][2:])} {edge}".strip()
    return f"{code(c['output'])} {edge}".strip()


def drive_words(p):
    setup = (p or {}).get("setup") or {}
    drive = setup.get("input_drive") or ""
    return (code(drive.replace("sky130_fd_sc_hd__", "").replace(metrics.ASAP7_SUFFIX, "")) if drive
            else "an ideal ramp")


def mcard(key, label_html, big_html, sub_html, field_html, rows, cls=""):
    """One card of the overview: a label, the big number, one line under it, the field's line (when there is a
    field), then the body: the standing rows ("vs par" and "on this page"). Every card has the same five parts, empty
    or not, so that side by side (style.css, a subgrid) each part starts level with its neighbours' and the rules line
    up. Since 2026-11-16 (the owner's item 3) a card shows no more than that: its secondary numbers are the overview's
    fold's (`facts_group`), its place on the board and on the plot's front the Charts tab's (`compare_html`)."""
    c = f"mcard {cls}".strip()
    return (f'<section class="{c}" aria-labelledby="h-{key}"><h3 class="label" id="h-{key}">{label_html}</h3>'
            f'<p class="big">{big_html}</p><p class="sub">{sub_html}</p><div class="mfield">{field_html}</div>'
            f'<div class="mbody">{rows_html(rows)}</div></section>')


def facts_group(label, rows, lead_html=""):
    """One card's secondary numbers in the overview's fold (decided 2026-11-16, the owner's item 3: out of the cards,
    one click away): its label, a line (the time's measurement sentence) and the rows; "" when it has none."""
    if not rows and not lead_html:
        return ""
    return (f'<div class="dfacts"><p class="label">{label}</p>{lead_html}'
            + (rows_html(rows, "mrows mfacts") if rows else "") + "</div>")


# the overview's fold (decided 2026-11-16, the owner's items 1 and 3): each card's secondary numbers and how the numbers
# are measured and compared. On a phone (style.css, with JavaScript on, on screen) the three cards stand in one row,
# each its label, its number and "vs par", and the cards' other lines open with this fold: one tap; without
# JavaScript and printed, every line is shown as on a wide screen. A label's `lab-more` words go in that row.
DASH_MORE = "more numbers, and how these are measured and compared"


def dashboard_html(s, st, par, designs):
    """The overview: three cards, Area, Performance (time), Score (area × time), each with its big number, its vs-par
    and on-this-page rows, and with a field its beats/matches line; then one note, said once for the three: that the
    field is empty (when it is), and folded under it the secondary numbers of each card (cells, flops, repair, GE,
    the critical path's cells, unit depth, Fmax-equivalent, and routed run;
    decided 2026-11-16, the owner's item 3: the cards carried eight to ten lines), the time's measurement sentence,
    the field's definition, what "on this page" counts, how the numbers are measured and which are ranked."""
    t, d, p = s.t, s.d, s.ppa or {}
    m = d["m"]
    pdk = t.pdk
    area_e4, time = combined.area_int(m["area_um2"], pdk), m["time_ps"]     # 1e-5 µm² in the ASAP7 view
    field = st["field_players"] > 0
    cells = (page.link("#cells", esc(thin(p["cells_sky130"]))) if "cells_sky130" in p
             else esc(thin(p["cells_asap7"])) if "cells_asap7" in p else '<span class="muted">–</span>')
    area_facts = [("cells", cells), ("flops", esc(str(p.get("flops") or m.get("ffs") or 0)))]
    if p.get("repair"):
        rp = p["repair"]
        area_facts.append(("repair", esc(f"{counted(rp['buffers'], 'buffer')}, {counted(rp['tie_cells'], 'tie cell')}")))
    area_facts.append(("GE", esc(grouped(compact_ge(round(m["area_ge"] * 1000)))) + tag("extra")))
    mapped = (s.rec or {}).get("ppa", {}).get("mapped") if s.rec and pdk == "sky130" else None
    if isinstance(mapped, dict) and mapped.get("available"):
        area_facts.append(("A1′", esc(um2_text(mapped["area_e4um2_sky130_mapped_v1"])) + " µm²" + tag("research")))
    clocked = "cycles" in m and "period_ps" in m
    latency = clocked and metrics.has_latency(t.task)
    routed = "the clock period minus the worst setup slack after place and route, wires and clock tree included"
    sub_time = (f"the period, one decision per cycle: {routed}" if pdk == COURSE2 and clocked
                and not metrics.has_latency(t.task) else
                f"{counted(m['cycles'], 'cycle')} × {thin(m['period_ps'])} ps; the period is {routed}"
                if pdk == COURSE2 and clocked else
                "the delay: the latest output arrival after place and route, wires included" if pdk == COURSE2 else
                "the register-to-register period, one decision per cycle: the latest arrival at an output, or at a "
                "flip-flop's D plus setup, ideal clock" if clocked and not metrics.has_latency(t.task) else
                f"{counted(m['cycles'], 'cycle')} × {thin(m['period_ps'])} ps; the period is the latest arrival at an "
                "output, or at a flip-flop's D plus setup, ideal clock" if clocked else
                f"the delay: the latest output arrival, {critical_words(p) or 'at an output'}")
    # the card says what the time is in a few words (a latency kind: its two factors, as the score's line says its
    # two); the measurement sentence is the fold's
    short_time = (f"{counted(m['cycles'], 'cycle')} × {thin(m['period_ps'])} ps" if latency else
                  "the period, one decision per cycle" if clocked else "the delay")
    time_facts = [("Fmax-eq.", esc(f"{1e6 / time:.1f}") + " MHz" + tag("derived"))]
    if (p.get("critical") or {}).get("cells") is not None:
        time_facts.append(("critical path", page.link("#critical-path", counted(p["critical"]["cells"], "cell"))))
    time_facts.append(("unit depth", esc(str(p.get("unit_depth", m.get("depth")))) + tag("extra")))
    if isinstance(mapped, dict) and mapped.get("available"):
        time_facts.append(("A1′", esc(thin(mapped["mapped_delay_sky130_v1"])) + " ps" + tag("research")))
    ex = area_e4 * time
    exact = grouped(um2_exact(area_e4, pdk))       # grouped as the big number above it and the time beside it
    area_card = mcard(
        "area", "Area", big_html(um2_text(area_e4, pdk=pdk), "µm²"), f"{esc(exact)} µm² exactly",
        beats_html(st["axes"]["area"]),
        [vs_par_row(s, st, "area", lambda v: f"{um2_text(v, pdk=pdk)} µm²", par), among_row(st, "area")])
    time_card = mcard(
        "time", '<span class="lab-more">Performance · </span>time', big_html(thin(time), "ps"), esc(short_time),
        beats_html(st["axes"]["time"]),
        [vs_par_row(s, st, "time", lambda v: f"{thin(v)} ps", par), among_row(st, "time")])
    score_facts = []
    run = p.get("run") if pdk == COURSE2 else None
    if run:
        slow = (run.get("drv") or {}).get("max_slew") or 0
        score_facts.append(("routed run", esc(f"seed {run['seed']}, valid"
                                              + (f", with {counted(slow, 'slow-signal warning')}" if slow else ""))))
    score_card = mcard(
        "score", 'Score<span class="lab-more"> · area × time</span>',
        big_html(combined.fmt(combined.um2ns(ex, pdk)), nocase(esc(combined.UNIT))),
        f"{esc(exact)} µm² × {esc(thin(time))} ps",
        beats_html(st["axes"]["score"]),
        [vs_par_row(s, st, "score", lambda v: f"{combined.fmt(combined.um2ns(v, pdk))} {combined.UNIT}", par),
         among_row(st, "score")], cls="score-card")
    facts = ('<div class="dash-facts">' + facts_group("Area", area_facts)
             + facts_group("Time", time_facts, f'<p class="fine">{sub_time}</p>')
             + facts_group("Score", score_facts) + "</div>")
    n_p, n_r = st["field_players"], st["field_records"]
    empty = (f'<p class="fine">No other player has a ranked record on {task_ref_html(t)} yet: the beats and matches '
             "lines come with the first one.</p>" if not field else "")
    nref = sum(1 for x in designs if x["kind"] == "reference")
    nrec = sum(1 for x in designs if x["kind"] == "record")
    nbase = len(designs) - nref - nrec
    kinds = and_list([f"{n} {w}{'' if n == 1 else 's'}" for n, w in ((nref, "proof of par's design"
                                                                      if nref == 1 else "proofs of par's design"),
                                                                     (nrec, "submission"), (nbase, "baseline")) if n])
    among = (f"“On this page” and “Pareto” compare with the {len(designs)} designs of the area-time plot "
             f"({esc(kinds)}): not a ranking." if len(designs) > 1 else
             f"This design is the only one with {PDK_AXIS[pdk]} numbers on this page, so there is no “on this page” or "
             "“Pareto” row.")
    counts = ("each player counts once, at their best, and ties are exact at the recorded unit; " if field else "")
    field_note = (f"The field is the ranked records of {task_ref_html(t)}'s other players at this "
                  f"revision ({n_p} player{'' if n_p == 1 else 's'}, {n_r} record{'' if n_r == 1 else 's'}), never "
                  f"par, a baseline or a rejected design; {counts}advisory, recomputed at every build, "
                  "never stored in a record and never used by the ranking.")
    board_words = ("On the board, another player is beaten when this design dominates every record of theirs, level "
                   "when none of theirs is better and one is identical (the rest dominated), ahead when a record of "
                   "theirs dominates this design, and a trade off otherwise (one of theirs better on one axis, worse "
                   "on the other)." if st["board"]["n"] else "")
    measured = ("Area: sky130 A0′, the repaired netlist."
                + (f" Time: NLDM, inputs driven by {drive_words(p)}, 10 fF per output bit, no wires." if not clocked
                   else "")) if pdk == "sky130" else (
        "Area: the ASAP7 cells of the placed and routed netlist (the buffers and clock tree the flow adds included; tap "
        "and fill cells not). Time: the clock period minus the worst setup slack, with the wires extracted from the "
        "layout, at the typical corner, setup only. " + pnr_words(s.here))
    ranked = (("Area, time and score are ranked (the leaderboard orders by the score)" if pdk == "sky130" else
               "Area, time and score are ranked on this course (its leaderboard orders by the score)")
              + "; a number tagged extra, derived or research is shown, never ranked. Fmax-equivalent = 10⁶ / time "
              "in ps, for comparison with sites that quote Fmax.")
    more = page.details(DASH_MORE, facts + "".join(f'<p class="fine">{x}</p>' for x in (
        board_field_words(st), measured, ranked, field_note, board_words, among) if x), cls="reveal dash-more")
    note = f'<div class="dash-note">{empty}{more}</div>'
    return f'<div class="dash">{area_card}{time_card}{score_card}</div>{note}'


# -- the area-time plot ---------------------------------------------------

def area_time_size(s, designs, par, key):
    """The area-time drawings of the subject among `designs` (each with area and time) at the size `key`, with par
    (`st_point`) or None: ([(view, (x0, x1, y0, y1))] ("fit", and "all" when the fit hides a design), the variants'
    HTML (wide and compact per view, each `data-at` the size, `data-view` the view), the count beyond the fit, the
    point dicts)."""
    t, here = s.t, s.here
    sid = s.d["id"]
    pts = []
    for d in designs:
        target = design_target(t, d)
        tip = tip_lines(d, [m for m in task_metrics(t) if m.key in ("adp", "area_um2", "time_ps")])
        pts.append({"id": d["id"], "kind": d["kind"], "x": d["m"]["area_um2"], "y": d["m"]["time_ps"],
                    "banned": d["banned"], "tip": (["this design"] if d["id"] == sid else []) + tip,
                    "href": None if d["id"] == sid else rel_link(here, target), "label": d["name"],
                    "attrs": {"id": d["id"]}})
    entries_ = [p for p in pts if p["kind"] != "baseline"]
    front = pareto_ids(entries_)
    keep = [p for p in pts if p["id"] in front or p["id"] == sid or (par and p["id"] == par["id"])]
    xs, ys = [p["x"] for p in pts], [p["y"] for p in pts]
    fit = standing.fit_axis(xs, [p["x"] for p in keep]) + standing.fit_axis(ys, [p["y"] for p in keep])
    every = standing.fit_axis(xs, xs) + standing.fit_axis(ys, ys)
    pdk, lib = t.pdk, PDK_AXIS[t.pdk]
    par_curve = ({"id": par["id"], "score": par["area"] / combined.AREA_SCALE[pdk] * par["time"],
                  "label": f"par's score: area × time = {combined.fmt(combined.um2ns(standing.score(par), pdk))} "
                           f"{combined.UNIT}"}
                 if par else None)
    views = [("fit", fit)] + ([("all", every)] if every != fit else [])
    scored = key == t.point_key
    at = next((v for v in sky_views(t) if v["key"] == key), None)
    where = "" if scored or at is None else f" at {at['full']} ({MEASURED})"

    def chart(view, compact):
        return svgplot.area_time_chart(pts, subject=sid, view=view, x_label=f"{lib} area (µm²)",
                                       y_label="time (ps)", front=front, par=par_curve, compact=compact,
                                       title=f"{task_word(t)}: this design's {lib} area against time, among the task's "
                                             f"designs{where}")
    variants = "".join(f'<div class="chart-variant" data-at="{esc(key)}" data-view="{v}" '
                       f'data-size="{"compact" if c else "wide"}"{"" if scored and v == "fit" else " hidden"}>'
                       f"{chart(view, c)}</div>" for v, view in views for c in (False, True))
    _edges, beyond = standing.beyond([(p["x"], p["y"]) for p in pts], fit)
    return views, variants, beyond, pts


def fitted_words(beyond):
    """The caption's sentence when the fit hides designs (2026-11-11; the legend names the Pareto front), or ""."""
    return (f" Fitted to the cluster: {beyond} design{'' if beyond == 1 else 's'} beyond the view, counted at its "
            "edge (◂ ▸ ▴ ▾); “All designs” shows them." if beyond else "")


def par_score_words(par, pdk):
    """Par's score (`st_point`) as the legend writes it, without the unit."""
    return combined.fmt(combined.um2ns(standing.score(par), pdk))


def area_time_html(s, par):
    """This design among the task's designs: sky130 area against the ranked time, the front of the entries, par's
    score curve, fitted to the cluster (standing.fit_axis), with an "all designs" view when that hides any; the same
    numbers in a table under it. At the task's other sizes (decided 2026-11-13, the owner's UI feedback item 11:
    `point_views`, sky130 only) the server draws the same plot of every design measured there, par's point and curve
    at that size, and charts.js shows the size the Size selector names (`size_control`; the chart head's tag says
    "not ranked", the legend line how many designs are not measured there, their reasons on hover)."""
    t, here = s.t, s.here
    designs = plotted(t)
    pdk, lib = t.pdk, PDK_AXIS[t.pdk]
    views, variants, beyond, pts = area_time_size(s, designs, par, t.point_key)
    two = len(views) > 1
    info = {}
    if pdk != COURSE2:
        for v in sky_views(t):
            if v["scored"]:
                info[v["key"]] = {"short": v["short"], "scored": True, "par": par_score_words(par, pdk) if par else None,
                                  "fitted": fitted_words(beyond), "missing": []}
                continue
            ds = [d for d in v["designs"] if "area_um2" in d["m"] and "time_ps" in d["m"]]
            p = next((d for d in ds if d["par"] and d["exact"] is not None), None)
            par_at = st_point(p, pdk) if p is not None else None
            vs, more, out, _ = area_time_size(s, ds, par_at, v["key"])
            variants += more
            two = two or len(vs) > 1
            gone = [(d, "it has no area and time there") for d in v["designs"] if d not in ds]
            info[v["key"]] = {"short": v["short"], "scored": False,
                              "par": par_score_words(par_at, pdk) if par_at else None, "fitted": fitted_words(out),
                              "missing": [[("this design" if d["id"] == s.d["id"] else design_label(d, t.designs)), why]
                                          for d, why in v.get("missing", []) + gone
                                          if d["id"] in {x["id"] for x in designs}]}
    tools = ""
    sizes = size_control(t, "area-time")
    if two or sizes:
        tools = ('<div class="chart-tools at-tools" data-at-tools hidden>' + sizes
                 + (page.seg(["Fit to cluster", "All designs"], 0, label_text="the plot's view") if two else "")
                 + "</div>")
    kinds = {p["kind"] for p in pts if p["kind"] != "baseline" or not p["banned"]} \
        | ({"banned"} if any(p["banned"] for p in pts) else set())
    legend = legend_html(kinds, front="the Pareto front of the entries", extra=size_missing_item(t))
    extra = ('<ul class="legend"><li><svg class="legend-icon" viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">'
             '<circle class="halo" cx="10" cy="10" r="8"/></svg>this design</li>'
             + ('<li data-at-par><svg class="legend-icon" viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">'
                '<path class="iso" d="M3 3Q6 15 18 17"/></svg><span>par\'s score: area × time = '   # one flex item
                f'<span data-at-par-score>{esc(par_score_words(par, pdk))}</span>'
                f'\u00a0{nocase(esc(combined.UNIT))}</span></li>' if par else "")
             + "</ul>")
    rows = []
    for d in sorted(designs, key=score_key):
        name = code(d["name"]) if d["kind"] != "record" else esc(d["name"])
        link = name if d is s.d else page.link(rel_link(here, design_target(t, d)), name)
        rows.append(page.Row([link + " " + esc("· this design" if d is s.d else ""), esc(kind_text(d)),
                              esc(um2_text(combined.area_int(d["m"]["area_um2"], pdk), pdk=pdk)),
                              esc(thin(d["m"]["time_ps"])),
                              esc(combined.fmt(d["m"].get("adp")))], cls="is-subject" if d is s.d else None))
    table = page.table(heads("design", "kind", "area (µm²)", "time (ps)", f"score ({combined.UNIT})"), rows,
                       numeric=(2, 3, 4))
    at_words = f" (at {esc(scored_view(t)['full'])}, {scored_word(t)})" if len(info) > 1 else ""
    data = ('<script type="application/json" data-at-info>'
            + json.dumps(info, sort_keys=True, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
            + "</script>") if len(info) > 1 else ""
    return (f'<div class="chart-slot" data-hook="area-time">{tools}'
            f'<figure class="chart-figure"><div class="chart-box" data-area-time>{variants}</div>{legend}{extra}'
            f"<figcaption>{lib} area (x) against {'the ranked' if pdk == 'sky130' else 'the ' + lib} time (y); lower "
            "left is better on both. A design under par's score curve has a better score than par. A baseline with a "
            "banned operator is drawn for scale: a comparison design, never an entry."
            f"<span data-at-fitted>{fitted_words(beyond)}</span></figcaption></figure>{data}</div>"
            + page.details("the designs as numbers, by score" + at_words, table))


def board_ranks(t):
    """{record id: its rank on the board of the course in view}: the records by score (`score_key`, the leaderboard's
    order), equal scores sharing a rank (1, 1, 3), as `leaderboard_html` numbers them."""
    out, prev, rank = {}, None, 0
    for k, d in enumerate(sorted((d for d in t.designs if d["kind"] == "record" and d["exact"] is not None),
                                 key=score_key), 1):
        if d["exact"] != prev:
            rank, prev = k, d["exact"]
        out[d["id"]] = rank
    return out


def compare_html(s, board_html=""):
    """The Charts tab's comparison (decided 2026-11-16, the owner's item 4): this design against par and its
    neighbours on the board of the course in view (`s.t.pdk`): the ranked records just better and just worse by score
    (and any whose score equals this design's), in the board's order, each with its area, time and score and this
    design's score against it, as the cards' "vs par" says it (below zero: this design is better, in the good colour,
    `good_if`). From the task's designs of that course, the numbers the board and the plot use: nothing is measured
    for it. "" without ranked numbers (the overview says why)."""
    t, d = s.t, s.d
    if d is None:
        return ""
    pdk = t.pdk
    me = standing.score(st_point(d, pdk))
    ranks = board_ranks(t)
    recs = sorted((x for x in t.designs if x["kind"] == "record" and x["exact"] is not None and x["id"] != d["id"]),
                  key=score_key)
    better = [x for x in recs if standing.score(st_point(x, pdk)) < me]
    worse = [x for x in recs if standing.score(st_point(x, pdk)) > me]
    tied = [x for x in recs if standing.score(st_point(x, pdk)) == me]
    pd = par_design(t)
    shown = [d] + better[-1:] + tied + worse[:1]
    if pd is not None and pd["exact"] is not None and pd["id"] != d["id"]:
        shown.append(pd)
    if len(shown) == 1:
        return board_html + (f'<p class="empty">Nothing to compare with on this course: no par score and no other '
                             f"ranked record of {task_ref_html(t)}.</p>")
    shown.sort(key=lambda x: (standing.score(st_point(x, pdk)), x is not d, score_key(x)))
    rows = []
    for x in shown:
        role = ("par" if x["par"] else "par's design, another proof") if x["kind"] == "reference" else \
            f"rank {ranks[x['id']]}" if x["id"] in ranks else kind_text(x)
        name = code(x["name"]) if x["kind"] != "record" else esc(x["name"])
        # a record's title under its player, as on the board (one player may hold two of the rows)
        title = f'<span class="board-title">{esc(x["title"])}</span>' if x["kind"] == "record" and x.get("title") else ""
        if x is d:
            cell = f'{name} <span class="muted">· this design, {esc(role)}</span>{title}'
            vs = '<span class="muted">–</span>'
        else:
            cell = (page.link(rel_link(s.here, design_target(t, x)), name) + f' <span class="muted">· {esc(role)}</span>'
                    + title)
            other = standing.score(st_point(x, pdk))
            rel = (me - other) / other
            good, bad = AXIS_WORDS["score"]
            vs = good_if(me < other, f'<strong>{esc(signed_pct(rel))}</strong> '
                                     f'{"equal" if me == other else good if me < other else bad}')
        rows.append(page.Row([cell, esc(um2_text(combined.area_int(x["m"]["area_um2"], pdk), pdk=pdk)),
                              esc(thin(x["m"]["time_ps"])), esc(combined.fmt(x["m"].get("adp"))), vs],
                             cls="is-subject" if x is d else None))
    lead = (f'<p class="small">This design, par and its neighbours by score on the {PDK_AXIS[pdk]} board of '
            f"{task_ref_html(t)}: the ranked records just better and just worse. The last column is this design's "
            "score against each, as the cards' “vs par”.</p>")
    return board_html + lead + page.table(heads("design", "area (µm²)", "time (ps)", f"score ({combined.UNIT})",
                                                "this design vs it"), rows, numeric=(1, 2, 3, 4), stack=True,
                                          cls="compare")


# -- the schematic, the critical path, the cells --------------------------

def point_words(params, t=None):
    """Parameters as words, in the task's own order when `t` is given ('W = 3, P = 3')."""
    if t is not None:
        params = {**{k: params[k] for k in t.point if k in params}, **params}
    return ", ".join(f"{k} = {v}" for k, v in params.items()) or "its one fixed size"


def schematic_html(s):
    t = s.t
    if s.sch is None:
        return f'<p class="empty">The schematic is {esc(s.sch_note or "not computed yet")}.</p>'
    disp, sc = s.sch["display"], s.sch["scored"]
    at, scored_at = point_words(disp["params"], t), point_words(sc["params"], t)
    same = disp["params"] == sc["params"]
    if not disp.get("drawn"):
        # said plainly (2026-11-13: 8 of the 13 matmul architecture records have no drawing under the 5 MB budget);
        # the critical path and the cells are the netlist's own data, in their tabs either way
        return (f'<p class="empty">No drawing of this netlist: {esc(disp.get("reason", "not drawn"))}. Its critical '
                f'path and its cells are in the two tabs beside this one.</p>')
    c = disp.get("critical") or {}
    path_cells = c.get("cells")
    # the lead says what is drawn, in a line or two; how it is drawn goes under the drawing, in the fine print
    if same:
        lead = (f"The repaired A0′ netlist that the score weighs: {counted(disp['cells_sky130'], 'cell')}. "
                f"{code(t.name)} has one fixed size, so there is no smaller instance to draw.")
        how = ""
    else:
        # one line (decided 2026-11-16, the owner's item 6: it was five on a phone): the two sizes, always shown; what a
        # display instance is behind its button, a note shown on hover, focus or a tap (style.css; site.js), and shown
        # in its place without JavaScript and printed
        lead = (f'<span class="sch-line"><strong>Drawn at {esc(at)}</strong>; scored at {esc(scored_at)}.</span> '
                '<button type="button" class="hnote-btn" aria-expanded="false" aria-controls="schematic-note">why?'
                '</button> <span class="hnote-body" id="schematic-note">This is a display instance. Only this drawing '
                "and the notes under it are at the smaller size: the critical path, the cells and every other number "
                "on this page are the scored netlist's.</span>")
        how = (f"It is the same design through the same pinned flow at a smaller size ({code('ppa.py --param')}): "
               f"{counted(disp['cells_sky130'], 'cell')} here, {thin(sc['cells_sky130'])} at the scoring point. ")
    if disp["drawn"] == "critical":
        how += (f"The drawing is its critical path ({counted(disp['drawn_cells'], 'cell')}, ending at "
                f"{critical_words(disp)}, {thin(disp['delay_ps_sky130'])} ps), every cell of it, and each net that "
                "enters or leaves the path drawn as a port named after the net: the whole netlist at this size is a "
                "tangle of wires. The path's own nets are in the accent colour. ")
    elif sc.get("sequential"):
        # where the path ends, the symbols and the link to its cells are the Critical path tab's (2026-11-11: shorter)
        how += (f"The register-to-register critical path at {esc(at)} ({counted(path_cells, 'cell')}, a period of "
                f"{thin(disp['delay_ps_sky130'])} ps there) is in the accent colour. ")
    else:
        how += (f"The critical path at {esc(at)} ({counted(path_cells, 'cell')}, {thin(disp['delay_ps_sky130'])} ps "
                "there) is in the accent colour. ")
    how += ("Drawn by netlistsvg with svGolf's sky130 skin (derived from netlistsvg's default skin, as the drawing "
            "is: MIT licence, Copyright (c) 2016 Neil Turley, "
            + page.link(rel_link(s.here, schematic_licence(s)), "the notice") + ").")
    tools = ('<div class="sch-tools" data-schematic-tools hidden>'
             '<button type="button" data-zoom="out" aria-label="Zoom out">−</button>'
             '<button type="button" data-zoom="in" aria-label="Zoom in">+</button>'
             '<button type="button" data-zoom="fit">Fit</button>'
             '<button type="button" data-zoom="one" aria-label="Actual size">1:1</button>'
             + ('<label class="log-toggle"><input type="checkbox" data-crit checked> the critical path</label>'
                if ' class="crit"' in s.svg or ' crit"' in s.svg else '')
             + '<span class="sch-find"><input type="search" data-find aria-label="Find a cell by instance or type" '
               'placeholder="find a cell: _12_, xor2" autocomplete="off" spellcheck="false">'
               '<span class="fine" data-find-count aria-live="polite"></span></span>'
             + "</div>")
    numbers = ("" if same else f" There (measured, not ranked): {esc(um2_text(disp['area_e4um2_sky130']))} µm², "
               f"{thin(disp['delay_ps_sky130'])} ps.")
    own = page.link(rel_link(s.here, schematic_file(s)), "the drawing on its own")
    return (f'<p class="{"sch-lead" if same else "sch-lead sch-scale"}">{lead}</p>{tools}'
            f'<div class="sch-box" data-schematic tabindex="0" role="group" aria-label="schematic, scrollable">'
            f"{schematic_svg(s)}</div>"
            f'<p class="fine">{how}</p>'
            f'<p class="fine">The netlist at {esc(at)}: {thin(disp["cells_sky130"])} cells, '
            + ", ".join(f"{n} {code(k)}" for k, n in sorted(disp["cell_hist_sky130"].items(), key=lambda kv: (-kv[1], kv[0])))
            + (f"; {thin(disp['drawn_cells'])} drawn" if disp["drawn"] == "critical" else "") + f".{numbers} "
            f"Open {own} (SVG, {esc(kb_text(len(s.svg.encode('utf-8'))))}) to pan and zoom it with the browser's own "
            "controls.</p>")


def schematic_file(s):
    """The site path of the subject's drawing as a file of its own (one per design file; pages share it)."""
    return f"tasks/{s.t.name}/schematics/{s.sv_sha[:16]}.svg"


def schematic_licence(s):
    """The site path of netlistsvg's licence notice, beside the task's drawings: the skin they are drawn with is
    derived from netlistsvg's default skin (MIT), and so are they (NOTICE)."""
    return f"tasks/{s.t.name}/schematics/{NETLISTSVG_LICENCE}"


def schematic_svg(s):
    """The drawing as the page inlines it: each cell's group gets the id `sch-<instance>`, the target of the
    critical-path links (the committed file stays as gen_schematics.py wrote it)."""
    return re.sub(r'<g ([^>]*?)data-inst="([^"]+)"', r'<g \1id="sch-\2" data-inst="\2"', s.svg)


def kb_text(n):
    return f"{n / 1000:,.1f} KB".replace(",", " ")


def sch_link(s, inst, label_html):
    """A link to the cell `inst` in the page's schematic, or the label alone when the drawing lacks it."""
    if s.svg is not None and f'data-inst="{inst}"' in s.svg:
        return f'<a class="sch-link" href="#sch-{esc(inst)}">{label_html}</a>'
    return label_html


def drawn_path_html(s):
    """The display instance's critical path, cell by cell, each a link to the cell in the schematic (drawn at a
    smaller size than the scoring point, so the scored table's instances are not in the drawing)."""
    disp = s.sch["display"]
    path = disp.get("path") or []
    if not path:
        return ""
    items = []
    for k, n in enumerate(path):
        if n.get("inst"):
            items.append("<li>" + sch_link(s, n["inst"], f'{code(n["inst"])} <span class="muted">{esc(n["cell"] or "")}</span>')
                         + "</li>")
        elif k == 0:
            items.append(f"<li>{code(n['net'])}</li>")
    end = (disp.get("critical") or {}).get("output") or path[-1]["net"]
    items.append(f"<li>{code(end[2:])} <span class=\"muted\">flip-flop D</span></li>" if end.startswith("D:") else
                 f"<li>{code(end)}</li>")
    at = point_words(disp["params"], s.t)
    there = (f"a period of {thin(disp['delay_ps_sky130'])} ps there" if s.sch["scored"].get("sequential") else
             f"{thin(disp['delay_ps_sky130'])} ps there")
    return (f"<p>In the schematic, drawn at {esc(at)}, the critical path is "
            f"{counted(disp['critical']['cells'], 'cell')} to {critical_words(disp)} ({there}); each cell is a link to "
            "it in the "
            f'drawing:</p><ol class="chain">{"".join(items)}</ol>')


def critical_path_html(s):
    if s.sch is None:
        return f'<p class="empty">The critical path is {esc(s.sch_note or "not computed yet")}.</p>'
    sc = s.sch["scored"]
    path = sc["path"]
    disp = s.sch.get("display") or {}
    same = disp.get("params") == sc["params"]
    linked = same and disp.get("drawn") and s.svg is not None
    inputs = {pt["name"] for pt in s.t.task.get("ports", {}).get("inputs", [])}

    def from_input(n):
        """A path's first net is an input port's bit, or on a clocked netlist a flip-flop's Q."""
        return not sc.get("sequential") or re.sub(r"\[\d+\]$", "", n["net"]).lstrip("\\") in inputs
    rows, prev = [], None
    for k, n in enumerate(path):
        stage = "" if prev is None else esc(f"{n['arrival_ps'] - prev:.1f}")
        prev = n["arrival_ps"]
        driver = ((sch_link(s, n["inst"], code(n["inst"])) if linked else code(n["inst"])) if n["inst"] else
                  '<span class="muted">input port</span>' if k == 0 and from_input(n) else
                  '<span class="muted">flop Q</span>')
        rows.append([str(k), code(n["net"]), esc({"r": "rise", "f": "fall"}[n["edge"]]), driver,
                     code(n["cell"]) if n["cell"] else '<span class="muted">–</span>',
                     esc(f"{n['arrival_ps']:,.1f}".replace(",", " ")), esc(f"{n['slew_ps']:.1f}"), stage])
    table = page.table(heads("#", "net", "edge", "driven by", "cell", "arrival (ps)", "transition (ps)", "stage (ps)"),
                       rows, numeric=(0, 5, 6, 7), cls="path")
    first = path[0] if path else None
    at = f"at the scoring point {esc(point_words(sc['params'], s.t))}" if sc["params"] else "at the task's one size"
    names = ("the instance names are the schematic's (the same netlist), each a link to its cell there" if linked else
             "the instance names are the schematic's (the same netlist)" if same else
             "the instance names are the scored netlist's, not the schematic's (drawn at a smaller size)")
    if sc.get("sequential"):
        lead = (f"<p>The path the ranked register-to-register period ends on, {at}: "
                f"{counted(len(path), 'net')}, {counted(sc['critical']['cells'], 'cell')}, to {critical_words(sc)}; "
                f"the period, {thin(sc['delay_ps_sky130'])} ps, is the last arrival plus that flip-flop's setup time "
                "(ideal clock). ")
    else:
        lead = (f"<p>The path the ranked delay ends on, {at}: "
                f"{counted(len(path), 'net')}, {counted(sc['critical']['cells'], 'cell')}, to {critical_words(sc)} at "
                f"{thin(sc['delay_ps_sky130'])} ps. ")
    lead += ("Each row is a net of the repaired netlist with the arrival and the "
            "transition the STA computed there (NLDM tables, the larger transition carried; no wires). "
            + (f"The first row is an input: its arrival is the input driver's own delay ({drive_words(sc)} fed by a "
               f"{sc.get('setup', {}).get('pi_slew_ps', 50)} ps ramp). " if first and not first["inst"]
               and from_input(first) else
               "The first row is a flip-flop's Q: its arrival is the flop's clock-to-Q delay after the clock edge. "
               if first and not first["inst"] else "")
            + f"From {code('ppa.py --path')} ({code('critical_path_timing')}); {names}.</p>")
    chain = drawn_path_html(s) if not same and disp.get("drawn") and s.svg is not None else ""
    if len(rows) > 40:
        return lead + chain + page.details(f"every stage ({len(rows)} rows)", table)
    return lead + chain + table


def load_ge_tables():
    """The pinned GE table of each scoring flow (leaderboard.py `FLOW_FILES`): score/ge.json for the combinational
    flow, score/ge_seq.json (the same weights plus the flip-flop) for the clocked one."""
    return {flow: json.loads(read_text(f"svgolf/score/{files[1]}")) for flow, files in lb.FLOW_FILES.items()}


def subject_flow(s):
    """The scoring flow of a detail page's numbers: a record's own (`checker.flow`), else its task's kind's."""
    return lb.record_flow(s.rec) if s.rec else lb.task_flow(s.t.task)


def cells_html(s, ge_tables):
    t = s.t
    p = s.ppa
    rec_score = s.rec["score"] if s.rec else (s.ref or {}).get("score")
    flow = subject_flow(s)
    ge_part = (page.details(f"the gate mix of the extra GE column (the pinned GE table, "
                            f"{code('score/' + lb.FLOW_FILES[flow][1])})", gates_html(rec_score, ge_tables[flow]))
               if rec_score and rec_score.get("gates") else "")
    if not p or not p.get("cell_hist_sky130"):
        return (f'<p class="empty">No sky130 cell list: {esc(s.sch_note or "this design has no sky130 weighing")}.</p>'
                + ge_part)
    hist = p["cell_hist_sky130"]
    areas = (s.sch or {}).get("cell_area_e4um2") or {}
    rows = sorted(hist.items(), key=lambda kv: (-kv[1] * areas.get(kv[0], 0), -kv[1], kv[0]))
    total = p.get("area_e4um2_sky130")
    bars = ([(c, round(areas[c] * n / 10000, 2), f"µm² · {counted(n, 'cell')}") for c, n in rows] if all(c in areas for c in hist)
            else [(c, n, "cells") for c, n in rows])
    svg = svgplot.bar_chart(bars, title="the cells of the repaired netlist, by area",
                            unit="µm²" if all(c in areas for c in hist) else "cells") if len(bars) > 1 else ""
    trows = [[code(c), esc(thin(n)), esc(lb.fmt_um2(areas[c])) if c in areas else "–",
              esc(lb.fmt_um2(areas[c] * n)) if c in areas else "–",
              esc(f"{areas[c] * n * 100 / total:.1f}%") if c in areas and total else "–"] for c, n in rows]
    trows.append(["<strong>total</strong>", f"<strong>{esc(thin(sum(hist.values())))}</strong>", "",
                  f"<strong>{esc(lb.fmt_um2(total))}</strong>", ""])
    checks = ""
    if areas and total is not None and sum(areas[c] * n for c, n in hist.items() if c in areas) != total:
        checks = '<p class="fine">(The cells do not add up to the area: a stale cell list.)</p>'
    rp, leg = p.get("repair") or {}, p.get("legality") or {}
    facts = []
    if rp:
        facts.append(f"Repair ({code(rp.get('method', ''))}): {counted(rp.get('buffers', 0), 'buffer')} on "
                     f"{counted(rp.get('nets_buffered', 0), 'net')}, {counted(rp.get('tie_cells', 0), 'tie cell')}, "
                     f"{counted(rp.get('rounds', 1), 'weighing round')}; nothing is resized.")
    if leg:
        facts.append(f"Legality: worst load {leg.get('worst_load_ratio')} × {code('max_capacitance')}, worst transition "
                     f"{leg.get('worst_transition_ratio')} × {code('max_transition')}; {leg.get('table_reads_outside', 0)} "
                     "timing-table reads outside the characterized grid.")
    figure = (f'<figure class="chart-figure">{svg}<figcaption>The area of each cell type in the repaired A0′ netlist, at '
              "the scoring point: the count times the cell's area in the pinned liberty. Their sum is the ranked area."
              "</figcaption></figure>"
              if svg else "")
    return (figure + page.table(heads("cell", "count", "µm² each", "µm² in all", "share"), trows, numeric=(1, 2, 3, 4))
            + checks + "".join(f'<p class="fine">{f}</p>' for f in facts) + ge_part)


# A licence notice a design may carry in full instead of an SPDX identifier: its SPDX identifier -> sentences that
# must all appear in the source's comments (comment markers and line breaks ignored). The MIT notice is its grant
# and its condition (MIT-0 has the grant alone): the sorter's reference, adapted from andrewpeck/cell-sort.
# the licences a design's source declares (its SPDX identifiers, and the notices it carries in full): leaderboard.py's,
# one definition for the site's Files card and the rules for a record (decided 2026-11-25: the check refuses a record
# built on a file with a notice that its design does not keep)
LICENCE_NOTICES = lb.LICENCE_NOTICES
licence_ids = lb.licence_ids


def licence_html(s, sv_text):
    """For a design adapted from licensed code (an SPDX identifier in its source, or a licence notice it carries in
    full, `licence_ids`): the identifiers, that the notices are kept in the file shown, and the licence texts that
    ship beside it (copied to the site)."""
    ids = licence_ids(sv_text)
    if not ids:
        return ""
    texts = []
    # the texts beside the reference file of this design: a proof of par's design, or a record (an entry) whose design
    # file is one of the task's references (decided 2026-11-12: those are entries, recorded under a player's handle)
    src = s.ref["sv"] if s.ref is not None else s.t.ref_files.get(s.sv_sha)
    if src is not None:
        lic = posixpath.join(posixpath.dirname(src), "LICENSES")
        if os.path.isdir(repo_file(lic)):
            texts = sorted(f for f in os.listdir(repo_file(lic)) if f.endswith(".txt"))
            texts = [page.link(rel_link(s.here, f"tasks/{s.t.name}/reference/LICENSES/{f}"), code(f)) for f in texts]
    # a reference's file names its changes to upstream (its header); a player's design need not, so its card says
    # only what licence_ids found: the notice, in the file
    kept = ("the copyright, provenance and licence notices and the list of changes are kept in the design file"
            if src is not None else "its licence notice is in the design file")
    return (f'<p class="licence">Adapted from licensed code ({", ".join(code(i) for i in ids)}): {kept}, shown in '
            "full below" + (f"; the licence texts: {and_list(texts)}" if texts else "") + ".</p>")


def reproduce_html(s):
    t = s.t
    src = (s.ref["sv"][len("svgolf/"):] if s.is_baseline
           else f"tasks/{t.name}/{posixpath.relpath(s.ref['sv'], t.dir)}" if s.ref is not None
           else f"{s.rec['record_hash']}.sv")
    # a clocked task is weighed through the clocked flow (`--seq`, as its record was): without it the comb flow
    # refuses the netlist's flops
    seq = metrics.is_clocked(t.task)
    cmd = (f"# the ranked numbers, at the scoring point (from svgolf/, with the pinned Yosys and liberty)\n"
           + ("# a clocked task: the clocked flow, --seq (the time is the register-to-register period)\n"
              if seq else "")
           + f"python3.12 score/ppa.py {src} --task tasks/{t.name}{' --seq' if seq else ''} --path \\\n"
           "    --json out.json --netlist scored.v --repaired-netlist repaired.v\n")
    expect = []
    p = s.ppa or {}
    sc = s.rec["score"] if s.rec else None
    if sc and sc.get("rtlil_sha256"):
        expect.append(("score.rtlil_sha256", code(sc["rtlil_sha256"])))
    if p.get("netlist_sha256"):
        expect.append(("ppa.netlist_sha256", code(p["netlist_sha256"])))
    if (p.get("repair") or {}).get("netlist_sha256"):
        expect.append(("ppa.repair.netlist_sha256", code(p["repair"]["netlist_sha256"])))
    if p.get("area_e4um2_sky130") is not None:
        expect.append(("ppa.area_e4um2_sky130", code(str(p["area_e4um2_sky130"]))))
        expect.append(("ppa.delay_ps_sky130", code(str(p["delay_ps_sky130"]))))
    parts = ["<p>From " + code("svgolf/") + ", with the pinned tools (" + page.link(rel_link(s.here, REPRODUCE_PAGE),
             "reproduce a score") + " lists them):</p>",
             page.code_block(cmd, "bash", name="shell", term=True)]
    if expect:
        parts.append("<p>Expect, in " + code("out.json") + ":</p>" + page.dl(expect))
    if s.sch is not None and s.sch["display"].get("drawn"):
        disp = s.sch["display"]
        prm = " ".join(f"--param {k}={v}" for k, v in disp["params"].items())
        parts.append("<p>The schematic and the critical-path data are " + code(f"site/schematics/{t.name}/{s.sv_sha[:16]}.json")
                     + " and its " + code(".svg") + ", written by " + code("site/gen_schematics.py") + " (the display "
                     "instance is " + code(f"ppa.py ... {prm} --repaired-netlist") + ", drawn by netlistsvg "
                     f"{esc(s.sch['tools']['netlistsvg'])}; repaired netlist sha256 "
                     + code(disp["repaired_sha256"][:16] + "…") + ").</p>")
    return "".join(parts)


def reproduce_pnr_html(site, s7):
    """The routed course's "Reproduce": the scored run (the image by digest, the flow, the seed, its config.mk and SDC by
    sha256), the commands of score/pnr/ that make such a job again on an x86-64 Linux host with docker, and the hashes
    the run wrote, its reference-against-routed check; or why there is none. Honest about what is not measured: the
    tools' container command has been run once under the course host's chroot, never under docker itself."""
    t = s7.t
    e = (s7.ppa or {}).get("entry")
    if e is None:
        return (f'<p class="empty">No routed result for this design: {esc((s7.ppa or {}).get("why") or lb.PNR_PENDING)}.'
                "</p>")
    run, pins = s7.ppa["run"], site.pnr_identity or {}
    img = pins.get("image") or {}
    arts = run["artifacts"]
    job = f"{t.name}_{e['netlist_sha256'][:12]}__min_s{run['seed']}"
    seq = " --seq" if e.get("cycles") is not None else ""
    cmd = ("# one routed-course job on an x86-64 Linux host with docker (score/pnr/README.md has every step)\n"
           f"# use the design's bound routed netlist as netlist.v (leaderboard/asap7pnr/{t.name}.json)\n"
           f"python3.12 score/pnr/job.py --task {t.name} --netlist netlist.v --seed {run['seed']} --out job\n"
           f"python3.12 score/pnr/run_job.py run job {job}\n")
    expect = [("image", code(f"{img.get('repo')}@{img.get('manifest_digest')}")),
              ("seed", code(str(run["seed"]))), ("config.mk sha256", code(run["config_mk_sha256"])),
              ("SDC sha256", code(run["sdc_sha256"])), ("placed netlist (1_2_yosys.v)", code(e["netlist_sha256"])),
              ("6_final.v", code(arts["6_final.v"])), ("6_final.def", code(arts["6_final.def"])),
              ("6_final.odb", code(arts["6_final.odb"])), ("area_e5um2", code(str(run["area_e5um2"]))),
              ("delay_ps", code(str(run["delay_ps"]))),
              ("equivalence with the design's netlist", code(str((run.get("lec_reference") or {}).get("verdict"))))]
    return ("<p>The scored run placed and routed this design's ASAP7 netlist bound in the routed-course table with "
            f"OpenROAD-flow-scripts from the pinned image {code(str(img.get('repo')) + ':' + str(img.get('tag')))}, used "
            f"by digest, flow {code(str(pins.get('flow')))}, at seed {run['seed']}, on an x86-64 Linux host with the image "
            f"unpacked into a rootless chroot ({code('score/pnr/pins.json')} has every pin). The same job, made again "
            "from the repository with the tools of " + code("score/pnr/") + " (the image by digest, under docker):</p>"
            + page.code_block(cmd, "bash", name="shell", term=True)
            + "<p>The run's files, to compare:</p>" + page.dl(expect)
            + f"<p>{code(f'leaderboard/asap7pnr/{t.name}.json')} keeps them and "
            + code(f"python3.12 leaderboard/leaderboard.py asap7pnr --task {t.name}")
            + " checks them offline. The job's config.mk and SDC that " + code("score/pnr/job.py")
            + " writes are this run's, byte for byte. " + code("run_job.py run")
            + " also makes the run's second equivalence check, the routed netlist against the design's netlist file "
              "(a run counts only when it says IDENTICAL). One run has been made again with these tools (2026-11-13, "
              "the tutorial task's par design), their container command under the course host's chroot: it gave the "
              "committed files byte for byte. None has been made under docker itself, so a run made again this way "
              "is expected, not yet shown, to give these hashes.</p>")


# -- the pinned ABC script (decided 2026-12-01, the owner: "we should include the abc script somewhere") -------------
# The flow files name no ABC script: score/svgolf.ys (combinational) and score/svgolf_seq.ys (clocked) run `synth
# -flatten`, whose `abc -fast` pass maps the logic once, then `abc -g ...`, each with Yosys's built-in default.
# content/abc_scripts.json holds what the rating build hands ABC for both, read back from the build by
# site/gen_abc_scripts.py (its docstring: how, and the byte-for-byte check against the pinned flow's netlist). The build
# refuses the file when a flow file it names is not the tree's (`abc_scripts`), and tests/site/test_abc_scripts.py
# compares it with a fresh capture where the rating build runs. ONE component shows it: `abc_script_card` on every
# record, reference and baseline page (the Reproduce and verify tab, both courses), `abc_rules_html` on the rules page.
ABC_SCRIPTS = "abc_scripts.json"                   # in site/content/
ABC_ANCHOR = "abc-script"                          # the rules page's section, and each design page's card
ABC_FLOWS = {False: "combinational", True: "clocked"}


def abc_scripts(site):
    """content/abc_scripts.json, checked against the flow files it was captured from (their sha256 and `abc` lines);
    BuildError when it is missing or stale."""
    path = f"{CONTENT}/{ABC_SCRIPTS}"
    data = site.content(ABC_SCRIPTS)
    again = "capture the scripts again: python3.12 site/gen_abc_scripts.py --write"
    if data is None:
        raise BuildError(f"{path} is missing: {again}")
    for name in ABC_FLOWS.values():
        f = (data.get("flows") or {}).get(name)
        if not f:
            raise BuildError(f"{path}: no `{name}` flow: {again}")
        src = f"svgolf/{f['file']}"
        lines = [ln.strip() for ln in read_text(src).splitlines() if re.match(r"\s*abc\s", ln)]
        if sha256(read_bytes(src)) != f["sha256"] or lines != f["abc_lines"] or len(f["runs"]) != 1 + len(lines):
            raise BuildError(f"{path}: captured from another {f['file']} than the tree's (its sha256 or its `abc` "
                             f"lines differ): {again}")
    hier_lines, seq_lines = hier_flow_lines()
    if hier_lines != seq_lines:
        raise BuildError(f"{HIER_FLOW}: its `synth` and `abc` lines are not score/svgolf_seq.ys's, so the clocked "
                         "flow's captured ABC script is not what an exploration entry's modules run: capture the "
                         "composed flow too")
    return data


def abc_script_text(flow, top=None):
    """One flow's ABC runs as one block: a comment line naming each run's pass and file, then its commands."""
    runs, out = flow["runs"], []
    for k, r in enumerate(runs, 1):
        by = r["by"].replace("@TOP@", top) if top else r["by"]
        out.append(f"# ABC run {k} of {len(runs)}, {flow['file']}: {by}")
        out += r["script"]
    return "\n".join(out) + "\n"


def abc_runs_words(site, here, flow):
    """"<file> runs ABC twice, in its `synth ...` and in its `abc ...` line": the file linked."""
    f = repo_html(site, f"svgolf/{flow['file']}", code(flow["file"]))
    synth = flow["runs"][0]["by"].split(" (")[0].replace(" -top @TOP@", "")
    lines = and_list([code(x) for x in flow["abc_lines"]])
    n = len(flow["runs"])
    return (f"{f} runs ABC {({1: 'once', 2: 'twice'}).get(n, f'{n} times')}, in its {code(synth)} and in its {lines} "
            "line, each time with the default script of the rating build's Yosys")


def abc_script_card(site, s):
    """The design page's card of the ABC script (the Reproduce and verify tab): its course's script, the same for every
    design of the task's kind; the routed course's says why it is the sky130 course's."""
    t, here = s.t, s.here
    flow = site.abc_scripts["flows"][ABC_FLOWS[metrics.is_clocked(t.task)]]
    how = page.link(rel_link(here, f"rules.html#{ABC_ANCHOR}"), "how they are read back")
    runs = abc_runs_words(site, here, flow)
    block = page.code_block(abc_script_text(flow, t.task.get("top")), name=f"ABC script ({flow['file']})")
    sky = (f"<p>Every design on this course is mapped with this pinned ABC script: {runs}, which hands ABC these "
           f"commands ({how}).</p>")
    routed = ("<p>This course places the design's ASAP7 netlist, the sky130 course's scored netlist in ASAP7 cells, and "
              "synthesizes nothing again, so every design on it is mapped with the sky130 course's pinned ABC script: "
              f"{runs}, which hands ABC these commands ({how}).</p>")
    return page.card(dual(sky + block, routed + block), tag="section", id_=ABC_ANCHOR, title_html="The ABC script")


HIER_FLOW = "score/svgolf_seq_hier.ys"              # the composed score's stage 2 (score/hier.py), once per module


def hier_flow_lines():
    """svgolf_seq_hier.ys's `synth` and `abc` lines as the pinned script runs them (@ABCSCRIPT@ empty; @TOP@ for the
    module): they must be svgolf_seq.ys's, so that the clocked flow's capture is what ABC runs for every module of an
    exploration entry that declares no script (`abc_scripts` refuses a tree where they are not)."""
    def lines(path):
        return [ln.strip().replace("@ABCSCRIPT@", "") for ln in read_text(path).splitlines()
                if re.match(r"\s*(synth|abc)\s", ln)]
    return lines(f"svgolf/{HIER_FLOW}"), lines("svgolf/score/svgolf_seq.ys")


def entry_abc_runs(site, script):
    """The ABC runs of every module of an exploration entry (svgolf_seq_hier.ys): the clocked flow's two captured
    runs (`synth`'s `abc -fast` and the scored `abc -g ...`), the second with the entry's declared script, when it has
    one, in place of the default's commands: Yosys hands ABC its `read_blif` and `read_library` lines, the script
    with the fixed tail `&nf; &put` (score/abc_script.py `commands`), then its `write_blif` (the order Yosys 0.53's
    abc pass writes; score/test_abc_script.py compares it with a capture)."""
    flow = site.abc_scripts["flows"][ABC_FLOWS[True]]
    runs = [dict(r) for r in flow["runs"]]
    if script is not None:
        last = runs[-1]
        head = [ln for ln in last["script"] if ln.startswith(("read_blif", "read_library"))]
        tail = [ln for ln in last["script"] if ln.startswith("write_blif")]
        runs[-1] = dict(last, script=head + abcs.commands(script) + tail,
                        by=last["by"] + " -script +... (the entry's declared script)")
    return runs


def entry_abc_script_card(site, s, xt, e):
    """An exploration entry's card of the ABC script (its Reproduce and verify tab), the ranked pages' card for the
    composed flow: the pinned script, or the entry's declared one (2026-12-02), as ABC runs it for every module."""
    here = s.here
    script = lbx.abc_script_of(e)
    flow = site.abc_scripts["flows"][ABC_FLOWS[True]]
    how = page.link(rel_link(here, f"rules.html#{ABC_ANCHOR}"), "how they are read back")
    f = repo_html(site, f"svgolf/{HIER_FLOW}", code(HIER_FLOW))
    synth = flow["runs"][0]["by"].split(" (")[0].replace(" -top @TOP@", "")
    abc_line = code(flow["abc_lines"][0])
    rule = page.link(rel_link(here, xt.page + "#scoring"), "the task's rule")
    runs = entry_abc_runs(site, script)
    text = "\n".join(f"# ABC run {k} of {len(runs)}, {HIER_FLOW}: {r['by'].replace('@TOP@', '<module>')}\n"
                     + "\n".join(r["script"]) for k, r in enumerate(runs, 1)) + "\n"
    if script is None:
        words = (f"<p>Every module of this entry is mapped with the pinned ABC script: {f}, run once for each module, "
                 f"runs ABC twice, in its {code(synth)} and in its {abc_line} line, each time with the default script "
                 f"of the rating build's Yosys, which hands ABC these commands ({how}). The entry declares no script "
                 f"of its own ({rule}).</p>")
    else:
        sha = (e.get("score") or {}).get("abc_script_sha256") or ""
        words = (f"<p>This entry declares its own ABC script ({rule}): its declaration's {code('abc_script')},</p>"
                 + page.code_block(script + "\n", None, name="abc_script")
                 + f"<p>sha256 {code(sha)}. For every module, {f} runs ABC twice: in its {code(synth)} with the "
                 f"default script, and in its {abc_line} line with the entry's script, to which the checker appends "
                 f"the fixed tail {code('&nf; &put')} that maps the network onto the gates. ABC is handed these "
                 f"commands ({how}).</p>")
    block = page.code_block(text, None, name=f"ABC script ({HIER_FLOW})")
    return page.card(words + block, tag="section", id_=ABC_ANCHOR, title_html="The ABC script")


def abc_rules_html(site):
    """The rules page's section on the ABC script: what the flows run, the block per course, the gate library."""
    data = site.abc_scripts
    comb, seq = data["flows"]["combinational"], data["flows"]["clocked"]
    same = [r["script"] for r in comb["runs"]] == [r["script"] for r in seq["runs"]]
    if same:
        n = len(comb["runs"])
        out = [f"# the same {n} ABC runs in {comb['file']} and {seq['file']} (clocked tasks)"]
        for k, (rc, rs) in enumerate(zip(comb["runs"], seq["runs"]), 1):
            a, _, why = rc["by"].replace(" -top @TOP@", "").partition(" (")
            b = rs["by"].replace(" -top @TOP@", "").split(" (")[0]
            by = f"{a} / {b}" if a != b else a
            out += [f"# ABC run {k} of {n}: {by}" + (f" ({why}" if why else "")] + rc["script"]
        blocks = page.code_block("\n".join(out) + "\n", name="ABC script")
    else:
        blocks = "".join(page.code_block(abc_script_text(f), name=f"ABC script ({f['file']})") for f in (comb, seq))
    genlibs = {tuple(r["genlib"]) for f in (comb, seq) for r in f["runs"]}
    genlib = (page.details("the gate library Yosys writes for ABC (the same for every run)",
                           "<p>ABC maps onto these gates (" + code("stdcells.genlib") + " in the run's directory): an "
                           "area for each and a delay of 1 on every pin, so that " + code("map") + " and " + code("&nf")
                           + " cost a gate by these areas and a path by its gates.</p>"
                           + page.code_block("\n".join(next(iter(genlibs))) + "\n", name="stdcells.genlib"))
              if len(genlibs) == 1 else "")
    b = data["build"]
    words = (f"<p>Every design is mapped by ABC, inside Yosys, with one fixed script per flow. The flow files name no "
             f"script: {abc_runs_words(site, 'rules.html', comb)}; {code(seq['file'])}, the clocked tasks' flow, "
             f"does the same. These are the commands the rating build ({code(b['version_line'])}) hands ABC, read "
             f"back from the build by {code('site/gen_abc_scripts.py')}: it runs the pinned flow on a task's design, "
             f"then the same flow keeping ABC's script files ({code('abc -showtmp -nocleanup')}), and takes them only "
             f"when the second run's netlist is the first's, byte for byte. {code('site/content/abc_scripts.json')} "
             "holds them; the site refuses it when a flow file has changed since, and a test compares it with a new "
             "capture.</p>")
    courses = (anchored_heading(3, f"{ABC_ANCHOR}-sky130", "sky130")
               + "<p>The course's scored netlist is ABC's second run's output, weighed cell by cell.</p>" + blocks
               + anchored_heading(3, f"{ABC_ANCHOR}-{COURSE2}", "ASAP7 · placed and routed")
               + "<p>The course places the sky130 course's scored netlist in ASAP7 cells and synthesizes nothing "
                 "again, so its script is the same.</p>" + blocks)
    return "<section>" + anchored_heading(2, ABC_ANCHOR, "The ABC script") + words + courses + genlib + "</section>"


def detail_head(s, title_html, status, lead, kind, chips=(), sub_html=None):
    t, here = s.t, s.here
    tags = [status] if status else []
    tags += list(chips)
    tags.append(page.badge(f"scored at {point_text(t.point)}", "plain"))
    return page.page_head(
        crumbs_html=(f'<a href="{rel_link(here, "index.html")}"><span class="back" aria-hidden="true">‹</span>'
                     f'Tasks</a> / <a href="{rel_link(here, t.page)}">{esc(task_word(t))}</a> / {esc(kind)}'),
        title_html=title_html, sub_html=sub_html, tags_html=" ".join(tags), lead_html=lead)


WRITEUP_ASK = ("Write it up: `leaderboard/writeups/<record_hash>.html`, copied from "
               "`leaderboard/writeups/TEMPLATE.html`, its first line the submission's short title (HTML, inline SVG "
               "figures welcome). Say what the idea is, why it scores as it does, how the proof goes, what did not "
               "work and what it was built on; a record goes in with its writeup, and a writeup never changes the "
               "record.")
WRITEUP_ASK_PR = (" It goes in the record's pull request (`leaderboard.py submit` takes it along, and `submit` and the "
                  "pull request's check refuse a record without one).")


def writeup_ask(config):
    """The request for a writeup in How to submit and llms.txt (decided 2026-11-13), with where it goes in the state
    the tree is in: the pull request only where submissions are open."""
    return WRITEUP_ASK + (WRITEUP_ASK_PR if submissions_open(config) else "")
# one line (decided 2026-11-16, the record page's Writeup tab): what a writeup is, the rules page says ("How to add a
# writeup" links it)
WRITEUP_PROMPT = "No writeup yet. Anyone may add one, figures included, in a pull request; it never changes the record."


def writeup_card(site, here, rec):
    """A record's writeup as a card (decided 2026-11-13, the owner's UI feedback item 3; since 2026-11-16 the page's
    Writeup tab, whose pane holds the id `writeup`), its title being the page's heading; without one, one line that
    says so and links how to add one (the rules page's "Writeups")."""
    w = site.writeups.get(rec["record_hash"])
    how = page.link(rel_link(here, f"rules.html#{WRITEUPS_ANCHOR}"), "How to add a writeup")
    if w is None:
        return f'<p class="empty writeup-none">{esc(WRITEUP_PROMPT)} {how}.</p>'
    src = f"svgolf/leaderboard/writeups/{rec['record_hash']}.html"
    return page.card(f'<div class="writeup-body">{w[1]}</div>', tag="section", title_html="The writeup",
                     cls="writeup", foot_html=f'<p class="fine">From {code(shown_path(src))}, kept beside the record '
                                              f"(it is not part of the record or its hash). {how}.</p>")


def overview_parts(site, s):
    """(the overview's inner HTML: the dashboard, or why there are no ranked numbers; the area-time plot's inner HTML,
    or None; the Charts tab's comparison, `compare_html`, or "") of the subject `s` in the view of its task
    (`s.t.pdk`)."""
    t = s.t
    pdk = t.pdk
    p = par_design(t)
    par = st_point(p, pdk) if p is not None and p["exact"] is not None else None
    designs = plotted(t)
    if s.d is None:
        why = (lb.unranked_reason(s.rec, t.task, flow=t.flow, identity=site.ppa_identity, input_drive=t.drive,
                                  statement=t.statement, pdk=pdk, asap7=t.a7_table, asap7_identity=site.a7_identity,
                                  asap7pnr=t.pnr_table, pnr_identity=site.pnr_identity)
               if s.rec else (s.ppa or {}).get("why")) or f"no {PDK_AXIS[pdk]} weighing at the scoring point"
        return f'<p class="empty">No ranked numbers to show: {esc(why)}.</p>', None, ""
    recs = [{"id": r["record_hash"], "kind": "record", "player": r["player"], "area": lb.row_area(r),
             "time": r["time_ps"]} for r in t.ranked()]
    st = standing.standing(st_point(s.d, pdk), recs, par, [st_point(d, pdk) for d in designs])
    return (dashboard_html(s, st, par, designs), area_time_html(s, par),
            compare_html(s, page.dl(board_rows(s, st, designs))))


def pnr_block(site, s):
    """The routed course's result for the subject's design, shaped as the dashboard reads a record's `ppa` block (its
    cells after place and route, flops, unit depth, input drive), with `entry` (its bound entry), `run` (the scoring
    run) and `a0` (the cells-only column, `a0_of`); or {"why": the reason} without a bound entry (`pnr_of`)."""
    t = s.t
    status, why, e = pnr_of(site, t, s.sv_sha, s.rec)
    if status != "bound":
        return {"why": why}
    run = next(r for r in e["runs"] if r["role"] == "scoring")
    a7 = lb.asap7_entry(t.a7_table, s.sv_sha)
    return {"cells_asap7": run["cells_out"], "flops": a7["flops"], "unit_depth": a7["depth"],
            "setup": {"input_drive": (site.a7_identity or {}).get("input_drive")}, "entry": e, "run": run,
            "a0": a0_of(None, a7)}


LAYOUTS_REPO = f"svgolf/{lb.PNR_LAYOUTS}"           # the committed pictures (leaderboard.py asap7pnr --import)


def layout_file(t, sv_sha, thumb=False):
    """The site path of a design's layout picture (one per design file; pages of one design share it)."""
    return f"tasks/{t.name}/layouts/{sv_sha[:16]}{'.thumb' if thumb else ''}.webp"


def layout_html(site, s):
    """The routed course's layout picture of the subject's design (decided 2026-11-12: "show the generated images in
    the schematic section of each submission"; 2026-11-13, the owner's UI feedback items 1 and 10: a tab of its own,
    "Layout", beside the schematic, on the routed course only): its scoring run's, as committed under site/layouts/
    (checked against the sha256 its entry records): the 640 px thumbnail, the full picture where the screen has the
    pixels for it (`srcset`), linked at full size, and its caption. Without a bound routed result, why there is none
    ("No layout yet: place and route pending"); never another design's picture."""
    t = s.t
    status, why, e = pnr_of(site, t, s.sv_sha, s.rec)
    L = (e or {}).get("layout") if status == "bound" else None
    if L is None:
        words = "No layout yet: place and route pending" if why in (None, lb.PNR_PENDING) else f"No layout: {why}"
        return f'<figure class="layout-fig layout-none"><p class="empty">{esc(words)}.</p></figure>'
    files = []
    for key, thumb in (("image", False), ("thumb", True)):
        rel = f"svgolf/{L[key]}"
        raw = read_bytes(rel) if os.path.isfile(repo_file(rel)) else None
        if raw is None or sha256(raw) != L[f"{key}_sha256"]:
            site.warn(f"{t.name}: {L[key]} is not the picture leaderboard/asap7pnr/{t.name}.json records: not shown")
            return ('<figure class="layout-fig layout-none"><p class="empty">No layout: its picture is not the one its '
                    "result records.</p></figure>")
        out = layout_file(t, s.sv_sha, thumb)
        if out not in site.files:                         # one file per design; the pages of one design share it
            site.copy(out, rel)
        files.append(rel_link(s.here, out))
    (w, h), (tw, th) = L["image_px"], L["thumb_px"]
    name = (f"record {s.rec['record_hash'][:12]}" if s.rec is not None and s.ref is None else
            (s.ref or {}).get("stem") or "this design")
    own = lb.asap7pnr_entry(t.pnr_table, s.sv_sha)
    shared = ""
    if own is not None and lb.PNR_SHARES_KEY in own and e is not own:     # one run per netlist (decided 2026-11-27)
        first = ", ".join(f"record {x[7:19]}" if x.startswith("record:") else x.replace(":", " ", 1) for x in e["of"])
        shared = (f"Its placed netlist is the same file as {first}'s, so it shows that design's run: one run per "
                  "netlist, its first request's. ")
    return (f'<figure class="layout-fig">'
            f'<a class="layout-link" href="{esc(files[0])}"><img src="{esc(files[1])}" '
            f'srcset="{esc(files[1])} {tw}w, {esc(files[0])} {w}w" sizes="(min-width: 48rem) 40rem, 92vw" '
            f'width="{tw}" height="{th}" loading="lazy" decoding="async" '
            f'alt="Placed and routed layout of {esc(name)} on ASAP7"></a>'
            f'<figcaption class="fine">{esc(shared)}{esc(L["caption"])} '
            + page.link(files[0], f"Full size ({w} × {h} px, {kb_text(L['image_bytes'])})") + ".</figcaption></figure>")


def detail_sections(site, s, ge_tables):
    """The parts every detail page shares: (the overview, the area-time plot, the netlist card, the subject on the
    routed course). The overview is the dashboard (or why there are no ranked numbers, with no plot then), in both
    courses (`dual`: the course selector); the netlist card holds the schematic, the critical path and the cells as
    tabs (page.tabs: without the script, panes one under the other), from the sky130 weighing, and on the routed
    course a fourth tab, Layout, the routed course's scored run (`layout_html`; decided 2026-11-13: no ASAP7 layout
    anywhere on the page on sky130)."""
    t = s.t
    load_schematic(site, s)
    sky_over, sky_plot, sky_cmp = overview_parts(site, s)
    with t.view(COURSE2):
        s7 = Subject(t, s.here, rec=s.rec, ref=s.ref)
        s7.ppa = pnr_block(site, s7)
        if "entry" not in s7.ppa:
            s7.d = None
        a7_over, a7_plot, a7_cmp = overview_parts(site, s7)
    a7_over = suffix_ids(a7_over, f"-{COURSE2}")
    a7_plot = suffix_ids(a7_plot, f"-{COURSE2}") if a7_plot else None
    if s.d is not None:
        overview = f'<section id="dashboard" aria-label="the ranked numbers">{dual(sky_over, a7_over)}</section>'
    else:
        overview = page.card(dual(sky_over, a7_over), tag="section", id_="dashboard", title_html="Area, time and score")
    plot = ""
    if sky_plot or a7_plot:
        def none(lib):
            return f'<p class="empty">No {lib} numbers for this design: nothing to plot.</p>'
        unit = nocase(esc("µm² × ps · lower left is better"))
        if sky_plot and a7_plot:
            # numbers on both courses (decided 2026-11-16, the owner's item 4): both plots, the course in view first
            # (style.css orders them), each under its course's name, the other one's said to be so
            plot = page.card(
                '<div class="at-courses">'
                f'<div class="at-course at-sky130"><h3 class="at-head">sky130{pdk_text("", " · the other course")}'
                f"</h3>{sky_plot}</div>"
                f'<div class="at-course at-{COURSE2}"><h3 class="at-head">ASAP7 · placed and routed'
                f'{pdk_text(" · the other course", "")}</h3>{a7_plot}</div></div>',
                tag="section", id_="area-time", title_html="Area against time",
                actions_html=f'<span class="label">{size_tag(t, s.here, " · ")}{unit}</span>')
        else:
            plot = page.card(dual(sky_plot, a7_plot or none(PDK_AXIS[COURSE2])) if sky_plot else a7_plot,
                             tag="section", id_="area-time", title_html="Area against time",
                             actions_html=f'<span class="label">{size_tag(t, s.here, " · ") if sky_plot else ""}'
                                          f'{unit}{pdk_text("", " · ASAP7 routed")}</span>')
        if not sky_plot:                 # numbers on the routed course only: the card is that course's alone (the
            plot = dual(f'<p class="empty">{esc(NO_CHART)}</p>', plot)      # Charts tab says so on sky130)
    # the comparison with par and the board's neighbours, each course's own (the selector picks it), above the plots;
    # a course without numbers shows none (its plot's place says so)
    a7_cmp = suffix_ids(a7_cmp, f"-{COURSE2}") if a7_cmp else ""
    if sky_cmp or a7_cmp:
        def compare(body):
            return page.card(body, tag="section", id_="compare", title_html="Against par and the neighbours on the board")
        plot = (compare(dual(sky_cmp, a7_cmp)) if sky_cmp and a7_cmp else
                dual(compare(sky_cmp), "") if sky_cmp else dual("", compare(a7_cmp))) + plot
    # each pane says the size it shows (the drawing is at a smaller one, the other two at the scoring point), as the
    # three cards' heads did
    disp = (s.sch or {}).get("display") or {}
    drawn = (scale_label(f"drawn at {point_words(disp['params'], t)}")
             if disp.get("drawn") and disp["params"] != s.sch["scored"]["params"] else "")
    scored = scale_label(f"at {point_text(t.point)} · scored")
    a7_note = (f'<p class="pdk-{COURSE2} pdk-note small">The schematic, the critical path and the cells are the sky130 '
               "weighing's; the layout is the routed course's scored run.</p>")
    netlist = page.card(a7_note + page.tabs([("schematic", "Schematic", drawn + schematic_html(s)),
                                             ("critical-path", "Critical path", scored + critical_path_html(s)),
                                             ("cells", "Cells", scored + cells_html(s, ge_tables)),
                                             ("layout", "Layout", scale_label(f"ASAP7 placed and routed · at "
                                                                              f"{point_text(t.point)}")
                                              + layout_html(site, s), f"pdk-{COURSE2}")],
                                            label_text="the netlist: schematic, critical path, cells, layout"),
                        tag="section", id_="netlist", title_html="The netlist")
    return overview, plot, netlist, s7


def scale_label(text):
    """The size a netlist pane shows ("drawn at N = 4", "at N = 16 · scored"), at its top right."""
    return f'<p class="label pane-scale">{esc(text)}</p>'


# A detail page's tabs, in this order and with these names (decided 2026-11-16): (pane id, tab label). The ids are
# the URL fragments that name the tabs (`#writeup`); the cards inside keep their own ids (`#sources`, `#netlist`,
# `#area-time`, ...), so a link to a card opens its tab and lands on the card.
DETAIL_TABS = (("source", "Source and proof"), ("writeup", "Writeup"), ("schematics", "Schematics"),
               ("charts", "Charts"), ("reproduce", "Reproduce and verify"))
NO_CHART = "No chart: this design has no ranked numbers to plot."
NO_WRITEUP_REFERENCE = "No writeup: writeups belong to records, and this proof of par's design has no record."
NO_WRITEUP_BASELINE = ("No writeup for this baseline yet: a baseline is a comparison design, not a record, and the task "
                       "page's Baselines card says what it is.")


def card_row(cards):
    """Cards side by side where the page is wide enough (one under the other on a phone): the facts of a record and
    of its proof, the checker and a combinational record's post-synthesis check. A lone card takes the width."""
    cards = [c for c in cards if c]
    return f'<div class="card-row">{"".join(cards)}</div>' if cards else ""


def detail_layout(overview, panes, tabs=DETAIL_TABS):
    """A detail page's body under its head (decided 2026-11-16: tabs): the overview (the dashboard: the scores, the
    place on the board and its note), which every tab shares, then the tab bar and its five panes, `panes` keyed by
    DETAIL_TABS' ids: "Source and proof" (the sources, across the page, then the record's or the reference's facts and
    the proof's), "Writeup", "Schematics" (the netlist card and its own tabs), "Charts" (the area-time plot) and
    "Reproduce and verify" (the commands, then a record's checker and post-synthesis check: decided 2026-11-13, the
    owner's UI feedback item 4, "boring": out of the way). Every tab is kept on every page: a tab with nothing to show
    says so in one line (`NO_CHART`, a record's writeup prompt, `NO_WRITEUP_REFERENCE`). Without JavaScript, and
    printed, the panes stand one under the other in this order, each under its title, and the tab bar is a row of
    links to them (page.tabs). `tabs`: an exploration entry's page passes its own names (`ENTRY_TABS`: "Source" for
    "Source and proof"), and a pane it leaves out of `panes` has no tab (`entry_page`: a tab without data)."""
    return overview + page.tabs([(pid, label, panes[pid]) for pid, label in tabs if pid in panes],
                                label_text="sections of this page", page=True)


def chart_pane(plot):
    """The Charts tab's content: the comparison with par and the board's neighbours (`compare_html`), then the
    area-time plot's card (both courses' plots where the design has numbers on both, the course in view first), or one
    line when the design has no ranked numbers."""
    return plot or f'<p class="empty">{esc(NO_CHART)}</p>'


def param_range_html(t):
    """For which parameters a task's statement is proved, from task.json's `parameters`: "for every `N` and `W` with
    `1 <= N`, `N*W < 2^31`, `1 <= W`" (each range's conditions in the task's order, a condition two ranges share once:
    the ranges are task.json's text, each a comma-separated list of conditions; each condition kept on one line, the
    line wrapping between them), or "at its one fixed size"."""
    params = t.task.get("parameters") or []
    if not params:
        return "at its one fixed size"
    names, conds = param_ranges(t)
    return f"for every {and_list([code(n) for n in names])} with " + ", ".join(code(c) for c in conds)


def param_ranges(t):
    """(the parameters' names, their range conditions) of task.json's `parameters`, each condition once, in the task's
    order: what the statement's `inRange` bounds (tests/site checks the two agree)."""
    conds = []
    for p in t.task.get("parameters") or []:
        for c in str(p["range"]).split(", "):
            if c not in conds:
                conds.append(c)
    return [p["name"] for p in t.task.get("parameters") or []], conds


RANGE_PLACEHOLDER = re.compile(r"\{\{range\}\}([,.;:]?)")   # in content/tasks/<t>.md: `param_range_md`


def range_tex(text):
    r"""A parameter or a range condition of task.json as TeX (2026-11-30): `1 <= N < 2^20` is `1 \le N < 2^{20}`,
    `N*W < 2^31` is `N \cdot W < 2^{31}`, and a name of two or more letters is upright-italic `\mathit{AccW}`, as the
    tasks' texts write them."""
    tex = re.sub(r"\^(\w+)", r"^{\1}", text)
    tex = re.sub(r"(?<![\\\w])([A-Za-z][A-Za-z0-9_]+)", r"\\mathit{\1}", tex)
    tex = tex.replace("<=", r"\le").replace(">=", r"\ge").replace("*", r" \cdot ")
    return re.sub(r" +", " ", tex)


def param_range_md(t, tail="", tex=True):
    r"""The range a task's statement is proved for, as Markdown for its text (decided 2026-11-17: generated, so that no
    sentence says "every N >= 1" where the statement bounds N), typeset since 2026-11-30: "every $N$ with
    $1 \le N < 2^{20}$", "every $N,$ $W$ and $\mathit{AccW}$ with $1 \le N \le 256,\ ...$", or "its one fixed size".
    `tail`, the punctuation the text puts right after it, goes inside the last formula, and a list's commas inside
    theirs, so that none can start a line; `tex=False`: the conditions as code (the home page, which has no formula)."""
    names, conds = param_ranges(t)
    if not names:
        return "its one fixed size" + tail
    if not tex:
        return f"every {and_list([f'`{n}`' for n in names])} with " + ", ".join(f"`{c}`" for c in conds) + tail
    each = [f"${range_tex(n)}{',' if k < len(names) - 2 else ''}$" for k, n in enumerate(names)]
    listed = " ".join(each[:-2] + [" and ".join(each[-2:])])
    sep = r",\ "                                   # TeX: a comma and a space between the conditions
    return f"every {listed} with ${sep.join(range_tex(c) for c in conds)}{tail}$"


TIME_LIMITS = "svgolf/score/time_limits.json"       # the references' measured proof builds (score/time_limits.py)


def reference_build_runs(t, stem):
    """The wall-clock seconds of the cold runs score/time_limits.json records for the proof of a task's reference
    `stem` (`wall_s`: the compile of its Solution.lean, the stage a record's `proof.build_seconds` times), or []."""
    if not os.path.isfile(repo_file(TIME_LIMITS)):
        return []
    runs = ((((json.loads(read_text(TIME_LIMITS)).get("tasks") or {}).get(t.name) or {}).get("references") or {})
            .get(stem) or {}).get("wall_s") or []
    return [x for x in runs if isinstance(x, (int, float))]


def proof_line_html(s):
    """The Source and proof tab's first line (decided 2026-11-16, the owner's item 5): what is proved, for which
    parameters and how long the check took, each from data the build has: the task's statement summary (its public
    one-line summary, content/tasks/<task>.json `subtitle`; the words link the statement on the task page), the
    parameters' ranges (task.json `parameters`, `param_range_html`) and the measured proof build: a record's own
    (`proof.build_seconds`, the checker's compile of the proof, wall clock), else for a reference the cold runs
    score/time_limits.json keeps (`reference_build_runs`); without either the line says nothing about time. A record
    checked under another statement than the task's now proves that one: the line says so instead of claiming
    today's."""
    t, rec = s.t, s.rec
    statement = page.link(rel_link(s.here, f"{t.page}#spec"), "the task's statement")
    if s.is_baseline:
        return (f'<p class="proof-line">{page.badge("proved, banlist lifted", "banned")} {statement} · '
                f"{param_range_html(t)} · checked with the task's banlist lifted ({code('check.py --lift-banlist')}); "
                "the check with the banlist still rejects the design, which uses a banned operator: not rankable</p>")
    if rec is not None and t.statement is not None and lb.statement_mismatch(rec, t.statement):
        return (f'<p class="proof-line">{page.badge("proved", "draft")} against another version of {statement} than '
                f"today's: {esc(lb.statement_mismatch(rec, t.statement))}.</p>")
    what = (t.subtitle or "").strip().rstrip(".")
    parts = [statement + (f": {esc(what)}" if what else ""), param_range_html(t)]
    secs = ((rec or {}).get("proof") or {}).get("build_seconds")
    runs = reference_build_runs(t, s.ref["stem"]) if rec is None and s.ref is not None else []
    if isinstance(secs, (int, float)):
        parts.append(f"the proof built in {esc(f'{secs:g}')} s when checked")
    elif runs:
        lo, hi = min(runs), max(runs)
        span = f"{lo:g}" if lo == hi else f"{lo:g} to {hi:g}"
        parts.append(f"the proof built in {esc(span)} s in {len(runs)} cold run{'' if len(runs) == 1 else 's'}")
    return f'<p class="proof-line">{page.badge("proved", "proved")} ' + " · ".join(parts) + "</p>"


def sources_card(s, sv_text, lean_text, sv_name, lean_name, sv_src, lean_src, lines, downloads, *, folded=None,
                 licence=True):
    """The sources: the design file in a code box (its head names it and downloads it under that name), the proof
    folded under it, a licence's notice above them. `folded` (an exploration entry's page, `entry_page`): (summary
    HTML, the folded code box) in the proof's place, its declaration; `licence` False: no licence notice is looked
    up (an exploration entry's design is a task's reference file, not a record's)."""
    dl_ = " ".join(f'<a class="codebox-dl" href="{esc(rel_link(s.here, href))}" download="{esc(sv_name)}">'
                   f"{esc(text)}</a>" for href, text in downloads)
    under = page.details(*folded) if folded else \
        page.details(f"{code(lean_name)} ({lines} code lines)", page.code_block(lean_text, "lean", src=lean_src))
    return page.card((licence_html(s, sv_text) if licence else "")
                     + page.code_block(sv_text, "sv", src=sv_src, name=sv_name, actions_html=dl_) + under,
                     tag="section", id_="sources", title_html="The sources")


def status_badge_of(t, rec):
    """A player's record's place on the board, as a badge (or None)."""
    row = next((r for r in t.ranked() + t.board["unranked"] if r["record_hash"] == rec["record_hash"]), None)
    if row in t.board["frontier"]:
        return page.badge("on the Pareto frontier", "frontier")
    if row in t.board["unranked"]:
        return page.badge("not ranked", "draft")
    if row:
        return page.badge(f"layer {row['layer']}", "layer")
    return None


def record_page(site, t, rec, ge_tables):
    h = rec["record_hash"]
    here = f"tasks/{t.name}/records/{h}.html"
    base = f"tasks/{t.name}/records/{h}"
    data_rel = f"svgolf/leaderboard/data/{t.name}/{h}"
    for ext in (".json", ".sv", ".lean"):
        site.copy(base + ext, data_rel + ext)
    sc, proof, chk, ps = rec["score"], rec["proof"], rec["checker"], rec["postsynth"]
    is_ref = rec["player"] == site.config["reference_player"]
    ref = t.ref_of_record.get(h)
    s = Subject(t, here, rec=rec, ref=ref if is_ref else None)
    lead = None
    if is_ref:
        what = (f"par's design, {code(ref['stem'])}: its design and its proof "
                f"{code(posixpath.basename(ref['lean']))} ({ref['proof_lines']} code lines)"
                + (f". {md_inline(ref['description'])}" if ref["description"] else ".")) if ref else \
            "a design of the maintainers that is not a proof of par's design."
        # par in a view only where that view's par is this reference (the two libraries may choose different ones),
        # as on a reference's own page
        lead = (f"<p>Recorded by the maintainers from {what} The record shows that design passing the "
                "whole checker. It is "
                + both(t, lambda: "par, the bar to beat" if ref is not None and t.par is ref else "shown with par",
                       inline=True)
                + ", not a player's entry, and it is not ranked among "
                f"the submissions ({page.link(rel_link(here, t.page + '#leaderboard'), 'the leaderboard')}).</p>")
    status = (both(t, lambda: page.badge("par, not an entry" if ref is not None and t.par is ref
                                         else "par's design: not an entry", "par"), inline=True) if is_ref
              else both(t, lambda: status_badge_of(t, rec) or "", inline=True))
    # who made it, on which task, and when (decided 2026-11-11): no score in the title, since the score depends on the
    # course and the title cannot switch with it; the record's hash is a chip, and keeps each <title> unique
    who = ref["stem"] if is_ref and ref else rec["player"]
    when = "reference" if is_ref and ref else rec["submitted_at"][:10]
    where = "the tutorial" if t.listing == "tutorial" else t.name
    # (decided 2026-11-13) the heading is the submission's title (its writeup's, else its file's stem); who made it,
    # on which task and when is the line under it
    title = record_title(site, rec)
    # a player's entry whose design file is byte for byte a reference design: its mark (decided 2026-11-17)
    copy_of = None if is_ref else site.reference_designs.get(rec["files"]["sv"]["sha256"])
    chips = ([reference_mark(copy_of)] if copy_of else []) + [page.badge(f"record {h[:12]}", "plain")]
    head = detail_head(s, esc(title), status, lead, "record", chips=chips,
                       sub_html=f"{esc(who)} on {esc(where)} · {esc(when)}")
    overview, plot, netlist, s7 = detail_sections(site, s, ge_tables)

    def card(i, title_html, content_html):
        return page.card(content_html, tag="section", id_=i, title_html=title_html)
    files = rec["files"]
    sv_text = read_text(data_rel + ".sv")
    lean_text = read_text(data_rel + ".lean")
    # (decided 2026-11-13: no diff against an earlier record; a reader diffs the downloads if they want to)
    record = card("record", "The record", page.dl([
        ("task", page.link(rel_link(here, t.page), task_ref_html(t))),
        ("player", esc(rec["player"])),
        ("assisted by", linked_text(site, t, rec, "; ".join(rec["assisted_by"]), here, names=False)
         or "none (an unassisted claim)"),
        ("submitted", esc(rec["submitted_at"])),
        ("notes", notes_html(site, t, rec, here)),
        *remade_rows(rec),
        ("scoring point", esc(point_text(sc["scoring_point"]))),
        ("downloads", " ".join(page.link(rel_link(here, base + ext), code(h[:12] + ext)) for ext in (".sv", ".lean", ".json"))),
    ])
        # the sha256 rows, for checking (2026-11-11: folded)
        + page.details("hashes", page.dl([
            ("design", f"{code(files['sv']['name'])} sha256 {code(files['sv']['sha256'])}"),
            ("proof", f"{code(files['lean']['name'])} sha256 {code(files['lean']['sha256'])}"
                      + (f": the proof of the reference {code(ref['stem'])} ({code(posixpath.basename(ref['lean']))}, "
                         f"{ref['proof_lines']} code lines)" if is_ref and ref else "")),
            ("canonical text", f"sha256 {code(rec.get('canonical_sha256', ''))}"),
            *([("player's proof", f"sha256 {code(rec[lb.REMADE_KEY]['original_lean_sha256'])}, in record "
                                  f"{code(rec[lb.REMADE_KEY]['from_record'][:12])} (the repository's history)")]
              if (rec.get(lb.REMADE_KEY) or {}).get("proof") == "maintainer port" else []),
            ("record hash", code(h)),
        ])))
    proof_card = card("proof", "The proof", page.dl([
        ("code lines", str(proof.get("lines"))),
        ("build time", esc(f"{proof.get('build_seconds')} s")),
        ("axioms", ", ".join(code(a) for a in proof.get("axioms", []))),
        ("tactics seen", ", ".join(code(x) for x in proof.get("tactics", [])) or "none"),
        ("imports", ", ".join(code(x) for x in proof.get("imports", []))),
    ]))
    flow_rows = [("Yosys", chk.get("yosys")), ("Verilator", chk.get("verilator")), ("Lean toolchain", chk.get("lean_toolchain")),
                 ("svGolf revision", chk.get("svgolf_revision")),
                 (f"{site.config['library']['name']} revision", chk.get("lean_surfaces_revision")),
                 ("canonicalization script", chk.get("canon_script_sha256")), ("scoring script", chk.get("script_sha256")),
                 ("GE table", chk.get("ge_table_sha256")), ("extractor", chk.get("extractor_sha256")),
                 ("canonical RTLIL", sc.get("rtlil_sha256"))]
    mism = lb.flow_mismatch(lb.flow_of(rec), t.flow)
    flow_note = ('<p class="small">Checked under the pinned flow of this site\'s boards.</p>' if not mism else
                 f'<p class="small">Checked under another flow ({esc(", ".join(mism))} differ): not ranked.</p>')
    # the versions and hashes, folded (2026-11-11) under the tools' versions the record names ("Yosys 0.53")
    named = [" ".join(str(v).split()[:2]) for v in (chk.get("yosys"), chk.get("verilator")) if v]
    checker = card("checker", "Checker and flow", flow_note
                   + page.details(esc(", ".join(named + ["the checker: versions and hashes"])),
                                  page.dl([(k, code(v) if v else '<span class="muted">not recorded</span>')
                                           for k, v in flow_rows]))
                   + page.details("the checker's files (sha256)", page.table(
                       ["file", "sha256"], [[f'<code>{esc(f).replace("/", "/<wbr>")}</code>', code(s_)]
                                            for f, s_ in sorted(chk.get("files", {}).items())], cls="hashes")))
    if isinstance(ps.get("points"), list):         # a clocked record's (its table goes across the page)
        postsynth = card("postsynth", "Post-synthesis check", postsynth_clocked_html(t, ps))
    else:
        ps_rows = [("mode", esc(lb.record_mode(ps))), ("vectors", esc(ps.get("vectors"))),
                   ("mismatches", esc(ps.get("mismatches"))), ("point", esc(ps.get("point", ""))),
                   ("seed", code(ps.get("seed", ""))),
                   ("salted", "yes (a secret salt: the vectors were not predictable)" if ps.get("salted") else "no")]
        if "full_vectors" in ps:
            ps_rows.insert(2, ("full set", esc(ps["full_vectors"])))
        agreed = ("agreed on every one" if ps.get("mismatches") == 0
                  else f"disagreed on {ps.get('mismatches')} (a record the checker accepted should have none)")
        # compact (decided 2026-11-13): the verdict, the run's facts folded
        postsynth = card("postsynth", "Post-synthesis check",
                         f'<p class="small">ls-sv\'s reading of the design and the scored netlist, simulated on the same '
                         f"vectors, {esc(agreed)}. The vectors are a sample of the inputs: a guard against the two tools "
                         "disagreeing, not a proof.</p>"
                         + page.details("the run: mode, vectors, point, seed, salt", page.dl(ps_rows)))
    sources = sources_card(s, sv_text, lean_text, files["sv"]["name"], files["lean"]["name"], data_rel + ".sv",
                           data_rel + ".lean", proof.get("lines"), [(base + ".sv", "download")])
    verify = (f"# re-run the whole check on this record's files (the cost of the original check)\n"
              f"H={h}\n"
              f"mkdir -p rec/{t.name} && cp \"$H.json\" \"$H.sv\" \"$H.lean\" rec/{t.name}/\n"
              f"python3.12 leaderboard/leaderboard.py verify --data-dir rec --task {t.name} --full\n")
    # the card's id is its tab's (the pane `reproduce`, DETAIL_TABS)
    reproduce = page.card(dual(reproduce_html(s), reproduce_pnr_html(site, s7))
                          + "<h3>Verify the record</h3><p>Download the three files, then from <code>svgolf/</code>:</p>"
                          + page.code_block(verify, "bash", name="shell", term=True)
                          + "<p><code>verify --offline</code> checks only the hashes and the arithmetic; plain "
                            "<code>verify</code> also rescores the design (no Lean; seconds for most designs, a minute or "
                            "more for the largest) on sky130. Routed ASAP7 results are checked from their routed table.</p>",
                          tag="section", title_html="Reproduce and verify")
    # the checker's card and a combinational record's post-synthesis facts, folded, under the commands (decided
    # 2026-11-13, the owner's UI feedback item 4: out of the way; since 2026-11-16 in the Reproduce and verify tab), side
    # by side where there is room; a clocked record's per-point table needs the width (in a column its point column
    # wrapped and its table scrolled), so it comes last, across the pane
    clocked_ps = isinstance(ps.get("points"), list)
    detail_page(site, here, head, overview, {
        "source": proof_line_html(s) + sources + card_row([record, proof_card]),
        "writeup": writeup_card(site, here, rec),
        "schematics": netlist,
        "charts": chart_pane(plot),
        "reproduce": reproduce + abc_script_card(site, s) + card_row([checker] + ([] if clocked_ps else [postsynth]))
                     + (postsynth if clocked_ps else ""),
    }, title=f"{title} · {who} on {where} · record {h[:12]}",
        description=f"svGolf {task_word(t)}: record {h[:12]} by {rec['player']}")


# -- an exploration entry's page: the record page's generator (decided 2026-12-01) -----------------------------------
# The owner, of an exploration entry's page beside a ranked record's: "I don't understand why the pages look so
# different compared to the "real" tasks". An entry's page is a record page, drawn by the record page's own functions
# with the exploration flag (`detail_page(..., course=EXPLORE_COURSE)`): the head (`detail_head`), the overview's three
# cards (`mcard`, `big_html`, `beats_html`, `vs_par_html`, `among_row`, `facts_group` and the fold), the tabs
# (`detail_layout`), the sources (`sources_card`), the writeup card, the netlist card and its tabs, the comparison with
# par and the neighbours, the area-time plot (svgplot.area_time_chart, `legend_html`) and the reproduce card. Its
# numbers are the board's (leaderboard/explore/<task>.json), read by key: the area (`area_e5um2`, 1e-5 µm²), the time
# per job (`cycles` x `period_ps`) and their product, the composed score; a number the board adds later goes in the fold
# (`entry_more_facts`). What differs from a record's page, and why: explorepage.ENTRY_DIFFERENCES.

EXPLORE_COURSE = explorepage.COURSE                  # the one course an exploration page's numbers are on
ENTRY_TABS = (("source", "Source"), ("writeup", "Writeup"), ("schematics", "Schematics"), ("charts", "Charts"),
              ("reproduce", "Reproduce and verify"))
ENTRY_UNIT = "mm²·ms"                                 # the composed score's unit, per job (explorepage.SCORE_UNIT)


class EntryTask:
    """What the record page's head reads of its task (`detail_head`: the name, the listing, the page, the scoring
    point), for an exploration task (explorepage.ExploreTask)."""

    def __init__(self, xt):
        self.name, self.listing, self.page = xt.name, "explore", xt.page
        self.task = xt.task
        self.point = dict(xt.task.get("scoring", {}).get("params", {}))


def entry_point(e):
    """An exploration entry as standing.py takes a design: exact integers, its area in 1e-5 µm² and its time per job in
    ps (cycles x period), so that its score (area x time) is the board's (exploreboard.score_value). Par is a reference
    (never in the field, never ranked); every other entry is a record, a player's with its player."""
    sc = e["score"]
    if "votes" in sc:
        return {"id": e["name"], "kind": "reference" if e.get("par") else "record", "player": e.get("player"),
                "area": sc["votes"], "time": 1}
    return {"id": e["name"], "kind": "reference" if e.get("par") else "record", "player": e.get("player"),
            "area": sc["area_e5um2"], "time": sc["cycles"] * sc["period_ps"]}


def entry_mm2(area_e5):
    return f"{area_e5 / 1e11:.3f}"


def entry_ms(time_ps):
    return f"{time_ps / 1e9:.2f}"


def entry_mm2ms(score):
    return f"{score / 1e20:.2f}"


def entry_standing(xt, e):
    """(standing.standing of the entry, its point, par's point or None, every entry's point): the field is the board's
    entries of the other players (each player once, at their best), as a record's is the ranked records of the other
    players; the board position is among the board's entries but par (the exploration board's order); "on this page"
    is among every entry of the board, par included (the area-time plot's)."""
    pts = [entry_point(x) for x in xt.board["entries"]]
    me = next(p for p in pts if p["id"] == e["name"])
    par = next((p for p in pts if p["kind"] == "reference"), None)
    # an entry marked not ranked (exploreboard `unrank`) is in nobody's field and has no board position of its own
    ranked = {x["name"] for x in xt.board["entries"] if lbx.is_ranked(x)}
    field = [p for p in pts if p["kind"] == "record" and p["player"] is not None and p["id"] in ranked]
    st = standing.standing(me, field, par, pts)
    st["position"] = standing.board_position(me, [p for p in pts if p["kind"] == "record"
                                                  and (p["id"] in ranked or p["id"] == me["id"])])
    return st, me, par, pts


def entry_more_facts(sc, used):
    """The board's numbers of an entry that no card and no row of the fold names (`used`), each under its key in words:
    a number the board gains later is shown without a change to the page."""
    out = []
    for k in sorted(sc):
        v = sc[k]
        if k in used or isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        out.append((k.replace("_", " "), esc(thin(v) if isinstance(v, int) else f"{v:g}") + tag("extra")))
    return out


def entry_dashboard_html(s, xt, e, st, par_e):
    """The overview of an entry's page: the record page's three cards (`dashboard_html`), Area, Performance (time) and
    Score, each its big number, its exact line, the beats/matches line over the field (`beats_html`), "vs par"
    (`vs_par_html`, par's entry linked) and "on this page" (`among_row`); then the record page's fold: each card's
    secondary numbers (`facts_group`), how the numbers are measured and compared."""
    sc = e["score"]
    if "votes" in sc:
        par_value = par_e["score"]["votes"] if par_e else None
        value = sc["votes"]
        best = min(x["score"]["votes"] for x in xt.board["entries"] if lbx.is_ranked(x))
        under = (1 - best / par_value) if par_value else 0
        score_card = mcard("score", "Score", big_html(value, "votes"),
                           esc(f"depth {sc.get('depth', 0)}; lower is better"), [], [])
        depth_card = mcard("time", "Tie-break · depth", big_html(sc.get("depth", 0), "levels"),
                           "longest gate path", [], [])
        proof = page.details(DASH_MORE, facts_group("Score", [("score", esc(f"{value} votes")),
                                                                  ("tie-break", esc(f"depth {sc.get('depth', 0)}"))]),
                             cls="reveal dash-more")
        return (f'<section id="dashboard" aria-label="the declared numbers"><div class="pdk"><div class="dash">'
                f'{score_card}{depth_card}{mcard("under", "Under par", big_html(round(under * 100), "%"),
                                                  "lower score than par", [], [])}</div><div class="dash-note">{proof}</div></div></section>')
    if not explorepage.custom_score(xt):
        return '<section id="dashboard" aria-label="the routed course status"><div class="pdk"><div class="dash-note">ASAP7: not placed and routed yet</div></div></section>'
    area, time = sc["area_e5um2"], sc["cycles"] * sc["period_ps"]
    exact = grouped(lb.fmt_um2_e5(area))
    sram = sc.get("sram_area_um2")
    share = f", {sram / sc['area_um2'] * 100:.1f}% of it on-chip memory" if sram and sc.get("area_um2") else ""
    par_pt = entry_point(par_e) if par_e is not None else None

    def vs(axis, fmt):
        if e.get("par"):
            return ("vs par", "this entry <strong>is par</strong>")
        if par_pt is None:
            return ("vs par", '<span class="muted">no par on the board</span>')
        name = page.link(rel_link(s.here, explorepage.entry_page_path(xt, par_e)), esc(par_e["name"]))
        return vs_par_html(st["vs_par"][axis], axis, name, fmt(standing.value(par_pt, axis)))
    area_card = mcard(
        "area", "Area", big_html(entry_mm2(area), "mm²"), f"{esc(exact)} µm² exactly{esc(share)}",
        beats_html(st["axes"]["area"]),
        [vs("area", lambda v: f"{entry_mm2(v)} mm²"), among_row(st, "area", "entries")])
    time_card = mcard(
        "time", '<span class="lab-more">Performance · </span>time', big_html(entry_ms(time), "ms"),
        esc(f"{counted(sc['cycles'], 'cycle')} × {thin(sc['period_ps'])} ps per job"),
        beats_html(st["axes"]["time"]),
        [vs("time", lambda v: f"{entry_ms(v)} ms"), among_row(st, "time", "entries")])
    score_card = mcard(
        "score", 'Score<span class="lab-more"> · area × time</span>', big_html(entry_mm2ms(area * time), ENTRY_UNIT),
        esc(f"{explorepage.factors(e)} per job"), beats_html(st["axes"]["score"]),
        [vs("score", lambda v: f"{entry_mm2ms(v)} {ENTRY_UNIT}"), among_row(st, "score", "entries")], cls="score-card")
    area_facts = [(k, esc(thin(sc[key]))) for k, key in (("cells", "cells"), ("flops", "flops")) if key in sc]
    if sram:
        area_facts.append(("on-chip memory", esc(grouped(lb.fmt_um2_e5(round(sram * 100000)))) + " µm²"
                           + (esc(f", {thin(sc['sram_bits'])} bits") if "sram_bits" in sc else "")))
        area_facts.append(("cells only", esc(grouped(lb.fmt_um2_e5(area - round(sram * 100000)))) + " µm²"))
    slowest = f" ({code(sc['slowest_module'])})" if sc.get("slowest_module") else ""
    if sc.get("period_source") == "declared" and sc.get("module_period_ps") not in (None, sc["period_ps"]):
        # the effective period (decided 2026-11-30): a declared clock slower than the design's own
        period = (f"{esc(thin(sc['period_ps']))} ps, declared; the composed period is "
                  f"{esc(thin(sc['module_period_ps']))} ps, the slowest module's{slowest}")
    else:
        period = f"{esc(thin(sc['period_ps']))} ps, the slowest module's{slowest}"
    time_facts = [("cycles per job", esc(f"{thin(sc['cycles'])}, measured on the scored job")), ("period", period)]
    mem = sc.get("memory")
    if mem:                                       # the external memory timed in picoseconds (decided 2026-11-30)
        lat = (sc.get("params") or {}).get("LAT")
        time_facts.append(("memory", esc(f"{thin(mem['tlat_ps'])} ps to a burst's first beat, {thin(mem['tbeat_ps'])} "
                                         "ps a beat") + (esc(f"; LAT = {lat} at this period") if lat else "")))
    else:
        time_facts.append(("memory", "in cycles, under the earlier memory rule"))
    traffic, small = explorepage.shown(e)          # beside the score, not scored (decided 2026-12-02)
    if traffic:
        time_facts.append(("weights read", esc(f"{traffic.replace(' of weights read', '')}, by the scored job (not "
                                               "scored: the port is free)")))
    if small:
        sj = sc["small_job"]
        time_facts.append(("small job", esc(f"{small} (N = {1 << sj['job']['lgn']:,}; "
                                            f"{thin(sj['cycles'])} cycles by the formula, not scored)")))
    used = {"area_e5um2", "area_um2", "cells", "flops", "sram_area_um2", "sram_bits", "cycles", "cycles_measured",
            "period_ps", "time_ps", "module_period_ps", "declared_period_ps", "weight_beats"}
    score_facts = [("score", esc(f"{exact} µm² × {thin(sc['cycles'])} cycles × {thin(sc['period_ps'])} ps"))]
    if sc.get("version"):
        score_facts.append(("composed by", code(sc["version"])))
    scored_weights = "salted random weights" if xt.name == "gemm2" else "identity weights"
    facts = ('<div class="dash-facts">' + facts_group("Area", area_facts)
             + facts_group("Time", time_facts, '<p class="fine">the cycles the scored job takes, measured with '
                                               f"{scored_weights}, times the effective period: the longest of the "
                                               "modules' own register-to-register periods, or a declared slower "
                                               "clock</p>")
             + facts_group("Score", score_facts + entry_more_facts(sc, used)) + "</div>")
    field = st["field_players"] > 0
    n_p, n_r = st["field_players"], st["field_records"]
    empty = (f'<p class="fine">No other player has a ranked entry on {code(xt.name)} yet: the beats and matches lines '
             "come with the first one.</p>" if not field else "")
    entries = xt.board["entries"]
    among = (f"“On this page” and “Pareto” compare with the {len(entries)} entries of the area-time plot (par and "
             f"{len(entries) - 1} other{'' if len(entries) == 2 else 's'}): not a ranking." if len(entries) > 1 else
             "This entry is the only one on the board, so there is no “on this page” or “Pareto” row.")
    counts = "each player counts once, at their best, and ties are exact at the board's unit; " if field else ""
    field_note = (f"The field is the entries of {code(xt.name)}'s other players on its exploration board ({n_p} "
                  f"player{'' if n_p == 1 else 's'}, {n_r} entr{'y' if n_r == 1 else 'ies'}), never par or one of the "
                  f"maintainers' entries; {counts}advisory, recomputed at every build, never stored in the board.")
    board_words = ("On the board, another player is beaten when this entry dominates every entry of theirs, level when "
                   "none of theirs is better and one is identical (the rest dominated), ahead when an entry of theirs "
                   "dominates this one, and a trade off otherwise (one of theirs better on one axis, worse on the "
                   "other)." if st["board"]["n"] else "")
    measured = ("" if not explorepage.custom_score(xt) else
                "Area: the composed exploration estimate is retained internally; the sum of its instances times its own "
                "cells, plus the memory blocks at their table areas. Time: the cycles the declared formula gives for the "
                "scored job, equal to the measured count, times the effective period: the longest of the modules' own "
                "register-to-register periods, or the declaration's slower clock, with the external memory timed at it. "
                "Left out: wires, the clock tree and the paths across module boundaries (" +
                page.link(rel_link(s.here, xt.page + "#scoring"), "Scoring") + ").")
    ranked = ("Nothing here is ranked: every entry is unproved and its score composed (the board orders by the "
              "score, a number tagged extra is shown, never ordered by).")
    more = page.details(DASH_MORE, facts + "".join(f'<p class="fine">{x}</p>' for x in (
        board_field_words(st), measured, ranked, field_note, board_words, among) if x), cls="reveal dash-more")
    # in the record page's view wrapper (`dual`'s `.pdk`, here without a course: the one view), which its phone layout
    # keys on (style.css: the three numbers in one row)
    return (f'<section id="dashboard" aria-label="the composed numbers"><div class="pdk"><div class="dash">{area_card}'
            f'{time_card}{score_card}</div><div class="dash-note">{empty}{more}</div></div></section>')


def entry_figure(site, xt, e, w):
    """(the figure, its text alternative, its caption as HTML) of the machine drawn from the entry's design (site/figs):
    the one its writeup shows, with the writeup's words; else one the task's content names for its entries' pages
    (content/tasks/<t>.json `entry_figures`, 2026-12-03: a maintainers' entry has no writeup), with its words; else
    the one the task page shows (`figures`), with the task page's; else None."""
    found = [f for f in figs.REGISTRY.values() if f.task == xt.name and e["sv_sha256"] in f.designs]
    if not found:
        return None
    if w is not None:
        tree = writeup.safehtml.parse(writeup.split(read_text(w[2]))[1])
        stack = [tree]
        while stack:
            el = stack.pop()
            for c in el.elements():
                stack.append(c)
                if c.tag == "figure" and c.attrs.get("data-figure") in {f.name for f in found}:
                    cap = next(k for k in c.elements() if k.tag == "figcaption")
                    return (figs.get(c.attrs["data-figure"]), c.attrs["data-alt"],
                            esc(" ".join(writeup.safehtml.text_of(cap).split())))
    path = f"{CONTENT}/tasks/{xt.name}.json"
    info = site.content(f"tasks/{xt.name}.json") or {}
    for f in info.get("entry_figures", []) + info.get("figures", []):
        if f.get("name") in {x.name for x in found}:
            return figs.get(f["name"]), f["alt"], md_inline(f["caption"], site.resolver(path, xt.page))
    return None


def entry_schematics_html(site, xt, e, s, w):
    """The Schematics tab: the record page's netlist card, with the tabs the entry has data for: "Schematic", the
    machine drawn from its design (`entry_figure`, `figure_html`), and "Cells", the per-module table of its check's
    hierarchy columns when the board keeps them (`checked.modules`: module, instances, own cells, own area, own
    period). "" when it has neither (the tab is left out)."""
    panes = []
    point = scale_label(f"at {point_text(EntryTask(xt).point)} · scored")
    if "votes" in e.get("score", {}):
        return ""
    fig = entry_figure(site, xt, e, w)
    if fig is not None:
        f, alt, caption = fig
        panes.append(("schematic", "Schematic", (scale_label(f"drawn at {f.drawn_at}") if f.drawn_at != f.scored_at
                                                 else "")
                      + figure_html(f, alt, caption, "schematic-figure", 1, posixpath.basename(e["sv"]), s.here)))
    mods = (e.get("checked") or {}).get("modules")
    if mods:
        slow = e["score"].get("slowest_module")
        rows = [page.Row([code(m["module"]) + (" " + tag("slowest") if m["module"] == slow else ""),
                          esc(thin(m["instances"])), esc(thin(m["cells"])),
                          esc(grouped(lb.fmt_um2_e5(m["area_e5um2"]))), esc(thin(m["period_ps"]))])
                for m in mods]
        panes.append(("cells", "Cells", point + page.table(
            heads("module", "instances", "own cells", "own area (µm²)", "own period (ps)"), rows,
            numeric=(1, 2, 3, 4), caption_html="Each module synthesized once with its child instances cut at their "
                                               "pins (score/hier.py): the area is the sum of instances × own area, "
                                               "plus the memory blocks; the period is the longest own period.")))
    if not panes:
        return ""
    return page.card(page.tabs(panes, label_text="the netlist: " + ", ".join(p[1].lower() for p in panes)),
                     tag="section", id_="netlist", title_html="The netlist")


def entry_charts_html(s, xt, e, st, me, par, pts):
    """The Charts tab: the record page's two cards, "Against par and the neighbours on the board" (`compare_html`'s
    table, over the exploration board: the entries just better and just worse by score, par) with the board rows
    (`board_rows`' words: its layer and rank, its place on the plot's front), then "Area against time"
    (`area_time_html`: svgplot.area_time_chart of every entry of the board, this one ringed, par's score curve, the
    Pareto front of the entries, fitted to the cluster with an all-entries view when that hides one; the numbers in a
    table under it). Drawn from the board's numbers alone."""
    here, entries = s.here, {x["name"]: x for x in xt.board["entries"]}
    if "votes" in e.get("score", {}):
        rows = []
        for p in sorted(pts, key=lambda x: (standing.score(x), x["id"])):
            ent = entries[p["id"]]
            rows.append(page.Row([code(p["id"]), esc(ent["title"]), esc(ent["score"]["votes"]),
                                  esc(ent["score"].get("depth", 0))],
                                 cls="is-subject" if p["id"] == e["name"] else None))
        return page.card(page.table(["entry", "design", "votes", "depth"], rows, numeric=(2, 3), stack=True),
                         tag="section", id_="compare", title_html="Scores on the board")
    sid = e["name"]
    unit = ENTRY_UNIT
    # the ranks and the neighbours are the RANKED entries' (an entry marked not ranked, exploreboard `unrank`, has none)
    is_ranked = {x["name"]: lbx.is_ranked(x) for x in xt.board["entries"]}
    ranked = sorted((p for p in pts if p["kind"] == "record" and is_ranked[p["id"]]),
                    key=lambda p: (standing.score(p), p["id"]))
    ranks, prev, rank = {}, None, 0
    for k, p in enumerate(ranked, 1):
        if standing.score(p) != prev:
            rank, prev = k, standing.score(p)
        ranks[p["id"]] = rank

    def link(x, text_html):
        return text_html if x["id"] == sid else page.link(rel_link(here, explorepage.entry_page_path(
            xt, entries[x["id"]])), text_html)
    mine = standing.score(me)
    better = [p for p in ranked if standing.score(p) < mine and p["id"] != sid]
    worse = [p for p in ranked if standing.score(p) > mine]
    tied = [p for p in ranked if standing.score(p) == mine and p["id"] != sid]
    shown = [me] + better[-1:] + tied + worse[:1] + ([par] if par is not None and par["id"] != sid else [])
    shown.sort(key=lambda x: (standing.score(x), x["id"] != sid, x["id"]))
    rows = []
    for x in shown:
        role = ("par" if x["kind"] == "reference" else f"rank {ranks[x['id']]}" if x["id"] in ranks else
                "not ranked")
        ent = entries[x["id"]]
        name = esc(ent["player"]) if "player" in ent else code(x["id"])
        title = f'<span class="board-title">{esc(ent["title"])}</span>'
        if x["id"] == sid:
            cell = f'{name} <span class="muted">· this entry, {esc(role)}</span>{title}'
            vs = '<span class="muted">–</span>'
        else:
            cell = link(x, name) + f' <span class="muted">· {esc(role)}</span>' + title
            other = standing.score(x)
            good, bad = AXIS_WORDS["score"]
            vs = good_if(mine < other, f'<strong>{esc(signed_pct((mine - other) / other))}</strong> '
                                       f'{"equal" if mine == other else good if mine < other else bad}')
        rows.append(page.Row([cell, esc(entry_mm2(x["area"])), esc(entry_ms(x["time"])),
                              esc(entry_mm2ms(standing.score(x))), vs], cls="is-subject" if x["id"] == sid else None))
    pos = st["position"]
    n = lbx.unranked_count(e)
    where = ("<strong>par</strong>, the bar to beat: never ranked" if e.get("par") else
             f"<strong>not ranked</strong>{f' ({esc(n)})' if n else ''}: it fails {esc(e['unranked']['rule'])}"
             if not lbx.is_ranked(e) else
             f"layer {pos['layer']}, rank {pos['rank']} of {pos['of']} by score on the exploration board")
    others = [p for p in pts if p["id"] != sid and standing.dominates(p, me)]
    front = (page.link("#area-time", "on the front") if not others else
             f'dominated {page.link("#area-time", "on this page")} by '
             + and_list([link(o, code(o["id"])) for o in sorted(others, key=lambda o: o["id"])]))
    lead = (f'<p class="small">This entry, par and its neighbours by score on the exploration board of '
            f"{code(xt.name)}: the ranked entries just better and just worse. The last column is this entry's score "
            "against each, as the cards' “vs par”.</p>")
    compare = page.card(page.dl([("board", where), ("Pareto", front)]) + lead + page.table(
        ["entry", "area (mm²)", "time per job (ms)", f"score ({unit})", "this entry vs it"], rows,
        numeric=(1, 2, 3, 4), stack=True, cls="compare"), tag="section", id_="compare",
        title_html="Against par and the neighbours on the board")
    # the area-time plot: every entry, area in mm² against the time per job in ms
    plot_pts = []
    for p in pts:
        ent = entries[p["id"]]
        kind = "par" if p["kind"] == "reference" else (f"entry by {ent['player']}" if "player" in ent else "entry")
        tip = (["this entry"] if p["id"] == sid else []) + [
            f"{ent['title']} · {p['id']}", kind, f"Score: {entry_mm2ms(standing.score(p))} {unit} per job",
            f"Area: {entry_mm2(p['area'])} mm²", f"Time per job: {p['time'] / 1e9:.3f} ms", "unproved · composed"]
        plot_pts.append({"id": p["id"], "kind": p["kind"], "x": p["area"] / 1e11, "y": p["time"] / 1e9,
                         "banned": False, "tip": tip,
                         "href": None if p["id"] == sid else rel_link(here, explorepage.entry_page_path(xt, ent)),
                         "label": p["id"], "attrs": {"id": p["id"]}})
    front_ids = pareto_ids(plot_pts)
    keep = [p for p in plot_pts if p["id"] in front_ids or p["id"] == sid or (par and p["id"] == par["id"])]
    xs, ys = [p["x"] for p in plot_pts], [p["y"] for p in plot_pts]
    fit = standing.fit_axis(xs, [p["x"] for p in keep]) + standing.fit_axis(ys, [p["y"] for p in keep])
    every = standing.fit_axis(xs, xs) + standing.fit_axis(ys, ys)
    par_curve = ({"id": par["id"], "score": par["area"] / 1e11 * par["time"] / 1e9,
                  "label": f"par's score: area × time = {entry_mm2ms(standing.score(par))} {unit}"} if par else None)
    views = [("fit", fit)] + ([("all", every)] if every != fit else [])
    key = point_key(EntryTask(xt).point)

    def chart(view, compact):
        return svgplot.area_time_chart(plot_pts, subject=sid, view=view, x_label="ASAP7 area, composed (mm²)",
                                       y_label="time per job (ms)", front=front_ids, par=par_curve, compact=compact,
                                       title=f"{xt.name}: this entry's composed area against its time per job, among "
                                             "the board's entries")
    variants = "".join(f'<div class="chart-variant" data-at="{esc(key)}" data-view="{v}" '
                       f'data-size="{"compact" if c else "wide"}"{"" if v == "fit" else " hidden"}>'
                       f"{chart(view, c)}</div>" for v, view in views for c in (False, True))
    _edges, beyond = standing.beyond([(p["x"], p["y"]) for p in plot_pts], fit)
    tools = ('<div class="chart-tools at-tools" data-at-tools hidden>'
             + page.seg(["Fit to cluster", "All designs"], 0, label_text="the plot's view") + "</div>"
             if len(views) > 1 else "")
    legend = legend_html({p["kind"] for p in plot_pts}, front="the Pareto front of the entries",
                         words={"record": "entry (unproved)", "reference": "par, the plain design (unproved)"})
    icon = '<svg class="legend-icon" viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">'
    extra = (f'<ul class="legend"><li>{icon}<circle class="halo" cx="10" cy="10" r="8"/></svg>this entry</li>'
             + (f'<li data-at-par>{icon}<path class="iso" d="M3 3Q6 15 18 17"/></svg><span>par\'s score: area × time = '
                f'<span data-at-par-score>{esc(entry_mm2ms(standing.score(par)))}</span> {esc(unit)}</span></li>'
                if par else "")
             + "</ul>")
    table_rows = []
    for p in sorted(pts, key=lambda p: (standing.score(p), p["id"])):
        ent = entries[p["id"]]
        name = code(p["id"])
        table_rows.append(page.Row([(name if p["id"] == sid else page.link(rel_link(here, explorepage.entry_page_path(
            xt, ent)), name)) + " " + esc("· this entry" if p["id"] == sid else ""),
            esc("par" if p["kind"] == "reference" else f"entry by {ent['player']}" if "player" in ent else
                "the maintainers' entry"),
            esc(entry_mm2(p["area"])), esc(entry_ms(p["time"])), esc(entry_mm2ms(standing.score(p)))],
            cls="is-subject" if p["id"] == sid else None))
    table = page.table(["entry", "kind", "area (mm²)", "time per job (ms)", f"score ({unit})"], table_rows,
                       numeric=(2, 3, 4))
    plot = page.card(
        f'<div class="chart-slot" data-hook="area-time">{tools}'
        f'<figure class="chart-figure"><div class="chart-box" data-area-time>{variants}</div>{legend}{extra}'
        "<figcaption>ASAP7 area, composed (x), against the time per job, cycles × period (y); lower left is better "
        "on both. An entry under par's score curve has a better score than par. Every entry is unproved."
        f"<span data-at-fitted>{fitted_words(beyond)}</span></figcaption></figure></div>"
        + page.details("the entries as numbers, by score", table),
        tag="section", id_="area-time", title_html="Area against time",
        actions_html=f'<span class="label">at {esc(point_text(EntryTask(xt).point))} · composed · '
                     '<span class="nocase">mm² × ms</span> · lower left is better</span>')
    return compare + plot


def entry_equivalence_words(eq):
    """The Check card's row on the equivalence of the scored netlist (score/hier.py `equivalence`, 2026-12-02): an
    entry made before the check has none."""
    if not eq:
        return '<span class="muted">made before the equivalence check (2026-12-02)</span>'
    both = (f"; Yosys's own SAT solver, independent of ABC, proved {eq['yosys_sat_proved']}"
            if eq.get("yosys_sat_proved") else "")
    return esc(f"every module's netlist ({eq['modules']}) checked equivalent to the module before the ABC script, "
               f"flip-flops and child instances cut: ABC's &cec proved {eq['abc_proved']}{both}")


def entry_reproduce_html(site, s, xt, e):
    """The Reproduce and verify tab: the record page's card, with the entry's own commands: its scored run (the task
    page's "Checking an entry", on the files the board names) and what a pass prints (the task README's words, then
    this entry's last line, as check.py writes it from these numbers), the board's check; then its check's facts
    ("The check"), where a record's checker card sits."""
    sc, ch = e["score"], e.get("checked") or {}
    if "votes" in sc:
        readme = f"svgolf/tasks/{xt.name}/README.md"
        run = wrap_command(f"python3.12 tasks/{xt.name}/checker.py {e['sv']}", width=72)
        return page.card("<h3>Check the entry</h3>" + page.code_block(run, "bash", name="shell", term=True)
                         + "<p>For every one of the 65,536 input pairs, the checker computes guaranteed probability upper bounds without sampling.</p>"
                         + page.code_block(f"score: {sc['votes']} votes; depth: {sc.get('depth', 0)}\n", None,
                                           name="checker output"),
                         tag="section", title_html="Reproduce and verify")
    if not explorepage.custom_score(xt):
        run = ("# the entry's check, on the design and declaration the board names\n"
               + wrap_command(f"python3.12 check.py tasks/{xt.name} {e['sv']} --unproved --declare {e['declare']} "
                              "--json result.json", width=72))
        return page.card(
            f"<h3>Check the entry</h3><p>From <code>svgolf/</code>, set up as the task page says:</p>"
            + page.code_block(run, "bash", name="shell", term=True)
            + "<p>ASAP7: not placed and routed yet.</p>",
            tag="section", title_html="Reproduce and verify")
    readme = f"svgolf/tasks/{xt.name}/README.md"
    text = read_text(readme)
    paras = text.split("\n\n")
    at = next((k for k, para in enumerate(paras) if para.startswith("**What a pass looks like.**")), None)
    passing = paras[at] if at is not None else ""
    first = sum(p.count("\n") + 2 for p in paras[:at]) + 1 if at is not None else 1
    run = ("# the entry's scored run, on the design and the declaration the board names\n"
           + wrap_command(f"python3.12 check.py tasks/{xt.name} {e['sv']} --unproved --declare {e['declare']} "
                          "--json result.json", width=72))
    # check.py `explore_headline`, from the board's numbers (its arithmetic, in its order)
    headline = "ASAP7: not placed and routed yet"
    setup = page.link(rel_link(s.here, xt.page + "#set-up-once"), "Set up (once)")
    card = page.card(
        f"<h3>Check the entry</h3><p>From <code>svgolf/</code>, set up as the task page's {setup} says:</p>"
        + page.code_block(run, "bash", name="shell", term=True)
        + (site.render_md(passing, source=readme, here=s.here, first_line=first).html if passing else "")
        + "<p>Its routed ASAP7 result is not available yet:</p>"
        + page.code_block(headline + "\n", None, name="stderr")
        + "<h3>Verify the board</h3><p>From <code>svgolf/</code>:</p>"
        + page.code_block(f"python3.12 leaderboard/exploreboard.py verify --task {xt.name}\n", "bash", name="shell",
                          term=True)
        + "<p>It checks that every entry's design and declaration are the files the entry was checked on (their "
          "sha256), that every cycle count is the measured one, and every writeup's form; it runs no check.</p>",
        tag="section", title_html="Reproduce and verify")
    flow = ch.get("flow") or {}
    pts = "; ".join(f"({point_words(p)})" for p in ch.get("points") or [])
    rows = [("simulated at", esc(pts) + " and the scored job"),
            ("gate netlist at", esc("; ".join(f"({point_words(p)})" for p in ch.get("netlist_points") or [])) or "–"),
            ("hierarchy rule", esc(ch.get("hier_rule") or "–")),
            ("scored netlist", entry_equivalence_words(ch.get("equivalence"))),
            ("Yosys", code(flow["yosys_version"]) if flow.get("yosys_version") else "–"),
            ("rating build", "yes" if flow.get("rating_build") else "no"),
            ("ASAP7 view", code(ch["ppa_version"]) if ch.get("ppa_version") else "–")]
    hashes = [(k, code(flow.get(key) or ch.get(key) or "")) for k, key in (
        ("canonicalization script", "canon_script_sha256"), ("scoring script", "script_sha256"),
        ("hierarchy script", "hier_script_sha256")) if flow.get(key) or ch.get(key)]
    check = page.card('<p class="small">The scored run that put this entry on the board, on the rating setup with the '
                      "pinned tools: a simulation, not a proof.</p>" + page.dl(rows)
                      + (page.details("the flow's hashes (sha256)", page.dl(hashes)) if hashes else ""),
                      tag="section", id_="checker", title_html="The check")
    return card + entry_abc_script_card(site, s, xt, e) + card_row([check])


def detail_page(site, here, head, overview, panes, *, title, description, tabs=DETAIL_TABS, course=None):
    """A detail page: its head, the overview every tab shares, the tabs (`detail_layout`). A record's page and an
    exploration entry's (`entry_page`: its own tab names, `course` the one course its numbers are on) both end here."""
    site.page(here, title, head + detail_layout(overview, panes, tabs), scripts=("charts.js",), scores=True,
              description=description, course=course)


def entry_page(site, xt, e):
    """explore/<t>/entries/<name>.html: an exploration entry as a record page (above, "an exploration entry's page"),
    every entry of the board, par and the maintainers' entries included: the head (the entry's title, the one the
    board and the charts show, as a record's page has the title its board shows; who made it, on which task, the date
    it entered; its board status, the honest labels, the entry's name where a record's hash sits, the scoring point),
    the three cards, then the tabs with what exists: Source (the banner that it is unproved, the design and its
    declaration, the entry's facts), Writeup (a player's entry, in the record page's writeup card),
    Schematics (when the machine is drawn or the board keeps the module table), Charts, Reproduce and verify."""
    here = explorepage.entry_page_path(xt, e)
    w = xt.writeups.get(e["name"])
    s = types.SimpleNamespace(t=EntryTask(xt), here=here)
    st, me, par, pts = entry_standing(xt, e)
    par_e = next((x for x in xt.board["entries"] if x.get("par")), None)
    title = e["title"]                    # what the board and the charts name the entry (a record's: its writeup's)
    who = e.get("player") or "the maintainers"
    when = xt.entered.get(e["name"], "")[:10]
    if e.get("par"):
        status = page.badge("par, the plain design", "par")
    elif not lbx.is_ranked(e):
        n = lbx.unranked_count(e)
        status = page.badge(explorepage.UNRANKED_MARK + (f": {n}" if n else ""), "draft")
    else:
        pos = st["position"]
        status = (page.badge("on the Pareto frontier", "frontier") if pos["layer"] == 1 else
                  page.badge(f"layer {pos['layer']}", "layer"))
    chips = [explorepage.status_badge(xt.task), page.badge(f"entry {e['name']}", "plain"),
             page.badge("bounds checked for every input", "plain") if "votes" in e.get("score", {}) else
             page.badge("ASAP7: not placed and routed yet", "plain")]
    stale = explorepage.stale(lbx, xt, e)                          # checked under an earlier rule: its record stands
    if stale:
        chips.append(page.badge(lbx.STALE_MARKS[stale], "draft"))
    # par's page says what par is, as a record page of par's design does (`record_page`'s lead)
    lead = (f"<p>The maintainers' plain design, {code(e['name'])}: par, the bar to beat. It is unproved like every "
            "entry, and it is not ranked among the entries ("
            + page.link(rel_link(here, xt.page + "#board"), "the exploration board") + ").</p>"
            if e.get("par") else None)
    head = detail_head(s, esc(title), status, lead, "entry", chips=chips,
                       sub_html=f"{esc(who)} on {esc(xt.name)}" + (f" · {esc(when)}" if when else ""))
    overview = entry_dashboard_html(s, xt, e, st, par_e)
    sv_name, decl_name = posixpath.basename(e["sv"]), posixpath.basename(e["declare"])
    sv_text, decl_text = read_text("svgolf/" + e["sv"]), read_text("svgolf/" + e["declare"])
    base = f"explore/{xt.name}/entries/{e['name']}"
    ch = e.get("checked") or {}
    if "votes" in e.get("score", {}):
        points = "all 65,536 input pairs"
    else:
        points = ", ".join(f"({point_words(p, s.t)})" for p in ch.get("points") or [])
    netlist = ", ".join(f"({point_words(p, s.t)})" for p in ch.get("netlist_points") or [])
    if "votes" in e.get("score", {}):
        check_line = (f"checked by guaranteed probability upper bounds for {esc(points)}, without sampling; "
                      "the checker program itself has no Lean proof: " + page.link(
                          rel_link(here, xt.page + "#what-the-check-does-not-show"),
                          "what the check does not show"))
    else:
        check_line = (f"checked by simulation at {esc(points)}" + (f", the gate netlist at {esc(netlist)}"
                                                                    if netlist else "")
                      + "; a wrong design can pass it: " + page.link(
                          rel_link(here, xt.page + "#what-the-check-does-not-show"),
                          "what the check does not show"))
    banner = (f'<p class="proof-line">{page.badge("unproved", "draft")} '
              + " · ".join([f'{page.link(rel_link(here, xt.page + "#task"), "the task")} has no statement yet: '
                            "nothing is proved",
                            check_line])
              + "</p>")
    sources = sources_card(s, sv_text, "", sv_name, "", "svgolf/" + e["sv"], "", 0, [(base + ".sv", "download")],
                           folded=(f"{code(decl_name)} (the declaration: the cycle formula and the layout)",
                                   page.code_block(decl_text, None, src="svgolf/" + e["declare"], name=decl_name)),
                           licence=False)
    rows = [("task", page.link(rel_link(here, xt.page), code(xt.name)) + " (an exploration task)"),
            ("player", esc(e["player"]) if "player" in e else "none: an entry of the maintainers"),
            ("assisted by", esc("; ".join(e.get("assisted_by") or [])) or '<span class="muted">none</span>'),
            ("entered", esc(xt.entered.get(e["name"], "")) or '<span class="muted">not dated</span>'),
            ("note", esc(e.get("note") or "") or '<span class="muted">none</span>'),
            *([("ranked", f"no: it fails {esc(e['unranked']['rule'])} ({esc(e['unranked']['why'])}"
                          + (f"; {esc(lbx.unranked_count(e))}" if lbx.unranked_count(e) else "")
                          + f", since {esc(e['unranked']['since'])}); its record stands, listed and marked, until the "
                          "entry is made again")] if not lbx.is_ranked(e) else []),
            *([("checked", esc(lbx.STALE_WORDS[stale].replace("checked ", "", 1)) + "; its record stands until "
                "the entry is checked again under the current rule")] if stale else []),
            ("scoring point", esc(point_text(s.t.point))),
            ("downloads", " ".join(page.link(rel_link(here, base + ext), code(e["name"] + ext))
                                   for ext in (".sv", ".json")))]
    entry_card = page.card(page.dl(rows) + page.details("hashes", page.dl([
        ("design", f"{code(sv_name)} sha256 {code(e['sv_sha256'])}"),
        ("declaration", f"{code(decl_name)} sha256 {code(e['declare_sha256'])}")])),
        tag="section", id_="entry", title_html="The entry")
    panes = {"source": banner + sources + card_row([entry_card])}
    if w is not None:
        how = page.link(rel_link(here, f"rules.html#{WRITEUPS_ANCHOR}"), "How to write one")
        panes["writeup"] = page.card(f'<div class="writeup-body">{w[1]}</div>', tag="section",
                                     title_html="The writeup", cls="writeup",
                                     foot_html=f'<p class="fine">From {code(shown_path(w[2]))}, kept beside the board '
                                               f"(it is not part of the entry's row). {how}.</p>")
    schematics = entry_schematics_html(site, xt, e, s, w)
    if schematics:
        panes["schematics"] = schematics
    panes["charts"] = (entry_charts_html(s, xt, e, st, me, par, pts)
                        if explorepage.custom_score(xt)
                        else '<p class="course-placeholder">ASAP7: not placed and routed yet</p>')
    panes["reproduce"] = entry_reproduce_html(site, s, xt, e)
    detail_page(site, here, head, overview, panes, tabs=ENTRY_TABS,
                course=("task-declared score" if "votes" in e.get("score", {}) else EXPLORE_COURSE),
                title=f"{title} · {who} on {xt.name} · entry {e['name']}",
                description=f"svGolf exploration task {xt.name}: the entry {e['name']}"
                            + (f" by {e['player']}" if "player" in e else " of the maintainers")
                            + f": {e['title']}. Unproved; composed score.")


def postsynth_clocked_html(t, ps):
    """The post-synthesis card of a CLOCKED record (leaderboard/README.md, `postsynth`: `points`, each with its
    `seeds`): what ran, at which points, from which power-ups, how long, and the mismatches; every seed's draw in a
    table below. The words for the check are the reactive kind's (check/postsynth.py, THE REACTIVE CHECK) on a
    react-family task, a neutral sentence on the other clocked kinds."""
    points = ps["points"]
    seeds = [sd for pt in points for sd in pt.get("seeds") or []]
    per_point = sorted({len(pt.get("seeds") or []) for pt in points})
    n_seeds = per_point[0] if len(per_point) == 1 else None
    unit = ("segments" if any("segments" in sd for sd in seeds) else
            "transactions" if any("transactions" in sd for sd in seeds) else None)
    per_seed = sorted({sd[unit] for sd in seeds}) if unit else []
    stim = (f"{thin(per_seed[0])} {unit}" if len(per_seed) == 1 else f"{unit}") if unit else "its cycles"
    mism = ps.get("mismatches")
    agreed = ("no mismatch" if mism == 0
              else f"{mism} mismatches (a record the checker accepted should have none)")
    seeds_words = f"{n_seeds} seeds per point" if n_seeds else "its seeds"
    runs = f"{n_seeds} times, once per seed" if n_seeds else "once per seed"
    if t.kind == "react-family":
        rst = ((t.task.get("reset") or {}).get("port") if isinstance(t.task.get("reset"), dict) else None) or "rst"
        # the verdict first (2026-11-11); the two runs from one state is the seeds' business, in their fold below
        what = (f"<p>The check found {esc(agreed)}. At each point below it ran the scored netlist and ls-sv's reading "
                f"of the design {esc(runs)}, each run from a power-up state and through a seeded stimulus of "
                f"{esc(stim)}: a reset entry, then entries with {code(rst)} = 0, the last segment a long run without a "
                "reset. On every cycle of every run the netlist's outputs met the task's guarantee, and the outputs "
                "sampled just before each rising edge equalled the snapshot before (the Moore sample). The stimulus is "
                "a sample of the input traces: a guard against the two tools disagreeing, not a proof.</p>")
        same_state = (" Where the two runs start from the same state (seed 0, the all-zeros power-up, unless the pinned "
                      "flow turned a register into a constant 1) the netlist's outputs equalled ls-sv's bit for bit; "
                      "from two different power-ups a correct design may answer differently, and ls-sv's outputs met "
                      "the guarantee too.")
    else:
        # a latency kind checks each point against its own latency, the solution's `lat` there (F8; the record's
        # `latency` per point, from check.py's `latency_at`)
        timed = (" Each point ran against its own latency, the solution's " + code("lat") + " at that point (the "
                 "table's latency column): every transaction had to finish within it."
                 if any(pt.get("latency") is not None for pt in points) else "")
        what = (f"<p>The check found {esc(agreed)}. At each point below it ran the scored netlist and ls-sv's reading "
                f"of the design {esc(runs)}, each run from a power-up state and through a seeded stimulus of "
                f"{esc(stim)}.{timed} The stimulus is a sample of the inputs: a guard against the two tools disagreeing, "
                "not a proof.</p>")
        same_state = ""
    scored = {k: v for k, v in (t.point or {}).items()}
    pt_names = [esc(point_text(pt.get("params") or {})) + (" (the scoring point)" if pt.get("params") == scored else "")
                for pt in points]
    salted = any(sd.get("salted") for sd in seeds)
    starts = sorted({sd.get("lssv_start", "") for sd in seeds if sd.get("seed") == 0})
    rows = [("mode", esc(lb.record_mode(ps))),
            ("points", ", ".join(pt_names)),
            ("seeds", esc(seeds_words) + (": seed 0 from the all-zeros power-up, every other one from a random "
                                          "power-up drawn from its seed (below)" if starts == ["zeros"] else "")),
            ("stimulus", esc(f"{stim} per seed")),
            ("clock cycles", esc(f"{thin(sum(sd.get('cycles', 0) for sd in seeds))} in all")),
            ("mismatches", esc(mism)),
            ("salted", "yes (a secret salt: the stimulus was not predictable)" if salted else
             "no (the default empty salt: anyone can run this exact stimulus again)"),
            ("scored netlist", f"sha256 {code(ps.get('netlist_sha256', ''))}")]
    # the latency each point was checked at (cycles): a latency kind's record only (the reactive kind has none)
    lat_col = any(pt.get("latency") is not None for pt in points)
    headers = (["point"] + (["latency (cycles)"] if lat_col else []) + ["seeds", "clock cycles"]
               + ([unit] if unit else []) + ["mismatches", "netlist sha256"])
    trows = [[esc(point_text(pt.get("params") or {}))]
             + ([esc(pt["latency"]) if pt.get("latency") is not None else '<span class="muted">–</span>']
                if lat_col else [])
             + [esc(len(pt.get("seeds") or [])), esc(thin(sum(sd.get("cycles", 0) for sd in pt.get("seeds") or [])))]
             + ([esc(thin(sum(sd.get(unit, 0) for sd in pt.get("seeds") or [])))] if unit else [])
             + [esc(pt.get("mismatches")), code((pt.get("netlist_sha256") or "")[:12])] for pt in points]
    srows = [[esc(point_text(pt.get("params") or {})), esc(sd.get("seed")),
              code(sd.get("lssv_start", "")) if sd.get("lssv_start") else '<span class="muted">–</span>',
              code(sd.get("netlist_randseed", "")) if "netlist_randseed" in sd else '<span class="muted">–</span>',
              esc(thin(sd.get("cycles", 0)))] + ([esc(thin(sd.get(unit, 0)))] if unit else [])
             + [code((sd.get("seed_sha256") or "")[:12])]
             for pt in points for sd in pt.get("seeds") or []]
    seed_table = page.table(["point", "seed", "ls-sv power-up", "netlist randSeed", "clock cycles"]
                            + ([unit] if unit else []) + ["draw"], srows, numeric=(1, 4, 5) if unit else (1, 4))
    # the run's facts folded under what they are (2026-11-11); the table of the points stays shown
    return (what + page.details("the run: mode, seeds, stimulus, salt, the scored netlist's sha256", page.dl(rows))
            + page.table(headers, trows, numeric=tuple(range(1, len(headers) - 1)))
            + page.details(f"every seed's run ({len(srows)})", "<p>A seed's draw is "
                           f"{code('sha256(salt, task, point, seed)')} (its first 12 digits below; check/postsynth.py "
                           f"{code('seed_draw')}). Everything random in the seed's run comes from it: the stimulus, "
                           f"ls-sv's power-up ({code('zeros')} for seed 0, else {code('seed:<k>')}) and the netlist's "
                           f"Verilator {code('randSeed')}, which the all-zeros power-up of seed 0 does not use."
                           f"{same_state}</p>" + seed_table))


def licence_texts(site, t):
    """The licence texts that ship beside a task's licensed references (reference/LICENSES/*.txt), offered byte for
    byte next to the references' downloads (a design page links them from its notices): for the proofs of par's
    design the page shows, and for every record whose design file is a reference's (an entry recorded under a
    player's handle, decided 2026-11-12)."""
    srcs = [r["sv"] for r in t.refs] + [t.ref_files[r["files"]["sv"]["sha256"]] for r in t.records
                                        if r["files"]["sv"]["sha256"] in t.ref_files]
    dirs = sorted({posixpath.join(posixpath.dirname(src), "LICENSES") for src in srcs
                   if "SPDX-License-Identifier" in read_text(src)})
    for lic in dirs:
        if os.path.isdir(repo_file(lic)):
            for f in sorted(os.listdir(repo_file(lic))):
                if f.endswith(".txt"):
                    site.copy(f"tasks/{t.name}/reference/LICENSES/{f}", f"{lic}/{f}")


def reference_detail_page(site, t, ref, ge_tables):
    """The detail page of a proof of par's design that has no record (tasks/<t>/reference/<stem>.html, beside its
    downloads): the same sections as a record page, from the reference's files, its scores and its site/schematics
    data."""
    here = reference_page(t, ref)
    s = Subject(t, here, ref=ref)
    status = both(t, lambda: page.badge("par: the bar to beat" if t.par is ref else "par, another proof", "par"),
                  inline=True)
    desc = f" {md_inline(ref['description'])}" if ref["description"] else ""
    lead = (f"<p>The par design of {task_ref_html(t)}, the simplest algorithm, written or adapted by the maintainers "
            "and shipped with the task: its "
            f"design and its proof {code(posixpath.basename(ref['lean']))} ({ref['proof_lines']} code lines).{desc} "
            "It is " + both(t, lambda: 'par, the bar to beat' if t.par is ref else 'par\'s design with another proof',
                            inline=True)
            + ", never a player's entry "
            f"({page.link(rel_link(here, t.page + '#leaderboard'), 'the leaderboard')}).</p>")
    head = detail_head(s, f"Reference {code(ref['stem'])}", status, lead, "reference")
    overview, plot, netlist, s7 = detail_sections(site, s, ge_tables)
    sv_text, lean_text = read_text(ref["sv"]), read_text(ref["lean"])
    base = f"tasks/{t.name}/reference/{ref['stem']}"
    facts = page.card(page.dl([
        ("task", page.link(rel_link(here, t.page), task_ref_html(t))),
        ("design", f"{code(posixpath.basename(ref['sv']))} sha256 {code(ref['sha256'])}"),
        ("proof", f"{code(posixpath.basename(ref['lean']))}, {ref['proof_lines']} code lines"),
        ("tactics seen", ", ".join(code(x) for x in ref["tactics"]) or "none"),
        ("same design as", code(ref["same_design_as"]) if ref["same_design_as"] else '<span class="muted">–</span>'),
        ("recorded", "no: the checker's run details (build time, axioms, the post-synthesis vectors) are kept for "
                     "recorded designs only"),
        ("downloads", " ".join(page.link(rel_link(here, base + ext), code(ref["stem"] + ext)) for ext in (".sv", ".lean"))),
    ]), tag="section", id_="reference", title_html="The reference")
    sources = sources_card(s, sv_text, lean_text, posixpath.basename(ref["sv"]), posixpath.basename(ref["lean"]),
                           ref["sv"], ref["lean"], ref["proof_lines"], [(base + ".sv", "download")])
    reproduce = page.card(dual(reproduce_html(s), reproduce_pnr_html(site, s7)), tag="section", title_html="Reproduce")
    # the same five tabs as a record page's (detail_layout); a reference has no record, so no writeup, no checker run
    body = head + detail_layout(overview, {
        "source": proof_line_html(s) + sources + card_row([facts]),
        "writeup": f'<p class="empty">{esc(NO_WRITEUP_REFERENCE)}</p>',
        "schematics": netlist,
        "charts": chart_pane(plot),
        "reproduce": reproduce + abc_script_card(site, s),
    })
    site.page(here, f"{task_word(t)} reference {ref['stem']}", body, scripts=("charts.js",), scores=True,
              description=f"svGolf {task_word(t)}: {ref['stem']}, a proof of par's design")


def baseline_detail_page(site, t, b, ge_tables):
    """The detail page of a baseline with a banned operator (tasks/<t>/baselines/<stem>.html, beside its downloads;
    decided 2026-11-30): a reference page's sections and tabs (`reference_detail_page`: the numbers of every view, the
    sources with the proof, the schematics, the charts, reproduce), with a baseline's words: proved with the banlist
    lifted, never an entry, not ranked."""
    here = baseline_page(t, b)
    ref = dict(b, kind="baseline", sha256=sha256(read_bytes(b["sv"])), record_hash=None)
    s = Subject(t, here, ref=ref)
    status = page.badge("baseline: banned operator, not ranked", "banned")
    desc = f" {md_inline(b['description'])}" if b.get("description") else ""
    # the baseline's own sentence first, as the task page's Baselines card and the README give it (content/tasks/<t>.json
    # `baselines`: what it is, and why it loses on the ranked flow), then what only this page adds
    lead = (f"<p>A baseline of {task_ref_html(t)}, a design that uses an operator the task bans.{desc} Its kernel-checked "
            f"proof of the task's statement, {code(posixpath.basename(b['lean']))} ({b['proof_lines']} code lines), is "
            f"checked with the task's banlist lifted ({code('check.py --lift-banlist')}); the check with the banlist "
            "still rejects the design. A comparison design: never an entry, and not ranked "
            f"({page.link(rel_link(here, t.page + '#leaderboard'), 'the leaderboard')} lists it without a rank).</p>")
    head = detail_head(s, f"Baseline {code(b['stem'])}", status, lead, "baseline")
    overview, plot, netlist, s7 = detail_sections(site, s, ge_tables)
    sv_text, lean_text = read_text(b["sv"]), read_text(b["lean"])
    base = f"tasks/{t.name}/baselines/{b['stem']}"
    facts = page.card(page.dl([
        ("task", page.link(rel_link(here, t.page), task_ref_html(t))),
        ("design", f"{code(posixpath.basename(b['sv']))} sha256 {code(ref['sha256'])}"),
        ("proof", f"{code(posixpath.basename(b['lean']))}, {b['proof_lines']} code lines, checked with the banlist "
                  "lifted"),
        ("ranked", "no: it uses an operator the task bans"),
        ("downloads", " ".join(page.link(rel_link(here, base + ext), code(b["stem"] + ext))
                               for ext in (".sv", ".lean"))),
    ]), tag="section", id_="baseline", title_html="The baseline")
    sources = sources_card(s, sv_text, lean_text, posixpath.basename(b["sv"]), posixpath.basename(b["lean"]),
                           b["sv"], b["lean"], b["proof_lines"], [(base + ".sv", "download")])
    reproduce = page.card(dual(reproduce_html(s), reproduce_pnr_html(site, s7)), tag="section", title_html="Reproduce")
    w = baseline_writeup(site, t, b, here, ref["sha256"])
    written = (page.card(f'<div class="writeup-body">{w[1]}</div>', tag="section", title_html=esc(w[0]), cls="writeup",
                         foot_html=f'<p class="fine">From {code(shown_path(w[2]))}, the maintainers\' text about this '
                                   "comparison design, held to the rules of a record's writeup (" + page.link(
                                       rel_link(here, f"rules.html#{WRITEUPS_ANCHOR}"), "writeups") + ").</p>")
               if w else f'<p class="empty">{esc(NO_WRITEUP_BASELINE)}</p>')
    body = head + detail_layout(overview, {
        "source": proof_line_html(s) + sources + card_row([facts]),
        "writeup": written,
        "schematics": netlist,
        "charts": chart_pane(plot),
        "reproduce": reproduce + abc_script_card(site, s),
    })
    site.page(here, f"{task_word(t)} baseline {b['stem']}", body, scripts=("charts.js",), scores=True,
              description=f"svGolf {task_word(t)}: {b['stem']}, a proved baseline with a banned operator, not ranked")


def trusted_pages(site, tasks):
    mods = sorted({(m, p) for t in tasks for m, p in t.closure if p})
    here = SHARED_TRUSTED_PAGE
    shared = [(m, p) for m, p in mods if is_shared_trusted(m)]
    toolchain = sorted({m for t in tasks for m, p in t.closure if p is None})
    tasks_crumb = f'<a href="{rel_link(here, "index.html")}"><span class="back" aria-hidden="true">‹</span>Tasks</a>'
    body = (page.page_head(
                crumbs_html=f"{tasks_crumb} / {esc(TRUST_CRUMB)}", title_html=esc(TRUST_TITLE),
                sub_html="The claim an accepted record makes, what you have to trust for it, and what is only measured "
                         "or only sampled.",
                aside_html=page.stats([page.Stat("Modules", str(len(shared))),
                                       page.Stat("Lines", str(sum(line_count(read_text(p)) for _, p in shared)))]))
            + trust_html(site, tasks, here)
            + page.card(
                "<p>Every task statement rests on these modules: the ls-sv semantics of SystemVerilog, svGolf's "
                "statement helpers and, for " + code("fdivp") + ", the IEEE 754 library. A proved submission "
                "guarantees what its task's statement says under them. Each task page lists only the trusted text "
                "specific to that task. Of the library's modules, only these are trusted: a proof may import any "
                "other, since proof helpers are kernel-checked like any submission. The list is computed from the "
                "<code>import</code> lines of the task statements.</p>"
                + page.table(["module", "role", "file", "lines", "sha256"],
                             [trusted_row(m, p, here) for m, p in shared], numeric=(3,))
                + (f"<p>The statements also import modules of the Lean toolchain itself "
                   f"({', '.join(code(m) for m in toolchain)}), trusted with Lean.</p>" if toolchain else ""),
                tag="section", id_=TRUST_MODULES, title_html="The trusted modules"))
    site.page(here, TRUST_TITLE, body, description="svGolf: what an accepted record proves, what it trusts (the Lean "
                                                    "kernel, the statements, the SystemVerilog front end, the source "
                                                    "gate, the scoring flow), and what is only measured or sampled")
    for mod, path in mods:
        here = trusted_page(mod)
        data = read_bytes(path)
        text = data.decode("utf-8")
        users = sorted(t.name for t in tasks if any(m == mod for m, _ in t.closure))
        crumbs = (f'<a href="{rel_link(here, "index.html")}"><span class="back" aria-hidden="true">‹</span>Tasks</a>'
                  f' / <a href="{rel_link(here, SHARED_TRUSTED_PAGE)}">{esc(TRUST_CRUMB)}</a>')
        dl_ = page.button(rel_link(here, f"trusted/{mod}.lean"), f"{mod}.lean", "quiet sm", download=True)
        body = (page.page_head(crumbs_html=crumbs, title_html=code(mod), sub_html=esc(module_role(mod)),
                               aside_html=page.stats([page.Stat("Lines", str(line_count(text)))]))
                + page.card(page.dl([("file", code(shown_path(path))), ("sha256", code(sha256(data))),
                                     ("statements that rely on it", ", ".join(
                                         page.link(rel_link(here, f"tasks/{u}/index.html#spec"), code(u))
                                         for u in users)),
                                     ("download", page.link(rel_link(here, f"trusted/{mod}.lean"),
                                                            code(f"{mod}.lean")))])
                            + page.code_block(text, "lean", src=path, name=shown_path(path), actions_html=dl_,
                                              cls="code source",
                                              body_html=leansrc.anchored_html(text, leansrc.declarations(text)))))
        site.page(here, mod, body, description=f"svGolf trusted base: {mod}")
        site.copy(f"trusted/{mod}.lean", path)


# ---------------------------------------------------------------------------
# the home page
# ---------------------------------------------------------------------------

def task_card(t, here):
    """A task on the home page (zk.golf's challenge card): number, title, subtitle, par, record and
    how far under par. The whole card links to the task. No badges (decided 2026-11-06): only a task that
    is not open for submissions says its status, and a preview that it is not ranked. The tutorial's card has
    TUTORIAL_MARK in the number's place and its page's title, without the slug (2026-11-12)."""
    tags = ("" if t.task.get("status") == "ready" and not t.preview
            else f'<div class="tags">{status_badge(t.task, t.listing)}</div>')
    tutorial = t.listing == "tutorial"
    # the tutorial's mark sits in the number's box, so that its title lines up with its row's (2026-11-12)
    mark = (f'<span class="task-no"><span class="label label-accent task-start">{esc(TUTORIAL_MARK)}</span></span>'
            if tutorial else f'<span class="task-no">{esc(t.number)}</span>')
    # the tutorial's card is titled as its page is, without the slug (decided 2026-11-12)
    slug = "" if tutorial else f" · {code(t.name)}"
    return (f'<li class="task-card"><div class="task-card-top">{mark}'
            f'<span class="label">{esc(KIND_SHORT.get(t.kind, t.kind))}{slug}</span></div>'
            f'<h3>{page.link(rel_link(here, t.page), esc(page_title(t)))}</h3>'
            + (f"<p>{esc(t.subtitle)}</p>" if t.subtitle else "")
            + f'{tags}' + (preview_html(t) if t.preview else both(t, lambda: big_numbers(t, notes=False))) + "</li>")


TRY_ID = "try-it-without-lean"          # the front page's box under the task cards (2026-11-17; moved 2026-11-20)


def ppa_summary_line(d):
    """The last line `score/ppa.py` prints on stderr for the combinational design `d` (its `summary_line`, the same
    format): its sky130 area, delay and area x delay."""
    m = d["m"]
    return (f"ppa (sky130 A0'): area {m['area_um2']} um^2, delay {m['time_ps']} ps; area x delay = "
            f"{combined.um2ns(d['exact']):.2f} {combined.UNIT_ASCII}")


def try_html(site, tasks, here):
    """"Try it without Lean" (decided 2026-11-17; since 2026-11-20 the box under the front page's task cards): score a design on your own
    machine with the real tools, no Lean, as exact commands from the clone (Step 0's virtual environment, pyslang, the
    liberty, then `score/ppa.py` on the adder's par design), what its last line says (par's numbers, from the data),
    and one sentence that a record also needs a proof. "" without the adder or its par numbers."""
    t = next((t for t in tasks if t.name == "add"), None)
    p = par_design(t) if t else None
    tut = next((t for t in tasks if t.listing == "tutorial"), None)
    if p is None or p.get("exact") is None or "area_um2" not in p["m"] or not t.par:
        return ""
    sv = shown_path(t.par["sv"])
    v = prerequisites(site)
    cmds = (clone_commands(site.config.get("repo_url"))
            + "python3.12 -m venv .venv && . .venv/bin/activate\n"
            "python3.12 -m pip install -r requirements.txt\n"
            "python3.12 score/ppa.py --fetch-liberty\n"
            f"python3.12 score/ppa.py {sv} \\\n    --task tasks/{t.name} --no-mapped\n")
    recipe = (page.link(rel_link(here, f"{tut.page}#{YOSYS_RECIPE}"), "how to check it") if tut else "Step 0")
    # the text beside the commands (one column on a phone); the line the last command prints ends the block
    line = ppa_summary_line(p).split("; ", 1)
    cmds += f"# its last line, on stderr:\n# {line[0]};\n#     {line[1]}\n"
    text = (f"<p>Score a design with the real tools on your own machine, with no Lean and no proof: you need "
            f"Python 3.12; its requirements install Yosys {esc(v['yosys'])}, the rating build ({recipe}). From a clone "
            f"of the repository, the commands score the adder's par, {code(t.par['stem'] + '.sv')}; edit it and score "
            "it again. The same file scores the same on every machine, byte for byte: the rating build is one "
            "WebAssembly program (a native Yosys can differ: "
            + page.link(rel_link(here, REPRODUCE_PAGE), "reproduce a score") + ").</p>"
            "<p><strong>A record on the board also needs a Lean proof</strong> that the design meets the task's "
            "statement; scoring needs none.</p>")
    body = (f'<div class="try-grid"><div class="try-text">{text}</div>'
            + page.code_block(cmds, "bash", name="shell", term=True) + "</div>")
    return page.card(body, tag="section", id_=TRY_ID, cls="try", title_html="Try it without Lean")


def routed_how_note(tasks, here):
    """Under "How it works, on the adder", on the routed course only (decided 2026-11-17: the steps quote sky130's
    numbers, the check's own output): the adder's par on that course, its score and factors from the data, and that
    the commands print sky130's numbers while a record's routed ones come from a place-and-route run. "" without
    the adder or its routed par."""
    t = next((t for t in tasks if t.name == "add"), None)
    if t is None or COURSE2 not in t.states:
        return ""
    with t.view(COURSE2):
        h = headline(t)
        factors = breakdown(h["par_design"], t) if h["par_design"] else ""
    if h["par"] is None or not factors:
        return ""
    return (f'<p class="pdk-{COURSE2} pdk-note small">On this course, ASAP7 placed and routed, the adder\'s par is '
            f"{esc(combined.fmt(h['par']))} {esc(combined.UNIT)} ({esc(factors)}). The commands above "
            "print sky130's numbers, the default course's; a record's routed numbers come from one place-and-route run "
            "made after it is recorded (" + page.link(rel_link(here, f"rules.html#{ASAP7PNR_ANCHOR}"),
                                                      "how the routed course is scored") + ").</p>")


# ---------------------------------------------------------------------------
# the latest records (decided 2026-11-23, the owner's request for a way to see the latest submissions to all tasks,
# sorted by date): latest.html lists every record of every task the site shows, newest first, under a heading per day,
# and the front page shows the newest LATEST_FRONT of them under "Try it without Lean", with a link to the page. Each
# row is the board's row of the record (the player, the submission's title, its score) with its task in front, and
# under the score how it stands against the best record of its task on the course shown, then, quieter, against par
# (decided 2026-11-25, the owner's request: "instead of just showing how far casper's submissions are relative to
# par, you should show how good they are relative to the current best. Also, remember that "13% under par" is a good
# thing, so it should be green": `vs_best`; best, ahead and under par in the good colour, behind and over par neutral)
# ---------------------------------------------------------------------------

LATEST_PAGE = "latest.html"             # page.NAV's "Latest"
LATEST_ID = "latest"                    # the front page's strip
LATEST_FRONT = 5                        # how many records the front page's strip shows
LATEST_TITLE = "Latest submissions"
# what a record's date is (leaderboard/README.md: `submitted_at`, set by `add --date`, default today in UTC; a record
# `remake` makes keeps the player's date, and its page says when it was re-made)
LATEST_DATE_NOTE = ("A record is dated by the day it was submitted (UTC), the date on its own page; a record re-made "
                    "later for a new checker keeps that date.")
# what the line under a score says (`latest_score`), once, under the page's title
LATEST_SCORE_NOTE = "Under each score: how it compares with the best record of its task on this course, then with par."


def latest_day_count(rows):
    records = sum("exploration_entry" not in rec for _, rec in rows)
    entries = len(rows) - records
    labels = []
    if records:
        labels.append(counted(records, "record"))
    if entries:
        labels.append(counted(entries, "entry"))
    return " · ".join(labels)


def latest_records(tasks, explore_tasks=()):
    """Every record of every task the site shows, as (task, record) pairs, newest first: by the record's date
    (`submitted_at`, compared as text, so that a record that gives a time sorts by it within its day), then by the
    task's place on the front page (the tutorial, then the tasks by number), the player and the record hash, so that
    one day's records come in the same order on every build. A cap is a slice of this list."""
    def place(t):
        return (getattr(t, "listing", "explore") != "tutorial", getattr(t, "number", "") or "", t.name)
    rows = [(t, r) for t in tasks for r in t.records]
    rows += [(t, {"exploration_entry": e, "submitted_at": t.entered[e["name"]]})
             for t in explore_tasks for e in t.board["entries"] if e["name"] in t.entered]
    rows = sorted(rows,
                  key=lambda tr: (place(tr[0]), tr[1].get("player", ""),
                                  tr[1].get("record_hash", tr[1].get("exploration_entry", {}).get("name", ""))))
    return sorted(rows, key=lambda tr: tr[1]["submitted_at"], reverse=True)      # stable: ties keep the order above


def vs_best(t, h):
    """The player's record `h` against the best of its task on the course in view (`Task.view`), as the latest list
    says it under the score: (phrases, good, title), or None when the record is not ranked on that course; the phrases
    are shown joined by " · ", on a phone one under the other (`latest_score`). The best is the first place of the
    board's ranking (leaderboard.py `build_board`: by area × time, equal scores sharing a rank, the row `Task.best`
    names and the task page's board puts first), so equal first places are each "tied for best". The first place says
    how far it is ahead of the next place ("best · 12% ahead of the next"; "best" alone with no other place), any
    other place how far it is behind the first ("13% behind the best"), both as a share of the best's score, so that
    the next place's "behind" and the first place's "ahead" are the same number. `good`: a first place. `title`: its
    rank, and the record it is compared with, for a hover. A preview ranks nothing: None."""
    if getattr(t, "preview", False):
        return None
    ranking = t.board["ranking"]
    row = next((r for r in ranking if r["record_hash"] == h), None)
    if row is None or not ranking[0]["exact"]:
        return None
    adp = {d["id"]: d["m"].get("adp") for d in t.designs if d["kind"] == "record"}

    def who(r):
        return f"{r['player']}, {combined.fmt(adp[r['record_hash']])} {combined.UNIT}"
    place = f"rank {row['rank']} of {len(ranking)} on this course's board"
    if row["rank"] == 1:
        word = "tied for best" if sum(1 for r in ranking if r["rank"] == 1) > 1 else "best"
        nxt = next((r for r in ranking if r["rank"] > 1), None)
        if nxt is None:
            return (word,), True, place
        ahead = (nxt["exact"] - row["exact"]) / row["exact"]
        return (word, f"{pct_text(ahead)} ahead of the next"), True, f"{place}; the next: {who(nxt)}"
    behind = (row["exact"] - ranking[0]["exact"]) / ranking[0]["exact"]
    return (f"{pct_text(behind)} behind the best",), False, f"{place}; the best: {who(ranking[0])}"


def latest_score(site, t, rec):
    """A record's score on the latest list, in the view task `t` is in (`Task.view`): the board's number and, under it,
    how it stands against the best of its task on that course (`vs_best`), then, quieter, how far it is under par or
    over it; best, ahead and under par in the good colour (class `good`), behind and over par neutral; nothing under
    par's own records. The parts are joined by " · " (class `sep`); on a phone each stands on a line of its own
    (style.css), so that the score column stays narrow beside the player's name. A record with no score on the course:
    a dash, and why (on the routed course a record waiting for its run, `pnr_waiting`: "queued for place and route
    since DATE")."""
    h = rec["record_hash"]
    h_sv = rec["files"]["sv"]["sha256"]
    if rec["player"] == site.config["reference_player"]:
        ref = t.ref_of_record.get(h)
        d = design_of(t, "reference", ref["stem"]) if ref else None
    else:
        d = next((x for x in t.designs if x["kind"] == "record" and x["id"] == h), None)
    if d is None or d["exact"] is None or "adp" not in d["m"]:
        why = (d or {}).get("why") or next((r["reason"] for r in t.board["unranked"] if r["record_hash"] == h), None)
        short = pnr_waiting(t, h_sv) if why == lb.PNR_PENDING else why.split(":")[0] if why else "not ranked"
        return f'<span class="muted">–</span><small>{waiting_html(short)}</small>'
    p = par_design(t)
    if d["kind"] == "reference" or p is None or p["exact"] is None:
        share = ""                                  # par's own record: its badge says so (`latest_item`)
    elif d["exact"] == p["exact"]:
        share = "equal to par"
    else:
        under = (p["exact"] - d["exact"]) / p["exact"]
        share = (f'<span class="good">{esc(under_text(under))} under par</span>' if under > 0
                 else esc(under_text(under)))
    best = vs_best(t, h) if d["kind"] == "record" else None
    sep = '<span class="sep"> · </span>'
    parts = []
    if best:
        phrases, good, title = best
        inner = esc(phrases[0]) + "".join(f'{sep}<span class="vs-next">{esc(x)}</span>' for x in phrases[1:])
        parts.append(f'<span class="vs-best{" good" if good else ""}" title="{esc(title)}">{inner}</span>')
    if share:
        parts.append(f'<span class="vs-par">{sep if parts else ""}{share}</span>')
    return esc(combined.fmt(d["m"]["adp"])) + (f"<small>{''.join(parts)}</small>" if parts else "")


def latest_item(site, t, rec, here, *, dated=False):
    """One record on the latest list: its task (number and name, a link to the task page), the player (par's records:
    par's design, as the board names it) as a link to the record's page, the submission's title under it and the
    board's tags (par, a reference design's copy, a light check), and the score in both views (`latest_score`).
    `dated`: the date under the task (the front page's strip, which has no day headings)."""
    if "exploration_entry" in rec:
        e = rec["exploration_entry"]
        date = f'<span class="latest-date">{esc(rec["submitted_at"][:10])}</span>' if dated else ""
        task = (f'<div class="latest-where"><a class="latest-task" href="{esc(rel_link(here, t.page))}" '
                f'title="{esc(t.title)}">{esc(t.name)}</a>{date}</div>')
        who = esc(e.get("player") or "the maintainers")
        title = e.get("title") or e["name"]
        entry_href = rel_link(here, explorepage.entry_page_path(t, e))
        name = page.link(entry_href, who)
        title_html = f'<span class="board-title">{esc(title)}</span>' if title != (e.get("player") or "the maintainers") else ""
        tags = '<div class="board-meta">' + " · ".join((page.badge("exploration", "draft"),
                                                         page.badge("unproved", "draft"))) + '</div>'
        score = f'{explorepage.score_text(lbx, e, t)} {explorepage.score_unit(t)}'
        return (f'<li>{task}<div class="board-who"><div class="board-name">'
                f'{name}{title_html}</div>{tags}</div><div class="board-score">{esc(score)}</div></li>')
    h = rec["record_hash"]
    is_ref = rec["player"] == site.config["reference_player"]
    ref = t.ref_of_record.get(h) if is_ref else None
    who = code(ref["stem"]) if ref else esc(rec["player"])
    title = record_title(site, rec)
    shown = ref["stem"] if ref else rec["player"]
    title_html = f'<span class="board-title">{esc(title)}</span>' if title and title != shown else ""
    tags = []
    if is_ref:          # as its page's badge: par, another proof of par's design, or (none today) neither
        tags.append(page.badge("par" if ref is not None and ref is t.par else "par's design" if ref else "not an entry",
                               "par"))
    elif rec["files"]["sv"]["sha256"] in site.reference_designs:
        tags.append(reference_mark(site.reference_designs[rec["files"]["sv"]["sha256"]]))
    if not is_ref and (rec.get("postsynth") or {}).get("mode") == "light":
        tags.append(page.badge("light check", "light"))
    meta = f'<div class="board-meta">{" · ".join(tags)}</div>' if tags else ""
    number = f'<span class="no">{esc(t.number)}</span>' if t.number else ""
    date = f'<span class="latest-date">{esc(rec["submitted_at"][:10])}</span>' if dated else ""
    task = (f'<div class="latest-where"><a class="latest-task" href="{esc(rel_link(here, t.page))}" '
            f'title="{esc(page_title(t))}">{number}{esc(task_word(t))}</a>{date}</div>')
    cls = ' class="par"' if is_ref else ""
    return (f'<li{cls}>{task}<div class="board-who"><div class="board-name">'
            + record_link(t, here, h, who) + f"{title_html}</div>{meta}</div>"
            + f'<div class="board-score">{both(t, lambda: latest_score(site, t, rec), inline=True)}</div></li>')


def latest_foot(here):
    """The foot of the latest list (the page's and the front page's strip): what the score is, and where par and under
    par are defined (the rules page)."""
    return (f'<div class="legend-row"><span>score: each task\'s declared score, lower is better</span>'
            + page.link(rel_link(here, "rules.html#par-record-under-par"), "what par and under par mean") + "</div>")


def latest_strip_html(site, tasks, here):
    """The front page's "Latest submissions": the LATEST_FRONT newest records (`latest_records`), each with its date,
    and a link to latest.html; "" with no record."""
    rows = latest_records(tasks, site.explore_tasks)
    if not rows:
        return ""
    items = "".join(latest_item(site, t, rec, here, dated=True) for t, rec in rows[:LATEST_FRONT])
    see = page.button(rel_link(here, LATEST_PAGE), f"See all {len(rows)} submissions", "quiet sm", arrow=True)
    return page.card(f'<ol class="latest">{items}</ol>', tag="section", id_=LATEST_ID, cls="latest-strip", flush=True,
                     title_html=esc(LATEST_TITLE), actions_html=see, foot_html=latest_foot(here))


def latest_page(site, tasks):
    """latest.html: every record of every task the site shows, newest first (`latest_records`), under a heading per day
    (the date as the records give it, YYYY-MM-DD), and one line under the title on what the date is."""
    here = LATEST_PAGE
    rows = latest_records(tasks, site.explore_tasks)
    days = {}
    for t, rec in rows:
        days.setdefault(rec["submitted_at"][:10], []).append((t, rec))
    parts = []
    for day, recs in days.items():                  # newest first: the rows' order
        did = f"day-{day}"
        parts.append(f'<section class="latest-day" aria-labelledby="{esc(did)}"><h2 id="{esc(did)}">{esc(day)} '
                     f'<span class="n">{esc(latest_day_count(recs))}</span></h2><ol class="latest">'
                     + "".join(latest_item(site, t, rec, here) for t, rec in recs) + "</ol></section>")
    n_tasks = len({t.name for t, _ in rows})
    label = f"newest first · scores on {pdk_text('sky130', 'ASAP7 placed and routed')}"
    body = (page.page_head(title_html=esc(LATEST_TITLE),
                           sub_html=(f"Every submission on every task, newest first: {esc(counted(len(rows), 'submission'))} "
                                     f"on {esc(counted(n_tasks, 'task'))}. {esc(LATEST_DATE_NOTE)} "
                                     f"{esc(LATEST_SCORE_NOTE)}"))
            + (page.card("".join(parts), tag="section", id_="records", cls="latest-card", flush=True,
                         label_html=label, foot_html=latest_foot(here)) if parts else
               page.card("<p>No records yet.</p>")))
    site.page(here, LATEST_TITLE, body, active=here, scores=True,
              description=("Every record on every svGolf task, newest first: the player, the design, its score and how "
                           "it compares with the task's best record and with par."))


def home_page(site, tasks):
    """index.html. A compact hero (the headline and its sub-line, config.json `headline`; home.md's lead, the
    buttons, the drawing), the heading "Tasks" and the task cards (decided 2026-11-13: the course chooser is the top
    bar's, as on every page; the courses' lines and the note on par and record are the rules page's); then home.md's
    FIRST `## ` section, the steps on one task as a numbered list, in two columns, then the rest of home.md (decided
    2026-11-06: the steps after the task cards; the buttons in the hero, no strip of counts)."""
    here = "index.html"
    src = f"{CONTENT}/home.md"
    text = fill_home(site, tasks, read_text(src).replace("{{handoff}}", handoff_md(site.config))
                     .replace("{{library}}", library_md(site.config))
                     .replace("{{salt}}", salt_md([r for t in tasks for r in t.records])), src)
    secs = md.split_sections(text)
    lines = text.split("\n")
    # the headline is config.json's (one source, decided 2026-11-11): home.md opens with the lead, not a '# ' title
    if any(s[0] == 1 for s in secs):
        raise BuildError(f"{src}: no '# ' title: the front page's headline is site/config.json `headline`")
    title, accent, sub_html, sub_text = site_headline(site.config)
    first_h2 = next((s[2] for s in secs if s[0] == 2), len(lines))
    lead = site.render_md("\n".join(lines[:first_h2]), source=src, here=here, first_line=1).html
    how = next((s for s in secs if s[0] == 2), None)
    if how is None:
        raise BuildError(f"{src}: no '## ' section: the first one is the steps on one task")
    listed = [t for t in tasks if t.listing == "listed"]
    previews = [t for t in tasks if t.preview]
    tut = [t for t in tasks if t.listing == "tutorial"]
    buttons = []
    if tut:
        buttons.append(page.button(rel_link(here, tut[0].page), "Start with the tutorial", "primary", arrow=True))
    buttons += [page.button(rel_link(here, "rules.html"), "Read the rules"),
                page.button(rel_link(here, "proving.html"), "The proving guide", "quiet")]
    if site.config.get("repo_url"):
        buttons.append(page.button(site.config["repo_url"], "The repository", "quiet"))
    head_title = (md_inline(title[:-len(accent)]) + f'<span class="accent">{md_inline(accent)}</span>' if accent
                  else md_inline(title))
    # the hero (style.css's pixel golf course), compact: the text and the buttons in the sky beside the
    # drawn green (pixelart.py, decorative); the sub-line opens the lead
    hero = (f'<header class="hero hero-compact"><div class="hero-sky"><div class="hero-text">'
            f'<h1>{head_title}</h1><div class="hero-lead"><p class="hero-sub">{sub_html}</p>{lead}</div>'
            f'<div class="btn-row">{"".join(buttons)}</div></div>'
            f'<div class="hero-art">{pixelart.scene()}</div></div></header>')
    # the steps: a numbered list (step 1 in the left column, the others on the right), then what follows it
    slugger = md.Slugger(["tasks"])
    _, how_title, h0, h1 = how
    how_body = site.render_md("\n".join(lines[h0 + 1:h1]), source=src, here=here, first_line=h0 + 2).html
    if not how_body.lstrip().startswith("<ol>"):
        raise BuildError(f"{src}: the first '## ' section ({how_title}) starts with its numbered steps")
    hid = slugger.slug(how_title)
    how_body = how_body.replace("<ol>", '<ol class="how-steps">', 1)
    # on the routed course, right under the steps (step 3 quotes the check's sky130 line): that course's numbers
    depth, at = 0, 0
    for m in re.finditer(r"<(/?)ol\b[^>]*>", how_body):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            at = m.end()
            break
    how_body = how_body[:at] + routed_how_note(tasks, here) + how_body[at:]
    steps_html = (f'<section class="how" aria-labelledby="{esc(hid)}"><h2 id="{esc(hid)}">{md_inline(how_title)} '
                  f'<a class="anchor" href="#{esc(hid)}" aria-label="link to this section">#</a></h2>'
                  f'{how_body}</section>')
    shown = tut + listed
    cards = "".join(task_card(t, here) for t in shown + previews)
    # the exploration tasks (no statement yet, unproved entries): a block of their own, under the ranked tasks' cards
    # and "Try it without Lean" (which a test holds directly under the cards), above the newest records
    exploring = explorepage.home_html(lbx, site.explore_tasks, here, rel_link)
    # decided 2026-11-13 (the owner's UI feedback, item 5): the course chooser is the top bar's, as on every other page,
    # and the block over the cards is the heading alone; the courses' lines and the note on par, record and under par
    # are the rules page's ("The courses", "Par, record and under par"), linked from every footer ("How it is scored")
    head = "<h2>Tasks</h2>"
    # under the cards, who made the board's records so far (decided 2026-11-17), one sentence
    # the tasks come first, right under the hero; "Try it without Lean" follows them (decided 2026-11-20), then the
    # newest records with a link to all of them (decided 2026-11-23: `latest_strip_html`)
    parts = [hero,
             f'<section class="course"><div class="section-head" id="tasks">{head}</div>'
             + f'<ul class="task-cards">{cards}</ul>{provenance_front_html(site.provenance, here)}</section>',
             try_html(site, tasks, here), exploring, latest_strip_html(site, tasks, here), steps_html]
    # the rest of home.md: a section that is a numbered list as cards, any other as a card
    for level, sec_title, s0, s1 in secs:
        if level != 2 or (level, sec_title, s0, s1) == how:
            continue
        body = site.render_md("\n".join(lines[s0 + 1:s1]), source=src, here=here, first_line=s0 + 2).html
        sid = slugger.slug(sec_title)
        head = (f'<div class="section-head"><h2 id="{esc(sid)}">{md_inline(sec_title)} <a class="anchor" '
                f'href="#{esc(sid)}" aria-label="link to this section">#</a></h2></div>')
        if body.lstrip().startswith("<ol>"):
            parts.append(head + body.replace("<ol>", '<ol class="loop">', 1))
        else:
            parts.append(head + page.card(body))
    name = site.config["site_name"]
    first = title[:1].lower() + title[1:] if title[1:2].islower() else title
    site.page(here, f"{name}: {title.rstrip('.')}", "\n".join(parts), active="index.html", scores=True,
              description=f"{name}: {first} {sub_text}")


# ---------------------------------------------------------------------------
# document pages: rules, proving, about, roadmap, refusals
# ---------------------------------------------------------------------------

def stages_table(refusals):
    rows = [page.Row([code(s["id"]), md_inline(s["what"]), md_inline(s["refuses"])], id_=f"stage-{s['id']}")
            for s in refusals["svgolf"]["stages"]]
    return page.table(["stage", "what it does", "refuses"], rows)


def rules_page(site, refusals, tasks=()):
    here = "rules.html"
    cfg = site.config["pages"]["rules"]
    src = cfg["source"]
    text = site.doc_text(src)
    slugger = md.Slugger(["checker-stages", RATING_BUILD_ANCHOR, COURSES_ANCHOR, ABC_ANCHOR, f"{ABC_ANCHOR}-sky130",
                          f"{ABC_ANCHOR}-{COURSE2}", *TASK_PAGE_IDS])
    secs = doc_sections(text, cfg["sections"], site.config.get("omit", {}).get(src, []))
    parts, toc = [], []
    for title, fragment, first in secs:
        r = site.render_md(fragment, source=src, here=here, first_line=first, slugger=slugger)
        parts.append(f"<section>{r.html}</section>")
        toc.append((r.headings[0][2], r.headings[0][1]))
        if title == cfg.get("rating_build_after"):
            # after Scoring (and its "The ASAP7 view"): the two courses, what a task page's numbers mean, then the
            # rating build
            parts.append(courses_html())
            toc.append((COURSES_ANCHOR, "The courses"))
            parts.append(abc_rules_html(site))
            toc.append((ABC_ANCHOR, "The ABC script"))
            parts.append(score_terms_html(tasks))
            toc.append((TASK_PAGE_NUMBERS, "The numbers on a task page"))
            parts.append(rating_build_html())
            toc.append((RATING_BUILD_ANCHOR, "The build ratings use"))
        if title == cfg["stages_after"]:
            parts.append('<section><h2 id="checker-stages">The checker\'s stages <a class="anchor" '
                         'href="#checker-stages" aria-label="link to this section">#</a></h2>'
                         "<p><code>check.py</code> runs the stages in this order and stops at the first that "
                         "refuses; the stage is what a rejection names. The table is the text of the refusal register "
                         f"of {esc(site.config['library']['name'])}.</p>"
                         + stages_table(refusals) + "</section>")
            toc.append(("checker-stages", "The checker's stages"))
    body = (page.page_head(title_html="Rules", sub_html=(
                f"From {code(shown_path(src))} of the repository: the rules, the checker's stages, scoring, the banlist "
                f"and the leaderboard. Everything the checker refuses, and why: "
                f"{page.link('refusals.html', 'Refusals')}. How to get a recorded score again, bit for bit: "
                f"{page.link(REPRODUCE_PAGE, 'Reproduce a score')}."))
            + page.doc("\n".join(parts), toc))
    site.page(here, "Rules", body, active=here, description="svGolf's rules, checker stages, scoring and leaderboard.")


REPRODUCE_PAGE = "reproduce.html"


PNR_README = "svgolf/score/pnr/README.md"           # the routed course's run tools (reproduce.html's routed section)
PNR_README_SECTIONS = ("What a run needs", "The commands, for one design")
REPRODUCE_ROUTED = "the-routed-course"               # reproduce.html's routed section (decided 2026-11-17)


def reproduce_routed_html(site, tasks, here):
    """reproduce.html's section on the routed course: the adder's par on the routed course, then score/pnr/README.md's
    "What a run needs" and "The commands, for one design" (the pinned image by digest, the commands)."""
    t = next((t for t in tasks if t.name == "add"), None)
    lead = ""
    if t is not None and COURSE2 in t.states:
        with t.view(COURSE2):
            p = par_design(t)
            routed = breakdown(p, t) if p and "adp" in p["m"] else ""
        if routed:
            dest = reference_page(t, t.par)
            page_link = (" Its page lists the run's pins and hashes, under " + page.link(
                rel_link(here, dest) + "#reproduce", "Reproduce and verify") + " (on this course)." if dest else "")
            lead = (f"<p>On the routed course the adder's par, {code(t.par['stem'] + '.sv')}, scores "
                    f"{esc(combined.fmt(p['m']['adp']))} {esc(combined.UNIT)} ({esc(routed)}), placed and routed "
                    f"with wires included. This is the number the course ranks." + page_link + "</p>")
        elif t is not None:
            lead = "<p>ASAP7: not placed and routed yet.</p>"
    text = site.doc_text(PNR_README)
    slugger = md.Slugger([REPRODUCE_ROUTED])
    parts = []
    for title, fragment, first in doc_sections(text, PNR_README_SECTIONS):
        parts.append(site.render_md(fragment, source=PNR_README, here=here, first_line=first, slugger=slugger,
                                    heading_shift=1).html)
    return (f'<section><h2 id="{REPRODUCE_ROUTED}">The routed course: ASAP7 placed and routed <a class="anchor" '
            f'href="#{REPRODUCE_ROUTED}" aria-label="link to this section">#</a></h2>' + lead
            + f"<p>From {code(shown_path(PNR_README))}: a routed number is made again from the repository with the "
            "pinned image ("
            + page.link(rel_link(here, f"rules.html#{ASAP7PNR_ANCHOR}"), "how the routed course is scored") + ").</p>"
            + "".join(parts) + "</section>")


def reproduce_page(site, tasks=()):
    """reproduce.html: the "Reproduce a score" section of score/PPA.md (config.json `pages.reproduce`),
    rendered as it is: the tools and pinned files with their hashes, the pinned flow step by step, and
    the commands that give a recorded number again, bit for bit; then the routed course's (`reproduce_routed_html`)."""
    here = REPRODUCE_PAGE
    cfg = site.config["pages"]["reproduce"]
    src = cfg["source"]
    text = site.doc_text(src)
    slugger = md.Slugger([])
    parts = []
    for title, fragment, first in doc_sections(text, cfg["sections"], site.config.get("omit", {}).get(src, [])):
        # the section's own heading is the page's title: render the text under it
        head, _, rest = fragment.partition("\n")
        r = site.render_md(rest, source=src, here=here, first_line=first + 1, slugger=slugger)
        parts.append(f"<section>{r.html}</section>")
    parts.append(reproduce_routed_html(site, tasks, here))
    body = (page.page_head(title_html="Reproduce a score", sub_html=(
                f"From {code(shown_path(src))} of the repository. The ranked score, the sky130 A0′ area and time, is a pure "
                "function of the design's text, the pinned flow and tool build, the pins and the task's scoring point and input "
                f"drive; these steps give every recorded number again. Scoring in general: "
                f"{page.link('rules.html#scoring', 'the rules')}."))
            + page.doc("\n".join(parts)))
    site.page(here, "Reproduce a score", body, active="rules.html",
              description=cfg.get("description", "How to reproduce an svGolf score bit for bit."))


def doc_page(site, key, here, title):
    cfg = site.config["pages"][key]
    src = cfg["source"]
    text = omit_sections(site.doc_text(src), site.config.get("omit", {}).get(src, []))
    r = site.render_md(text, source=src, here=here)
    site.page(here, title, doc_body(r, title), active=here, description=cfg.get("description", ""))


def doc_body(r, title):
    """A rendered Markdown document as a document page: its `# ` title in the page head, its
    level-2 headings as the contents beside the text."""
    toc = [(i, t) for level, t, i in r.headings if level == 2]
    html_, head = r.html, esc(title)
    m = re.match(r"\s*<h1\b[^>]*>(.*?)</h1>", html_, re.S)
    if m:
        head = re.sub(r'\s*<a class="anchor"[^>]*>#</a>', "", m.group(1))
        html_ = html_[m.end():]
    return page.page_head(title_html=head) + page.doc(html_, toc)


def content_page(site, name, here, title, description=""):
    """A page of site/content/<name> (Markdown); `{{library}}` is the library's name, linked (config.json `library`),
    `{{handoff}}` the sentence on how a record reaches the board (`handoff_md`), `{{issues}}` the public
    repository's issues (`issues_md`) and `{{provenance}}` who made the board's records (`provenance_md`)."""
    path = f"{CONTENT}/{name}"
    text = (read_text(path).replace("{{library}}", library_md(site.config))
            .replace("{{handoff}}", handoff_md(site.config)).replace("{{issues}}", issues_md(site.config))
            .replace(PROVENANCE_PLACEHOLDER, provenance_md(site.provenance)))
    r = site.render_md(text, source=path, here=here)
    site.page(here, title, doc_body(r, title), active=here, description=description)


ROADMAP_STATUS = (("done", "Done"), ("in-progress", "In progress"), ("planned", "Planned"),
                  ("open", "Open questions"))


def roadmap_page(site):
    """roadmap.html from content/roadmap.json. An item of status `handoff` is the record route: "done" once a record can
    be handed in (`submissions_open`), else "planned"; `{{handoff}}` in a text is `handoff_md`'s sentence."""
    here = "roadmap.html"
    path = f"{CONTENT}/roadmap.json"
    data = json.loads(read_text(path))
    resolve = site.resolver(path, here)
    parts = []
    toc = []
    known = {k for k, _ in ROADMAP_STATUS}
    for item in data["items"]:
        if item["status"] == "handoff":
            item["status"] = "done" if submissions_open(site.config) else "planned"
        item["text"] = item["text"].replace("{{handoff}}", handoff_md(site.config))
        if item["status"] not in known:
            raise BuildError(f"{path}: item {item['title']!r}: unknown status {item['status']!r}")
    for status, label in ROADMAP_STATUS:
        items = [i for i in data["items"] if i["status"] == status]
        if not items:
            continue
        parts.append(f'<h2 id="{status}">{esc(label)} <span class="badge badge-{status} badge-count">'
                     f'{len(items)}</span></h2><ul class="roadmap">')
        for i in items:
            parts.append(f'<li><strong>{md_inline(i["title"], resolve)}</strong>'
                         f'<div>{md_inline(i["text"], resolve)}</div></li>')
        parts.append("</ul>")
        toc.append((status, esc(label)))
    body = (page.page_head(title_html="Roadmap", lead_html=site.render_md(data["intro"], source=path, here=here).html)
            + page.doc("\n".join(parts), toc))
    site.page(here, "Roadmap", body, active=here, description="What svGolf has, and what comes next.")


REFUSALS_CONTENT = f"{CONTENT}/refusals.json"    # the Refusals page's cards (its `_comment` says what they hold)

# a register row's state, in words (the register's categories: docs/sv-refusals.json `categories`)
REFUSAL_STATE = {"refused-now": "Refused; no change is planned.",
                 "later": "May be allowed later. What has to exist first:",
                 "never": "Will not be allowed",
                 "refused-pending": "Refused; a decided change is on its way."}
# what a card says when all its rows share a state that a player would plan around (none for `refused-now`)
REFUSAL_CARD_STATE = {"later": "May be allowed later", "never": "Will not be allowed"}


def refusal_cards(refusals, content):
    """content/refusals.json checked against the register: {row id: register row} of every row the page names.
    A BuildError when a card lacks its title, its refused line or what to write instead, when a card or a group
    names a row the register does not have, or when a row of the register's svGolf half (an aggregate row aside)
    is on no card and in no group's `more`, or named twice: the page stays one view of the register."""
    rows = {e["id"]: e for e in refusals["entries"] + refusals["svgolf"]["entries"]}
    named = []
    for g in content["groups"]:
        for c in g["cards"]:
            if not (c.get("title") and c.get("refused") and (c.get("instead") or c.get("instead_text"))):
                raise BuildError(f"{REFUSALS_CONTENT}: card {c.get('title')!r} needs a title, a refused line "
                                 "and what to write instead (`instead` or `instead_text`)")
            if c.get("lang", "sv") not in ("sv", "lean"):
                raise BuildError(f"{REFUSALS_CONTENT}: card {c['title']!r}: unknown lang {c['lang']!r}")
            if not c.get("rows"):
                raise BuildError(f"{REFUSALS_CONTENT}: card {c['title']!r} names no register row")
            named += c["rows"]
        named += g.get("more", [])
    missing = sorted(set(named) - set(rows))
    if missing:
        raise BuildError(f"{REFUSALS_CONTENT} names rows the refusal register does not have (lifted, or renamed): "
                         f"{missing}")
    twice = sorted({i for i in named if named.count(i) > 1})
    if twice:
        raise BuildError(f"{REFUSALS_CONTENT} names a register row twice: {twice}")
    shown = set(named)
    left = [e["id"] for e in refusals["svgolf"]["entries"] if not e.get("aggregate") and e["id"] not in shown]
    if left:
        raise BuildError(f"the refusal register's svGolf rows {left} are on no card of {REFUSALS_CONTENT} and in no "
                         "group's `more`: add them where a player would look for them")
    return {i: rows[i] for i in shown}


def refusal_row_html(e, svgolf_ids):
    """One register row behind a fold: what is refused, the register's reason, its state in words, its id."""
    ls = e["id"] not in svgolf_ids            # a row of the language tier names its construct by its node kind
    cat = e["category"]
    state = REFUSAL_STATE[cat]
    if cat == "later":
        state += f" {md_inline(e['prerequisite'].rstrip('.'))}."
    elif cat == "never":
        state += f" (principle {code(e['principle'])})." if e.get("principle") else "."
    if e.get("proposed") is True:
        state += " This state is proposed, not yet confirmed."
    tag = code(e["tag"]) if ls else md_inline(e["tag"])
    where = "Language tier row" if ls else "Register row"
    return (f'<div class="refusal-row"><p><strong>{tag}</strong></p><p>{md_inline(e["why"])}</p>'
            f'<p class="small muted">{state} {where} {code(e["id"])}.</p></div>')


def refusal_card_html(c, rows, svgolf_ids, ids):
    lang = c.get("lang", "sv")
    slug = "r-" + (re.sub(r"[^a-z0-9]+", "-", c["title"].lower()).strip("-"))
    while slug in ids:
        slug += "-2"
    ids.add(slug)
    instead = (page.code_block(c["instead"].rstrip(), lang) if c.get("instead")
               else f'<p class="refusal-instead">{md_inline(c["instead_text"])}</p>')
    cats = {rows[i]["category"] for i in c["rows"]}
    state = ""
    if len(cats) == 1 and next(iter(cats)) in REFUSAL_CARD_STATE:
        cat = next(iter(cats))
        state = f'<p class="refusal-state">{page.badge(REFUSAL_CARD_STATE[cat], f"cat-{cat}")}</p>'
    parts = [f'<div class="refusal-head"><h3 class="refusal-title" id="{esc(slug)}">{md_inline(c["title"])}</h3>'
             f'{state}</div>',
             '<div class="refusal-pair"><div class="refusal-side"><p class="refusal-label refusal-no">Refused</p>'
             + page.code_block(c["refused"].rstrip(), lang) + "</div>"
             '<div class="refusal-side"><p class="refusal-label refusal-yes">Write instead</p>' + instead + "</div></div>"]
    if c.get("note"):
        parts.append(f'<p class="refusal-note small">{md_inline(c["note"])}</p>')
    parts.append(page.details("Why, in full", "".join(refusal_row_html(rows[i], svgolf_ids) for i in c["rows"]),
                              cls="refusal-more"))
    return f'<article class="refusal">{"".join(parts)}</article>'


def refusals_page(site, refusals):
    """refusals.html: what the checker refuses, as cards (content/refusals.json) that each show a refused line and
    what to write instead, with the refusal register's rows (`refusal_cards`) behind each card's fold. The register
    is the library's docs/sv-refusals.json at the pinned revision; REFUSALS.md is its full rendering."""
    here = "refusals.html"
    content = json.loads(read_text(REFUSALS_CONTENT))
    rows = refusal_cards(refusals, content)
    svgolf_ids = {e["id"] for e in refusals["svgolf"]["entries"]}
    resolve = site.resolver(REFUSALS_CONTENT, here)
    parts, toc, ids = [f'<p class="lead">{md_inline(content["lead"], resolve)}</p>'], [], set()
    for g in content["groups"]:
        gid = f"group-{g['id']}"
        toc.append((gid, md_inline(g["title"])))
        sec = [f'<h2 id="{esc(gid)}">{md_inline(g["title"])} <a class="anchor" href="#{esc(gid)}" '
               f'aria-label="link to this section">#</a></h2>', f'<p>{md_inline(g["lead"], resolve)}</p>']
        if g["cards"]:
            sec.append('<div class="refusal-grid">'
                       + "".join(refusal_card_html(c, rows, svgolf_ids, ids) for c in g["cards"]) + "</div>")
        if g.get("more"):
            what = "Also refused here" if g["cards"] else "What is refused here"
            sec.append(page.details(f"{what} ({len(g['more'])})",
                                    "".join(refusal_row_html(rows[i], svgolf_ids) for i in g["more"]),
                                    cls="refusal-more refusal-group-more"))
        parts.append(f'<section class="refusal-group">{"".join(sec)}</section>')
    lib = site.config["library"]
    items = []
    for x in content["more_reading"]:
        text = esc(x["text"])
        if "site" in x:
            href = rel_link(here, x["site"])
        elif "library" in x:
            href = f"{lib['url'].rstrip('/')}/blob/HEAD/{x['library']}"
        else:
            href = repo_link(site.config.get("repo_url"), x["repo"])
            if href is None:
                site.unlinked.add(x["repo"])
        items.append(f"<li>{page.link(href, text) if href else text}</li>")
    parts.append('<h2 id="more">Where to read more</h2><ul>' + "".join(items) + "</ul>")
    toc.append(("more", "Where to read more"))
    body = (page.page_head(title_html="What the checker refuses, and what you can write",
                           sub_html=f"Each card is checked against the refusal register of "
                                    f"{md_inline(library_md(site.config))} at the revision svGolf uses: a refusal that "
                                    "is lifted there leaves this page too.")
            + page.doc("\n".join(parts), toc, wide=True))
    site.page(here, "Refusals", body, active=here,
              description="What the svGolf checker refuses, and what to write instead.")


# ---------------------------------------------------------------------------
# machine-readable outputs
# ---------------------------------------------------------------------------

def task_summary(t):
    best, best_time = t.best()
    par = t.par["score"] if t.par else None
    pm = (par_design(t) or {}).get("m") or {}
    return {"name": t.name, "title": t.title, "subtitle": t.subtitle, "kind": t.kind, "status": t.task.get("status"),
            "listing": t.listing, "ranked": not t.preview, "preview_note": t.preview_note,
            "scoring_point": t.point, "page": t.page, "data": f"data/tasks/{t.name}.json",
            "input_drive": t.drive, "ranked_axes": list(lb.RANKED_AXES),
            "par": None if not par else {"design": t.par["stem"], "area_um2": pm.get("area_um2"),
                                         "time_ps": pm.get("time_ps"), "area_mge": par["area_mge"],
                                         "depth": par["depth"]},
            "best": None if not best else {"record_hash": best["record_hash"], "area_e4um2": best["area_e4um2"],
                                           "time_ps": best["time_ps"], "best_time_ps": best_time,
                                           "area_mge": best["area_mge"], "depth": best["depth"]},
            "records": len(t.records), "submissions": len(t.player_records), "solvers": t.solvers(),
            "score": {k: v for k, v in headline(t).items() if not k.endswith("_design")} | {"unit_ascii": combined.UNIT_ASCII,
                                                                 "definition": "sky130 area (um^2) x time (ns)"},
            COURSE2: course2_summary(t)}


def course2_summary(t):
    """The routed course of a task for data/site.json (decided 2026-11-11/12; sky130 is the default and the rest of
    the summary): par, the best record and the headline as the selector's second course shows them, where its results
    are, and the designs not placed and routed yet."""
    with t.view(COURSE2):
        best, best_time = t.best()                # the routed board's ranking[0], as task_summary's sky130 `best`
        par = t.par["score"] if t.par else None
        pm = (par_design(t) or {}).get("m") or {}
        return {"ranked_axes": list(lb.ASAP7PNR_RANKED_AXES), "results": f"leaderboard/asap7pnr/{t.name}.json",
                "cells_only_columns": f"leaderboard/asap7/{t.name}.json",
                "not_routed": sorted(r["record_hash"] for r in t.board["unranked"]),
                "input_drive": (t.a7_table or {}).get("identity", {}).get("input_drive"),
                "par": None if not par else {"design": t.par["stem"], "area_um2": pm.get("area_um2"),
                                             "time_ps": pm.get("time_ps"), "area_mge": par["area_mge"],
                                             "depth": par["depth"]},
                "best": None if not best else {"record_hash": best["record_hash"], "area_e5um2": best["area_e5um2"],
                                               "time_ps": best["time_ps"], "best_time_ps": best_time,
                                               "area_mge": best["area_mge"], "depth": best["depth"]},
                "score": {k: v for k, v in headline(t).items() if not k.endswith("_design")}
                         | {"unit_ascii": combined.UNIT_ASCII,
                            "definition": "ASAP7 area (um^2) x time (ns), placed and routed"}}


def task_data(t, reference_player):
    keep = ("name", "title", "status", "kind", "top", "parameters", "ports", "statement", "banlist", "scoring",
            "allowed_axioms", "time_limit_s")
    return {"schema": SCHEMA, "task": without_comment_keys({k: t.task[k] for k in keep if k in t.task}),
            "display": {"title": t.title, "subtitle": t.subtitle}, "listing": t.listing,
            "ranked": not t.preview, "preview_note": t.preview_note,
            "reference_player": reference_player,
            "board": None if t.preview else t.full_board, "submissions_board": None if t.preview else t.board,
            COURSE2: None if t.preview else {
                "board": t.states[COURSE2]["full_board"], "submissions_board": t.states[COURSE2]["board"],
                "par": (t.states[COURSE2]["par"] or {}).get("stem"), "results": f"leaderboard/asap7pnr/{t.name}.json"},
            "references": [{k: r[k] for k in ("stem", "sv", "lean", "sha256", "score", "same_design_as",
                                              "proof_lines", "tactics", "record_hash", "description")}
                           | {"par": t.par is r} for r in t.refs],
            "baselines": [{k: b[k] for k in ("stem", "sv", "lean", "banned", "score", "description")} for b in t.baselines],
            "rejected": [{k: r[k] for k in ("kind", "stem", "stage", "sv", "description")} for r in t.rejects],
            "spec": {"file": t.spec, "closure": [{"module": m, "file": p} for m, p in t.closure]},
            "properties": None if not t.props else {
                "file": t.props.file, "theorem": t.props.theorem.decl, "page": properties_page(t),
                "properties": [{"name": p.name, "decl": p.decl, "file": p.file, "line": p.line, "kind": p.kind,
                                "text": p.text} for p in t.props.properties],
                "definitions": [{"name": d.name, "decl": d.decl, "file": d.file, "line": d.line, "text": d.text}
                                for d in t.props.definitions]}}


def llms_txt(site, tasks):
    repo_url = site.config.get("repo_url")
    v = prerequisites(site)
    if submissions_open(site.config):
        how = ("Records are made locally with leaderboard/leaderboard.py add (written to leaderboard/data/<task>/, the "
               f"directory a pull request adds). {HANDOFF_MD} The public repository is {repo_url}; the command is "
               "python3.12 leaderboard/leaderboard.py submit --task <task> --record HASH (--dry-run prints its steps "
               f"first). {NEWER_VERSION_MD}")
    elif repo_url:
        how = ("Records are made locally with leaderboard/leaderboard.py (written to leaderboard/data/<task>/). "
               + HANDOFF_NONE_MD)
    else:
        how = ("Public submissions open when the svGolf repository is published; until then, records are made "
               "locally with leaderboard/leaderboard.py (written to leaderboard/data/<task>/).")
    # decided 2026-11-13 (the owner's UI feedback item 3): every golfer and agent is asked for a writeup
    how += (f" {writeup_ask(site.config)} A good writeup reads like a competition write-up post: the approach, the key insight, the "
            "numbers, the proof strategy and the dead ends (rules.html#" + WRITEUPS_ANCHOR + ").")
    clone = []
    if repo_url:
        top = posixpath.basename(repo_url.rstrip("/"))
        top = top[:-len(".git")] if top.endswith(".git") else top
        clone = [f"git clone {repo_url}", f"cd {top}" + ("/svgolf" if LAYOUT == "inside" else "")]
    example = next((t for t in tasks if t.name == "add"), tasks[0] if tasks else None)
    goal_const = example.task["statement"]["constant"] if example else "<the task's statement constant>"
    clocked = next((t for t in tasks if metrics.is_clocked(t.task)), None)     # a listed clocked task, if any
    latency_tasks = [t for t in tasks if metrics.has_latency(t.task)]           # whose Goal takes the latency
    clocked_lines = ([f"# a clocked task ({clocked.name}) is weighed through the clocked flow, its time the period:",
                      f"# python3.12 score/ppa.py solution.sv --task tasks/{clocked.name} --seq --path"]
                     if clocked else [])
    # check.py refuses an --unproved run of a latency kind without --latency (a usage error, exit 2)
    lat_ex = next((t for t in latency_tasks if unproved_latency(t).isdigit()),
                  latency_tasks[0] if latency_tasks else None)
    latency_lines = ([f"# on a task with a latency ({', '.join(t.name for t in latency_tasks)}), --unproved needs --latency n, "
                      "the cycles you mean to claim (the n of your `-- svgolf-latency: n` line; check.py refuses the run "
                      f"without it), e.g. par's on {lat_ex.name}:",
                      f"# python3.12 check.py tasks/{lat_ex.name} solution.sv --unproved --latency {unproved_latency(lat_ex)}"]
                     if lat_ex else [])
    lines = ["# svGolf", "",
             f"> {site_headline(site.config)[0]} A competition for SystemVerilog hardware: write a "
             + (f"circuit (combinational, or clocked on a clocked task such as `{clocked.name}`)" if clocked else
                "combinational circuit")
             + f", prove in Lean 4 with {site.config['library']['name']} ({site.config['library']['url']}) that it "
             "meets a task's trusted statement, and get scored by "
             "a pinned flow. The one ranked number is area x time on the sky130 cell library (flow A0'): the cell "
             "area in um^2 (flip-flops included) times the critical-path delay (on a clocked task, the "
             "register-to-register clock period, times the latency in cycles where the task has one), in um2*ns, "
             "lower is better. Par, Record and Under par use "
             "it; to beat par is to be accepted with a smaller area x time than the task's par design, the simplest "
             "algorithm, proved by the maintainers. "
             "The Pareto front of area and time, area in NAND2 gate equivalents (GE), depth in gates and the other "
             "flows are exploration columns. [Reproduce a score](reproduce.html) says how to get the same numbers. "
             "sky130 is the default course, and its score counts the cells only: no wires, no place and route. The "
             "second course is ASAP7 placed and routed: each design's ASAP7 netlist placed and routed by "
             "OpenROAD-flow-scripts, one run per design, the wires extracted from the layout (leaderboard.py board "
             "--pdk asap7pnr; data/site.json `asap7pnr`; leaderboard/asap7pnr/<task>.json; [the rules](rules.html#"
             + ASAP7PNR_ANCHOR + ") say how); a record not routed yet has no score there.",
             "",
             # what a task page's note and the rules define (2026-11-11), linked as the page links it
             f"Par, record and under par, the clock period and the score chart: rules.html#{TASK_PAGE_NUMBERS}.",
             "",
             f"All paths below are relative to this file. There is no submission server. {how} Par, the bar to "
             f"beat, is a task's par design, the simplest algorithm (one design per task); the records of "
             f"{site.config['reference_player']} are par's, not entries, and every other design is an entry. "
             "[llms-full.txt](llms-full.txt) is the whole proving guide in plain text.", "",
             "## Step 0, once per machine", "",
             f"svGolf runs on macOS and Linux (Linux: bubblewrap, `bwrap`, for the sandbox); Windows is not supported. "
             f"Install elan (it installs the Lean toolchain that lean-toolchain pins, {v['lean']}), Verilator 5, a "
             "C++ compiler and make (the post-synthesis check compiles Verilator's model of the netlist) and Python "
             "3.12" + ("; to hand a record in, git and gh, logged in" if submissions_open(site.config) else "")
             + f". Yosys {v['yosys']} is not installed by hand: requirements.txt installs the rating build, YoWASP's "
             "WebAssembly Yosys, the same program on macOS and Linux, so the numbers you make are the board's, byte "
             f"for byte; `{rating_build()['yosys']['self_check']}` prints its module's sha256 "
             f"({rating_build()['yosys']['sha256']}) and version line. Then:", "",
             "```bash", *clone,
             "python3.12 -m venv .venv && . .venv/bin/activate   # where pip refuses a system-managed Python",
             "python3.12 -m pip install -r requirements.txt   # " + v["pyslang"] + " and the rating build of Yosys",
             "lake build                                      # the trusted Lean and the checker's evaluator",
             "python3.12 score/ppa.py --fetch-liberty         # the pinned sky130 liberty, checked by its hash",
             "```", "",
             f"`lake build` takes {lake_build_cost(site.config)}.", "",
             "## The commands (task `add`; any task: tasks/<name>)", "",
             "```bash",
             "# the golfing inner loop: the ranked area and delay in about 2 s, no Lean (--path: the critical path)",
             "python3.12 score/ppa.py solution.sv --task tasks/add --no-mapped --path",
             "# ... then request the routed ASAP7 course when a routed result is available",
             *clocked_lines,
             "# 1. no proof needed: every stage but the proof; never accepts; exits 0 when every stage passed",
             "python3.12 check.py tasks/add solution.sv --unproved",
             *latency_lines,
             "# 2. the real check: prints \"accepted\": true; its post-synthesis check is LIGHT by default (a subset "
             "of the vectors, for local feedback), so stderr also says \"accepted, but the check was INCOMPLETE ... "
             "leaderboard.py add runs the full check itself\": expected, step 3 is that command",
             "python3.12 check.py tasks/add solution.sv Solution.lean",
             "# 3. record it (the whole check again, full mode, OS sandbox); --data-dir DIR for a private trial",
             "python3.12 leaderboard/leaderboard.py add --task add --player YOUR_HANDLE --assisted-by \"TOOL OR MODEL\" "
             "--sv solution.sv --lean Solution.lean",
             "```", "",
             "score/ppa.py runs the source gate and the pinned flow and prints ppa.area_um2_sky130 and "
             "ppa.delay_ps_sky130 (their product is the ranked number). It does not check the banlist, the 4-state "
             "rules, whether ls-sv can read the design, the post-synthesis simulation or the task's function, and "
             "needs no proof: step 1 must still pass before you prove. Every run of check.py that reaches its ppa "
             "stage ends its stderr with the ranked headline `ranked (sky130 A0'): <area> um^2 x <delay> ps = <axt> "
             "um2*ns; par <par axt> (<par ref>)` (a clocked task: `<area> um^2 x <n> cycles x <period> ps = <axt> "
             "um2*ns; ...`), or `ranked: liberty missing, run python3.12 score/ppa.py --fetch-liberty`.", "",
             "## The Lean contract", "",
             "A submission is two files, here solution.sv (the task's exact module header) and Solution.lean; names "
             "and paths are free. The checker extracts the .sv itself and generates the trusted module "
             "Submission.Design:", "",
             "```lean",
             *design_module(example).rstrip("\n").split("\n"),
             "```", "",
             "Solution.lean must `import Submission.Design` and, inside `namespace Submission`, prove "
             "`theorem solution : Goal` (that is `theorem Submission.solution : Submission.Goal`); Goal unfolds to "
             f"the task's statement of the design, `{goal_const} Submission.design.sem` for add. The module name, "
             "the import and the theorem are fixed. "
             + (f"On a task with a latency ({and_list([f'`{t.name}`' for t in latency_tasks])}), Goal takes the "
                "solution's latency: Solution.lean also defines `lat` (cycles, one Nat per parameter, in the task's "
                "order), proves `theorem solution : Goal lat`, which unfolds to the statement of `design.sem lat` and "
                "`lat <scoring point> = n`, and declares that n in exactly one line `-- svgolf-latency: n`; the "
                "score's time is n times the clock period. " if latency_tasks else "")
             + "Allowed imports: Init, Std, Lean, LeanModels.Sv.*, SvGolf.*, "
             "tasks.*, and Mathlib with its packages; axioms: the task's allowed_axioms (normally propext, "
             "Classical.choice, Quot.sound); no sorry, native_decide or bv_decide. Every task ships a complete "
             "reference pair under tasks/<name>/reference/.", "",
             # decided 2026-11-25 (the owner: "put this in the rules the agents read and follow"): the rules for a
             # record, which add, submit and the pull request's check enforce, where a record can be handed in
             *([f"## The rules for a record (the check enforces them; rules.html#{RULES_ANCHOR})", "",
                *[f"- {r}" for r in RECORD_RULES], ""] if submissions_open(site.config) else []),
             "## Pages", "",
             "- [Tasks and scorecard](index.html)",
             f"- [The latest submissions: every record on every task, newest first]({LATEST_PAGE})",
             "- [The tutorial: your first submission, step by step](tasks/_example/index.html#first-submission)",
             "- [Rules, checker stages, scoring, leaderboard](rules.html)",
             "- [Reproduce a score: the pinned tools, files and commands](reproduce.html)",
             "- [How to prove a task](proving.html) ([plain text](llms-full.txt))",
             # 2026-11-13: the lemmas the libraries already have, by area, so an agent looks there before it re-proves one
             f"- [What the libraries already give you, by area](proving.html#{proving_anchor(LIBRARY_SECTION_NO)})",
             "- [Everything the checker refuses](refusals.html)",
             "- [Roadmap](roadmap.html)",
             "- [About svGolf](about.html)", "",
             "## Tasks", ""]
    for t in tasks:
        s = task_summary(t)
        sc = s["score"]
        par = f"par {s['par']['design']} (no sky130 weighing yet)" if s["par"] else "no par"
        if sc["par"] is not None:
            pp = s["par"]
            par = (f"par {combined.fmt(sc['par']).replace(chr(0x202f), ' ')} {combined.UNIT_ASCII} ({sc['par_name']}: "
                   f"{pp['area_um2']} um^2, {pp['time_ps']} ps), record "
                   f"{combined.fmt(sc['record']).replace(chr(0x202f), ' ')} {combined.UNIT_ASCII}")
        b = s["best"]
        best = (f"best submission {lb.fmt_um2(b['area_e4um2'])} um^2, {b['time_ps']} ps" if b else "no submissions yet")
        statement = (f" The statement as named properties: [{properties_page(t)}]({properties_page(t)})."
                     if t.props else "")
        if t.preview:
            par, best = ("a preview, not ranked (" + t.preview_note[:1].lower() + t.preview_note[1:].rstrip(".") + ")",
                         "no par, no board")
        clocked_note = ((" Clocked: weigh it with `score/ppa.py --seq`; its time is the register-to-register clock "
                         "period" + (", times its latency in cycles (the solution's `-- svgolf-latency: n` line); "
                                     f"`check.py --unproved` needs `--latency n` on it (par's n: "
                                     f"{unproved_latency(t)})." if metrics.has_latency(t.task) else
                                     ", one decision per cycle.")) if metrics.is_clocked(t.task) else "")
        lines.append(f"- [{t.title}]({t.page}) (`{t.name}`): {t.subtitle}{clocked_note} Scored at {point_text(t.point)}; "
                     f"{par}; {best}. Statement: `{t.task['statement']['constant']}`. Data: "
                     f"[{s['data']}]({s['data']}).{statement}")
    lines += ["", "## Data", "",
              "- [data/site.json](data/site.json): every task's par, best submission and counts",
              "- data/tasks/<task>.json: leaderboard.py's board of every record (`board`), the players' board "
              "(`submissions_board`), references, baselines, rejected designs, the statement's import closure "
              "and its properties (`properties`: each one's Lean declaration, file, line and plain-English text)", ""]
    return "\n".join(lines)


def llms_full_txt(site):
    """The proving guide (PROVING.md, config.json's redactions applied) as one plain-text file, for a reader
    that cannot take the whole of proving.html at once."""
    cfg = site.config["pages"]["proving"]
    text = omit_sections(site.doc_text(cfg["source"]), site.config.get("omit", {}).get(cfg["source"], []))
    return ("# svGolf: the proving guide, in plain text\n\n"
            "> The Markdown source of proving.html. The site's index for agents is llms.txt.\n\n" + text)


def machine_outputs(site, tasks):
    site.add("data/site.json", json_text({"schema": SCHEMA, "revision": site.revision, "flow": site.flow,
                                          "reference_player": site.config["reference_player"],
                                          "tasks": [task_summary(t) for t in tasks]}))
    for t in tasks:
        site.add(f"data/tasks/{t.name}.json", json_text(task_data(t, site.config["reference_player"])))
    site.add("llms.txt", llms_txt(site, tasks))
    site.add("llms-full.txt", llms_full_txt(site))


# ---------------------------------------------------------------------------
# guards: links and the denylist
# ---------------------------------------------------------------------------

class _Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids, self.refs = set(), []

    def handle_starttag(self, tag, attrs):
        if tag == "base":                  # the 404 page's: where its relative addresses resolve from
            self.base = dict(attrs).get("href")
            return
        for k, v in attrs:
            if k == "id" and v:
                self.ids.add(v)
            if k in ("href", "src") and v is not None:
                self.refs.append(v)


def check_links(files):
    """Every relative href/src of every page names an output file, and every
    #fragment an id on the target page."""
    parsed = {}
    for path, data in files.items():
        if path.endswith(".html"):
            p = _Links()
            p.feed(data.decode("utf-8"))
            parsed[path] = p
    errors = []
    for path, p in sorted(parsed.items()):
        if getattr(p, "base", None) is not None and "/" in path:
            errors.append(f"{path}: a <base> on a page below the root (its links are checked from its own directory)")
        for ref in p.refs:
            if re.match(r"^[a-z][a-z0-9+.-]*:", ref):
                continue
            if ref.startswith("/"):
                errors.append(f"{path}: absolute link {ref!r} (the site must work from any directory)")
                continue
            target, _, frag = ref.partition("#")
            dest = posixpath.normpath(posixpath.join(posixpath.dirname(path), target)) if target else path
            if dest not in files:
                errors.append(f"{path}: link {ref!r}: no such output file {dest}")
            elif frag and (dest not in parsed or frag not in parsed[dest].ids):
                errors.append(f"{path}: link {ref!r}: no id {frag!r} in {dest}")
    return errors


VERBATIM_BLOCK = re.compile(r'<pre\b[^>]*\sdata-src="[^"]*"[^>]*>.*?</pre>', re.S)


def site_text(path, data, copies=(), player_text=()):
    """The site's own text in the output file `path`, or None for a repository
    file offered byte for byte (`copies`). A page loses its `<pre data-src>`
    blocks (each reproduces a repository file, which the tests compare byte for
    byte), and every file loses what players wrote in their records (handle,
    assisted_by, notes: a player may name any tool), in each escaping."""
    if path in copies:
        return None
    text = data.decode("utf-8", errors="replace")
    if path.endswith(".html"):
        text = VERBATIM_BLOCK.sub("", text)
    for s in sorted(player_text, key=lambda x: (-len(x), x)):
        if s:
            for form in sorted({s, esc(s), json.dumps(s, ensure_ascii=False)[1:-1]}):
                text = text.replace(form, "")
    return text


def check_denylist(files, denylist, *, copies=(), player_text=()):
    """The output against config.json's `denylist`, case-insensitively. A plain
    string must occur nowhere, repository files offered byte for byte included.
    An object `{"text": ..., "scope": "site-text", "allow": {page: reason}}` is
    an internal marker (a person's name, a work-package code, a review round):
    it must not occur in the site's own text (`site_text`) of any file but the
    pages its `allow` names, and each of those must still contain it (else the
    allowance is stale)."""
    hits = []
    plain, markers = [], []
    for e in denylist:
        if isinstance(e, str):
            plain.append(e)
        elif isinstance(e, dict) and e.get("scope") == "site-text" and e.get("text"):
            markers.append(e)
        else:
            raise BuildError(f"config.json denylist: {e!r} is neither a string nor "
                             '{"text": ..., "scope": "site-text"}')
    for path, data in sorted(files.items()):
        text = data.decode("utf-8", errors="replace").lower()
        hits += [f"{path}: contains the denylisted {w!r}" for w in plain if w.lower() in text]
        own = site_text(path, data, copies, player_text) if markers else None
        if own is None:
            continue
        own = own.lower()
        for m in markers:
            found = m["text"].lower() in own
            if found and path not in m.get("allow", {}):
                hits.append(f"{path}: contains the internal marker {m['text']!r} (denylist, scope site-text)")
            elif not found and path in m.get("allow", {}):
                hits.append(f"{path}: config.json allows the internal marker {m['text']!r} here, but it no longer "
                            "occurs: drop the allowance")
    for m in markers:
        for path in sorted(set(m.get("allow", {})) - set(files)):
            hits.append(f"config.json allows the internal marker {m['text']!r} on {path}, which is not in the output")
    return hits


# ---------------------------------------------------------------------------
# the build
# ---------------------------------------------------------------------------

def load_config():
    with open(os.path.join(SITE, "config.json"), encoding="utf-8") as fh:
        return json.load(fh)


def load_denylist(path):
    """Extra denylist entries (config.json's format: a JSON list) from a file kept outside the
    repository, for the markers a public configuration must not spell out."""
    try:
        with open(path, encoding="utf-8") as fh:
            extra = json.load(fh)
    except (OSError, ValueError) as e:
        raise BuildError(f"--denylist {path}: {e}")
    if not isinstance(extra, list):
        raise BuildError(f"--denylist {path}: not a JSON list")
    return extra


# ---------------------------------------------------------------------------
# formulas: KaTeX's stylesheet and fonts (decided 2026-11-30; site/texmath.py)
# ---------------------------------------------------------------------------

MATH_MARK = '<span class="katex">'      # in texmath's output of every formula; no other text of a page holds it (a
                                         # writeup's or a document's `<` is escaped, and their spans' class is muted)
MATH_DIR = "katex"                       # where the stylesheet, the fonts and their licences are published
MATH_CSS = f"{MATH_DIR}/katex.css"
MATH_VENDOR = "svgolf/site/vendor/katex"
_FONT_FALLBACKS = re.compile(r',url\(fonts/(KaTeX_[A-Za-z0-9-]+)\.woff\) format\("woff"\),'
                             r'url\(fonts/\1\.ttf\) format\("truetype"\)')


def math_assets(site):
    """KaTeX's stylesheet and fonts, published when a page holds a formula (`site.math_pages`, which link the
    stylesheet: `Site.page`): katex/katex.css, the vendored katex.min.css without its woff and ttf fallbacks (only
    the woff2 fonts are vendored: every browser the site serves reads them), katex/fonts/*.woff2 byte for byte, and
    beside them KaTeX's licence (katex/LICENSE) and the fonts' (katex/fonts/OFL.txt). Every vendored file is checked
    against its sha256 in site/vendor/katex/VENDOR.json first, and every url() of the stylesheet must name a font
    published here. Nothing is published when no page holds a formula."""
    if not site.math_pages:
        return
    try:
        files = texmath.vendored()["files"]
    except texmath.ToolError as e:
        raise BuildError(str(e)) from None
    css, n = _FONT_FALLBACKS.subn("", read_text(f"{MATH_VENDOR}/katex.min.css"))
    urls = re.findall(r"url\(([^)]*)\)", css)
    if n != css.count("@font-face") or any(not re.fullmatch(r"fonts/KaTeX_[A-Za-z0-9-]+\.woff2", u)
                                           or u not in files for u in urls):
        raise BuildError(f"{MATH_VENDOR}/katex.min.css: its fonts are not the vendored woff2 files with a woff and a "
                         "ttf fallback each (a new KaTeX? build.py math_assets)")
    site.add(MATH_CSS, css)
    for u in sorted(set(urls)):
        site.copy(f"{MATH_DIR}/{u}", f"{MATH_VENDOR}/{u}")
    site.copy(f"{MATH_DIR}/LICENSE", f"{MATH_VENDOR}/LICENSE")
    site.copy(f"{MATH_DIR}/fonts/OFL.txt", f"{MATH_VENDOR}/fonts/OFL.txt")
    used = texmath.used()
    if used:
        site.notes.append(f"formulas on {len(site.math_pages)} pages, typeset by KaTeX {used[0]} under node {used[1]}")


def build_site(*, offline=False, strict=False, revision=None, config=None, denylist=()):
    """Build the whole site in memory. Returns the Site (its `files` are the
    output tree). Raises BuildError. `denylist`: entries added to config.json's."""
    config = dict(config or load_config())
    config["denylist"] = list(config.get("denylist") or []) + list(denylist)
    site = Site(config, strict=strict, revision=revision)
    refusals = json.loads(site.doc_text(site.config["refusals_json"]))
    site.stages = [s["id"] for s in refusals["svgolf"]["stages"]]
    tasks = collect(site, offline)
    site.provenance = provenance(site, tasks)
    ge_tables = load_ge_tables()
    site.add("style.css", read_bytes("svgolf/site/style.css"))
    site.add("site.js", read_bytes("svgolf/site/site.js"))
    site.add("charts.js", read_bytes("svgolf/site/charts.js"))
    site.add("pdk.js", read_bytes("svgolf/site/pdk.js"))
    site.add("favicon.svg", pixelart.favicon_svg())
    site.add("favicon-32.png", pixelart.favicon_png())
    site.add(PREVIEW_IMAGE, pixelart.preview_png())
    home_page(site, tasks)
    latest_page(site, tasks)
    for t in tasks:
        task_page(site, t)
        for rec in t.records:
            record_page(site, t, rec, ge_tables)
        for ref in t.refs:
            if not ref["record_hash"] and not t.preview:      # a preview has no detail pages (reference_page)
                reference_detail_page(site, t, ref, ge_tables)
        for b in t.baselines:
            if b["score"] and not t.preview:                  # a baseline with a score at the scoring point: its page
                baseline_detail_page(site, t, b, ge_tables)
        licence_texts(site, t)
    for t in site.explore_tasks:
        explorepage.task_page(site, lbx, t, rel_link, read_text, BuildError, course=EXPLORE_COURSE,
                              charts=types.SimpleNamespace(score_slot=score_slot, scale_toggle=scale_toggle,
                                                           legend_html=legend_html, as_of=as_of,
                                                           yosys=lambda: rating_build()["yosys"]["version"],
                                                           rating_anchor=RATING_BUILD_ANCHOR,
                                                           figures=lambda t_, here, designs: task_figures_html(
                                                               site, t_, here, designs=designs)))
        for e in t.board["entries"]:          # every entry's page, par's too: the record page's generator
            entry_page(site, t, e)
    trusted_pages(site, tasks)
    rules_page(site, refusals, tasks)
    reproduce_page(site, tasks)
    doc_page(site, "proving", "proving.html", "Proving")
    refusals_page(site, refusals)
    roadmap_page(site)
    content_page(site, "about.md", "about.html", "About",
                 description="What svGolf asks of a design, why its statements are written as they are, and how it "
                             "differs from zk.golf.")
    not_found_page(site)
    math_assets(site)
    machine_outputs(site, tasks)
    sitemaps(site)
    errors = check_links(site.files) + check_denylist(site.files, site.config["denylist"], copies=site.copies,
                                                      player_text=site.player_text)
    if strict:
        errors += [f"warning (fatal under --strict): {w}" for w in site.warnings]
    if errors:
        raise BuildError("\n".join(errors))
    return site


def write_tree(files, out):
    """Replace the directory `out` with `files`. A non-empty directory is
    replaced only if an earlier build marked it."""
    if os.path.exists(out):
        if not os.path.isdir(out):
            raise BuildError(f"{out} exists and is not a directory")
        if os.listdir(out) and not os.path.isfile(os.path.join(out, MARKER)):
            raise BuildError(f"{out} is not empty and was not written by this script ({MARKER} is missing): "
                             "refusing to replace it")
        shutil.rmtree(out)
    for path, data in sorted(files.items()):
        dest = os.path.join(out, *path.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as fh:
            fh.write(data)
    with open(os.path.join(out, MARKER), "w", encoding="utf-8") as fh:
        fh.write("Written by svgolf/site/build.py; replaced on every build.\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the svGolf static site (nothing is deployed).")
    ap.add_argument("--out", default=OUT_DEFAULT, help="output directory (default: site/_out, git-ignored)")
    ap.add_argument("--offline", action="store_true",
                    help="skip the check that this machine's Yosys flow matches the pin in tests/expected.json")
    ap.add_argument("--strict", action="store_true", help="make every warning fatal")
    ap.add_argument("--revision", help="a revision label for the footer and data/site.json (e.g. a git hash)")
    ap.add_argument("--denylist", metavar="FILE",
                    help="a JSON list of denylist entries added to config.json's (kept outside the repository)")
    args = ap.parse_args(argv)
    if args.revision is not None and not re.fullmatch(r"[A-Za-z0-9._+-]{1,64}", args.revision):
        ap.error("--revision: 1 to 64 characters of letters, digits and . _ + -")
    try:
        extra = load_denylist(args.denylist) if args.denylist else ()
        site = build_site(offline=args.offline, strict=args.strict, revision=args.revision, denylist=extra)
        write_tree(site.files, args.out)
    except (BuildError, md.MarkdownError, texmath.ToolError) as e:
        print(f"site build FAILED:\n{e}", file=sys.stderr)
        return 1
    for w in site.warnings:
        print(f"warning: {w}", file=sys.stderr)
    for n in site.notes:
        print(f"note: {n}", file=sys.stderr)
    pages = sum(1 for p in site.files if p.endswith(".html"))
    print(f"site: {len(site.files)} files ({pages} pages) in {os.path.relpath(args.out)}; "
          f"{len(site.unlinked)} repository paths "
          + ("linked to the repository" if site.config.get("repo_url") else
             "shown unlinked (no public repository URL yet)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
