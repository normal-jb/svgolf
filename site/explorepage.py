"""The pages of an EXPLORATION task (kind `explore-stream`: a task without a trusted statement yet).

An exploration task has no proved records and no leaderboard: its entries are UNPROVED (leaderboard/explore/<task>.json)
and their scores COMPOSED, and nothing of it appears on a ranked board, in the latest records, in the ranked tasks'
charts or in the machine-readable boards. Its pages are under explore/, not tasks/; the home page lists it in a block
of its own under the ranked tasks' cards, headed "Exploration".

THE TASK PAGE LOOKS LIKE A RANKED TASK'S (decided 2026-11-30, the owner: "I just wanted the task to look the same as
all the other tasks"): build.py `task_page`'s layout, card for card, wherever the data allows, with the words honesty
needs. The head (crumbs, title and id, subtitle, the badges, the numbers box Par / Best entry / Under par, each label
linking its definition), then the Score card through the ranked card's own code path (build.py `score_slot`, handed
in as `charts`: the score of each entry by the date it entered the board, leaderboard/explore/entered.json), then the
two columns: "This task" (the README's sections) on the left; on the right the board as a ranked board's list (rows
by score, par's row in its place, "every column" folded under it), "At a glance" and "Files". Where it differs, and
why, is `DIFFERENCES`. A merge into one generator for both kinds of task is not done (the report of 2026-11-30 says
what it would take).

build.py calls `collect` (the tasks), `home_html` (the home page's block) and `task_page` (the page and the files
it offers). The texts come from the task's README.md; site/content/tasks/<t>.json gives the display title and
subtitle, and which README sections the page shows open (`sections`) or folded (`folded`).

EVERY ENTRY HAS A PAGE, A RECORD PAGE (decided 2026-12-01, the owner, of an entry's page beside a ranked record's: "I
don't understand why the pages look so different compared to the "real" tasks"): explore/<t>/entries/<name>.html,
par's and the maintainers' entries included, is drawn by build.py's record page generator with the exploration flag
(build.py `entry_page`): the head, the Area, Performance and Score cards with the entry's numbers from the board, the
tabs with what exists. A player's entry (2026-11-26; leaderboard/exploreboard.py, "A PLAYER'S ENTRY") shows its
player there, who helped, and its writeup in the Writeup tab, rendered as a record's is (site/writeup.py, through
site/safehtml.py's allowlists). Where it differs from a record's page, and why, is `ENTRY_DIFFERENCES`. This module
renders the writeups (`task_page`, for the titles the board and the charts show) and keeps them on the task
(`ExploreTask.writeups`).

THE COURSE (2026-12-01): an exploration page's numbers are on neither course the header's selector offers (sky130,
ASAP7 placed and routed), so its pages show the one course they are on, `COURSE`, in the selector's place
(page.pdk_fixed); the reader's choice is kept for the ranked pages.

A TASK'S DOCUMENTS (2026-12-02, the owner: the task text "should be a few pages at most"): the README is what a new
player needs, and a task may keep the rest in Markdown files of its own beside it, each a page of its own
(content/tasks/<t>.json `documents`: [{"file": "RULES.md", "label": "The rules"}], drawn by `document_page` at
explore/<t>/<file's stem, lower case>.html), linked from the task page's head; a link of the README or of a document
to one of them, `RULES.md#anchor`, lands on that page. A document's `## Contents` section is for a reader of the file:
the page draws its contents beside the text from its level-2 headings instead.
"""
import html
import json
import os
import posixpath
import re

import md
import page
import writeup

esc = html.escape
code = page.code

COURSE = "ASAP7: not placed and routed yet"    # exploration entries have no routed course result until imported

# Where the task page differs from a ranked task's page (build.py `task_page`), and why (2026-11-30).
DIFFERENCES = (
    ("no task number in the title", "the numbers are the ranked tasks' order on the front page"),
    ("the badge \"exploration: unproved entries\" in place of \"open for submissions\", and \"ASAP7: not placed "
     "and routed yet\"", "honesty: nothing here is proved and no routed result exists yet"),
    ("\"Best entry\" in place of \"Record\" in the numbers box", "honesty: a record is a proved design"),
    ("one course: no sky130 view, no routed ASAP7 view", "the exploration entries have no routed result yet"),
    ("the board is the \"Exploration board\", its rows numbered by score, with \"Not a leaderboard\" under it",
     "honesty: no entry has a proof"),
    ("\"This task\" shows the README's sections, no Statement, Interface and trusted statement, no Proving guide",
     "there is no statement yet"),
    ("no \"How to submit\" card and no \"First submission\" line", "entries are added to the board by its tool, "
     "leaderboard/exploreboard.py, not by a record's pull request"),
    ("no \"Compare the designs\" card", "its explorer reads the ranked metrics (build.py `task_metrics`, "
     "`page_data`); the composed numbers have none yet"),
    ("no Baselines card", "the task has no baselines"),
    ("the header shows the course \"ASAP7: not placed and routed yet\" in the selector's place (2026-12-01)",
     "the numbers are on neither course the selector offers, sky130 or ASAP7 placed and routed"),
)

# Where an entry's page differs from a ranked record's page (build.py `record_page`; both are drawn by its generator,
# build.py `entry_page` with the exploration flag), and why (2026-12-01). Every other part is the record page's.
ENTRY_DIFFERENCES = (
    ("the Source tab opens with the banner that the entry is UNPROVED and checked by simulation, linking what the "
     "check does not show, where a record's says PROVED with the statement", "the task has no statement yet"),
    ("the tab is \"Source\", not \"Source and proof\", and folds the declaration (the cycle formula and the "
     "layout) where a record folds its proof; no \"The proof\" card", "an entry has no proof; its declaration is "
     "the other file it was checked with"),
    ("the badge \"exploration: unproved entries\" and the routed-status placeholder, and the entry's name where a "
     "record's hash sits", "honesty: nothing here is proved and the score is composed; an entry is named, not hashed"),
    ("the cards give the area in mm², the time per job in ms (cycles × period) and the score in mm²·ms",
     "the board's units: the scored job takes milliseconds on millimetres of silicon"),
    ("one course: the header shows \"ASAP7: not placed and routed yet\" in the selector's place, every number once",
     "the numbers are on neither course the selector offers; there is no sky130 weighing and no placed and routed "
     "run of these designs"),
    ("the field is the other players' entries, the rank and the layer the exploration board's (every entry but par)",
     "there are no ranked records; the maintainers' entries are entries of the board, par is its reference"),
    ("Schematics: the machine drawn from the design (the figure its writeup shows) and, when the board keeps it, the "
     "per-module table of its check (`checked.modules`); no schematic of a flat netlist, critical path, cells "
     "histogram or layout, and the tab is left out when there is neither",
     "a design of this size is never flattened: its score is composed module by module, and site/gen_schematics.py's "
     "flat sky130 weighing does not exist for it; the boards made before 2026-12-01 keep no module table"),
    ("Charts: one area-time plot (composed area against time per job) at the one scored size, no other course's "
     "plot and no size selector", "one course and one size are measured"),
    ("Reproduce and verify: the entry's check command and the board's verify, then \"The check\" (its points, the "
     "hierarchy rule, the flow); no `verify --full`, no checker hashes table and no post-synthesis card",
     "an entry is not a record: its row keeps the scored run's facts, not a record's checker block"),
    ("no Writeup tab on par's and the maintainers' entries", "only a player's entry has a writeup"),
    ("the title is the entry's title on the board, and the writeup's own first line is not shown (a record's page is "
     "titled by its writeup's)", "the exploration board and the charts name each entry by the board's title, as a "
     "ranked board names a record by its writeup's; every entry has one, par's and the maintainers' too"),
)


