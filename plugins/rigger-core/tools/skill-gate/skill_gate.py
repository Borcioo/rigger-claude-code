"""PreToolUse hook: a main session loads the skill a step calls for before it takes that step.

The first commit or pull request command, test-file edit, WordPress PHP edit and second subagent dispatch of a
session are denied once when the skill of the matching trigger row is not loaded; the reason names the skills.
When several hooks deny one call the model gets one reason, so a later call is denied once more if the transcript
shows the reason was never delivered. After that the gate stays silent, loaded or not.

The skills come from the session snapshot (assemble.py, key `gates`), so a disabled plugin, a company row and a slot
change hold. Two markers per gate under <config dir>/rigger/state/ keep the count, each made before anything is
printed: `asked` (the first denied tool_use_id) and `done`. Anything missing, unreadable or unwritable allows the
call. Never gated: a subagent, a session without a snapshot, config `skill_gate.enabled: false` (levels 2 to 4).
"""

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "assemble"))

import snapshot  # noqa: E402

ROWS = {
    "git": "rigger-core.git-workflow",
    "tests": "rigger-core.testing",
    "wp": "rigger-wp.rigger-wp-traps",
    "agents": "rigger-core.orchestrating-subagents",
}
TEXT = ("skill-gate[%s]: load %s with the Skill tool, then repeat this call. Asked once per session; if no skill "
        "fits this step, repeat the call as it is.")
DELIVERED = re.compile(r"skill-gate\[([a-z,]+)\]: load ")
FREE_AGENTS = frozenset(("Explore", "fork", "claude-code-guide", "web-fetch"))
TEST_FILE = re.compile(r"test_.*\.py|.*_test\.(?:py|go)|.*\.(?:test|spec)\.[cm]?[jt]sx?|.*Test\.php", re.DOTALL)
WP_FILE = re.compile(r"/(?:wp-content|(?:plugins|themes)/[^/]+)/(?:.*/)?[^/]+\.php\Z", re.DOTALL)
HEREDOC = re.compile(r"(?<!<)<<-?[ \t]*(['\"\\]?)(\w+)")
HERE_STRING = re.compile(r"@(['\"])[ \t]*\n.*?\n\1@", re.DOTALL)
SEPARATOR = re.compile(r"[;&|\n(){}]+")
ASSIGNMENT = re.compile(r"\w+=.*", re.DOTALL)
PREFIXES = frozenset(("if", "then", "else", "elif", "while", "until", "do", "!", "time", "env", "sudo", "command"))
VALUE_OPTIONS = frozenset(("-C", "-c", "--git-dir", "--work-tree", "--namespace", "-R", "--repo"))


# --- which gates a call reaches ---------------------------------------------------------------------------

