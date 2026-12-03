"""Tests of scripts/gate.py with stand-in legs, and of the planted line against the real sweep."""

import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import gate  # noqa: E402
from test_repo import git_env  # noqa: E402


def python(code):
    return [sys.executable, "-I", "-c", code]


PASS = python("print('leg output')")
FAIL = python("import sys; print('leg broke'); sys.exit(3)")
SLEEP = python("import time; time.sleep(60)")
# The stand-in tree id of the tests that do not run git; the real ones build a throwaway repository.
FAKE_TREE = "a" * 40
# Every test's history goes to a temp file, never the real one under the git common dir; only the
# history_path tests call the real function.
REAL_HISTORY_PATH = gate.history_path
HISTORY_DIR = Path(tempfile.mkdtemp(prefix="gate-history-"))
HISTORY_PATCH = mock.patch.object(gate, "history_path", lambda root: HISTORY_DIR / gate.HISTORY)


def setUpModule():
    HISTORY_PATCH.start()


def tearDownModule():
    HISTORY_PATCH.stop()
    shutil.rmtree(HISTORY_DIR, ignore_errors=True)


def meet(mine, other):
    """A leg that passes only while the other leg runs too."""
    return python(
        "import pathlib, sys, time\n"
        "pathlib.Path(%r).write_text('x')\n"
        "end = time.monotonic() + 20\n"
        "while not pathlib.Path(%r).exists():\n"
        "    if time.monotonic() > end: sys.exit(1)\n"
        "    time.sleep(0.05)\n" % (mine, other)
    )


class RunGateTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp(prefix="gate-"))
        self.addCleanup(shutil.rmtree, self.out, True)
        # These tests need no git; the tree id has its own tests, on throwaway repositories, below.
        patcher = mock.patch.object(gate, "tree_id", return_value=FAKE_TREE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_gate(self, stages):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            passed = gate.run_gate(stages, ROOT, self.out)
        return passed, buffer.getvalue(), (self.out / gate.STATUS).read_text(encoding="utf-8").splitlines()

    def test_every_leg_passing_passes(self):
        passed, output, status = self.run_gate([[gate.Leg("a", PASS), gate.Leg("b", PASS)]])
        self.assertTrue(passed)
        self.assertRegex(status[-1], r"^# gate passed, \d+\.\d s, tree " + FAKE_TREE + "$")
        self.assertEqual(output.splitlines(), status)
        self.assertIn("leg output", (self.out / "a.log").read_text(encoding="utf-8"))

    def test_a_load_only_count_in_a_leg_output_shows_in_its_pass_line(self):
        loaded = python("print('# files 9, tests 9, failed 0, skipped 0, load-only 2')")
        passed, _, status = self.run_gate([[gate.Leg("a", loaded), gate.Leg("b", PASS)]])
        self.assertTrue(passed)
        self.assertTrue(any(re.match(r"^PASS a \d+\.\d s, load-only 2$", line) for line in status), status)
        self.assertTrue(any(re.match(r"^PASS b \d+\.\d s$", line) for line in status), status)

    def test_a_failed_leg_is_named_and_the_others_still_run(self):
        passed, _, status = self.run_gate([[gate.Leg("bad", FAIL)], [gate.Leg("later", PASS)]])
        self.assertFalse(passed)
        self.assertRegex(status[-1], r"^# gate failed: bad, \d+\.\d s$")
        self.assertIn("START later", status)
        self.assertIn("leg broke", (self.out / "bad.log").read_text(encoding="utf-8"))
        self.assertTrue(any(line.startswith("FAIL bad: exit 3, expected 0") for line in status), status)

    def test_a_leg_that_must_fail_passes_on_its_exit_code(self):
        self.assertTrue(self.run_gate([[gate.Leg("control", FAIL, expected=3)]])[0])

    def test_a_control_that_passed_fails_the_gate(self):
        self.assertFalse(self.run_gate([[gate.Leg("control", PASS, expected=3)]])[0])

    def test_the_marker_must_be_in_the_output(self):
        self.assertTrue(self.run_gate([[gate.Leg("a", PASS, marker="leg output")]])[0])
        passed, _, status = self.run_gate([[gate.Leg("a", PASS, marker="other text")]])
        self.assertFalse(passed)
        self.assertTrue(any("other text" in line for line in status), status)

    def counted(self, code, **fields):
        leg = gate.Leg("tests", python(code), count_re=gate.RUN_TESTS_COUNT, **fields)
        return self.run_gate([[leg]])

    def test_a_counted_leg_that_prints_no_count_fails_naming_the_leg(self):
        passed, _, status = self.counted("print('leg output')")
        self.assertFalse(passed)
        self.assertTrue(any(line.startswith("FAIL tests: printed no count matching ") for line in status), status)
        self.assertRegex(status[-1], r"^# gate failed: tests, ")

    def test_a_counted_leg_that_counts_zero_fails(self):
        passed, _, status = self.counted("print('# files 3, tests 0, failed 0, skipped 3')")
        self.assertFalse(passed)
        self.assertTrue(any(line.startswith("FAIL tests: count 0 from ") for line in status), status)

    def test_the_last_count_line_decides(self):
        self.assertFalse(self.counted("print('# files 1, tests 5, failed 0, skipped 0'); print('# files 1, tests 0, failed 0, skipped 0')")[0])
        passed, _, status = self.counted("print('# files 1, tests 0, failed 0, skipped 0'); print('# files 1, tests 5, failed 0, skipped 0')")
        self.assertTrue(passed, status)

    def test_a_crlf_log_is_counted_by_a_line_end_anchored_regex(self):
        crlf = python("import sys; sys.stdout.buffer.write(b'x\\r\\n# files 4, findings 0\\r\\n')")
        passed, _, status = self.run_gate([[gate.Leg("sweep", crlf, count_re=r"^# files (\d+), findings \d+$")]])
        self.assertTrue(passed, status)
        self.assertTrue(any(re.match(r"^PASS sweep \d+\.\d s, count 4$", line) for line in status), status)

    def test_skipped_files_are_counted_apart_from_the_passing_count(self):
        code = (
            "print('SKIP tests/test_a.py: 6 tests, 6 skipped [0.1 s]')\n"
            "print('  skipped test_x (T): shellcheck not on PATH')\n"
            "print('PASS tests/test_b.py: 7 tests [0.1 s]')\n"
            "print('SKIP tests/c.tests.ps1: # skipped 1 PowerShell test file: pwsh not found, 1 skipped [0.0 s]')\n"
            "print('# files 3, tests 7, failed 0, skipped 7')"
        )
        passed, _, status = self.counted(code, skip_files=True)
        self.assertTrue(passed, status)
        self.assertTrue(any(re.match(r"^PASS tests \d+\.\d s, count 7, skipped files 2$", line) for line in status), status)

    def test_a_load_only_leg_keeps_its_count_from_the_rerun(self):
        code = (
            "print('FAIL tests/test_a.py: 1 tests, exit 1 [0.1 s]')\n"
            "print('LOAD-ONLY tests/test_a.py: failed in the shared run, passed alone [0.1 s]')\n"
            "print('# files 9, tests 9, failed 0, skipped 0, load-only 1')"
        )
        passed, _, status = self.counted(code, skip_files=True)
        self.assertTrue(passed, status)
        self.assertTrue(any(re.match(r"^PASS tests \d+\.\d s, count 9, load-only 1$", line) for line in status), status)

    def test_legs_of_a_stage_run_at_the_same_time(self):
        first, second = str(self.out / "first"), str(self.out / "second")
        legs = [gate.Leg("a", meet(first, second)), gate.Leg("b", meet(second, first))]
        self.assertTrue(self.run_gate([legs])[0])

    def test_a_stage_starts_after_the_last_one_ended(self):
        _, _, status = self.run_gate([[gate.Leg("a", PASS)], [gate.Leg("b", PASS)]])
        ended = next(index for index, line in enumerate(status) if line.startswith("PASS a"))
        self.assertLess(ended, status.index("START b"))

    def test_a_leg_over_the_limit_fails_and_is_killed(self):
        beats = self.out / "beats"
        beating = python(
            "import pathlib, time\n"
            "for beat in range(400):\n"
            "    pathlib.Path(%r).write_text(str(beat))\n"
            "    time.sleep(0.05)\n" % str(beats)
        )
        started = time.monotonic()
        with mock.patch.object(gate, "LEG_TIMEOUT", 2):
            passed, _, status = self.run_gate([[gate.Leg("slow", beating)]])
        self.assertFalse(passed)
        self.assertLess(time.monotonic() - started, 15)
        self.assertTrue(any(line.startswith("FAIL slow: timeout after 2 s") for line in status), status)
        last = beats.read_bytes() if beats.exists() else None
        time.sleep(0.5)
        self.assertEqual(beats.read_bytes() if beats.exists() else None, last, "the leg is still running")

    def test_a_leg_that_cannot_start_fails_the_gate(self):
        passed, _, status = self.run_gate([[gate.Leg("gone", [str(self.out / "no-such-program")])]])
        self.assertFalse(passed)
        self.assertTrue(any(line.startswith("FAIL gone: cannot start") for line in status), status)

    def test_an_empty_gate_fails(self):
        self.assertFalse(self.run_gate([])[0])

    def test_a_skipped_leg_prints_its_reason_runs_nothing_and_is_counted(self):
        skipped = gate.Leg("wsl", PASS, skip="wsl not on PATH")
        passed, _, status = self.run_gate([[gate.Leg("a", PASS), skipped]])
        self.assertTrue(passed, status)
        self.assertIn("SKIP wsl: wsl not on PATH", status)
        self.assertNotIn("START wsl", status)
        self.assertFalse((self.out / "wsl.log").exists())
        self.assertRegex(status[-1], r"^# gate passed, \d+\.\d s, skipped 1, tree " + FAKE_TREE + "$")

    def test_a_gate_whose_every_leg_is_skipped_fails(self):
        passed, _, status = self.run_gate([[gate.Leg("a", PASS, skip="why")]])
        self.assertFalse(passed)
        self.assertRegex(status[-1], r"^# gate failed: no leg ran, ")

    def test_notes_follow_the_tree_line(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            gate.run_gate([[gate.Leg("a", PASS)]], ROOT, self.out, notes=["denylist: none"])
        status = (self.out / gate.STATUS).read_text(encoding="utf-8").splitlines()
        self.assertEqual(status[:2], ["TREE " + FAKE_TREE, "denylist: none"])

    def test_an_exact_count_must_match(self):
        regex = r"^# files \d+, findings (\d+)$"
        two = python("import sys; print('# files 1, findings 2'); sys.exit(1)")
        passed, _, status = self.run_gate([[gate.Leg("c", two, expected=1, count_re=regex, exact=1)]])
        self.assertFalse(passed)
        self.assertTrue(any(line.startswith("FAIL c: count 2 from ") and "expected 1" in line for line in status), status)
        one = python("import sys; print('# files 1, findings 1'); sys.exit(1)")
        self.assertTrue(self.run_gate([[gate.Leg("c", one, expected=1, count_re=regex, exact=1)]])[0])

    def test_interrupted_gate_stops_its_legs(self):
        beats = self.out / "started"
        leg = gate.Leg("slow", python("import pathlib, time; pathlib.Path(%r).write_text('x'); time.sleep(60)" % str(beats)))

        def interrupted(futures):
            deadline = time.monotonic() + 30
            while not beats.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            raise KeyboardInterrupt

        started = time.monotonic()
        with mock.patch.object(gate, "collect", interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.run_gate([[leg]])
        self.assertLess(time.monotonic() - started, 30, "the gate waited for the leg")


class StagesTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp(prefix="gate-"))
        self.addCleanup(shutil.rmtree, self.out, True)
        self.args = mock.Mock(denylist="deny.txt", distro="Ubuntu", changed_modules=False)

    def names(self, stages):
        return [[leg.name for leg in stage] for stage in stages]

    def legs(self):
        return {leg.name: leg for stage in gate.build_stages(self.args, ROOT, self.out) for leg in stage}

    def windows(self, wsl="/x/wsl.exe"):
        """Patches that make build_stages see Windows, with `wsl` at that path (None: not on PATH)."""
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(gate.os, "name", "nt"))
        stack.enter_context(mock.patch.object(gate, "wsl_path", return_value="/x"))
        stack.enter_context(mock.patch.object(gate.shutil, "which", lambda name: wsl if name == "wsl" else None))
        return stack

    def test_the_suites_never_run_at_the_same_time(self):
        with self.windows():
            self.assertEqual(
                self.names(gate.build_stages(self.args, ROOT, self.out)),
                [["tests", "control", "sweep", "sweep-control"], ["wsl"]],
            )

    def test_no_linux_leg_off_windows(self):
        with mock.patch.object(gate.os, "name", "posix"):
            self.assertEqual(len(gate.build_stages(self.args, ROOT, self.out)), 1)

    def test_no_wsl_on_windows_skips_the_linux_leg(self):
        with self.windows(wsl=None):
            stages = gate.build_stages(self.args, ROOT, self.out)
        self.assertEqual(self.names(stages)[-1], ["wsl"])
        self.assertEqual(stages[-1][0].skip, "wsl not on PATH")

    def test_wsl_on_windows_runs_the_linux_leg(self):
        with self.windows():
            leg = gate.build_stages(self.args, ROOT, self.out)[-1][0]
        self.assertIsNone(leg.skip)
        self.assertEqual(leg.command[:3], ["wsl", "-d", "Ubuntu"])

    def test_the_legs_use_this_interpreter(self):
        for name in ("tests", "control", "sweep", "sweep-control"):
            self.assertEqual(self.legs()[name].command[0], sys.executable, name)

    def test_the_controls_ask_for_their_control(self):
        self.assertIn("--control", self.legs()["control"].command)
        self.assertEqual(self.legs()["sweep-control"].expected, 1)
        self.assertEqual(self.legs()["control"].marker, "# control: caught")

    def test_no_claude_runs_the_suite_with_no_claude(self):
        legs = {leg.name: leg for stage in gate.build_stages(self.args, ROOT, self.out, claude=False) for leg in stage}
        self.assertIn("--no-claude", legs["tests"].command)
        self.assertNotIn("--no-claude", legs["control"].command)
        self.assertNotIn("--no-claude", self.legs()["tests"].command)

    def test_every_leg_has_a_count(self):
        with self.windows():
            legs = {leg.name: leg for stage in gate.build_stages(self.args, ROOT, self.out) for leg in stage}
        self.assertEqual(sorted(name for name, leg in legs.items() if leg.count_re is None), [])
        self.assertEqual(sorted(name for name, leg in legs.items() if leg.skip_files), ["tests", "wsl"])
        self.assertEqual(legs["wsl"].count_re, gate.RUN_TESTS_COUNT)
        self.assertEqual(legs["tests"].count_re, gate.RUN_TESTS_COUNT)

    def tool(self, *command, cwd=None):
        done = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", *map(str, command)],
            cwd=str(cwd or ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            timeout=120,
        )
        return done.stdout

    def test_the_tests_count_reads_the_real_runner(self):
        root = self.out / "root"
        (root / "scripts").mkdir(parents=True)
        (root / "tests").mkdir()
        shutil.copy(ROOT / "scripts" / "run_tests.py", root / "scripts" / "run_tests.py")
        (root / "scripts" / "run_tests.min").write_text("1\n", encoding="utf-8")
        (root / "tests" / "test_one.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n    def test_b(self): pass\nunittest.main()\n",
            encoding="utf-8",
        )
        output = self.tool(root / "scripts" / "run_tests.py", cwd=root)
        self.assertEqual(gate.last_count(self.legs()["tests"].count_re, output), 2, output)

    def test_the_control_count_reads_the_real_control(self):
        output = self.tool(ROOT / "scripts" / "run_tests.py", "--control")
        self.assertEqual(gate.last_count(self.legs()["control"].count_re, output), 1, output)

    def test_the_sweep_counts_read_the_real_sweep(self):
        clean = self.out / "clean.md"
        clean.write_text("nothing here\n", encoding="utf-8")
        output = self.tool(ROOT / "scripts" / "sweep.py", "--no-denylist", clean)
        self.assertEqual(gate.last_count(self.legs()["sweep"].count_re, output), 1, output)
        output = self.tool(ROOT / "scripts" / "sweep.py", "--no-denylist", clean, gate.plant(self.out))
        self.assertEqual(gate.last_count(self.legs()["sweep"].count_re, output), 2, output)
        self.assertEqual(gate.last_count(self.legs()["sweep-control"].count_re, output), 1, output)

    def test_the_denylist_reaches_both_sweeps(self):
        for name in ("sweep", "sweep-control"):
            self.assertIn("deny.txt", self.legs()[name].command)

    def test_wsl_path(self):
        # Built here because the sweep flags a drive path.
        self.assertEqual(gate.wsl_path("F" + ":" + r"\Worktrees\tree"), "/m" + "nt/f/Worktrees/tree")

    def test_the_planted_line_is_caught_by_the_real_sweep(self):
        planted = gate.plant(self.out)
        done = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", str(ROOT / "scripts" / "sweep.py"), "--no-denylist", str(planted)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
        )
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(planted.name, done.stdout)

    def test_no_release_leg_without_release(self):
        self.assertNotIn("denylist-control", self.legs())


