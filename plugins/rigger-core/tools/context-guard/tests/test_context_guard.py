"""Checks for context_guard.py, run end to end as the hook runs: event JSON on stdin.

python -I test_context_guard.py
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "context_guard.py")
failures, passed = [], 0


def check(name, got, want):
    global passed
    if got == want:
        passed += 1
    else:
        failures.append(name)
        print(f"{name}: expected {want!r}, got {got!r}")


def assistant(msg_id, read, created=0, sidechain=False, output=1):
    """An assistant line shaped like Claude Code's: nested cache_creation split, streamed output count."""
    return json.dumps({
        "type": "assistant", "isSidechain": sidechain, "uuid": msg_id + "-u",
        "message": {"id": msg_id, "role": "assistant", "content": [{"type": "text", "text": "ok"}],
                    "usage": {"input_tokens": 3, "cache_read_input_tokens": read,
                              "cache_creation_input_tokens": created,
                              "cache_creation": {"ephemeral_1h_input_tokens": created,
                                                 "ephemeral_5m_input_tokens": 0},
                              "output_tokens": output}}})


def synthetic(api_error=False):
    """What Claude Code writes after an interrupt or an API error: model <synthetic>, usage all zero."""
    entry = {"type": "assistant", "isSidechain": False,
             "message": {"id": "syn", "model": "<synthetic>", "role": "assistant",
                         "content": [{"type": "text", "text": "No response requested."}],
                         "usage": {"input_tokens": 0, "cache_read_input_tokens": 0,
                                   "cache_creation_input_tokens": 0, "output_tokens": 0}}}
    if api_error:
        entry["isApiErrorMessage"] = True
        entry["message"]["model"] = "claude-opus-5-5"
    return json.dumps(entry)


PART_SH = os.path.join(os.path.dirname(os.path.dirname(HERE)), "assemble", "part.sh").replace("\\", "/")
HOOKS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "hooks", "hooks.json")


def lost_part_rows(folder):
    """Marks part.sh leaves: text = never printed, empty = printed."""
    sid = "5d0c7b62-1f7e-4c55-8a55-2f6f3f0f9a01"
    config = os.path.join(folder, "lost")
    state = os.path.join(config, "rigger", "state")
    os.makedirs(state)
    env = base_env(CLAUDE_CONFIG_DIR=config, CLAUDE_PROJECT_DIR="/the/project")

    def mark(part, text, age):
        path = os.path.join(state, "%s.part-%d" % (sid, part))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.utime(path, (time.time() - age,) * 2)

    over = write(folder, "lost-over.jsonl", [assistant("m1", 250_000)])
    under = write(folder, "lost-under.jsonl", [assistant("m1", 1_000)])
    for part, text, age in ((1, "", 90), (2, "waiting\n", 90), (3, "waiting\n", 20), (4, "waiting\n", 90)):
        mark(part, text, age)
    said = full_reminder(under, session_id=sid, env=env) or ""
    check("lost parts: the two that never printed are named, not the one that may still run",
          "part 2, 4 of 6 did not load" in said, True)
    check("lost parts: the command that prints one",
          ("printf '%s' '{\"source\": \"compact\", \"session_id\": \"" + sid + "\", \"cwd\": \"/the/project\"}' | sh '" + PART_SH + "' N") in said, True)
    check("lost parts: said once", full_reminder(under, session_id=sid, env=env), None)
    mark(5, "waiting\n", 90)
    both = full_reminder(over, session_id=sid, env=env) or ""
    check("lost parts: beside the context reminder", ("part 5 of 6" in both, "Context is at 250k" in both), (True, True))
    mark(6, "waiting\n", 90)
    check("lost parts: without a readable transcript",
          "part 6 of 6" in (full_reminder(os.path.join(folder, "none.jsonl"), session_id=sid, env=env) or ""), True)
    with open(HOOKS, encoding="utf-8") as fh:
        found = [h["timeout"] for g in json.load(fh)["hooks"]["SessionStart"] for h in g["hooks"] if "part.sh" in h["command"]]
    sys.path.insert(0, os.path.dirname(SCRIPT))
    import context_guard
    mark(1, "waiting\n", 90)
    event = json.dumps({"hook_event_name": "UserPromptSubmit", "transcript_path": over, "session_id": sid})
    kept = (sys.stdin, context_guard.say, os.environ.get("CLAUDE_CONFIG_DIR"))

    def stopped(texts):
        raise KeyboardInterrupt

    try:
        sys.stdin = io.TextIOWrapper(io.BytesIO(event.encode("utf-8")))
        context_guard.say, os.environ["CLAUDE_CONFIG_DIR"] = stopped, config
        context_guard.main([])
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdin, context_guard.say = kept[:2]
        os.environ.pop("CLAUDE_CONFIG_DIR")
        if kept[2] is not None:
            os.environ["CLAUDE_CONFIG_DIR"] = kept[2]
    check("lost parts: a hook stopped before it printed says it at the next prompt",
          "part 1 of 6" in (full_reminder(under, session_id=sid, env=env) or ""), True)
    check("lost parts: the numbers of hooks.json", found, [context_guard.PART_TIMEOUT] * context_guard.PARTS)