def _without_heredocs(text: str) -> str:
    lines = text.split("\n")
    kept = []  # type: List[str]
    at = 0
    while at < len(lines):
        kept.append(lines[at])
        at += 1
        for match in HEREDOC.finditer(kept[-1]):
            end = next((i for i in range(at, len(lines)) if lines[i].strip() == match.group(2)), None)
            if end is not None:
                at = end + 1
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
    """True when `command` runs `git commit`, `gh pr create` or `gh pr merge` outside quotes and heredocs."""
    if "commit" not in command and "pr" not in command:
        return False
    text = command.replace("\r\n", "\n")
    text = HERE_STRING.sub("Q", text) if powershell else _without_heredocs(text)
    for part in SEPARATOR.split(_unquoted(text, "`" if powershell else "\\")):
        words = part.split()
        while words and (words[0] in PREFIXES or ASSIGNMENT.fullmatch(words[0])):
            words = words[1:]
        if not words:
            continue
        name = words[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
        rest = _after_options(words[1:])
        if name in ("git", "git.exe") and rest[:1] == ["commit"]:
            return True
        if name in ("gh", "gh.exe") and rest[:1] == ["pr"] and _after_options(rest[1:])[:1] in (["create"], ["merge"]):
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
    """The gates this tool call reaches; `agents` still depends on how many dispatches the transcript holds."""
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

    def __init__(self, path: str, skills: Set[str], ids: Set[str]):
        self.skills = skills  # bare names
        self.ids = ids  # tool calls whose message is wanted
        self.loaded = set()  # type: Set[str]
        self.delivered = set()  # type: Set[str]
        self.agents = set()  # type: Set[str]
        self.message = {}  # type: Dict[str, str]
        self.results = set()  # type: Set[str]  answers to `ids` read so far
        self.before = {}  # type: Dict[str, Set[str]]  per call of `ids`: the answers that came before it
        self.pending = {}  # type: Dict[str, str]
        names = [s.encode("utf-8") for s in skills]
        sources = (b'"Skill"', b"<command-name>", b"SKILL.md")
        always = [b"skill-gate[", b'"Agent"', b'"Task"'] + [i.encode("utf-8") for i in ids]
        with open(path, "rb") as lines:
            for line in lines:
                if any(n in line for n in always) or any(i.encode("utf-8") in line for i in self.pending) \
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
                self._use(block, message.get("id"))
            elif record.get("type") == "user" and block.get("type") == "tool_result":
                self._result(block)
            elif record.get("type") == "user" and block.get("type") == "text":
                self._typed(block.get("text"))

    def _use(self, block: dict, message: object) -> None:
        call, name, given = block.get("id"), block.get("name"), block.get("input")
        if not isinstance(call, str) or not isinstance(given, dict):
            return
        if call in self.ids and isinstance(message, str):
            self.message[call] = message
            self.before[call] = set(self.results)
        if name in ("Agent", "Task") and given.get("subagent_type") not in FREE_AGENTS:
            self.agents.add(call)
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
        if call in self.ids:
            self.results.add(call)
        skill = self.pending.pop(call, None)
        if skill is not None and not failed:
            self.loaded.add(skill)
        if failed:
            for match in DELIVERED.finditer(_result_text(block)):
                self.delivered.update(match.group(1).split(","))

    def together(self, first: str, call: str) -> bool:
        """True when one message holds both calls: one id, and no answer to `first` before `call` (an API
        proxy may give every message one id, and the gate would deny for ever)."""
        return first in self.message and self.message[first] == self.message.get(call) \
            and first not in self.before[call]

    def _typed(self, text: object) -> None:
        if isinstance(text, str) and text.lstrip().startswith("<command-"):
            match = re.search(r"<command-name>/?([^<\s]+)</command-name>", text)
            if match and bare(match.group(1)) in self.skills:
                self.loaded.add(bare(match.group(1)))


# --- the markers ------------------------------------------------------------------------------------------

class Markers:
    def __init__(self, config: Path, session: str, gate: str):
        base = str(snapshot.state_dir(config) / ("%s.%s" % (session, gate)))
        self.asked, self.done = base + ".asked.skill-gate", base + ".done.skill-gate"

    @staticmethod
    def make(path: str, text: str = "") -> Optional[bool]:
        """True: made here; False: it was there; None: it cannot be made."""
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return False
        except OSError:
            return None
        try:
            os.write(handle, text.encode("utf-8"))
        finally:
            os.close(handle)
        return True

    def asked_for(self) -> Optional[str]:
        """The tool call first denied; None when none was. A hook of the same message may be writing it now."""
        for _ in range(10):
            try:
                text = Path(self.asked).read_bytes().decode("utf-8", "replace")
            except FileNotFoundError:
                return None
            if text:
                return text
            time.sleep(0.02)
        return ""


def _denies(markers: Markers, gate: str, skills: List[str], call: str, seen: Transcript) -> bool:
    if gate == "agents" and (call not in seen.agents or len(seen.agents) < 2):
        return False
    if bare(skills[0]) in seen.loaded:
        markers.make(markers.done)
        return False
    first = markers.asked_for()
    if first is None:
        made = markers.make(markers.asked, call)
        if made is not False:
            return made is True
        first = markers.asked_for()
    if first == call or seen.together(first, call):
        return True
    made = markers.make(markers.done)
    return made is True and gate not in seen.delivered


def decide(event: dict, config: Path) -> Optional[str]:
    """The denial's text, or None to say nothing."""
    call, session = event.get("tool_use_id"), event.get("session_id")
    if event.get("agent_id") or not isinstance(call, str) or not call:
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
    gates = [gate for gate in gates if skills[gate]]
    if not gates:
        return None
    ids = {call} | {first for first in (markers[gate].asked_for() for gate in gates) if first}
    seen = Transcript(event["transcript_path"], {bare(s) for gate in gates for s in skills[gate]}, ids)
    denied = [gate for gate in gates if _denies(markers[gate], gate, skills[gate], call, seen)]
    if not denied:
        return None
    missing = dict.fromkeys(s for gate in denied for s in skills[gate] if bare(s) not in seen.loaded)
    return TEXT % (",".join(denied), " and ".join("`%s`" % s for s in missing))


def main() -> int:
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        value = os.environ.get("CLAUDE_CONFIG_DIR", "")
        text = decide(event, Path(value) if value else Path.home() / ".claude")
    except Exception as error:  # fails open: a broken gate never blocks work
        sys.stderr.write("skill-gate: %s; the call is allowed\n" % type(error).__name__)
        return 0
    if text:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
