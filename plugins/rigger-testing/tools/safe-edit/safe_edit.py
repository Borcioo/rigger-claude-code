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
- the original bytes, the hash of every content the run will write and the shell that runs the command go into
  `<file>.safe-edit-backup` first;
- the command runs, then the file is restored and its hash is checked. A file that someone edited during the run is
  restored too; the edit is kept beside it as `<file>.safe-edit-edited`, exit 1;
- a backup left by a killed run is restored by the next call (or by --restore), with every other file of its batch,
  when the file still holds what that run wrote; if it changed since, the script refuses and says so;
- a file that a live run is using is refused: that run holds a lock on `<file>.safe-edit-lock`, which the system drops
  when the process ends, however it ends. A lock file that is a link, or holds anything but a pid, is refused;
  a link found at a temp name is removed before the file is created there. On Windows a dangling link planted at a
  temp name in the moment between that removal and the create is written through.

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

--batch takes many breaks from a JSON file, spreads them over a few runs of the command (one run per break up to 4
breaks, 4 runs for 5, 5 for 10, 9 for 100), restores every file and judges each break by the tests it names:

  [{"id": "no-owner-check", "path": "src/Gate.php", "find": "if ($owner)", "replace": "if (true)", "count": 1,
    "tests": ["Tests.Feature.GateTest::it refuses a stranger"]}, ...]

- `path` is relative to the current folder; `count` may be left out (1). Every find is matched against the
  original text. One break that does not apply, or two that overlap, and nothing runs.
- The tool puts the path of a fresh JUnit XML file, one per run, in place of {junit}, quoted for the shell (add no
  quotes): `pest --log-junit {junit}`, `pytest --junitxml={junit}`.
- A test is its `name` in that XML, or `classname::name` when the name occurs twice (Pest, PHPUnit and pytest all
  write both; PHPUnit's name may differ from the method's). Run the command once without breaks first: it shows the
  names.
- --control names a test no break touches. It must pass in every run, else no break is reported at all: a syntax
  error that fails everything proves nothing. One run without evidence stops the batch.
- From 5 breaks on, each break is in about half of the runs, no two breaks in the same ones. A break is red when each
  of its tests failed on an assertion in every run with the break and passed in every run without it. When one of
  them passed in every run with the break, other breaks may have hidden it: the break gets one more run, alone, and is
  not caught only when a test passed there too (red when that run is red, else not decided). Anything else is not
  decided, and the line says why: run those breaks again, each alone.
- A red break of a batch is red-run evidence for a check off the risk floor. Break a security, money or
  data-integrity check one per run: in single mode, or in a batch of one break. Red from 5 breaks on is a pooled
  result: other breaks that together fail a test in exactly the runs of one break make it red although nothing
  catches it, and so does a break that is caught only together with another (redundant layers). Rerun alone a red
  break your decision rests on.

