"""PreToolUse hook: a main session loads the skill a step calls for before it takes that step.

The first commit or pull request command, test-file edit, WordPress PHP edit and second subagent dispatch of a
session are denied when the skill of the matching trigger row is not loaded; the reason names the skills. A later call
passes once the model has the reason: when the transcript holds it as the result of a call of an earlier message. When
several hooks deny one call the model gets one reason, and calls of one message cannot react to each other's denial,
so both are denied again, up to MARKS times per gate.

The skills come from the session snapshot (assemble.py, key `gates`), so a disabled plugin, a company row and a slot
change hold. Empty marker files per gate under <config dir>/rigger/state/ keep the count, each made before anything is
printed: `first` (agents: one dispatch went through), `0` to `11` (a denial) and `done`. Anything missing, unreadable or unwritable
allows the call. Never gated: a subagent, a session without a snapshot, config `skill_gate.enabled: false` (levels
2 to 4).
"""

import bisect
import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "assemble"))

import snapshot  # noqa: E402

ROWS = {
    "git": "rigger-core.git-workflow",
    "tests": "rigger-core.testing",
    "wp": "rigger-wp.rigger-wp-traps",
    "agents": "rigger-core.orchestrating-subagents",
}
TEXT = ("skill-gate[%s]: load %s with the Skill tool, then repeat this call. If no skill fits this step, "
        "repeat the call as it is.")
DELIVERED = re.compile(r"skill-gate\[([a-z,]+)\]: load ")
MARKS = 12  # denials per gate: enough for every call of one message, and an end when no reason ever arrives
FREE_AGENTS = frozenset(("Explore", "fork", "claude-code-guide", "web-fetch"))
TEST_FILE = re.compile(r"test_.*\.py|.*_test\.(?:py|go)|.*\.(?:test|spec)\.[cm]?[jt]sx?|.*Test\.php", re.DOTALL)
WP_FILE = re.compile(r"/(?:wp-content|(?:plugins|themes)/[^/]+)/(?:.*/)?[^/]+\.php\Z", re.DOTALL)
HEREDOC = re.compile(r"(?<!<)<<-?[ \t]*['\"\\]?([\w.-]+)")
SEPARATOR = re.compile(r"[;&|\n(){}]+")
ASSIGNMENT = re.compile(r"\w+=.*", re.DOTALL)
PS_ASSIGNMENT = re.compile(r"(?:\[[\w.\[\]]+\]\s*)?\$[\w:.\[\]]+\s*\+?=\s*")
EXPANSION = re.compile(r"\$\{[^{}\n]*\}")
REDIRECT = re.compile(r"\d?[<>]+&?[ \t]*[^\s;&|(){}<>]*")
PREFIXES = frozenset(("if", "then", "else", "elif", "while", "until", "do", "!", "time", "env", "sudo", "command"))
VALUE_OPTIONS = frozenset(("-C", "-c", "--git-dir", "--work-tree", "--namespace", "-R", "--repo"))


# --- which gates a call reaches ---------------------------------------------------------------------------

def _next(places: Dict[str, List[int]], key: str, at: int) -> Optional[int]:
    """The first line from `at` on that ends the block `key`."""
    lines = places.get(key, [])
    found = bisect.bisect_left(lines, at)
    return lines[found] if found < len(lines) else None


def _without_blocks(text: str, powershell: bool) -> str:
    """`text` without heredoc bodies, or with each PowerShell here-string as one `Q`."""
    lines = text.split("\n")
    places = {}  # type: Dict[str, List[int]]
    for at, line in enumerate(lines):
        places.setdefault(line[:2] if powershell else line.strip(), []).append(at)
    kept = []  # type: List[str]
    at = 0
    while at < len(lines):
        line = lines[at]
        at += 1
        if powershell:
            pieces = []  # type: List[str]
            while True:  # the line that ends one here-string may open the next
                opened = line.rstrip()
                end = _next(places, opened[-1] + "@", at) if opened.endswith(("@'", '@"')) else None
                if end is None:
                    break
                pieces.append(opened[:-2] + "Q")
                line = lines[end][2:]
                at = end + 1
            line = "".join(pieces) + line
        else:
            for match in HEREDOC.finditer(line):
                end = _next(places, match.group(1), at)
                at = at if end is None else end + 1
        kept.append(line)
    return "\n".join(kept)


def _unquoted(text: str, escape: str) -> str:
    """`text` with each quoted string as one `Q` and without comments."""
    out = []  # type: List[str]
    quote = ""
    at = 0
    while at < len(text):
        char = text[at]
        if char == escape and quote != "'":
            if not quote:
                out.append(" " if text[at + 1:at + 2] == "\n" else "Q")
            at += 2
            continue
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
            out.append("Q")
        elif char == "#" and (at == 0 or text[at - 1].isspace()):
            end = text.find("\n", at)
            at = len(text) if end < 0 else end
            continue
        else:
            out.append(char)
        at += 1
    return "".join(out)


def _after_options(words: List[str]) -> List[str]:
    at = 0
    while at < len(words) and words[at].startswith("-"):
        at += 2 if words[at] in VALUE_OPTIONS else 1
    return words[at:]