def never(*args, **kwargs):
    raise AssertionError("the gate ran")


class PublicGateTests(unittest.TestCase):
    """The gate with no private inputs, and `--release`. Every call of main patches what runs legs."""

    def setUp(self):
        self.out = Path(tempfile.mkdtemp(prefix="gate-"))
        self.addCleanup(shutil.rmtree, self.out, True)

    def main(self, argv):
        """(exit code, stdout, stderr, the stages run_gate got, its notes); nothing runs."""
        seen = {}

        def fake_run_gate(stages, root, out, notes=(), **kwargs):
            seen["stages"], seen["notes"] = stages, list(notes)
            return True

        stdout, stderr = io.StringIO(), io.StringIO()
        # The refusal has its own tests (SameTreeTests); here it would compute the real checkout's tree id.
        with mock.patch.object(gate, "run_gate", fake_run_gate), mock.patch.object(gate, "refuse_rerun", return_value=False):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                try:
                    code = gate.main(argv + ["--out", str(self.out)])
                except SystemExit as exit:
                    code = exit.code
        return code, stdout.getvalue(), stderr.getvalue(), seen.get("stages"), seen.get("notes")

    def refused(self, argv):
        """main must exit 2 before building or running anything; returns its stderr."""
        with mock.patch.object(gate, "build_stages", never):
            code, _, stderr, stages, _ = self.main(argv)
        self.assertEqual(code, 2, stderr)
        self.assertIsNone(stages)
        return stderr

    def legs(self, stages):
        return {leg.name: leg for stage in stages for leg in stage}

    def denylist(self, *terms):
        path = self.out / "deny.txt"
        path.write_text("# a comment\n" + "".join(term + "\n" for term in terms), encoding="utf-8")
        return str(path)

    def which(self, *found):
        """shutil.which as seen by the gate: only the names in `found` are on PATH."""
        return mock.patch.object(gate.shutil, "which", lambda name: "/x/" + name if name in found else None)

    def test_no_inputs_builds_the_gate(self):
        with self.which("claude", "wsl"):
            code, _, _, stages, _ = self.main([])
        self.assertEqual(code, 0)
        self.assertEqual([leg.name for leg in stages[0]], ["tests", "control", "sweep", "sweep-control"])
        self.assertTrue(all(leg.skip is None for leg in stages[0]))

    def test_the_line_loss_flags_are_gone(self):
        for flag in ("--source", "--manifest"):
            with self.subTest(flag):
                self.assertIn("unrecognized arguments", self.refused([flag, "x"]))

    def test_no_claude_on_path_runs_the_suite_with_no_claude_and_says_so(self):
        with self.which("wsl"):
            _, _, _, stages, notes = self.main([])
        self.assertIn("claude: not on PATH, the suite runs with --no-claude", notes)
        self.assertIn("--no-claude", self.legs(stages)["tests"].command)

    def test_claude_on_path_runs_the_whole_suite(self):
        with self.which("claude", "wsl"):
            _, _, _, stages, notes = self.main([])
        self.assertFalse(any(note.startswith("claude:") for note in notes), notes)
        self.assertNotIn("--no-claude", self.legs(stages)["tests"].command)

    def test_no_denylist_prints_none(self):
        code, _, _, stages, notes = self.main([])
        self.assertEqual(code, 0)
        self.assertIn("denylist: none", notes)
        legs = self.legs(stages)
        for name in ("sweep", "sweep-control"):
            self.assertIn("--no-denylist", legs[name].command, name)
            self.assertNotIn("--denylist", legs[name].command, name)

    def test_a_denylist_prints_no_none_note(self):
        _, _, _, stages, notes = self.main(["--denylist", self.denylist("someterm")])
        self.assertNotIn("denylist: none", notes)
        self.assertIn("--denylist", self.legs(stages)["sweep"].command)

    def test_release_requires_denylist(self):
        self.assertIn("--release requires --denylist", self.refused(["--release"]))

    def test_release_fails_on_empty_denylist(self):
        self.assertIn("denylist has no terms", self.refused(["--release", "--denylist", self.denylist()]))

    def test_release_fails_on_a_missing_denylist(self):
        self.assertIn("denylist not found", self.refused(["--release", "--denylist", str(self.out / "gone.txt")]))

    def test_release_plants_denylist_term(self):
        # Built at run time: no literal term in this file.
        term = "".join(("pla", "nted", "qx", str(os.getpid())))
        deny = self.denylist(term)
        code, _, _, stages, _ = self.main(["--release", "--denylist", deny])
        self.assertEqual(code, 0)
        leg = self.legs(stages)["denylist-control"]
        self.assertEqual((leg.expected, leg.exact), (1, 1))
        self.assertIn(deny, leg.command)
        planted = Path(leg.command[-1])
        self.assertIn(term, planted.read_text(encoding="utf-8"))
        self.assertEqual(leg.marker, planted.name)
        # The leg passes against the real sweep.
        log = self.out / "denylist-control.log"
        with open(log, "wb") as handle:
            done = subprocess.run(leg.command, cwd=str(ROOT), stdout=handle, stderr=subprocess.STDOUT, timeout=120)
        self.assertIsNone(gate.judge(leg, done.returncode, 0.0, log), log.read_text(encoding="utf-8", errors="replace"))

    def test_release_plants_a_term_the_sweep_finds_once(self):
        tail = "".join(("qz", str(os.getpid())))
        # Planting the first term would also match the second: two findings.
        deny = self.denylist("ab" + tail, "b" + tail)
        _, _, _, stages, _ = self.main(["--release", "--denylist", deny])
        planted = Path(self.legs(stages)["denylist-control"].command[-1]).read_text(encoding="utf-8")
        self.assertIn("b" + tail, planted)
        self.assertNotIn("ab" + tail, planted)

    def test_release_refuses_a_denylist_with_no_plantable_term(self):
        self.assertIn("no term to plant", self.refused(["--release", "--denylist", self.denylist(r"\d{9}x")]))

    def test_the_release_note_and_the_term_stay_out_of_the_output(self):
        term = "".join(("sec", "retq", str(os.getpid())))
        code, stdout, stderr, _, notes = self.main(["--release", "--denylist", self.denylist(term)])
        self.assertEqual(code, 0)
        self.assertNotIn(term, stdout + stderr + "".join(notes))


    def test_every_run_appends_one_history_line(self):
        history = self.out / "history" / gate.HISTORY
        tree = "b" * 40
        for outcome, failed in (("fail", ["tests"]), ("pass", [])):
            with self.subTest(outcome=outcome):
                def fake_stage(legs, root, out, status):
                    return [name for name in failed if name in [leg.name for leg in legs]]

                with mock.patch.object(gate, "history_path", lambda root: history), \
                        mock.patch.object(gate, "tree_id", return_value=tree), \
                        mock.patch.object(gate, "run_stage", fake_stage), contextlib.redirect_stdout(io.StringIO()):
                    code = gate.main(["--out", str(self.out)])
                self.assertEqual(code, 0 if outcome == "pass" else 1)
        self.assertTrue(history.is_file(), "no history written")
        lines = history.read_bytes().decode("utf-8").split("\n")
        self.assertEqual(lines[-1], "")
        rows = [line.split("\t") for line in lines[:-1]]
        self.assertEqual([len(row) for row in rows], [7, 7])
        self.assertEqual([row[4] for row in rows], ["fail", "pass"])
        self.assertEqual({(row[1], row[2], row[5]) for row in rows}, {(str(ROOT), tree, "-")})
        self.assertEqual(len({row[3] for row in rows}), 1)
        self.assertRegex(rows[0][3], r"^[0-9a-f]{64}$")