Exit codes with --batch: 0 = every break red, 1 and 2 as above, 3 = no evidence (--expect-ran, the report, the
control test), 4 = at least one not caught (proved by a run that held it alone), 5 = none of those, but some not
decided.
"""
import argparse
import base64
import contextlib
import errno
import hashlib
import itertools
import json
import math
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ElementTree

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

BACKUP_SUFFIX = ".safe-edit-backup"
LOCK_SUFFIX = ".safe-edit-lock"
EDITED_SUFFIX = ".safe-edit-edited"
NO_LOCK = ("%s is no lock file of this script: it is a link, no regular file, or holds something else than a pid. "
           "It was left alone; look at it and remove it.")
TEMP_SUFFIX = ".safe-edit-tmp"
BOM = b"\xef\xbb\xbf"
BREAK_KEYS = {"id": str, "path": str, "find": str, "replace": str, "count": int, "tests": list}
# Each is matched at the start of a line: a test may quote the same words in its source or its message.
OWN_ASSERTION = re.compile(r"(?:(?:[\w.]*\.)?AssertionError|Failed)\s*(?::|$)")
LOAD_ERROR = re.compile(r"(?:[\w.\\]*[.\\])?(?:SyntaxError|IndentationError|TabError|ImportError|ModuleNotFoundError"
                        r"|ParseError)\s*(?::|$)|(?:PHP )?(?:Parse error:\s*)?syntax error, unexpected")
EXCEPTION = re.compile(r"([\w.\\]+)\s*(?::\s|$)")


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
    if os.path.lexists(temp):
        os.remove(temp)
    try:
        with open(temp, "xb") as handle:  # x: never into a file that is there
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if os.path.exists(path):
            shutil.copymode(path, temp)
            # Python knows a source by its size and the second it changed: two contents in one second would let a run
            # load the bytecode of the run before it.
            newer = int(os.stat(path).st_mtime) + 1
            if os.stat(temp).st_mtime < newer:
                os.utime(temp, (newer, newer))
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


class Claims:
    """The files this call may change, one OS lock each. The system drops a lock when its process dies, so a lock that
    is taken means a live run, and a leftover lock file means nothing."""

    def __init__(self):
        self.held = []

    def __enter__(self):
        return self

    def take(self, file):
        """Lock `file`; False when this call holds it already, under another spelling of its path."""
        path = file + LOCK_SUFFIX
        for _attempt in range(100):
            if any(_is_open_at(os.fstat(fd), path) for fd, _path in self.held):
                return False
            try:
                fd = _open_lock(path)
            except (FileNotFoundError, FileExistsError):  # its owner removed it, or another call made it, just now
                continue
            except OSError as exc:
                raise Refused("cannot open the lock %s: %s" % (path, exc))
            try:
                if self._lock(fd, file, path):
                    self.held.append((fd, path))
                    return True
            finally:
                if (fd, path) not in self.held:
                    os.close(fd)
        raise Refused("cannot lock %s: the file there keeps changing" % path)

    @staticmethod
    def _lock(fd, file, path):
        """Lock the open file and write the pid into it; False when it is no longer the one at `path`."""
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
            raise Refused(NO_LOCK % path)
        try:
            if fcntl:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:  # a byte far behind the pid: a locked byte cannot be read
                os.lseek(fd, 1 << 20, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                raise Refused("cannot lock %s: %s" % (path, exc))
            os.lseek(fd, 0, os.SEEK_SET)
            pid = os.read(fd, 21)
            raise Refused("a red run that is still going (pid %s) uses %s. Wait until it ends."
                          % (pid.decode("ascii") if pid.isdigit() else "not written yet", file))
        if not _is_open_at(os.fstat(fd), path):
            return False
        os.lseek(fd, 0, os.SEEK_SET)
        content = os.read(fd, 21)
        if content and not (content.isdigit() and len(content) <= 20):  # a lock of this script holds a pid or nothing
            raise Refused(NO_LOCK % path)
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, str(os.getpid()).encode("ascii"))
        return True

    def __exit__(self, *_exc):
        while self.held:
            fd, path = self.held.pop()
            info = os.fstat(fd)
            with contextlib.suppress(OSError):  # POSIX: remove while the lock holds, later it may be another run's
                if fcntl and _is_open_at(info, path):
                    os.remove(path)
            os.close(fd)
            with contextlib.suppress(OSError):  # Windows: only a closed file goes; one that another call opened stays
                if not fcntl and _is_open_at(info, path):
                    os.remove(path)


def _open_lock(path):
    """Open the lock file, or make it: never through a link, and never waiting for the other end of a pipe."""
    flags = os.O_RDWR
    for name in ("O_NOFOLLOW", "O_NONBLOCK", "O_BINARY"):
        flags |= getattr(os, name, 0)
    try:
        there = os.lstat(path)
    except FileNotFoundError:
        return os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o600)
    if not stat.S_ISREG(there.st_mode):
        raise Refused(NO_LOCK % path)
    return os.open(path, flags)


def _is_open_at(info, path):
    """Whether the open file with this fstat is the one at `path` itself, not behind a link there."""
    try:
        return os.path.samestat(info, os.lstat(path))
    except OSError:
        return False


def _save(file, original, contents, shell, batch):
    """Write the backup of `file` before the first of `contents` goes in, with the hash of each of them."""
    backup = file + BACKUP_SUFFIX
    if os.path.exists(backup):  # _claim left none, so a run that takes no lock wrote it
        raise Refused("%s appeared meanwhile; another run uses that file." % backup)
    write_bytes(backup, json.dumps({
        "file": file,
        "original": base64.b64encode(original).decode("ascii"),
        "originalSha256": sha256(original),
        "states": sorted({sha256(content) for content in contents}),
        "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "pid": os.getpid(),
        "shell": shell,
        "batch": batch,
    }, indent=2).encode("utf-8"))


def _read_backup(backup):
    try:
        state = json.loads(read_bytes(backup).decode("utf-8"))
        if "states" not in state:  # written by an older version
            state["states"] = [state["mutatedSha256"]]
        state.setdefault("batch", [])
        base64.b64decode(state["original"])
        if not (isinstance(state["originalSha256"], str) and isinstance(state["states"], list)
                and isinstance(state["batch"], list) and all(isinstance(item, str) for item in state["batch"])):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Refused("%s is no backup this script can read. Put the right content back by hand, then delete it."
                      % backup)
    return state


def _put_back(file, state, backup):
    original = base64.b64decode(state["original"])
    if not os.path.exists(file) or read_bytes(file) != original:
        write_bytes(file, original)
    if sha256(read_bytes(file)) != state["originalSha256"]:
        raise RuntimeError("restored %s but its hash does not match the backup; the backup is kept at %s"
                           % (file, backup))


def _each(items, action, problems=()):
    """Run `action` on every item even when one fails, then report all the failures together."""
    problems, refused = list(problems), True
    for item in items:
        try:
            action(item)
        except Exception as exc:
            problems.append(str(exc))
            refused = refused and isinstance(exc, Refused)
    if problems:
        raise (Refused if refused else RuntimeError)(" | ".join(problems))


def _keep_edit(file, content):
    kept, number = file + EDITED_SUFFIX, 1
    while os.path.lexists(kept):
        number += 1
        kept = "%s%s-%d" % (file, EDITED_SUFFIX, number)
    write_bytes(kept, content)
    say("safe-edit: %s was edited during the run; that content is kept at %s." % (file, kept))


def _restore_run(saved, message):
    """Put back every (file, original, contents) this run saved. The backups go only when all the files are back."""
    edited = []

    def restore(entry):
        file, original, contents = entry
        current = read_bytes(file) if os.path.isfile(file) else original
        if current != original and current not in contents:
            _keep_edit(file, current)
            edited.append(file)
        try:
            state = _read_backup(file + BACKUP_SUFFIX)
        except (OSError, Refused):  # the command deleted or damaged it
            state = {"original": base64.b64encode(original), "originalSha256": sha256(original)}
        _put_back(file, state, file + BACKUP_SUFFIX)

    _each(saved, restore)
    for file, _original, _contents in saved:
        if os.path.exists(file + BACKUP_SUFFIX):
            os.remove(file + BACKUP_SUFFIX)
    say(message)
    if edited:
        raise RuntimeError("edited during the run, so its result proves nothing: %s" % ", ".join(edited))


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


def _claim(paths, claims):
    """Lock these files and every file of a batch that a killed run left them in, and put right what it left.

    Returns the absolute paths looked at. Nothing is written before every lock is held; the backups of a killed run go
    only when all its files are back."""
    files = list(dict.fromkeys(os.path.abspath(path) for path in paths))
    asked, checked, stale, problems = len(files), [], [], []
    for number, file in enumerate(files):  # grows while it runs: a backup names the other files of its batch
        backup = file + BACKUP_SUFFIX
        if not os.path.isfile(file) and not os.path.exists(backup):
            if number < asked:
                problems.append("no such file: %s" % file)
            continue
        if os.path.isfile(file) and (os.path.islink(file) or os.stat(file).st_nlink > 1):
            problems.append("%s is a symlink or has other hard links; replacing it would cut the link. Edit it with "
                            "the Edit tool, or name the real file." % file)
            continue
        if not claims.take(file):
            continue
        checked.append(file)
        if os.path.exists(backup):
            try:
                state = _read_backup(backup)
            except Refused as exc:
                problems.append(str(exc))
                continue
            stale.append((file, backup, state))
            files.extend(sibling for sibling in state["batch"] if sibling not in files)

    for file in checked:
        for temp in (file + TEMP_SUFFIX, file + BACKUP_SUFFIX + TEMP_SUFFIX):
            if os.path.lexists(temp):   # a write that was killed: its target is still whole
                os.remove(temp)
                say("safe-edit: removed %s, left by a killed write." % temp)

    unchanged = []

    def settle(entry):
        file, backup, state = entry
        current = sha256(read_bytes(file)) if os.path.isfile(file) else None
        if current == state["originalSha256"]:
            unchanged.append(file)
        elif current in state["states"]:
            _put_back(file, state, backup)
            say("safe-edit: restored %s from a backup left by an earlier, interrupted run." % file)
        else:
            raise Refused("%s exists, but %s changed after that run. Compare the two, put the "
                          "right content back by hand, then delete the backup." % (backup, file))

    _each(stale, settle, problems)
    for file, backup, _state in stale:
        os.remove(backup)
        if file in unchanged:
            say("safe-edit: removed a stale backup; %s already holds its original content." % file)
    return checked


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


def _run_command(command, cwd, shell):
    """(exit code, output lines) of the command."""
    proc = subprocess.Popen(shell + [command], cwd=cwd or None, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT)
    captured = []
    for raw in proc.stdout:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        captured.append(line)
        say(line)
    proc.stdout.close()
    return proc.wait(), captured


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


def _subsets(breaks):
    """(number of runs, the set of runs that hold each break). All the sets have one size, so none contains another: a
    test that fails for one break cannot fail in exactly the runs of another. When that takes no fewer runs than there
    are breaks, each run holds one break."""
    runs = 2
    while math.comb(runs, runs // 2) < breaks:
        runs += 1
    if runs >= breaks:
        return breaks, [frozenset([number]) for number in range(breaks)]
    sets = list(itertools.combinations(range(runs), runs // 2))
    return runs, [frozenset(sets[number * len(sets) // breaks]) for number in range(breaks)]


def _plan(breaks, runs):
    """[(file, original bytes, [its bytes in each run])], where `runs` holds the set of breaks (by number) of each run,
    or Refused naming every break that does not apply."""
    targets, problems = {}, []
    for number, item in enumerate(breaks):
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
        spans.extend((start, start + len(find), number, replace) for start in starts)
    changes = []
    for file, original, bom, text, spans in targets.values():
        spans.sort()
        for (_start, end, before, _replace), (start, _end, number, _other) in zip(spans, spans[1:]):
            if start < end:
                problems.append("%s overlaps %s in %s; put them in separate batches."
                                % (breaks[number]["id"], breaks[before]["id"], file))
        contents = []
        for holding in runs:
            pieces, end = [], 0
            for start, stop, number, replace in spans:
                if number in holding:
                    pieces += [text[end:start], replace]
                    end = stop
            contents.append(bom + "".join(pieces + [text[end:]]).encode("utf-8"))
        changes.append((file, original, contents))
    if problems:
        raise Refused("nothing changed, nothing ran: " + " | ".join(problems))
    return changes


def _failure_state(element, name):
    """Whether a <failure> is the test's own assertion ("failure"), an exception ("raised") or a load error ("load")."""
    message, body = (element.get("message") or "").strip(), element.text or ""
    if body.startswith(name):  # Pest and PHPUnit glue the name to the text
        body = body[len(name):]
    first = (message or body.strip() or " ").splitlines()[0]
    if OWN_ASSERTION.match(first):
        return "failure"
    if any(LOAD_ERROR.match(line) for line in [first] + body.splitlines()):
        return "load"
    raised = EXCEPTION.match(first)
    if raised and (message or raised.group(1).endswith(("Error", "Exception"))):
        return "raised"
    return "failure"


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
            found = case.findall(tag)
            if found:
                states = [_failure_state(one, name) if tag == "failure" else tag for one in found]
                state = next((one for one in states if one != "failure"), "failure")
                element = found[states.index(state)]
                detail = " ".join((element.get("message") or element.text or "").split())[:200]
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
    hint = "nothing tells them apart" if test in [case[0] for case in found] else "write classname::name"
    return None, "'%s' names %d tests in the report; %s" % (test, len(found), hint)