class ExploreTask:
    def __init__(self, name, task, info, board, entered=None):
        self.name, self.task, self.info, self.board = name, task, info, board
        self.entered = entered or {}        # entry name -> the date it entered the board (exploreboard.entered)
        self.dir = f"svgolf/tasks/{name}"
        self.page = f"explore/{name}/index.html"       # (not under tasks/: those are the ranked tasks' pages)
        self.writeups = {}                  # entry name -> (title, body HTML, source path): a player's (`task_page`)
        self.anchors = {}                   # a heading id of a document's page -> that page (`document_page`)
        self.title = info.get("title") or task.get("title", name)
        self.subtitle = info.get("subtitle", "")
        self.number = None


def documents(t, build_error):
    """The task's documents beside its README (content/tasks/<t>.json `documents`, 2026-12-02): [(file, label, page)],
    `file` a Markdown file of the task's directory, `page` where the site shows it. A malformed list fails the
    build."""
    path = f"site/content/tasks/{t.name}.json"
    docs = t.info.get("documents", [])
    out = []
    for d in docs if isinstance(docs, list) else [None]:
        if not (isinstance(d, dict) and set(d) == {"file", "label"}
                and all(isinstance(v, str) and v for v in d.values())
                and re.fullmatch(r"[A-Za-z0-9_-]+\.md", d["file"]) and d["file"] != "README.md"):
            raise build_error(f"{path}: `documents` is a list of {{\"file\": \"<NAME>.md\" (in the task's directory, "
                              "not README.md), \"label\"}}")
        out.append((d["file"], d["label"], f"explore/{t.name}/{d['file'][:-len('.md')].lower()}.html"))
    if len({p for _, _, p in out}) != len(out):
        raise build_error(f"{path}: two `documents` on one page")
    return out


def rule_href(t, anchor):
    """Where the task page links a rule's anchor: on the document's page that holds it (`t.anchors`), else on the task
    page itself."""
    dest = t.anchors.get(anchor)
    return f"{posixpath.relpath(dest, posixpath.dirname(t.page))}#{anchor}" if dest else f"#{anchor}"


def document_page(site, t, rel, label, dest, read_text, course):
    """A task's document as a page of its own (`documents`): the crumbs back to the task, its `# ` title as the page's,
    its level-2 headings as the contents beside the text (its own `## Contents` section left out: the page draws
    them), every heading's id kept in `t.anchors`."""
    src = f"{t.dir}/{rel}"
    text = read_text(src)
    lines = text.split("\n")
    for level, title, start, end in md.split_sections(text):
        if level == 2 and title == "Contents":
            lines[start:end] = [""] * (end - start)        # blanked, so that line numbers in errors stay right
    r = site.render_md("\n".join(lines), source=src, here=dest)
    body, head = r.html, esc(label)
    m = re.match(r"\s*<h1\b[^>]*>(.*?)</h1>", body, re.S)
    if m:
        head = re.sub(r'\s*<a class="anchor"[^>]*>#</a>', "", m.group(1))
        body = body[m.end():]
    for _, _, hid in r.headings:
        t.anchors.setdefault(hid, dest)
    up = posixpath.relpath(t.page, posixpath.dirname(dest))
    top = posixpath.relpath("index.html", posixpath.dirname(dest))
    shown = src[len("svgolf/"):] if src.startswith("svgolf/") else src
    page_head = page.page_head(
        crumbs_html=(f'<a href="{top}"><span class="back" aria-hidden="true">‹</span>Tasks</a> / '
                     f'<a href="{up}">{esc(t.name)}</a> / {esc(label)}'),
        title_html=head, sub_html=f"From {code(shown)} of the repository; the task page says what to build and how to "
                                  f"start: {page.link(up, esc(t.title))}.")
    plain = html.unescape(re.sub(r"<[^>]+>", "", head)).strip()
    site.page(dest, plain, page_head + page.doc(body, [(i, h) for lv, h, i in r.headings if lv == 2]),
              description=f"svGolf exploration task {t.name}: {label.lower()}, from {shown}.", course=course)


def collect(site, lbx, names, tasks_dir, listing, build_error):
    """The exploration tasks config.json `explore_tasks` lists (`listed`), in its order."""
    out = []
    for name in names:
        how = listing.get(name)
        if how is None:
            site.warn(f"exploration task {name} is not in config.json `explore_tasks`: hidden")
            continue
        if how == "hidden":
            continue
        if how != "listed":
            raise build_error(f"config.json `explore_tasks`: {name}: the listing is `listed` or `hidden`, not {how!r}")
        with open(os.path.join(tasks_dir, name, "task.json"), encoding="utf-8") as fh:
            task = json.load(fh)
        info = site.content(f"tasks/{name}.json")
        if info is None:
            raise build_error(f"{name}: an exploration task needs site/content/tasks/{name}.json (title, subtitle, "
                              "sections)")
        bad = lbx.problems(name)
        if bad:
            raise build_error("exploration board: " + "; ".join(bad))
        out.append(ExploreTask(name, task, info, lbx.load(name), lbx.entered(name)))
    return out


def fmt_area(um2):
    return f"{um2 / 1e6:.3f}"


def fmt_int(n):
    return f"{n:,}".replace(",", " ")


def score_spec(t):
    return (t.task.get("explore") or {}).get("score") or {}


def custom_score(t):
    return bool(score_spec(t).get("field"))


def score_label(t):
    return score_spec(t).get("label", "composed score")


def score_unit(t):
    return score_spec(t).get("unit", "mm²·ms per job")


def score_text(lbx, e, t=None):
    if t is not None and custom_score(t):
        return fmt_int(e["score"][score_spec(t)["field"]])
    return f"{lbx.mm2ms(e):.2f}"


def best(lbx, t):
    """The best RANKED entry (an entry marked not ranked is never the best)."""
    rows = lbx.ranked(t.board)
    return rows[0] if rows else None