def forget(function, path, error):
    """shutil.rmtree handler: git object files are read-only on Windows."""
    os.chmod(path, 0o700)
    function(path)


def git(repo, *args):
    done = subprocess.run(
        ["git", *map(str, args)],
        cwd=str(repo),
        env=git_env(Path(repo)),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        check=True,
    )
    return done.stdout.replace("\r\n", "\n").strip()


def init_repo(path):
    path.mkdir()
    git(path, "init", "-q")
    for key, value in (("user.name", "t"), ("user.email", "t"), ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
        git(path, "config", key, value)
    (path / ".gitignore").write_text("ignored/\n__pycache__/\n", encoding="utf-8", newline="\n")
    (path / "a.txt").write_text("a\n", encoding="utf-8", newline="\n")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "base")


class TreeRepoCase(unittest.TestCase):
    """A throwaway repository with one commit; the working tree is clean."""

    # A class that sets this copies one repository built once per class, which saves its git starts per test.
    copy_template = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if cls.copy_template:
            cls.template_base = Path(tempfile.mkdtemp(prefix="gate-template-"))
            cls.addClassCleanup(shutil.rmtree, cls.template_base, False, forget)
            init_repo(cls.template_base / "repo")

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="gate-"))
        self.addCleanup(shutil.rmtree, self.base, False, forget)
        self.repo = self.base / "repo"
        if self.copy_template:
            shutil.copytree(self.template_base / "repo", self.repo)
        else:
            init_repo(self.repo)
        self.idx = self.base / "idx"
        self.idx.mkdir()

    def head_tree(self):
        return git(self.repo, "rev-parse", "HEAD^{tree}")

    def tree(self):
        return gate.tree_id(self.repo, self.idx)

    def write(self, name, text="x\n"):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


class TreeIdTests(TreeRepoCase):
    def test_a_clean_tree_has_the_id_of_head(self):
        self.assertEqual(self.tree(), self.head_tree())

    def test_the_same_content_committed_has_the_same_id(self):
        self.write("b.txt")
        (self.repo / "a.txt").unlink()
        before = self.tree()
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "next")
        self.assertEqual(before, self.head_tree())

    def test_an_untracked_file_changes_the_id(self):
        before = self.tree()
        self.write("new.txt")
        self.assertNotEqual(self.tree(), before)

    def test_an_ignored_file_does_not_change_the_id(self):
        before = self.tree()
        self.write("ignored/x.txt")
        self.write("__pycache__/y.pyc")
        self.assertEqual(self.tree(), before)

    def test_a_tracked_file_that_is_ignored_stays_in_the_id(self):
        self.write("ignored/forced.txt")
        git(self.repo, "add", "-f", "ignored/forced.txt")
        git(self.repo, "commit", "-q", "-m", "forced")
        self.write("ignored/forced.txt", "edited\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "edited")
        self.assertEqual(self.tree(), self.head_tree())

    def test_the_real_index_is_untouched(self):
        self.write("new.txt")
        (self.repo / "a.txt").write_text("changed\n", encoding="utf-8", newline="\n")
        status = git(self.repo, "status", "--porcelain")
        index = (self.repo / ".git" / "index").read_bytes()
        self.tree()
        self.assertEqual(git(self.repo, "status", "--porcelain"), status)
        self.assertIn("?? new.txt", status)
        self.assertEqual((self.repo / ".git" / "index").read_bytes(), index)

    def test_a_repository_without_a_commit_fails_closed(self):
        empty = self.base / "empty"
        empty.mkdir()
        git(empty, "init", "-q")
        with self.assertRaisesRegex(gate.TreeError, "^cannot compute tree id: "):
            gate.tree_id(empty, self.idx)

    def test_a_folder_that_is_not_a_repository_fails_closed(self):
        plain = self.base / "plain"
        plain.mkdir()
        with self.assertRaisesRegex(gate.TreeError, "^cannot compute tree id: "):
            gate.tree_id(plain, self.idx)

    def test_a_missing_git_fails_closed(self):
        with mock.patch.object(gate.subprocess, "run", side_effect=FileNotFoundError("git")):
            with self.assertRaisesRegex(gate.TreeError, "^cannot compute tree id: "):
                self.tree()

    def test_a_git_that_times_out_fails_closed(self):
        with mock.patch.object(gate.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 1)):
            with self.assertRaisesRegex(gate.TreeError, "^cannot compute tree id: git read-tree: "):
                self.tree()

    def test_a_git_that_prints_no_tree_id_fails_closed(self):
        done = subprocess.CompletedProcess([], 0, stdout="not an id\n", stderr="")
        with mock.patch.object(gate.subprocess, "run", return_value=done):
            with self.assertRaisesRegex(gate.TreeError, "^cannot compute tree id: "):
                self.tree()

    def test_every_git_step_must_succeed(self):
        real = subprocess.run
        for step in ("read-tree", "add", "write-tree"):

            def broken(command, *args, _step=step, **kwargs):
                if command[1] == _step:
                    return subprocess.CompletedProcess(command, 128, stdout="", stderr="fatal: boom")
                return real(command, *args, **kwargs)

            with self.subTest(step), mock.patch.object(gate.subprocess, "run", broken):
                with self.assertRaisesRegex(gate.TreeError, "^cannot compute tree id: .*boom"):
                    self.tree()