def _judge_test(test, holding, without, runs, others):
    """("passed", "failure" or "unknown", the reason) of one test of a break that is in the runs `holding` and not in
    the runs `without`."""
    found = {run: _find_case(runs[run], test) for run in sorted(holding | without)}
    own = [found[run][0] for run in sorted(holding)]
    if all(case and case[2] == "passed" for case in own):
        return "passed", "%s passed" % own[0][0]
    missing = [why for case, why in found.values() if case is None]
    if missing:
        return "unknown", missing[0]
    full = own[0][0]
    for _full, _name, state, detail in own:
        if state not in ("passed", "failure"):
            return "unknown", full + {
                "skipped": " was skipped",
                "error": " stopped with an error, not on an assertion: " + detail,
                "raised": " stopped on an exception, not on its own assertion: " + detail,
                "load": " failed on code that does not load: " + detail}[state]
    failed = [case for case in own if case[2] == "failure"]
    without = [found[run][0][2] for run in sorted(without) if found[run][0][2] != "passed"]
    if len(failed) == len(own) and not without:
        return "failure", "%s: %s" % (full, failed[0][3])
    if others:
        return "unknown", "%s is also expected to fail for %s" % (full, ", ".join(others))
    if without:
        return "unknown", full + (" failed or was skipped also without this break: another break does that, or it was "
                                  "so before")
    return "unknown", ("%s failed in only %d of the %d runs with this break: it takes another break too, or the test "
                       "is flaky" % (full, len(failed), len(own)))