UNRANKED_MARK = "not ranked"       # an entry that fails a rule the check now enforces (exploreboard `unrank`)


def unranked_mark(lbx, e):
    """` · not ranked (<count> against a bound of <bound>): <why>` for an entry marked not ranked
    (exploreboard.unrank; the numbers when the mark carries them), else empty."""
    u = e.get("unranked")
    if not u:
        return ""
    n = lbx.unranked_count(e)
    return f" · <strong>{UNRANKED_MARK}</strong>{f' ({esc(n)})' if n else ''}: {esc(u['why'])}"


def stale(lbx, t, e):
    """Why entry `e` was checked under an earlier rule than the task's (exploreboard.stale_reason: another memory, or
    another composed score's version), or None: its record stands, and every place that shows it says so
    (`stale_mark`)."""
    sc = t.task.get("scoring") or {}
    return lbx.stale_reason(e, sc.get("memory"), sc.get("version"))


def stale_mark(lbx, t, e):
    """` · checked under the earlier ...` for an entry checked under an earlier rule (`stale`), else empty."""
    why = stale(lbx, t, e)
    return f" · {lbx.STALE_MARKS[why]}" if why else ""


ABC_MARK = "own ABC script"      # an entry that declares its own ABC script (2026-12-02): its board row says so


def abc_mark(lbx, e):
    """` · own ABC script` for an entry scored with its own declared ABC script (exploreboard.abc_script_of), else
    empty: the board, the every-column table and the entry page say which script mapped an entry."""
    return f" · {ABC_MARK}" if lbx.abc_script_of(e) is not None else ""


UNDER_DEVELOPMENT_NOTE = "The rules and scored job may still change; entries may be re-scored."


def development_note(t):
    return ("The rules and all-input probability-bound checker may still change; entries may be re-scored."
            if custom_score(t) else UNDER_DEVELOPMENT_NOTE)


def status_badge(task=None):
    if task and task.get("under_development"):
        return (page.badge("exploration: unproved entries", "draft") + " "
                + page.badge("under development", "draft"))
    return page.badge("exploration: unproved entries", "draft")


def home_html(lbx, tasks, here, rel_link):
    """The home page's block of exploration tasks, under the ranked tasks' cards and apart from them: a heading of
    its own, one sentence, the cards."""
    if not tasks:
        return ""
    cards = "".join(card_html(lbx, t, here, rel_link) for t in tasks)
    return ('<section class="course"><div class="section-head" id="exploration"><h2>Exploration</h2></div>'
            '<p class="small muted">No statement yet, so nothing here is proved: the entries are unproved designs, '
            'checked by simulation, and their scores are composed.</p>'
            f'<ul class="task-cards explore-cards">{cards}</ul></section>')


def card_html(lbx, t, here, rel_link):
    """An exploration task's card: its label says exploration, and its numbers are the plain design's and the best
    entry's composed scores, under names of their own."""
    number = numbers_html(lbx, t)
    return (f'<li class="task-card explore-card"><div class="task-card-top"><span class="task-no">'
            f'<span class="label label-accent task-start">explore</span></span>'
            f'<span class="label">exploration · {code(t.name)}</span></div>'
            f'<h3>{page.link(rel_link(here, t.page), esc(t.title))}</h3>'
            + (f"<p>{esc(t.subtitle)}</p>" if t.subtitle else "")
            + f'<div class="tags">{status_badge(t.task)}</div>'
            + (f'<p class="small muted">{esc(development_note(t))}</p>' if t.task.get("under_development") else "")
            + f'{number}</li>')


def factors(e, t=None):
    """An entry's score as its two factors, as a ranked board writes a score's ('460.4 µm² × 2.60 ns'): its area and
    its time per job, cycles × period ('3.169 mm² × 7.58 ms'; the cycles and the period are in the every-column
    table)."""
    s = e["score"]
    if t is not None and custom_score(t):
        return f"depth {fmt_int(s.get('depth', 0))}"
    return f"{fmt_area(s['area_um2'])} mm² × {s['cycles'] * s['period_ps'] / 1e9:.2f} ms"


def shown(e):
    """What an entry's board row and page show beside its score, not scored (decided 2026-12-02: the weights' port is
    free in the score): (the weights' traffic of the scored job, in words, or None; the time of the small job, in
    words, or None). The traffic is the beats the scored job's second run read, times the beat's 16 E bits, and the
    passes over the job's N x N 16-bit weights that makes; the small job's time is the declared formula at the entry's
    period (task.json `scoring.small_job`, run at the scored point too). An entry made before has neither. A task whose
    memory holds every matrix (gemm2) records `traffic` instead: the bits the scored job's second run moved and the
    times each matrix went through the port."""
    s = e["score"]
    if "votes" in s:
        return None, None
    traffic = small = None
    if isinstance(s.get("weight_beats"), int) and s.get("params") and s.get("job"):
        bits = s["weight_beats"] * (16 << s["params"]["LGE"])
        passes = bits / ((1 << (2 * s["job"]["lgn"])) * 16)
        traffic = f"{bits / 1e9:.2f} Gbit of weights read, {passes:g} pass{'' if passes == 1 else 'es'}"
    tr = s.get("traffic")
    if isinstance(tr, dict) and isinstance(tr.get("bits"), int) and s.get("params") and s.get("job"):
        rows = (1 << (2 * s["job"]["lgn"])) // ((1 << s["params"]["LGE"]) << s["params"].get("LGR", 0))
        vrows = (s["job"]["batch"] << s["job"]["lgn"]) // ((1 << s["params"]["LGE"]) << s["params"].get("LGR", 0))
        rd = tr.get("rows_read") or {}
        times = lambda k, n: f"{k / n:g}" if n else "?"
        traffic = (f"{tr['bits'] / 1e9:.2f} Gbit through the memory: the weights read {times(rd.get('weights', 0), rows)}"
                   f"×, the activations {times(rd.get('activations', 0), vrows)}×, the results written "
                   f"{times(tr.get('rows_written', 0), vrows)}×"
                   + (f" and read {times(rd['results'], vrows)}×" if rd.get("results") else ""))
    sj = s.get("small_job")
    if isinstance(sj, dict) and isinstance(sj.get("time_ps"), int):
        small = f"batch {sj['job']['batch']}: {sj['time_ps'] / 1e6:,.0f} µs"
    return traffic, small


def shown_html(e):
    """What a board row's meta line adds for `shown` (after the date and the marks), else empty: in the meta line,
    which wraps, not under the score, which does not."""
    parts = [x for x in shown(e) if x]
    return "".join(f" · {esc(x)}" for x in parts)


SHOWN_NOTE = ("Beside each score, not scored: the weights the scored job reads (the memory's port is free in the score) "
              "and the time of a job of 16 vectors by the entry's own formula.")
