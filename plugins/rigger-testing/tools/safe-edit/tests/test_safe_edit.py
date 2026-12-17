"""safe_edit.py: the in-place red run, one test per behaviour of the tool it replaces (safe-edit.ps1),
and the batch mode: many breaks in a few runs.

python -I -X utf8 test_safe_edit.py
"""
import contextlib
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from xml.sax.saxutils import quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_DIR = os.path.dirname(HERE)
SCRIPT = os.path.join(TOOL_DIR, "safe_edit.py")
sys.path.insert(0, TOOL_DIR)

from safe_edit import _subsets, platform_shell  # noqa: E402

# The tests that are not about the shell run the tool with its commands going through sh, which starts in a fraction
# of the time pwsh takes on Windows. `real_shell=True` runs the script as users do.
SHELL = ["sh", "-c"] if shutil.which("sh") else platform_shell()
POWERSHELL = SHELL[0] != "sh"
DRIVER = ("import sys; sys.path.insert(0, %r); import safe_edit as S; S.platform_shell = lambda: %r\n%%s\n"
          "sys.exit(S.main(sys.argv[1:]))" % (TOOL_DIR, SHELL))
# A command that prints `# tests 1` and exits 1 when the mutation (`guard = off`) is in the file it is given.
CHECK = ("import sys; t = open(sys.argv[1], encoding='utf-8').read(); bad = 'guard = off' in t; "
         "print('# tests 1'); sys.exit(1 if bad else 0)")
# Kills the tool, whose pid is in the backup of the file it is given.
KILL = ("import json, os, sys; "
        "os.kill(json.load(open(sys.argv[1] + '.safe-edit-backup', encoding='utf-8'))['pid'], 9)")


def command(*argv, powershell=POWERSHELL):
    """One command string for the shell: `argv` quoted for it."""
    if powershell:
        return "& " + " ".join("'" + part.replace("'", "''") + "'" for part in argv)
    return " ".join(shlex.quote(part) for part in argv)


def python_command(code, *args):
    return command(sys.executable, "-I", "-c", code, *args)


def kill(path):
    return python_command(KILL, path)


class SafeEditCase(unittest.TestCase):
    def setUp(self):
        self.work = os.path.abspath(tempfile.mkdtemp(prefix="safe-edit-test-"))
        self.addCleanup(shutil.rmtree, self.work, True)

    def fixture(self, name, text, bom=False):
        path = os.path.join(self.work, name)
        with open(path, "wb") as handle:
            handle.write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
        return path

    def read(self, path):
        with open(path, "rb") as handle:
            return handle.read()

    def text(self, path):
        return self.read(path).decode("utf-8")

    def tool(self, real_shell=False):
        return [sys.executable, "-I", "-X", "utf8"] + ([SCRIPT] if real_shell else ["-B", "-c", DRIVER % ""])

    def safe_edit(self, *argv, env=None, real_shell=False):
        proc = subprocess.run(self.tool(real_shell) + list(argv), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=180, env=env)
        return proc.returncode, proc.stdout.decode("utf-8").splitlines()

    @contextlib.contextmanager
    def patched(self, **values):
        """The tool's module in this process, with these names replaced and its commands going through SHELL."""
        import safe_edit
        values.setdefault("platform_shell", lambda: SHELL)
        real = {name: getattr(safe_edit, name) for name in values}
        for name, value in values.items():
            setattr(safe_edit, name, value)
        try:
            yield safe_edit
        finally:
            for name, value in real.items():
                setattr(safe_edit, name, value)

    def in_process(self, *argv):
        """(exit code, output lines) of the tool run in this process."""
        lines = []
        with self.patched(say=lines.append) as safe_edit:
            return safe_edit.main(list(argv)), lines

    def write(self, path, data):
        with open(path, "wb") as handle:
            handle.write(data)

    def left(self):
        return sorted(name for name in os.listdir(self.work) if "safe-edit" in name)

    def driven(self, patch, *argv):
        """The tool in its own process, after `patch` changed its module `S`."""
        code = DRIVER % ("import os\n" + patch)
        proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code] + list(argv),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        return proc.returncode, proc.stdout.decode("utf-8").splitlines()