def _owners(breaks, runs):
    """{classname::name: {id of each break that names that test: True}}."""
    owners = {}
    for item in breaks:
        for test in item["tests"]:
            for case in itertools.chain.from_iterable(runs):
                if test in case[:2]:
                    owners.setdefault(case[0], {})[item["id"]] = True
    return owners


def _judge(item, holding, without, runs, owners):
    """(verdict, reasons) of one break; `owners` maps a test to the ids of the breaks that name it."""
    reasons = {"passed": [], "unknown": [], "failure": []}
    for test in item["tests"]:
        names = dict.fromkeys(case[0] for cases in runs for case in cases if test in case[:2])
        others = dict.fromkeys(other for full in names for other in owners[full] if other != item["id"])
        outcome, reason = _judge_test(test, holding, without, runs, others)
        reasons[outcome].append(reason)
    if reasons["passed"]:
        return "NOT CAUGHT", reasons["passed"]
    if reasons["unknown"]:
        return "NOT DECIDED", reasons["unknown"]
    return "RED as expected", reasons["failure"]


def _evidence(args, report, captured, exit_code):
    """The cases of one run, or NoEvidence when its failures would say nothing about the breaks."""
    if not any(re.search(args.expect_ran, line, re.IGNORECASE) for line in captured):
        raise NoEvidence("the output never matched --expect-ran '%s'; maybe no test ran (exit code %s)."
                         % (args.expect_ran, exit_code))
    cases = _read_report(report)
    control, why = _find_case(cases, args.control)
    if control is None or control[2] != "passed":
        raise NoEvidence("the control test did not pass: %s. With it down, a failing test says nothing about its "
                         "break." % (why or "%s %s" % (control[0], control[3] or control[2])))
    failed = any(case[2] not in ("passed", "skipped") for case in cases)
    if failed and exit_code == 0:
        raise NoEvidence("the command exited 0, but the report holds failed tests")
    if exit_code != 0 and not failed:
        raise NoEvidence("the command exited %s, but the report holds no failed test" % exit_code)
    return cases


