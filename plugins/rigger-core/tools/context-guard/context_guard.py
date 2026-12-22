"""UserPromptSubmit hook: once the main session's context passes a threshold, remind the session to
keep its state file current, so that compaction (see compact_guard.py) can run at a safe point.

Reads the event JSON from stdin and takes the last main-chain assistant usage from the end of the
transcript. From the threshold on it prints `additionalContext` once per band of `--step` tokens, on
every prompt from `--every-from`, and on every prompt while `<state dir>/<session_id>.context-guard.json`
says compact_guard.py `pre` blocked a compaction (`blocked`). A missing, malformed or unwritable record,
or no usable session id, prints on every prompt over the threshold. Below the threshold it prints
nothing and resets an existing record. Any other error prints nothing: it is a reminder, not a guard.
First, when this session's state file is missing and archived, it is restored (state.py restore_on_miss).

It also reports, once, the rule parts of this session that never printed: part.sh leaves the mark
`<config dir>/rigger/state/<session_id>.part-<N>` non-empty when the host killed it at its timeout. A mark
younger than about that timeout may belong to a part still running and is left for a later prompt. The marks are
emptied after the print, so a prompt hook killed before it reports them again.

Also the shared transcript reader, state-file path and record for compact_guard.py.

Usage: python -I -S context_guard.py [--threshold TOKENS] [--step TOKENS] [--every-from TOKENS]
       (defaults 200000, 100000, 400000)
"""
import json
import os
import re
import sys
import time

DEFAULT_THRESHOLD = 200_000
DEFAULT_STEP = 100_000
DEFAULT_EVERY_FROM = 400_000
RECORD_SUFFIX = ".context-guard.json"
PARTS = 6                 # the session's part handlers in hooks.json
PART_TIMEOUT = 60         # their timeout there, in seconds
PART_SLACK = 10           # it starts before the shell that writes the mark does
STATE_TOOL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state")
CHUNK = 1 << 20          # bytes read per step, from the end of the transcript
MAX_SCAN = 16 << 20      # stop looking after this many bytes
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
FALLBACK_NAME = "<CLAUDE_CODE_SESSION_ID>.md"
REMINDER = ("Context is at {k}k tokens. Keep this session's state file {path} current: rewrite it at the next "
            "task boundary with safe_to_compact: true, and keep working; compaction runs automatically at a "
            "safe point and the file is re-injected afterwards.")
PART_SH = os.path.join(os.path.dirname(STATE_TOOL), "assemble", "part.sh")
LOST_PARTS = ("Rigger rules part {parts} of {count} did not load: the hook was stopped before it printed. Before other "
              "work load {each} with the Bash tool, one call per part (N = {parts}), and follow what it prints: "
              "printf '%s' {event} | sh {script} N")


def config_root():
    """Claude Code's config folder: `$CLAUDE_CONFIG_DIR`, else `~/.claude`."""
    return os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join("~", ".claude"))


def default_state_dir():
    return os.path.join(config_root(), "state")


def fallback_state_path():
    """The state file's path with the session id left as a placeholder (no usable session id)."""
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        return os.path.join(default_state_dir(), FALLBACK_NAME)
    return "~/.claude/state/" + FALLBACK_NAME


def state_path(state_dir, session_id):
    """`<state_dir>/<session_id>.md`, or None when the id is not a plain session id."""
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return None
    return os.path.join(state_dir, session_id + ".md")