SHOWN_NOTE_TRAFFIC = ("Beside each score, not scored: what the scored job moved through the memory (its bits, and how many "
                      "times it read each matrix and wrote the results: the memory and its traffic are free in the "
                      "score) and the time of a job of 16 vectors by the entry's own formula.")


def under_par(lbx, t):
    """How far the best entry is below par, as a share of par's score (a ranked page's Under par), or None."""
    b, p = best(lbx, t), lbx.par_entry(t.board)
    return 1 - lbx.score_value(b) / lbx.score_value(p) if b and p else None


def pct(share):
    return f"{round(share * 100)}%" if share >= 0 else f"{round(-share * 100)}% over par"


SCORE_TERMS_TEXT = "score-terms-text"      # the Score card's definitions (build.py's id): the numbers' labels link it


def numbers_html(lbx, t, notes=False):
    """The numbers box: a ranked task's three (build.py `big_numbers`), Par, Best entry (a record is proved: the
    honest word) and Under par, in mm²·ms per job; with `notes` (the task page's head) each with its design and its
    factors and each label a link to the Score card's definitions."""
    if not custom_score(t):
        return '<p class="course-placeholder">ASAP7: not placed and routed yet</p>'
    b, p = best(lbx, t), lbx.par_entry(t.board)
    if not b or not p:
        return ""
    href = f"#{SCORE_TERMS_TEXT}" if notes else None
    under = under_par(lbx, t)
    if custom_score(t):
        return page.stats([
            page.Stat("Par", score_text(lbx, p, t), unit=score_unit(t),
                      note=f"{p['name']} · depth {fmt_int(p['score'].get('depth', 0))}" if notes else None,
                      label_href=href),
            page.Stat("Best entry", score_text(lbx, b, t), unit=score_unit(t),
                      note=f"{b['name']} · depth {fmt_int(b['score'].get('depth', 0))}" if notes else None,
                      label_href=href),
            page.Stat("Under par", pct(under), kind="good" if under > 0 else None, label_href=href)])
    who = b.get("player") or b["name"]
    mark = stale_mark(lbx, t, b)
    return page.stats([
        page.Stat("Par", score_text(lbx, p), unit="mm²·ms", note=f"{p['name']} · {factors(p)}" if notes else None,
                  label_href=href),
        page.Stat("Best entry", score_text(lbx, b), unit="mm²·ms",
                  note=f"{who} · {factors(b)}{mark}" if notes else None, label_href=href),
        page.Stat("Under par", pct(under), kind="good" if under > 0 else None, label_href=href)])

def entry_page_path(t, e):
    return f"explore/{t.name}/entries/{e['name']}.html"


def board_html(lbx, t, here, rel_link, writeups=(), site=None, build_error=None):
    """The exploration board as a ranked board is drawn (build.py `leaderboard_html`, page.board): one row per entry
    by composed score, its player (else its name) and its title, the date it entered, the score with its factors and
    the bar; par's row (no number) in its place by score, the first row marked when it beats par; under it, folded as
    a ranked board's "every column", the table of every entry's numbers (`board_table_html`)."""
    if not custom_score(t):
        return '<p class="course-placeholder">ASAP7: not placed and routed yet</p>'
    rows = lbx.ordered(t.board)
    if not rows:
        return "<p>No entry yet.</p>"
    par = lbx.par_entry(t.board)
    worst = max(lbx.score_value(e) for e in rows)
    out, prev, rank, k = [], None, 0, 0
    for e in rows:
        v = lbx.score_value(e)
        when = t.entered.get(e["name"], "")[:10]
        dest = rel_link(here, entry_target(t, e, writeups))
        title = f'<span class="board-title">{esc(e["title"])}</span>'
        if e.get("par"):
            out.append(page.BoardRow("", page.link(dest, code(e["name"])) + title,
                                     f"{page.badge('par', 'par')} the plain design" + (f" · joined {esc(when)}"
                                                                                       if when else "")
                                     + abc_mark(lbx, e) + stale_mark(lbx, t, e) + shown_html(e),
                                     score_text(lbx, e, t), esc(factors(e, t)), v / worst, "par"))
            continue
        name = page.link(dest, esc(e["player"])) if "player" in e else page.link(dest, code(e["name"]))
        if not lbx.is_ranked(e):                          # listed after the ranked rows, with no rank and its reason
            when = esc(when) + abc_mark(lbx, e) + stale_mark(lbx, t, e) + unranked_mark(lbx, e)
            out.append(page.BoardRow("–", name + title, when + shown_html(e), score_text(lbx, e, t), esc(factors(e, t)),
                                     v / worst, None))
            continue
        k += 1
        if v != prev:
            rank, prev = k, v
        lead = "lead" if rank == 1 and par and v < lbx.score_value(par) else None
        when = esc(when) + abc_mark(lbx, e) + stale_mark(lbx, t, e) + shown_html(e)
        out.append(page.BoardRow(rank, name + title, when, score_text(lbx, e, t), esc(factors(e, t)), v / worst, lead))
    said = SHOWN_NOTE_TRAFFIC if any(isinstance(e["score"].get("traffic"), dict) for e in rows) else SHOWN_NOTE
    note = f'<p class="fine" id="shown-note">{esc(said)}</p>' if any(any(shown(e)) for e in rows) else ""
    figures = exploration_figures_data(t, site)
    traffic_note = ""
    if figures is not None:
        traffic_note = ('<p class="fine" id="traffic-note">Compulsory traffic is one read of every weight row, '
                        'one read of every activation row, and one write of every result row for the scored job; '
                        'the traffic ratio is total recorded rows divided by that compulsory count. These are '
                        'exploration figures and do not change the score or ranking. Low-batch numbers were evaluated '
                        "from the entry's declared cycle formula at batch 8 and 16; the checker confirms the formula "
                        'at the scored job and at the drawn jobs.</p>')
    return (page.board(out) + note + par_script_note(lbx, t) + traffic_note
            + low_batch_plot(site, t, build_error)
            + board_table_html(lbx, t, here, rel_link, writeups, site=site))


def par_script_note(lbx, t):
    """Beside "× par", when par declares its own ABC script (2026-12-02: par is scored at the best script a stated
    search finds) while an entry without a declared one is scored at the pinned script: said plainly, with how many
    entries declare one, so that an entry's × par is not read as the whole gap. "" when par declares none."""
    par = lbx.par_entry(t.board)
    if not par or not lbx.abc_script_of(par):
        return ""
    others = [e for e in t.board["entries"] if not e.get("par")]
    own = sum(1 for e in others if lbx.abc_script_of(e))
    who = ("none has yet" if not own else f"{own} of the {len(others)} do" if own > 1 else
           f"1 of the {len(others)} does")
    return (f'<p class="fine" id="par-script">× par: par is scored at its own ABC script, the best a stated search '
            f'found for it; an entry that declares no script is scored at the pinned one. Any entry may declare its '
            f'own (<a href="{esc(rule_href(t, "the-abc-script"))}">the rule</a>); {who}. So an entry\'s × par '
            f'compares a design mapped at the pinned script with par mapped at its best, not the whole gap between the '
            f'two designs.</p>')


