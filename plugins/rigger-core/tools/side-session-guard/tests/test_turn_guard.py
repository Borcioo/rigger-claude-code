"""Tests for turn_guard.py (D89), in process with a fake clock and, for the wiring, end to end through
side_session_guard.py as the Stop hook runs it.

python -I test_turn_guard.py
"""
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
SCRIPT = os.path.join(TOOL, "side_session_guard.py")
sys.path.insert(0, TOOL)

import turn_guard  # noqa: E402

SID = "5e1d0a8c-1f2b-4c3d-9e4f-a0b1c2d3e4f5"
GATE = "python -I scripts/gate.py --changed-modules"
NOTE_TEXT = ('<system-reminder>\nThe session "worker" you started (local_0aa11111-2222-4333-8444-555566667777) '
             'finished a turn. It reported: "done".\n</system-reminder>')


class Clock:
    """A clock that moves only when the code sleeps; `at` runs a callback once the time is reached."""

    def __init__(self, at=None, action=None):
        self.now, self.at, self.action = 0.0, at, action

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        if self.action is not None and self.now >= self.at:
            self.action()
            self.action = None


@contextlib.contextmanager
def uid_as(uid):
    """os.getuid returns `uid`, or is absent when `uid` is None (as on Windows); restored on exit."""
    had, old = hasattr(os, "getuid"), getattr(os, "getuid", None)
    if uid is None:
        if had:
            del os.getuid
    else:
        os.getuid = lambda: uid
    try:
        yield
    finally:
        if had:
            os.getuid = old
        elif hasattr(os, "getuid"):
            del os.getuid


def task(task_id="b58ki4brf", command=GATE, description="gate run", kind="shell", status="running"):
    return {"id": task_id, "type": kind, "status": status, "description": description, "command": command}


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="turn-guard-")
        self.config = os.path.join(self.root, "config")
        self.state_dir = os.path.join(self.config, "state")
        os.makedirs(self.state_dir)
        self.state = os.path.join(self.state_dir, SID + ".md")
        self.counts = os.path.join(self.state_dir, SID + ".turn-guard.json")
        self.temp = os.path.join(self.root, "tmp")
        self.tasks = os.path.join(self.temp, "claude", "628553b7d94a7772", SID, "tasks")
        os.makedirs(self.tasks)
        self.project = os.path.join(self.root, "project")
        os.makedirs(self.project)
        self.transcript = os.path.join(self.root, "t.jsonl")
        self.write(self.transcript, '{"type":"user","message":{"role":"user","content":"hi"}}\n')
        self.moment = 1_000_000.0
        self.environ = {"TEMP": self.temp, "TMP": self.temp, "TMPDIR": self.temp,
                        "CLAUDE_CODE_ENTRYPOINT": "claude-desktop", "CLAUDE_PROJECT_DIR": self.project}

    def tearDown(self):
        shutil.rmtree(self.root)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(text.encode("utf-8"))
        return path

    def output(self, task_id="b58ki4brf", text=""):
        return self.write(os.path.join(self.tasks, task_id + ".output"), text)

    def event(self, tasks, **extra):
        event = {"hook_event_name": "Stop", "session_id": SID, "transcript_path": self.transcript,
                 "cwd": self.project, "stop_hook_active": False, "background_tasks": tasks, "session_crons": [],
                 "prompt_id": "prompt-1"}
        event.update(extra)
        return event

    def check(self, tasks, coordinator=False, environ=None, clock=None, after=600, **extra):
        """One Stop, `after` seconds past the previous one: long enough to have waited, unless a test says less."""
        clock = clock or Clock()
        self.moment += after
        return turn_guard.check(self.event(tasks, **extra), self.state, coordinator,
                                dict(self.environ, **(environ or {})), self.config, clock=clock, sleep=clock.sleep,
                                now=lambda: self.moment)

    def assertHeld(self, result, task_id="b58ki4brf"):
        reason, _ = result
        self.assertIsNotNone(reason, "expected a block")
        self.assertTrue(reason.startswith(turn_guard.PREFIX + " "), reason)
        self.assertIn(task_id, reason)

    def assertAllowed(self, result):
        self.assertIsNone(result[0], "expected no block")


