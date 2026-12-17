"""Red run in place: break code on purpose, run the test command, always put every file back.

  python safe_edit.py --path FILE --find TEXT --replace TEXT [--count N]
                      [--run COMMAND --expect-ran REGEX] [--working-directory DIR]
  python safe_edit.py --path FILE --restore
  python safe_edit.py --batch BREAKS.json --run "COMMAND {junit}" --expect-ran REGEX --control TEST
                      [--working-directory DIR]
  python safe_edit.py --batch BREAKS.json --restore

A red run never swaps working files by hand: a tool timeout kills the shell before `finally` runs, and
`git checkout` as the restore discards every other uncommitted edit in the file. This makes the in-place
red run safe:

- the edit is a literal replace that must match exactly --count times (proof the mutation applied);
- the original bytes, the hash of the mutated file and the shell that runs the command go into
  `<file>.safe-edit-backup` first;
- the command runs, then the file is restored from that backup and its hash is checked;
- a backup left by a killed run is restored by the next call (or by --restore) when the file is still
  exactly as that run left it; if it changed since, the script refuses and says so.

Line endings and a UTF-8 BOM are kept: in a CRLF file, a newline in --find/--replace becomes CRLF.
A value that starts with `-` goes with `=`: `--find=-X` (`--find -X` reads -X as an option).
A symlink or a file with other hard links is refused: replacing it would cut the link.

--run requires --expect-ran (a regex, case-insensitive, matched against each output line), --expect-ran
requires --run, an empty --run is refused. The command runs through the platform shell: `pwsh -NoProfile
-Command` on Windows when pwsh is on PATH, else `sh -c`.

Exit codes with --run: 0 = red as expected (the command failed and --expect-ran matched), 1 = the script
itself failed, 2 = refused (usage, no or too many matches, a stale backup that cannot be restored safely),
3 = the output does not match --expect-ran (no test may have run), 4 = not red (the command passed: the
mutation was not caught). Without --run the edit is applied and kept (exit 0) or refused (exit 2); there is
no backup, so --restore cannot undo it: revert with the inverse --find/--replace.

--batch applies every break of a JSON file at once, runs the command ONCE, restores every file and judges each
break by the tests it names:

  [{"id": "no-owner-check", "path": "src/Gate.php", "find": "if ($owner)", "replace": "if (true)", "count": 1,
    "tests": ["Tests.Feature.GateTest::it refuses a stranger"]}, ...]

- `path` is relative to the current folder; `count` may be left out (1). Every find is matched against the
  original text. One break that does not apply, or two that overlap, and nothing runs.
- The tool puts the path of a fresh JUnit XML file in place of {junit}, quoted for the shell (add no quotes):
  `pest --log-junit {junit}`, `pytest --junitxml={junit}`.
- A test is its `name` in that XML, or `classname::name` when the name occurs twice (Pest, PHPUnit and pytest all
  write both; PHPUnit's name may differ from the method's). Run the command once without breaks first: it shows the
  names, and that the tests pass.
- --control names a test no break touches. It must pass, else no break is reported at all: a syntax error that
  fails everything proves nothing.
- A break is red when all its tests failed, not caught when one passed, and not decided when one is missing, skipped,
  stopped with an error, failed on code that does not load, or is also named by another break. Run only the not
  decided ones again, apart from each other.
- One run cannot tell which break failed a test: name in `tests` every test you expect the break to fail, read the
  failure text of each red line, and rerun alone a not caught break that another one may have hidden.

Exit codes with --batch: 0 = every break red, 1 and 2 as above, 3 = no evidence (--expect-ran, the report, the
control test), 4 = at least one not caught, 5 = none of those, but some not decided.
"""
import argparse
import base64
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ElementTree

BACKUP_SUFFIX = ".safe-edit-backup"
TEMP_SUFFIX = ".safe-edit-tmp"
BOM = b"\xef\xbb\xbf"
BREAK_KEYS = {"id": str, "path": str, "find": str, "replace": str, "count": int, "tests": list}
LOAD_ERROR = re.compile(r"\b(?:SyntaxError|IndentationError|TabError|ImportError|ModuleNotFoundError|ParseError)\b"
                        r"|syntax error, unexpected")


class Refused(Exception):
    pass


