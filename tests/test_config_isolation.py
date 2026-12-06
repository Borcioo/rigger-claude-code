"""A test run never touches the real Claude config folder (`~/.claude`): its state files drive the hooks of
live sessions. Each check runs under a fake home and fails when anything under that home's `.claude` changes.

python -I tests/test_config_isolation.py
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import run_tests  # noqa: E402

GUARD_TESTS = ("plugins/rigger-core/tools/side-session-guard/tests/test_side_session_guard.py",
               "plugins/rigger-core/tools/side-session-guard/tests/test_turn_guard.py")
# Writes where the guards write: `$CLAUDE_CONFIG_DIR`, else `~/.claude`.
PROBE = """import os
root = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join("~", ".claude"))
os.makedirs(os.path.join(root, "state"), exist_ok=True)
with open(os.path.join(root, "state", "probe.side-guard.json"), "w") as fh:
    fh.write("{}")
print("CONFIG " + root)
print("SESSION " + os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
print("# probe: 1 passed, 0 failed")
"""
# Store Python derives sys.executable from USERPROFILE, which a fake home on Windows must replace.
STORE_PYTHON = "WindowsApps" in sys.executable


def snapshot(folder):
    """Every path under `folder` with its size and mtime, folders included: a file made and removed again
    still moves its folder's mtime."""
    found = {}
    for path in [folder] + sorted(folder.rglob("*")):
        stat = path.stat()
        found[path.relative_to(folder).as_posix()] = (path.is_dir(), stat.st_size, stat.st_mtime_ns)
    return found


def printed(output, key):
    return [line[len(key) + 1:] for line in output.replace("\r\n", "\n").splitlines() if line.startswith(key + " ")]


@unittest.skipIf(STORE_PYTHON, "skipped: Store Python cannot run under a fake USERPROFILE")
class ConfigIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="config-isolation-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        self.config = self.home / ".claude"
        (self.config / "state").mkdir(parents=True)
        (self.config / "state" / "live.md").write_text("---\nplan: docs/p.md\n---\n", encoding="utf-8")
        # What run_tests passes on, under a home whose `~` is the fake one on every platform.
        self.env = dict(run_tests.clean_env(os.environ), HOME=str(self.home), USERPROFILE=str(self.home))
        self.before = snapshot(self.config)

    def probe(self, name):
        path = self.tmp / "tests" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(PROBE, encoding="utf-8")
        return path

    def test_the_snapshot_sees_a_probe_that_writes_into_the_home_config(self):
        # Positive control: without a scratch config the probe lands in the fake home, and the snapshot sees it.
        done = subprocess.run([sys.executable, "-I", str(self.probe("test_probe.py"))], env=self.env,
                              capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(printed(done.stdout.decode("utf-8"), "CONFIG"), [str(self.config)])
        changed = snapshot(self.config)
        self.assertIn("state/probe.side-guard.json", set(changed) - set(self.before))

    def test_run_tests_gives_each_file_a_scratch_config_and_session(self):
        results = [run_tests.run_file(self.probe(name), dict(self.env), root=self.tmp)
                   for name in ("test_one.py", "test_two.py")]
        self.assertEqual(snapshot(self.config), self.before)
        configs = [printed(result["output"], "CONFIG") for result in results]
        sessions = [printed(result["output"], "SESSION") for result in results]
        for (config,), (session,) in zip(configs, sessions):
            self.assertNotEqual(Path(config).resolve(), self.config.resolve())
            self.assertFalse(os.path.exists(config), "the scratch config outlived its file")
            self.assertRegex(session, r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
        self.assertNotEqual(configs[0], configs[1])
        self.assertNotEqual(sessions[0], sessions[1])

    def test_the_side_session_guard_tests_leave_the_home_config_alone(self):
        # Run directly, as `python -I <file>` and with no CLAUDE_CONFIG_DIR: the files must isolate themselves.
        procs = [subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(ROOT / name)], cwd=str(ROOT), env=self.env,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                 for name in GUARD_TESTS]
        for proc in procs:   # cleanups run last-in first: each child is killed before the fake home goes
            self.addCleanup(proc.kill)
        deadline = time.monotonic() + 100   # inside run_tests' TIMEOUT of 120 s for this file
        for name, proc in zip(GUARD_TESTS, procs):
            output = proc.communicate(timeout=max(1.0, deadline - time.monotonic()))[0].decode("utf-8", "replace")
            self.assertTrue(run_tests.evaluate(proc.returncode, output)["ok"], name + "\n" + output[-2000:])
        self.assertEqual(snapshot(self.config), self.before)


if __name__ == "__main__":
    unittest.main()