def exploration_figures_data(t, site):
    """The derived, unranked exploration figures for a task, keyed by entry name."""
    if t.name != "gemm2" or site is None:
        return None
    data = site.content("figures/gemm2.json")
    if not data:
        return None
    return {e["name"]: e for e in data.get("entries", [])}


def low_batch_plot(site, t, build_error):
    """A small deterministic scatter plot of scored score against the batch-8 score."""
    data = site.content("figures/gemm2.json") if t.name == "gemm2" else None
    if not data:
        return ""
    entries = {e["name"]: e for e in data.get("entries", [])}
    names = {e["name"] for e in t.board["entries"]}
    if set(entries) != names:
        raise (build_error or ValueError)("site/content/figures/gemm2.json does not cover the gemm2 exploration board")
    width, height = 560, 330
    left, top, right, bottom = 62, 18, 18, 48
    plot_w, plot_h = width - left - right, height - top - bottom
    vals = [(entries[e["name"]]["score_mm2_ms"], entries[e["name"]]["batch8"]["area_time_mm2_ms"], e["name"])
            for e in t.board["entries"]]
    lo = min(min(x, y) for x, y, _ in vals)
    hi = max(max(x, y) for x, y, _ in vals)
    pad = (hi - lo) * 0.08 or 1.0
    lo, hi = max(0.0, lo - pad), hi + pad
    def px(v): return left + (v - lo) / (hi - lo) * plot_w
    def py(v): return top + plot_h - (v - lo) / (hi - lo) * plot_h
    ticks = [lo + (hi - lo) * i / 4 for i in range(5)]
    lines = [f'<svg class="exploration-plot" viewBox="0 0 {width} {height}" role="img" '
             f'aria-labelledby="low-batch-title low-batch-desc">',
             '<title id="low-batch-title">Scored score against batch-8 score</title>',
             '<desc id="low-batch-desc">One point per gemm2 entry; lower and farther left is better.</desc>',
             f'<rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" class="plot-bg"/>',
             f'<line x1="{px(lo):.2f}" y1="{py(lo):.2f}" x2="{px(hi):.2f}" y2="{py(hi):.2f}" class="plot-diagonal"/>']
    for v in ticks:
        lines.append(f'<line x1="{left}" y1="{py(v):.2f}" x2="{left + plot_w}" y2="{py(v):.2f}" class="plot-grid"/>')
        lines.append(f'<line x1="{px(v):.2f}" y1="{top}" x2="{px(v):.2f}" y2="{top + plot_h}" class="plot-grid"/>')
        lines.append(f'<text x="{px(v):.2f}" y="{top + plot_h + 18}" class="plot-tick" text-anchor="middle">{v:.1f}</text>')
        lines.append(f'<text x="{left - 8}" y="{py(v) + 4:.2f}" class="plot-tick" text-anchor="end">{v:.1f}</text>')
    for x, y, name in vals:
        lines.append(f'<circle cx="{px(x):.2f}" cy="{py(y):.2f}" r="4" class="plot-point"><title>{esc(name)}: scored {x:.3f}; batch 8 {y:.3f}</title></circle>')
    lines += [f'<text x="{left + plot_w / 2:.1f}" y="{height - 10}" class="plot-label" text-anchor="middle">scored-job score, mm²·ms</text>',
              f'<text x="16" y="{top + plot_h / 2:.1f}" class="plot-label" text-anchor="middle" transform="rotate(-90 16 {top + plot_h / 2:.1f})">batch-8 score, mm²·ms</text>', '</svg>']
    return ('<figure class="exploration-figure" id="low-batch-figure">' + "".join(lines) +
            '<figcaption>Scored-job score against the batch-8 score, one point per entry; the diagonal is equality. '
            'Both are exploration figures, not rankings.</figcaption></figure>')


def board_table_html(lbx, t, here, rel_link, writeups=(), site=None):
    """Every entry with all its numbers, by score, folded under the board (a ranked board's "every column")."""
    if not custom_score(t):
        return ""
    rows = lbx.ordered(t.board)
    par = lbx.par_entry(t.board)
    figures = exploration_figures_data(t, site)
    body = []
    for e in rows:
        s = e["score"]
        rel = f"{lbx.score_value(e) / lbx.score_value(par):.3f}" if par else ""
        name = (page.link(rel_link(here, f"explore/{t.name}/entries/{e['name']}.sv"), code(e["name"]))
                + (" " + page.badge("par", "par") if e.get("par") else ""))
        title = page.link(rel_link(here, entry_page_path(t, e)), esc(e["title"]))
        by = (f" · by {esc(e['player'])}" if "player" in e else "") + abc_mark(lbx, e)
        by += stale_mark(lbx, t, e) + unranked_mark(lbx, e)
        if custom_score(t):
            body.append([f'{name}<br><span class="small muted">{title}{by}</span>',
                         f"<strong>{score_text(lbx, e, t)}</strong>", rel, fmt_int(s["depth"])])
        elif figures is not None:
            f = figures[e["name"]]
            tr = f["traffic"]
            body.append([f'{name}<br><span class="small muted">{title}{by}</span>',
                         f"<strong>{score_text(lbx, e, t)}</strong>", rel, fmt_area(s["area_um2"]),
                         fmt_int(s["cycles"]), fmt_int(s["period_ps"]),
                         fmt_int(f["batch8"]["cycles"]), f'{f["batch8"]["time_ps"] / 1e6:.3f}',
                         f'{f["batch8"]["area_time_mm2_ms"]:.3f}', fmt_int(f["batch16"]["cycles"]),
                         f'{f["batch16"]["time_ps"] / 1e6:.3f}', f'{f["batch16"]["area_time_mm2_ms"]:.3f}',
                         f'{f["geomean_mm2_ms"]:.3f}', fmt_int(sum(tr["rows_read"].values())),
                         fmt_int(tr["rows_written"]), f'{tr["ratio"]:.3f}'])
        else:
            body.append([f'{name}<br><span class="small muted">{title}{by}</span>',
                         f"<strong>{score_text(lbx, e, t)}</strong>", rel, fmt_area(s["area_um2"]), fmt_int(s["cycles"]),
                         fmt_int(s["period_ps"])])
    if custom_score(t):
        return page.details("every column: score, × par, depth", page.table(
            ["entry", f"{score_label(t)}, {score_unit(t)}", "× par", "depth"], body,
            numeric=(1, 2, 3), stack=True))
    if figures is not None:
        return page.details("every column: score and exploration figures", page.table(
            ["entry", "score, mm²·ms per job", "× par", "area, mm²", "cycles per job", "period, ps",
             "batch 8 cycles", "batch 8 time, ms", "batch 8 score", "batch 16 cycles", "batch 16 time, ms",
             "batch 16 score", "geometric mean, exploration", "rows read", "rows written", "traffic / compulsory"],
            body, numeric=tuple(range(1, 16)), stack=True) + par_script_note(lbx, t).replace(' id="par-script"', ""))
    return page.details("every column: score, × par, area, cycles per job, period", page.table(
        ["entry", "score, mm²·ms per job", "× par", "area, mm²", "cycles per job", "period, ps"], body,
        numeric=(1, 2, 3, 4, 5), stack=True) + par_script_note(lbx, t).replace(' id="par-script"', ""))

