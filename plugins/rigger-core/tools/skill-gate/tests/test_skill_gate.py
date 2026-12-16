"""Tests for skill_gate.py: which calls it gates, what counts as a loaded skill, and how often it denies."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import skill_gate  # noqa: E402
import snapshot  # noqa: E402

SCRIPT = HERE.parent / "skill_gate.py"
GATES = {
    "rigger-core.git-workflow": ["rigger-core:git-workflow", "acme:git-process"],
    "rigger-core.testing": ["rigger-testing:testing", "superpowers:test-driven-development"],
    "rigger-wp.rigger-wp-traps": ["rigger-wp:rigger-wp-traps"],
    "rigger-core.orchestrating-subagents": ["rigger-core:orchestrating-subagents"],
}
ASK = " with the Skill tool, then repeat this call. Asked once per session; if no skill fits this step, " \
      "repeat the call as it is."
GIT_ASK = "skill-gate[git]: load `rigger-core:git-workflow` and `acme:git-process`" + ASK


def use(call, name, message="m0", **given):
    return {"type": "assistant", "message": {"id": message, "role": "assistant", "content": [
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
               "echo 'a\\'; git commit", "git \\\r\n  commit"]
        no = ["git commit-tree x", "git log --grep commit", "echo 'git commit'", 'rg "git commit"', "echo git commit",
              "cat <<EOF\ngit commit\nEOF", "cat <<-'X'\n\tgit commit\n\tX", "# git commit", "git status # git commit",
              "gh pr view 5", "gh pr checks", "gh issue create", "git show HEAD:commit", "git merge-base a b", "",
              "echo \"a\ngit commit\""]
        for command, want in [(c, True) for c in yes] + [(c, False) for c in no]:
            with self.subTest(command=command):
                self.assertEqual(skill_gate.commits(command, False), want)

    def test_powershell_quoting(self):
        cases = [("git add .; git commit -m 'C:\\'", True), ("Set-Content 'C:\\'; git commit -m \"a\"", True),
                 ("git commit -F - @'\nx\n'@", True), ("$m = @'\nit's\ngit commit\n'@", False),
                 ("$m = @\"\nit's\n\"@; git commit", True), ("Write-Output `\"; git commit", True),
                 ("Write-Output 'git commit'", False)]
        for command, want in cases:
            with self.subTest(command=command):
                self.assertEqual(skill_gate.commits(command, True), want)

    def test_files(self):
        cases = {
            "tests/test_a.py": ["tests"], "a_test.py": ["tests"], "a_test.go": ["tests"], "a.test.ts": ["tests"],
            "a.spec.jsx": ["tests"], "a.test.mjs": ["tests"], "FooTest.php": ["tests"],
            "a.py": [], "contest.py": [], "latest.ts": [], "a.test.md": [], "Contest.txt": [], "src/a.php": [],
            "plugins/a/b.php": ["wp"], "themes/a/inc/b.php": ["wp"], "wp-content/mu-plugins/x.php": ["wp"],
            "plugins/a/b.js": [], "plugins/b.php": [], "plugins/a/tests/FooTest.php": ["tests", "wp"],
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
        agents = [use("a0", "Agent", "m0", prompt="x"), result("a0")]
        cases = [
            ("git", [], "Bash", {"command": "git commit"}, GIT_ASK),
            ("git", [], "PowerShell", {"command": "git commit"}, GIT_ASK),
            ("tests", [], "Write", {"file_path": str(self.repo / "test_a.py")}, "skill-gate[tests]: load "
             "`rigger-testing:testing` and `superpowers:test-driven-development`" + ASK),
            ("wp", [], "Edit", {"file_path": str(self.repo / "plugins/a/b.php")},
             "skill-gate[wp]: load `rigger-wp:rigger-wp-traps`" + ASK),
            ("agents", agents, "Agent", {"prompt": "y"},
             "skill-gate[agents]: load `rigger-core:orchestrating-subagents`" + ASK),
        ]
        for gate, before, tool, given, text in cases:
            with self.subTest(gate=gate, tool=tool):
                self.fresh()
                first = before + [use("c1", tool, "m1", **given)]
                self.lines(*first)
                self.assertEqual(self.decide(tool, **given), text)
                self.lines(*(first + [result("c1", text, True), use("c2", tool, "m2", **given)]))
                self.assertIsNone(self.decide(tool, "c2", **given))
                self.assertEqual(self.markers(), ["s1.%s.asked.skill-gate" % gate, "s1.%s.done.skill-gate" % gate])
                self.transcript.unlink()  # a closed gate never opens the transcript
                self.assertIsNone(self.decide(tool, "c3", **given))
                self.lines()

    def test_two_gates_make_one_text(self):
        text = self.decide("Write", file_path=str(self.repo / "plugins/a/tests/FooTest.php"))
        self.assertEqual(text, "skill-gate[tests,wp]: load `rigger-testing:testing` and "
                               "`superpowers:test-driven-development` and `rigger-wp:rigger-wp-traps`" + ASK)
        self.lines(result("c1", text, True))
        self.assertIsNone(self.decide("Write", "c2", file_path=str(self.repo / "plugins/a/tests/FooTest.php")))

    def test_what_counts_as_loaded(self):
        skill = use("k1", "Skill", skill="rigger-core:git-workflow")
        typed = "<command-message>x</command-message>\n<command-name>/rigger-core:git-workflow</command-name>"
        read = use("k1", "Read", file_path="C:\\p\\skills\\git-workflow\\SKILL.md")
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

    def test_undelivered_ask_is_repeated_once(self):
        self.lines(use("c1", "Bash", "m1"))
        self.assertEqual(self.commit(), GIT_ASK)
        self.lines(use("c1", "Bash", "m1"), result("c1", "another hook's reason", True), use("c2", "Bash", "m2"))
        self.assertEqual(self.commit("c2"), GIT_ASK)
        self.assertIsNone(self.commit("c3"))

    def test_only_an_error_result_of_the_same_gate_delivers(self):
        for record in (result("c1", GIT_ASK), result("c1", GIT_ASK.replace("[git]", "[tests]"), True), said(GIT_ASK)):
            with self.subTest(record=record):
                self.fresh()
                self.lines(use("c1", "Bash", "m1"))
                self.commit()
                self.lines(use("c1", "Bash", "m1"), record, use("c2", "Bash", "m2"))
                self.assertEqual(self.commit("c2"), GIT_ASK)

    def test_calls_of_one_message_are_all_denied(self):
        both = [use("c1", "Bash", "m1"), use("c2", "Bash", "m1")]
        self.lines(*both)
        self.assertEqual([self.commit("c1"), self.commit("c1"), self.commit("c2")], [GIT_ASK] * 3)
        self.lines(*(both + [result("c1", GIT_ASK, True)]))
        self.assertEqual(self.commit("c2"), GIT_ASK)
        self.assertEqual(self.markers(), ["s1.git.asked.skill-gate"])

    def test_one_call_seen_by_two_handlers_is_denied_by_both(self):
        # `git commit && gh pr create` matches two `if` filters; the transcript may not hold the call yet.
        self.assertEqual([self.commit(), self.commit()], [GIT_ASK] * 2)
        self.assertEqual(self.markers(), ["s1.git.asked.skill-gate"])

    def test_a_reason_delivered_through_a_sibling_counts(self):
        both = [use("c1", "Bash", "m1"), use("c2", "Bash", "m1")]
        self.lines(*both)
        self.commit()
        self.lines(*(both + [result("c1", "another hook's reason", True), result("c2", GIT_ASK, True)]))
        self.assertIsNone(self.commit("c3"))

    def test_a_marker_is_made_once(self):
        path = skill_gate.Markers(self.config, "s1", "git").asked
        self.assertEqual([skill_gate.Markers.make(path, "c1"), skill_gate.Markers.make(path, "c2")], [True, False])
        self.assertEqual(Path(path).read_bytes(), b"c1")

    def test_an_answered_ask_is_over_even_with_one_message_id(self):
        # An API proxy may give every message the same id.
        self.lines(use("c1", "Bash", "m1"))
        self.assertEqual(self.commit(), GIT_ASK)
        self.lines(use("c1", "Bash", "m1"), result("c1", GIT_ASK, True), use("c2", "Bash", "m1"))
        self.assertIsNone(self.commit("c2"))

    def test_agent_count(self):
        def agent(call, message="m1", **given):
            return use(call, "Agent", message, **given)
        free = [agent("f%d" % i, subagent_type=kind) for i, kind in enumerate(
            ("Explore", "fork", "claude-code-guide", "web-fetch"))]
        cases = [
            ("first", [agent("c1")], False), ("two in one message", [agent("c1"), agent("c2")], True),
            ("three in one message", [agent("c1"), agent("c2"), agent("c3")], True),
            ("free ones first", free + [agent("c1")], False),
            ("not in the transcript", [agent("x"), agent("y")], False),
            ("older tool name", [use("x", "Task"), agent("c1", "m2", subagent_type="worker")], True),
        ]
        for name, records, denied in cases:
            with self.subTest(case=name):
                self.fresh()
                self.lines(*records)
                for call in [r["message"]["content"][0]["id"] for r in records if denied] or ["c1"]:
                    if call.startswith("c"):
                        self.assertEqual(self.decide("Agent", call, prompt="p") is not None, denied, call)
                self.assertEqual(bool(self.markers()), denied)
        self.lines(agent("x"), agent("y"), agent("c1", subagent_type="Explore"))
        self.assertIsNone(self.decide("Agent", subagent_type="Explore"))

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
        self.snapshot(effective={"skill_gate": {"enabled": True}})
        self.assertEqual(self.commit(), GIT_ASK, "the control")

    def test_marker_that_cannot_be_made_allows(self):
        real = skill_gate.os.open

        def refuse(*_args, **_kwargs):
            raise PermissionError(13, "denied")
        for failing in ("asked", "done"):
            with self.subTest(failing=failing):
                self.fresh()
                self.lines(use("c1", "Bash", "m1"), use("c2", "Bash", "m2"))
                if failing == "done":
                    self.assertEqual(self.commit(), GIT_ASK)
                skill_gate.os.open = refuse
                try:
                    self.assertIsNone(self.commit("c2"))
                finally:
                    skill_gate.os.open = real

    def test_empty_marker_is_an_older_ask(self):
        (self.state / "s1.git.asked.skill-gate").write_bytes(b"")
        self.assertEqual(self.commit(), GIT_ASK)
        self.assertIsNone(self.commit("c2"))


class ScriptTests(Base):
    def run_script(self, data, **env):
        base = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
        base.update({"CLAUDE_CONFIG_DIR": str(self.config)}, **env)
        proc = subprocess.run([sys.executable, "-I", "-S", str(SCRIPT)], input=data, env=base, timeout=60,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return proc.returncode, proc.stdout, proc.stderr.decode("utf-8", "replace").strip()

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