def boundary():
    return json.dumps({"parentUuid": None, "isSidechain": False, "type": "system", "subtype": "compact_boundary",
                       "content": "Conversation compacted",
                       "compactMetadata": {"trigger": "manual", "preTokens": 952000}})


def user(text):
    return json.dumps({"type": "user", "isSidechain": False,
                       "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t",
                                                                "content": text}]}})


def write(folder, name, lines, tail=""):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n" + tail)
    return path


CONFIG = None   # a temp dir standing in for the config root; no subprocess may touch the real one


def base_env(**extra):
    """The environment without CLAUDE_CONFIG_DIR, plus `extra`."""
    env = dict(os.environ)
    env.pop("CLAUDE_CONFIG_DIR", None)
    env.update(extra)
    return env


def run(stdin, *args, env=None, cwd=None):
    proc = subprocess.run([sys.executable, "-I", "-S", SCRIPT, *args], input=stdin.encode("utf-8"),
                          capture_output=True, timeout=30, cwd=cwd,
                          env=base_env(CLAUDE_CONFIG_DIR=CONFIG) if env is None else env)
    return proc.returncode, proc.stdout.decode("utf-8")


def full_reminder(path, *args, session_id=None, env=None, cwd=None):
    event = {"hook_event_name": "UserPromptSubmit", "transcript_path": path}
    if session_id is not None:
        event["session_id"] = session_id
    code, out = run(json.dumps(event), *args, env=env, cwd=cwd)
    if code != 0:
        return f"exit {code}"
    if not out:
        return None
    return json.loads(out)["hookSpecificOutput"]["additionalContext"]


def reminder(path, *args, cwd=None):
    """The reminder's first sentence."""
    text = full_reminder(path, *args, cwd=cwd)
    return text.split(". ")[0] if text and not text.startswith("exit ") else text


STATE_TOOL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "state", "state.py")