class FilterTests(Base):
    def test_running_gate_task_blocks_with_its_id_and_description(self):
        self.output()
        reason, note = self.check([task(description="phase gate")])
        self.assertHeld((reason, note))
        self.assertIn('"phase gate"', reason)
        self.assertIsNone(note)

    def test_any_running_shell_command_is_held(self):
        for command in (GATE, "npm run dev", "sleep 30", "python delegate.py", "", "cat jest.config.js"):
            with self.subTest(command=command):
                self.output()
                self.assertHeld(self.check([task(command=command)]))
                os.remove(self.counts)
        self.assertAllowed(self.check([task(status="completed")]))

    def test_monitor_and_unknown_types_are_not_held(self):
        """A Monitor is a watcher that outlives turns by design (events, expiry, re-arm): never held."""
        self.output()
        for kind in ("monitor", "teammate", None):
            with self.subTest(kind=kind):
                self.assertAllowed(self.check([task(kind=kind, command="sleep 15; echo ready")]))
        self.output("bq2")
        self.assertHeld(self.check([task(kind="monitor"), task("bq2")]), "bq2")

    def test_a_background_subagent_never_holds_the_turn(self):
        """Nothing in a turn can wait on an agent, and its notice starts the next turn; a shell task beside it is held."""
        agent = task("a21a4cf9bbd611542", kind="subagent", description="bg review", command=None)
        self.output("a21a4cf9bbd611542")   # with a file a shell task would be held
        self.assertEqual(self.check([agent]), (None, None))
        self.output()
        self.assertHeld(self.check([agent, task()]), "b58ki4brf")

    def test_coordinator_session_is_not_held(self):
        self.output()
        self.assertAllowed(self.check([task()], coordinator=True))
        self.assertHeld(self.check([task()], coordinator=False))

    def test_print_mode_is_not_held(self):
        self.output()
        self.assertAllowed(self.check([task()], environ={"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}))
        self.assertHeld(self.check([task()], environ={"CLAUDE_CODE_ENTRYPOINT": "cli"}))

    def test_no_marker_holds_every_session(self):
        """Task 1 found no side-session marker: a session without any desktop variable is held too."""
        self.output()
        environ = {key: value for key, value in self.environ.items() if key != "CLAUDE_CODE_ENTRYPOINT"}
        clock = Clock()
        result = turn_guard.check(self.event([task()]), self.state, False, environ, self.config,
                                  clock=clock, sleep=clock.sleep)
        self.assertHeld(result)

    def test_missing_field_or_file_allows(self):
        for tasks in (None, "x", {"id": "b58ki4brf"}, ["not a task"], [{"id": "b58ki4brf", "type": "shell"}],
                      [dict(task(), command=None)], [dict(task(), id=None)], [dict(task(), id="../x")]):
            with self.subTest(tasks=tasks):
                self.output()
                self.assertAllowed(self.check(tasks))
        event = self.event([task()])
        del event["background_tasks"]
        self.assertAllowed(turn_guard.check(event, self.state, False, self.environ, self.config))
        os.remove(os.path.join(self.tasks, "b58ki4brf.output"))
        self.assertAllowed(self.check([task()]))
        self.output()
        self.assertHeld(self.check([task()]))

    def test_output_file_is_found_through_the_notes_folder(self):
        notes_root = os.path.join(self.root, "short", "cc8538a5", SID)
        self.write(os.path.join(notes_root, "tasks", "b58ki4brf.output"), "")
        environ = {"TEMP": os.path.join(self.root, "none"), "TMP": os.path.join(self.root, "none"),
                   "TMPDIR": os.path.join(self.root, "none"), "CLAUDE_CODE_CHILD_NOTES_DIR": os.path.join(notes_root, "started")}
        self.assertHeld(self.check([task()], environ=environ))
        environ["CLAUDE_CODE_CHILD_NOTES_DIR"] = os.path.join(self.root, "elsewhere", SID, "started")
        self.assertAllowed(self.check([task()], environ=environ))
        other = os.path.join(self.root, "short", "cc8538a5", "other-session")
        self.write(os.path.join(other, "tasks", "b58ki4brf.output"), "")
        environ["CLAUDE_CODE_CHILD_NOTES_DIR"] = os.path.join(other, "started")
        self.assertAllowed(self.check([task()], environ=environ))

    def test_output_file_is_found_in_each_cli_temp_layout(self):
        # The CLI's task root is `<CLAUDE_CODE_TMPDIR, else os.tmpdir()>/claude-<uid>` where the platform has a
        # uid (Linux, macOS), `claude-` where it has none, and `claude` on Windows.
        none = os.path.join(self.root, "none")
        shutil.rmtree(self.temp)
        own_tmp = os.path.join(self.root, "own-tmp")
        rows = (("POSIX claude-<uid>", self.temp, "claude-1000", 1000, {}),
                ("no uid: claude-", self.temp, "claude-", None, {}),
                ("CLAUDE_CODE_TMPDIR root", own_tmp, "claude", None,
                 {"TEMP": none, "TMP": none, "TMPDIR": none, "CLAUDE_CODE_TMPDIR": own_tmp}))
        for name, root, folder, uid, environ in rows:
            with self.subTest(layout=name):
                tasks = os.path.join(root, folder, "-tmp-some-cwd", SID, "tasks")
                path = self.write(os.path.join(tasks, "b58ki4brf.output"), "")
                with uid_as(uid):
                    self.assertEqual(turn_guard.output_file(SID, "b58ki4brf", dict(self.environ, **environ)), path)
                    self.assertHeld(self.check([task()], environ=environ))
                shutil.rmtree(os.path.join(root, folder))
                os.remove(self.counts)   # each layout starts below the cap
        with uid_as(1000):
            self.write(os.path.join(self.temp, "claude-1001", "k", SID, "tasks", "b58ki4brf.output"), "")
            self.assertAllowed(self.check([task()]))


class PollTests(Base):
    def test_task_that_ends_during_the_poll_allows(self):
        path = self.output(text="early\n")
        clock = Clock(at=1.0, action=lambda: self.write(path, "early\nlate\n\n[exited with code 0]\n"))
        self.assertAllowed(self.check([task()], clock=clock))
        self.assertLess(clock.now, 1.5)
        self.output(text="early\n")
        self.assertHeld(self.check([task()]))

    def test_killed_trailer_allows(self):
        for text in ("\n[killed]\n", "partial\r\n\r\n[exited with code 3]\r\n", "x\n\n[exited with code -1]\n"):
            with self.subTest(text=text):
                self.output(text=text)
                self.assertAllowed(self.check([task()]))
        for text in ("partial\n", "[exited with code 0] was printed by the run\nmore\n", ""):
            with self.subTest(text=text):
                self.output(text=text)
                self.assertHeld(self.check([task()]))
                os.remove(self.counts)

    def test_poll_is_bounded(self):
        path = self.output()
        clock = Clock()
        self.assertEqual(turn_guard.poll({"b58ki4brf": path}, clock=clock, sleep=clock.sleep), {"b58ki4brf"})
        self.assertGreaterEqual(clock.now, turn_guard.POLL_BOUND)
        self.assertLessEqual(clock.now, turn_guard.POLL_BOUND + turn_guard.POLL_STEP)
        self.assertEqual(turn_guard.POLL_BOUND, 4.0)
        started = time.monotonic()
        reason, _ = turn_guard.check(self.event([task()]), self.state, False, self.environ, self.config)
        elapsed = time.monotonic() - started
        self.assertIsNotNone(reason)
        self.assertGreaterEqual(elapsed, 3.9)
        self.assertLess(elapsed, 5.0)


class CapTests(Base):
    def test_block_names_the_task_and_stops_after_two(self):
        self.output()
        self.output("bq2")
        for count, (active, prompt) in enumerate(((False, "prompt-1"), (False, "prompt-2")), 1):
            reason, note = self.check([task()], stop_hook_active=active, prompt_id=prompt)
            self.assertHeld((reason, note))
            self.assertIn("%d of 2" % count, reason)
        self.assertFalse(os.path.exists(os.path.join(self.state_dir, SID + ".side-guard.json")))
        with open(self.counts, "rb") as fh:
            self.assertEqual(json.loads(fh.read())["blocks"], {"b58ki4brf": 2})
        reason, note = self.check([task()], stop_hook_active=False, prompt_id="prompt-3")
        self.assertIsNone(reason)
        self.assertTrue(note.startswith(turn_guard.PREFIX + " "), note)
        self.assertIn("b58ki4brf", note)
        self.assertNotIn("\n", note)
        self.assertEqual(self.check([task()], prompt_id="prompt-4"), (None, None))
        self.assertHeld(self.check([task(), task("bq2")], prompt_id="prompt-5"), "bq2")

    def test_a_turn_that_ends_again_at_once_is_not_held_again(self):
        """It said the task outlives it instead of waiting: no second hold and no note, in later turns too."""
        self.output()
        self.assertHeld(self.check([task()]))
        self.assertEqual(self.check([task()], after=turn_guard.DECLARED - 1, stop_hook_active=True), (None, None))
        self.assertEqual(self.check([task()], prompt_id="prompt-2"), (None, None))
        self.output("bq2")
        self.assertHeld(self.check([task(), task("bq2")], prompt_id="prompt-3"), "bq2")

    def test_another_turn_within_the_minute_is_held(self):
        """It never saw the first hold, so it declared nothing."""
        self.output()
        self.assertHeld(self.check([task()]))
        self.assertHeld(self.check([task()], after=1, prompt_id="prompt-2"))

    def test_a_turn_declares_only_the_task_it_was_held_for(self):
        self.output()
        self.output("bq2")
        self.assertHeld(self.check([task()]))
        self.assertHeld(self.check([task("bq2"), task()], after=5, prompt_id="prompt-2"), "bq2")
        self.assertHeld(self.check([task("bq2"), task()], after=5, prompt_id="prompt-2"))

    def test_a_turn_that_waited_is_held_again(self):
        self.output()
        self.assertHeld(self.check([task()]))
        self.assertHeld(self.check([task()], after=turn_guard.DECLARED, stop_hook_active=True))

    def test_a_hold_with_no_time_or_a_later_one_is_not_read_as_declared(self):
        self.output()
        for held in ({}, {"b58ki4brf": self.moment + 9_000}, {"b58ki4brf": "soon"}, {"b58ki4brf": True}, []):
            with self.subTest(held=held):
                self.write(self.counts, json.dumps({"format": 1, "blocks": {"b58ki4brf": 1}, "held": held,
                                                    "turn": {"prompt": "prompt-9", "blocks": 1}}))
                self.assertHeld(self.check([task()], after=1, prompt_id="prompt-9"))

    def test_a_turn_holds_at_most_twice_across_its_tasks(self):
        self.output()
        self.output("bq2")
        self.assertHeld(self.check([task(), task("bq2")]))
        self.assertHeld(self.check([task("bq2")], stop_hook_active=True), "bq2")   # the first one ended
        reason, note = self.check([task("bq2")], stop_hook_active=True)
        self.assertIsNone(reason)
        self.assertTrue(note.startswith(turn_guard.PREFIX + " ") and "2 holds this turn" in note, note)
        self.assertIn("bq2", note)
        self.assertNotIn("\n", note)
        with open(self.counts, "rb") as fh:
            self.assertEqual(json.loads(fh.read())["blocks"], {"b58ki4brf": 1, "bq2": 1})
        self.assertHeld(self.check([task("bq2")], prompt_id="prompt-2"), "bq2")

    def test_without_a_prompt_id_a_stop_chain_holds_once(self):
        self.output()
        event_kw = {"prompt_id": None}
        self.assertHeld(self.check([task()], stop_hook_active=False, **event_kw))
        self.assertAllowed(self.check([task()], stop_hook_active=True, **event_kw))
        self.assertHeld(self.check([task()], stop_hook_active=False, **event_kw))

    def test_a_capped_run_keeps_its_note_when_another_run_blocks(self):
        """Run A reaches its cap in the same Stop where run B holds: A's one note comes with B's block."""
        self.output()
        self.output("bq2")
        self.write(self.counts, json.dumps({"format": 1, "blocks": {"b58ki4brf": 2}}))
        reason, note = self.check([task(), task("bq2")], stop_hook_active=True)
        self.assertHeld((reason, note), "bq2")
        self.assertIsNotNone(note, "expected run A's note with the block")
        self.assertTrue(note.startswith(turn_guard.PREFIX + " ") and "b58ki4brf" in note, note)
        self.assertIn("still runs after 2 holds", note)
        with open(self.counts, "rb") as fh:
            self.assertEqual(json.loads(fh.read())["blocks"], {"b58ki4brf": 3, "bq2": 1})

    def test_a_config_without_a_state_folder_holds_and_counts(self):
        self.output()
        shutil.rmtree(self.state_dir)
        for count, active in ((1, False), (2, True)):
            reason, note = self.check([task()], stop_hook_active=active)
            self.assertHeld((reason, note))
            self.assertIn("%d of 2" % count, reason)
        with open(self.counts, "rb") as fh:
            self.assertEqual(json.loads(fh.read())["blocks"], {"b58ki4brf": 2})

    def test_count_that_cannot_be_written_holds_once_per_stop_chain(self):
        def count_is_a_folder():
            os.makedirs(self.counts)
            return lambda: os.rmdir(self.counts)

        def state_folder_is_a_file():
            shutil.rmtree(self.state_dir)
            self.write(self.state_dir, "")
            return lambda: os.remove(self.state_dir) or os.makedirs(self.state_dir)

        self.output()
        for name, unwritable in (("count path is a folder", count_is_a_folder),
                                 ("state folder is a file", state_folder_is_a_file)):
            with self.subTest(case=name):
                undo = unwritable()
                reason, note = self.check([task()], stop_hook_active=False)
                self.assertHeld((reason, note))
                self.assertIsNone(note)
                for active in (False, None, "true", 1):
                    with self.subTest(stop_hook_active=active):
                        self.assertHeld(self.check([task()], stop_hook_active=active))
                event = self.event([task()])
                del event["stop_hook_active"]
                clock = Clock()
                self.assertHeld(turn_guard.check(event, self.state, False, self.environ, self.config,
                                                 clock=clock, sleep=clock.sleep))
                reason, note = self.check([task()], stop_hook_active=True)
                self.assertIsNone(reason)
                self.assertIsNotNone(note, "expected the one-line note")
                self.assertTrue(note.startswith(turn_guard.PREFIX + " "), note)
                self.assertIn("block count cannot be written (%s)" % self.counts, note)
                self.assertIn("the turn ends without holding again", note)
                self.assertNotIn("\n", note)
                undo()
                self.assertHeld(self.check([task()], stop_hook_active=True))
                os.remove(self.counts)

    def test_block_reason_is_one_line_naming_the_run(self):
        self.output()
        reason, _ = self.check([task(description="line one\nline two\r\n" + "x" * 200)])
        self.assertHeld((reason, None))
        self.assertNotIn("\n", reason)
        self.assertNotIn("\r", reason)
        self.assertIn('"line one line two ', reason)
        self.assertNotIn("x" * 61, reason)
        self.assertIn("Wait", reason)

    def test_shell_reason_names_its_output_file_and_how_to_end_the_turn(self):
        path = self.output().replace("\\", "/")
        reason, _ = self.check([task()])
        command = ("sh -c 'i=0; until grep -qE \"^\\[(exited with code|killed)\" \"%s\" || [ \"$i\" -ge 120 ]; "
                   "do sleep 5; i=$((i+1)); done'" % path)
        self.assertEqual(reason, 'turn-guard: background task b58ki4brf ("gate run") is still running. Wait with one '
                         'bounded foreground Bash call: %s; then continue, and end the turn only with a result or a '
                         'question. If it is meant to outlive the turn (a server, a watcher), say so and end the turn. '
                         'Block 1 of 2.' % command)
        # A command the app's Bash tool runs on every platform: no double backslash, no sleep over 5 s, and no
        # `timeout` (macOS has none: the command would exit 127 at once).
        self.assertNotIn("\\\\", reason)
        self.assertEqual(re.findall(r"\bsleep (\d+)", reason), ["5"])
        self.assertNotIn("timeout", reason)

    def run_wait(self, path, steps):
        """Seconds the wait command took, run through sh from a script file with no pipes (3 steps: 15 s bound)."""
        sh = shutil.which("sh") or os.path.join(os.environ.get("ProgramFiles", ""), "Git", "usr", "bin", "sh.exe")
        self.assertTrue(os.path.isfile(sh), "sh not found")
        script = self.write(os.path.join(self.root, "wait.sh"), turn_guard.wait_command(path, steps) + "\n")
        started = time.monotonic()
        subprocess.run([sh, script], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=60)
        return time.monotonic() - started

    def test_the_wait_command_returns_on_each_trailer(self):
        for trailer in ("partial\n\n[exited with code 3]\n", "\n[killed]\n"):
            with self.subTest(trailer=trailer):
                self.assertLess(self.run_wait(self.output(text=trailer), 3), 4, "the wait did not see the trailer")

    def test_the_wait_command_ends_at_its_bound(self):
        self.assertEqual(turn_guard.WAIT_STEPS, 120)   # 120 steps of 5 s: 10 min
        elapsed = self.run_wait(self.output(text="still going\n"), 1)
        self.assertGreaterEqual(elapsed, 4.5)
        self.assertLess(elapsed, 15)


class LogTests(Base):
    def test_an_error_inside_the_check_allows_and_writes_one_stderr_line(self):
        import io
        import side_session_guard
        sys.path.insert(0, os.path.join(os.path.dirname(TOOL), "context-guard"))
        import context_guard
        stderr = io.StringIO()
        with mock.patch.object(turn_guard, "running_tasks", side_effect=RuntimeError("boom")), \
                mock.patch.object(sys, "stderr", stderr):
            self.assertEqual(side_session_guard.turn_end(self.event([task()]), self.state, context_guard), (None, None))
        self.assertEqual(stderr.getvalue().count("\n"), 1)
        self.assertTrue(stderr.getvalue().startswith(turn_guard.PREFIX + " ") and "boom" in stderr.getvalue())


MAIL = chr(0x2500) * 4 + " From:"   # an Orca worker's mail opens with box-drawing characters
ORCA = {"CLAUDE_CODE_ENTRYPOINT": "orca"}


def transcript_line(prompt_id, origin=None, content="run the gate", **extra):
    """A user line as the CLI writes it; `origin` None leaves out `turnOrigin`, as on meta lines."""
    line = {"parentUuid": None, "isSidechain": False, "type": "user",
            "message": {"role": "user", "content": content}, "uuid": "u-%s-%s" % (prompt_id, origin),
            "timestamp": "2026-12-02T10:00:00.000Z", "promptId": prompt_id}
    if origin is not None:
        line["turnOrigin"] = origin
        line["origin"] = {"kind": origin.replace("_", "-")}
    line.update(extra)
    return json.dumps(line, ensure_ascii=False)


# The previous turn, a person's, quotes this turn's id in its text; the Stop feedback shares the id but
# carries no turnOrigin, and comes before the starting line.
PREVIOUS = transcript_line("prompt-0", "human", 'what does "prompt-1" mean in a Stop event?')
FEEDBACK = transcript_line("prompt-1", None, [{"type": "text", "text": "Stop hook feedback:\nturn-guard: ..."}],
                           isMeta=True)


class Ticking(Clock):
    """A clock that moves one second each time it is read."""

    def __call__(self):
        self.now += 1.0
        return self.now


class TurnOriginTests(Base):
    def setUp(self):
        super().setUp()
        pinned = mock.patch.dict(os.environ)
        pinned.start()
        self.addCleanup(pinned.stop)
        for key in ("CLAUDE_CODE_ENTRYPOINT", "ORCA_TERMINAL_HANDLE"):
            os.environ.pop(key, None)

    def test_a_turn_a_person_started_is_not_held(self):
        rows = (
            ("desktop: typed", [transcript_line("prompt-1", "human")], {}, False),
            ("orca chat: typed", [transcript_line("prompt-1", "sdk")], ORCA, False),
            ("orca chat: typed, empty handle", [transcript_line("prompt-1", "sdk")],
             dict(ORCA, ORCA_TERMINAL_HANDLE=""), False),
            ("orca chat: typed, text blocks", [transcript_line(
                "prompt-1", "sdk", [{"type": "text", "text": "  run the gate"}, {"type": "text", "text": MAIL}])],
             ORCA, False),
            ("orca chat: typed, quotes worker mail", [transcript_line(
                "prompt-1", "sdk", "why did this fail? " + MAIL + " worker-1")], ORCA, False),
            ("orca chat: worker mail", [transcript_line(
                "prompt-1", "sdk", [{"type": "text", "text": "\n " + MAIL + " worker-1\n\ndone"}])], ORCA, True),
            ("orca chat: no text", [transcript_line(
                "prompt-1", "sdk", [{"type": "image", "source": {"type": "base64", "data": ""}}])], ORCA, True),
            ("orca worker session", [transcript_line("prompt-1", "sdk")],
             dict(ORCA, ORCA_TERMINAL_HANDLE="structworker_360d412c-0000"), True),
            ("task notification", [transcript_line("prompt-1", "task_notification",
                                                   "<task-notification>done</task-notification>")], {}, True),
            ("orca chat: task notification", [transcript_line(
                "prompt-1", "task_notification", "<task-notification>done</task-notification>")], ORCA, True),
            ("peer mail", [transcript_line("prompt-1", "peer", isMeta=True)], {}, True),
            ("side session start", [transcript_line("prompt-1", "host_synthetic")], {}, True),
            ("desktop: sdk", [transcript_line("prompt-1", "sdk")], {}, True),
            ("no line with the prompt id", [], {}, True),
            ("missing transcript", None, {}, True),
        )
        self.output()
        for name, lines, environ, held in rows:
            with self.subTest(case=name):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(self.counts)   # each row starts below the caps
                if lines is None:
                    os.remove(self.transcript)
                else:
                    self.write(self.transcript, "\n".join([PREVIOUS, FEEDBACK] + lines) + "\n")
                result = self.check([task()], environ=environ)
                if held:
                    self.assertHeld(result)
                else:
                    self.assertEqual(result, (None, None))

    def test_a_large_transcript_is_read_in_bounded_time_and_memory(self):
        import tracemalloc
        self.output()
        filler = transcript_line("prompt-0", None, [{"type": "tool_result", "content": "x" * 10000}],
                                 type="assistant")
        with open(self.transcript, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(PREVIOUS + "\n")
            for _ in range(3000):   # about 30 MB before the starting line
                fh.write(filler + "\n")
            fh.write(FEEDBACK + "\n" + transcript_line("prompt-1", "human") + "\n")
        self.assertGreater(os.path.getsize(self.transcript), 30 * 10 ** 6)
        started = time.monotonic()
        self.assertEqual(turn_guard.check(self.event([task()]), self.state, False, self.environ, self.config),
                         (None, None))
        self.assertLess(time.monotonic() - started, turn_guard.READ_BOUND)
        tracemalloc.start()
        try:
            self.assertEqual(self.check([task()]), (None, None))
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 2 * 10 ** 6)
        clock = Ticking()   # the read's deadline passes long before the starting line
        self.assertHeld(self.check([task()], clock=clock))

    def test_a_line_over_the_limit_is_skipped_without_being_held_whole(self):
        import tracemalloc
        self.output()
        # 8x the limit: read whole, either line alone would pass the 4x bound below
        # it quotes this turn's id mid-line, so a chunk of it would match the id if not skipped as a whole
        half = "x" * (4 * turn_guard.LINE_MAX + 7)
        huge = transcript_line("prompt-0", None, half + '"promptId": "prompt-1"' + half, type="assistant")
        huge_start = transcript_line("prompt-1", "human", "y" * (8 * turn_guard.LINE_MAX))
        for name, lines, held in (("huge line before the start", [huge, transcript_line("prompt-1", "human")], False),
                                  ("the starting line itself is huge", [huge_start], True)):
            with self.subTest(case=name):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(self.counts)
                self.write(self.transcript, "\n".join([PREVIOUS, FEEDBACK] + lines) + "\n")
                tracemalloc.start()
                try:
                    result = self.check([task()])
                    peak = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
                if held:
                    self.assertHeld(result)
                else:
                    self.assertEqual(result, (None, None))
                self.assertLess(peak, 4 * turn_guard.LINE_MAX)


class ConfigTests(Base):
    def level_file(self, level, value):
        body = json.dumps({"schema": 1, "turn_guard": {"enabled": value}})
        if level == 3:
            return self.write(os.path.join(self.config, "rigger", "config.json"), body)
        if level == 4:
            return self.write(os.path.join(self.project, ".claude", "rigger.json"), body)
        module = os.path.join(self.root, "company")
        self.write(os.path.join(module, ".claude-plugin", "plugin.json"), json.dumps({"name": "acme-rules"}))
        self.write(os.path.join(module, "rigger-module.json"), json.dumps({
            "schema": 1, "name": "acme-rules", "layer": "company", "config": {"turn_guard": {"enabled": value}}}))
        return module

    def test_config_turns_the_guard_off(self):
        self.output()
        for level in (2, 3, 4):
            with self.subTest(level=level):
                found = self.level_file(level, False)
                environ = {"RIGGER_MODULE_DIRS": found} if level == 2 else {}
                self.assertAllowed(self.check([task()], environ=environ))
                self.level_file(level, True)
                self.assertHeld(self.check([task()], environ=environ))
                self.level_file(level, "no")
                self.assertHeld(self.check([task()], environ=environ))
                shutil.rmtree(self.root + os.sep + "company", ignore_errors=True)
                for path in (os.path.join(self.config, "rigger"), os.path.join(self.project, ".claude")):
                    shutil.rmtree(path, ignore_errors=True)
                os.remove(self.counts)

    def test_a_config_that_does_not_load_keeps_the_guard_on(self):
        self.output()
        self.level_file(3, False)
        self.assertAllowed(self.check([task()]))
        sys.path.insert(0, turn_guard.ASSEMBLE)
        import discover
        with mock.patch.object(discover, "discover", side_effect=RuntimeError("broken install")):
            self.assertHeld(self.check([task()]))

    def test_project_level_comes_from_the_project_dir_not_the_cwd(self):
        self.output()
        self.level_file(4, False)
        elsewhere = os.path.join(self.root, "elsewhere")
        os.makedirs(elsewhere)
        self.assertAllowed(self.check([task()], cwd=elsewhere))
        self.assertHeld(self.check([task()], environ={"CLAUDE_PROJECT_DIR": elsewhere}))


class WiringTests(Base):
    def run_hook(self, event, environ=None):
        env = {key: value for key, value in os.environ.items()
               if not key.upper().startswith(("CLAUDE_", "HARNESS_", "RIGGER_"))}
        env.update(self.environ, CLAUDE_CONFIG_DIR=self.config, **(environ or {}))
        proc = subprocess.run([sys.executable, "-I", "-S", SCRIPT], input=json.dumps(event).encode("utf-8"),
                              capture_output=True, timeout=60, env=env)
        self.assertEqual((proc.returncode, proc.stderr), (0, b""))
        return json.loads(proc.stdout or b"{}")

    def test_the_stop_hook_blocks_before_its_transcript_check(self):
        self.output()
        data = self.run_hook(self.event([task()], stop_hook_active=True))
        self.assertEqual(sorted(data), ["decision", "reason"])
        self.assertEqual(data["decision"], "block")
        self.assertTrue(data["reason"].startswith(turn_guard.PREFIX + " ") and "b58ki4brf" in data["reason"])
        self.write(self.state, "---\ncoordinator: true\n---\n")
        self.assertEqual(self.run_hook(self.event([task()])), {})

    def test_a_turn_block_is_the_only_output(self):
        """With an open side session too, the turn guard's block is printed alone (the transcript is not read)."""
        self.write(self.transcript, json.dumps({"type": "user", "message": {"role": "user", "content": NOTE_TEXT}}) + "\n")
        self.output()
        data = self.run_hook(self.event([task()]))
        self.assertEqual(sorted(data), ["decision", "reason"])
        self.assertTrue(data["reason"].startswith(turn_guard.PREFIX + " "), data)

    def test_the_released_hold_prints_one_line(self):
        self.output()
        self.write(self.counts, json.dumps({"format": 1, "blocks": {"b58ki4brf": 2}}))
        data = self.run_hook(self.event([task()], stop_hook_active=True))
        self.assertEqual(sorted(data), ["systemMessage"])
        self.assertTrue(data["systemMessage"].startswith(turn_guard.PREFIX + " ") and "b58ki4brf" in data["systemMessage"])
        self.assertEqual(self.run_hook(self.event([task()], stop_hook_active=True)), {})

    def test_the_hook_prints_a_capped_runs_note_with_another_runs_block(self):
        self.output()
        self.output("bq2")
        self.write(self.counts, json.dumps({"format": 1, "blocks": {"b58ki4brf": 2}}))
        data = self.run_hook(self.event([task(), task("bq2")], stop_hook_active=True))
        self.assertEqual(sorted(data), ["decision", "reason", "systemMessage"])
        self.assertEqual(data["decision"], "block")
        self.assertIn("bq2", data["reason"])
        self.assertTrue(data["systemMessage"].startswith(turn_guard.PREFIX + " ") and "b58ki4brf" in data["systemMessage"])

    def test_the_stop_hook_holds_in_a_config_without_a_state_folder(self):
        self.output()
        shutil.rmtree(self.state_dir)
        data = self.run_hook(self.event([task()]))
        self.assertEqual(data.get("decision"), "block")
        self.assertTrue(data["reason"].startswith(turn_guard.PREFIX + " ") and "Block 1 of 2" in data["reason"])
        self.assertTrue(os.path.isfile(self.counts))

    def test_an_unwritable_count_holds_then_prints_one_line(self):
        self.output()
        shutil.rmtree(self.state_dir)
        self.write(self.state_dir, "")
        data = self.run_hook(self.event([task()]))
        self.assertEqual(data.get("decision"), "block")
        self.assertTrue(data["reason"].startswith(turn_guard.PREFIX + " "), data)
        data = self.run_hook(self.event([task()], stop_hook_active=True))
        self.assertEqual(sorted(data), ["systemMessage"])
        self.assertIn("block count cannot be written", data["systemMessage"])

    def test_an_open_side_session_still_blocks_with_bad_tasks(self):
        self.write(self.transcript, json.dumps({"type": "user", "message": {"role": "user", "content": NOTE_TEXT}}) + "\n")
        data = self.run_hook(self.event("not a list"))
        self.assertEqual(data.get("decision"), "block")
        self.assertTrue(data["reason"].startswith("side-session-guard: "), data)
        self.assertEqual(self.run_hook(self.event("not a list", stop_hook_active=True)), {})


if __name__ == "__main__":
    unittest.main()
