"""Tests for part.sh: the two failures it turns into one visible line, run through a real POSIX sh."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORE = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))

import parts  # noqa: E402  the part counts part.sh names in its lines
NO_PYTHON = b"Rigger rules not loaded: Python 3 not found (run /rigger-core:doctor)\n"
EXITED = "Rigger rules not loaded: the assembler exited {} (run /rigger-core:doctor)\n"
PRINTED_NOTHING = "Rigger rules not loaded: the assembler printed nothing (run /rigger-core:doctor)\n"
LOST = "Rigger rules part {} of {} not loaded: {} (run /rigger-core:doctor)\n"
COPIED = ("bin", ".claude-plugin", "rigger-module.json", "rigger-defaults.json", "agents", "skills")


def find_sh():
    if os.name == "nt":
        git_sh = Path(os.environ["ProgramFiles"], "Git", "usr", "bin", "sh.exe")
        return str(git_sh) if git_sh.is_file() else shutil.which("sh")
    return "/bin/sh"


SH = find_sh()


def posix(path):
    return Path(path).as_posix()


def wrapped(line):
    return json.loads(line.decode("utf-8"))["hookSpecificOutput"]["additionalContext"]


class Base(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(SH, "no POSIX sh found (Windows needs Git for Windows)")
        self.tmp = Path(tempfile.mkdtemp(prefix="part-sh-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.core = self.tmp / "rigger-core"
        for name in COPIED:
            source = CORE / name
            if source.is_dir():
                shutil.copytree(str(source), str(self.core / name))
            else:
                self.core.mkdir(exist_ok=True)
                shutil.copyfile(str(source), str(self.core / name))
        (self.core / "rules").mkdir()
        # A section ending in a blank line: part.sh must keep every trailing newline.
        (self.core / "rules" / "state-file.md").write_bytes(b"## State file\n\nkeep a state file\n\n")
        shutil.copyfile(str(CORE / "rules" / "skills.md"), str(self.core / "rules" / "skills.md"))
        target = self.core / "tools" / "assemble"
        target.mkdir(parents=True)
        for path in (CORE / "tools" / "assemble").iterdir():
            if path.is_file() and path.suffix in (".py", ".sh"):
                shutil.copyfile(str(path), str(target / path.name))
        self.config = self.tmp / "config"
        self.config.mkdir()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.stdin = json.dumps({"cwd": str(self.tmp), "source": "startup", "agent_type": "general-purpose"}).encode()

    def env(self, path=None, data=None):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE_", "HARNESS_", "RIGGER_"))}
        env.update({"CLAUDE_CONFIG_DIR": str(self.config), "CLAUDE_PLUGIN_ROOT": posix(self.core),
                    "HOME": str(self.home), "CLAUDE_PLUGIN_DATA": posix(self.tmp / "data") if data is None else data})
        # part.sh calls `sh` by name, as hook commands do: the sh folder must be on PATH.
        env["PATH"] = path if path is not None else os.pathsep.join([str(Path(SH).parent), env.get("PATH", "")])
        return env

    def run_part(self, *args, env=None, stdin=None):
        done = subprocess.run([SH, posix(self.core / "tools" / "assemble" / "part.sh")] + list(args),
                              input=self.stdin if stdin is None else stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env or self.env(), cwd=str(self.tmp), timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout


class PartShTests(Base):
    def test_no_python_prints_visible_line(self):
        for candidate in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3"):
            if os.name != "nt" and os.path.exists(candidate):
                self.skipTest("%s exists, so py.sh finds a real Python here" % candidate)
        stubs = self.tmp / "stubs"
        stubs.mkdir()
        for name in ("py", "python", "python3"):
            with open(str(stubs / name), "w", encoding="utf-8", newline="") as handle:
                handle.write("#!/bin/sh\nexit 1\n")
            (stubs / name).chmod(0o755)
        env = self.env(path=os.pathsep.join([str(stubs), str(Path(SH).parent)]), data="")
        self.assertEqual(self.run_part("1", env=env), NO_PYTHON)
        self.assertEqual(wrapped(self.run_part("1", "--subagent", env=env)), NO_PYTHON.decode())
        self.assertEqual(self.run_part("2", env=env), b"")
        self.assertEqual(self.run_part("2", "--subagent", env=env), b"")

    def test_assembler_exit_status_prints_visible_line(self):
        script = self.core / "tools" / "assemble" / "assemble.py"
        direct = subprocess.run([sys.executable, "-I", "-X", "utf8", str(script), "--part", "1"], input=self.stdin,
                                stdout=subprocess.PIPE, env=self.env(), cwd=str(self.tmp), timeout=60).stdout
        control = self.run_part("1")
        self.assertIn(b"Plugin root: ", control)
        self.assertIn(b"keep a state file\n\n## Skill triggers\n", control)
        self.assertIn(b"\n## Slots\n", control)
        self.assertTrue(control.endswith(b" | default |\n"), control[-40:])  # ## Slots closes rigger-core's rules
        self.assertEqual(control, direct)
        resume = json.dumps({"cwd": str(self.tmp), "source": "resume"}).encode()
        self.assertEqual(self.run_part("1", stdin=resume), b"")  # exit 10: nothing on purpose
        real = script.read_bytes()
        partial = b"import sys\nsys.stdout.write('half')\nsys.stdout.flush()\nraise SystemExit(1)\n"
        rows = (
            ("exit 3", b"raise SystemExit(3)\n", EXITED.format(3)),
            ("missing", None, EXITED.format(2)),
            ("empty file", b"", PRINTED_NOTHING),  # I3: a half-written cache exits 0 with no output
            ("partial output then exit 1", partial, EXITED.format(1)),  # M2
        )
        for name, body, line in rows:
            with self.subTest(name):
                if body is None:
                    script.unlink()
                else:
                    script.write_bytes(body)
                try:
                    self.assertEqual(self.run_part("1"), line.encode())
                    self.assertEqual(wrapped(self.run_part("1", "--subagent")), line)
                finally:
                    script.write_bytes(real)

    def test_a_failing_part_above_one_prints_its_own_line(self):
        # D29: each lost part says so with its own number; an empty part on purpose (exit 10) stays silent.
        self.assertEqual(self.run_part("2"), b"")
        self.assertEqual(self.run_part("2", "--subagent"), b"")
        script = self.core / "tools" / "assemble" / "assemble.py"
        real = script.read_bytes()
        partial = b"import sys\nsys.stdout.write('half')\nsys.stdout.flush()\nraise SystemExit(1)\n"
        rows = (
            ("exit 3", b"raise SystemExit(3)\n", "the assembler exited 3"),
            ("missing script", None, "the assembler exited 2"),
            ("empty file", b"", "the assembler printed nothing"),
            ("output then exit 1", partial, "the assembler exited 1"),
        )
        for name, body, reason in rows:
            if body is None:
                script.unlink()
            else:
                script.write_bytes(body)
            try:
                session, subagent = parts.SESSION_PARTS, parts.SUBAGENT_PARTS
                for args, count in ((("2",), session), (("3",), session), (("2", "--subagent"), subagent)):
                    with self.subTest(name, args=args):
                        line = LOST.format(args[0], count, reason)
                        out = self.run_part(*args)
                        if "--subagent" in args:
                            self.assertTrue(out.endswith(b"}\n"), out)
                            self.assertEqual(wrapped(out), line)
                        else:
                            self.assertEqual(out, line.encode())
            finally:
                script.write_bytes(real)

    @unittest.skipUnless(os.name == "nt", "a backslash separates folders only on Windows")
    def test_backslash_script_path(self):
        control = self.run_part("1")
        self.assertIn(b"keep a state file", control)
        path = str(self.core / "tools" / "assemble" / "part.sh")
        self.assertNotIn("/", path)
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        done = subprocess.run([SH, path, "1"], input=self.stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=self.env(), cwd=str(elsewhere), timeout=60)
        self.assertEqual((done.returncode, done.stdout), (0, control), done.stderr)

    def test_bare_script_name(self):
        # Started as `sh part.sh 1` from its own folder: $0 has no separator, so the folder is `.`.
        control = self.run_part("1")
        self.assertIn(b"keep a state file", control)
        done = subprocess.run([SH, "part.sh", "1"], input=self.stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=self.env(), cwd=str(self.core / "tools" / "assemble"), timeout=60)
        self.assertEqual((done.returncode, done.stdout), (0, control), done.stderr)


class MarkTests(Base):
    """The mark that tells a part that printed from one the host killed."""
    SID = "5d0c7b62-1f7e-4c55-8a55-2f6f3f0f9a01"

    def start(self, *args, source="startup", sid=SID, before=()):
        env = dict(self.env(), CLAUDE_CODE_SESSION_ID=sid)
        proc = subprocess.Popen([SH, *before, posix(self.core / "tools" / "assemble" / "part.sh"), *args], env=env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=str(self.tmp))
        proc.stdin.write(json.dumps({"cwd": str(self.tmp), "source": source, "session_id": sid,
                                     "agent_type": "general-purpose"}).encode())
        proc.stdin.close()
        self.addCleanup(proc.stdout.close)
        return proc

    def marks(self):
        return {p.name.rsplit("-", 1)[1]: p.read_text() for p in self.config.rglob("*.part-*")}

    def test_a_part_that_printed_or_had_nothing_to_print_leaves_an_empty_mark(self):
        for part, source, prints in (("1", "startup", True), ("2", "resume", False)):
            with self.subTest(part=part):
                proc = self.start(part, source=source)
                out = proc.stdout.read()
                self.assertEqual((proc.wait(60), bool(out), self.marks()[part]), (0, prints, ""))

    def test_a_part_that_named_its_failure_or_found_no_python_leaves_an_empty_mark(self):
        for body in ("raise SystemExit(1)\n", "print('rigger: Python 3.9+ not found; x')\n"):
            with self.subTest(body=body):
                (self.core / "tools" / "assemble" / "assemble.py").write_text(body)
                proc = self.start("2")
                proc.stdout.read()
                self.assertEqual((proc.wait(60), self.marks()), (0, {"2": ""}))

    def test_a_killed_part_leaves_its_mark(self):
        (self.core / "tools" / "assemble" / "assemble.py").write_text("import time\ntime.sleep(4)\nprint('late')\n")
        proc = self.start("3")
        limit = time.monotonic() + 30
        while self.marks().get("3") != "waiting\n" and time.monotonic() < limit:
            time.sleep(0.05)
        proc.kill()
        proc.wait(30)
        time.sleep(5)   # past the assembler's end: nothing may clear the mark after the kill
        self.assertEqual(self.marks(), {"3": "waiting\n"})

    def test_a_part_whose_reader_is_gone_keeps_its_mark(self):
        """The host stopped listening at the timeout, but the script lives on and prints into nothing."""
        (self.core / "tools" / "assemble" / "assemble.py").write_text("import time\ntime.sleep(2)\nprint('late')\n")
        # SIGPIPE ignored, as a host may leave it: the print fails instead of ending the script.
        proc = self.start("3", before=("-c", "trap '' PIPE; exec sh $0 $1"))
        proc.stdout.close()
        proc.wait(60)
        self.assertEqual(self.marks(), {"3": "waiting\n"})

    def test_a_subagent_part_and_an_unusable_session_id_leave_no_mark(self):
        for args, sid in ((("1", "--subagent"), self.SID), (("1",), "../x"), (("1",), "")):
            with self.subTest(args=args, sid=sid):
                proc = self.start(*args, sid=sid)
                self.assertTrue(proc.stdout.read())
                self.assertEqual((proc.wait(60), self.marks()), (0, {}))

    def test_a_mark_that_cannot_be_written_changes_nothing(self):
        (self.config / "rigger").write_text("a file where the folder belongs")
        proc = self.start("1")
        self.assertTrue(proc.stdout.read())
        self.assertEqual(proc.wait(60), 0)

    def test_the_command_a_prompt_names_prints_the_part(self):
        sys.path.insert(0, str(CORE / "tools" / "context-guard"))
        import context_guard
        core = self.tmp / "O'Brien's plugins" / "core"
        shutil.copytree(str(self.core), str(core))
        project = self.tmp / "it's a project"
        (project / ".claude").mkdir(parents=True)
        (project / ".claude" / "rigger.json").write_text("not json")   # the assembler names a config it cannot read
        with unittest.mock.patch.object(context_guard, "PART_SH", str(core / "tools" / "assemble" / "part.sh")):
            command = context_guard.lost_text([1], self.SID, str(project)).split("what it prints: ", 1)[1]
        self.assertTrue(command.endswith("' N"))
        script = self.tmp / "command.sh"
        script.write_bytes((command[:-1] + "1\n").encode())
        env = dict(self.env(), CLAUDE_CODE_SESSION_ID=self.SID)
        env.pop("CLAUDE_PLUGIN_ROOT")
        run = subprocess.run([SH, posix(script)], env=env, stdout=subprocess.PIPE, cwd=str(self.tmp), timeout=60)
        self.assertEqual((run.returncode, b"keep a state file" in run.stdout), (0, True))
        self.assertIn(b"rigger.json", run.stdout)


if __name__ == "__main__":
    unittest.main()