def put_old(path, text, days):
    """`text` into `path`, last written `days` ago by the real clock (the hook has no other clock)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    moment = time.time() - days * 86400
    os.utime(path, (moment, moment))


def text_of(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        return None


def names(folder):
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def restore_rows(folder):
    """S1: a session archived while its window stayed open gets its files back on the next prompt, before
    any Write, compaction or tool call; a present state file is never replaced by the archived copy."""
    config = os.path.join(folder, "restore-config")
    state, archive = os.path.join(config, "state"), os.path.join(config, "state", "archive")
    env = base_env(CLAUDE_CONFIG_DIR=config)
    back, kept, lonely = ("aaaaaaaa-0000-4000-8000-00000000000%d" % n for n in (1, 2, 3))
    put_old(os.path.join(archive, back + ".md"), "archived\n", 20)
    put_old(os.path.join(archive, back + ".log.md"), "log\n", 20)
    put_old(os.path.join(state, kept + ".md"), "current\n", 20)
    put_old(os.path.join(archive, kept + ".md"), "archived\n", 20)
    put_old(os.path.join(archive, kept + ".log.md"), "log\n", 20)
    put_old(os.path.join(archive, lonely + ".log.md"), "log\n", 20)
    for sid in (back, kept, lonely):
        # no transcript_path: the restore runs before the reminder's own early returns
        check(f"prompt hook for {sid[-1]} exits 0 and prints nothing",
              run(json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": sid}), env=env), (0, ""))
    check("S1: the archived state file and its sibling are back, with a restore stamp",
          [name for name in names(state) if name.startswith(back)],
          [back + ".log.md", back + ".md", back + ".restored"])
    check("S1: nothing of the restored session is left in archive/",
          [name for name in names(archive) if name.startswith(back)], [])
    check("S1: the restored file keeps its text", text_of(os.path.join(state, back + ".md")), "archived\n")
    check("a present state file is never replaced by the archived copy", text_of(os.path.join(state, kept + ".md")),
          "current\n")
    check("a present state file: its archived siblings stay in archive/, no stamp",
          ([name for name in names(state) if name.startswith(kept)],
           [name for name in names(archive) if name.startswith(kept)]),
          ([kept + ".md"], [kept + ".log.md", kept + ".md"]))
    check("no archived state file: an archived sibling alone is not restored",
          ([name for name in names(state) if name.startswith(lonely)],
           [name for name in names(archive) if name.startswith(lonely)]), ([], [lonely + ".log.md"]))
    proc = subprocess.run([sys.executable, "-I", STATE_TOOL, "--state-dir", state, "--projects-dir",
                           os.path.join(config, "projects"), "--session", "bbbbbbbb-0000-4000-8000-000000000000",
                           "clean"], capture_output=True, timeout=30, env=env)
    check("S1: another session's clean right after the prompt keeps the restored session",
          (proc.returncode, [name for name in names(state) if name.startswith(back)]),
          (0, [back + ".log.md", back + ".md", back + ".restored"]))


NO_ID = object()


class Session:
    """A fresh config root and session id per check, so no record of another check leaks in. The record is
    `<config>/state/<sid>.context-guard.json`; `record` pre-writes it (a dict as JSON, a string as given)."""
    count = 0

    def __init__(self, folder, record=None, sid=None):
        Session.count += 1
        self.root = os.path.join(folder, "rec-%02d" % Session.count)
        self.config = os.path.join(self.root, "config")
        self.state = os.path.join(self.config, "state")
        os.makedirs(self.state)
        self.sid = "cccccccc-0000-4000-8000-%012d" % Session.count if sid is None else sid
        self.record = os.path.join(self.state, "%s.context-guard.json" % self.sid)
        self.runs = 0
        if record is not None:
            with open(self.record, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(record if isinstance(record, str) else json.dumps(record))

    def printed(self, tokens, *args, lines=None, sid=None):
        """True / False for a reminder at `tokens`, or what went wrong (exit code, stderr, other output)."""
        self.runs += 1
        transcript = write(self.root, "t%02d.jsonl" % self.runs,
                           lines or [user("hi"), assistant("m%d" % self.runs, tokens - 3)])
        event = {"hook_event_name": "UserPromptSubmit", "transcript_path": transcript}
        sid = self.sid if sid is None else sid
        if sid is not NO_ID:
            event["session_id"] = sid
        proc = subprocess.run([sys.executable, "-I", "-S", SCRIPT, *args], input=json.dumps(event).encode("utf-8"),
                              capture_output=True, timeout=30, cwd=self.root,
                              env=base_env(CLAUDE_CONFIG_DIR=self.config))
        out, err = proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")
        if proc.returncode != 0 or err:
            return f"exit {proc.returncode} stderr {err!r}"
        if not out:
            return False
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        return True if text.startswith("Context is at %dk tokens. " % (tokens // 1000)) else text

    def stored(self):
        """The record as (band, blocked), None when absent, or its raw text when it is not that shape."""
        try:
            with open(self.record, encoding="utf-8") as fh:
                raw = fh.read()
        except FileNotFoundError:
            return None
        try:
            data = json.loads(raw)
            return data["band"], data["blocked"]
        except (ValueError, KeyError, TypeError, RecursionError):
            return raw if len(raw) < 40 else raw[:12] + "..."

    def records_anywhere(self):
        """Every *.context-guard.json under this check's root (state folder, its parents, the cwd)."""
        return sorted(os.path.relpath(os.path.join(top, name), self.root) for top, _, files in os.walk(self.root)
                      for name in files if name.endswith(".context-guard.json"))