# -- the score card at the top -------------------------------------------------------------------------------------

SCORE_UNIT = "mm²·ms per job"           # the board's: area x cycles per job x period (exploreboard.mm2ms)


def entry_target(t, e, writeups=()):
    """Where an entry's mark links: its page (every entry has one since 2026-12-01, build.py `entry_page`)."""
    return entry_page_path(t, e)


def score_point(lbx, t, e, here, rel_link, writeups):
    """An entry as a point of the score chart (svgplot.score_chart's points, as build.py's ranked page makes them):
    its composed score in mm²·ms per job against the date it entered the board (`t.entered`). Par is drawn as a ranked
    page draws par's design (`kind` reference), every other entry as an entry; the tooltip's heading names the entry
    (its title and name), the next line its kind (its player, as the board names one) and its date, then its
    numbers."""
    s = e["score"]
    when = t.entered[e["name"]]
    kind = "par" if e.get("par") else (f"entry by {e['player']}" if "player" in e else "entry")
    if custom_score(t):
        tip = [f"{e['title']} · {e['name']}", f"{kind} · {when}",
               f"Score: {score_text(lbx, e, t)} {score_unit(t)}", f"Depth: {fmt_int(s['depth'])}",
               "unproved · bounds checked for every input"]
        value = lbx.score_value(e)
        return {"id": e["name"], "kind": "reference" if e.get("par") else "record", "date": when,
                "value": value, "score": value, "tip": tip,
                "href": rel_link(here, entry_target(t, e, writeups)), "brief": f"{e['title']} · {e['name']}",
                "attrs": {"id": e["name"], "entry": e["name"], **({"player": e["player"]} if "player" in e else {})}}
    tip = [f"{e['title']} · {e['name']}", f"{kind} · {when}", f"Score: {score_text(lbx, e)} {SCORE_UNIT}",
           f"Area: {fmt_area(s['area_um2'])} mm²", f"Time per job: {s['cycles'] * s['period_ps'] / 1e9:.3f} ms",
           "unproved · composed"]
    return {"id": e["name"], "kind": "reference" if e.get("par") else "record", "date": when,
            "value": lbx.mm2ms(e), "score": lbx.score_value(e), "tip": tip,
            "href": rel_link(here, entry_target(t, e, writeups)), "brief": f"{e['title']} · {e['name']}",
            "attrs": {"id": e["name"], "entry": e["name"], **({"player": e["player"]} if "player" in e else {})}}


def score_note(t, here, rel_link, charts):
    """The Score card's line and its closed note under the plot, as a ranked task's (build.py `score_note`: the same
    ids, which the numbers' labels link): the build the numbers are made with, how the score is composed and what the
    check does not show; then the definitions of the score, Par, Best entry and Under par, which say that the score
    is composed and every entry unproved."""
    if custom_score(t):
        spec = score_spec(t)
        direction = "lower is better" if spec.get("lower_is_better", True) else "higher is better"
        terms = (f"<strong>{esc(spec['label'])}</strong> is the declared score in {esc(spec['unit'])}; {direction}. "
                 f"Ties break by {esc(spec.get('tie_break', 'the declared tie-break'))}. "
                 f"The check is {esc((t.task.get('explore') or {}).get('check', 'the task checker'))}. "
                 "Every entry is unproved.")
        return page.details("What the score, Par, Best entry and Under par mean",
                            f'<p id="{SCORE_TERMS_TEXT}">{terms}</p>', cls="note", id_="score-terms")
    line = ('<p class="small score-links">Composed with '
            + page.link(rel_link(here, f"rules.html#{charts.rating_anchor}"), f"Yosys {esc(charts.yosys())}")
            + "\u00a0· " + page.link("#scoring", "How the score is composed")
            + "\u00a0· " + page.link("#what-the-check-does-not-show", "What the check does not show") + "</p>")
    terms = ("<strong>Score</strong> = area × cycles per job × period: the ASAP7 cell area of the design in mm², "
             "composed module by module (no wires, no clock tree), times the cycles the scored job takes, times the "
             "slowest module's clock period, so mm²·ms per job. Lower is better. It is a COMPOSED score, not a flat "
             "synthesis and not a placed and routed one, and every entry is UNPROVED: none has a proof, and each "
             "passed only the simulation check, which a wrong design can pass too. Par (the score of the plain "
             "classical array, the bar to beat), Best entry (the best score among the entries; a record would be "
             "proved), Under par (how far the best entry is below par, as a share of par's score) and the board use "
             "it.")
    return line + page.details("What the score, Par, Best entry and Under par mean",
                               f'<p id="{SCORE_TERMS_TEXT}">{terms}</p>', cls="note", id_="score-terms")