def commits(command: str, powershell: bool) -> bool:
    """True when `command` runs `git commit`, `gh pr create` (`new`) or `gh pr merge` outside quotes and heredocs."""
    if "commit" not in command and "pr" not in command:
        return False
    text = _without_blocks(command.replace("\r\n", "\n"), powershell)
    text = REDIRECT.sub(" ", EXPANSION.sub("Q", _unquoted(text, "`" if powershell else "\\")))
    for part in SEPARATOR.split(text):
        part = part.strip()
        assigned = PS_ASSIGNMENT.match(part) if powershell else None
        words = part[assigned.end() if assigned else 0:].split()
        at = 0
        while at < len(words) and (words[at] in PREFIXES or ASSIGNMENT.fullmatch(words[at])):
            at += 1
        words = words[at:]
        if not words:
            continue
        name = words[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
        rest = _after_options(words[1:])
        if name in ("git", "git.exe") and rest[:1] == ["commit"]:
            return True
        if name in ("gh", "gh.exe") and rest[:1] == ["pr"] \
                and _after_options(rest[1:])[:1] in (["create"], ["new"], ["merge"]):
            return True
    return False


def _in_git_tree(path: str) -> bool:
    folder = os.path.dirname(path)
    while True:
        if os.path.lexists(os.path.join(folder, ".git")):
            return True
        parent = os.path.dirname(folder)
        if parent == folder:
            return False
        folder = parent


def matched(event: dict) -> List[str]:
    """The gates this tool call reaches; `agents` lets the first dispatch through."""
    tool, given = event.get("tool_name"), event.get("tool_input")
    if not isinstance(given, dict):
        return []
    if tool in ("Bash", "PowerShell"):
        command = given.get("command")
        return ["git"] if isinstance(command, str) and commits(command, tool == "PowerShell") else []
    if tool == "Agent":
        return [] if given.get("subagent_type") in FREE_AGENTS else ["agents"]
    if tool not in ("Edit", "Write") or not isinstance(given.get("file_path"), str):
        return []
    cwd = event.get("cwd")
    path = os.path.abspath(os.path.join(cwd if isinstance(cwd, str) else "", given["file_path"]))
    slashed = path.replace("\\", "/")
    found = [gate for gate, hit in (("tests", TEST_FILE.fullmatch(slashed.rsplit("/", 1)[-1])),
                                    ("wp", WP_FILE.search(slashed))) if hit]
    return found if found and _in_git_tree(path) else []


def wanted(data: dict, gate: str) -> List[str]:
    """The skills the session's printed table names for the gate's row; [] when the gate does not apply."""
    effective = data["config"].get("effective") if isinstance(data["config"], dict) else None
    block = effective.get("skill_gate") if isinstance(effective, dict) else None
    if isinstance(block, dict) and block.get("enabled") is False:
        return []
    rows = data.get("gates")
    skills = rows.get(ROWS[gate]) if isinstance(rows, dict) else None
    return skills if isinstance(skills, list) and all(isinstance(s, str) and s for s in skills) else []


# --- the transcript ---------------------------------------------------------------------------------------

def bare(skill: str) -> str:
    return skill.rsplit(":", 1)[-1]


def _result_text(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, list):
        content = "\n".join(b["text"] for b in content if isinstance(b, dict) and isinstance(b.get("text"), str))
    return content if isinstance(content, str) else ""


class Transcript:
    """One pass over the main transcript. A line that holds none of the needles is not parsed."""

    def __init__(self, path: str, skills: Set[str]):
        self.skills = skills  # bare names
        self.loaded = set()  # type: Set[str]
        self.denied = {}  # type: Dict[str, Set[str]]  # gate: the calls whose result holds its reason
        self.pending = {}  # type: Dict[str, str]
        names = [s.encode("utf-8") for s in skills]
        sources = (b'"Skill"', b"<command-name>", b"SKILL.md")
        with open(path, "rb") as lines:
            for line in lines:
                if b"skill-gate[" in line or any(i.encode("utf-8") in line for i in self.pending) \
                        or (any(s in line for s in sources) and any(n in line for n in names)):
                    self._record(line)

    def _record(self, line: bytes) -> None:
        try:
            record = json.loads(line.decode("utf-8", "replace"))
        except (ValueError, RecursionError):
            return
        message = record.get("message") if isinstance(record, dict) else None
        if not isinstance(message, dict) or record.get("isSidechain") is True:
            return
        content = message.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        for block in blocks if isinstance(blocks, list) else ():
            if not isinstance(block, dict):
                continue
            if record.get("type") == "assistant" and block.get("type") == "tool_use":
                self._use(block)
            elif record.get("type") == "user" and block.get("type") == "tool_result":
                self._result(block)
            elif record.get("type") == "user" and block.get("type") == "text":
                self._typed(block.get("text"))

    def _use(self, block: dict) -> None:
        call, name, given = block.get("id"), block.get("name"), block.get("input")
        if not isinstance(call, str) or not isinstance(given, dict):
            return
        skill = None
        if name == "Skill" and isinstance(given.get("skill"), str):
            skill = bare(given["skill"])
        elif name == "Read" and isinstance(given.get("file_path"), str):
            parts = given["file_path"].replace("\\", "/").split("/")
            skill = parts[-2] if len(parts) > 1 and parts[-1] == "SKILL.md" else None
        if skill in self.skills:
            self.pending[call] = skill

    def _result(self, block: dict) -> None:
        failed = block.get("is_error") is True
        call = block.get("tool_use_id")
        if not isinstance(call, str):
            return
        skill = self.pending.pop(call, None)
        if skill is not None and not failed:
            self.loaded.add(skill)
        if failed:
            for match in DELIVERED.finditer(_result_text(block)):
                for gate in match.group(1).split(","):
                    self.denied.setdefault(gate, set()).add(call)

    def _typed(self, text: object) -> None:
        if isinstance(text, str) and text.lstrip().startswith("<command-"):
            match = re.search(r"<command-name>/?([^<\s]+)</command-name>", text)
            if match and bare(match.group(1)) in self.skills:
                self.loaded.add(bare(match.group(1)))


def messages(path: str, calls: Set[str]) -> Dict[str, Tuple[str, object]]:
    """The message of each call that has a line; some gateways send no request id."""
    needles = [call.encode("utf-8") for call in calls]
    found = {}  # type: Dict[str, Tuple[str, object]]
    with open(path, "rb") as lines:
        for line in lines:
            if not any(n in line for n in needles):
                continue
            try:
                record = json.loads(line.decode("utf-8", "replace"))
            except (ValueError, RecursionError):
                continue
            message = record.get("message") if isinstance(record, dict) else None
            if not isinstance(message, dict) or record.get("type") != "assistant" \
                    or not isinstance(message.get("id"), str) or not isinstance(message.get("content"), list):
                continue
            for block in message["content"]:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("id") in calls:
                    found.setdefault(block["id"], (message["id"], record.get("requestId")))
    return found


def delivered(path: str, denied: Set[str], call: object) -> bool:
    """True when a denied call belongs to an earlier message than `call`, so the model has its reason.

    The lines of a message are written together when it ends: a call without a line belongs to a message that still
    streams, and a denied call that has one to an earlier message.
    """
    found = messages(path, denied | ({call} if isinstance(call, str) and call else set()))
    return any(one in found and found[one] != found.get(call) for one in denied)


# --- the markers ------------------------------------------------------------------------------------------

class Markers:
    def __init__(self, config: Path, session: str, gate: str):
        base = str(snapshot.state_dir(config) / ("%s.%s" % (session, gate)))
        self.first, self.done = ("%s.%s.skill-gate" % (base, name) for name in ("first", "done"))
        self.marks = ["%s.%d.skill-gate" % (base, n) for n in range(MARKS)]

    @staticmethod
    def make(path: str) -> Optional[bool]:
        """True: made here; False: it was there; None: it cannot be made."""
        try:
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        except FileExistsError:
            return False
        except OSError:
            return None
        return True


def _denies(markers: Markers, gate: str, skills: List[str], seen: Transcript, event: dict) -> bool:
    # Without a mark the gate never denied here: the text in the transcript is quoted by some failed command.
    denied = seen.denied.get(gate) if os.path.lexists(markers.marks[0]) else None
    if bare(skills[0]) in seen.loaded \
            or denied and delivered(event["transcript_path"], denied, event.get("tool_use_id")):
        markers.make(markers.done)
        return False
    for mark in markers.marks:
        made = markers.make(mark)
        if made is not False:
            return made is True
    return False


def decide(event: dict, config: Path) -> Optional[str]:
    """The denial's text, or None to say nothing."""
    session = event.get("session_id")
    if event.get("agent_id"):
        return None
    gates = matched(event)
    if not gates or snapshot.snapshot_path(config, session) is None:
        return None
    markers = {gate: Markers(config, session, gate) for gate in gates}
    gates = [gate for gate in gates if not os.path.lexists(markers[gate].done)]
    data = snapshot.read_snapshot(config, session) if gates else None
    if data is None:
        return None
    skills = {gate: wanted(data, gate) for gate in gates}
    gates = [gate for gate in gates if skills[gate]
             and (gate != "agents" or markers[gate].make(markers[gate].first) is False)]
    if not gates:
        return None
    seen = Transcript(event["transcript_path"], {bare(s) for gate in gates for s in skills[gate]})
    denied = [gate for gate in gates if _denies(markers[gate], gate, skills[gate], seen, event)]
    if not denied:
        return None
    missing = dict.fromkeys(s for gate in denied for s in skills[gate] if bare(s) not in seen.loaded)
    return TEXT % (",".join(denied), " and ".join("`%s`" % s for s in missing))


def config_root(environ: Mapping[str, str]) -> Path:
    value = environ.get("CLAUDE_CONFIG_DIR", "")
    return Path(value) if value else Path.home() / ".claude"


def main() -> int:
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        text = decide(event, config_root(os.environ))
    except Exception as error:  # fails open: a broken gate never blocks work
        sys.stderr.write("skill-gate: %s; the call is allowed\n" % type(error).__name__)
        return 0
    if text:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