def _to_rerun(breaks, subsets, runs):
    """The breaks the pooled `runs` would call not caught although no run held them alone: other breaks may hide them."""
    owners = _owners(breaks, runs)
    shared = {run for run in range(len(runs)) if sum(run in holding for holding in subsets) > 1}
    return [number for number, (item, holding) in enumerate(zip(breaks, subsets)) if holding <= shared
            and _judge(item, holding, set(range(len(runs))) - holding, runs, owners)[0] == "NOT CAUGHT"]


def _report_batch(breaks, subsets, runs, alone):
    """Print each verdict; `alone` maps a break to the run after the pooled ones that held it alone."""
    owners, pooled = _owners(breaks, runs), set(range(len(runs) - len(alone)))
    count = {"RED as expected": 0, "NOT CAUGHT": 0, "NOT DECIDED": 0}
    for number, (item, holding) in enumerate(zip(breaks, subsets)):
        own = {alone[number]} if number in alone else holding
        verdict, reasons = _judge(item, own, pooled - holding, runs, owners)
        count[verdict] += 1
        say("safe-edit: %s — %s%s: %s" % (verdict, item["id"], " (run alone)" if number in alone else "",
                                         "; ".join(reasons)))
    unannounced = {}
    for full, _name, state, detail in itertools.chain.from_iterable(runs):
        if state not in ("passed", "skipped") and full not in owners:
            unannounced.setdefault(full, detail)
    for full, detail in unannounced.items():
        say("safe-edit: FAILED, NOT ANNOUNCED — %s: %s" % (full, detail))
    say("safe-edit: batch of %d: %d red, %d not caught, %d not decided." % ((len(breaks),) + tuple(count.values())))
    return 4 if count["NOT CAUGHT"] else 5 if count["NOT DECIDED"] else 0


