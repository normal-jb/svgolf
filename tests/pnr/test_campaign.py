"""Tests of score/pnr/campaign/ (a round's place and route in three commands, decided 2026-11-27): what prepare.py
lists as waiting, the chroot form host.py gives the in-tree container commands, what host.py packs and what finish.py
unpacks and counts as a valid run. Offline: no Yosys, no image, no course host (the real runs are measured in
score/pnr/README.md, "A round's runs, in one sequence").

    python3.12 tests/pnr/test_campaign.py
"""
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SVGOLF = os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(SVGOLF, "score", "pnr", "campaign"))
sys.path.insert(0, os.path.join(SVGOLF, "score", "pnr"))
import finish  # noqa: E402
import host  # noqa: E402
import pnr  # noqa: E402
import prepare  # noqa: E402
import run_job  # noqa: E402

EXJOB_DIR = os.path.join(HERE, "fixtures", "example_job")
EXJOB = "_example_38596d52847c__min_s1"


class PrepareTest(unittest.TestCase):
    def test_nothing_waits_on_the_committed_tables(self):
        """Every pending design has a stored request; a newly published record may wait for its first run."""
        rows, none = prepare.waiting()
        self.assertEqual(none, [])
        for row in rows:
            self.assertEqual(row["source"], "record")
            self.assertTrue(row["of"] and all(x.startswith("record:") for x in row["of"]), row)


class TreeTest(unittest.TestCase):
    def test_the_tree_is_packed_under_svgolf_in_either_layout(self):
        """The tree host.py unpacks (ROUND/svgolf/...): every file under svgolf/, the course's tools among them, from
        the public repository (its root) as from the source repository (its svgolf/ directory). Found 2026-11-30: the
        first version listed only the source layout's paths."""
        files = prepare.tree_files()
        names = {n for _f, n in files}
        self.assertTrue(files)
        self.assertTrue(all(n.startswith("svgolf/") for n in names))
        for need in ("svgolf/score/pnr/campaign/host.py", "svgolf/score/pnr/collect.py", "svgolf/score/pnr/pins.json",
                     "svgolf/leaderboard/leaderboard.py"):
            self.assertIn(need, names)
        self.assertTrue(all(os.path.isfile(f) for f, _n in files))


class ChrootTest(unittest.TestCase):
    def test_the_same_mounts_environment_and_command(self):
        """The chroot form of run_job.py's `run` command: the pinned memory cap and no swap, nice 19, the CPU set, the
        container command's mounts (read-only ones marked), environment, working directory and command, nothing
        else."""
        pins = pnr.load_pins()
        cmd = run_job.run_command(EXJOB_DIR, EXJOB, pins, cpuset="8-9")
        mounts, env, workdir, argv = host.parse_container_command(cmd)
        self.assertEqual(workdir, pnr.FLOW_DIR)
        self.assertIn(f"make DESIGN_CONFIG=/work/cfg/{EXJOB}.mk", argv[-1])
        full = host.chroot_command(cmd, "/ROOT", "/SKEL", pins, "8-9")
        cap = int(pins["memory_cap_gb"])
        self.assertEqual(full[:15], ["systemd-run", "--user", "--scope", "-q", "-p", f"MemoryMax={cap}G", "-p",
                                     "MemorySwapMax=0", "nice", "-n", "19", "taskset", "-c", "8-9", "unshare"])
        i = full.index("chroot-mounts")
        self.assertEqual(full[i + 1:i + 3], ["/ROOT", "/SKEL"])
        j = full.index("--")
        triples = [tuple(full[k:k + 3]) for k in range(i + 3, j, 3)]
        self.assertEqual(triples, [(os.path.abspath(h), d, "ro" if ro else "rw") for h, d, ro in mounts])
        self.assertIn(("/work/designs", "ro"), [(d, m) for _h, d, m in triples])
        self.assertIn(("/work/run", "rw"), [(d, m) for _h, d, m in triples])
        inner = full[j + 1:]
        self.assertEqual(inner[:3], ["/usr/bin/env", "-i", f"PATH={host.IMAGE_PATH}"])
        self.assertEqual(inner[3:3 + len(env)], env)
        self.assertEqual(inner[-len(argv):], argv)
        self.assertEqual(inner[-len(argv) - 1], workdir)