class GateTreeTests(TreeRepoCase):
    def run_in(self, root, stages, out=None):
        out = out or self.base / "out"
        out.mkdir(exist_ok=True)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            passed = gate.run_gate(stages, root, out)
        return passed, buffer.getvalue(), (out / gate.STATUS).read_text(encoding="utf-8").splitlines()

    def test_the_status_names_the_tree_before_the_first_leg_and_after_the_last(self):
        passed, output, status = self.run_in(self.repo, [[gate.Leg("a", PASS)], [gate.Leg("b", PASS)]])
        tree = self.head_tree()
        self.assertTrue(passed, status)
        self.assertEqual(status[0], "TREE " + tree)
        self.assertEqual(status[1], "START a")
        self.assertRegex(status[-1], r"^# gate passed, \d+\.\d s, tree " + tree + "$")
        self.assertEqual(output.splitlines(), status)

    def test_a_change_during_the_run_fails_a_gate_whose_legs_all_passed(self):
        writer = python("import pathlib; pathlib.Path('late.txt').write_text('x')")
        passed, _, status = self.run_in(self.repo, [[gate.Leg("a", writer)]])
        before = self.head_tree()
        after = self.tree()
        self.assertNotEqual(before, after)
        self.assertFalse(passed)
        self.assertIn("PASS a", " ".join(status))
        self.assertIn("tree changed during the gate: %s -> %s" % (before, after), status)
        self.assertRegex(status[-1], r"^# gate failed: tree, \d+\.\d s$")
        self.assertFalse(any(line.startswith("# gate passed") for line in status), status)

    def test_an_ignored_file_written_by_a_leg_does_not_fail_the_gate(self):
        writer = python("import pathlib; p = pathlib.Path('__pycache__'); p.mkdir(); (p / 'x.pyc').write_text('x')")
        passed, _, status = self.run_in(self.repo, [[gate.Leg("a", writer)]])
        self.assertTrue(passed, status)
        self.assertTrue((self.repo / "__pycache__" / "x.pyc").exists())

    def test_a_git_failure_before_the_first_leg_fails_the_gate_and_runs_no_leg(self):
        plain = self.base / "plain"
        plain.mkdir()
        passed, _, status = self.run_in(plain, [[gate.Leg("a", PASS)]])
        self.assertFalse(passed)
        self.assertRegex(status[0], r"^cannot compute tree id: ")
        self.assertFalse(any(line.startswith("START") for line in status), status)
        self.assertRegex(status[-1], r"^# gate failed: tree, \d+\.\d s$")

    def test_a_git_failure_after_the_last_leg_fails_the_gate(self):
        ids = [FAKE_TREE, gate.TreeError("cannot compute tree id: boom")]
        with mock.patch.object(gate, "tree_id", side_effect=ids):
            passed, _, status = self.run_in(self.repo, [[gate.Leg("a", PASS)]])
        self.assertFalse(passed)
        self.assertIn("PASS a", " ".join(status))
        self.assertIn("cannot compute tree id: boom", status)
        self.assertRegex(status[-1], r"^# gate failed: tree, ")

    def test_the_request_line_follows_the_notes(self):
        key = "k" * 64
        out = self.base / "out"
        out.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            passed = gate.run_gate([[gate.Leg("a", PASS)]], self.repo, out, notes=["mode: full", "denylist: none"],
                                   request=key)
        status = (out / gate.STATUS).read_text(encoding="utf-8").splitlines()
        self.assertTrue(passed, status)
        self.assertEqual(status[:4], ["TREE " + self.head_tree(), "mode: full", "denylist: none", "request " + key])

    def test_an_out_folder_inside_the_repository_is_not_part_of_the_tree(self):
        passed, _, status = self.run_in(self.repo, [[gate.Leg("a", PASS)]], out=self.repo / "gate-out")
        self.assertTrue(passed, status)
        self.assertEqual(status[0], "TREE " + self.head_tree())


# Lines each of two processes appends at once; enough that two writes per line would interleave.
APPENDS = 1000
APPENDER = """import pathlib, sys, time
sys.path.insert(0, sys.argv[1])
import gate
path, tag, count, start = pathlib.Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), pathlib.Path(sys.argv[5])
(start.parent / ("ready-" + tag)).write_text("x")
end = time.monotonic() + 30
while not start.exists() and time.monotonic() < end:
    pass
for number in range(count):
    note = gate.append_history(path, pathlib.Path("/r" + tag * 40), "t" * 40, "%s-%d" % (tag, number), "pass", False, 1.5)
    if note is not None:
        sys.exit(note)
"""