def _num(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def prompt_tokens(usage):
    return (_num(usage.get("input_tokens")) + _num(usage.get("cache_read_input_tokens"))
            + _num(usage.get("cache_creation_input_tokens")))


def _entry_of(line):
    """A main-chain assistant line as {tokens, timestamp, tool_use, stop_reason}, or None.
    `tokens` is the prompt size; a compaction boundary counts as 0 tokens (the context before it is
    gone, and the next request has not measured the new one yet). `tool_use`: the line holds a
    tool_use block. Lines Claude Code writes itself after an interrupt or an API error (`<synthetic>`,
    usage all zero) are not requests."""
    if b'"usage"' not in line and b'compact_boundary' not in line:
        return None
    try:
        entry = json.loads(line.decode("utf-8", "replace"))
    except ValueError:   # a line still being written, or cut by the chunk edge
        return None
    if not isinstance(entry, dict) or entry.get("isSidechain"):
        return None
    stamp = entry.get("timestamp") if isinstance(entry.get("timestamp"), str) else None
    if entry.get("type") == "system" and entry.get("subtype") == "compact_boundary":
        return {"tokens": 0, "timestamp": stamp, "tool_use": False, "stop_reason": None}
    message = entry.get("message")
    if entry.get("type") != "assistant" or not isinstance(message, dict) or entry.get("isApiErrorMessage") \
            or message.get("model") == "<synthetic>":
        return None
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return None
    content = message.get("content")
    tool_use = isinstance(content, list) and any(
        isinstance(block, dict) and block.get("type") == "tool_use" for block in content)
    return {"tokens": prompt_tokens(usage), "timestamp": stamp, "tool_use": tool_use,
            "stop_reason": message.get("stop_reason")}


def last_context(path):
    """Prompt tokens of the last main-chain assistant request in the transcript, or None."""
    entry = last_entry(path)
    return None if entry is None else entry["tokens"]


def last_entry(path):
    """The last main-chain assistant entry of the transcript (see _entry_of), or None."""
    with open(path, "rb") as fh:
        fh.seek(0, 2)
        end = fh.tell()
        tail = b""
        scanned = 0
        while end > 0 and scanned < MAX_SCAN:
            start = max(0, end - CHUNK)
            fh.seek(start)
            tail = fh.read(end - start) + tail
            scanned += end - start
            end = start
            lines = tail.split(b"\n")
            # the first piece may be the end of a longer line; keep it for the next step
            complete, tail = (lines, b"") if start == 0 else (lines[1:], lines[0])
            for line in reversed(complete):
                entry = _entry_of(line)
                if entry is not None:
                    return entry
    return None


def restore_archived(session_id):
    """Brings back this session's state file when another session's clean archived it while this window stayed
    open (no SessionStart fires on return): before any Write, compaction or tool call of the prompt. One stat
    while the file is present; the restore itself is state.py's, so the stamp and the rules are the same."""
    try:
        path = state_path(default_state_dir(), session_id)
        if path is None or os.path.lexists(path):
            return
        if STATE_TOOL not in sys.path:
            sys.path.insert(0, STATE_TOOL)
        import state
        state.restore_on_miss(default_state_dir(), session_id, time.time())
    except Exception:
        pass


def mark_path(session_id, part):
    return os.path.join(config_root(), "rigger", "state", "%s.part-%d" % (session_id, part))


def lost_parts(session_id, now):
    """The numbers of the rule parts whose mark still says they never printed."""
    lost = []
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return lost
    for part in range(1, PARTS + 1):
        try:
            info = os.stat(mark_path(session_id, part))
        except OSError:   # no mark
            continue
        if info.st_size and now - info.st_mtime >= PART_TIMEOUT - PART_SLACK:
            lost.append(part)
    return lost


def forget_parts(session_id, parts):
    """Empty the marks of the parts just reported; one that cannot be emptied is reported again."""
    for part in parts:
        try:
            with open(mark_path(session_id, part), "w"):
                pass
        except OSError:
            continue


def shell_quote(text):
    return "'" + text.replace("'", "'\\''") + "'"


def lost_text(parts, session_id, project=None):
    """`project` goes along: part 1 lost before it wrote the snapshot is resolved again, with the project's config."""
    event = {"source": "compact", "session_id": session_id}
    if isinstance(project, str) and project:
        event["cwd"] = project.replace("\\", "/") if os.name == "nt" else project
    return LOST_PARTS.format(parts=", ".join(map(str, parts)), count=PARTS, each="it" if len(parts) == 1 else "them",
                             event=shell_quote(json.dumps(event)),
                             script=shell_quote(PART_SH.replace("\\", "/") if os.name == "nt" else PART_SH))


def say(texts):
    if texts:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                            "additionalContext": "\n".join(texts)}}))
        sys.stdout.flush()


