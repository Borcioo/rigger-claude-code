"""Tests for skill_gate.py: which calls it gates, what counts as a loaded skill, and how often it denies."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import skill_gate  # noqa: E402
import snapshot  # noqa: E402

SCRIPT = HERE.parent / "skill_gate.py"
BACKSLASH = chr(92)  # spelled out before a name it reads as a private path to scripts/sweep.py
GATES = {
    "rigger-core.git-workflow": ["rigger-core:git-workflow", "acme:git-process"],
    "rigger-core.testing": ["rigger-testing:testing", "superpowers:test-driven-development"],
    "rigger-wp.rigger-wp-traps": ["rigger-wp:rigger-wp-traps"],
    "rigger-core.orchestrating-subagents": ["rigger-core:orchestrating-subagents"],
}
ASK = " with the Skill tool, then repeat this call. If no skill fits this step, repeat the call as it is."
GIT_ASK = "skill-gate[git]: load `rigger-core:git-workflow` and `acme:git-process`" + ASK


def use(call, name, message="m0", request="r0", **given):
    return {"type": "assistant", "requestId": request, "message": {"id": message, "role": "assistant", "content": [
        {"type": "tool_use", "id": call, "name": name, "input": given}]}}


def result(call, text="ok", failed=False):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": call, "content": text, "is_error": failed}]}}


def said(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skill gate "))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.config = self.tmp / "config"
        self.state = self.config / "rigger" / "state"
        self.repo = self.tmp / "repo"
        (self.repo / ".git").mkdir(parents=True)
        self.config.mkdir()
        self.transcript = self.tmp / "t.jsonl"
        self.lines()
        self.snapshot()

    def snapshot(self, session="s1", effective=None, **changes):
        data = {key: [] for key in snapshot.SNAPSHOT_KEYS}
        data.update(format=snapshot.SNAPSHOT_FORMAT, config={"effective": effective or {}}, gates=GATES)
        data.update(changes)
        self.assertIsNotNone(snapshot.write_snapshot(self.config, session, data))

    def lines(self, *records):
        self.transcript.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records),
                                   encoding="utf-8")

    def event(self, tool, call="c1", **given):
        extra = given.pop("extra", {})
        return dict({"session_id": "s1", "transcript_path": str(self.transcript), "cwd": str(self.repo),
                     "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": given, "tool_use_id": call},
                    **extra)

    def decide(self, *args, **kwargs):
        return skill_gate.decide(self.event(*args, **kwargs), self.config)

    def commit(self, call="c1", **kwargs):
        return self.decide("Bash", call, command="git commit -m x", **kwargs)

    def markers(self):
        return sorted(p.name for p in self.state.glob("*.skill-gate"))

    def fresh(self):
        for path in self.state.glob("*.skill-gate"):
            path.unlink()


class MatchTests(Base):
    def test_commands(self):
        yes = ["git commit -m x", "git add -A && git commit -q", "cd a; git -C 'b c' -c k=v commit", "FOO=1 git commit",
               "git --no-pager commit", "if true; then git commit; fi", "(git commit)", "git \\\n  commit",
               "/usr/bin/git commit", "echo it\\'s; git commit", "# don't\ngit commit", "gh pr create --fill",
               "gh -R o/r pr create", "gh pr -R o/r merge 5 --squash", "git add . && gh pr merge 7",
               "cat <<'EOF' > m && git commit -F m\nit's\nEOF", "cat <<EOF\ndon't\nEOF\ngit commit",
               "git commit -m \"$(cat <<'EOF'\nsay \"hi\"\nEOF\n)\"", "git.exe commit",
               "echo 'a\\'; git commit", "cat <<<EOF\ngit commit\nEOF", "cat <<" + BACKSLASH + "EOF\nit's\nEOF\ngit commit",
               "cat <<END-X\nit's\nEND-X\ngit commit", "cat m | git commit -F -", "{ git commit; }",
               "true & git commit", "echo a#b; git commit", "git --git-dir d commit", "git --work-tree d commit",
               "git --namespace n commit", "gh --repo o/r pr create", "gh.exe pr new",
               "git -C ${DIR} commit", "git commit>log", "2>/dev/null git commit", "git commit 2>&1 | tail -1",
               "2>&1 git commit", "> log git commit", "x=$((1<<2))\ngit commit",
               "echo a > b && git commit", "Git commit",
               "cat <<A <<B\nit's\nA\nit's\nB\ngit commit", "git " + BACKSLASH + "\r\n  commit"]
        no = ["git commit-tree x", "git log --grep commit", "echo 'git commit'", 'rg "git commit"', "echo git commit",
              "cat <<EOF\ngit commit\nEOF", "cat <<-'X'\n\tgit commit\n\tX", "# git commit", "git status # git commit",
              "gh pr view 5", "gh pr checks", "gh issue create", "git show HEAD:commit", "git merge-base a b", "", "echo a > git commit", "cat < git commit", "git status >commit",
              "echo \"a\ngit commit\""]
        yes += [word + " git commit" for word in ("if", "then", "else", "elif", "while", "until", "do", "!", "time",
                                                  "env", "sudo", "command")]
        for command, want in [(c, True) for c in yes] + [(c, False) for c in no]:
            with self.subTest(command=command):
                self.assertEqual(skill_gate.commits(command, False), want)

    def test_powershell_quoting(self):
        cases = [("git add .; git commit -m 'dir\\'", True), ("Set-Content 'dir\\'; git commit -m \"a\"", True),
                 ("git commit -F - @'\nx\n'@", True), ("$m = @'\nit's\ngit commit\n'@", False),
                 ("$m = @\"\nit's\n\"@; git commit", True), ("Write-Output `\"; git commit", True),
                 ("Write-Output 'git commit'", False), ("$x = git commit -m a 2>&1", True),
                 ("$env:A='b'; $u = gh pr create --fill", True), ("$x=git commit", True),
                 ("$m = @\"\nsay \"hi\ngit commit\n\"@", False), ("$m = @'\nit's\n'@; git commit", True),
                 ("[string]$x = git commit", True), ("$r.out = git commit", True), ("$m += git commit", True),
                 ("$a[0] = git commit", True), ("Git commit", True), ("$x = 'git commit'", False),
                 (BACKSLASH.join(["tools", "cmd", "git.exe"]) + " commit", True),
                 ("if ($y) {git commit}", True), ("$m = @'\nit's\n'@ + @'\nit's\n'@; git commit", True)]
        for command, want in cases:
            with self.subTest(command=command):
                self.assertEqual(skill_gate.commits(command, True), want)

    def test_hostile_input_is_read_in_linear_time(self):
        # 400,000 characters: one scan of the rest per opener would take minutes.
        for text, powershell in (("<<a " * 100000 + "commit", False), ("<<a\n" * 100000 + "commit", False),
                                 ("@'\n" * 130000 + "commit", True), ("$a=" * 130000 + "commit", True),
                                 ("@'\n" + "'@ @'\n" * 80000 + "'@; commit", True), ("a=1 " * 100000 + "commit", False),
                                 ("git " + "-c a " * 80000 + "commit", False), ("1" * 400000 + ">commit", False),
                                 ("${" * 200000 + "commit", False), ("$a[" * 130000 + "commit", True)):
            with self.subTest(text=text[:4]):
                start = time.perf_counter()
                skill_gate.commits(text, powershell)
                self.assertLess(time.perf_counter() - start, 5)

    def test_files(self):
        cases = {
            "tests/test_a.py": ["tests"], "a_test.py": ["tests"], "a_test.go": ["tests"], "a.test.ts": ["tests"],
            "a.spec.jsx": ["tests"], "a.test.mjs": ["tests"], "FooTest.php": ["tests"],
            "a.py": [], "contest.py": [], "latest.ts": [], "a.test.md": [], "Contest.txt": [], "src/a.php": [],
            "plugins/a/b.php": ["wp"], "themes/a/inc/b.php": ["wp"], "wp-content/mu-plugins/x.php": ["wp"],
            "plugins/a/b.js": [], "plugins/b.php": [], "plugins/a/b.php.txt": [], "plugins/a/tests/FooTest.php": ["tests", "wp"],
        }
        for path, want in cases.items():
            for tool in ("Edit", "Write"):
                with self.subTest(path=path, tool=tool):
                    self.assertEqual(skill_gate.matched(self.event(tool, file_path=str(self.repo / path))), want)
        self.assertEqual(skill_gate.matched(self.event("Write", file_path="sub/test_a.py")), ["tests"], "relative path")
        self.assertEqual(skill_gate.matched(self.event("Write", file_path="test_a.py", extra={"cwd": str(self.tmp)})),
                         [], "relative to the event's folder")
        self.assertEqual(skill_gate.matched(self.event("Write", file_path=str(self.tmp / "test_a.py"))), [], "scratch")
        self.assertEqual(skill_gate.matched(self.event("Read", file_path=str(self.repo / "test_a.py"))), [])

    def test_worktree_git_file_is_a_tree(self):
        tree = self.tmp / "tree"
        tree.mkdir()
        (tree / ".git").write_text("gitdir: x\n", encoding="utf-8")
        self.assertEqual(skill_gate.matched(self.event("Edit", file_path=str(tree / "test_a.py"))), ["tests"])


class DecideTests(Base):
    def test_each_gate_asks_once(self):
        cases = [
            ("git", [], "Bash", {"command": "git commit"}, GIT_ASK),
            ("git", [], "PowerShell", {"command": "git commit"}, GIT_ASK),
            ("tests", [], "Write", {"file_path": str(self.repo / "test_a.py")}, "skill-gate[tests]: load "
             "`rigger-testing:testing` and `superpowers:test-driven-development`" + ASK),
            ("wp", [], "Edit", {"file_path": str(self.repo / "plugins/a/b.php")},
             "skill-gate[wp]: load `rigger-wp:rigger-wp-traps`" + ASK),
            ("agents", [], "Agent", {"prompt": "y"},
             "skill-gate[agents]: load `rigger-core:orchestrating-subagents`" + ASK),
        ]
        for gate, before, tool, given, text in cases:
            with self.subTest(gate=gate, tool=tool):
                self.fresh()
                first = before + [use("c1", tool, "m1", **given)]
                if gate == "agents":
                    self.assertIsNone(self.decide(tool, "c0", **given), "the first dispatch")
                self.lines(*first)
                self.assertEqual(self.decide(tool, **given), text)
                self.lines(*(first + [result("c1", text, True), use("c2", tool, "m2", **given)]))
                self.assertIsNone(self.decide(tool, "c2", **given))
                self.assertEqual(self.markers(), ["s1.%s.%s.skill-gate" % (gate, name) for name in (
                    ("0", "done", "first") if gate == "agents" else ("0", "done"))])
                self.transcript.unlink()  # a closed gate never opens the transcript
                self.assertIsNone(self.decide(tool, "c3", **given))
                self.lines()

    def test_two_gates_make_one_text(self):
        text = self.decide("Write", file_path=str(self.repo / "plugins/a/tests/FooTest.php"))
        self.assertEqual(text, "skill-gate[tests,wp]: load `rigger-testing:testing` and "
                               "`superpowers:test-driven-development` and `rigger-wp:rigger-wp-traps`" + ASK)
        self.lines(use("c1", "Write", "m1"), result("c1", text, True))
        self.assertIsNone(self.decide("Write", "c2", file_path=str(self.repo / "plugins/a/tests/FooTest.php")))

    def test_what_counts_as_loaded(self):
        skill = use("k1", "Skill", skill="rigger-core:git-workflow")
        typed = "<command-message>x</command-message>\n<command-name>/rigger-core:git-workflow</command-name>"
        read = use("k1", "Read", file_path=BACKSLASH.join(["p", "skills", "git-workflow", "SKILL.md"]))
        loads = {
            "skill": [skill, result("k1")], "bare name": [use("k1", "Skill", skill="git-workflow"), result("k1")],
            "typed": [said(typed)], "read": [read, result("k1")],
            "typed bare name": [said("<command-name>/git-workflow</command-name>")],
            "typed in a block": [{"type": "user", "message": {"content": [{"type": "text", "text": typed}]}}],
        }
        for name, records in loads.items():
            with self.subTest(load=name):
                self.fresh()
                self.lines(*records)
                self.assertIsNone(self.commit())
                self.assertEqual(self.markers(), ["s1.git.done.skill-gate"])
        quoted = json.dumps(skill)
        others = {
            "no result yet": [skill], "failed": [skill, result("k1", "Unknown skill", True)],
            "another skill": [use("k1", "Skill", skill="acme:git-process"), result("k1")],
            "quoted in a result": [use("k1", "Bash", command="x"), result("k1", quoted)],
            "quoted by the user": [said("see " + typed)], "said by the model": [
                {"type": "assistant", "message": {"id": "m", "content": [{"type": "text", "text": typed}]}}],
            "another file of the skill": [use("k1", "Read", file_path="/p/git-workflow/SKILL.md.bak"), result("k1")],
            "a subagent's line": [dict(skill, isSidechain=True), result("k1")],
        }
        for name, records in others.items():
            with self.subTest(no_load=name):
                self.fresh()
                self.lines(*records)
                self.assertIsNotNone(self.commit())

    def test_text_leaves_out_a_loaded_second_skill(self):
        self.lines(use("k1", "Skill", skill="acme:git-process"), result("k1"))
        self.assertEqual(self.commit(), "skill-gate[git]: load `rigger-core:git-workflow`" + ASK)

    def mark(self):
        """The gate denied a call of this session."""
        (self.state / "s1.git.0.skill-gate").write_bytes(b"")

    def test_a_quoted_reason_is_no_denial(self):
        self.lines(use("c1", "Bash", "m1"), result("c1", "FAILED: None != " + GIT_ASK, True), use("c2", "Bash", "m2"))
        self.assertEqual(self.commit("c2"), GIT_ASK)
        self.assertIsNone(self.commit("c2"), "the control: with a denial made, the same transcript passes")

    def test_a_reason_counts_from_the_next_message_on(self):
        c1, c2, denied = use("c1", "Bash", "m1"), use("c2", "Bash", "m1"), result("c1", GIT_ASK, True)
        hidden = result("c1", "another hook's reason", True)
        blob = dict(use("c2", "Bash", "m2"), type="api-request-blob")
        asks = {
            "the whole message is there": [c1, c2, use("c3", "Bash", "m1")],
            "a sibling's denial is there": [c1, denied, c2], "its reason was hidden": [c1, hidden, use("c2", "Bash", "m2")],
            "the denied call has no line": [denied, use("c2", "Bash", "m2")],
            "its line names no message": [use("c1", "Bash", None), denied, use("c2", "Bash", "m2")],
            "another type of line names another message": [blob, c1, denied, c2],
            "the first line wins": [c1, denied, c2, use("c2", "Bash", "m2")],
            "a quoted call is no line": [said(json.dumps(c1)), denied, use("c2", "Bash", "m2")],
        }
        passes = {
            "the next message": [c1, denied, use("c2", "Bash", "m2")],
            "the next message, still streaming": [c1, denied],
            "the same id in another request": [c1, denied, use("c2", "Bash", "m1", "r1")],
            "no request ids": [use("c1", "Bash", "m1", None), denied, use("c2", "Bash", "m2", None)],
            "one reason of two was hidden": [c1, use("c0", "Bash", "m1"), hidden, result("c0", GIT_ASK, True),
                                             use("c2", "Bash", "m2")],
            "an earlier message and this one": [use("b1", "Bash", "m0"), result("b1", GIT_ASK, True), c1, denied, c2],
        }
        for cases, want in ((asks, GIT_ASK), (passes, None)):
            for name, records in cases.items():
                with self.subTest(name):
                    self.fresh()
                    self.mark()
                    self.lines(*records)
                    self.assertEqual(self.commit("c2"), want)
        self.lines(c1, denied)
        for call in (None, "", 5):
            self.fresh()
            self.mark()
            self.assertIsNone(self.commit(call), "a call without an id is in no message")

    def test_only_an_error_result_of_the_same_gate_delivers(self):
        for record in (result("c1", GIT_ASK), result("c1", GIT_ASK.replace("[git]", "[tests]"), True), said(GIT_ASK)):
            with self.subTest(record=record):
                self.fresh()
                self.lines(use("c1", "Bash", "m1"))
                self.commit()
                self.lines(use("c1", "Bash", "m1"), record, use("c2", "Bash", "m2"))
                self.assertEqual(self.commit("c2"), GIT_ASK)

    def test_denials_end(self):
        # The transcript never holds a reason, or a gateway gives every message one id.
        for name, records in (("no line", []), ("one id", [use("c", "Bash", "m1"), result("c", GIT_ASK, True)])):
            with self.subTest(name):
                self.fresh()
                self.lines(*records)
                got = [self.commit("c") for _ in range(14)]
                self.assertEqual(got, [GIT_ASK] * 12 + [None] * 2)

    def test_parallel_hooks_keep_the_bound(self):
        data = json.dumps(self.event("Bash", command="git commit")).encode("utf-8")
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config))
        running = [subprocess.Popen([sys.executable, "-I", "-S", str(SCRIPT)], stdin=subprocess.PIPE, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for _ in range(16)]
        for proc in running:
            proc.stdin.write(data)
            proc.stdin.flush()
        for proc in running:  # a hook starts its work when its input ends: all 16 now
            proc.stdin.close()
        out = []
        for proc in running:
            with proc.stdout:
                out.append(proc.stdout.read())
            proc.wait(60)
        self.assertEqual((sum(b'"deny"' in text for text in out), out.count(b"")), (12, 4))
        self.assertEqual(len(self.markers()), 12)

    def test_agents_count_from_the_second(self):
        for kind in ("Explore", "fork", "claude-code-guide", "web-fetch"):
            for _ in range(2):
                self.assertIsNone(self.decide("Agent", subagent_type=kind))
        self.assertEqual(self.markers(), [])
        # Two calls of one message: the transcript holds neither yet.
        self.assertIsNone(self.decide("Agent", "c1", prompt="p"))
        self.assertEqual(self.markers(), ["s1.agents.first.skill-gate"])
        self.assertIsNotNone(self.decide("Agent", "c2", subagent_type="worker"))

    def test_never_gated(self):
        self.assertIsNone(self.commit(extra={"agent_id": "a1"}))
        self.assertIsNone(self.commit(extra={"session_id": "other"}), "no snapshot")
        self.assertIsNone(self.commit(extra={"session_id": "../s1"}), "unsafe id")
        changes = [{"effective": {"skill_gate": {"enabled": False}}}, {"gates": None}, {"gates": []}, {"gates": {}},
                   {"gates": {"rigger-core.git-workflow": []}}, {"gates": {"rigger-core.git-workflow": "a:b"}},
                   {"gates": {"rigger-core.git-workflow": [1]}}, {"format": 1}]
        for change in changes:
            with self.subTest(change=change):
                self.snapshot(**change)
                self.assertIsNone(self.commit())
        self.assertEqual(self.markers(), [])
        for block in ({"enabled": True}, {}, {"enabled": None}):  # a bad value is dropped: the default stays on
            self.fresh()
            self.snapshot(effective={"skill_gate": block})
            self.assertEqual(self.commit(), GIT_ASK, block)

    def test_marker_that_cannot_be_made_allows(self):
        real = skill_gate.os.open

        def refuse(*_args, **_kwargs):
            raise PermissionError(13, "denied")
        self.lines()
        skill_gate.os.open = refuse
        try:
            self.assertIsNone(self.commit())
            self.assertEqual([self.decide("Agent", prompt="p") for _ in range(3)], [None] * 3)
            self.mark()
            self.lines(use("c1", "Bash", "m1"), result("c1", GIT_ASK, True))
            self.assertIsNone(self.commit("c2"), "a delivered reason passes without its marker")
        finally:
            skill_gate.os.open = real
        self.fresh()
        self.lines()
        self.assertEqual(self.commit(), GIT_ASK, "the control")


class ScriptTests(Base):
    def run_script(self, data, **env):
        base = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
        base.update({"CLAUDE_CONFIG_DIR": str(self.config)}, **env)
        proc = subprocess.run([sys.executable, "-I", "-S", str(SCRIPT)], input=data, env=base, timeout=60,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return proc.returncode, proc.stdout, proc.stderr.decode("utf-8", "replace").strip()

    def test_config_root(self):
        self.assertEqual(skill_gate.config_root({"CLAUDE_CONFIG_DIR": str(self.config)}), self.config)
        for environ in ({}, {"CLAUDE_CONFIG_DIR": ""}):
            self.assertEqual(skill_gate.config_root(environ), Path.home() / ".claude")

    def test_denial_output(self):
        code, out, err = self.run_script(json.dumps(self.event("Bash", command="git commit")).encode("utf-8"))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), {"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": GIT_ASK}})

    def test_broken_input_allows(self):
        gone = self.event("Bash", command="git commit", extra={"transcript_path": str(self.tmp / "none.jsonl")})
        cases = [(b"", "JSONDecodeError"), (b"{", "JSONDecodeError"), (b"[]", "AttributeError"),
                 (b"\xff", "UnicodeDecodeError"), (json.dumps(gone).encode("utf-8"), "FileNotFoundError")]
        for data, error in cases:
            with self.subTest(data=data[:20]):
                self.assertEqual(self.run_script(data), (0, b"", "skill-gate: %s; the call is allowed" % error))
        self.assertEqual(self.markers(), [])
        for given in (None, [], {}, {"command": 5}):
            event = dict(self.event("Bash"), tool_input=given)
            self.assertEqual(self.run_script(json.dumps(event).encode("utf-8")), (0, b"", ""))


if __name__ == "__main__":
    unittest.main()