class SameTreeTests(TreeRepoCase):
    """main refuses a rerun on a tree and request that already passed, and keeps a history. No real leg runs."""

    copy_template = True

    def setUp(self):
        super().setUp()
        self.out = self.base / "out"
        self.history = self.base / "history" / gate.HISTORY
        self.found = {"wsl"}   # the tools shutil.which finds; the request key holds them
        self.failing = False
        self.stage_calls = 0
        for target, value in (
            ("history_path", lambda root: self.history),
            ("run_stage", self.fake_stage),
        ):
            patcher = mock.patch.object(gate, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(gate.shutil, "which", lambda name: "/x/" + name if name in self.found else None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_stage(self, legs, root, out, status):
        self.stage_calls += 1
        for leg in legs:
            status.tell(("SKIP %s: %s" % (leg.name, leg.skip)) if leg.skip else "PASS %s 0.1 s, count 1" % leg.name)
        return [leg.name for leg in legs if self.failing and leg.skip is None]

    def gate(self, *argv):
        """(exit code, stdout, the number of stages run)."""
        before = self.stage_calls
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            try:
                code = gate.main([*argv, "--out", str(self.out)], root=self.repo)
            except Exception as error:   # a gate that crashes neither runs nor refuses
                self.fail("the gate raised %r" % error)
        return code, printed.getvalue(), self.stage_calls - before

    def status(self):
        return (self.out / gate.STATUS).read_bytes()

    def rows(self):
        self.assertTrue(self.history.is_file(), "no history written")
        lines = self.history.read_bytes().decode("utf-8").split("\n")
        self.assertEqual(lines[-1], "")
        return [line.split("\t") for line in lines[:-1]]

    def passed(self, *argv):
        code, printed, ran = self.gate(*argv)
        self.assertEqual((code, ran > 0), (0, True), printed)
        return printed

    def assert_reruns(self, *argv):
        code, printed, ran = self.gate(*argv)
        self.assertNotIn("already passed", printed)
        self.assertGreater(ran, 0, printed)
        self.assertEqual(code, 0, printed)

    def assert_refused(self, *argv):
        code, printed, ran = self.gate(*argv)
        self.assertEqual((code, ran), (0, 0), printed)
        self.assertIn("# gate already passed on tree %s " % self.head_tree(), printed)

    # A rerun is refused only on the same tree and request.

    def test_a_pass_on_the_same_tree_and_request_is_not_rerun(self):
        self.passed()
        before = self.status()
        code, printed, ran = self.gate()
        self.assertEqual((code, ran), (0, 0), printed)
        lines = printed.splitlines()
        self.assertEqual(lines[0], "# status %s" % (self.out / gate.STATUS))
        self.assertRegex(lines[1], r"^# gate already passed on tree %s \d+ s ago \(skipped 0\): # gate passed, .*, tree %s "
                                   r"\(rerun with --force\)$" % (self.head_tree(), self.head_tree()))
        self.assertEqual(lines[2], "# history %s" % self.history)
        self.assertEqual(len(lines), 3, lines)
        self.assertEqual(self.status(), before)
        rows = self.rows()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[-1][1:], [str(self.repo), self.head_tree(), rows[0][3], "same-tree", "-", "0.0"])

    def test_force_reruns_the_same_tree(self):
        self.passed()
        self.assert_reruns("--force")
        self.assertEqual(self.rows()[-1][4:6], ["pass", "forced"])

    def test_another_tree_reruns(self):
        self.passed()
        self.write("b.txt")
        self.assert_reruns()

    # Every request input forces a rerun.

    def denylist(self, text="term\n"):
        path = self.base / "deny.txt"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_a_denylist_none_pass_does_not_cover_a_denylist_run(self):
        self.passed()
        self.assert_reruns("--denylist", self.denylist())

    def test_a_changed_denylist_reruns(self):
        path = self.denylist("one\n")
        self.passed("--denylist", path)
        self.assert_refused("--denylist", path)
        self.denylist("two\n")
        self.assert_reruns("--denylist", path)

    def test_a_changed_modules_pass_does_not_cover_a_full_run(self):
        self.passed("--changed-modules", "--base", "HEAD")
        self.assert_reruns()

    def test_a_changed_modules_pass_on_another_base_reruns(self):
        git(self.repo, "branch", "start")
        self.passed("--changed-modules", "--base", "HEAD")
        self.assert_refused("--changed-modules", "--base", "HEAD")
        self.assert_reruns("--changed-modules", "--base", "start")

    def test_a_skipped_linux_leg_pass_does_not_cover_a_run_with_wsl(self):
        real = gate.build_stages

        def windows_stages(*args, **kwargs):
            # os.name only while the legs are built: a POSIX pathlib refuses to make paths while it reads "nt".
            with mock.patch.object(gate.os, "name", "nt"):
                return real(*args, **kwargs)

        with mock.patch.object(gate, "build_stages", windows_stages), \
                mock.patch.object(gate, "wsl_path", lambda path: "/mnt/" + "x/repo"):
            self.found = set()
            printed = self.passed()
            self.assertIn("SKIP wsl: " + gate.NO_WSL, printed)
            self.found = {"wsl"}
            self.assert_reruns()

    def test_another_python_version_reruns(self):
        self.passed()
        with mock.patch.object(gate.sys, "version", sys.version + " other"):
            self.assert_reruns()

    def test_another_platform_reruns(self):
        self.passed()
        with mock.patch.object(gate.platform, "platform", lambda *args, **kwargs: "Other-1.0"):
            self.assert_reruns()

    def test_a_newly_found_tool_reruns(self):
        self.passed()
        self.found = {"wsl", "sh"}
        self.assert_reruns()

    def test_the_request_key_covers_each_leg_field_and_each_note(self):
        leg = gate.Leg("a", ["x", "y"])
        cases = {
            "base": ([[leg]], ["n"]),
            "name": ([[leg._replace(name="b")]], ["n"]),
            "command": ([[leg._replace(command=["x", "z"])]], ["n"]),
            "skip": ([[leg._replace(skip="why")]], ["n"]),
            "note": ([[leg]], ["m"]),
            "more notes": ([[leg]], ["n", "m"]),
        }
        keys = {name: gate.request_key(stages, notes, None) for name, (stages, notes) in cases.items()}
        for name, key in keys.items():
            self.assertRegex(key, r"^[0-9a-f]{64}$", name)
        self.assertEqual(len(set(keys.values())), len(keys), keys)
        self.assertEqual(gate.request_key([[gate.Leg("a", ["x", "y"])]], ["n"], None), keys["base"])

    # A status that cannot vouch for the tree reruns.

    def rewrite_status(self, edit):
        lines = self.status().decode("utf-8").split("\n")[:-1]
        (self.out / gate.STATUS).write_bytes(("\n".join(edit(lines)) + "\n").encode("utf-8"))

    def test_a_pass_older_than_a_day_reruns(self):
        self.passed()
        path = self.out / gate.STATUS
        old = time.time() - 86401
        os.utime(path, (old, old))
        self.assert_reruns()

    def test_a_pass_from_the_future_reruns(self):
        self.passed()
        path = self.out / gate.STATUS
        future = time.time() + 2 * 86400
        os.utime(path, (future, future))
        self.assert_reruns()

    def test_a_status_without_a_request_line_reruns(self):
        self.passed()
        self.rewrite_status(lambda lines: [line for line in lines if not line.startswith("request ")])
        self.assert_reruns()

    def test_two_request_lines_rerun(self):
        self.passed()
        self.rewrite_status(lambda lines: [line for line in lines for _ in range(2 if line.startswith("request ") else 1)])
        self.assert_reruns()

    def test_an_empty_status_reruns(self):
        # A gate killed before its first line leaves an empty status.
        self.out.mkdir()
        (self.out / gate.STATUS).write_bytes(b"")
        self.assert_reruns()

    def test_an_undecodable_status_reruns(self):
        self.passed()
        (self.out / gate.STATUS).write_bytes(self.status() + b"\xff\xfe\n")
        self.assert_reruns()

    def test_a_refusal_leaves_the_status_time_alone(self):
        # The age check reads this time: a refusal that touched it would extend the pass's life.
        self.passed()
        path = self.out / gate.STATUS
        earlier = time.time_ns() - 3600 * 10 ** 9
        os.utime(path, ns=(earlier, earlier))
        self.assert_refused()
        self.assertEqual(os.stat(path).st_mtime_ns, earlier)

    def test_a_failed_last_run_reruns(self):
        self.failing = True
        code, printed, _ = self.gate()
        self.assertEqual(code, 1, printed)
        self.failing = False
        self.assert_reruns()

    def test_a_pass_line_that_is_not_the_last_line_reruns(self):
        self.passed()
        self.rewrite_status(lambda lines: lines + ["START late"])
        self.assert_reruns()

    def test_a_tree_error_runs_the_gate(self):
        self.passed()
        real = gate.tree_id
        calls = []

        def first_fails(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise gate.TreeError("cannot compute tree id: boom")
            return real(*args, **kwargs)

        with mock.patch.object(gate, "tree_id", first_fails):
            self.assert_reruns()

    # Bad inputs are refused.

    def test_an_unreadable_denylist_fails_early(self):
        folder = self.base / "deny-folder"
        folder.mkdir()
        code, printed, ran = self.gate("--denylist", str(folder))
        self.assertEqual((code, ran), (1, 0), printed)
        self.assertRegex(self.status().decode("utf-8").splitlines()[-1], r"^# gate failed")

    def test_force_with_verify_is_refused(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
            gate.main(["--verify", str(self.out / gate.STATUS), "--force"], root=self.repo)
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("--force needs a gate run", errors.getvalue())

    # History.

    def test_the_history_lives_in_the_git_common_dir(self):
        lane = self.base / "lane"
        git(self.repo, "worktree", "add", "-q", "--detach", str(lane), "HEAD")
        found = REAL_HISTORY_PATH(lane)
        expected = self.repo / ".git" / "rigger-gate" / gate.HISTORY
        self.assertEqual(os.path.normcase(os.path.realpath(found)), os.path.normcase(os.path.realpath(expected)))

    def test_the_history_falls_back_to_temp_without_git(self):
        plain = self.base / "plain"
        plain.mkdir()
        self.assertEqual(REAL_HISTORY_PATH(plain), gate.run_tests.log_path(plain).parent.parent / gate.HISTORY)

    def test_two_appenders_never_tear_a_line(self):
        start = self.base / "start"
        procs = [
            subprocess.Popen([sys.executable, "-I", "-c", APPENDER, str(ROOT / "scripts"), str(self.history), tag,
                              str(APPENDS), str(start)], stderr=subprocess.PIPE)
            for tag in "ab"
        ]
        # Both children have imported the gate and wait at the start line, so their appends overlap.
        end = time.monotonic() + 60
        while not all((self.base / ("ready-" + tag)).exists() for tag in "ab") and time.monotonic() < end:
            time.sleep(0.01)
        start.write_text("go")
        for proc in procs:
            _, errors = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, errors)
        rows = self.rows()
        self.assertNotIn(b"\r", self.history.read_bytes())
        self.assertEqual(len(rows), 2 * APPENDS)
        self.assertEqual({len(row) for row in rows}, {7})
        self.assertEqual(sorted(row[3] for row in rows), sorted("%s-%d" % (tag, n) for tag in "ab" for n in range(APPENDS)))

    def test_a_history_line_is_one_write(self):
        # Two writes per line can interleave with another appender's; the race test above rarely sees it.
        real, writes = os.write, []

        def recorded(descriptor, data):
            writes.append(bytes(data))
            return real(descriptor, data)

        with mock.patch.object(gate.os, "write", recorded):
            self.assertIsNone(gate.append_history(self.history, self.repo, "t" * 40, "r" * 64, "pass", True, 2.5))
        self.assertEqual(len(writes), 1, writes)
        self.assertEqual(writes[0], self.history.read_bytes())
        fields = writes[0].decode("utf-8").split("\t")
        self.assertEqual(fields[1:], [str(self.repo), "t" * 40, "r" * 64, "pass", "forced", "2.5\n"])
        self.assertRegex(fields[0], r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}(:[0-9]{2}){2}Z$")

    def test_a_history_that_cannot_take_the_line_is_reported_not_raised(self):
        real = os.write
        cases = {
            "short write": (self.repo, lambda descriptor, data: real(descriptor, data[:3])),
            "unencodable root": (Path("repo-" + "\udcff"), real),
        }
        for name, (root, write) in cases.items():
            with self.subTest(name):
                with mock.patch.object(gate.os, "write", write):
                    try:
                        note = gate.append_history(self.history, root, "t" * 40, "r" * 64, "pass", False, 1.0)
                    except Exception as error:
                        self.fail("append_history raised %r" % error)
                self.assertRegex(note or "", r"^# history not written: \S")

    def test_an_unwritable_history_prints_one_line_and_the_gate_still_runs(self):
        self.history.mkdir(parents=True)
        code, printed, ran = self.gate()
        self.assertEqual(code, 0, printed)
        self.assertGreater(ran, 0)
        notes = [line for line in printed.splitlines() if line.startswith("# history not written: ")]
        self.assertEqual(len(notes), 1, printed)
        self.assertRegex(self.status().decode("utf-8").splitlines()[-1], r"^# gate passed, ")


class VerifyTests(TreeRepoCase):
    def setUp(self):
        super().setUp()
        self.status = self.base / "status.txt"

    def verify(self, text=None, root=None):
        if text is not None:
            self.status.write_bytes(text.encode("utf-8"))
        never = mock.Mock(side_effect=AssertionError("--verify ran the gate"))
        buffer = io.StringIO()
        with mock.patch.object(gate, "run_gate", never), mock.patch.object(gate, "build_stages", never):
            with contextlib.redirect_stdout(buffer):
                code = gate.main(["--verify", str(self.status)], root=root or self.repo)
        return code, buffer.getvalue()

    def passed(self, tree=None):
        return "TREE x\nSTART a\nPASS a 0.1 s\n# gate passed, 0.1 s, tree %s\n" % (tree or self.head_tree())

    def test_a_pass_line_of_the_current_tree_matches(self):
        tree = self.head_tree()
        for name, text in (
            ("plain", self.passed()),
            ("blank lines after", self.passed() + "\n  \n"),
            ("crlf", self.passed().replace("\n", "\r\n")),
        ):
            with self.subTest(name):
                self.assertEqual(self.verify(text), (0, "gate result matches: tree %s (full)\n" % tree))

    def test_another_tree_is_named_with_both_ids(self):
        other = "b" * 40
        self.assertEqual(
            self.verify(self.passed(other)),
            (1, "gate ran on tree %s, current tree is %s\n" % (other, self.head_tree())),
        )

    def test_no_pass_line_is_reported(self):
        for name, text in (
            ("failed gate", "TREE x\nSTART a\n# gate failed: a, 1.0 s\n"),
            ("empty file", ""),
            ("pass line followed by other text", self.passed() + "START late\n"),
            ("pass line not last", self.passed() + "# gate failed: a, 1.0 s\n"),
        ):
            with self.subTest(name):
                self.assertEqual(self.verify(text), (1, "no pass line in %s\n" % self.status))

    def test_a_pass_line_without_a_tree_id_is_reported(self):
        for name, text in (
            ("old format", "# gate passed, 0.1 s\n"),
            ("not an id", "# gate passed, 0.1 s, tree zzz\n"),
            ("empty id", "# gate passed, 0.1 s, tree \n"),
        ):
            with self.subTest(name):
                self.assertEqual(self.verify(text), (1, "pass line has no tree id\n"))

    def test_an_unreadable_file_is_reported(self):
        self.assertEqual(self.verify(), (1, "cannot read %s\n" % self.status))
        self.status.mkdir()
        self.assertEqual(self.verify(), (1, "cannot read %s\n" % self.status))
        self.status.rmdir()
        self.status.write_bytes(b"\xff\xfe\x00 not utf-8\n")
        self.assertEqual(self.verify(), (1, "cannot read %s\n" % self.status))

    def test_a_git_failure_fails_closed_and_removes_its_temp_folder(self):
        plain = self.base / "plain"
        plain.mkdir()
        made = []
        real = tempfile.mkdtemp

        def recording(*args, **kwargs):
            made.append(real(*args, **kwargs))
            return made[-1]

        with mock.patch.object(gate.tempfile, "mkdtemp", recording):
            code, output = self.verify(self.passed(), root=plain)
        self.assertEqual(code, 1)
        self.assertRegex(output, r"^cannot compute tree id: [^\n]+\n$")
        self.assertEqual(len(made), 1)
        self.assertFalse(Path(made[0]).exists())

    def test_the_temp_folder_is_removed_after_a_match(self):
        made = []
        real = tempfile.mkdtemp

        def recording(*args, **kwargs):
            made.append(real(*args, **kwargs))
            return made[-1]

        with mock.patch.object(gate.tempfile, "mkdtemp", recording):
            self.assertEqual(self.verify(self.passed())[0], 0)
        self.assertEqual(len(made), 1)
        self.assertFalse(Path(made[0]).exists())

    def test_a_gate_run_is_verified_until_the_tree_changes(self):
        out = self.base / "out"
        out.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(gate.run_gate([[gate.Leg("a", PASS)]], self.repo, out))
        self.status = out / gate.STATUS
        tree = self.head_tree()
        self.assertEqual(self.verify(), (0, "gate result matches: tree %s (full)\n" % tree))
        self.write("new.txt")
        self.assertEqual(self.verify(), (1, "gate ran on tree %s, current tree is %s\n" % (tree, self.tree())))

    def test_a_failed_gate_is_never_verified(self):
        out = self.base / "out"
        out.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(gate.run_gate([[gate.Leg("a", FAIL)]], self.repo, out))
        self.status = out / gate.STATUS
        self.assertEqual(self.verify(), (1, "no pass line in %s\n" % self.status))

    def test_the_script_verifies_without_the_gate_arguments(self):
        missing = self.base / "missing.txt"
        done = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", str(ROOT / "scripts" / "gate.py"), "--verify", str(missing)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
        )
        self.assertEqual((done.returncode, done.stdout.replace("\r\n", "\n")), (1, "cannot read %s\n" % missing))


SHA = "f" * 40
LIST = gate.CHANGED_FILES


def mode_args(changed=("plugins/a/x.py",), base="main"):
    return mock.Mock(denylist=None, distro="Ubuntu", changed_modules=True, base=base, changed=(SHA, list(changed)))


def stand_in(*lines, code=0):
    """A leg command that prints `lines` and exits with `code`."""
    return python("import sys\nfor line in %r: print(line)\nsys.exit(%d)" % (list(lines), code))


# What each leg of a passing changed-modules gate prints, for main runs whose legs are replaced.
PASSING = {
    "changed-modules": stand_in("# files 5, tests 9, failed 0, skipped 0"),
    "tests": stand_in("# files 5, tests 9, failed 0, skipped 0"),
    "control": stand_in("FAIL tests/control/failing_control.py: 1 tests", "# control: caught"),
    "sweep": stand_in("# files 3, findings 0"),
    "sweep-control": stand_in("x/planted.md:1: path", "# files 1, findings 1", code=1),
    "wsl": stand_in("# files 5, tests 9, failed 0, skipped 0"),
}


class ChangedModulesGateTests(unittest.TestCase):
    """gate.py --changed-modules: its legs, its status and its refusals. No leg runs the real suite."""

    def setUp(self):
        self.out = Path(tempfile.mkdtemp(prefix="gate-"))
        self.addCleanup(shutil.rmtree, self.out, True)

    def windows(self):
        host = os.name
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(gate.os, "name", "nt"))
        stack.enter_context(mock.patch.object(gate.shutil, "which", lambda name: "/x/wsl.exe" if name == "wsl" else None))
        if host != "nt":   # wsl_path reads a drive letter, which a POSIX temp path has none of
            stack.enter_context(mock.patch.object(gate, "wsl_path", lambda path: "/mnt/" + "x/" + os.path.basename(str(path))))
        return stack

    def legs(self, stages):
        return {leg.name: leg for stage in stages for leg in stage}

    def test_changed_modules_builds_its_legs(self):
        with self.windows():
            stages = gate.build_stages(mode_args(), ROOT, self.out)
        self.assertEqual([[leg.name for leg in stage] for stage in stages],
                         [["changed-modules", "control", "sweep", "sweep-control"], ["wsl"]])
        leg = self.legs(stages)["changed-modules"]
        listed = str(self.out / LIST)
        self.assertEqual(leg.command[:5], [sys.executable, "-I", "-X", "utf8", "scripts/run_tests.py"])
        self.assertEqual(leg.command[5:], ["--changed-modules", "--changed-from", listed])
        self.assertEqual((leg.count_re, leg.skip_files), (gate.RUN_TESTS_COUNT, True))
        self.assertIn("--no-claude", gate.build_stages(mode_args(), ROOT, self.out, claude=False)[0][0].command)
        with mock.patch.object(gate.os, "name", "posix"):
            stages = gate.build_stages(mode_args(), ROOT, self.out)
        self.assertEqual([[leg.name for leg in stage] for stage in stages],
                         [["changed-modules", "control", "sweep", "sweep-control"]])

    def test_wsl_leg_gets_the_list_and_runs_no_git(self):
        listed = self.out / LIST
        with self.windows():
            leg = self.legs(gate.build_stages(mode_args(["plugins/a/x.py", "plugins/a/y z.md"]), ROOT, self.out))["wsl"]
            mounted = gate.wsl_path(os.path.abspath(str(listed)))
        self.assertTrue(mounted.startswith("/mnt/"), mounted)
        self.assertEqual(listed.read_bytes(), b"plugins/a/x.py\nplugins/a/y z.md\n")
        at = leg.command.index("scripts/run_tests.py")
        self.assertEqual(leg.command[at + 1:], ["--changed-modules", "--changed-from", mounted, "--no-claude"])
        self.assertEqual((leg.count_re, leg.skip_files), (gate.RUN_TESTS_COUNT, True))
        # The leg's run, on a folder that is no repository, with every git start refused: it reads only the list.
        root = Path(tempfile.mkdtemp(prefix="gate-wsl-"))
        self.addCleanup(shutil.rmtree, root, True)
        for rel in (*gate.run_tests.ALWAYS_RUN, "plugins/a/tests/test_x.py", "plugins/c/tests/test_x.py"):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text("x = 1\n", encoding="utf-8")
        for name in ("a", "c", "rigger-rules"):
            (root / "plugins" / name / "rigger-module.json").write_text("{}\n", encoding="utf-8")
            (root / "plugins" / name / ".claude-plugin").mkdir(parents=True, exist_ok=True)
            (root / "plugins" / name / ".claude-plugin" / "plugin.json").write_text("{}\n", encoding="utf-8")
        (root / "tests" / "read_by.json").write_text('{"format": 1, "readers": {}}\n', encoding="utf-8")
        argv = [str(listed) if arg.startswith("/mnt/") else arg for arg in leg.command[at + 1:]]
        ran, gits = [], []
        real = subprocess.run

        def guarded(command, *args, **kwargs):
            if Path(str(command[0])).stem.lower() == "git":
                gits.append(command)
                raise subprocess.CalledProcessError(128, command, stderr="git refused by the test")
            return real(command, *args, **kwargs)

        def fake_run_file(path, env, root=None, timeout=None):
            ran.append(path.relative_to(root).as_posix())
            result = gate.run_tests.evaluate(0, "Ran 1 test in 0.0s\n\nOK\n")
            result.update(output="", seconds=0.0)
            return result

        with mock.patch.object(subprocess, "run", guarded), mock.patch.object(gate.run_tests, "run_file", fake_run_file):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                code = gate.run_tests.main(argv + ["--jobs", "1"], root=root)
        self.assertEqual(gits, [])
        self.assertEqual(code, 0, output.getvalue())
        self.assertEqual(set(ran), set(gate.run_tests.ALWAYS_RUN) | {"plugins/a/tests/test_x.py"})

    def main(self, argv, commands, changed=("plugins/a/x.py",), root=ROOT):
        """gate.main with its tree id faked, the host list `changed` and every leg's command replaced."""
        real = gate.build_stages

        def stages(*args, **kwargs):
            return [[leg._replace(command=commands[leg.name]) for leg in stage] for stage in real(*args, **kwargs)]

        with mock.patch.object(gate, "tree_id", return_value=FAKE_TREE), mock.patch.object(gate, "build_stages", stages), \
                mock.patch.object(gate, "changed_list", return_value=(SHA, list(changed))), \
                mock.patch.object(gate.shutil, "which", lambda name: None):
            with contextlib.redirect_stdout(io.StringIO()):
                code = gate.main(argv + ["--out", str(self.out)], root=root)
        return code, (self.out / gate.STATUS).read_text(encoding="utf-8").splitlines()

    def test_status_records_the_mode(self):
        code, status = self.main([], PASSING)
        self.assertEqual(code, 0, status)
        self.assertEqual(status[1], "mode: full")
        code, status = self.main(["--changed-modules"], PASSING, changed=("plugins/rigger-talk/README.md",))
        self.assertEqual(code, 0, status)
        self.assertEqual(status[1], "mode: changed-modules base main merge-base %s, modules rigger-talk" % SHA)
        code, status = self.main(["--changed-modules", "--base", "dev"], PASSING, changed=("docs/x.md",))
        self.assertEqual(status[1], "mode: changed-modules base dev merge-base %s, modules none" % SHA)

    def test_shared_file_fails_the_gate_with_the_mode_line(self):
        commands = dict(PASSING)
        commands["changed-modules"] = stand_in("changed-modules: shared file scripts/x.py; run the gate", code=2)
        code, status = self.main(["--changed-modules"], commands, changed=("scripts/x.py",))
        self.assertEqual(code, 1, status)
        self.assertIn("changed-modules: shared file scripts/x.py; run the gate", status)
        self.assertTrue(any(line.startswith("FAIL changed-modules: exit 2, expected 0") for line in status), status)
        self.assertRegex(status[-1], r"^# gate failed: changed-modules, ")

    def test_a_mode_leg_with_count_zero_fails(self):
        commands = dict(PASSING)
        commands["changed-modules"] = stand_in("# files 4, tests 0, failed 0, skipped 0")
        code, status = self.main(["--changed-modules"], commands)
        self.assertEqual(code, 1, status)
        self.assertTrue(any(line.startswith("FAIL changed-modules: count 0 from ") for line in status), status)

    def test_a_host_list_that_cannot_be_used_fails_the_gate(self):
        for name, effect in (
            ("git failure", gate.TreeError("changed list: git merge-base exit 128: bad revision")),
            ("line break in a path", (SHA, ["plugins/a/x\ny.py"])),
            ("carriage return in a path", (SHA, ["plugins/a/x\ry.py"])),
            ("nul in a path", (SHA, ["plugins/a/x\0y.py"])),
            ("empty path", (SHA, ["plugins/a/x.py", ""])),
        ):
            with self.subTest(name):
                stale = self.out / gate.STATUS
                stale.write_text("# gate passed, 1.0 s, tree %s\n" % FAKE_TREE, encoding="utf-8")
                kwargs = {"side_effect": effect} if isinstance(effect, Exception) else {"return_value": effect}
                with mock.patch.object(gate, "changed_list", **kwargs), mock.patch.object(gate, "run_gate", never):
                    with contextlib.redirect_stdout(io.StringIO()):
                        code = gate.main(["--changed-modules", "--out", str(self.out)])
                self.assertEqual(code, 1)
                status = stale.read_text(encoding="utf-8").splitlines()
                self.assertRegex(status[-1], r"^# gate failed: changed list")
                self.assertFalse((self.out / LIST).exists())

    def refused(self, argv):
        stderr = io.StringIO()
        with mock.patch.object(gate, "build_stages", never), mock.patch.object(gate, "run_gate", never), \
                mock.patch.object(gate, "changed_list", never):
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaises(SystemExit) as raised:
                gate.main(argv + ["--out", str(self.out)])
        self.assertEqual(raised.exception.code, 2)
        return stderr.getvalue()

    def test_release_with_changed_modules_is_refused(self):
        self.assertIn("--release cannot be combined with --changed-modules",
                      self.refused(["--release", "--denylist", "d", "--changed-modules"]))

    def test_base_without_the_mode_is_refused(self):
        self.assertIn("--base needs --changed-modules", self.refused(["--base", "main"]))