def _main_batch(argv, claims):
    args = _parse_batch(argv)
    breaks = _read_breaks(args.batch)
    checked = _claim([item["path"] for item in breaks], claims)
    if args.restore:
        say("safe-edit: nothing else to restore for %s." % ", ".join(checked))
        return 0
    count, subsets = _subsets(len(breaks))
    holds = [{number for number, holding in enumerate(subsets) if run in holding} for run in range(count)]
    # After the pooled runs come the runs that hold one break alone; their contents are planned now, so that the
    # backups name every content a killed run may leave.
    changes = _plan(breaks, holds + [{number} for number in range(len(breaks))])

    shell = platform_shell()
    files = [file for file, _original, _contents in changes]
    current = {file: original for file, original, _contents in changes}
    folder = tempfile.mkdtemp(prefix="safe-edit-junit-")
    saved, runs, alone = [], [], {}

    def run_once(content):
        for file, _original, contents in changes:
            if contents[content] != current[file]:
                write_bytes(file, contents[content])
                current[file] = contents[content]
        report = os.path.join(folder, "junit-%d.xml" % (len(runs) + 1))
        quoted = shlex.quote(report) if shell[0] == "sh" else "'%s'" % report.replace("'", "''")
        exit_code, captured = _run_command(args.run.replace("{junit}", quoted), args.working_directory, shell)
        for file, _original, contents in changes:
            if read_bytes(file) != contents[content]:
                raise RuntimeError("%s changed during run %d, so the runs prove nothing" % (file, len(runs) + 1))
        runs.append(_evidence(args, report, captured, exit_code))

    try:
        try:
            for change in changes:  # every backup exists before the first file changes
                _save(*change, shell=shell, batch=files)
                saved.append(change)
            say("safe-edit: %d break(s) in %d file(s), %d runs of: %s" % (len(breaks), len(files), count, args.run))
            for run in range(count):
                say("safe-edit: run %d of %d, %d break%s" % (run + 1, count, len(holds[run]),
                                                             "" if len(holds[run]) == 1 else "s"))
                run_once(run)
            for number in _to_rerun(breaks, subsets, runs):
                say("safe-edit: run %d, %s alone: it was not caught together with other breaks, which can hide it"
                    % (len(runs) + 1, breaks[number]["id"]))
                alone[number] = len(runs)
                run_once(count + number)
        finally:
            _restore_run(saved, "safe-edit: restored %d file(s) (hash checked)." % len(saved))
        return _report_batch(breaks, subsets, runs, alone)
    except NoEvidence as exc:
        say("safe-edit: NO EVIDENCE — %s" % exc)
        return 3
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _main(argv):
    with Claims() as claims:
        if any(arg == "--batch" or arg.startswith("--batch=") for arg in argv):
            return _main_batch(argv, claims)
        return _main_single(argv, claims)


def _main_single(argv, claims):
    args = _parse(argv)
    checked = _claim([args.path], claims)
    file = os.path.abspath(args.path)
    if args.restore:
        say("safe-edit: nothing else to restore for %s." % ", ".join(checked))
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
    _save(file, original, [mutated], shell, [])
    try:
        write_bytes(file, mutated)
        if read_bytes(file) != mutated:
            raise RuntimeError("the mutated content did not land in %s" % file)
        say("safe-edit: mutation applied (%d match(es)) to %s; running: %s" % (found, file, args.run))
        exit_code, captured = _run_command(args.run, args.working_directory, shell)
    finally:
        _restore_run([(file, original, [mutated])], "safe-edit: restored %s (hash checked)." % file)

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