class SafeEditTests(SafeEditCase):
    def red_args(self, path, find="guard = on", replace="guard = off", expect="# tests [1-9]", code=CHECK):
        return ["--path", path, "--find", find, "--replace", replace, "--run", python_command(code, path),
                "--expect-ran", expect]

    def test_edit_mode_replaces_one_match_and_keeps_lf(self):
        path = self.fixture("lf.txt", "a = 1;\nif (ok) {\n  go();\n}\n")
        code, lines = self.safe_edit("--path", path, "--find", "if (ok) {", "--replace", "if (true) {")
        self.assertEqual(code, 0)
        self.assertEqual(lines, ["safe-edit: replaced 1 match(es) in %s (line endings and BOM kept)." % path])
        self.assertEqual(self.read(path), b"a = 1;\nif (true) {\n  go();\n}\n")

    def test_edit_mode_keeps_crlf_and_a_bom_and_maps_a_lf_in_find_to_crlf(self):
        path = self.fixture("crlf.txt", "naïve\r\nif (ok) {\r\n  go();\r\n", bom=True)
        code, _lines = self.safe_edit("--path", path, "--find", "if (ok) {\n  go();", "--replace",
                                      "if (ok) {\n  stop();")
        self.assertEqual(code, 0)
        self.assertEqual(self.read(path), b"\xef\xbb\xbf" + "naïve\r\nif (ok) {\r\n  stop();\r\n".encode("utf-8"))

    def test_a_crlf_in_find_matches_a_lf_file(self):
        path = self.fixture("lf-find-crlf.txt", "a\nb\n")
        code, _lines = self.safe_edit("--path", path, "--find", "a\r\nb", "--replace", "a\r\nc")
        self.assertEqual((code, self.read(path)), (0, b"a\nc\n"))

    def test_no_match_is_refused_and_the_file_is_untouched(self):
        path = self.fixture("nomatch.txt", "alpha\n")
        code, lines = self.safe_edit("--path", path, "--find", "beta", "--replace", "gamma")
        self.assertEqual(code, 2)
        self.assertEqual(lines, ["safe-edit: REFUSED — expected 1 match(es) of --find in %s, found 0; "
                                 "nothing changed." % path])
        self.assertEqual(self.read(path), b"alpha\n")

    def test_two_matches_with_count_one_are_refused(self):
        path = self.fixture("twice.txt", "x x\n")
        code, lines = self.safe_edit("--path", path, "--find", "x", "--replace", "y")
        self.assertEqual(code, 2)
        self.assertEqual(lines, ["safe-edit: REFUSED — expected 1 match(es) of --find in %s, found 2; "
                                 "nothing changed." % path])
        self.assertEqual(self.text(path), "x x\n")

    def test_count_names_the_number_of_matches_to_replace(self):
        path = self.fixture("count.txt", "x x\n")
        code, _lines = self.safe_edit("--path", path, "--find", "x", "--replace", "y", "--count", "2")
        self.assertEqual((code, self.text(path)), (0, "y y\n"))
        code, lines = self.safe_edit("--path", path, "--find", "y", "--replace", "z", "--count", "3")
        self.assertEqual((code, self.text(path)), (2, "y y\n"))
        self.assertIn("expected 3 match(es) of --find in %s, found 2" % path, lines[0])

    def test_red_run_failing_command_exits_0_restores_the_file_and_the_command_sees_the_mutation(self):
        path = self.fixture("red.txt", "guard = on\n")
        code, lines = self.safe_edit(*self.red_args(path))
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[1:], ["# tests 1", "safe-edit: restored %s (hash checked)." % path,
                                     "safe-edit: RED as expected — the command exited 1 with the mutation "
                                     "in place."])
        self.assertTrue(lines[0].startswith("safe-edit: mutation applied (1 match(es)) to %s; running: " % path))
        self.assertEqual(self.text(path), "guard = on\n")
        self.assertFalse(os.path.exists(path + ".safe-edit-backup"))

    def test_not_red_a_passing_command_exits_4_and_the_file_is_restored(self):
        path = self.fixture("green.txt", "guard = on\n")
        code, lines = self.safe_edit(*self.red_args(path, replace="guard = still on"))
        self.assertEqual(code, 4, lines)
        self.assertEqual(lines[-1], "safe-edit: NOT RED — the command passed with the mutation in place; "
                                    "the check did not catch it.")
        self.assertEqual(self.text(path), "guard = on\n")

    def test_expect_ran_matches_regardless_of_case(self):
        path = self.fixture("expectcase.txt", "guard = on\n")
        code, lines = self.safe_edit(*self.red_args(path, expect="# TESTS [1-9]"))
        self.assertEqual(code, 0, lines)

    def test_run_without_expect_ran_is_refused_before_the_file_is_touched(self):
        path = self.fixture("noexpect.txt", "guard = on\n")
        code, lines = self.safe_edit("--path", path, "--find", "guard = on", "--replace", "guard = off", "--run",
                                     python_command(CHECK, path))
        self.assertEqual(code, 2)
        self.assertEqual(lines, ["safe-edit: REFUSED — --run needs --expect-ran '<regex>' matching a line only a "
                                 "test run prints (e.g. '# tests [1-9]'); without it a command that ran no test "
                                 "counts as red."])
        self.assertEqual(self.text(path), "guard = on\n")
        self.assertFalse(os.path.exists(path + ".safe-edit-backup"))

    def test_a_replacement_differing_only_in_case_is_a_mutation(self):
        path = self.fixture("case.txt", "flag = True\n")
        code, _lines = self.safe_edit("--path", path, "--find", "True", "--replace", "true")
        self.assertEqual((code, self.text(path)), (0, "flag = true\n"))

    def test_an_identical_find_and_replace_are_refused(self):
        path = self.fixture("same.txt", "flag = True\n")
        code, lines = self.safe_edit("--path", path, "--find", "True", "--replace", "True")
        self.assertEqual((code, lines), (2, ["safe-edit: REFUSED — --find and --replace are the same; that is "
                                             "no mutation."]))

    def test_an_empty_run_is_refused_with_or_without_expect_ran_and_the_file_is_untouched(self):
        path = self.fixture("emptyrun.txt", "guard = on\n")
        for extra in ([], ["--expect-ran", "x"]):
            with self.subTest(extra=extra):
                code, lines = self.safe_edit("--path", path, "--find", "guard = on", "--replace", "guard = off",
                                             "--run", "", *extra)
                self.assertEqual((code, lines), (2, ["safe-edit: REFUSED — --run is empty."]))
                self.assertEqual(self.text(path), "guard = on\n")

    def test_expect_ran_without_run_is_refused_and_the_file_is_untouched(self):
        path = self.fixture("expectonly.txt", "guard = on\n")
        code, lines = self.safe_edit("--path", path, "--find", "guard = on", "--replace", "guard = off",
                                     "--expect-ran", "x")
        self.assertEqual((code, lines), (2, ["safe-edit: REFUSED — --expect-ran needs --run."]))
        self.assertEqual(self.text(path), "guard = on\n")

    def test_no_evidence_expect_ran_never_matched_exits_3_and_the_file_is_restored(self):
        path = self.fixture("noevidence.txt", "guard = on\n")
        code, lines = self.safe_edit(*self.red_args(path, expect="# nothing printed like this"))
        self.assertEqual(code, 3, lines)
        self.assertEqual(lines[-1], "safe-edit: NO EVIDENCE — the output never matched --expect-ran "
                                    "'# nothing printed like this'; maybe no test ran (exit code 1).")
        self.assertEqual(self.text(path), "guard = on\n")

    def test_a_killed_run_leaves_a_backup_and_the_next_call_restores_the_file(self):
        path = self.fixture("killed.txt", "guard = on\nother edit kept\n")
        self.safe_edit("--path", path, "--find", "guard = on", "--replace", "guard = off", "--run", kill(path),
                       "--expect-ran", "x")
        self.assertEqual(self.text(path), "guard = off\nother edit kept\n")  # the mutation stays after the kill
        self.assertTrue(os.path.exists(path + ".safe-edit-backup"))
        code, lines = self.safe_edit("--path", path, "--restore")
        self.assertEqual(code, 0)
        self.assertEqual(lines, ["safe-edit: restored %s from a backup left by an earlier, interrupted run." % path,
                                 "safe-edit: nothing else to restore for %s." % path])
        self.assertEqual(self.text(path), "guard = on\nother edit kept\n")
        self.assertFalse(os.path.exists(path + ".safe-edit-backup"))

    def test_a_backup_whose_file_changed_since_is_refused_and_nothing_is_overwritten(self):
        path = self.fixture("drifted.txt", "guard = on\n")
        self.safe_edit("--path", path, "--find", "guard = on", "--replace", "guard = off", "--run", kill(path),
                       "--expect-ran", "x")
        with open(path, "wb") as handle:
            handle.write(b"someone edited this\n")
        code, lines = self.safe_edit("--path", path, "--restore")
        self.assertEqual(code, 2)
        self.assertEqual(lines, ["safe-edit: REFUSED — %s.safe-edit-backup exists, but %s changed after that "
                                 "run. Compare the two, put the right content back by hand, then delete the "
                                 "backup." % (path, path)])
        self.assertEqual(self.text(path), "someone edited this\n")
        self.assertTrue(os.path.exists(path + ".safe-edit-backup"))

    def killed_run(self, name):
        path = self.fixture(name, "guard = on\n")
        self.safe_edit("--path", path, "--find", "guard = on", "--replace", "guard = off", "--run", kill(path),
                       "--expect-ran", "x")
        self.assertTrue(os.path.exists(path + ".safe-edit-backup"))
        return path

    def test_a_backup_of_a_file_already_back_to_its_original_is_removed(self):
        path = self.killed_run("original.txt")
        with open(path, "wb") as handle:
            handle.write(b"guard = on\n")
        code, lines = self.safe_edit("--path", path, "--restore")
        self.assertEqual(code, 0)
        self.assertEqual(lines, ["safe-edit: removed a stale backup; %s already holds its original content." % path,
                                 "safe-edit: nothing else to restore for %s." % path])
        self.assertFalse(os.path.exists(path + ".safe-edit-backup"))

    def test_a_restore_whose_hash_does_not_match_the_backup_fails_and_keeps_the_backup(self):
        path = self.killed_run("tampered.txt")
        backup = path + ".safe-edit-backup"
        state = json.loads(self.read(backup).decode("utf-8"))
        state["originalSha256"] = "0" * 64
        with open(backup, "wb") as handle:
            handle.write(json.dumps(state).encode("utf-8"))
        code, lines = self.safe_edit("--path", path, "--restore")
        self.assertEqual(code, 1)
        self.assertEqual(lines, ["safe-edit: FAILED — RuntimeError: restored %s but its hash does not match "
                                 "the backup; the backup is kept at %s" % (path, backup)])
        self.assertTrue(os.path.exists(backup))

    def test_a_backup_of_an_older_version_is_restored_and_an_unreadable_one_is_refused(self):
        path = self.killed_run("older.txt")
        backup = path + ".safe-edit-backup"
        state = json.loads(self.read(backup).decode("utf-8"))
        older = {key: state[key] for key in state if key not in ("states", "batch")}
        older["mutatedSha256"] = state["states"][0]
        for bad in (b"{half", b"[1]", b"{}", json.dumps(dict(state, batch=5)).encode(),
                    json.dumps(dict(state, batch="ab")).encode(), json.dumps(dict(state, batch=[5])).encode(),
                    json.dumps(dict(state, states="x")).encode(), json.dumps(dict(state, originalSha256=1)).encode()):
            with self.subTest(bad=bad[:20] + bad[-20:]):
                self.write(backup, bad)
                code, lines = self.safe_edit("--path", path, "--restore")
                self.assertEqual((code, lines), (2, ["safe-edit: REFUSED — %s is no backup this script can read. Put "
                                                     "the right content back by hand, then delete it." % backup]))
                self.assertEqual((self.text(path), self.read(backup)), ("guard = off\n", bad))
        self.write(backup, json.dumps(older).encode())
        code, lines = self.safe_edit("--path", path, "--restore")
        self.assertEqual((code, self.text(path), self.left()), (0, "guard = on\n", []), lines)

    def test_a_backup_the_command_deleted_does_not_lose_the_original(self):
        path = self.fixture("cleaned.txt", "guard = on\n")
        code, lines = self.safe_edit(*self.red_args(path, code="import os, sys; os.remove(sys.argv[1] + "
                                                               "'.safe-edit-backup'); print('# tests 1'); sys.exit(1)"))
        self.assertEqual((code, self.text(path), self.left()), (0, "guard = on\n", []), lines)

    def test_an_edit_made_during_the_run_is_kept_beside_the_restored_file(self):
        path = self.fixture("edited.txt", "guard = on\n")
        self.fixture("edited.txt.safe-edit-edited", "an earlier one\n")
        self.fixture("edited.txt.safe-edit-edited-2", "the second\n")
        code, lines = self.safe_edit(*self.red_args(path, code="import sys; open(sys.argv[1], 'ab').write(b'mine'); "
                                                               "print('# tests 1'); sys.exit(1)"))
        self.assertEqual(code, 1, lines)
        self.assertEqual(lines[-3:], [
            "safe-edit: %s was edited during the run; that content is kept at %s.safe-edit-edited-3." % (path, path),
            "safe-edit: restored %s (hash checked)." % path,
            "safe-edit: FAILED — RuntimeError: edited during the run, so its result proves nothing: " + path])
        self.assertEqual(self.text(path), "guard = on\n")
        self.assertEqual(self.text(path + ".safe-edit-edited-3"), "guard = off\nmine")
        self.assertEqual(self.text(path + ".safe-edit-edited"), "an earlier one\n")
        self.assertEqual(self.text(path + ".safe-edit-edited-2"), "the second\n")
        self.assertEqual(self.left(), ["edited.txt.safe-edit-edited", "edited.txt.safe-edit-edited-2",
                                       "edited.txt.safe-edit-edited-3"])

    def test_a_backup_that_appears_after_the_check_is_not_overwritten(self):
        path = self.fixture("raced.txt", "guard = on\n")
        spec = self.fixture("batch.json", json.dumps([{"id": "x", "path": path, "find": "on", "replace": "off",
                                                       "tests": ["t"]}]))
        patch = ("real = S._decode\ndef decode(file):\n    open(file + '.safe-edit-backup', 'wb').write(b'theirs')\n"
                 "    return real(file)\nS._decode = decode")
        for argv in (self.run_args(path), ["--batch", spec, "--run", "x {junit}", "--expect-ran", "x", "--control",
                                           "c"]):
            with self.subTest(argv[0]):
                code, lines = self.driven(patch, *argv)
                self.assertEqual((code, lines[-1]), (2, "safe-edit: REFUSED — %s.safe-edit-backup appeared meanwhile; "
                                                        "another run uses that file." % path))
                self.assertEqual((self.text(path), self.read(path + ".safe-edit-backup")), ("guard = on\n", b"theirs"))
                os.remove(path + ".safe-edit-backup")

    def test_working_directory_is_the_cwd_of_the_command(self):
        path = self.fixture("cwd.txt", "guard = on\n")
        where = os.path.join(self.work, "elsewhere")
        os.mkdir(where)
        code, lines = self.safe_edit(*self.red_args(path, code="import os, sys; print('# tests 1'); "
                                                              "print('CWD=' + os.getcwd()); sys.exit(1)")
                                     + ["--working-directory", where])
        self.assertEqual(code, 0, lines)
        seen = [line[4:] for line in lines if line.startswith("CWD=")]
        self.assertEqual(len(seen), 1, lines)
        self.assertTrue(os.path.samefile(seen[0], where), (seen, where))

    def killed_write(self, path, argv, kill_on):
        """Run main in process; the `kill_on`-th os.replace is the kill: the temp file was written, nothing else."""
        calls = []
        real = os.replace

        class Killed(BaseException):
            pass

        def replace(src, dst):
            calls.append(dst)
            if len(calls) == kill_on:
                raise Killed()
            return real(src, dst)

        saved, os.replace = os.replace, replace
        try:
            with self.assertRaises(Killed), self.patched() as safe_edit:
                safe_edit._main(argv)
        finally:
            os.replace = saved
        return calls

    def run_args(self, path):
        return ["--path", path, "--find", "guard = on", "--replace", "guard = off", "--run",
                python_command(CHECK, path), "--expect-ran", "# tests [1-9]"]

    def test_a_kill_while_the_backup_is_written_leaves_no_truncated_backup(self):
        path = self.fixture("kill-backup.txt", "guard = on\n")
        self.killed_write(path, self.run_args(path), 1)
        self.assertEqual(self.text(path), "guard = on\n")
        self.assertFalse(os.path.exists(path + ".safe-edit-backup"))
        code, lines = self.safe_edit(*self.run_args(path))
        self.assertEqual(code, 0, lines)

    def test_a_kill_while_the_file_is_restored_leaves_a_whole_file_and_a_backup_that_restores_it(self):
        path = self.fixture("kill-restore.txt", "guard = on\n")
        calls = self.killed_write(path, self.run_args(path), 3)  # 1 backup, 2 mutation, 3 restore
        backup = path + ".safe-edit-backup"
        self.assertEqual(self.text(path), "guard = off\n")  # whole mutated file, not a partial write
        self.assertTrue(json.loads(self.read(backup).decode("utf-8"))["original"])
        code, lines = self.safe_edit("--path", path, "--restore")
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.text(path), "guard = on\n")
        self.assertFalse(os.path.exists(backup))

    def test_a_value_that_starts_with_a_dash_goes_with_an_equals_sign(self):
        path = self.fixture("dash.txt", "-old\n")
        code, lines = self.safe_edit("--path", path, "--find=-old", "--replace=-new")
        self.assertEqual((code, self.text(path)), (0, "-new\n"), lines)

    def test_an_expect_ran_that_is_no_regex_is_refused_before_the_file_is_touched(self):
        for bad in ("# tests [", "a{999999999999}"):
            with self.subTest(bad):
                path = self.fixture("badregex.txt", "guard = on\n")
                marker = os.path.join(self.work, "ran")
                code, lines = self.safe_edit(*self.red_args(path, expect=bad, code="open(%r, 'w').close()" % marker))
                self.assertEqual(code, 2, lines)
                self.assertTrue(lines[0].startswith("safe-edit: REFUSED — --expect-ran is not a usable regex: "), lines)
                self.assertEqual(self.text(path), "guard = on\n")
                self.assertFalse(os.path.exists(marker), "the command ran")

    def assert_link_refused(self, path, other):
        for what, argv in (("edit", ["--find", "on", "--replace", "off"]), ("restore", ["--restore"])):
            with self.subTest(what):
                code, lines = self.safe_edit("--path", path, *argv)
                self.assertEqual(code, 2, lines)
                self.assertEqual(lines, ["safe-edit: REFUSED — %s is a symlink or has other hard links; replacing "
                                         "it would cut the link. Edit it with the Edit tool, or name the real "
                                         "file." % path])
                self.assertEqual((self.text(path), self.text(other)), ("guard = on\n", "guard = on\n"))

    def test_a_hard_linked_file_is_refused_and_stays_linked(self):
        other = self.fixture("real.txt", "guard = on\n")
        path = os.path.join(self.work, "hard.txt")
        os.link(other, path)
        self.assert_link_refused(path, other)
        self.assertEqual(os.stat(path).st_nlink, 2)

    def test_a_symlink_is_refused_and_stays_a_link(self):
        other = self.fixture("target.txt", "guard = on\n")
        path = os.path.join(self.work, "soft.txt")
        try:
            os.symlink(other, path)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("this account cannot make a symlink: %s" % exc)
        self.assert_link_refused(path, other)
        self.assertTrue(os.path.islink(path))

    def test_the_temp_files_of_a_killed_write_are_removed_at_the_next_start(self):
        path = self.fixture("leftover.txt", "guard = on\n")
        temps = [path + ".safe-edit-tmp", path + ".safe-edit-backup.safe-edit-tmp"]
        for temp in temps:
            with open(temp, "wb") as handle:
                handle.write(b"half")
        code, lines = self.safe_edit("--path", path, "--restore")
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[:2], ["safe-edit: removed %s, left by a killed write." % temp for temp in temps])
        self.assertEqual([temp for temp in temps if os.path.exists(temp)], [])
        self.assertEqual(self.text(path), "guard = on\n")

    def edited_run(self, path):
        """The arguments of a run that writes under every name the tool has: the command edits the file too."""
        return self.red_args(path, code="import sys; open(sys.argv[1], 'ab').write(b'mine'); print('# tests 1'); "
                                        "sys.exit(1)")

    def plant(self, kind, foreign, name):
        try:
            {"symlink": os.symlink, "hard link": os.link}[kind](foreign, name)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("this account cannot make a %s: %s" % (kind, exc))

    def test_a_link_planted_at_a_name_the_tool_writes_never_leads_to_the_file_behind_it(self):
        backup, temp, edited = ".safe-edit-backup", ".safe-edit-tmp", ".safe-edit-edited"
        for suffix, expected in ((".safe-edit-lock", 2), (backup, 2), (temp, 1), (backup + temp, 1), (edited, 1),
                                 (edited + temp, 1)):
            for kind in ("symlink", "hard link", "dangling"):
                with self.subTest(suffix=suffix, kind=kind):
                    path = self.fixture("linked.txt", "guard = on\n")
                    foreign = os.path.join(self.work, "foreign")
                    if kind != "dangling":
                        self.write(foreign, b"4711")  # what a lock may hold, so only the link can be the reason
                    self.plant("symlink" if kind == "dangling" else kind, foreign, path + suffix)
                    code, lines = self.safe_edit(*self.edited_run(path))
                    if kind == "dangling":
                        self.assertFalse(os.path.exists(foreign))
                        expected = 1 if suffix == backup else expected  # it names no content: replaced, not followed
                    else:
                        self.assertEqual(self.read(foreign), b"4711")
                        os.remove(foreign)
                    self.assertEqual((code, self.text(path)), (expected, "guard = on\n"), lines)
                    if suffix == ".safe-edit-lock":
                        self.assertIn("%s%s is no lock file of this script" % (path, suffix), lines[-1])
                    for name in self.left():
                        os.remove(os.path.join(self.work, name))

    def test_a_file_that_is_no_lock_is_left_alone_and_a_leftover_lock_is_taken_over(self):
        path = self.fixture("named.txt", "guard = on\n")
        lock = path + ".safe-edit-lock"
        for content in (b"notes\n", b"12 notes", b"\x1a12", b"1" * 21):
            with self.subTest(content):
                self.write(lock, content)
                code, lines = self.safe_edit(*self.red_args(path))
                self.assertEqual((code, self.read(lock)), (2, content), lines)
                self.assertIn(lock + " is no lock file of this script", lines[-1])
        os.remove(lock)
        others = [("folder", lambda: os.mkdir(lock), os.rmdir)]
        if hasattr(os, "mkfifo"):
            others.append(("pipe", lambda: os.mkfifo(lock), os.remove))
        for kind, make, remove in others:
            with self.subTest(kind):
                make()
                code, lines = self.safe_edit(*self.red_args(path))
                self.assertEqual(code, 2, lines)
                self.assertIn(lock, lines[-1])
                remove(lock)
        for leftover in (b"", b"1234567890"):
            with self.subTest(leftover):
                self.write(lock, leftover)
                code, lines = self.safe_edit(*self.red_args(path))
                self.assertEqual((code, self.left()), (0, []), lines)

    def test_a_link_swapped_in_after_the_look_at_the_lock_is_not_followed(self):
        path = self.fixture("swapped.txt", "guard = on\n")
        lock, foreign, decoy = path + ".safe-edit-lock", self.fixture("foreign", "4711"), self.fixture("decoy", "")
        # The first look at the lock sees a plain file; the open after it meets what is really there.
        patch = ("real, looks = os.lstat, []\ndef lstat(name, **k):\n"
                 "    if str(name).endswith('-lock') and not looks:\n        looks.append(1)\n"
                 "        return real(%r)\n    return real(name, **k)\nos.lstat = lstat" % decoy)
        kinds = [(kind, lambda kind=kind: self.plant(kind, foreign, lock)) for kind in ("symlink", "hard link")]
        if hasattr(os, "mkfifo"):
            kinds.append(("pipe", lambda: os.mkfifo(lock)))
        for kind, make in kinds:
            with self.subTest(kind):
                make()
                code, lines = self.driven(patch, *self.red_args(path))
                self.assertEqual((code, self.text(foreign), self.text(path)), (2, "4711", "guard = on\n"), lines)
                self.assertIn(lock, lines[-1])
                os.remove(lock)
        code, lines = self.driven(patch, *self.red_args(path))  # its owner removed it after the look
        self.assertEqual((code, self.left()), (0, []), lines)

    def test_a_link_planted_again_after_a_temp_file_was_removed_is_not_followed(self):
        path = self.fixture("again.txt", "guard = on\n")
        temp, foreign = path + ".safe-edit-tmp", self.fixture("foreign", "4711")
        self.plant("symlink", foreign, temp)
        patch = ("real, temp, foreign = os.remove, %r, %r\ndef remove(name):\n    real(name)\n    if name == temp:\n"
                 "        os.symlink(foreign, name)\nos.remove = remove" % (temp, foreign))
        code, lines = self.driven(patch, *self.red_args(path))
        self.assertEqual((code, self.text(foreign), self.text(path)), (1, "4711", "guard = on\n"), lines)

    def test_windows_without_pwsh_runs_the_command_through_sh(self):
        asked = []

        def which(name):
            asked.append(name)
            return None

        self.assertEqual(platform_shell(which=which, windows=True), ["sh", "-c"])
        self.assertEqual(platform_shell(which=lambda name: "found-pwsh", windows=True),
                         ["found-pwsh", "-NoProfile", "-Command"])
        self.assertEqual(platform_shell(which=which, windows=False), ["sh", "-c"])
        self.assertEqual(asked, ["pwsh"])

    def test_platform_shell_is_recorded_in_the_backup(self):
        path = self.fixture("shell.txt", "guard = on\n")
        seen = os.path.join(self.work, "backup-seen.json")
        copy = "import shutil, sys; shutil.copyfile(sys.argv[1] + '.safe-edit-backup', sys.argv[2])"
        run = command(sys.executable, "-I", "-c", copy + "; print('# tests 1'); sys.exit(1)", path, seen,
                      powershell=platform_shell()[0] != "sh")
        args = ["--path", path, "--find", "guard = on", "--replace", "guard = off", "--run", run, "--expect-ran",
                "# tests 1"]
        code, lines = self.safe_edit(*args, real_shell=True)
        self.assertEqual(code, 0, lines)
        shell = json.loads(self.read(seen).decode("utf-8"))["shell"]
        pwsh = shutil.which("pwsh") if os.name == "nt" else None
        if pwsh:
            self.assertEqual((os.path.basename(shell[0]).lower().split(".")[0], shell[1:]),
                             ("pwsh", ["-NoProfile", "-Command"]))
        else:
            self.assertEqual(shell, ["sh", "-c"])