class VerifyModeTests(TreeRepoCase):
    """--verify on a fixture repository with a module `a`: the mode line decides what else it checks."""

    def setUp(self):
        super().setUp()
        self.write("plugins/a/rigger-module.json", "{}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "module a")
        self.merge_base = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "-B", "work")
        git(self.repo, "branch", "-f", "main", "HEAD")   # the merge target: verify's default --into
        self.status = self.base / "status.txt"

    def verify(self, mode, *more):
        lines = ["TREE x"] + ([mode] if mode is not None else []) + ["PASS a 0.1 s", "# gate passed, 0.1 s, tree " + self.tree()]
        self.status.write_text("\n".join(lines) + "\n", encoding="utf-8")
        buffer = io.StringIO()
        with mock.patch.object(gate, "run_gate", never), mock.patch.object(gate, "build_stages", never):
            with contextlib.redirect_stdout(buffer):
                code = gate.main(["--verify", str(self.status)] + list(more), root=self.repo)
        return code, buffer.getvalue()

    def test_verify_requires_the_merge_base_of_the_merge_target(self):
        git(self.repo, "checkout", "-q", "-b", "side")
        self.write("scripts/s.py")   # shared against main, not against side
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "shared on side")
        side = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "-b", "on-side")
        self.write("plugins/a/x.py")
        mode = "mode: changed-modules base side merge-base %s, modules a" % side
        self.assertEqual(self.verify(mode), (1, "verify: changed-modules gate on base side, not main; run the full gate\n"))
        self.assertEqual(self.verify(mode, "--into", "side"),
                         (0, "gate result matches: tree %s (changed-modules: a)\n" % self.tree()))
        code, output = self.verify(mode, "--into", "nope")
        self.assertEqual(code, 1, output)
        self.assertRegex(output, r"^verify: cannot find the merge base of nope and HEAD: git merge-base exit \d+: .*\n$")

    def test_into_without_verify_is_refused(self):
        stderr = io.StringIO()
        with mock.patch.object(gate, "run_gate", never), mock.patch.object(gate, "build_stages", never):
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaises(SystemExit) as raised:
                gate.main(["--into", "main", "--out", str(self.base / "out")], root=self.repo)
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("--into needs --verify", stderr.getvalue())

    def changed_mode(self, sha=None):
        return "mode: changed-modules base main merge-base %s, modules a" % (sha or self.merge_base)

    def test_verify_names_the_mode(self):
        self.write("plugins/a/x.py")
        tree = self.tree()
        self.assertEqual(self.verify("mode: full"), (0, "gate result matches: tree %s (full)\n" % tree))
        self.assertEqual(self.verify(self.changed_mode()), (0, "gate result matches: tree %s (changed-modules: a)\n" % tree))

    def test_verify_refuses_a_changed_modules_status_for_a_shared_change(self):
        for rel in ("scripts/x.py", "untracked/new.txt"):
            with self.subTest(rel):
                self.write(rel)
                self.assertEqual(self.verify(self.changed_mode()),
                                 (1, "verify: changed-modules gate, but %s is shared; run the full gate\n" % rel))
                (self.repo / rel).unlink()
        # A committed shared change after the recorded merge base counts too.
        self.write("scripts/y.py")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "shared")
        self.assertEqual(self.verify(self.changed_mode()),
                         (1, "verify: changed-modules gate, but scripts/y.py is shared; run the full gate\n"))

    def test_verify_accepts_a_changed_modules_status_for_a_module_change(self):
        self.write("plugins/a/x.py")
        self.write("docs/a.md")
        self.assertEqual(self.verify(self.changed_mode())[0], 0)

    def test_verify_reads_a_status_without_mode_as_full(self):
        self.write("scripts/x.py")
        self.assertEqual(self.verify(None), (0, "gate result matches: tree %s (full)\n" % self.tree()))

    def test_verify_refuses_an_unknown_mode(self):
        rows = (
            ("other mode", "mode: quick"),
            ("no merge base", "mode: changed-modules base main, modules a"),
            ("short sha", "mode: changed-modules base main merge-base abc, modules a"),
        )
        for name, mode in rows:
            with self.subTest(name):
                code, output = self.verify(mode)
                self.assertEqual(code, 1, output)
                self.assertRegex(output, r"^verify: unknown mode .*; run the full gate\n$")
        two = "mode: full\n" + self.changed_mode()
        code, output = self.verify(two)
        self.assertEqual((code, output), (1, "verify: more than one mode line in %s\n" % self.status))

    def test_verify_fails_closed_when_git_cannot_list_the_change(self):
        code, output = self.verify(self.changed_mode("e" * 40))
        self.assertEqual(code, 1, output)
        self.assertRegex(output, r"^verify: cannot list the change: git diff exit \d+: .+\n$")