def record_rows(folder):
    """Once per 100k band from 200k to 400k, every prompt from 400k and while compaction waits (`blocked`)."""
    s = Session(folder)
    check("below_threshold_is_silent_and_writes_no_record", (s.printed(150_000), s.stored()), (False, None))
    s = Session(folder)
    check("first_crossing_prints_and_records_band_1", (s.printed(250_000), s.stored()), (True, (1, False)))
    s = Session(folder, {"band": 1, "blocked": False})
    check("same_band_from_an_earlier_process_is_silent", (s.printed(260_000), s.stored()), (False, (1, False)))
    s = Session(folder, {"band": 1, "blocked": False})
    check("next_band_prints", (s.printed(320_000), s.stored()), (True, (2, False)))
    s = Session(folder, {"band": 1, "blocked": True})
    check("band_crossing_keeps_stored_blocked", (s.printed(320_000), s.stored()), (True, (2, True)))
    s = Session(folder, {"band": 3, "blocked": False})
    after_compaction = s.printed(0, lines=[user("hi"), assistant("m1", 950_000), boundary(), user("summary")])
    check("boundary_resets_and_the_next_crossing_prints",
          (after_compaction, s.stored(), s.printed(250_000), s.stored()), (False, (0, False), True, (1, False)))
    s = Session(folder, {"band": 1, "blocked": True})
    check("blocked_prints_at_the_same_band_every_prompt",
          (s.printed(260_000), s.printed(260_000), s.stored()), (True, True, (1, True)))
    s = Session(folder, {"band": 3, "blocked": True})
    check("blocked_keeps_the_higher_stored_band", (s.printed(250_000), s.stored()), (True, (3, True)))
    # each wrong shape reads as no record: the reminder prints and the record is rewritten as (band, False);
    # the negative band carries blocked: true so that accepting it would keep blocked
    for raw in ("[]", '{"band": "2", "blocked": false}', '{"band": -1, "blocked": true}',
                '{"band": 1, "blocked": "yes"}', '{"band": true, "blocked": false}', '{"band": 1}', "{", "",
                "[" * 200_000):
        s = Session(folder, raw)
        check(f"malformed_record_prints {raw if len(raw) < 40 else raw[:12] + '...'!r}", (s.printed(250_000), s.stored()), (True, (1, False)))
    # the context shrank without a compaction (PostCompact did not run): the lower band is a fresh start
    s = Session(folder, {"band": 3, "blocked": False})
    check("a_lower_band_than_stored_prints_and_records_it",
          (s.printed(250_000), s.stored(), s.printed(260_000), s.printed(320_000)), (True, (1, False), False, True))
    s = Session(folder)
    os.makedirs(s.record)
    check("unwritable_record_prints_every_prompt (a folder where the record goes)",
          (s.printed(250_000), s.printed(260_000), os.listdir(s.record)), (True, True, []))
    s = Session(folder)
    check("no_session_id_prints_every_prompt",
          (s.printed(250_000, sid=NO_ID), s.printed(260_000, sid=NO_ID), s.records_anywhere()), (True, True, []))
    for bad in ("../../x", "a b", "x" * 129):
        s = Session(folder, sid=bad)
        check(f"invalid_session_id_writes_no_record {bad[:12]!r}",
              (s.printed(250_000), s.printed(260_000), s.records_anywhere()), (True, True, []))
    s = Session(folder, {"band": 1, "blocked": False})
    check("step_option_sets_the_bands: --step 50000 makes 260k band 2",
          (s.printed(260_000, "--step", "50000"), s.stored()), (True, (2, False)))
    for value in ("0", "x"):
        s = Session(folder, {"band": 1, "blocked": False})
        check(f"step_option_sets_the_bands: --step {value} behaves as 100k (silent at 260k, prints at 320k)",
              (s.printed(260_000, "--step", value), s.printed(320_000, "--step", value)), (False, True))
    s = Session(folder, {"band": 3, "blocked": False})
    check("every_prompt_from_every_from", (s.printed(410_000), s.printed(420_000), s.stored()),
          (True, True, (3, False)))
    s = Session(folder, {"band": 2, "blocked": False})
    check("every_from_option: --every-from 300000",
          (s.printed(320_000, "--every-from", "300000"), s.printed(320_000, "--every-from", "300000")), (True, True))
    s = Session(folder, {"band": 2, "blocked": False})
    check("every_from_option: --every-from x behaves as 400k", s.printed(320_000, "--every-from", "x"), False)
    s = Session(folder, {"band": 1, "blocked": False})
    check("every_from_below_threshold_is_every_prompt",
          (s.printed(250_000, "--every-from", "100000"), s.printed(250_000, "--every-from", "100000")), (True, True))