class SessionsTest(unittest.TestCase):
    """host.py `interactive_others`: the other users' terminal sessions idle under five minutes, read from `w -s` by
    its header (2026-12-02). The course host of 2026-12-01 prints no FROM column, and its sessions run `sshd-session:
    ...`: reading the fourth field took the command for the idle time, and `int('sshd-session')` stopped the
    scheduler at once."""
    NO_FROM = (" 14:02:11 up 9 days,  3:01,  4 users,  load average: 70.12, 68.30, 66.01\n"
               "USER     TTY        IDLE WHAT\n"
               "alice    pts/0      1:02m sshd-session: alice [priv]\n"
               "bob      pts/1       3:10  sshd-session: bob@pts/1\n"
               "carol    pts/2      12.00s -bash\n"
               "me       pts/3       0.50s python3.12 host.py run R\n"
               "dave     pts/4      2days  tmux: client\n")
    WITH_FROM = (" 14:02:11 up 9 days,  3:01,  3 users,  load average: 1.00, 1.00, 1.00\n"
                 "USER     TTY      FROM             IDLE WHAT\n"
                 "alice    pts/0    10.0.0.1         1:02m sshd-session: alice\n"
                 "bob      pts/1    10.0.0.2          3:10  vim x\n"
                 "carol    pts/2    -                 6:00  -bash\n")

    def test_the_columns_come_from_the_header(self):
        self.assertEqual(host.parse_w(self.NO_FROM, "me"), 2)          # bob (3 min), carol (12 s)
        self.assertEqual(host.parse_w(self.WITH_FROM, "me"), 1)        # bob; carol idles 6 min
        self.assertEqual(host.parse_w("", "me"), 0)

    def test_the_idle_forms_of_procps(self):
        for idle, recent in (("12.00s", True), ("4:59", True), ("5:00", False), ("2:03m", False), ("3days", False),
                             ("?", True), ("sshd-session:", True)):
            with self.subTest(idle=idle):
                self.assertIs(host.idle_recent(idle), recent)


class PackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="campaign-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def put(self, rel, text="x"):
        p = os.path.join(self.tmp, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_pack_takes_what_finish_reads_and_no_database(self):
        res = "job/run/results/asap7/n/min_s1/"
        for rel in ("job/rows/J.json", "job/logs/status.txt", "job/img/J.png", "job/lec/J.yml", "job/cfg/J.mk",
                    "job/sdc/n.sdc", "job/designs/n.v", "job/jobs/J.json", res + "6_final_lec.v", res + "6_final.odb",
                    res + "6_final.def", "job/run/objects/asap7/n/min_s1/6_final_lec_test.yml",
                    "job/run/objects/asap7/n/min_s1/other.tcl", "job/run/logs/asap7/n/min_s1/2_1_floorplan.log",
                    "job/run/reports/asap7/n/min_s1/6_finish.rpt", "logs/runner.log", "job/tmp/J/x"):
            self.put(rel)
        with open(os.devnull, "w") as quiet:
            old, sys.stdout = sys.stdout, quiet
            try:
                host.cmd_pack(type("A", (), {"round": self.tmp})())
            finally:
                sys.stdout = old
        with tarfile.open(os.path.join(self.tmp, "back.tar")) as tar:
            names = set(tar.getnames())
        self.assertIn(res + "6_final_lec.v", names)
        self.assertIn("job/run/objects/asap7/n/min_s1/6_final_lec_test.yml", names)
        self.assertIn("job/run/logs/asap7/n/min_s1/2_1_floorplan.log", names)
        self.assertIn("logs/runner.log", names)
        for gone in (res + "6_final.odb", res + "6_final.def", "job/run/objects/asap7/n/min_s1/other.tcl", "job/tmp/J/x"):
            self.assertNotIn(gone, names)
        dst = finish.unpack(self.tmp)
        self.assertTrue(os.path.isfile(os.path.join(dst, "rows", "J.json")))

    def test_unpack_refuses_what_is_not_a_file_of_the_round(self):
        for name, kind in (("../x", tarfile.REGTYPE), ("/etc/x", tarfile.REGTYPE), ("other/x", tarfile.REGTYPE),
                           ("job/link", tarfile.SYMTYPE)):
            with self.subTest(name):
                with tarfile.open(os.path.join(self.tmp, "back.tar"), "w") as tar:
                    info = tarfile.TarInfo(name)
                    info.type = kind
                    if kind == tarfile.SYMTYPE:
                        info.linkname = "/etc/passwd"
                    tar.addfile(info, io.BytesIO(b""))
                with self.assertRaises(ValueError):
                    finish.unpack(self.tmp)


class ValidityTest(unittest.TestCase):
    def test_the_rule_on_a_row(self):
        with open(os.path.join(EXJOB_DIR, "rows", EXJOB + ".json"), encoding="utf-8") as fh:
            row = json.load(fh)
        self.assertEqual(finish.row_validity(row), (True, None))
        for name, change in (("exit", {"rc": 2}), ("DRC", {"drc": 3}), ("the flow's check", {"lec": ["6_final:DIFFERENT"]}),
                             ("no flow check", {"lec": []}),
                             ("the reference check", {"lec_reference": dict(row["lec_reference"], verdict="DIFFERENT")}),
                             ("status", {"status": "failed"})):
            with self.subTest(name):
                valid, why = finish.row_validity(dict(row, **change))
                self.assertFalse(valid)
                self.assertTrue(why)


if __name__ == "__main__":
    unittest.main(verbosity=2)