class HostListTests(TreeRepoCase):
    """gate.main --changed-modules on a fixture repository: host git writes the list the legs read."""

    def test_the_host_list_holds_the_change_from_the_merge_base(self):
        self.write("plugins/a/rigger-module.json", "{}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "module a")
        base_sha = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "branch", "start")
        self.write("plugins/a/x.py")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "module change")
        self.write("plugins/a/new.py")   # untracked
        out = self.base / "out"
        real = gate.build_stages

        def stages(*args, **kwargs):
            return [[leg._replace(command=PASSING[leg.name]) for leg in stage] for stage in real(*args, **kwargs)]

        with mock.patch.object(gate, "build_stages", stages), mock.patch.object(gate.shutil, "which", lambda name: None):
            with contextlib.redirect_stdout(io.StringIO()):
                code = gate.main(["--changed-modules", "--base", "start", "--out", str(out)], root=self.repo)
        status = (out / gate.STATUS).read_text(encoding="utf-8").splitlines()
        self.assertEqual(code, 0, status)
        self.assertEqual((out / LIST).read_bytes(), b"plugins/a/new.py\nplugins/a/x.py\n")
        self.assertEqual(status[1], "mode: changed-modules base start merge-base %s, modules a" % base_sha)


# The snapshot's own scripts/gate.py in SnapshotTests: it records where it ran and what it read, waits for
# the test to edit the source worktree, reads again and exits with the code the commit holds.
# Like every gate.py before --force, the stub holds the text `--force` without the option.
SNAPSHOT_STUB = """import os, pathlib, sys, time
# a gate of this age removes its snapshot with `git worktree remove --force`
out = pathlib.Path(sys.argv[sys.argv.index("--out") + 1])
(out / "first.txt").write_text(pathlib.Path("a.txt").read_text())
(out / "cwd.txt").write_text(os.getcwd())
(out / "argv.txt").write_text("\\n".join(sys.argv[1:]))
end = time.monotonic() + 30
while not (out / "go").exists():
    if time.monotonic() > end: sys.exit(9)
    time.sleep(0.05)
(out / "second.txt").write_text(pathlib.Path("a.txt").read_text())
sys.exit(int(pathlib.Path("code.txt").read_text()))
"""