def main():
    global CONFIG
    folder = tempfile.mkdtemp(prefix="ctx-guard-")
    CONFIG = os.path.join(folder, "config")
    try:
        over = write(folder, "over.jsonl", [user("hi"), assistant("m1", 90_000), user("x"),
                                             assistant("m2", 240_000, 10_000, output=1),
                                             assistant("m2", 240_000, 10_000, output=900)])
        check("over the threshold: reminds with the last request's size", reminder(over),
              "Context is at 250k tokens")
        under = write(folder, "under.jsonl", [user("hi"), assistant("m1", 150_000, 5_000)])
        check("under the threshold: nothing", reminder(under), None)
        check("--threshold lowers it", reminder(under, "--threshold", "100000"), "Context is at 155k tokens")
        side = write(folder, "side.jsonl", [assistant("m1", 120_000), assistant("s1", 400_000, sidechain=True)])
        check("a sidechain request after the main one is ignored", reminder(side), None)
        # a tool result far larger than one read step sits after the last assistant line
        big = write(folder, "big.jsonl", [assistant("m1", 260_000), user("y" * (3 << 20))])
        check("the last request is found across several read steps", reminder(big), "Context is at 260k tokens")
        # the last request straddles the first read step's edge: its tail is read first, its head next
        last = assistant("m2", 260_000)
        pad = (1 << 20) - 100 - len(user("").encode("utf-8")) - 1
        edge = write(folder, "edge.jsonl", [assistant("m1", 300_000), user("x"), last, user("y" * pad)])
        with open(edge, "rb") as fh:
            data = fh.read()
        start = data.index(last.encode("utf-8"))
        check("fixture: the read-step edge falls inside the last request's line",
              start < len(data) - (1 << 20) < start + len(last), True)
        check("a request split by the read-step edge is joined, not skipped", reminder(edge),
              "Context is at 260k tokens")
        syn = write(folder, "syn.jsonl", [assistant("m1", 250_000), user("x"), synthetic()])
        check("a <synthetic> line after an interrupt is not the last request", reminder(syn),
              "Context is at 250k tokens")
        api = write(folder, "api.jsonl", [assistant("m1", 250_000), user("x"), synthetic(api_error=True)])
        check("an API error line is not the last request", reminder(api), "Context is at 250k tokens")
        compact = write(folder, "compact.jsonl", [assistant("m1", 950_000), boundary(), user("summary")])
        check("after a compaction and before the next request: nothing", reminder(compact), None)
        check("a bad --threshold falls back to the default", reminder(over, "--threshold", "200k"),
              "Context is at 250k tokens")
        check("a non-positive --threshold falls back to the default", reminder(under, "--threshold", "-5"), None)
        # cut after its "usage" key, so the line is not skipped before parsing
        cut = write(folder, "cut.jsonl", [assistant("m1", 230_000)], tail=assistant("m2", 10)[:-20])
        check("a half-written last line is skipped", reminder(cut), "Context is at 230k tokens")
        check("a missing transcript: nothing, exit 0", reminder(os.path.join(folder, "nope.jsonl")), None)
        check("stdin that is not JSON: nothing, exit 0", run("not json"), (0, ""))
        check("no transcript_path: nothing, exit 0", run(json.dumps({"hook_event_name": "UserPromptSubmit"})),
              (0, ""))
        home = os.path.join(folder, "home")
        env = base_env(USERPROFILE=home, HOME=home)
        sid = "0f4e2c1a-77b2-4c1e-9d3a-5b6c7d8e9f01"
        state = os.path.join(home, ".claude", "state", sid + ".md")
        check("the reminder names this session's state file and what to do with it",
              full_reminder(over, session_id=sid, env=env),
              f"Context is at 250k tokens. Keep this session's state file {state} current: rewrite it at the "
              "next task boundary with safe_to_compact: true, and keep working; compaction runs automatically "
              "at a safe point and the file is re-injected afterwards.")
        for bad in ("../../x", "a b", "", "x" * 129, "abc\n"):
            check(f"an invalid session id {bad[:12]!r} falls back to the literal path",
                  "~/.claude/state/<CLAUDE_CODE_SESSION_ID>.md current:" in
                  (full_reminder(over, session_id=bad, env=env) or ""), True)
        check("no session id falls back to the literal path",
              "~/.claude/state/<CLAUDE_CODE_SESSION_ID>.md current:" in (full_reminder(over, env=env) or ""), True)
        config = os.path.join(folder, "elsewhere")
        env_cfg = base_env(USERPROFILE=home, HOME=home, CLAUDE_CONFIG_DIR=config)
        check("CLAUDE_CONFIG_DIR moves the state file",
              f"state file {os.path.join(config, 'state', sid + '.md')} current:" in
              (full_reminder(over, session_id=sid, env=env_cfg) or ""), True)
        check("CLAUDE_CONFIG_DIR moves the fallback path too",
              f"state file {os.path.join(config, 'state', '<CLAUDE_CODE_SESSION_ID>.md')} current:" in
              (full_reminder(over, session_id="a b", env=env_cfg) or ""), True)
        # its own session and home: the record of the check above says band 1 for `sid`
        home_empty = os.path.join(folder, "home-empty")
        sid_empty = "0f4e2c1a-77b2-4c1e-9d3a-5b6c7d8e9f02"
        env_empty = base_env(USERPROFILE=home_empty, HOME=home_empty, CLAUDE_CONFIG_DIR="")
        check("an empty CLAUDE_CONFIG_DIR means ~/.claude",
              f"state file {os.path.join(home_empty, '.claude', 'state', sid_empty + '.md')} current:" in
              (full_reminder(over, session_id=sid_empty, env=env_empty) or ""), True)
        elsewhere = os.path.join(folder, "other-cwd")
        os.makedirs(elsewhere)
        check("runs under python -I from another cwd", reminder(over, cwd=elsewhere), "Context is at 250k tokens")
        check("the reminder never mentions handing off", "hand" in (full_reminder(over) or "hand").lower(), False)
        record_rows(folder)
        lost_part_rows(folder)
        restore_rows(folder)
    finally:
        shutil.rmtree(folder)
    print(f"# context-guard: {passed} passed, {len(failures)} failed")
    return 1 if failures else 0


sys.exit(main())