def score_card_html(lbx, t, here, rel_link, writeups, charts):
    """The card at the top of an exploration task's page, where a ranked task's page has its Score card, drawn through
    that card's own code path (`charts`: build.py's `score_slot`, `scale_toggle`, `legend_html`, `as_of`): the score
    of each entry by the date it entered the board, on a log and a linear axis (the switch in the card's head), the
    best score so far as the step line, par's dashed line labelled "unproved" in the margin and par's ring, tooltips,
    every mark a link, the legend. The words are the exploration's: the card's head says unproved and composed, the
    unit is the board's (mm²·ms per job), and the note under it (`score_note`) says that nothing here is proved,
    linking what the check does not show. "" for a task with no entry."""
    if not custom_score(t):
        return ""
    # an entry marked not ranked is left out: it is never the best score so far (its row on the board says why)
    entries = [e for e in t.board["entries"] if e["name"] in t.entered and lbx.is_ranked(e)]
    if not entries:
        return ""
    par = lbx.par_entry(t.board)
    pts = [score_point(lbx, t, e, here, rel_link, writeups) for e in entries]
    line = ({"value": lbx.score_value(par) if custom_score(t) else lbx.mm2ms(par),
             "label": f"par: {par['name']}, {score_text(lbx, par, t)} {score_unit(t) if custom_score(t) else SCORE_UNIT}",
             "note": "unproved"} if par and par["name"] in t.entered else None)
    note = score_note(t, here, rel_link, charts)
    slot = charts.score_slot(
        pts, par=line, unit=score_unit(t) if custom_score(t) else SCORE_UNIT,
        value_fmt=(lambda v: f"{int(v):,}" if custom_score(t) else f"{v:.2f}"),
        until=max([p["date"] for p in pts] + [charts.as_of() or ""]),
        min_days=0 if custom_score(t) else 14,
        title=(f"{t.name}: the score of each entry by date, unproved and bounds checked for every input"
               if custom_score(t) else f"{t.name}: the score of each entry by date, unproved and composed"),
        desc_tail="The same entries as numbers: the exploration board under the chart.",
        legend=charts.legend_html({p["kind"] for p in pts}, front="the best score so far", par=bool(line),
                                  words={"record": "entry (unproved)",
                                         "reference": "par, the plain design (unproved)"}),
        note=note)
    if slot is None:
        return ""
    return page.card(slot, tag="section", id_="score", title_html="Score",
                     actions_html=(f'<span class="label">unproved · {esc(score_label(t))} · '
                     f'<span class="nocase">{esc(score_unit(t))}</span> · lower is better</span>'
                                   if custom_score(t) else '<span class="label">unproved · composed · area × time per job · '
                                  f'<span class="nocase">mm²·ms</span> · lower is better</span>')
                     + charts.scale_toggle())

def point_text(t):
    """The scoring point, as a ranked page's badge says it ("scored at LGE = 7"; LAT follows each entry's period)."""
    return ", ".join(f"{k} = {v}" for k, v in t.task.get("scoring", {}).get("params", {}).items()) or "the declared task score"


def notice_html(t, build_error):
    """The task's dated notice, above the board (2026-11-30): content/tasks/<t>.json `notice`, {"title", "date"
    (YYYY-MM-DD), "text" (Markdown inline)}, drawn by page.notice; none without one. A notice that lacks a part fails
    the build."""
    n = t.info.get("notice")
    if not n:
        return ""
    path = f"site/content/tasks/{t.name}.json"
    if not (isinstance(n, dict) and set(n) == {"title", "date", "text"}
            and all(isinstance(v, str) and v for v in n.values()) and re.fullmatch(r"\d{4}-\d\d-\d\d", n["date"])):
        raise build_error(f"{path}: `notice` is {{\"title\", \"date\" (YYYY-MM-DD), \"text\"}}")
    text = md.render_inline(n["text"], source=path, resolve_link=lambda u: u if re.match(r"^(#|https://)", u) else None)
    return page.notice(n["title"], n["date"], text)


def facts_html(t):
    task = t.task
    if custom_score(t):
        spec = score_spec(t)
        point_params = [p.get("params", p) for p in (task.get("explore") or {}).get("points", [])]
        pts = ", ".join("(" + ", ".join(f"{k} = {v}" for k, v in sorted(params.items())) + ")"
                        for params in point_params if params)
        rows = [(esc("top module"), code(task["top"])),
                        (esc("gate set"), ", ".join(code(str(g)) for g in task["gates"])),
                        (esc("score"), f"{esc(spec['label'])} in {esc(spec['unit'])}; lower is better; ties break by "
                                      f"{esc(spec['tie_break'])}"),
                        (esc("check"), esc((task.get("explore") or {}).get("check", "the task checker"))),
                        (esc("input coverage"), esc(pts or "all 65,536 input pairs")),
                        (esc("proof"), "none yet: every entry is unproved")]
        req = task.get("requirements")
        if isinstance(req, dict):
            silent = req.get("silent_upper", "—")
            if isinstance(silent, float):
                silent = format(silent, ".0e").replace("e-0", "e-").replace("e+0", "e+")
            flag = "1%" if req.get("flag_upper") == 0.01 else req.get("flag_upper", "—")
            rows.insert(-1, (esc("requirements"),
                             f"silent wrong product ≤ {silent}; flag raised ≤ {flag}"))
        return page.dl(rows)
    sp, job = task["scoring"]["params"], task["scoring"]["job"]
    mem = task["scoring"].get("memory")
    scored_weights = "salted random weights" if t.name == "gemm2" else "identity weights"
    pts = ", ".join("(" + ", ".join(f"{k} = {v}" for k, v in sorted(p["params"].items())) + ")"
                    for p in task["explore"]["points"])
    pairs = [("top module", code(task["top"])),
             ("parameters", ", ".join(f"{code(p['name'])} in range {code(p['range'])}" for p in task["parameters"])),
             ("scored job", f"N = {1 << job['lgn']}, batch {job['batch']}, at "
              + ", ".join(f"{code(k)} = {v}" for k, v in sorted(sp.items()))
              + (f"; the memory {fmt_int(mem['tlat_ps'])} ps to a burst's first beat and {fmt_int(mem['tbeat_ps'])} ps "
                 f"a beat, so {code('LAT')} = ⌈{fmt_int(mem['tlat_ps'])} / P⌉ at each entry's period P" if mem else "")),
             ("score", "ASAP7: not placed and routed yet"),
             ("simulated at", pts + f"; the scored job itself, with {scored_weights}"),
             ("proof", "none yet: every entry is unproved")]
    return page.dl([(esc(k), v) for k, v in pairs])