# A stand-in test runner: one test per `<letter> = <value>` line of the files it is given, its report in the shapes
# Pest and pytest write (nested suites, `name`/`classname`, failure text in an attribute or in the body).
# `x = unless:yz:value` acts as `x = value` while neither y nor z is off, and as `x = on` when one of them is.
RUNNER = r'''
import re, sys
from xml.sax.saxutils import quoteattr
report, files = sys.argv[-1], sys.argv[1:-1]
given = dict(re.findall(r"(?m)^(\w) = (.*)$", "\n".join(open(f, encoding="utf-8-sig").read() for f in files)))
def effective(value):
    if value.startswith("unless:"):
        hiding, value = value[len("unless:"):].split(":", 1)
        if any(given.get(key) == "off" for key in hiding):
            return "on"
    return value
values = {key: effective(value) for key, value in given.items()}
HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n<testsuites><testsuite name="all"><testsuite name="inner">'
TAIL = "</testsuite></testsuite></testsuites>"
BODY = {
    "off": '<failure type="ExpectationFailedException">it guardsFailed asserting that 2 is identical to 1.&#13;\n'
           'at tests/GuardTest.php:2</failure>',
    "syntax": '<failure message="Expected status 403 but received 500.">ParseError: Unclosed (</failure>',
    "import": '<failure message="ModuleNotFoundError: No module named x">E   import x</failure>',
    "error": '<error type="RuntimeException">it throwsRuntimeException: boom</error>',
    "skip": '<skipped/>',
}
def case(name, value="on", group="tests.GuardTest"):
    body = value[4:] if value.startswith("xml:") else BODY.get(value, "")
    return "<testcase classname=%s name=%s>%s</testcase>" % (quoteattr(group), quoteattr(name), body)
print("# tests %d" % len(values))
if "fatal" in values.values():  # a PHP fatal error: no report is written
    sys.exit(255)
if "broken" in values.values():  # pytest: a module that does not load stops the whole session
    cases = ['<testcase classname="" name="tests.guard"><error message="collection failure">SyntaxError: invalid '
             'syntax</error></testcase>']
else:
    cases = [case("guards " + key, "off" if value == "passing" else value) for key, value in values.items()]
    cases.append(case("guards a or b", "off" if "off" in (values.get("a"), values.get("b")) else "on"))
    cases.append(case("guards a and b", "off" if values.get("a") == values.get("b") == "off" else "on"))
    cases += [case("same", group=group) for group in ("tests.One", "tests.Two")] + [case("twin")] * 2
    cases.append(case("control"))
text = HEAD + "".join(cases) + TAIL
with open(report, "w", encoding="utf-8") as handle:
    handle.write(text[:-9] if "truncated" in values.values() else text)
sys.exit(0 if "passing" in values.values() else 1 if "<failure" in text or "<error" in text else 0)
'''
# Copies a file, its time included, to the next number in a folder: what each run of a batch saw.
RECORD = ("import os, shutil, sys; "
          "shutil.copy2(sys.argv[1], os.path.join(sys.argv[2], str(len(os.listdir(sys.argv[2])))))")
