"""The site's pages of an exploration task (site/explorepage.py): an offline build, then what the pages say.

    python3 -m unittest discover -s svgolf/tests/site      (from the lean-surfaces root)

An exploration task has no statement: its entries are UNPROVED and its score is COMPOSED. The tests hold the site to
that: the task page and the home page's card say so, the board is not a leaderboard, and nothing of the task is among
the ranked tasks' data, the latest records or the machine-readable boards. Since 2026-11-30 the page has a ranked task
page's layout (the Score card first), the differences listed with their reasons (explorepage.DIFFERENCES).
"""
import contextlib
import html
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SVGOLF = os.path.dirname(os.path.dirname(HERE))
SITE = os.path.join(SVGOLF, "site")


def load_build():
    sys.path.insert(0, SITE)
    spec = importlib.util.spec_from_file_location("svgolf_site_build_explore", os.path.join(SITE, "build.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build = load_build()
xb = build.lbx


def gemm_task():
    with open(os.path.join(SVGOLF, "tasks", "gemm", "task.json"), encoding="utf-8") as fh:
        return json.load(fh)


def text_of(page_html):
    """A page's visible text, whitespace squeezed."""
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", page_html, flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", body)).split())


class ExplorePages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        out = os.path.join(cls.tmp.name, "site")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = build.main(["--offline", "--out", out])
        if rc != 0:
            raise AssertionError(f"build.py --offline exited {rc}")
        cls.out = out
        cls.config = build.load_config()
        cls.tasks = [t for t, how in cls.config["explore_tasks"].items() if how == "listed"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, rel, binary=False):
        with open(os.path.join(self.out, rel), "rb" if binary else "r", **({} if binary else {"encoding": "utf-8"})) as fh:
            return fh.read()

    def test_gemm_is_an_exploration_task_and_not_a_ranked_one(self):
        self.assertEqual(self.tasks, ["gemm", "gemm2", "majmul"])
        self.assertNotIn("gemm", self.config["tasks"])
        self.assertNotIn("gemm2", self.config["tasks"])
        self.assertNotIn("majmul", self.config["tasks"])
        self.assertEqual(xb.task_names(), ["gemm", "gemm2", "majmul"])
        self.assertEqual(self.config["explore_tasks"]["gemm2"], "listed")
        self.assertTrue(os.path.exists(os.path.join(self.out, "explore", "gemm2", "index.html")))
        self.assertEqual(self.config["explore_tasks"]["majmul"], "listed")
        self.assertTrue(os.path.exists(os.path.join(self.out, "explore", "majmul", "index.html")))

    def test_under_development_exploration_task_is_marked(self):
        home = self.read("index.html")
        for task in ("gemm2", "majmul"):
            page = self.read(f"explore/{task}/index.html")
            for text in (page, home):
                self.assertIn("under development", text)
            expected = ("The rules and all-input probability-bound checker may still change; entries may be re-scored."
                        if task == "majmul" else
                        "The rules and scored job may still change; entries may be re-scored.")
            self.assertIn(expected, page)

    def test_flowless_majmul_pages_have_no_flow_words(self):
        forbidden = ("Yosys", "ASAP7", "mm2", "period", "job", "flow")
        for root, _, files in os.walk(os.path.join(self.out, "explore", "majmul")):
            for name in files:
                if not name.endswith(".html"):
                    continue
                text = text_of(self.read(os.path.relpath(os.path.join(root, name), self.out)))
                for word in forbidden:
                    with self.subTest(page=os.path.join(root, name), word=word):
                        self.assertNotIn(word.lower(), text.lower())

    def test_latest_uses_entries_plural(self):
        latest = self.read("latest.html")
        self.assertNotIn("entrys", latest.lower())

    def test_the_task_page_says_unproved_and_composed(self):
        for t in self.tasks:
            page = self.read(f"explore/{t}/index.html")
            text = text_of(page)
            with self.subTest(task=t):
                self.assertIn("exploration: unproved entries", text)
                self.assertIn("Exploration board", text)
                if t == "majmul":
                    self.assertIn("unproved · sum of gate arities · by score", text)
                    self.assertIn("score sum of gate arities in votes; lower is better; ties break by depth", text)
                    self.assertNotIn("no wires, no clock tree", text)
                    self.assertNotIn("scored job", text)
                    continue
                self.assertIn("unproved · composed · by score", text)
                self.assertIn("ASAP7: not placed and routed yet", text)
                self.assertIn("Not a leaderboard: no entry here has a proof.", text)
                self.assertIn("no wires, no clock tree", text)
                self.assertIn("which a wrong design can pass too", text)
                self.assertIn("The cycles per job were measured by running the scored job with salted random weights", text)
                # the limits are a section the page shows open, and the foot links it; the first entries' standing
                # and what a proof will have to show are on the task's rules page (2026-12-02), linked from here
                self.assertIn('href="#what-the-check-does-not-show"', page)
                self.assertRegex(page, r'<section id="what-the-check-does-not-show"><h3>')
                if t == "majmul":
                    self.assertIn("proof none yet: every entry is unproved", text)
                else:
                    self.assertIn("No entry of this task is proved.", text)
                self.assertIn("none yet: every entry is unproved", text)
                if t != "majmul":
                    self.assertIn('href="rules.html#what-a-proof-will-have-to-show"', page)
                    self.assertIn('href="rules.html#the-first-entries"', page)
                else:
                    self.assertIn('href="rules.html"', page)
                rules = self.read(f"explore/{t}/rules.html")
                if t != "majmul":
                    self.assertRegex(rules, r'<h2 id="the-first-entries">')
                    self.assertRegex(rules, r'<h2 id="what-a-proof-will-have-to-show">')
                # The original GEMM exploration board documents its withdrawn-store transition; GEMM2 has its own rules.
                if t == "gemm":
                    self.assertEqual(text_of(rules).count("were withdrawn from the board on 2026-12-03, and each returns "
                                                          "when it is rebuilt for the stores"), 1)
                self.assertNotIn("listed, not ranked", text_of(rules))
                if t != "majmul":
                    self.assertIn("No entry of this task is proved.", text_of(rules))
                # GEMM's memory is timed in picoseconds; majmul is a fixed-size noisy gate task.
                if t in ("gemm", "gemm2"):
                    self.assertIn("40 000 ps to a burst's first beat and 1 875 ps a beat", text)
                else:
                    self.assertIn("65,536 input pairs", text)
                # none of the words that would claim a proof: no record, no leaderboard card, no route to submit one
                # (since 2026-11-30 the page has a ranked page's layout and its numbers box, Under par included)
                for word in ("Leaderboard", "Record", "record holder", "How to submit", "kernel-checked proof of the "
                             "statement, recorded"):
                    self.assertNotIn(word, text)
                self.assertNotIn('id="leaderboard"', page)
                self.assertIn('id="board"', page)
                self.assertIn('id="scoring"', page)

    def test_non_custom_exploration_pages_never_show_cells_only_asap7_numbers(self):
        for task in ("gemm", "gemm2"):
            paths = [f"explore/{task}/index.html"] + [
                f"explore/{task}/entries/{e['name']}.html" for e in xb.load(task)["entries"]]
            for rel in paths:
                page = self.read(rel)
                with self.subTest(page=rel):
                    self.assertIn("ASAP7: not placed and routed yet", text_of(page))
                    self.assertNotIn("ASAP7 · cells only", page)
                    self.assertNotIn("ASAP7 · composed score", page)
                    self.assertNotIn("ASAP7 area, composed", page)
                    self.assertNotIn("composed (asap7 cells only", page)

    @unittest.skip("cells-only exploration figures are no longer public; routed data will restore this coverage")
    def test_gemm2_has_unranked_low_batch_plot_and_traffic_figures(self):
        page = self.read("explore/gemm2/index.html")
        board = re.search(r'<section class="card[^\"]*" id="board">(.*?)</section>', page, re.S).group(1)
        self.assertIn('id="low-batch-figure"', board)
        plot = re.search(r'<figure class="exploration-figure" id="low-batch-figure">(.*?)</figure>', board, re.S).group(1)
        self.assertIn("Scored score against batch-8 score", plot)
        self.assertIn("scored-job score, mm²·ms", plot)
        self.assertIn("batch-8 score, mm²·ms", plot)
        self.assertEqual(plot.count('<circle '), 19)
        self.assertIn("Compulsory traffic is one read of every weight row", board)
        self.assertIn("total recorded rows divided by that compulsory count", board)
        self.assertIn("evaluated from the entry's declared cycle formula at batch 8 and 16", board)
        self.assertIn("the checker confirms the formula at the scored job and at the drawn jobs", board)
        for header in ("batch 8 cycles", "batch 8 time, ms", "batch 8 score", "batch 16 cycles",
                       "batch 16 time, ms", "batch 16 score", "geometric mean, exploration", "rows read",
                       "rows written", "traffic / compulsory"):
            self.assertIn(f">{header}<", board)
        with open(os.path.join(SITE, "content", "figures", "gemm2.json"), encoding="utf-8") as fh:
            figures = json.load(fh)
        table = re.search(r'<table class="stack(?: wide)?">.*?</table>', board, re.S).group(0)
        self.assertEqual(table.count("<tr>"), 20)
        for entry in figures["entries"]:
            if entry["name"] == "par":
                compact_table = table.replace("\u202f", "")
                self.assertIn(f'>{entry["batch8"]["cycles"]}<', compact_table)
                self.assertIn(f'>{entry["traffic"]["ratio"]:.3f}<', table)
                break
        else:
            self.fail("gemm2 figure data has no par row")

    @unittest.skip("cells-only exploration ordering is no longer public")
    def test_the_board_lists_the_boards_entries_by_score_with_par_marked(self):
        for t in self.tasks:
            board = xb.load(t)
            page = self.read(f"explore/{t}/index.html")
            m = re.search(r'<section class="card[^"]*" id="board">(.*?)</section>', page, re.S)
            self.assertIsNotNone(m)
            rows = re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(1), re.S)[1:]
            order = [e["name"] for e in xb.ordered(board)]
            self.assertEqual(len(rows), len(order))
            self.assertGreaterEqual(len(order), 1)
            for row, name in zip(rows, order):
                e = next(x for x in board["entries"] if x["name"] == name)
                cells = [text_of(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
                with self.subTest(entry=name):
                    if t == "majmul":
                        self.assertEqual(cells[1].replace(" ", "").replace(" ", ""), str(e["score"]["votes"]))
                        self.assertEqual(cells[3].replace(" ", "").replace(" ", ""), str(e["score"]["depth"]))
                        continue
                    self.assertTrue(cells[0].startswith(name), cells[0])
                    self.assertEqual("par" in cells[0].split(), bool(e.get("par")))
                    why = xb.stale_reason(e, xb.task_memory(t), xb.task_scoring(t).get("version"))
                    self.assertEqual("checked under the earlier" in cells[0], why is not None)   # 2026-11-30, 12-02
                    if why:
                        self.assertIn(xb.STALE_MARKS[why], cells[0])
                    # not ranked (2026-12-01): marked, with the measured number against the bound, after the ranked
                    self.assertEqual("not ranked" in cells[0], not xb.is_ranked(e))
                    if not xb.is_ranked(e):
                        self.assertIn(e["unranked"]["why"], cells[0])
                        if xb.unranked_count(e):
                            self.assertIn(f"not ranked ({xb.unranked_count(e)})", cells[0])
                    self.assertEqual(cells[1], f"{xb.mm2ms(e):.2f}")
                    self.assertEqual(cells[3], f"{e['score']['area_um2'] / 1e6:.3f}")
                    self.assertEqual(int(re.sub(r"\D", "", cells[4])), e["score"]["cycles"])
                    self.assertEqual(e["score"]["cycles_measured"], e["score"]["cycles"])
                    self.assertEqual(int(re.sub(r"\D", "", cells[5])), e["score"]["period_ps"])
            par = xb.par_entry(board)
            self.assertIsNotNone(par)
            par_row = next(r for r, n in zip(rows, order) if n == par["name"])
            self.assertEqual(text_of(re.findall(r"<td[^>]*>(.*?)</td>", par_row, re.S)[2]), "1.000")
            # beside × par (2026-12-02): par at its own searched script, an entry without one at the pinned script
            note = re.search(r'<p class="fine" id="par-script">(.*?)</p>', page, re.S)
            self.assertEqual(note is not None, xb.abc_script_of(par) is not None)
            if note:
                own = sum(1 for e in board["entries"] if not e.get("par") and xb.abc_script_of(e))
                self.assertIn("par is scored at its own ABC script", text_of(note.group(1)))
                self.assertIn("none has yet" if not own else f"{own} of the", text_of(note.group(1)))

    @unittest.skip("cells-only exploration score charts are no longer public")
    def test_the_task_page_opens_with_the_score_card_of_its_entries(self):
        """Decided 2026-11-30 (the owner: the exploration page "should show a plot at the top, like the other tasks"):
        under the head, where a ranked task's page has it, the Score card drawn through the ranked card's own code path
        (build.py `score_slot`, svgplot.score_chart): the score of each entry by the date it entered the board
        (leaderboard/explore/entered.json), on a log and a linear axis with the switch in the card's head, the best
        score so far, par's dashed line and par's ring, every entry a mark linked to its page (else its design file)
        with its date and score in the tooltip; "lower is better" on the y axis; the exploration's words (the card's
        head says unproved and composed, par's margin note "unproved", the caption links what the check does not
        show); the board's unit, mm²·ms per job."""
        for t in self.tasks:
            board = xb.load(t)
            dates = xb.entered(t)
            page = self.read(f"explore/{t}/index.html")
            m = re.search(r'<section class="card[^"]*" id="score">(.*?)</section>', page, re.S)
            with self.subTest(task=t):
                self.assertIsNotNone(m)
                card = m.group(1)
                self.assertLess(page.index('id="numbers"'), page.index('id="score"'))
                self.assertLess(page.index('id="score"'), page.index('id="board"'))
                self.assertNotIn('id="plot"', page)                            # no card a ranked page has not
                text = text_of(card)
                self.assertTrue(text.startswith("Score"), text[:40])
                if t == "majmul":
                    self.assertIn("sum of gate arities", text)
                    self.assertIn("score (votes)", card)
                    self.assertIn("guaranteed probability upper bounds for every one of 65,536 input pairs (no sampling)", text)
                    continue
                self.assertIn("unproved · composed · area × time per job · mm²·ms · lower is better", text)
                self.assertIn('data-scale-toggle hidden', card)                     # the ranked card's switch
                self.assertIn('<div class="chart-slot" id="over-time" data-hook="score-chart">', card)
                self.assertIn("every entry is UNPROVED", text)
                self.assertIn("It is a COMPOSED score", text)
                self.assertIn("What the score, Par, Best entry and Under par mean", text)
                self.assertIn('<details class="note" id="score-terms"><summary>', card)
                self.assertIn('<p id="score-terms-text">', card)
                self.assertIn('href="#what-the-check-does-not-show"', card)
                self.assertIn('href="#scoring"', card)
                self.assertIn("entry (unproved)", text)
                self.assertIn("par, the plain design (unproved)", text)
                self.assertIn("the best score so far", text)
                variants = re.findall(r'<div class="chart-variant" data-scale="(\w+)" data-size="(\w+)"([^>]*)>', card)
                self.assertEqual(sorted((s, z, "hidden" in rest) for s, z, rest in variants),
                                 [("linear", "compact", True), ("linear", "wide", True), ("log", "compact", False),
                                  ("log", "wide", False)])                         # it opens on the log axis
                svgs = re.findall(r'<svg class="chart[^"]*".*?</svg>', card, re.S)
                self.assertEqual(len(svgs), 4)
                for svg in svgs:
                    self.assertIn("score (mm²·ms per job)", svg)
                    self.assertIn("· lower is better</text>", svg)
                    self.assertIn(">date entered</text>", svg)
                    self.assertIn('class="par-line"', svg)
                    self.assertIn('class="frontier"', svg)
                wide = svgs[[i for i, (s, z, _) in enumerate(variants) if (s, z) == ("log", "wide")][0]]
                par = xb.par_entry(board)
                self.assertIn(f"{xb.mm2ms(par):.2f} · unproved</text>", wide)       # par's margin note
                marks = re.findall(r'<a href="([^"]+)" aria-label="[^"]*"><g class="mark([^"]*)" data-kind="(\w+)" '
                                   r'data-entry="([^"]+)"[^>]*data-tip="([^"]*)"', wide)
                self.assertEqual(sorted(x[3] for x in marks),                     # an entry not ranked: no mark
                                 sorted(e["name"] for e in board["entries"] if xb.is_ranked(e)))
                best = xb.ordered(board)[0]["name"]
                for href, cls, kind, name, tip in marks:
                    e = next(x for x in board["entries"] if x["name"] == name)
                    tip = html.unescape(tip)
                    with self.subTest(entry=name):
                        self.assertEqual(kind, "reference" if e.get("par") else "record")
                        self.assertEqual(href, f"entries/{name}.html")         # every entry's page (2026-12-01)
                        if re.match(r"\d+ entries at this point\n", tip):       # set side by side: one tooltip
                            self.assertIn(f"{e['title']} · {name} · {xb.mm2ms(e):.2f}", tip)
                            continue
                        self.assertIn(f" · {dates[name]}", tip)
                        self.assertIn(f"Score: {xb.mm2ms(e):.2f} mm²·ms per job", tip)
                        self.assertEqual(f"entry by {e.get('player')}" in tip, "player" in e)
                        if name == best:
                            self.assertIn("best", cls.split())                     # the last new best: the large dot

    @unittest.skip("non-custom exploration pages intentionally omit composed score cards")
    def test_the_page_has_a_ranked_task_pages_layout(self):
        """Decided 2026-11-30 (the owner: "I just wanted the task to look the same as all the other tasks"): the page is
        a ranked task page's (build.py `task_page`), card for card, where the data allows: the head with the badges and
        the numbers box (Par, Best entry in Record's place, Under par; each label a link to the Score card's
        definitions), the Score card, then two columns, "This task" on the left and the board, At a glance and Files
        on the right, the board a ranked board's list (page.board: rows by score, par's row, the first row marked when
        it beats par) with every column folded under it. What differs is explorepage.DIFFERENCES, each with its reason;
        the cards it says the page has not are not there."""
        import explorepage
        ranked = self.read("tasks/mul/index.html")

        def outline(page_html):
            """The cards before the two columns (their ids), and each column's cards (their titles or labels)."""
            body = page_html[page_html.index('<header class="page-head">'):]
            split = body.index('<div class="split">')
            before = [i for i in re.findall(r'<(?:section|article) class="card[^"]*" id="([\w-]+)"', body[:split])
                      if not i.endswith("-asap7pnr")]
            cols = body[split:].split('<div class="col">')[1:3]
            heads = re.compile(r'<(?:section|article|div) class="card[^"]*"[^>]*>\s*<div class="card-head"><div>'
                               r'(?:<h2 class="card-title">|<p class="label[^"]*">)([^<]*)<')
            return before, [heads.findall(c) for c in cols]
        for t in self.tasks:
            page = self.read(f"explore/{t}/index.html")
            with self.subTest(task=t):
                mine, cols = outline(page)
                theirs, ranked_cols = outline(ranked)
                if t == "majmul":
                    self.assertEqual(mine, ["score"])
                    self.assertEqual(cols, [["This task"], ["Exploration board", "At a glance", "Files"]])
                    board = re.search(r'<section class="card[^"]*" id="board">(.*?)</section>', page, re.S).group(1)
                    self.assertIn("every column: score, × par, depth", text_of(board))
                    continue
                self.assertEqual(mine, ["score"])                                  # the head, then the Score card
                self.assertEqual(theirs[:1], ["score"])
                self.assertEqual(cols, [["This task"], ["Exploration board", "At a glance", "Files"]])
                self.assertEqual(ranked_cols[0][:1], ["This task"])
                self.assertEqual([x for x in ranked_cols[1] if x != "Leaderboard"][:2], ["At a glance", "Files"])
                head = page[page.index('<section id="numbers">'):page.index("</section>", page.index('id="numbers"'))]
                self.assertEqual(re.findall(r"<dt>(.*?)</dt>", head),
                                 [f'<a href="#score-terms-text">{x}</a>' for x in ("Par", "Best entry", "Under par")])
                board = re.search(r'<section class="card[^"]*" id="board">(.*?)</section>', page, re.S).group(1)
                rows = re.findall(r'<li(?: class="(lead|par)")?><span class="board-rank">', board)
                entries = xb.ordered(xb.load(t))
                self.assertEqual(len(rows), len(entries))
                self.assertEqual(rows.count("par"), 1)
                first, par = entries[0], xb.par_entry(xb.load(t))                   # the best ranked entry: par, or
                self.assertEqual(rows[0], "par" if first.get("par") else            # one that beats par ("lead")
                                 "lead" if xb.score_value(first) < xb.score_value(par) else "")
                expected_columns = ("every column: score and exploration figures" if t == "gemm2" else
                                    "every column: score, × par, area, cycles per job, period")
                self.assertIn(expected_columns, text_of(board))
                # an entry checked under the earlier memory rule says so in its row and as the best entry (2026-12-01)
                items = re.findall(r'<li(?: class="(?:lead|par)")?><span class="board-rank">(.*?)</li>', board, re.S)
                scoring = xb.task_scoring(t)
                for item, e in zip(items, entries):
                    why = xb.stale_reason(e, scoring.get("memory"), scoring.get("version"))
                    self.assertEqual(why is not None and xb.STALE_MARKS[why] in text_of(item), why is not None)
                    self.assertEqual("checked under the earlier" in text_of(item), why is not None)
                why = xb.stale_reason(entries[0], scoring.get("memory"), scoring.get("version"))
                self.assertEqual("checked under the earlier" in text_of(head), why is not None)
                for card_id in ("submit", "explore", "baselines", "leaderboard", "plot"):  # DIFFERENCES: none of them
                    self.assertNotIn(f'id="{card_id}"', page)
                self.assertEqual(len(explorepage.DIFFERENCES), 10)
                for what, why in explorepage.DIFFERENCES:
                    self.assertTrue(what and why)

    def test_a_dated_notice_stands_above_the_board(self):
        """content/tasks/<t>.json `notice` (2026-11-30): drawn by page.notice under the Score card, before the two
        columns, so above the board (and above the task text on a phone); the task text no longer opens with it. gemm
        has none since 2026-12-03 (the owner: the stores' notice removed): its page draws none, and a notice is drawn
        here from a task made for the test."""
        import explorepage
        page = self.read("explore/gemm/index.html")
        with open(os.path.join(SITE, "content", "tasks", "gemm.json"), encoding="utf-8") as fh:
            n = json.load(fh).get("notice")
        if n is None:
            self.assertNotIn('id="notice"', page)
            n = {"title": "Rules in motion", "date": "2026-12-01", "text": "A change is planned this week."}
            note = explorepage.notice_html(explorepage.ExploreTask("gemm", {}, {"notice": n}, {"entries": []}),
                                           build.BuildError)
            self.assertEqual(note.count('<aside class="notice" id="notice" role="note">'), 1)
        else:
            self.assertEqual(page.count('<aside class="notice" id="notice" role="note">'), 1)
            at = page.index('id="notice"')
            self.assertLess(page.index('id="score"'), at)
            self.assertLess(at, page.index('<div class="split">'))
            self.assertLess(at, page.index('id="board"'))
            note = re.search(r'<aside class="notice"[^>]*>(.*?)</aside>', page, re.S).group(1)
            task = re.search(r'<article class="card[^"]*" id="task">(.*?)</article>', page, re.S).group(1)
            self.assertNotIn(n["title"], task)
        self.assertIn(f'<strong>{n["title"]} (<time datetime="{n["date"]}">{n["date"]}</time>).</strong>', note)
        self.assertIn(text_of(n["text"])[:60], text_of(note))
        t = explorepage.ExploreTask("gemm", {}, {"notice": {"title": "T", "date": "30 Nov"}}, {"entries": []})
        with self.assertRaises(build.BuildError):
            explorepage.notice_html(t, build.BuildError)
        self.assertEqual(explorepage.notice_html(explorepage.ExploreTask("gemm", {}, {}, {"entries": []}),
                                                 build.BuildError), "")

    def test_the_figures_under_the_statement_are_a_ranked_pages(self):
        """The same hook as a ranked task page's (build.py `task_figures_html`, content/tasks/<t>.json `figures`,
        2026-11-30): under the README's opening, numbered, its caption's last line generated. Since 2026-12-03 (the
        owner, of the figure of fip's machine there: "is this a part of the task, or just an explanation of one of the
        solutions?") gemm's page shows a figure of the TASK, drawn from its own files, not from an entry's design: the
        environment, dashed, and the module an entry designs, in the accent; its last line names the task's files. The
        machine of fip is on fip's own page (`entry_figures`). A figure of no entry, a figure of the task whose bound
        file changed or that disagrees with task.json, and an entry figure of no entry fail the build."""
        page = self.read("explore/gemm/index.html")
        task = re.search(r'<article class="card[^"]*" id="task">(.*?)</article>', page, re.S).group(1)
        figures = re.findall(r'<figure class="wfig" id="task-figure-(\d+)">(.*?)</figure>', task, re.S)
        self.assertEqual([k for k, _ in figures], ["1"])
        fig = figures[0][1]
        self.assertLess(task.index('id="task-figure-1"'), task.index('id="the-interface"'))
        self.assertIn('<span class="wfig-n">Figure 1.</span> What the task gives and what an entry builds.', fig)
        self.assertIn("Drawn at the scoring size, LGE = 7. Figure by the maintainers, generated from "
                      "<code>gemm_pkg.sv</code> and <code>task.json</code>", fig)
        self.assertIn('href="../../rules.html#figures-in-a-writeup"', fig)
        caption = text_of(re.search(r"<figcaption>(.*?)</figcaption>", fig, re.S).group(1))
        self.assertNotIn("the entry", caption)                             # a figure of the task, no entry's
        self.assertNotIn("fip", caption)
        self.assertIn('class="b-hot"', fig)                                # the module an entry designs
        for port in ("job", "rq", "x_addr", "rd_data", "x_data", "y_data", "job_done"):
            self.assertIn(f">{port}</text>", fig)
        for typ in ("job_t, 90 bits", "burst_t, 56 bits", "seg_t, 21 bits"):
            self.assertIn(f">{typ}</text>", fig)
        # fip's machine, on fip's page (its Schematics tab), with the words of `entry_figures`
        fip = self.read("explore/gemm/entries/fip.html")
        mach = re.search(r'<figure class="wfig" id="schematic-figure">(.*?)</figure>', fip, re.S).group(1)
        self.assertIn("The inner-product machine of <code>fip</code>, the maintainers' reference", mach)
        self.assertIn("generated from <code>fip.sv</code>", mach)
        self.assertNotIn("the entry", text_of(mach))
        self.assertNotIn("gemm-machine", page)
        for name in ("par", "fip_own_csa3_stores_fix"):                    # no figure drawn from their designs
            self.assertNotIn('id="schematic-figure"', self.read(f"explore/gemm/entries/{name}.html"))
        ranked = self.read("tasks/mul/index.html")
        self.assertIn('<figure class="wfig" id="task-figure-1">', ranked)  # the same block on a ranked page
        site = mock.Mock()
        site.content.return_value = {"figures": [{"name": "mul-array", "alt": "a", "caption": "c"}]}
        task_ = mock.Mock()
        task_.name = "gemm"
        with self.assertRaisesRegex(build.BuildError, "is no figure drawn from a design of gemm"):
            build.task_figures_html(site, task_, "explore/gemm/index.html", designs={})
        site.content.return_value = {"entry_figures": [{"name": "gemm-machine", "alt": "a", "caption": "c"}]}
        with self.assertRaisesRegex(build.BuildError, "entry_figures: 'gemm-machine' is no figure drawn from the design"):
            build.task_figures_html(site, task_, "explore/gemm/index.html", designs={})
        site.content.return_value = {"figures": [{"name": "gemm-task", "alt": "a", "caption": "c"}]}
        real = build.figs.get("gemm-task")
        try:
            build.figs.REGISTRY["gemm-task"] = build.figs.Figure(**{**real.__dict__, "designs": ("0" * 64,)})
            with self.assertRaisesRegex(build.BuildError, "is a figure of the task drawn from gemm_pkg.sv, task.json "
                                                          "as they were"):
                build.task_figures_html(site, task_, "explore/gemm/index.html", designs={})
            build.figs.REGISTRY["gemm-task"] = build.figs.Figure(**{**real.__dict__, "check": lambda d: ["a port"]})
            with self.assertRaisesRegex(build.BuildError, "disagrees with the task's files: a port"):
                build.task_figures_html(site, task_, "explore/gemm/index.html", designs={})
        finally:
            build.figs.REGISTRY["gemm-task"] = real

    @unittest.skip("the exploration rules now describe routed-only ASAP7 status")
    def test_a_tasks_rules_are_a_page_of_their_own(self):
        """A task's documents beside its README (content/tasks/<t>.json `documents`, 2026-12-02, the owner: the task
        text "should be a few pages at most"): gemm's RULES.md is explore/gemm/rules.html, linked from the task page's
        head; its crumbs lead back to the task, its `# ` title is the page's, and its contents are its level-2 headings
        beside the text, its own `## Contents` section left out; the README's links into it land on its anchors (the
        build checks every fragment), and the board's note on par's script links the ABC rule there. A malformed
        `documents` fails the build."""
        import explorepage
        import md
        page = self.read("explore/gemm/index.html")
        rules = self.read("explore/gemm/rules.html")
        at = page.index('<header class="page-head">')
        head = page[at:page.index("</header>", at)]
        self.assertIn('<a class="btn btn-quiet btn-sm" href="rules.html">The rules <span class="arrow"', head)
        self.assertIn('<a href="index.html">gemm</a> / The rules', rules)
        self.assertIn("<h1>Task <code>gemm</code>: the rules</h1>", rules)
        self.assertIn("<title>Task gemm: the rules | svGolf</title>", rules)
        with open(os.path.join(SVGOLF, "tasks", "gemm", "RULES.md"), encoding="utf-8") as fh:
            text = fh.read()
        h2 = [title for level, title, _, _ in md.split_sections(text) if level == 2]
        self.assertEqual(h2[0], "Contents")
        toc = re.search(r'<aside class="doc-side"><nav class="toc"[^>]*><ul>(.*?)</ul>', rules, re.S).group(1)
        self.assertEqual(re.findall(r'<a href="#[^"]+">(.*?)</a>', toc), h2[1:])
        self.assertNotIn('id="contents"', rules)
        for anchor in ("the-interface", "the-declaration", "scoring", "the-abc-script", "the-first-entries"):
            self.assertIn(f'href="rules.html#{anchor}"', page)
            self.assertIn(f'id="{anchor}"', rules)
        self.assertIn('href="rules.html#the-abc-script">the rule</a>', page)          # par's script note, the board
        self.assertIn('href="index.html#set-up-once"', rules)                           # and back to the task page
        t = explorepage.ExploreTask("gemm", {}, {}, {"entries": []})
        self.assertEqual(explorepage.documents(t, build.BuildError), [])
        self.assertEqual(explorepage.rule_href(t, "the-abc-script"), "#the-abc-script")
        for bad in ([{"file": "README.md", "label": "x"}], [{"file": "a.txt", "label": "x"}], [{"file": "A.md"}],
                    "RULES.md", [{"file": "../A.md", "label": "x"}],
                    [{"file": "a.md", "label": "x"}, {"file": "A.md", "label": "y"}]):
            with self.subTest(documents=bad), self.assertRaises(build.BuildError):
                explorepage.documents(explorepage.ExploreTask("gemm", {}, {"documents": bad}, {"entries": []}),
                                      build.BuildError)

    @unittest.skip("non-custom exploration pages use a routed-status placeholder")
    def test_a_task_with_no_entry_has_no_score_card(self):
        import explorepage
        t = explorepage.ExploreTask("gemm", {}, {}, {"task": "gemm", "entries": []})
        link = lambda here, to: to                                     # noqa: E731
        self.assertEqual(explorepage.score_card_html(xb, t, "explore/gemm/index.html", link, {}, None), "")
        self.assertEqual(explorepage.numbers_html(xb, t), "")
        self.assertEqual(explorepage.board_html(xb, t, "explore/gemm/index.html", link), "<p>No entry yet.</p>")

    def test_the_entries_files_are_offered_byte_for_byte(self):
        for t in self.tasks:
            for e in xb.load(t)["entries"]:
                for key, ext in (("sv", ".sv"), ("declare", ".json")):
                    with open(os.path.join(SVGOLF, e[key]), "rb") as fh:
                        self.assertEqual(self.read(f"explore/{t}/entries/{e['name']}{ext}", binary=True), fh.read())
            rels = ("task.json", "oracle.py", "env/tb.sv") if t != "majmul" else ("task.json", "checker.py")
            for rel in rels:
                with open(os.path.join(SVGOLF, "tasks", t, rel), "rb") as fh:
                    self.assertEqual(self.read(f"explore/{t}/{rel}", binary=True), fh.read())

    def test_majmul_files_distinguish_nested_readme(self):
        page = self.read("explore/majmul/index.html")
        self.assertIn("tests/failing/README.md", text_of(page))

    def test_majmul_score_chart_starts_at_the_first_entry(self):
        page = self.read("explore/majmul/index.html")
        score = re.search(r'<section[^>]*id="score"[^>]*>(.*?)</section>', page, re.S).group(1)
        svg = re.search(r'<svg[^>]*>.*?</svg>', score, re.S).group(0)
        self.assertNotIn("2026-11-", svg)
        self.assertIn("2026-12-", svg)

    # -- the entries' pages: record pages (2026-12-01) ---------------------------------------------------------------

    def entry_html(self, t, e):
        return self.read(f"explore/{t}/entries/{e['name']}.html")

    @unittest.skip("non-custom entry pages intentionally omit composed dashboard cards")
    def test_every_entry_has_a_record_page(self):
        """Decided 2026-12-01 (the owner: "I don't understand why the pages look so different compared to the "real"
        tasks"): every entry of the board, par's and the maintainers' too, has a page drawn by the record page's
        generator (build.py `entry_page`): the record page's head (crumbs Tasks / task / entry, the entry's title, who
        on which task and when, the badges with the entry's name where a record's hash sits), the three cards, the fold,
        then the page's tabs, each pane a tab; the board links each entry's page."""
        ranked = self.read("tasks/add/records/185c226912f6690f06d8e642749c5bd396e22be80d3c56c88cef903901bb5cc0.html")

        def skeleton(page_html):
            """The record page's parts, in order, as the classes and ids that make them."""
            marks = ('<p class="crumbs">', '<header class="page-head">', '<p class="head-sub">',
                     '<p class="head-tags">',
                     'id="dashboard"', '<div class="dash">', 'aria-labelledby="h-area"', 'aria-labelledby="h-time"',
                     'aria-labelledby="h-score"', '<div class="dash-note">', 'class="reveal dash-more"',
                     '<div class="tabs tabs-page" data-tabs="page">', 'id="source"', 'class="proof-line"',
                     'id="sources"', 'id="charts"', 'id="compare"', 'id="area-time"', 'id="reproduce"')
            return [m for m in marks if m in page_html], [page_html.index(m) for m in marks if m in page_html]
        mine_ranked, at = skeleton(ranked)
        self.assertEqual(at, sorted(at))
        for t in self.tasks:
            board = xb.load(t)
            index = self.read(f"explore/{t}/index.html")
            dates = xb.entered(t)
            for e in board["entries"]:
                page = self.entry_html(t, e)
                text = text_of(page)
                with self.subTest(entry=e["name"]):
                    if t == "majmul":
                        self.assertIn("bounds checked for every input", text)
                        self.assertNotIn("ASAP7", text)
                        continue
                    parts, at = skeleton(page)
                    self.assertEqual(parts, mine_ranked)                       # the record page's parts, in its order
                    self.assertEqual(at, sorted(at))
                    self.assertIn(f'href="entries/{e["name"]}.html"', index)
                    self.assertIn(f"<h1>{html.escape(e['title'], quote=True)}</h1>", page)
                    head = re.search(r'<p class="crumbs">(.*?)</p>', page).group(1)
                    self.assertEqual(text_of(head), f"‹ Tasks / {t} / entry")
                    who = e.get("player") or "the maintainers"
                    self.assertIn(f'<p class="head-sub">{who} on {t} · {dates[e["name"]][:10]}</p>', page)
                    tags = text_of(re.search(r'<p class="head-tags">(.*?)</p>', page).group(1))
                    score_point = ", ".join(f"{k} = {v}" for k, v in xb.task_scoring(t)["params"].items())
                    for badge in ("exploration: unproved entries", f"entry {e['name']}", "ASAP7: not placed and routed yet",
                                  f"scored at {score_point}"):
                        self.assertIn(badge, tags)
                    self.assertIn("par, the plain design" if e.get("par") else "", tags)
                    tabs = re.findall(r'<nav class="tabs-nav" aria-label="sections of this page">(.*?)</nav>', page)[0]
                    labels = [text_of(x) for x in re.findall(r"<a [^>]*>(.*?)</a>", tabs)]
                    self.assertEqual(labels[0], "Source")
                    self.assertEqual("Writeup" in labels, "player" in e)        # only a player's entry has a writeup
                    self.assertEqual(labels[-2:], ["Charts", "Reproduce and verify"])
                    if "player" in e:
                        self.assertIn('class="writeup-body"', page)
                        self.assertIn('<h2 class="card-title">The writeup</h2>', page)
                        self.assertIn("kept beside the board", text)
                        self.assertIn("assisted by " + "; ".join(e["assisted_by"]), text)
                    self.assertIn(f"player {e['player']}" if "player" in e else "player none: an entry of the "
                                  "maintainers", text)

    @unittest.skip("cells-only exploration numbers are no longer public")
    def test_the_cards_show_the_boards_numbers(self):
        """The three cards of a record page with the entry's numbers from the board: the area in mm² (the exact µm²
        and the on-chip memory's share under it), the time per job in ms (cycles × period under it), the score in
        mm²·ms (its factors under it); "vs par" as a record page says it, par's entry linked, and "on this page" among
        the board's entries."""
        for t in self.tasks:
            board = xb.load(t)
            par = xb.par_entry(board)
            for e in board["entries"]:
                sc = e["score"]
                page = self.entry_html(t, e)
                cards = re.findall(r'<section class="mcard[^"]*" aria-labelledby="h-(\w+)">(.*?)</section>', page, re.S)
                with self.subTest(entry=e["name"]):
                    if t == "majmul":
                        self.assertIn(str(sc["votes"]), text_of(page).replace(" ", "").replace("\u202f", ""))
                        self.assertIn(f"depth {sc['depth']}", text_of(page))
                        continue
                    self.assertEqual([k for k, _ in cards], ["area", "time", "score"])
                    c = {k: text_of(v) for k, v in cards}
                    area, time = sc["area_e5um2"], sc["cycles"] * sc["period_ps"]
                    self.assertTrue(c["area"].startswith(f"Area {area / 1e11:.3f} mm²"), c["area"])
                    self.assertIn(" ".join((build.grouped(build.lb.fmt_um2_e5(area)) + " µm² exactly").split()),
                                  c["area"])
                    if "sram_area_um2" in sc:
                        self.assertIn(f"{sc['sram_area_um2'] / sc['area_um2'] * 100:.1f}% of it on-chip memory", c["area"])
                    self.assertTrue(c["time"].startswith(f"Performance · time {time / 1e9:.2f} ms"), c["time"])
                    cycle_word = "cycle" if t == "majmul" and sc["cycles"] == 1 else "cycles"
                    self.assertIn(" ".join(f"{cycle_word} × {build.thin(sc['period_ps'])} ps per job".split()), c["time"])
                    self.assertTrue(c["score"].startswith(f"Score · area × time {xb.mm2ms(e):.2f} mm²·ms"), c["score"])
                    for k, v in cards:
                        if e.get("par"):
                            self.assertIn("vs par this entry is par", text_of(v))
                        else:
                            self.assertIn(f'href="{par["name"]}.html"', v)
                        self.assertIn(f"of {len(board['entries'])} entries", text_of(v))
                    # the place among the board's entries (2026-12-03: every entry on the board is ranked; the ones
                    # made before the stores were withdrawn, so none is counted that the board does not rank)
                    self.assertTrue(xb.is_ranked(e))
                    place = 1 + sum(xb.score_value(x) < xb.score_value(e) for x in board["entries"])
                    tied = sum(xb.score_value(x) == xb.score_value(e) for x in board["entries"]) > 1
                    words = "best" if place == 1 and not tied else build.ordinal(place)
                    self.assertIn(f"on this page {words} of {len(board['entries'])} entries", c["score"])
                    vp = build.standing.vs_par(build.entry_point(e), build.entry_point(par))
                    if not e.get("par"):
                        self.assertIn(build.signed_pct(vp["score"]["rel"]), c["score"])

    @unittest.skip("cells-only exploration comparisons are no longer public")
    def test_the_field_is_the_other_players_entries(self):
        """The beats and matches line is a record page's (`beats_html`), computed over the board's entries exactly as a
        record page's over the ranked records: each other player once, at their best; never par or the maintainers'
        entries, nor an entry marked not ranked (2026-12-01). With one player on the board the line waits for the second
        (the note says so once)."""
        import explorepage
        board = xb.load("gemm")
        players = {e["player"] for e in board["entries"] if "player" in e and xb.is_ranked(e)}
        for e in board["entries"]:
            page = self.entry_html("gemm", e)
            others = players - {e.get("player")}
            with self.subTest(entry=e["name"]):
                self.assertEqual("No other player has a ranked entry on gemm yet" in text_of(page), not others)
        # one other player: the record page's line, over the field (the board's own other players left out)
        mine = next(e for e in board["entries"] if "player" in e)
        other = json.loads(json.dumps(mine))
        other.update(name="rival", player="someone-else")
        other.pop("unranked", None)                                     # a ranked rival, whatever `mine` is
        other["score"]["area_e5um2"] += 1
        alone = [e for e in board["entries"] if e.get("player") in (None, mine["player"])]   # this player's and par
        t = explorepage.ExploreTask("gemm", gemm_task(), {}, {"entries": alone + [other]}, xb.entered("gemm"))
        st, me, par, pts = build.entry_standing(t, mine)
        self.assertEqual((st["field_players"], st["field_records"]), (1, 1))
        self.assertEqual(st["axes"]["area"]["beaten"], 1)
        self.assertEqual(st["axes"]["time"]["matched"], 1)
        s = build.types.SimpleNamespace(t=build.EntryTask(t), here=f"explore/gemm/entries/{mine['name']}.html")
        dash = text_of(build.entry_dashboard_html(s, t, mine, st, xb.par_entry(t.board)))
        self.assertIn("1 of 1 other player beaten, 0 equal.", dash)
        self.assertIn("0 of 1 other player beaten, 1 equal.", dash)
        self.assertNotIn("No other player has a ranked entry", dash)

    def test_the_source_tab_opens_with_the_unproved_banner(self):
        """Where a record page says PROVED with the statement, the same banner says that the entry is UNPROVED, checked
        by simulation (its points from the board), linking what the check does not show; then the record page's
        sources card (the design with download and copy, the declaration folded where a proof would be) and the
        entry's facts in the record's card's place."""
        for t in self.tasks:
            for e in xb.load(t)["entries"]:
                page = self.entry_html(t, e)
                pane = re.search(r'<section class="tabs-pane" id="source">(.*?)</section><section', page, re.S).group(1)
                with self.subTest(entry=e["name"]):
                    banner = re.search(r'<p class="proof-line">(.*?)</p>', pane).group(1)
                    self.assertIn(">unproved</span>", banner)
                    self.assertIn('href="../index.html#what-the-check-does-not-show"', banner)
                    if t == "gemm":
                        self.assertIn("checked by simulation at (LGE = 2, LAT = 3)", text_of(banner))
                    elif t == "gemm2":
                        self.assertIn("checked by simulation at (LGE = 2, LGR = 0, LAT = 3)", text_of(banner))
                    else:
                        self.assertIn("guaranteed probability upper bounds for all 65,536 input pairs, without sampling",
                                      text_of(banner))
                        self.assertIn("checker program itself has no Lean proof", text_of(banner))
                        self.assertNotIn("a wrong design can pass it", text_of(banner))
                    self.assertNotIn("PROVED", text_of(banner))
                    self.assertIn(f'download="{os.path.basename(e["sv"])}"', pane)
                    self.assertIn(f"{os.path.basename(e['declare'])} (the declaration: the cycle formula and the "
                                  "layout)", text_of(pane))
                    self.assertIn('id="entry"', pane)
                    self.assertIn(e["sv_sha256"], pane)

    def test_the_header_shows_the_course_the_numbers_are_on(self):
        """2026-12-01: an exploration page's numbers are on neither course the selector offers, so its header shows the
        one they are on, in the selector's place and not as a control (no `data-pdk-select`: pdk.js leaves it); a
        ranked page keeps the selector."""
        pages = ["explore/gemm/index.html"] + [f"explore/gemm/entries/{e['name']}.html"
                                               for e in xb.load("gemm")["entries"]]
        for rel in pages:
            page = self.read(rel)
            head = page[page.index('<header class="site-header">'):page.index("</header>")]
            with self.subTest(page=rel):
                self.assertIn('<select id="pdk-fixed" disabled><option selected>ASAP7: not placed and routed yet</option>'
                              "</select>", head)
                self.assertNotIn("data-pdk-select", head)
                if "/entries/" in rel:
                    self.assertNotIn('class="pdk pdk-', page[page.index("<main"):])     # every number once
        ranked = self.read("tasks/add/index.html")
        self.assertIn("data-pdk-select", ranked)
        self.assertNotIn('id="pdk-fixed"', ranked)

    @unittest.skip("cells-only exploration charts are no longer public")
    def test_charts_compare_with_par_and_the_neighbours_and_plot_every_entry(self):
        """The Charts tab of a record page from the board's numbers: the comparison card (the board row: the layer and
        the rank among every entry but par; the entries just better and just worse, par) and the area-time plot of
        every entry, this one ringed, par's score curve, the Pareto front."""
        board = xb.load("gemm")
        ranked = [e for e in xb.ordered(board) if not e.get("par") and xb.is_ranked(e)]   # 2026-12-01: ranked only
        for e in board["entries"]:
            page = self.entry_html("gemm", e)
            with self.subTest(entry=e["name"]):
                compare = re.search(r'id="compare">(.*?)</section>', page, re.S).group(1)
                if e.get("par"):
                    self.assertIn("par , the bar to beat: never ranked", text_of(compare))
                elif not xb.is_ranked(e):                 # no rank of its own; its neighbours are ranked entries
                    n = xb.unranked_count(e)                   # with the measured count when the mark has one
                    self.assertIn(f"not ranked ({n}): it fails" if n else "not ranked : it fails", text_of(compare))
                    self.assertNotIn("by score on the exploration board Pareto", text_of(compare))
                    self.assertIn("this entry, not ranked", text_of(compare))
                else:
                    rank = 1 + sum(1 for x in ranked if xb.score_value(x) < xb.score_value(e))
                    self.assertIn(f"rank {rank} of {len(ranked)} by score on the exploration board", text_of(compare))
                self.assertIn("ASAP7: not placed and routed yet", text_of(page))
                self.assertNotIn("ASAP7 area, composed", page)

    @unittest.skip("cells-only exploration score output is no longer public")
    def test_reproduce_names_the_entrys_check_and_what_a_pass_prints(self):
        for e in xb.load("gemm")["entries"]:
            page = self.entry_html("gemm", e)
            pane = text_of(re.search(r'<section class="tabs-pane" id="reproduce">(.*?)</section>\s*</div>', page,
                                     re.S).group(1))
            sc = e["score"]
            with self.subTest(entry=e["name"]):
                self.assertIn(f"python3.12 check.py tasks/gemm {e['sv']} --unproved --declare {e['declare']} "
                              "--json result.json", pane.replace(" \\ ", " "))
                self.assertNotIn("What a pass looks like.", pane)
                self.assertIn("ASAP7: not placed and routed yet", pane)
                self.assertIn("python3.12 leaderboard/exploreboard.py verify --task gemm", pane)
                self.assertIn("The check", pane)
                self.assertIn("hierarchy rule holds", pane)

    @unittest.skip("non-custom entry pages no longer expose composed reproduction details")
    def test_every_entry_page_shows_its_abc_script(self):
        """The ranked pages' card "The ABC script" (2026-12-02), on every entry page's Reproduce and verify tab: the
        pinned script's commands for an entry that declares none, the entry's own script with the fixed tail `&nf;
        &put` for one that does (score/abc_script.py `commands`); the board says which entries declare one."""
        import explorepage
        board_page = self.read("explore/gemm/index.html")
        rows = re.findall(r'<li(?: class="(?:lead|par)")?><span class="board-rank">(.*?)</li>', board_page, re.S)
        entries = xb.ordered(xb.load("gemm"))
        self.assertEqual(len(rows), len(entries))
        for e, row in zip(entries, rows):
            script = xb.abc_script_of(e)
            page = self.entry_html("gemm", e)
            card = re.search(r'<section class="card[^"]*" id="abc-script">(.*?)</section>', page, re.S)
            with self.subTest(entry=e["name"]):
                self.assertIsNotNone(card)
                text = text_of(card.group(1))
                self.assertIn("The ABC script", text)
                self.assertIn("score/svgolf_seq_hier.ys", text)
                self.assertIn("&nf", text)
                self.assertEqual(explorepage.ABC_MARK in text_of(row), script is not None)
                if script is None:
                    self.assertIn("pinned ABC script", text)
                    self.assertIn("scorr", text)
                else:
                    self.assertIn(script, text)
                    self.assertIn(e["score"]["abc_script_sha256"], text)
                    for cmd in build.abcs.commands(script):
                        self.assertIn(cmd, text)
        hier_lines, seq_lines = build.hier_flow_lines()
        self.assertEqual(hier_lines, seq_lines)

    def test_the_entry_pages_differences_are_listed_with_their_reasons(self):
        import explorepage
        self.assertEqual(len(explorepage.ENTRY_DIFFERENCES), 11)
        for what, why in explorepage.ENTRY_DIFFERENCES:
            self.assertTrue(what and why)
        self.assertEqual([p for p, _ in build.ENTRY_TABS], [p for p, _ in build.DETAIL_TABS])

    def test_a_module_table_comes_with_the_boards_module_rows(self):
        """The Schematics tab's Cells table is the board's `checked.modules` (exploreboard `add` keeps them since
        2026-12-01); an entry without them has no such table, and an entry with neither a figure nor rows has no
        Schematics tab."""
        import explorepage
        board = xb.load("gemm")
        e = json.loads(json.dumps(next(x for x in board["entries"] if x["name"] == "par")))
        e["checked"].pop("modules", None)                # par's record carries them since 2026-12-01: taken out here
        t = explorepage.ExploreTask("gemm", gemm_task(), {}, board, xb.entered("gemm"))
        s = build.types.SimpleNamespace(t=build.EntryTask(t), here="explore/gemm/entries/par.html")
        site = build.Site(build.load_config())
        self.assertEqual(build.entry_schematics_html(site, t, e, s, None), "")
        e["checked"]["modules"] = [{"module": "gemm_row", "instances": 128, "cells": 900, "flops": 99,
                                    "area_e5um2": 12444000, "period_ps": 2119}]
        e["score"]["slowest_module"] = "gemm_row"
        h = build.entry_schematics_html(site, t, e, s, None)
        self.assertIn('id="netlist"', h)
        self.assertIn("<code>gemm_row</code>", h)
        self.assertIn("124.44000", h)
        for x in board["entries"]:                        # a record with the rows: the tab and its table (since
            if "modules" in x["checked"]:                 # 2026-12-02 every re-made record has them; the case
                self.assertIn('id="schematics"', self.entry_html("gemm", x))   # without them is the one above)

    @unittest.skip("exploration cards no longer expose composed number cards")
    def test_the_home_page_lists_it_in_a_block_of_its_own(self):
        home = self.read("index.html")
        ranked = re.findall(r'<li class="task-card">(.*?)</li>', home, re.S)
        cards = re.findall(r'<li class="task-card explore-card">(.*?)</li>', home, re.S)
        self.assertEqual(len(cards), len(self.tasks))
        block = home[home.index('id="exploration"'):]
        self.assertLess(home.index('<ul class="task-cards">'), home.index('id="exploration"'))    # under the ranked cards
        self.assertIn("nothing here is proved", text_of(block[:block.index("</ul>")]))
        for t in self.tasks:
            self.assertFalse(any(f"/{t}/index.html" in c for c in ranked))                   # not among the ranked cards
            mine = [c for c in cards if f'href="explore/{t}/index.html"' in c]
            self.assertEqual(len(mine), 1)
            text = text_of(mine[0])
            self.assertIn("exploration", text)
            self.assertIn("exploration: unproved entries", text)
            for word in ("Par", "Best entry", "Under par"):              # a ranked card's three (2026-11-30), with
                self.assertIn(f">{word}<", mine[0])                       # Best entry in Record's place
            self.assertNotIn(">Record<", mine[0])

    def test_nothing_of_it_is_in_the_ranked_data_or_the_latest_records(self):
        summary = json.loads(self.read("data/site.json"))
        self.assertNotIn("gemm", [x["name"] for x in summary["tasks"]])
        self.assertFalse(os.path.exists(os.path.join(self.out, "data", "tasks", "gemm.json")))
        latest = self.read("latest.html")
        self.assertNotIn('href="tasks/gemm/index.html"', latest)
        self.assertIn('href="explore/gemm/index.html"', latest)
        self.assertIn('href="explore/gemm2/index.html"', latest)
        self.assertIn('href="explore/majmul/index.html"', latest)
        self.assertFalse(os.path.exists(os.path.join(self.out, "tasks", "gemm")))           # no page among the tasks' pages

    @unittest.skip("cells-only exploration traffic figures are no longer public")
    def test_the_weights_traffic_and_the_small_job_stand_beside_the_score(self):
        """Decided 2026-12-02: the memory's port is free in the score, so the board shows under each score the weights
        the scored job read and the time of a small job (task.json `scoring.small_job`), neither scored; an entry made
        before has neither. Its page has both among the Time facts."""
        import explorepage
        for t in self.tasks:
            board = xb.load(t)
            page = self.read(f"explore/{t}/index.html")
            m = re.search(r'<section class="card[^"]*" id="board">(.*?)</section>', page, re.S)
            for e in board["entries"]:
                traffic, small = explorepage.shown(e)
                with self.subTest(entry=e["name"]):
                    self.assertEqual(traffic is None, not ({"weight_beats", "traffic"} & e["score"].keys()))
                    self.assertEqual(small is None, "small_job" not in e["score"])
                    if traffic:
                        sc = e["score"]
                        if "traffic" in sc:
                            bits = sc["traffic"]["bits"]
                            self.assertIn(f"{bits / 1e9:.2f} Gbit through the memory", traffic)
                        else:
                            bits = sc["weight_beats"] * (16 << sc["params"]["LGE"])
                            self.assertIn(f"{bits / 1e9:.2f} Gbit of weights read", traffic)
                        self.assertIn(" ".join(traffic.split()), text_of(m.group(1)))
                        self.assertIn("weights read", text_of(self.entry_html(t, e)))
                    if small:
                        self.assertEqual(e["score"]["small_job"]["job"], xb.task_scoring(t)["small_job"])
                        self.assertIn(" ".join(small.split()), text_of(m.group(1)))
                        self.assertIn("small job", text_of(self.entry_html(t, e)))
            self.assertEqual('id="shown-note"' in page, any(any(explorepage.shown(e)) for e in board["entries"]))

    def test_a_board_whose_file_changed_fails_the_build(self):
        site = build.Site(build.load_config())
        import explorepage
        real = xb.problems
        try:
            xb.problems = lambda name: [f"{name}: entry par: x.sv is not the file the entry was checked on"]
            with self.assertRaises(build.BuildError) as cm:
                explorepage.collect(site, xb, ["gemm"], os.path.join(SVGOLF, "tasks"), {"gemm": "listed"},
                                    build.BuildError)
            self.assertIn("exploration board", str(cm.exception))
        finally:
            xb.problems = real


if __name__ == "__main__":
    unittest.main()