def task_page(site, lbx, t, rel_link, read_text, build_error, charts=None, course=COURSE):
    """explore/<t>/index.html and the files it offers; `charts`, build.py's score card code (`score_card_html`);
    `course`, the one course its numbers are on, in the header's selector's place. The players' writeups are rendered
    here and kept on the task (`t.writeups`) for the entries' pages, which build.py draws (`entry_page`)."""
    here = t.page
    readme = f"{t.dir}/README.md"
    # the files the page offers, byte for byte; README links to them resolve to these copies
    offered = []
    for rel in t.info.get("files", []):
        src = f"{t.dir}/{rel}" if not rel.startswith("svgolf/") else rel
        dest = f"explore/{t.name}/{rel}" if not rel.startswith("svgolf/") else f"explore/{t.name}/{rel[len('svgolf/'):]}"
        site.copy(dest, src)
        site.task_pages[src] = dest
        offered.append((rel, dest))
    writeups = {}
    for e in t.board["entries"]:
        for key, ext in (("sv", ".sv"), ("declare", ".json")):
            dest = f"explore/{t.name}/entries/{e['name']}{ext}"
            site.copy(dest, "svgolf/" + e[key])
            site.task_pages.setdefault("svgolf/" + e[key], dest)
        writeup_path = lbx.writeup_path(t.name, e["name"])
        if "player" in e or os.path.isfile(writeup_path):
            # what the player wrote stays exempt from the internal markers, as a record's fields are
            if "player" in e:
                site.player_text.update([e["player"], *e.get("assisted_by", []), e.get("note") or ""])
            src = "svgolf/" + os.path.relpath(writeup_path, lbx.SVGOLF).replace(os.sep, "/")
            try:
                w_title, w_body = writeup.render(read_text(src), source=src)
            except ValueError as err:          # (collect's `problems` refuses a missing or malformed one first)
                raise build_error(f"{src}: {err}") from None
            writeups[e["name"]] = (w_title, w_body, src)
    t.writeups = writeups
    site.task_pages[readme] = here
    # the task's documents (`documents`): links to them resolve to their pages, and they are drawn before the task page,
    # whose rule links (`rule_href`) find their anchors there
    docs = documents(t, build_error)
    for rel, _, dest in docs:
        site.task_pages[f"{t.dir}/{rel}"] = dest
    for rel, label, dest in docs:
        document_page(site, t, rel, label, dest, read_text,
                      "task-declared score" if custom_score(t) else course)
    text = read_text(readme)
    lines = text.split("\n")
    secs = {title: (start, end) for level, title, start, end in md.split_sections(text) if level in (2, 3)}
    slugger = md.Slugger(["board", "facts", "files", "numbers", "over-time", "score", "score-terms", "task"])

    def section(title, shift=1):
        if title not in secs:
            raise build_error(f"{readme}: no section {title!r} (site/content/tasks/{t.name}.json names it)")
        s0, s1 = secs[title]
        return site.render_md("\n".join(lines[s0 + 1:s1]), source=readme, here=here, first_line=s0 + 2,
                              slugger=slugger, heading_shift=shift).html

    def lead():
        first = min(start for start, _ in secs.values())
        body = "\n".join(lines[1:first])
        cut = body.find("\n| file |")
        return site.render_md(body[:cut] if cut >= 0 else body, source=readme, here=here, first_line=2,
                              slugger=slugger).html

    tags = [status_badge(t.task), page.badge("bounds checked for every input", "plain"),
            page.badge(f"scored at {score_label(t)}", "plain"),
            page.badge(f"unit: {score_unit(t)}", "plain")] if custom_score(t) else [
                status_badge(t.task), page.badge("clocked, stream", "plain"),
                page.badge(f"scored at {point_text(t)}", "plain"),
                page.badge("ASAP7: not placed and routed yet", "plain")]
    head = page.page_head(
        crumbs_html=(f'<a href="{rel_link(here, "index.html")}"><span class="back" aria-hidden="true">‹</span>'
                     f"Tasks</a> / {esc(t.name)}"),
        title_html=f'{esc(t.title)} <span class="task-id">{code(t.name)}</span>',
        sub_html=esc(t.subtitle) if t.subtitle else None,
        tags_html=" ".join(tags),
        lead_html=('<div class="btn-row head-docs">' + "".join(
            page.button(rel_link(here, dest), esc(label), "quiet sm", arrow=True) for _, label, dest in docs)
            + "</div>") if docs else None,
        aside_html=f'<section id="numbers">{numbers_html(lbx, t, notes=True)}</section>')
    open_secs = "".join(
        f'<section id="{esc(slugger.slug(title))}"><h3>{esc(title)}</h3>{section(title)}</section>'
        for title in t.info.get("sections", []))
    folded = "".join(page.details(esc(title), section(title), id_=slugger.slug(title))
                     for title in t.info.get("folded", []))
    # the figures under the statement, by a ranked task page's hook (build.py `task_figures_html`, content/tasks/<t>.json
    # `figures`), drawn from the board's entries; here under the README's opening, where a ranked page has its statement
    designs = {e["sv_sha256"]: posixpath.basename(e["sv"]) for e in t.board["entries"]}
    figures = charts.figures(t, here, designs) if charts else ""
    task_card = page.card((f'<p class="small muted">{esc(development_note(t))}</p>'
                           if t.task.get("under_development") else "")
                          + lead() + figures + open_secs + folded,
                          tag="article", id_="task", label_html="This task")
    board = page.card(
        board_html(lbx, t, here, rel_link, writeups, site=site, build_error=build_error), tag="section", id_="board",
        title_html="Exploration board", flush=True,
        actions_html=(f'<span class="label">unproved · {esc(score_label(t))} · by score</span>'
                      if custom_score(t) else '<span class="label">unproved · composed · by score</span>'),
        foot_html=(('<div class="legend-row"><span>score: sum of gate arities, votes; lower is better</span>'
                    '<span class="lg-par">par</span></div>'
                    '<p class="small">Not a leaderboard: no entry here has a proof. For every one of the 65,536 input '
                    'pairs, the checker computes a guaranteed upper bound on each probability, without sampling; a design '
                    'passes when both bounds are under the limits. The bound can have slack from omitted fault histories '
                    '(the expansion threshold is <code>delta = 3e-10</code>, but total slack depends on the design and '
                    'input), so a design can be rejected even when its true probability is under a limit. The checker '
                    'program itself has no Lean proof.'
                    f' ({page.link("#what-the-check-does-not-show", "what it does not show")}).</p>')
                   if custom_score(t) else
                  ('<div class="legend-row"><span>score: area × time per job (cycles × period), mm²·ms</span>'
                   '<span class="lg-par">par</span></div>'
                   '<p class="small">Not a leaderboard: no entry here has a proof. Each passed the simulation check, '
                   f'which a wrong design can pass too ({page.link("#what-the-check-does-not-show", "what it does not show")}). '
                   "The cycles per job were measured by running the scored job with salted random weights, the memory timed "
                   "at each entry's period; the area and the period are composed from the modules: no wires, no clock "
                   "tree "
                   f'({page.link("#scoring", "how the score is composed")}).</p>')))
    facts = page.card(facts_html(t), id_="facts", label_html="At a glance")
    files = page.card('<div class="btn-row">'
                      + "".join(page.button(rel_link(here, dest), esc(rel if posixpath.basename(rel) == "README.md" and rel != "README.md" else posixpath.basename(rel)), "quiet sm",
                                            download=True) for rel, dest in offered) + "</div>",
                      id_="files", label_html="Files")
    # a ranked task page's layout (build.py `task_page`): the head, the Score card, then the task on the left and the
    # board, At a glance and Files on the right
    score = score_card_html(lbx, t, here, rel_link, writeups, charts) if charts else ""
    # a dated notice (content/tasks/<t>.json `notice`) under the Score card, above the board and the task text
    body = (head + score + notice_html(t, build_error)
            + f'<div class="split"><div class="col">{task_card}</div><div class="col">{board}{facts}{files}</div></div>')
    site.page(here, f"{t.title} ({t.name})", body, scripts=("charts.js",) if score else (), scores=True,
              description=f"svGolf exploration task {t.name}: {t.title}. {t.subtitle} Entries are unproved.",
              course=("task-declared score" if custom_score(t) else course))