def band_of(tokens, threshold, step):
    """0 below the threshold, else 1 + the number of whole steps above it."""
    return 0 if tokens < threshold else 1 + (tokens - threshold) // step


def record_path(state_dir, session_id):
    """`<state_dir>/<session_id>.context-guard.json`, or None when the id is not a plain session id."""
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return None
    return os.path.join(state_dir, session_id + RECORD_SUFFIX)


def read_record(path):
    """(band announced, blocked) from the record; (0, False) when it is missing, unreadable or malformed."""
    try:
        with open(path, "rb") as fh:
            data = json.loads(fh.read().decode("utf-8"))
    except Exception:   # also RecursionError from deep nesting: a record error must print, never silence
        return 0, False
    if not isinstance(data, dict):
        return 0, False
    band, blocked = data.get("band"), data.get("blocked")
    if not isinstance(band, int) or isinstance(band, bool) or band < 0 or not isinstance(blocked, bool):
        return 0, False
    return band, blocked


def write_record(path, band, blocked):
    """Replaces the record atomically; False when it cannot be written."""
    folder = os.path.dirname(path)
    temp = os.path.join(folder, ".%s.%d.tmp" % (os.path.basename(path), os.getpid()))
    try:
        os.makedirs(folder, exist_ok=True)
        with open(temp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps({"band": band, "blocked": blocked}))
        os.replace(temp, path)
        return True
    except OSError:
        return False
    finally:
        try:
            os.remove(temp)
        except OSError:
            pass


def _option(argv, flag, default):
    """A positive integer after `flag`, else `default`."""
    if flag not in argv:
        return default
    try:
        value = int(argv[argv.index(flag) + 1])
    except (IndexError, ValueError):
        return default
    return value if value > 0 else default


def main(argv):
    threshold = _option(argv, "--threshold", DEFAULT_THRESHOLD)
    step = _option(argv, "--step", DEFAULT_STEP)
    every_from = _option(argv, "--every-from", DEFAULT_EVERY_FROM)
    event = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    if not isinstance(event, dict):
        return 0
    restore_archived(event.get("session_id"))
    lost = lost_parts(event.get("session_id"), time.time())
    project = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd")
    texts = [lost_text(lost, event["session_id"], project)] if lost else []
    try:
        reminder, save = remind(event, threshold, step, every_from)
    except Exception:   # an unreadable transcript never costs the line about the lost rules
        reminder, save = None, None
    say(texts + ([reminder] if reminder else []))
    forget_parts(event.get("session_id"), lost)   # after the print: a hook killed before it reports them again
    if save:
        write_record(*save)
    return 0


def remind(event, threshold, step, every_from):
    """(the reminder or None, the write_record arguments to save after printing or None)."""
    path = event.get("transcript_path")
    if not isinstance(path, str) or not path:
        return None, None
    tokens = last_context(path)
    if tokens is None:
        return None, None
    record = record_path(default_state_dir(), event.get("session_id"))
    stored = read_record(record) if record else (0, False)
    if tokens < threshold:
        reset = record and os.path.lexists(record) and stored != (0, False)
        return None, ((record, 0, False) if reset else None)
    band, (stored_band, blocked) = band_of(tokens, threshold, step), stored
    if tokens >= every_from or blocked:
        after = (max(band, stored_band), blocked)
    elif band != stored_band:   # a lower band: the context shrank without PostCompact, a fresh start
        after = (band, blocked)
    else:
        return None, None   # this band was announced and compaction is not waiting
    state = state_path(default_state_dir(), event.get("session_id")) or fallback_state_path()
    text = REMINDER.format(k=tokens // 1000, path=state)
    return text, ((record,) + after if record and after != stored else None)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        sys.exit(0)