class SnapshotTests(TreeRepoCase):
    def setUp(self):
        super().setUp()
        self.write("scripts/gate.py", SNAPSHOT_STUB)
        self.write("code.txt", "0\n")
        self.write(".gitignore", "ignored/\n__pycache__/\n.claude/worktrees/\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "stub gate")
        self.out = self.base / "out"
        self.out.mkdir()
        # Where the snapshots go, beside the lane worktrees: empty once every run has ended.
        self.temp = self.repo / ".claude" / "worktrees"
        self.temp.mkdir(parents=True)

    def worktrees(self):
        return [line for line in git(self.repo, "worktree", "list", "--porcelain").splitlines() if line.startswith("worktree ")]

    def run_snapshot(self, ref="HEAD", during=None, extra=()):
        """gate.main(--snapshot ref) on a thread; `during` runs once the snapshot's gate has started."""
        result = {}

        def target():
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                try:
                    result["code"] = gate.main(["--snapshot", ref, "--out", str(self.out), *extra], root=self.repo)
                except BaseException as error:  # compared like any other result
                    result["error"] = error
            result["printed"] = printed.getvalue()

        thread = threading.Thread(target=target)
        thread.start()
        end = time.monotonic() + 60
        while not (self.out / "first.txt").exists() and thread.is_alive() and time.monotonic() < end:
            time.sleep(0.05)
        if during is not None:
            during()
        (self.out / "go").write_text("x")
        thread.join(90)
        self.assertFalse(thread.is_alive(), "the snapshot gate did not finish")
        return result

    def test_an_edit_in_the_source_worktree_during_the_run_does_not_reach_the_snapshot(self):
        sha = git(self.repo, "rev-parse", "HEAD")
        result = self.run_snapshot(during=lambda: self.write("a.txt", "edited\n"))
        self.assertEqual(result.get("code"), 0, result)
        self.assertEqual(((self.out / "first.txt").read_text(), (self.out / "second.txt").read_text()), ("a\n", "a\n"))
        ran_in = Path((self.out / "cwd.txt").read_text())
        self.assertNotEqual(os.path.normcase(os.path.realpath(ran_in)), os.path.normcase(os.path.realpath(self.repo)))
        self.assertIn("# snapshot %s tree %s at " % (sha, self.head_tree()), result["printed"])
        argv = (self.out / "argv.txt").read_text().splitlines()
        self.assertEqual(argv[argv.index("--out") + 1], str(self.out))

    def test_a_failing_gate_exits_with_its_code_and_leaves_no_worktree(self):
        self.write("code.txt", "3\n")
        git(self.repo, "commit", "-q", "-am", "failing gate")
        result = self.run_snapshot()
        self.assertEqual(result.get("code"), 3, result)
        self.assertEqual(self.worktrees(), ["worktree " + git(self.repo, "rev-parse", "--show-toplevel")])
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_an_interrupted_run_leaves_no_worktree(self):
        with mock.patch.object(gate, "run_snapshot_child", side_effect=KeyboardInterrupt):
            result = self.run_snapshot()
        self.assertIsInstance(result.get("error"), KeyboardInterrupt, result)
        self.assertEqual(len(self.worktrees()), 1)
        self.assertEqual(list(self.temp.iterdir()), [])

    def stale_pass(self):
        (self.out / "status.txt").write_text("TREE %s\n# gate passed, 1.0 s, tree %s\n" % (FAKE_TREE, FAKE_TREE))

    def last_status_line(self):
        return (self.out / "status.txt").read_text().splitlines()[-1]

    def test_a_ref_git_cannot_resolve_fails_before_any_worktree(self):
        self.stale_pass()
        result = self.run_snapshot(ref="no-such-ref")
        self.assertEqual(result.get("code"), 1, result)
        self.assertIn("snapshot: cannot resolve no-such-ref", result["printed"])
        self.assertEqual(self.last_status_line(), "# gate failed: snapshot")
        self.assertEqual((len(self.worktrees()), list(self.temp.iterdir())), (1, []))

    def test_a_commit_without_a_gate_fails_and_leaves_no_worktree(self):
        self.stale_pass()
        git(self.repo, "rm", "-q", "scripts/gate.py")
        git(self.repo, "commit", "-q", "-m", "no gate")
        result = self.run_snapshot()
        self.assertEqual(result.get("code"), 1, result)
        self.assertIn("has no scripts/gate.py", result["printed"])
        self.assertEqual(self.last_status_line(), "# gate failed: snapshot")
        self.assertEqual((len(self.worktrees()), list(self.temp.iterdir())), (1, []))

    def test_the_snapshot_goes_beside_the_lane_worktrees_of_the_main_checkout(self):
        lane = self.temp / "lane"
        git(self.repo, "worktree", "add", "-q", "--detach", str(lane), "HEAD")
        self.addCleanup(git, self.repo, "worktree", "remove", "--force", str(lane))
        sha = git(self.repo, "rev-parse", "HEAD")
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            (self.out / "go").write_text("x")
            code = gate.main(["--snapshot", "HEAD", "--out", str(self.out)], root=lane)
        self.assertEqual(code, 0, printed.getvalue())
        ran_in = Path((self.out / "cwd.txt").read_text())
        self.assertEqual(os.path.normcase(os.path.realpath(ran_in)),
                         os.path.normcase(os.path.realpath(self.temp / ("gate-" + sha[:12]))))
        self.assertEqual(sorted(p.name for p in self.temp.iterdir()), ["lane"])

    def stale_lane(self):
        """Another lane's worktree whose folder is away for now: git reads it as stale while it is gone."""
        lane = self.base / "lane"
        git(self.repo, "worktree", "add", "-q", "--detach", str(lane), "HEAD")
        away = self.base / "lane-away"
        lane.rename(away)
        self.addCleanup(lambda: away.exists() and away.rename(lane))
        return lane, away

    def registered(self):
        return [os.path.normcase(os.path.realpath(line[len("worktree "):])) for line in self.worktrees()]

    def test_a_stale_registration_of_another_worktree_survives_the_run(self):
        lane, away = self.stale_lane()
        result = self.run_snapshot()
        self.assertEqual(result.get("code"), 0, result)
        away.rename(lane)
        self.assertIn(os.path.normcase(os.path.realpath(lane)), self.registered())
        self.assertEqual(git(lane, "rev-parse", "HEAD"), git(self.repo, "rev-parse", "HEAD"))

    def test_a_snapshot_git_cannot_remove_is_unregistered_alone(self):
        lane, away = self.stale_lane()
        failed = subprocess.CompletedProcess([], 1, b"", b"remove refused")
        with mock.patch.object(gate, "git_worktree_remove", return_value=failed):
            result = self.run_snapshot()
        self.assertEqual(result.get("code"), 0, result)
        self.assertIn("# snapshot removed: ", result["printed"])
        away.rename(lane)
        self.assertEqual(sorted(self.registered()), sorted(os.path.normcase(os.path.realpath(p)) for p in (self.repo, lane)))
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_the_status_line_comes_first_then_the_snapshot_line(self):
        for ref in ("HEAD", "no-such-ref"):
            with self.subTest(ref=ref):
                (self.out / "first.txt").unlink(missing_ok=True)
                lines = self.run_snapshot(ref=ref)["printed"].splitlines()
                self.assertEqual(lines[0], "# status %s" % (self.out / "status.txt"))
                if ref == "HEAD":
                    self.assertTrue(lines[1].startswith("# snapshot "), lines)

    def test_an_existing_snapshot_path_is_refused_and_left_alone(self):
        self.stale_pass()
        taken = self.temp / ("gate-" + git(self.repo, "rev-parse", "HEAD")[:12])
        taken.mkdir()
        (taken / "keep.txt").write_text("another run")
        result = self.run_snapshot()
        self.assertEqual(result.get("code"), 1, result)
        self.assertIn("already exists; remove it or let its run finish", result["printed"])
        self.assertEqual(self.last_status_line(), "# gate failed: snapshot")
        self.assertEqual((taken / "keep.txt").read_text(), "another run")
        self.assertEqual(len(self.worktrees()), 1)

    def test_a_snapshot_path_git_does_not_ignore_is_refused(self):
        self.write(".gitignore", "ignored/\n")
        git(self.repo, "commit", "-q", "-am", "worktrees not ignored")
        result = self.run_snapshot()
        self.assertEqual(result.get("code"), 1, result)
        self.assertIn("is not ignored by git", result["printed"])
        self.assertEqual((len(self.worktrees()), list(self.temp.iterdir())), (1, []))

    def test_every_gate_option_reaches_the_snapshot(self):
        # A new option of the parser that the snapshot run does not forward fails here.
        dests = {action.dest for action in gate.build_parser()._actions if action.dest != "help"}
        self.assertEqual(dests - gate.SNAPSHOT_FORWARDED, {"snapshot", "verify", "into"})
        result = self.run_snapshot(extra=["--denylist", "d.txt", "--distro", "Other", "--changed-modules", "--base", "dev",
                                          "--release"])
        self.assertEqual(result.get("code"), 0, result)
        argv = (self.out / "argv.txt").read_text().splitlines()
        self.assertEqual(argv[argv.index("--denylist") + 1], os.path.abspath("d.txt"))
        for pair in (["--distro", "Other"], ["--base", "dev"]):
            self.assertEqual(argv[argv.index(pair[0]):argv.index(pair[0]) + 2], pair)
        self.assertIn("--changed-modules", argv)
        self.assertIn("--release", argv)

    def snapshot_argv(self, *extra):
        """(exit code, printed, the argv the snapshot's gate got); the child does not run."""
        seen = {}

        def child(tree, argv):
            seen["argv"] = argv
            return 0

        with mock.patch.object(gate, "run_snapshot_child", child), contextlib.redirect_stdout(io.StringIO()) as printed:
            code = gate.main(["--snapshot", "HEAD", "--out", str(self.out), *extra], root=self.repo)
        return code, printed.getvalue(), seen.get("argv")

    def test_snapshot_forwards_force_to_a_gate_that_knows_it(self):
        self.write("scripts/gate.py", SNAPSHOT_STUB + "# parser.add_argument(\"--force\", action=\"store_true\")\n")
        git(self.repo, "commit", "-q", "-am", "gate knows force")
        code, printed, argv = self.snapshot_argv("--force")
        self.assertEqual(code, 0, printed)
        self.assertIn("--force", argv)
        self.assertNotIn("predates --force", printed)
        code, printed, argv = self.snapshot_argv()
        self.assertNotIn("--force", argv)

    def test_snapshot_drops_force_for_an_older_gate(self):
        sha = git(self.repo, "rev-parse", "HEAD")
        code, printed, argv = self.snapshot_argv("--force")
        self.assertEqual(code, 0, printed)
        self.assertIsNotNone(argv, printed)
        self.assertNotIn("--force", argv)
        self.assertIn("# snapshot: %s predates --force; not forwarded" % sha, printed.splitlines())

    def test_snapshot_cannot_go_with_verify(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            gate.main(["--snapshot", "HEAD", "--verify", "status.txt"], root=self.repo)


class MainTests(unittest.TestCase):
    def test_exit_code_follows_the_gate(self):
        out = tempfile.mkdtemp(prefix="gate-")
        self.addCleanup(shutil.rmtree, out, True)
        denylist = Path(out) / "d.txt"
        denylist.write_text("term\n", encoding="utf-8")
        argv = ["--denylist", str(denylist), "--out", out]
        for passed, code in ((True, 0), (False, 1)):
            with self.subTest(passed), mock.patch.object(gate, "run_gate", return_value=passed), \
                    mock.patch.object(gate, "refuse_rerun", return_value=False):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(gate.main(argv), code)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    os.environ.setdefault("PYTHONUTF8", "1")
    unittest.main(verbosity=2)