# Waits for a file; another file says that it waits.
WAIT = ("import os, sys, time; open(sys.argv[1], 'w').close(); end = time.time() + 60\n"
        "while not os.path.exists(sys.argv[2]) and time.time() < end: time.sleep(.02)")
# The n-th change on disk is the last thing the process does. The command is a stand-in whose control test passes.
DIE = """
import builtins, shlex
left = [%d]
def last(real, counts=lambda *a: True):
    def call(*a, **k):
        result = real(*a, **k)
        if counts(*a):
            left[0] -= 1
            if not left[0]:
                os._exit(9)
        return result
    return call
def command(command, cwd, shell):
    with builtins.open(shlex.split(command)[0], "w") as handle:
        handle.write('<testsuite><testcase name="control"/></testsuite>')
    return 0, ["ok"]
S.platform_shell = lambda: ["sh", "-c"]
S._run_command = command
S.open = last(open, lambda path, mode: "x" in mode)
os.open, os.replace, os.remove = last(os.open), last(os.replace), last(os.remove)
"""
FAILED = "it guardsFailed asserting that 2 is identical to 1. at tests/GuardTest.php:2"


class BatchTests(SafeEditCase):
    def setUp(self):
        super().setUp()
        self.runner = self.fixture("runner.py", RUNNER)
        self.one = self.fixture("one.txt", "a = on\nb = on\nc = on\n")
        self.two = self.fixture("two.txt", "d = on\r\ne = on\r\n", bom=True)
        self.before = self.contents()

    def contents(self):
        return self.read(self.one), self.read(self.two)

    def change(self, letter, value="off", tests=None, **more):
        path = self.one if letter in "abc" else self.two
        return dict({"id": "break-" + letter, "path": path, "find": letter + " = on",
                     "replace": "%s = %s" % (letter, value), "count": 1,
                     "tests": tests or ["guards " + letter]}, **more)

    def batch_args(self, breaks, run=None, expect="# tests [1-9]", control="control"):
        spec = self.fixture("batch.json", breaks if isinstance(breaks, str) else json.dumps(breaks))
        run = run or command(sys.executable, "-I", self.runner, self.one, self.two) + " {junit}"
        return ["--batch", spec, "--run", run, "--expect-ran", expect, "--control", control]

    def batch(self, breaks, env=None, real_shell=False, **more):
        return self.safe_edit(*self.batch_args(breaks, **more), env=env, real_shell=real_shell)

    def recorded(self, breaks):
        """(output lines, the copies of the first file that the runs of a batch saw)."""
        folder = os.path.join(self.work, "seen")
        os.mkdir(folder)
        _code, lines = self.batch(breaks, run=python_command(RECORD, self.one, folder) + "; "
                                  + command(sys.executable, "-I", self.runner, self.one, self.two) + " {junit}")
        return lines, [os.path.join(folder, str(number)) for number in range(len(os.listdir(folder)))]

    def table(self, values):
        """The verdict line of one break per value, all in one batch; a value is the XML inside its test's case."""
        letters = "abcdefghijklmnopqrstuvwxyz"[:len(values)]
        path = self.fixture("table.txt", "".join("%s = on\n" % letter for letter in letters))
        code, lines = self.batch(
            [{"id": letter, "path": path, "find": letter + " = on", "replace": "%s = xml:%s" % (letter, value),
              "tests": ["guards " + letter]} for letter, value in zip(letters, values)],
            run=command(sys.executable, "-I", self.runner, path) + " {junit}")
        found = [line for line in lines if line.startswith("safe-edit: ") and " — " in line]
        self.assertEqual(len(found), len(values), lines)
        return code, found

    def assert_restored(self):
        self.assertEqual(self.contents(), self.before)
        self.assertEqual(self.left(), [])

    def verdicts(self, lines):
        """The lines after the restore: the report."""
        return lines[lines.index("safe-edit: restored 2 file(s) (hash checked).") + 1:]

    def test_every_break_is_judged_from_a_few_runs_and_every_file_is_restored(self):
        code, lines = self.batch([self.change("a"), self.change("c"), self.change("d")])
        self.assertEqual(code, 0, lines)
        self.assertEqual([line for line in lines if line.startswith(("# tests", "safe-edit: run "))], [
            "safe-edit: run 1 of 3, 1 break", "# tests 5", "safe-edit: run 2 of 3, 1 break", "# tests 5",
            "safe-edit: run 3 of 3, 1 break", "# tests 5"])
        self.assertEqual(self.verdicts(lines), [
            "safe-edit: RED as expected — break-a: tests.GuardTest::guards a: " + FAILED,
            "safe-edit: RED as expected — break-c: tests.GuardTest::guards c: " + FAILED,
            "safe-edit: RED as expected — break-d: tests.GuardTest::guards d: " + FAILED,
            "safe-edit: FAILED, NOT ANNOUNCED — tests.GuardTest::guards a or b: " + FAILED,
            "safe-edit: batch of 3: 3 red, 0 not caught, 0 not decided."])
        self.assert_restored()

    def test_a_break_whose_expected_test_passed_is_not_caught_beside_one_that_is(self):
        code, lines = self.batch([self.change("c"), self.change("d", "still on")])
        self.assertEqual(code, 4, lines)
        self.assertEqual(self.verdicts(lines), [
            "safe-edit: RED as expected — break-c: tests.GuardTest::guards c: " + FAILED,
            "safe-edit: NOT CAUGHT — break-d: tests.GuardTest::guards d passed",
            "safe-edit: batch of 2: 1 red, 1 not caught, 0 not decided."])
        self.assert_restored()

    def test_a_break_with_one_passed_and_one_failed_test_is_not_caught(self):
        code, lines = self.batch([self.change("c", tests=["guards c", "guards d"]), self.change("a")])
        self.assertEqual(code, 4, lines)
        self.assertIn("safe-edit: NOT CAUGHT — break-c: tests.GuardTest::guards d passed", lines)

    def test_only_a_test_that_follows_its_own_break_through_the_runs_is_red(self):
        with open(self.two, "ab") as handle:
            handle.write(b"f = off\r\n")  # a test that is red before any break
        self.before = self.contents()
        harmless = self.change("a", "still on", ["guards a or b"])
        for breaks, expected in (
                ([harmless, self.change("b")], "NOT CAUGHT — break-a: tests.GuardTest::guards a or b passed"),
                ([self.change("d", tests=["guards f"]), self.change("c")],
                 "NOT DECIDED — break-d: tests.GuardTest::guards f failed or was skipped also without this break: "
                 "another break does that, or it was so before"),
                # From 5 breaks on a run holds several: a and b share their first run only.
                ([harmless, self.change("b"), self.change("c"), self.change("d"), self.change("e")],
                 "NOT DECIDED — break-a: tests.GuardTest::guards a or b failed or was skipped also without this break: "
                 "another break does that, or it was so before"),
                ([self.change("a", tests=["guards a and b"]), self.change("b"), self.change("c"), self.change("d"),
                  self.change("e")],
                 "NOT DECIDED — break-a: tests.GuardTest::guards a and b failed in only 1 of the 2 runs with this "
                 "break: it takes another break too, or the test is flaky"),
                ([self.change("a"), self.change("c", "still on", ["guards a"]), self.change("b"), self.change("d")],
                 "RED as expected — break-a: tests.GuardTest::guards a: " + FAILED)):
            with self.subTest(expected):
                _code, lines = self.batch(breaks)
                self.assertIn("safe-edit: " + expected, lines)
                self.assert_restored()

    def test_the_runs_of_a_break_are_few_and_never_include_those_of_another(self):
        for breaks, runs, size in ((1, 1, 1), (2, 2, 1), (3, 3, 1), (4, 4, 1), (5, 4, 2), (10, 5, 2), (70, 8, 4),
                                   (100, 9, 4)):
            with self.subTest(breaks):
                count, subsets = _subsets(breaks)
                self.assertEqual((count, len(subsets), len(set(subsets))), (runs, breaks, breaks))
                self.assertEqual({len(subset) for subset in subsets}, {size})
                self.assertLessEqual(frozenset().union(*subsets), frozenset(range(runs)))

    def test_breaks_that_share_a_test_are_not_decided_and_name_each_other(self):
        shared = "guards a or b"
        code, lines = self.batch([self.change("a", tests=["guards a", shared]), self.change("c"),
                                  self.change("b", tests=["tests.GuardTest::" + shared]), self.change("d")])
        self.assertEqual(code, 5, lines)
        self.assertEqual([line for line in self.verdicts(lines) if "NOT DECIDED" in line], [
            "safe-edit: NOT DECIDED — break-a: tests.GuardTest::guards a or b is also expected to fail for break-b",
            "safe-edit: NOT DECIDED — break-b: tests.GuardTest::guards a or b is also expected to fail for break-a"])
        self.assertEqual(lines[-1], "safe-edit: batch of 4: 2 red, 0 not caught, 2 not decided.")

    def test_a_test_that_did_not_fail_on_an_assertion_decides_nothing(self):
        # (the line of a break, that line with the break in, the tests it names, its verdict), all in one batch.
        rows = (
            ("c = on", "c = off", None, "RED as expected — c: tests.GuardTest::guards c: " + FAILED),
            ("d = on", "d = error", None, "NOT DECIDED — d: tests.GuardTest::guards d stopped with an error, not on an "
                                          "assertion: it throwsRuntimeException: boom"),
            ("e = on", "e = syntax", None, "NOT DECIDED — e: tests.GuardTest::guards e failed on code that does not "
                                           "load: Expected status 403 but received 500."),
            ("f = on", "f = import", None, "NOT DECIDED — f: tests.GuardTest::guards f failed on code that does not "
                                           "load: ModuleNotFoundError: No module named x"),
            ("g = on", "g = skip", None, "NOT DECIDED — g: tests.GuardTest::guards g was skipped"),
            ("h = on", "h = off", ["guards x"], "NOT DECIDED — h: no test named 'guards x' in the report"),
            ("i = on", "i = off", ["same"], "NOT DECIDED — i: 'same' names 2 tests in the report; write "
                                            "classname::name"),
            ("j = on", "j = off", ["tests.GuardTest::twin"],
             "NOT DECIDED — j: 'tests.GuardTest::twin' names 2 tests in the report; nothing tells them apart"),
            # Skipped, not passed, in the runs without the break.
            ("k = skip", "k = off", None, "NOT DECIDED — k: tests.GuardTest::guards k failed or was skipped also "
                                          "without this break: another break does that, or it was so before"),
            # A test that passed decides, even beside one that decides nothing: guards m is always skipped.
            ("l = on", "l = still on", ["guards l", "guards m"],
             "NOT CAUGHT — l (run alone): tests.GuardTest::guards l passed"),
            # A test that is there only with the break.
            ("n = on", "n = on\nz = off", ["guards z"], "NOT DECIDED — n: no test named 'guards z' in the report"))
        text = "".join(line + "\n" for line, _broken, _tests, _verdict in rows) + "m = skip\n"
        path = self.fixture("table.txt", text)
        code, lines = self.batch([{"id": line[0], "path": path, "find": line, "replace": broken,
                                   "tests": tests or ["guards " + line[0]]} for line, broken, tests, _verdict in rows],
                                 run=command(sys.executable, "-I", self.runner, path) + " {junit}")
        self.assertEqual(code, 4, lines)
        self.assertEqual([line[len("safe-edit: "):] for line in lines if line.startswith(("safe-edit: RED",
                                                                                          "safe-edit: NOT"))],
                         [verdict for _line, _broken, _tests, verdict in rows])
        self.assertEqual((self.text(path), self.left()), (text, []))

    HIDDEN = "p = on\nq = on\nr = off\ns = on\nt = on\nu = on\n"

    def hidden(self, alone, first=""):
        """Six breaks in four runs: p, q, r | p, s, t | q, s, u | r, t, u. p fails its test only without q and s, which
        share its runs; r, whose test fails before any break, acts as `alone` only without q and u, which share its
        runs; t is caught by nothing. `first` comes before the runner in the command."""
        breaks = (("p", "on", "unless:qs:off"), ("q", "on", "off"), ("r", "off", "unless:qu:" + alone),
                  ("s", "on", "off"), ("t", "on", "still on"), ("u", "on", "off"))
        path = self.fixture("hidden.txt", self.HIDDEN)
        return path, self.batch_args([{"id": letter, "path": path, "find": "%s = %s" % (letter, before),
                                       "replace": "%s = %s" % (letter, after), "tests": ["guards " + letter]}
                                      for letter, before, after in breaks],
                                     run=first + command(sys.executable, "-I", self.runner, path) + " {junit}")

    def test_a_break_not_caught_together_with_others_is_run_alone_before_it_is_called_not_caught(self):
        path, args = self.hidden("off")
        code, lines = self.safe_edit(*args)
        self.assertEqual(code, 4, lines)
        self.assertEqual([line for line in lines if line.startswith("safe-edit: run ")],
                         ["safe-edit: run %d of 4, 3 breaks" % number for number in range(1, 5)] + [
                             "safe-edit: run %d, %s alone: it was not caught together with other breaks, which can "
                             "hide it" % (number, letter) for number, letter in ((5, "p"), (6, "r"), (7, "t"))])
        self.assertEqual(lines[lines.index("safe-edit: restored 1 file(s) (hash checked).") + 1:], [
            "safe-edit: RED as expected — p (run alone): tests.GuardTest::guards p: " + FAILED,
            "safe-edit: RED as expected — q: tests.GuardTest::guards q: " + FAILED,
            "safe-edit: NOT DECIDED — r (run alone): tests.GuardTest::guards r failed or was skipped also without this "
            "break: another break does that, or it was so before",
            "safe-edit: RED as expected — s: tests.GuardTest::guards s: " + FAILED,
            "safe-edit: NOT CAUGHT — t (run alone): tests.GuardTest::guards t passed",
            "safe-edit: RED as expected — u: tests.GuardTest::guards u: " + FAILED,
            "safe-edit: batch of 6: 4 red, 1 not caught, 1 not decided."])
        self.assertEqual((self.text(path), self.left()), (self.HIDDEN, []))

        path, args = self.hidden("fatal")  # a run of one break alone needs the same evidence
        code, lines = self.safe_edit(*args)
        self.assertEqual(code, 3, lines)
        self.assertTrue(lines[-1].startswith("safe-edit: NO EVIDENCE — the command wrote no JUnit XML"), lines)
        self.assertEqual([line for line in lines if " alone: " in line or "RED as" in line], [
            "safe-edit: run 5, p alone: it was not caught together with other breaks, which can hide it",
            "safe-edit: run 6, r alone: it was not caught together with other breaks, which can hide it"])
        self.assertEqual((self.text(path), self.left()), (self.HIDDEN, []))

    def test_a_kill_in_a_run_of_one_break_alone_is_put_right_by_the_next_restore(self):
        alone = self.HIDDEN.replace("t = on", "t = still on")
        kill_alone = "import sys\nif open(sys.argv[1], encoding='utf-8').read() == sys.argv[2]: exec(sys.argv[3])"
        path = os.path.join(self.work, "hidden.txt")
        path, args = self.hidden("off", python_command(kill_alone, path, alone, KILL) + "; ")
        self.safe_edit(*args)
        self.assertEqual(self.text(path), alone)
        code, lines = self.in_process(*args[:2], "--restore")
        self.assertEqual((code, self.text(path), self.left()), (0, self.HIDDEN, []), lines)

    def test_a_failure_is_judged_by_the_kind_of_its_message(self):
        failure = "<failure message=%s>%s</failure>"
        quoted = "def test():\n&gt;   with pytest.raises(SyntaxError): parse()\nE   Failed: DID NOT RAISE"
        chained = "E   SyntaxError: bad\n\nDuring handling\n\nE   AssertionError: parser broke"
        red = [failure % (quoteattr(message), body.replace("\n", "&#10;")) for message, body in (
            ("AssertionError: 1 != 2", ""), ("assert 1 == 2", ""), ("AssertionError", ""),
            ("Failed: DID NOT RAISE <class 'SyntaxError'>", quoted), ("AssertionError: parser broke", chained),
            ("expected 1 to be 2", ""))]
        # PHPUnit and Pest: no message, the name glued to the text. The letter is the one the table gives the row.
        red += ["<failure>guards gstatus: 500 for a stranger</failure>",
                "<failure>guards hFailed asserting that 'x' contains 'syntax error, unexpected'.</failure>"]
        exception = [failure % (quoteattr(message), "") for message in (
            "NameError: name 'ownr' is not defined", "ValueError", "shop.errors.Denied: no", "re.error: x")]
        exception += ["<failure>TypeError: x is not a function</failure>",
                      failure % ('"AssertionError: 1 != 2"', "") + failure % ('"KeyError: 1"', "")]
        load = [failure % (quoteattr(name + ": x"), "") for name in (
            "SyntaxError", "IndentationError", "TabError", "ImportError", "ModuleNotFoundError", "ParseError")]
        load += ["<failure>Expected 403 but received 500.&#10;%s</failure>" % line for line in (
            "syntax error, unexpected token", "PHP Parse error:  syntax error, unexpected end of file",
            "Symfony\\ParseError: Unclosed (")]
        load += ["<failure>guards jParseError: Unclosed (</failure>"]
        error = ['<failure message="assert 0"/><error message="boom"/>', '<error message="failed on setup"/>']
        for values, verdict, reason in (
                (red, "RED as expected", ": "),
                (exception, "NOT DECIDED", " stopped on an exception, not on its own assertion: "),
                (load, "NOT DECIDED", " failed on code that does not load: "),
                (error, "NOT DECIDED", " stopped with an error, not on an assertion: ")):
            code, lines = self.table(values)
            self.assertEqual(code, 0 if values is red else 5, lines)
            for value, line in zip(values, lines):
                with self.subTest(value):
                    name = line.split(" — ")[1][0]
                    self.assertTrue(line.startswith("safe-edit: %s — %s: tests.GuardTest::guards %s%s"
                                                    % (verdict, name, name, reason)), line)

    def test_a_run_without_evidence_stops_the_batch(self):
        code, lines = self.batch([self.change("c"), self.change("d", "fatal"), self.change("a")])
        self.assertEqual(code, 3, lines)
        self.assertEqual([line for line in lines if line.startswith("safe-edit: run ")],
                         ["safe-edit: run 1 of 3, 1 break", "safe-edit: run 2 of 3, 1 break"])
        self.assertEqual([line for line in lines if "break-" in line], [])
        self.assert_restored()

    def test_a_run_that_proves_nothing_reports_no_break_as_red(self):
        for value, more, reason in (
                ("broken", {}, "the control test did not pass: no test named 'control' in the report"),
                ("fatal", {}, "the command wrote no JUnit XML to {junit}"),
                ("truncated", {}, "the JUnit XML cannot be read: "),
                ("passing", {}, "the command exited 0, but the report holds failed tests"),
                ("off", {"control": "guards c"}, "the control test did not pass: tests.GuardTest::guards c"),
                ("error", {"control": "guards d"}, "the control test did not pass: tests.GuardTest::guards d it thr"),
                ("import", {"control": "guards d"}, "the control test did not pass: tests.GuardTest::guards d Module"),
                ("skip", {"control": "guards d"}, "the control test did not pass: tests.GuardTest::guards d skipped"),
                ("off", {"expect": "never printed"}, "the output never matched --expect-ran 'never printed'")):
            with self.subTest(reason):
                code, lines = self.batch([self.change("c"), self.change("d", value)], **more)
                self.assertEqual(code, 3, lines)
                self.assertTrue(lines[-1].startswith("safe-edit: NO EVIDENCE — " + reason), lines[-1])
                self.assertEqual([line for line in lines if "RED as" in line], [])
                self.assert_restored()

    def test_a_failing_command_whose_report_holds_no_failure_is_no_evidence(self):
        run = command(sys.executable, "-I", self.runner, self.one, self.two) + " {junit}; exit 7"
        code, lines = self.batch([self.change("c", "still on"), self.change("d", "still on")], run=run)
        self.assertEqual((code, lines[-1]), (3, "safe-edit: NO EVIDENCE — the command exited 7, but the report holds "
                                                "no failed test"))

    def test_breaks_that_do_not_apply_are_named_and_nothing_runs(self):
        marker = os.path.join(self.work, "ran")
        run = python_command("open(%r, 'w').close()" % marker) + " {junit}"
        link = os.path.join(self.work, "link.txt")
        os.link(self.fixture("linked.txt", "a = on\n"), link)
        latin = os.path.join(self.work, "latin.txt")
        with open(latin, "wb") as handle:
            handle.write(b"a = on \xff\n")
        missing = os.path.join(self.work, "missing.txt")
        for bad, reasons in (
                ([self.change("d", find="z")], ["break-d: expected 1 match(es) of find in %s, found 0" % self.two]),
                ([self.change("d", find=" = on")], ["break-d: expected 1 match(es) of find in %s, found 2" % self.two]),
                ([self.change("d", find="z"), self.change("e", find="y")], ["break-d: expected", "break-e: expected"]),
                ([self.change("d", "on")], ["break-d: find and replace are the same"]),
                ([self.change("b", find="on\nb")], ["break-b overlaps break-a in %s" % self.one]),
                ([self.change("d", path=latin, find="a")], ["%s is not valid UTF-8" % latin]),
                ([self.change("d", path=link, find="a")], ["%s is a symlink or has other hard links" % link]),
                ([self.change("d", path=missing)], ["no such file: %s" % missing])):
            with self.subTest(reasons):
                code, lines = self.batch([self.change("a")] + bad, run=run)
                self.assertEqual(code, 2, lines)
                self.assertTrue(lines[-1].startswith("safe-edit: REFUSED — "), lines)
                for reason in reasons:
                    self.assertIn(reason, lines[-1])
                self.assertFalse(os.path.exists(marker), "the command ran")
                self.assert_restored()

    def test_several_breaks_in_one_file_are_matched_against_its_original_text(self):
        # break-b's find also occurs in what break-a puts in; the second spelling of the path is the same file.
        other = os.path.join(self.work, "ONE.TXT")
        if not os.path.exists(other):  # a file system that tells case apart: through a linked folder
            os.symlink(self.work, os.path.join(self.work, "alias"))
            other = os.path.join(self.work, "alias", "one.txt")
        # Five breaks: the runs hold b, a, c | b, d, e | a, d | c, e, then a alone (its test passed).
        lines, seen = self.recorded([self.change("b", "off\nx", path=other), self.change("a", "b = on"),
                                     self.change("c"), self.change("d"), self.change("e")])
        self.assertEqual([self.text(path) for path in seen], [
            "a = b = on\nb = off\nx\nc = off\n", "a = on\nb = off\nx\nc = on\n", "a = b = on\nb = on\nc = on\n",
            "a = on\nb = on\nc = off\n", "a = b = on\nb = on\nc = on\n"], lines)
        self.assert_restored()

    def test_two_contents_of_a_file_never_share_the_second_that_bytecode_caches_compare(self):
        later = int(time.time()) + 100  # whatever the runs take, a time from the clock would come before it
        os.utime(self.one, (later, later))
        _lines, seen = self.recorded([self.change("a"), self.change("b"), self.change("c")])
        times = [later] + [int(os.stat(path).st_mtime) for path in seen + [self.one]]
        self.assertEqual((len(times), times), (5, sorted(set(times))))

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest is not installed")
    def test_real_pytest_runs_are_judged(self):
        module = self.fixture("guarded.py", "LIMIT = 5\ndef owner(user):\n    return user == 'me'\n"
                                            "def parse(text):\n    if text == '(': raise SyntaxError(text)\n"
                                            "def total(count):\n    return count\n"
                                            "def name():\n    return 'x'\n")
        tests = self.fixture("test_guarded.py", "import guarded, pytest\n"
                             "def test_owner(): assert not guarded.owner('x')\n"
                             "def test_parse():\n    with pytest.raises(SyntaxError): guarded.parse('(')\n"
                             "def test_total(): assert guarded.total(1) == 1\n"
                             "def test_limit(): assert guarded.owner('me')\n"
                             "def test_name(): assert guarded.name() == 'x'\n"
                             "def test_control(): assert True\n")
        self.fixture("pytest.ini", "[pytest]\n")  # else pytest looks for a project in the folders above
        run = command(sys.executable, "-I", "-m", "pytest", "-q", "-p", "no:cacheprovider", tests)
        code, lines = self.batch(
            [{"id": name, "path": module, "find": find, "replace": replace, "tests": ["test_" + name]}
             for name, find, replace in (
                 ("owner", "user == 'me'", "user != '12'"), ("parse", "text == '('", "text == ')'"),
                 ("total", "return count", "return cuont"), ("limit", "LIMIT = 5", "LIMIT = 6"),
                 ("name", "return 'x'", "return 'y'"))],
            run=run + " --junitxml={junit}", expect="passed|failed", control="test_control")
        self.assertEqual(code, 4, lines)
        self.assertEqual([line.split(": ")[1] for line in lines if line.startswith("safe-edit: ") and " — " in line], [
            "RED as expected — owner", "RED as expected — parse", "NOT DECIDED — total",
            "NOT CAUGHT — limit (run alone)", "RED as expected — name"], lines)

    def test_the_report_path_is_quoted_for_each_shell(self):
        folder = os.path.join(self.work, "it's a $HOME")
        os.mkdir(folder)
        platform = platform_shell()[0] != "sh"
        shells = [(platform, os.environ["PATH"])]
        sh = shutil.which("sh")
        if platform and sh:
            self.assertIsNone(shutil.which("pwsh", path=os.path.dirname(sh)))
            shells.append((False, os.path.dirname(sh)))
        for powershell, path in shells:
            with self.subTest(powershell=powershell):
                env = dict(os.environ, TEMP=folder, TMP=folder, TMPDIR=folder, PATH=path)
                run = command(sys.executable, "-I", self.runner, self.one, self.two, powershell=powershell) + " {junit}"
                code, lines = self.batch([self.change("a"), self.change("d")], env=env, run=run, real_shell=True)
                self.assertEqual(code, 0, lines)
                self.assertEqual(os.listdir(folder), [])

    def killed_batch(self):  # the first of four runs holds the first three breaks
        self.batch([self.change(letter) for letter in "adbec"], run=kill(self.one) + " # {junit}")
        self.assertEqual(self.contents(), (b"a = off\nb = off\nc = on\n", b"\xef\xbb\xbfd = off\r\ne = on\r\n"))

    def test_a_killed_run_is_restored_in_every_file_even_by_a_batch_that_names_only_one(self):
        self.killed_batch()
        spec = self.fixture("narrow.json", json.dumps([self.change("a")]))
        code, lines = self.safe_edit("--batch", spec, "--restore")
        self.assertEqual((code, lines), (0, [
            "safe-edit: restored %s from a backup left by an earlier, interrupted run." % self.one,
            "safe-edit: restored %s from a backup left by an earlier, interrupted run." % self.two,
            "safe-edit: nothing else to restore for %s, %s." % (self.one, self.two)]))
        self.assert_restored()

    def test_the_single_mode_settles_every_file_of_a_killed_batch(self):
        for argv in (["--restore"], ["--find", "e = on", "--replace", "e = on "]):
            with self.subTest(argv[0]):
                self.killed_batch()
                code, lines = self.safe_edit("--path", self.two, *argv)
                self.assertEqual((code, self.read(self.one), self.left()), (0, self.before[0], []), lines)

    def test_a_kill_at_any_change_on_disk_is_put_right_by_the_next_restore(self):
        args = self.batch_args([self.change("a"), self.change("d"), self.change("b")], run="{junit}", expect="ok")
        seen, step = set(), 0
        while True:
            step += 1
            code, lines = self.driven(DIE % step, *args)
            if code != 9:
                break
            seen.add(self.contents())
            by_path = step % 2
            again, lines = self.in_process(*(["--path", self.two] if by_path else args[:2]), "--restore")
            self.assertEqual((step, again, self.contents()), (step, 0, self.before), lines)
            if not by_path:
                self.assertEqual((step, self.left()), (step, []))
            for name in self.left():  # what --path could not know of: the other file's lock and half-written files
                os.remove(os.path.join(self.work, name))
        self.assertEqual(code, 5, lines)
        self.assertGreater(step, 20)
        self.assertEqual(len(seen), 5)  # the original, the three runs, and one file changed before the other
        self.assert_restored()

        self.killed_batch()
        killed = {name: self.read(os.path.join(self.work, name)) for name in self.left() + ["one.txt", "two.txt"]}
        step = 0
        while True:  # the same for a kill of the restore itself
            step += 1
            for name, data in killed.items():
                self.write(os.path.join(self.work, name), data)
            code, lines = self.driven(DIE % step, "--path", self.one, "--restore")
            if code != 9:
                break
            again, lines = self.in_process(*args[:2], "--restore")
            self.assertEqual((step, again), (step, 0), lines)
            self.assert_restored()
        self.assertEqual(code, 0, lines)
        self.assertGreater(step, 6)

    def test_a_file_that_took_the_place_of_the_lock_is_not_removed(self):
        import safe_edit
        lock, real = self.one + ".safe-edit-lock", os.close

        def close(fd):  # POSIX swaps before it, Windows can only after it: an open file stays in its place there
            real(fd)
            if os.name == "nt":
                os.remove(lock)
                self.write(lock, b"another file")

        with safe_edit.Claims() as claims:
            claims.take(self.one)
            if os.name != "nt":
                os.remove(lock)
                self.write(lock, b"another file")
            os.close = close
            try:
                claims.__exit__()
            finally:
                os.close = real
        self.assertEqual(self.left(), ["one.txt.safe-edit-lock"])
        self.assertEqual(self.read(lock), b"another file")

    @unittest.skipUnless(os.name == "posix", "Windows does not remove a file that is open")
    def test_a_lock_file_removed_before_it_was_locked_is_made_again(self):
        import fcntl

        import safe_edit
        lock, real, calls = self.one + ".safe-edit-lock", fcntl.flock, []

        def flock(fd, how):  # the owner ends, and takes the file along, between the open and the first lock
            if not calls:
                os.remove(lock)
            calls.append(fd)
            return real(fd, how)

        fcntl.flock = flock
        try:
            with safe_edit.Claims() as claims:
                claims.take(self.one)
                self.assertTrue(os.path.exists(lock))
        finally:
            fcntl.flock = real

    def test_a_file_of_a_live_run_is_refused_and_named_with_the_pid(self):
        waits, go = os.path.join(self.work, "waits"), os.path.join(self.work, "go")
        wait = python_command(WAIT, waits, go) + "; "
        batch = self.batch_args([self.change("a"), self.change("d")])
        batch[3] = wait + batch[3]
        single = ["--path", self.one, "--find", "a = on", "--replace", "guard = off", "--run",
                  wait + python_command(CHECK, self.one), "--expect-ran", "# tests 1"]
        narrow = self.fixture("narrow.json", json.dumps([self.change("b")]))
        for live in (batch, single):
            proc = subprocess.Popen(self.tool() + live, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                end = time.time() + 60
                while not os.path.exists(waits) and time.time() < end:
                    time.sleep(.02)
                during = self.contents()
                self.assertNotEqual(during, self.before)
                for argv in (["--path", self.one, "--restore"], ["--batch", narrow, "--restore"],
                             ["--path", self.one, "--find", "b = on", "--replace", "b = off"],
                             ["--batch", narrow, "--run", "x {junit}", "--expect-ran", "x", "--control", "c"]):
                    with self.subTest(live=live[0], second=argv):
                        code, lines = self.safe_edit(*argv)
                        self.assertEqual((code, lines), (2, [
                            "safe-edit: REFUSED — a red run that is still going (pid %d) uses %s. Wait until it ends."
                            % (proc.pid, self.one)]))
                        self.assertEqual(self.contents(), during)
            finally:
                open(go, "w").close()
                code = proc.wait(120)
            self.assertEqual(code, 0)
            self.assert_restored()
            os.remove(go)
            os.remove(waits)

    def test_a_command_that_changes_a_file_gives_no_verdict_and_every_file_is_restored(self):
        edit = "import sys; open(sys.argv[1], 'ab').write(b'mine')"
        revert = "import sys; open(sys.argv[1], 'wb').write(b'a = on\\nb = on\\nc = on\\n')"
        delete = "import os, sys; os.remove(sys.argv[1])"
        clean = ("import os, sys; b = sys.argv[1] + '.safe-edit-backup'\n"
                 "if os.path.exists(b): os.remove(b)")  # a later run finds none
        damage = "import sys; open(sys.argv[1] + '.safe-edit-backup', 'w').close()"
        runner = "; " + command(sys.executable, "-I", self.runner, self.one, self.two) + " {junit}"
        for code_run, expected, kept in ((edit, 1, ["one.txt.safe-edit-edited"]), (revert, 1, []), (delete, 1, []),
                                         (clean, 0, []), (damage, 0, [])):
            with self.subTest(code_run):
                code, lines = self.batch([self.change("a"), self.change("d")],
                                         run=python_command(code_run, self.one) + runner)
                self.assertEqual(code, expected, lines)
                self.assertEqual([line for line in lines if "RED as" in line] != [], expected == 0, lines)
                self.assertEqual((self.contents(), self.left()), (self.before, kept))
                for name in kept:
                    self.assertEqual(self.text(os.path.join(self.work, name)), "a = off\nb = on\nc = on\nmine")
                    os.remove(os.path.join(self.work, name))

    def test_a_file_changed_since_a_killed_run_is_refused_and_the_others_are_restored(self):
        self.killed_batch()
        with open(self.one, "wb") as handle:
            handle.write(b"someone edited this\n")
        code, lines = self.batch([self.change("a"), self.change("d")])
        self.assertEqual(code, 2, lines)
        self.assertIn("%s changed after that run" % self.one, lines[-1])
        self.assertEqual(self.contents(), (b"someone edited this\n", self.before[1]))
        self.assertEqual(self.left(), ["one.txt.safe-edit-backup", "two.txt.safe-edit-backup"])
        self.write(self.one, self.before[0])
        code, lines = self.safe_edit("--path", self.one, "--restore")
        self.assertEqual(code, 0, lines)
        self.assert_restored()

    def test_a_file_deleted_since_a_killed_run_is_refused_until_its_backup_goes_too(self):
        self.killed_batch()
        os.remove(self.one)
        code, lines = self.safe_edit("--path", self.two, "--restore")
        self.assertEqual(code, 2, lines)
        self.assertIn("%s changed after that run" % self.one, lines[-1])
        self.assertEqual(self.read(self.two), self.before[1])
        os.remove(self.one + ".safe-edit-backup")
        code, lines = self.safe_edit("--path", self.two, "--restore")
        self.assertEqual((code, self.left()), (0, []), lines)

    def test_a_file_that_cannot_be_restored_fails_the_batch_and_the_others_are_restored(self):
        tamper = ("import json, sys; p = sys.argv[1] + '.safe-edit-backup'; s = json.load(open(p)); "
                  "s['originalSha256'] = '0'; json.dump(s, open(p, 'w'))")
        code, lines = self.batch([self.change("a"), self.change("d")],
                                 run=python_command(tamper, self.one) + " {junit}")
        self.assertEqual(code, 1, lines)
        self.assertIn("restored %s but its hash does not match" % self.one, lines[-1])
        self.assertEqual(self.read(self.two), self.before[1])
        self.assertEqual(self.left(), ["one.txt.safe-edit-backup", "two.txt.safe-edit-backup"])

    def test_a_batch_file_of_the_wrong_shape_is_refused(self):
        good = self.change("a")
        for bad, reason in (
                ("{not json", "is not valid JSON"), ({"breaks": [good]}, "a non-empty list"), ([], "a non-empty list"),
                (["x"], "break 1 "), ([{key: good[key] for key in good if key != "tests"}], "break 1 "),
                ([dict(good, extra=1)], "break 1 "), ([dict(good, find=1)], "break 1 "),
                ([dict(good, find="")], "break 1 "), ([dict(good, count=True)], "break 1 "),
                ([dict(good, count=0)], "break 1 "), ([dict(good, tests="guards a")], "break 1 "),
                ([dict(good, tests=[])], "break 1 "), ([dict(good, tests=[1])], "break 1 "),
                ([good, self.change("c", id="break-a")], "break 2 ")):
            with self.subTest(bad=bad):
                code, lines = self.batch(bad)
                self.assertEqual(code, 2, lines)
                self.assertTrue(lines[-1].startswith("safe-edit: REFUSED — "), lines)
                self.assertIn(reason, lines[-1])
                self.assert_restored()

    def test_batch_usage_errors_are_refused(self):
        spec = self.fixture("batch.json", json.dumps([self.change("a")]))
        full = ["--run", "x {junit}", "--expect-ran", "x", "--control", "control"]
        for argv, reason in ((full[:4], "--control"), (full[2:], "--run"), (full[:2] + full[4:], "--expect-ran"),
                             (["--run", "x"] + full[2:], "{junit}"),
                             (full[:2] + ["--expect-ran", "["] + full[4:], "not a usable regex"),
                             (full + ["--restore"], "--restore takes only --batch")):
            with self.subTest(argv=argv):
                code, lines = self.safe_edit("--batch", spec, *argv)
                self.assertEqual(code, 2, lines)
                self.assertIn(reason, lines[-1])
                self.assertNotIn("--path", lines[-1])
                self.assert_restored()


if __name__ == "__main__":
    unittest.main(verbosity=2)