class NoEvidence(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused("usage: %s" % message)


def say(text):
    sys.stdout.buffer.write((text + "\n").encode("utf-8", "replace"))
    sys.stdout.buffer.flush()


def sha256(data):
    return hashlib.sha256(data).hexdigest().upper()


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def write_bytes(path, data):
    """Replace `path` whole or not at all: a kill leaves the old content, never a truncated file."""
    temp = path + TEMP_SUFFIX
    try:
        with open(temp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if os.path.exists(path):
            shutil.copymode(path, temp)
        os.replace(temp, path)
    except Exception:
        if os.path.exists(temp):
            os.remove(temp)
        raise


def platform_shell(which=shutil.which, windows=None):
    """The argv prefix the command runs behind: pwsh on Windows when it is on PATH, else sh."""
    windows = os.name == "nt" if windows is None else windows
    if windows:
        pwsh = which("pwsh")
        if pwsh:
            return [pwsh, "-NoProfile", "-Command"]
    return ["sh", "-c"]


def restore_from_backup(file, backup):
    state = json.loads(read_bytes(backup).decode("utf-8"))
    write_bytes(file, base64.b64decode(state["original"]))
    if sha256(read_bytes(file)) != state["originalSha256"]:
        raise RuntimeError("restored %s but its hash does not match the backup; the backup is kept at %s"
                           % (file, backup))
    os.remove(backup)


def _parse(argv):
    parser = _Parser(prog="safe_edit.py", add_help=False)
    parser.add_argument("--path", required=True)
    parser.add_argument("--find")
    parser.add_argument("--replace")
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--run")
    parser.add_argument("--expect-ran", dest="expect_ran")
    parser.add_argument("--working-directory", dest="working_directory")
    parser.add_argument("--restore", action="store_true")
    args = parser.parse_args(argv)
    if args.restore:
        if any(value is not None for value in (args.find, args.replace, args.run, args.expect_ran,
                                              args.working_directory)) or args.count != 1:
            raise Refused("usage: --restore takes only --path")
    else:
        if args.find is None or args.replace is None:
            raise Refused("usage: --find and --replace are required (--replace may be empty)")
        if not 1 <= args.count <= 10000:
            raise Refused("usage: --count must be between 1 and 10000")
    return args


def _settle_stale_backup(file, backup):
    """A backup left by a killed run: restore it only while the file is exactly as that run left it."""
    state = json.loads(read_bytes(backup).decode("utf-8"))
    current = sha256(read_bytes(file))
    if current == state["originalSha256"]:
        os.remove(backup)
        say("safe-edit: removed a stale backup; %s already holds its original content." % file)
    elif current == state["mutatedSha256"]:
        restore_from_backup(file, backup)
        say("safe-edit: restored %s from a backup left by an earlier, interrupted run." % file)
    else:
        raise Refused("%s exists, but %s changed after that run. Compare the two, put the "
                      "right content back by hand, then delete the backup." % (backup, file))


def _match_line_endings(text, find, replace):
    crlf = len(re.findall("\r\n", text))
    lf = len(re.findall("(?<!\r)\n", text))
    if crlf > 0 and lf == 0:
        find = find.replace("\r\n", "\n").replace("\n", "\r\n")
        replace = replace.replace("\r\n", "\n").replace("\n", "\r\n")
    elif lf > 0 and crlf == 0:
        find = find.replace("\r\n", "\n")
        replace = replace.replace("\r\n", "\n")
    return find, replace


def _run_command(args, shell, captured):
    cwd = args.working_directory or None
    proc = subprocess.Popen(shell + [args.run], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT)
    for raw in proc.stdout:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        captured.append(line)
        say(line)
    proc.stdout.close()
    return proc.wait()


def _ready(path):
    """The absolute path of a file that may be replaced, with whatever a killed run left behind put right."""
    if not os.path.isfile(path):
        raise Refused("no such file: %s" % path)
    file = os.path.abspath(path)
    if os.path.islink(file) or os.stat(file).st_nlink > 1:
        raise Refused("%s is a symlink or has other hard links; replacing it would cut the link. Edit it with the "
                      "Edit tool, or name the real file." % file)
    backup = file + BACKUP_SUFFIX
    for temp in (file + TEMP_SUFFIX, backup + TEMP_SUFFIX):
        if os.path.lexists(temp):   # a write that was killed: its target is still whole
            os.remove(temp)
            say("safe-edit: removed %s, left by a killed write." % temp)
    if os.path.exists(backup):
        _settle_stale_backup(file, backup)
    return file


def _check_run(args):
    if args.expect_ran is not None and not args.run:
        raise Refused("--expect-ran needs --run.")
    if args.run and not args.expect_ran:
        raise Refused("--run needs --expect-ran '<regex>' matching a line only a test run prints (e.g. '# tests "
                      "[1-9]'); without it a command that ran no test counts as red.")
    if args.expect_ran is not None:
        try:
            re.compile(args.expect_ran, re.IGNORECASE)
        except (re.error, OverflowError, RecursionError) as exc:
            raise Refused("--expect-ran is not a usable regex: %s" % exc)


def _decode(file):
    original = read_bytes(file)
    bom = BOM if original.startswith(BOM) else b""
    try:
        return original, bom, original[len(bom):].decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("%s is not valid UTF-8; edit it with the Edit tool instead." % file)


def _backup_state(file, original, mutated, shell):
    return {
        "file": file,
        "original": base64.b64encode(original).decode("ascii"),
        "originalSha256": sha256(original),
        "mutatedSha256": sha256(mutated),
        "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "pid": os.getpid(),
        "shell": shell,
    }


def _parse_batch(argv):
    parser = _Parser(prog="safe_edit.py", add_help=False, allow_abbrev=False)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--run")
    parser.add_argument("--expect-ran", dest="expect_ran")
    parser.add_argument("--control")
    parser.add_argument("--working-directory", dest="working_directory")
    parser.add_argument("--restore", action="store_true")
    args = parser.parse_args(argv)
    if args.restore:
        if any(value is not None for value in (args.run, args.expect_ran, args.control, args.working_directory)):
            raise Refused("usage: --restore takes only --batch")
        return args
    if not (args.run and args.expect_ran and args.control):
        raise Refused("usage: --batch needs --run, --expect-ran and --control (a test that passes with every break "
                      "in place)")
    if "{junit}" not in args.run:
        raise Refused("usage: --run must hold {junit}, the place of the JUnit XML path (e.g. 'pytest "
                      "--junitxml={junit}')")
    _check_run(args)
    return args


def _read_breaks(path):
    if not os.path.isfile(path):
        raise Refused("no such file: %s" % path)
    try:
        breaks = json.loads(read_bytes(path).decode("utf-8-sig"))
    except ValueError as exc:
        raise Refused("%s is not valid JSON: %s" % (path, exc))
    if not isinstance(breaks, list) or not breaks:
        raise Refused("%s must hold a non-empty list of breaks." % path)
    seen = set()
    for number, item in enumerate(breaks, 1):
        if isinstance(item, dict):
            item.setdefault("count", 1)
        if (not isinstance(item, dict) or set(item) != set(BREAK_KEYS)
                or any(type(item[key]) is not kind for key, kind in BREAK_KEYS.items())
                or not all(item[key] for key in ("id", "path", "find", "tests")) or not 1 <= item["count"] <= 10000
                or not all(isinstance(test, str) and test for test in item["tests"]) or item["id"] in seen):
            raise Refused("break %d of %s needs a unique id, path, find, replace (may be empty), count (1 to 10000, may "
                          "be left out) and tests (a non-empty list of names), and nothing else." % (number, path))
        seen.add(item["id"])
    return breaks


def _each(files, action):
    """Run `action` on every file even when one fails, then report all the failures together."""
    problems, refused = [], True
    for file in files:
        try:
            action(file)
        except Exception as exc:
            problems.append(str(exc))
            refused = refused and isinstance(exc, Refused)
    if problems:
        raise (Refused if refused else RuntimeError)(" | ".join(problems))


def _settle_batch(paths):
    """Put right what a killed run left, in the files of these breaks and in every file of that run's batch."""
    files = list(dict.fromkeys(os.path.abspath(path) for path in paths))

    def settle(file):
        if os.path.exists(file + BACKUP_SUFFIX):
            siblings = json.loads(read_bytes(file + BACKUP_SUFFIX).decode("utf-8")).get("batch", [])
            files.extend(sibling for sibling in siblings if sibling not in files)  # the loop below reaches these too
        _ready(file)

    _each(files, settle)


def _apply_breaks(breaks):
    """[(file, original bytes, mutated bytes)], or Refused naming every break that does not apply."""
    targets, problems = {}, []
    for item in breaks:
        info = os.stat(item["path"])  # one file under two spellings is one target
        key = (info.st_dev, info.st_ino)
        if key not in targets:
            file = os.path.abspath(item["path"])
            targets[key] = (file,) + _decode(file) + ([],)
        file, _original, _bom, text, spans = targets[key]
        if item["find"] == item["replace"]:
            problems.append("%s: find and replace are the same; that is no mutation." % item["id"])
            continue
        find, replace = _match_line_endings(text, item["find"], item["replace"])
        starts = [match.start() for match in re.finditer(re.escape(find), text)]
        if len(starts) != item["count"]:
            problems.append("%s: expected %d match(es) of find in %s, found %d"
                            % (item["id"], item["count"], file, len(starts)))
        spans.extend((start, start + len(find), replace, item["id"]) for start in starts)
    changes = []
    for file, original, bom, text, spans in targets.values():
        pieces, end, before = [], 0, None
        for start, stop, replace, name in sorted(spans):
            if start < end:
                problems.append("%s overlaps %s in %s; put them in separate batches." % (name, before, file))
            pieces += [text[end:start], replace]
            end, before = stop, name
        changes.append((file, original, bom + "".join(pieces + [text[end:]]).encode("utf-8")))
    if problems:
        raise Refused("nothing changed, nothing ran: " + " | ".join(problems))
    return changes


def _read_report(path):
    """[(classname::name, name, state, failure text)] of the JUnit XML at `path`."""
    if not os.path.exists(path):
        raise NoEvidence("the command wrote no JUnit XML to {junit}; maybe it stopped before the tests ended.")
    try:
        root = ElementTree.parse(path).getroot()
    except ElementTree.ParseError as exc:
        raise NoEvidence("the JUnit XML cannot be read: %s" % exc)
    cases = []
    for case in root.iter("testcase"):
        name, state, detail = case.get("name", ""), "passed", ""
        for tag in ("error", "failure", "skipped"):
            found = case.find(tag)
            if found is not None:
                body = found.text or ""
                detail = " ".join((found.get("message") or body).split())[:200]
                state = tag
                if tag == "failure" and LOAD_ERROR.search(detail + "\n" + body):
                    state = "load"
                break
        cases.append(("%s::%s" % (case.get("classname", ""), name), name, state, detail))
    return cases


def _find_case(cases, test):
    """(the one case `test` names, None) or (None, why there is none)."""
    found = [case for case in cases if test in case[:2]]
    if len(found) == 1:
        return found[0], None
    if not found:
        return None, "no test named '%s' in the report" % test
    return None, "'%s' names %d tests in the report; write classname::name" % (test, len(found))


def _judge(item, cases, owners):
    """(verdict, reasons) of one break; `owners` maps a test to the ids of the breaks that name it."""
    red, passed, unknown = [], [], []
    for test in item["tests"]:
        case, why = _find_case(cases, test)
        if case is None:
            unknown.append(why)
            continue
        full, _name, state, detail = case
        others = [name for name in owners[full] if name != item["id"]]
        if others:
            unknown.append("%s is also expected to fail for %s" % (full, ", ".join(others)))
        elif state == "passed":
            passed.append("%s passed" % full)
        elif state == "failure":
            red.append("%s: %s" % (full, detail))
        else:
            unknown.append(full + {"skipped": " was skipped",
                                   "error": " stopped with an error, not on an assertion: " + detail,
                                   "load": " failed on code that does not load: " + detail}[state])
    if passed:
        return "NOT CAUGHT", passed
    if unknown:
        return "NOT DECIDED", unknown
    return "RED as expected", red


def _report_batch(args, breaks, cases, exit_code):
    control, why = _find_case(cases, args.control)
    if control is None or control[2] != "passed":
        raise NoEvidence("the control test did not pass: %s. With it down, a failing test says nothing about its "
                         "break." % (why or "%s %s" % (control[0], control[3])))
    failed = [case for case in cases if case[2] not in ("passed", "skipped")]
    if failed and exit_code == 0:
        raise NoEvidence("the command exited 0, but the report holds failed tests")
    if exit_code != 0 and not failed:
        raise NoEvidence("the command exited %s, but the report holds no failed test" % exit_code)
    owners = {}
    for item in breaks:
        for test in item["tests"]:
            case = _find_case(cases, test)[0]
            if case:
                owners.setdefault(case[0], {})[item["id"]] = True
    count = {"RED as expected": 0, "NOT CAUGHT": 0, "NOT DECIDED": 0}
    for item in breaks:
        verdict, reasons = _judge(item, cases, owners)
        count[verdict] += 1
        say("safe-edit: %s — %s: %s" % (verdict, item["id"], "; ".join(reasons)))
    for full, _name, _state, detail in failed:
        if full not in owners:
            say("safe-edit: FAILED, NOT ANNOUNCED — %s: %s" % (full, detail))
    say("safe-edit: batch of %d: %d red, %d not caught, %d not decided." % ((len(breaks),) + tuple(count.values())))
    return 4 if count["NOT CAUGHT"] else 5 if count["NOT DECIDED"] else 0


def _main_batch(argv):
    args = _parse_batch(argv)
    breaks = _read_breaks(args.batch)
    _settle_batch([item["path"] for item in breaks])
    if args.restore:
        say("safe-edit: nothing else to restore for this batch.")
        return 0
    changes = _apply_breaks(breaks)

    shell = platform_shell()
    files = [file for file, _original, _mutated in changes]
    folder = tempfile.mkdtemp(prefix="safe-edit-junit-")
    report = os.path.join(folder, "junit.xml")
    quoted = shlex.quote(report) if shell[0] == "sh" else "'%s'" % report.replace("'", "''")
    command, args.run = args.run, args.run.replace("{junit}", quoted)
    captured, saved = [], []
    try:
        try:
            for file, original, mutated in changes:  # every backup exists before the first file changes
                state = dict(_backup_state(file, original, mutated, shell), batch=files)
                write_bytes(file + BACKUP_SUFFIX, json.dumps(state, indent=2).encode("utf-8"))
                saved.append(file)
            for file, _original, mutated in changes:
                write_bytes(file, mutated)
                if read_bytes(file) != mutated:
                    raise RuntimeError("the mutated content did not land in %s" % file)
            say("safe-edit: %d break(s) applied to %d file(s); running: %s" % (len(breaks), len(files), command))
            exit_code = _run_command(args, shell, captured)
        finally:
            _each(saved, lambda file: restore_from_backup(file, file + BACKUP_SUFFIX))
            say("safe-edit: restored %d file(s) (hash checked)." % len(saved))
        if not any(re.search(args.expect_ran, line, re.IGNORECASE) for line in captured):
            raise NoEvidence("the output never matched --expect-ran '%s'; maybe no test ran (exit code %s)."
                             % (args.expect_ran, exit_code))
        return _report_batch(args, breaks, _read_report(report), exit_code)
    except NoEvidence as exc:
        say("safe-edit: NO EVIDENCE — %s" % exc)
        return 3
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _main(argv):
    if any(arg == "--batch" or arg.startswith("--batch=") for arg in argv):
        return _main_batch(argv)
    args = _parse(argv)
    file = _ready(args.path)
    if args.restore:
        say("safe-edit: nothing else to restore for %s." % file)
        return 0

    if args.find == args.replace:
        raise Refused("--find and --replace are the same; that is no mutation.")
    if args.find == "":
        raise Refused("--find is empty.")
    # Without a command the edit would be kept, exit 0: a red run that never ran.
    if args.run is not None and not args.run:
        raise Refused("--run is empty.")
    _check_run(args)

    original, bom, text = _decode(file)
    find, replace = _match_line_endings(text, args.find, args.replace)
    found = text.count(find)
    if found != args.count:
        raise Refused("expected %d match(es) of --find in %s, found %d; nothing changed." % (args.count, file, found))
    mutated = bom + text.replace(find, replace).encode("utf-8")

    if not args.run:
        write_bytes(file, mutated)
        say("safe-edit: replaced %d match(es) in %s (line endings and BOM kept)." % (found, file))
        return 0

    shell = platform_shell()
    backup = file + BACKUP_SUFFIX
    state = _backup_state(file, original, mutated, shell)
    write_bytes(backup, json.dumps(state, indent=2).encode("utf-8"))

    exit_code = None
    captured = []
    try:
        write_bytes(file, mutated)
        if sha256(read_bytes(file)) != state["mutatedSha256"]:
            raise RuntimeError("the mutated content did not land in %s" % file)
        say("safe-edit: mutation applied (%d match(es)) to %s; running: %s" % (found, file, args.run))
        exit_code = _run_command(args, shell, captured)
    finally:
        restore_from_backup(file, backup)
        say("safe-edit: restored %s (hash checked)." % file)

    if not any(re.search(args.expect_ran, line, re.IGNORECASE) for line in captured):
        say("safe-edit: NO EVIDENCE — the output never matched --expect-ran '%s'; maybe no test ran (exit code %s)."
            % (args.expect_ran, exit_code))
        return 3
    if exit_code == 0:
        say("safe-edit: NOT RED — the command passed with the mutation in place; the check did not catch it.")
        return 4
    say("safe-edit: RED as expected — the command exited %s with the mutation in place." % exit_code)
    return 0


def main(argv=None):
    try:
        return _main(sys.argv[1:] if argv is None else argv)
    except Refused as exc:
        say("safe-edit: REFUSED — %s" % exc)
        return 2
    except Exception as exc:  # the script itself failed
        say("safe-edit: FAILED — %s: %s" % (type(exc).__name__, exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
