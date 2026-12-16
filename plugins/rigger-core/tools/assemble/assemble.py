"""Assemble the rules of every discovered module into K hook parts (spec sections 8 and 9).

Every part handler computes the whole assembly and prints only its own part, so the packing must
depend on nothing but files, the environment and the audience: S1 found that parts arrive in a
different order on every run. Lines that only part 1 knows (the snapshot could not be written or
read) are put in front of part 1 after packing, never into the packed text.

Modes, all reading CLAUDE_CONFIG_DIR, RIGGER_MODULE_DIRS, HARNESS_RULES_DROP and CLAUDE_PLUGIN_ROOT:

  --part I [--subagent]       hook mode: hook JSON on stdin, prints part I; exits 0, or 10 when it prints nothing
  --render [--subagent] [--agent-type T] [--source S] [--session-id ID] [--mark-personal]
  --check [--modules DIR ...] exit 1 with one line per finding, else 0 with a summary line
  --doctor                    tab-separated CHECK lines in doctor.sh's format
"""

import glob
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, List, Mapping, Optional, Set, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import slots  # noqa: E402
import snapshot  # noqa: E402
from config import Resolved, _shown, defaults_path, load_level, resolve  # noqa: E402
from discover import (INLINE, INSTALLED, KNOWN, LISTING, PERSONAL, Discovery, _enabled_flags, _read_json,  # noqa: E402,F401
                      _Unreadable, discover, root_text)
from manifest import CORE, SLOT_PATHS, UNSAFE, ManifestError, Module, TriggerRow, load_manifest  # noqa: E402
from parts import PART_CAP, SESSION_PARTS, SUBAGENT_PARTS, Block, pack  # noqa: E402
from render import SECOND_TABLE, RenderContext, _slot_target, collect_rows, fits_part, render  # noqa: E402
from sections import slug, split  # noqa: E402

import unicodedata  # noqa: E402

RULES_MODULE = "rigger-rules"
TALK = "rigger-talk"
BUILT_IN_SKIPS = ("Explore", "Plan")
PERSONAL_DIR = "rules.d"
PERSONAL_CAP = 9000
DROP = "HARNESS_RULES_DROP"
LAYER_RANK = {"general": 0, "company": 1, PERSONAL: 2}
SOURCES = ("startup", "clear", "compact")
DOCTOR = "run /rigger-core:doctor"
# --part exits with this when it prints nothing on purpose (resume, a skipped agent, an empty part);
# part.sh reads exit 0 with no output as a broken assembler (a file created but never filled).
EXIT_NOTHING = 10
LANGUAGE_DEFAULT = ("the language of Claude Code's `language` setting (the user's language when it is "
                    "unset)")
TALK_DEFAULTS = {"reply_language": LANGUAGE_DEFAULT, "reply_lines": "5", "report_lines": "15"}
DUPLICATE = "rigger: rule id {id} in {a} and {b}; kept {a}"
OVERRIDE = "rigger: {file} replaces rule {id}"
STALE = "stale override {id} in {file}: {lower} has no such id, so both rules print"
STALE_NOTICE = ("rigger: stale override {items}: the lower rules file has no such id, so both rules print "
                "(run /rigger-core:doctor)")
STALE_SHOWN = 3  # ids the session notice names before "+N more"
SECOND_TABLE_NOTICE = "rigger: second trigger table in {where} not shown; the first one holds every row"
SLOTS_ID = "slots.slots"
# Names the Bash tool: the PowerShell tool finds no `sh` to run it.
COMMAND_LINE = ("Run a command slot with the Bash tool: `sh {py} {tool} <slot> --session {session} "
                "--base <base revision>`")
NO_SESSION = "<session id>"
EXPECTS = ("rigger: this project expects {name}, which is not installed and enabled; "
           "run: claude plugin install {name}")
SNAPSHOT_MISSING = "rigger: snapshot missing; rules read again"
SNAPSHOT_NOT_WRITTEN = "rigger: snapshot not written; compaction will read the rules again"
CRASH = "rigger: rules not assembled: {kind}: {text} (" + DOCTOR + ")"
LOST = "Rigger rules part {index} of {count} not loaded: {reason} (" + DOCTOR + ")"
NOTICES_CAP = 2000  # bytes of notices a session or subagent gets; --render prints them all (M4)
MORE_NOTICES = "rigger: {count} more notices not shown; assemble.py --render prints them all"
LEFT_OUT = "rules_extra: left out over the hook cap: {names}"
CANNOT_READ = "rules_extra: cannot read {name}"
_CONTROL = bytes(range(0, 9)) + bytes(range(11, 32))  # rules_extra.sh: tr -d '\000-\010\013-\037'
_SLOT_PLACEHOLDER = re.compile(r"\{\{slot:([^{}\s]+)\}\}")
_OMIT = re.compile(r"omitClaudeMd:[ \t]*true[ \t]*")
_DIGITS = re.compile(r"[0-9]+")
_ANY_PLACEHOLDER = re.compile(r"\{\{[^{}\s]*\}\}")


@dataclass
class Inputs:
    config_dir: Path
    project_dir: Path
    environ: Mapping[str, str]
    self_root: Path
    session_id: str = ""  # from the hook input or --session-id; only the ## Slots command line uses it


@dataclass
class Assembly:
    blocks: List[Block]
    notices: List[str]
    sections: List[dict]
    rows: List[TriggerRow]
    resolved: Optional[Resolved]
    discovery: Discovery
    skipped: bool = False
    slot_rows: List[slots.Row] = field(default_factory=list)
    trusted: FrozenSet[str] = frozenset()
    stale: List[Tuple[str, str, str]] = field(default_factory=list)  # (section id, file, STALE line), D94
    shown: List[Tuple[TriggerRow, List[str]]] = field(default_factory=list)  # the trigger rows the table printed


@dataclass
class _Entry:
    id: str
    layer: str
    module: Optional[Module]  # None for personal text
    file: str
    text: bytes
    audience: str
    heading: Optional[str]
    requires: Tuple[str, ...] = ()
    owner: Optional[Module] = None  # whose root line the text prints under (D3)
    empty: bool = False
    line: bool = False  # a rules_extra line (cannot read, left out), not a section
    generated: bool = False  # ## Slots: printed as built, and no later layer may replace it (D36)

    @property
    def personal(self) -> bool:
        return self.layer == PERSONAL

    @property
    def label(self) -> str:
        return self.module.name if self.module is not None else self.file


# --- helpers -------------------------------------------------------------------------------------

def _json_body(data: bytes) -> bytes:
    """The bytes a JSON string holds for data, without the quotes."""
    return json.dumps(data.decode("utf-8", "replace"), ensure_ascii=False)[1:-1].encode("utf-8")


def _identity(data: bytes) -> bytes:
    return data


def wrap(body: bytes) -> bytes:
    """The SubagentStart JSON wrapper around a main-format body."""
    text = body.decode("utf-8", "replace")
    payload = {"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": text}}
    return (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _this_os() -> str:
    if os.name == "nt":
        return "windows"
    return "macos" if sys.platform == "darwin" else "linux"


def _requires_met(requires: Iterable[str], slots: dict, enabled: Iterable[str]) -> bool:
    for item in requires:
        kind, _, rest = item.partition(":")
        if kind == "os" and rest != _this_os():
            return False
        if kind == "plugin" and rest not in enabled:
            return False
        if kind == "slot":
            node = slots
            for key in rest.split("."):
                node = node.get(key) if isinstance(node, dict) else None
            if not isinstance(node, dict):
                return False
    return True


def _stem(file: str) -> str:
    name = file.rsplit("/", 1)[-1]
    return name[:-3] if name.endswith(".md") else name.rsplit(".", 1)[0]


# file stem -> (the first lower file with that stem, every id the lower layers have under it)
_Lower = Dict[str, Tuple[str, Set[str]]]


def _note_lower(lower: _Lower, stem: str, where: str, section_id: str) -> None:
    lower.setdefault(stem, (where, set()))[1].add(section_id)


def stale_override(layer: str, stem: str, section_id: str, where: str, lower: _Lower) -> Optional[str]:
    """D94: a company section in a file whose stem the general layer has, under an id it lacks, is appended
    instead of replacing anything, so the session prints both rules. The personal layer adds sections by design."""
    if LAYER_RANK[layer] == 0:
        return None
    known = lower.get(stem)
    if known is None or section_id in known[1]:
        return None
    return STALE.format(id=section_id, file=where, lower=known[0])


def _empty_body(text: bytes) -> bool:
    return not text.split(b"\n", 1)[-1].strip() if b"\n" in text else True


def _usable_dir(value) -> Optional[Path]:
    """A directory path from hook input or the environment: a string with no NUL that encodes."""
    if not isinstance(value, str) or not value or "\x00" in value:
        return None
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return None
    path = Path(value)
    return path if path.is_absolute() else None


# --- options (spec section 9.6, S2 branch A) -----------------------------------------------------

def _option(value, kind) -> Optional[str]:
    if kind == "number" and isinstance(value, int) and not isinstance(value, bool):
        text = str(value)
    elif isinstance(value, str):
        text = value
    else:
        return None
    if any(unicodedata.category(ch) in UNSAFE for ch in text):
        return None
    return text


def _talk(values: Dict[str, str]) -> Dict[str, str]:
    """talk_start.sh's fallbacks: an empty language, and a number that is not a positive integer."""
    result = dict(values)
    if not result.get("reply_language"):
        result["reply_language"] = TALK_DEFAULTS["reply_language"]
    for key in ("reply_lines", "report_lines"):
        value = result.get(key) or ""
        if not _DIGITS.fullmatch(value) or value == "0":
            result[key] = TALK_DEFAULTS[key]
    return result


def _user_config(root: Path) -> dict:
    try:
        plugin = _read_json(root / ".claude-plugin" / "plugin.json")
    except _Unreadable:
        return {}
    schema = plugin.get("userConfig") if isinstance(plugin, dict) else None
    return schema if isinstance(schema, dict) else {}


def read_options(config_dir: Optional[Path], modules: List[Module]) -> Dict[str, Dict[str, str]]:
    """Option values per module: user settings.json pluginConfigs, else the plugin.json default.

    Read-only and silent: discover() already reports an unreadable settings.json.
    """
    configs = None
    if config_dir is not None:
        try:
            settings = _read_json(config_dir / "settings.json")
        except _Unreadable:  # _read_json maps a NUL in the path to _Unreadable too
            settings = None
        configs = settings.get("pluginConfigs") if isinstance(settings, dict) else None
    values = {}  # type: Dict[str, Dict[str, str]]
    for module in modules:
        if module.origin == PERSONAL:
            continue
        schema = _user_config(module.root)
        if not schema and module.name != TALK:
            continue
        entry = configs.get("%s@%s" % (module.name, module.marketplace or INLINE)) if isinstance(configs, dict) else None
        options = entry.get("options") if isinstance(entry, dict) else None
        options = options if isinstance(options, dict) else {}
        own = {}
        for name, spec in schema.items():
            if not isinstance(name, str) or not isinstance(spec, dict):
                continue
            kind = spec.get("type")
            value = _option(options.get(name), kind)
            if value is None:
                value = _option(spec.get("default"), kind)
            own[name] = "" if value is None else value
        values[module.name] = _talk(own) if module.name == TALK else own
    return values


# --- subagents without rules (spec section 9.5) ---------------------------------------------------

def _omits(path: Path) -> bool:
    try:
        lines = path.read_bytes().decode("utf-8", "replace").splitlines()
    except OSError:
        return False
    if not lines or lines[0].strip() != "---":
        return False
    for line in lines[1:]:
        if line.strip() == "---":
            return False
        if _OMIT.fullmatch(line.strip()):
            return True
    return False


def skip_set(modules: List[Module]) -> Set[str]:
    """Agent types that get no rules: built-ins, omitClaudeMd agents and manifest "none" entries."""
    names = set(BUILT_IN_SKIPS)
    for module in modules:
        if module.origin == PERSONAL:
            continue
        names.update(name for name, rules in module.subagents.items() if rules == "none")
        try:
            agents = sorted((module.root / "agents").glob("*.md"))
        except OSError:
            agents = []
        names.update("%s:%s" % (module.name, path.stem) for path in agents if _omits(path))
    return names


# --- the personal layer (D4) ----------------------------------------------------------------------

def _personal_entries(personal: Module, subagent: bool) -> Tuple[List[Tuple[str, bytes]], List[_Entry]]:
    """(kept files, extra lines) as rules_extra.sh reads them: byte order, filter, one 9,000 budget."""
    folder = personal.root / PERSONAL_DIR
    try:
        names = [name for name in os.listdir(str(folder)) if name.endswith(".md") and not name.startswith(".")]
    except OSError:
        return [], []
    names.sort(key=lambda name: name.encode("utf-8", "surrogateescape"))
    encode = _json_body if subagent else _identity
    kept = []  # type: List[Tuple[str, bytes]]
    lines = []  # type: List[_Entry]
    left = []  # type: List[str]
    size = 0
    for name in names:
        if subagent and name.endswith("-main.md"):
            continue
        if left:
            left.append(name)
            continue
        path = folder / name
        try:
            data = path.read_bytes() if path.is_file() else None
        except OSError:
            data = None
        if data is None:
            piece = (CANNOT_READ.format(name=name) + "\n").encode("utf-8", "surrogateescape")
            size += len(encode(piece))
            lines.append(_Entry("%s/%s" % (PERSONAL_DIR, name), PERSONAL, None, "%s/%s" % (PERSONAL_DIR, name), piece,
                                "both", None, line=True))
            kept.append((name, b""))
            continue
        text = data.translate(None, _CONTROL).rstrip(b"\n")
        if not text:
            continue
        piece = text + b"\n"
        if size + len(encode(piece)) > PERSONAL_CAP:
            left = [name]
            continue
        size += len(encode(piece))
        kept.append((name, piece))
    if left:
        line = (LEFT_OUT.format(names=", ".join(left)) + "\n").encode("utf-8", "surrogateescape")
        lines.append(_Entry("rules.d._left_out", PERSONAL, None, PERSONAL_DIR, line, "both", None, line=True))
    return kept, lines


# --- assembly ------------------------------------------------------------------------------------

def _personal_config(inputs: Inputs) -> Path:
    return inputs.config_dir / "rigger" / "config.json"


def _sh_word(text: str) -> str:
    """text as one POSIX shell word: single quotes, each quote in it closed, escaped and reopened."""
    return "'" + text.replace("'", "'\\''") + "'"


def _command_line(core: Module, session_id: str) -> str:
    root = root_text(core.root)
    session = session_id if snapshot.SESSION_ID.fullmatch(session_id) else NO_SESSION
    return COMMAND_LINE.format(py=_sh_word(root + "/bin/py.sh"), tool=_sh_word(root + "/tools/slot-run/slot_run.py"),
                               session=session)


def _table_inputs(resolved: Resolved, modules: List[Module], rows: List[TriggerRow], targets: dict,
                  enabled: FrozenSet[str]) -> Tuple[Dict[str, str], Dict[str, TriggerRow]]:
    """Each config row's level, and the module or level-1 row it replaced: what the table fit drops and restores.

    The merge has already overwritten a replaced level-1 row, so it is read again from level 1's own data.
    """
    sources = {}  # type: Dict[str, str]  render.DROP_ORDER picks the levels that may leave the table
    for row in rows:
        source = resolved.sources.get(("triggers", row.id, "before"))
        if source:
            sources[row.id] = source
    level_one = resolved.levels[0][1] if resolved.levels else {}
    base = {row.id: row for row in collect_rows(modules, level_one) if _requires_met(row.requires, targets, enabled)}
    return sources, {row_id: base[row_id] for row_id in sources if row_id in base}


def _config(inputs: Inputs, discovery: Discovery, modules: List[Module]) -> Tuple[Resolved, List[str]]:
    core = next((m for m in modules if m.name == CORE), None)
    paths = {1: defaults_path(core.root if core is not None else inputs.self_root),
             3: _personal_config(inputs),
             4: inputs.project_dir / ".claude" / "rigger.json"}
    notices = []
    levels = {}
    for level, path in paths.items():
        try:
            levels[level], found = load_level(path, level)
        except ValueError as error:
            levels[level], found = {}, ["rigger: config %s ignored: %s" % (_shown(path, 300), _shown(error))]
        notices.extend(found)
    company = [(m.name, m.config) for m in modules if m.layer == "company" and isinstance(m.config, dict)]
    resolved = resolve(levels[1], company, levels[3], levels[4], {k: str(v) for k, v in paths.items()})
    return resolved, notices + resolved.notices


def _place(entries: List[_Entry], index: Dict[str, int], entry: _Entry, notices: List[str]) -> None:
    at = index.get(entry.id)
    if at is None:
        index[entry.id] = len(entries)
        entry.owner = entry.module
        entries.append(entry)
        return
    old = entries[at]
    if entry.personal and old.personal:
        # rules_extra.sh printed rules.d whole (D4): a repeated id is appended under a key of its own.
        number = 2
        while "%s#%d" % (entry.id, number) in index:
            number += 1
        entry.id = "%s#%d" % (entry.id, number)
        index[entry.id] = len(entries)
        entries.append(entry)
        return
    if old.generated or LAYER_RANK[old.layer] >= LAYER_RANK[entry.layer]:
        notices.append(DUPLICATE.format(id=entry.id, a=old.label, b=entry.label))
        return
    if entry.personal:
        notices.append(OVERRIDE.format(file=entry.file, id=entry.id))
        if not entry.file.endswith("-main.md"):
            entry.audience = old.audience
    entry.owner = old.owner if entry.personal else entry.module  # D3: personal text keeps the root
    entry.empty = entry.heading is not None and _empty_body(entry.text)
    entries[at] = entry


def assemble(inputs: Inputs, audience: str, agent_type: Optional[str] = None,
             mark_personal: bool = False) -> Assembly:
    discovery = discover(inputs.config_dir, inputs.project_dir, inputs.environ, inputs.self_root)
    modules = [m for m in discovery.modules if m.origin != PERSONAL]
    if audience == "subagent" and agent_type is not None and agent_type in skip_set(modules):
        return Assembly([], [], [], [], None, discovery, skipped=True)
    subagent = audience == "subagent"
    resolved, notices = _config(inputs, discovery, modules)
    effective = resolved.effective
    notices = list(discovery.notices) + notices
    expects = effective.get("expects")
    for name in expects if isinstance(expects, list) else ():
        if name not in discovery.enabled:
            notices.append(EXPECTS.format(name=_shown(name)))
    enabled = discovery.enabled
    # The only reader of slots: the plain merge in `effective` has not been through the trust filter (D33).
    slot_rows, trusted, found = slots.resolve_slots(resolved.levels, modules, enabled, _this_os(),
                                                    str(_personal_config(inputs)))
    # A session shows NOTICES_CAP bytes of notices, and a project file can fill them: the slot lines go first,
    # a project command that will run first of all (D53).
    runs = [line for line in found if line.startswith("rigger: slot ") and " runs the project's command " in line]
    notices = runs + [line for line in found if line not in runs] + notices
    targets = slots.slot_targets(slot_rows)
    core = next((m for m in modules if m.name == CORE), None)

    entries = []  # type: List[_Entry]
    index = {}  # type: Dict[str, int]
    general = {}  # type: _Lower  the general layer, below every company file
    stale = []  # type: List[Tuple[str, str, str]]
    for layer in ("general", "company"):
        for module in modules:
            for rule in module.rules:
                if rule.layer != layer:
                    continue
                try:
                    data = (module.root / rule.file).read_bytes()
                except OSError as error:
                    notices.append("rigger: rules file %s of %s unreadable (%s); skipped"
                                   % (_shown(rule.file), _shown(module.name), _shown(error.strerror or error)))
                    continue
                where = "%s/%s" % (module.name, rule.file)
                for section in split(_stem(rule.file), data):
                    line = stale_override(layer, section.stem, section.id, where, general)
                    if line:
                        stale.append((section.id, where, line))
                    if layer == "general":
                        _note_lower(general, section.stem, where, section.id)
                    _place(entries, index, _Entry(section.id, layer, module, rule.file, section.text, rule.audience,
                                                  section.heading, rule.requires), notices)
            if layer == "general" and module is core:  # D36: ## Slots closes rigger-core's rules
                table = slots.table(slot_rows, _command_line(core, inputs.session_id))
                _place(entries, index, _Entry(SLOTS_ID, layer, core, "", table, "main", "## Slots", generated=True),
                       notices)

    extra = []  # type: List[_Entry]
    personal = next((m for m in discovery.modules if m.origin == PERSONAL), None)
    if personal is not None and any(m.name == RULES_MODULE for m in modules):  # D4
        kept, extra = _personal_entries(personal, subagent)
        for name, piece in kept:  # adds sections by design (rules.d/lessons.md): never a stale override (D1)
            file = "%s/%s" % (PERSONAL_DIR, name)
            if not piece:  # its "cannot read" line goes where the file would have printed (M3)
                line = next(e for e in extra if e.line and e.file == file)
                extra.remove(line)
                entries.append(line)
                continue
            main_only = name.endswith("-main.md")
            for section in split(_stem(name), piece):
                _place(entries, index, _Entry(section.id, PERSONAL, None, file, section.text,
                                              "main" if main_only else "both", section.heading), notices)
    ordered = entries + extra  # the left-out line ends the personal text

    rows = [row for row in collect_rows(modules, effective) if _requires_met(row.requires, targets, enabled)]
    row_sources, replaced = _table_inputs(resolved, modules, rows, targets, enabled)
    seen = []  # type: List[str]  one table per assembly: every later placeholder renders nothing (D38)
    shown = []  # type: List[Tuple[TriggerRow, List[str]]]

    values = read_options(inputs.config_dir, modules)
    drop = {item.strip() for item in re.split(r"[;\n]", inputs.environ.get(DROP, "")) if item.strip()}
    encode = _json_body if subagent else _identity

    def context(module: Module, root: str) -> RenderContext:
        return RenderContext(slots=targets, rows_by_section={}, vars=values, module=module.name, rows=rows,
                             enabled=enabled, table_seen=seen, shown=shown, row_sources=row_sources, replaced=replaced,
                             fits=fits_part(root, encode))

    blocks = []  # type: List[Block]
    sections = []  # type: List[dict]
    for entry in ordered:
        if entry.empty or entry.audience == ("main" if subagent else "subagent"):
            continue
        if entry.personal:
            text = entry.text
            root = "personal" if mark_personal else (root_text(entry.owner.root) if entry.owner else "")
        else:
            if not _requires_met(entry.requires, targets, enabled):
                continue
            root = root_text(entry.owner.root)
            ctx = context(entry.module, root)
            if drop:
                heading = render(entry.heading.encode("utf-8"), ctx)[0].decode("utf-8", "replace").strip() \
                    if entry.heading is not None else None
                if entry.file.rsplit("/", 1)[-1] in drop or entry.id in drop or (heading and heading in drop):
                    continue
            if entry.generated:
                text = entry.text
            else:
                text, unknown = render(entry.text, ctx)
                if SECOND_TABLE in unknown:
                    notices.append(SECOND_TABLE_NOTICE.format(where="%s/%s" % (_shown(entry.module.name),
                                                                              _shown(entry.file, 300))))
        blocks.append((root, text, entry.id))
        if not entry.line:
            sections.append({"id": entry.id, "layer": entry.layer,
                             "module": entry.module.name if entry.module is not None else PERSONAL,
                             "file": entry.file, "audience": entry.audience})
    stale = list(dict.fromkeys(stale))
    if stale:
        notices.append(_stale_notice(stale))
    return Assembly(blocks, notices, sections, rows, resolved, discovery, slot_rows=slot_rows, trusted=trusted,
                    stale=stale, shown=shown)


def _stale_notice(stale: List[Tuple[str, str, str]]) -> str:
    items = ", ".join("%s in %s" % (_shown(section_id), _shown(file, 300)) for section_id, file, _ in stale[:STALE_SHOWN])
    more = len(stale) - STALE_SHOWN
    return STALE_NOTICE.format(items=items + (" +%d more" % more if more > 0 else ""))


def part_bodies(found: Assembly, subagent: bool, count: Optional[int] = None) -> List[bytes]:
    count = count or (SUBAGENT_PARTS if subagent else SESSION_PARTS)
    if found.skipped:
        return [b""] * count
    blocks = list(found.blocks)
    if found.notices:
        blocks.insert(0, ("", _notice_text(found.notices), "_notices"))
    if subagent:
        return pack(blocks, PART_CAP, count, _json_body)[0]
    # Room in part 1 for the longest line only part 1 may add after packing (M1).
    reserve = max(len(SNAPSHOT_MISSING), len(SNAPSHOT_NOT_WRITTEN)) + 1
    return pack(blocks, PART_CAP, count, _identity, PART_CAP - reserve)[0]


def _notice_text(notices: List[str]) -> bytes:
    """The notices a hook part prints: those that fit in NOTICES_CAP bytes, then one line counting the rest."""
    lines = [(line + "\n").encode("utf-8", "replace") for line in notices]
    kept, size = [], 0
    for line in lines:
        if size + len(line) > NOTICES_CAP:
            break
        kept.append(line)
        size += len(line)
    if len(kept) < len(lines):
        kept.append((MORE_NOTICES.format(count=len(lines) - len(kept)) + "\n").encode("utf-8"))
    return b"".join(kept)


def whole_text(found: Assembly) -> bytes:
    if found.skipped:
        return b""
    blocks = list(found.blocks)
    if found.notices:
        blocks.insert(0, ("", "".join(line + "\n" for line in found.notices).encode("utf-8", "replace"), "_notices"))
    return pack(blocks, 1 << 40, 1, _identity)[0][0]


# --- the snapshot (spec section 9.4) --------------------------------------------------------------

def _snapshot_data(inputs: Inputs) -> Tuple[dict, List[bytes]]:
    main = assemble(inputs, "main")
    sub = assemble(inputs, "subagent")
    resolved = main.resolved
    modules = [m for m in main.discovery.modules]
    return {
        "format": snapshot.SNAPSHOT_FORMAT,
        "parts": {"main": [b.decode("utf-8", "surrogateescape") for b in part_bodies(main, False)],
                  "subagent": [b.decode("utf-8", "surrogateescape") for b in part_bodies(sub, True)]},
        "modules": [{"name": m.name, "root": root_text(m.root), "origin": m.origin, "marketplace": m.marketplace,
                     "version": _version(m.root)} for m in modules],
        # Slots as resolved, never the plain merge: a value the trust filter dropped is not stored (fail closed).
        "config": {"effective": dict(resolved.effective, slots=slots.slot_targets(main.slot_rows)),
                   "sources": [[list(path), source] for path, source in sorted(resolved.sources.items())
                               if path[0] != "slots"]},
        "sections": main.sections,
        "rows": [{"id": r.id, "before": r.before, "load": list(r.load), "section": r.section,
                  "requires": list(r.requires)} for r in main.rows],
        # The skills the printed table shows per row (skill_gate.py reads them): `rows` also holds what it dropped.
        "gates": {row.id: entries for row, entries in main.shown},
        "slots": slots.as_snapshot(main.slot_rows, main.trusted),
        "notices": main.notices,
        "skip": sorted(skip_set(modules)),
    }, part_bodies(main, False)


def _version(root: Path) -> Optional[str]:
    try:
        plugin = _read_json(root / ".claude-plugin" / "plugin.json")
    except _Unreadable:
        return None
    version = plugin.get("version") if isinstance(plugin, dict) else None
    return version if isinstance(version, str) else None


def _stored_parts(data: Optional[dict], audience: str, count: int) -> Optional[List[bytes]]:
    parts = data.get("parts") if isinstance(data, dict) else None
    bodies = parts.get(audience) if isinstance(parts, dict) else None
    if not isinstance(bodies, list) or len(bodies) != count or not all(isinstance(b, str) for b in bodies):
        return None
    try:
        return [b.encode("utf-8", "surrogateescape") for b in bodies]
    except UnicodeEncodeError:
        return None


# --- modes ---------------------------------------------------------------------------------------

def _inputs(environ: Mapping[str, str], hook: dict) -> Inputs:
    value = environ.get("CLAUDE_CONFIG_DIR", "")
    config_dir = Path(value) if value else Path.home() / ".claude"
    project = _usable_dir(hook.get("cwd")) or _usable_dir(environ.get("CLAUDE_PROJECT_DIR")) or Path(os.getcwd())
    plugin_root = environ.get("CLAUDE_PLUGIN_ROOT", "")
    self_root = Path(plugin_root) if plugin_root else HERE.parent.parent
    return Inputs(config_dir=config_dir, project_dir=project, environ=environ, self_root=self_root,
                  session_id=_text(hook, "session_id") or "")


def _hook(data: bytes) -> dict:
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _text(hook: dict, key: str) -> Optional[str]:
    value = hook.get(key)
    return value if isinstance(value, str) else None


def _session_part(inputs: Inputs, hook: dict, index: int) -> bytes:
    source = _text(hook, "source")
    if "source" in hook and source not in SOURCES:
        return b""
    session = _text(hook, "session_id") or ""
    late = []  # type: List[str]
    bodies = None
    if source == "compact":
        bodies = _stored_parts(snapshot.read_snapshot(inputs.config_dir, session), "main", SESSION_PARTS)
        if bodies is None:
            late.append(SNAPSHOT_MISSING)
    if bodies is None:
        writes = index == 1 and source in SOURCES and snapshot.snapshot_path(inputs.config_dir, session) is not None
        if writes:
            data, bodies = _snapshot_data(inputs)
            if snapshot.write_snapshot(inputs.config_dir, session, data) is None and source != "compact":
                late.append(SNAPSHOT_NOT_WRITTEN)
            if source in ("startup", "clear"):
                snapshot.cleanup(inputs.config_dir, time.time())
        else:
            bodies = part_bodies(assemble(inputs, "main"), False)
    body = bodies[index - 1]
    if index == 1 and late:
        body = "".join(line + "\n" for line in late).encode("utf-8") + body
    return body


def _stored_skip(data: Optional[dict]) -> Optional[Set[str]]:
    """The agent types a snapshot says get no rules, built-ins included; None when it holds no usable list."""
    skip = data.get("skip") if isinstance(data, dict) else None
    if not isinstance(skip, list) or not all(isinstance(s, str) for s in skip):
        return None
    return set(skip) | set(BUILT_IN_SKIPS)


def _subagent_part(inputs: Inputs, hook: dict, index: int) -> bytes:
    agent = _text(hook, "agent_type")
    stored = snapshot.read_snapshot(inputs.config_dir, _text(hook, "session_id") or "")
    bodies = _stored_parts(stored, "subagent", SUBAGENT_PARTS)
    skip = _stored_skip(stored)
    if bodies is not None and skip is not None:
        if agent in skip:
            return b""
    else:
        bodies = part_bodies(assemble(inputs, "subagent", agent), True)
    body = bodies[index - 1]
    return wrap(body) if body else b""


def _option_value(argv: List[str], name: str) -> Optional[str]:
    if name not in argv:
        return None
    at = argv.index(name)
    if at + 1 >= len(argv):
        raise ValueError("%s needs a value" % name)
    return argv[at + 1]


def _render(argv: List[str], environ: Mapping[str, str]) -> bytes:
    subagent = "--subagent" in argv
    source = _option_value(argv, "--source")
    session = _option_value(argv, "--session-id") or ""
    hook = {"cwd": None, "session_id": session}
    inputs = _inputs(environ, hook)
    if source is not None and source not in SOURCES:
        return b""
    audience = "subagent" if subagent else "main"
    agent = _option_value(argv, "--agent-type")
    if source == "compact" or subagent:
        count = SUBAGENT_PARTS if subagent else SESSION_PARTS
        data = snapshot.read_snapshot(inputs.config_dir, session)
        stored = _stored_parts(data, audience, count)
        skip = _stored_skip(data) if subagent else set()
        if stored is not None and skip is not None:
            return b"" if agent in skip else b"".join(stored)  # as _subagent_part decides
    return whole_text(assemble(inputs, audience, agent, mark_personal="--mark-personal" in argv))


def _distance(a: str, b: str) -> int:
    """Levenshtein distance."""
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (ca != cb))
    return row[-1]


def _closest(section_id: str, candidates: List[str]) -> Optional[str]:
    """The candidate id whose slug is nearest by edit distance; the first one on a tie (D22)."""
    wanted = section_id.split(".", 1)[-1]
    best = None  # type: Optional[Tuple[int, int, str]]
    for order, candidate in enumerate(candidates):
        key = (_distance(wanted, candidate.split(".", 1)[-1]), order, candidate)
        best = key if best is None or key < best else best
    return best[2] if best else None


def _marketplace_of(root: Path) -> str:
    try:
        listing = _read_json(root.parent.parent / ".claude-plugin" / "marketplace.json")
    except _Unreadable:
        return INLINE
    name = listing.get("name") if isinstance(listing, dict) else None
    return name if isinstance(name, str) and name else INLINE


def check(module_dirs: List[Path], self_root: Path) -> Tuple[List[str], List[str], int, int]:
    """(findings, info lines, modules read, rules files read) for spec section 8.4."""
    findings = []  # type: List[str]
    modules = []  # type: List[Module]
    for root in module_dirs:
        try:
            modules.append(load_manifest(root, _marketplace_of(root), "check"))
        except ManifestError as error:
            findings.append("module %s skipped: %s" % (_shown(root.name), _shown(error, 300)))
    modules.sort(key=lambda m: m.name != CORE)
    core = next((m for m in modules if m.name == CORE), None)
    l1, notices = load_level(defaults_path(core.root if core is not None else self_root), 1)
    findings.extend(notices)
    effective = resolve(l1, [], {}, {}, {}).effective
    defaults = effective.get("slots") if isinstance(effective.get("slots"), dict) else {}
    rows = collect_rows(modules, effective)
    values = read_options(None, modules)
    names = {m.name: m for m in modules}
    external = set()
    for path, entry in slots.flatten(defaults).items():
        if path not in SLOT_PATHS or entry is None:
            continue
        target = entry.get("target") if isinstance(entry, dict) else None
        plugin = target.partition(":")[0] if isinstance(target, str) and ":" in target else None
        enabled = frozenset(names)
        if plugin and plugin not in names:  # a plugin outside the checked set is external (D18)
            external.add(plugin)
            enabled = enabled | {plugin}
        problem = slots.entry_problem(path, entry, modules, enabled)
        if problem:
            findings.append("slot %s: %s" % (path, problem))
    tables = []  # type: List[str]  modules whose {{triggers:…}} printed the one table
    files = 0
    seen = {}  # type: Dict[str, Tuple[str, str]]  id -> (layer, module)
    general_stems = {}  # type: Dict[str, List[str]]  file stem -> general section ids, in file order
    lower = {}  # type: _Lower  the general layer, below every company file
    for layer in ("general", "company"):
        for module in modules:
            for rule in module.rules:
                if rule.layer != layer:
                    continue
                files += 1
                where = "%s/%s" % (module.name, rule.file)
                if layer == "general":
                    general_stems.setdefault(_stem(rule.file), [])
                data = (module.root / rule.file).read_bytes()
                ctx = RenderContext(slots=defaults, rows_by_section={}, vars=values, module=module.name, rows=rows,
                                    table_seen=tables)
                for section in split(_stem(rule.file), data):
                    if section.heading is not None and not slug(section.heading):
                        findings.append("empty heading slug in %s:%d" % (where, section.line))
                    before = seen.get(section.id)
                    stale = stale_override(layer, section.stem, section.id, where, lower) if before is None else None
                    if before is not None and before[0] == layer:
                        findings.append("duplicate rule id %s in %s and %s" % (section.id, before[1], module.name))
                    elif stale:
                        nearest = _closest(section.id, general_stems.get(_stem(rule.file), []))
                        findings.append(stale + ("; closest general id %s" % nearest if nearest else ""))
                    elif before is None and layer == "company" and (
                            section.heading is not None and _empty_body(section.text)):
                        line = "orphan override %s in %s: no lower section has that id" % (section.id, where)
                        nearest = _closest(section.id, general_stems.get(_stem(rule.file), []))
                        findings.append(line + ("; closest general id %s" % nearest if nearest else ""))
                    if layer == "general" and section.id not in general_stems[_stem(rule.file)]:
                        general_stems[_stem(rule.file)].append(section.id)
                    if layer == "general":
                        _note_lower(lower, section.stem, where, section.id)
                    if before is None or before[0] != layer:
                        seen[section.id] = (layer, module.name)
                    text, unknown = render(section.text, ctx)
                    for placeholder in dict.fromkeys(unknown):
                        if placeholder == SECOND_TABLE:
                            findings.append("second trigger table in %s" % where)
                        else:
                            findings.append("unknown placeholder %s in %s" % (placeholder, where))
                    for path in dict.fromkeys(_SLOT_PLACEHOLDER.findall(section.text.decode("utf-8", "replace"))):
                        target = _slot_target(defaults, path)
                        if target is not None and target.partition(":")[0] not in names:  # D37
                            findings.append("{{slot:%s}} in %s names a slot an absent plugin fills" % (path, where))
                    if len(text) > PART_CAP:
                        findings.append("section %s in %s is over %d bytes" % (section.id, where, PART_CAP))
    for row in rows:
        if "slot:process.tdd" in row.load and "slot:testing" not in row.load[:row.load.index("slot:process.tdd")]:
            findings.append("trigger %s loads process.tdd without testing before it" % row.id)  # D47
        for entry in row.load:
            target = _slot_target(defaults, entry[len("slot:"):]) if entry.startswith("slot:") else entry
            plugin, _, skill = (target or "").partition(":")
            if not plugin or not skill:
                findings.append("trigger %s load %s resolves to nothing" % (row.id, entry))
            elif plugin not in names:
                external.add(plugin)
            elif not (names[plugin].root / "skills" / skill / "SKILL.md").is_file():
                findings.append("trigger %s load %s resolves to nothing" % (row.id, entry))
    if files == 0:
        findings.append("0 rules files read")
    return findings, ["# external: %s" % name for name in sorted(external)], len(modules), files


def _same_plugin(root: Path, name: object) -> bool:
    try:
        other = _read_json(root / "rigger-module.json")
    except _Unreadable:
        return False
    return name is not None and isinstance(other, dict) and other.get("name") == name


def _module_name(root: Path) -> object:
    try:
        data = _read_json(root / "rigger-module.json")
    except _Unreadable:
        return None
    return data.get("name") if isinstance(data, dict) else None


def _check(argv: List[str], environ: Mapping[str, str]) -> Tuple[int, bytes]:
    inputs = _inputs(environ, {})
    if "--modules" in argv:
        dirs = [Path(arg) for arg in argv[argv.index("--modules") + 1:] if not arg.startswith("--")]
    else:
        dirs = sorted(path.parent for path in inputs.self_root.parent.glob("*/rigger-module.json"))
        try:
            own = _read_json(inputs.self_root / "rigger-module.json")
        except _Unreadable:
            own = None
        name = own.get("name") if isinstance(own, dict) else None
        # In an installed cache the siblings are other versions of this plugin: only the running one is checked.
        dirs = [d for d in dirs if d == inputs.self_root or not _same_plugin(d, name)]
        # D94: the modules a session reads too (RIGGER_MODULE_DIRS, the installed list); a sibling keeps its name.
        names = {_module_name(d) for d in dirs}
        for module in discover(inputs.config_dir, inputs.project_dir, environ, inputs.self_root).modules:
            if module.origin != PERSONAL and module.name not in names:
                names.add(module.name)
                dirs.append(module.root)
    findings, info, count, files = check(dirs, inputs.self_root)
    lines = info + findings
    if not findings:
        lines.append("# check: modules %d, rules files %d, findings 0" % (count, files))
    if "--modules" not in argv and count == 1:
        lines.append("# note: only this plugin was found next to itself; pass --modules <dir>... to check the others")
    return (1 if findings else 0), "".join(line + "\n" for line in lines).encode("utf-8", "replace")


_FIX_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")  # a name a FIX line may carry into a pasted shell command
_FIX_TARGET = re.compile(r"[a-z0-9][a-z0-9-]*@[a-z0-9][a-z0-9-]*")  # <plugin>@<marketplace> of the same shape
_TABLE_HEAD = re.compile(r"\|\s*Before\s*\|\s*Skill\s*\|")
_SKILL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*:[A-Za-z0-9][A-Za-z0-9._-]*")
TABLE_JSON_MAX = 1500

# One doctor row: (name, status, detail, FIX command or None).
_Row = Tuple[str, str, str, Optional[str]]


def _empty_reason(row: slots.Row, level_one: dict, modules: List[Module], enabled: FrozenSet[str]) -> str:
    if row.kind == "hook" and isinstance(row.target, str):
        target = _shown(row.target)
        return "%s does not fill it" % target if row.target in enabled else "plugin %s is not enabled" % target
    if row.source != "default":
        return "%s config leaves it empty" % _shown(row.source)
    if row.kind == "hook":
        return "no default"
    entry = level_one.get(row.path)
    problem = slots.entry_problem(row.path, entry, modules, enabled) if entry is not None else None
    return _shown(problem, 300) if problem else "no default"


SHELLWISE = "rigger-shellwise"
UNGUARDED = "; commands run unguarded"


def _shellwise_state(config_dir: Path) -> Tuple[str, str]:
    """(status, text) from the shellwise installer's status.json (design section 1), found in its plugin data
    folder (plugins/data/rigger-shellwise-<marketplace>/shellwise/) under the config dir; a state it cannot
    read is a WARN, never OK."""
    data = str(config_dir / "plugins" / "data")
    hits = sorted(glob.glob(os.path.join(glob.escape(data), SHELLWISE + "-*", "shellwise", "status.json")))
    if len(hits) > 1:
        return "WARN", "state unknown: %d %s-* data folders hold a status.json%s" % (len(hits), SHELLWISE, UNGUARDED)
    if not hits:
        return "WARN", "state missing: no shellwise status.json" + UNGUARDED
    row = _json_or_none(Path(hits[0]))
    row = row if isinstance(row, dict) else {}
    state, version, reason = row.get("state"), _shown(row.get("version")), _shown(row.get("reason"), 300)
    if state in ("ready", "override"):
        try:  # `current` (one line, the binary's path) is what the launcher runs
            binary = (Path(hits[0]).parent / "current").read_bytes().decode("utf-8", "replace").strip()
        except OSError:
            binary = ""
        if not binary or not os.path.isfile(binary):
            return "WARN", "state %s, v%s: binary missing%s" % (state, version, UNGUARDED)
        return "OK", "state %s, v%s" % (state, version)
    if state == "downloading":
        return "INFO", "state downloading, v%s%s" % (version, UNGUARDED)
    if state in ("failed", "no-asset"):
        return "WARN", "state %s, v%s: %s%s" % (state, version, reason, UNGUARDED)
    return "WARN", "state unknown: status.json holds no known state" + UNGUARDED


def _slot_rows(found: Assembly, modules: List[Module], own: Set[str], config_dir: Path) -> List[_Row]:
    """One `slot` row per slot of the session, and `slot-checker` for a filled shell-guard (Task 18); the
    shellwise filler's row also names its installer state."""
    enabled = found.discovery.enabled
    level_one = found.resolved.levels[0][1] if found.resolved is not None and found.resolved.levels else {}
    l1_slots = level_one.get("slots") if isinstance(level_one.get("slots"), dict) else {}
    level_one = slots.flatten(l1_slots)
    rows = []  # type: List[_Row]
    for row in found.slot_rows:
        name = "slot " + row.path
        fillers = [_shown(filler) for filler in row.fillers]
        expected = row.kind == "hook" and row.source != "default" and isinstance(row.target, str) \
            and row.target not in enabled
        install = slots.install_plugin(row.path, level_one.get(row.path), modules, enabled) \
            if not row.filled and row.source == "default" else None
        if len(fillers) > 1:
            last = row.fillers[-1]
            own.update(n for n in found.notices if n.startswith("rigger: slot %s is filled by " % row.path))
            rows.append((name, "WARN", "filled by %s and %s" % (", ".join(fillers[:-1]), fillers[-1]),
                         "claude plugin disable " + last if _FIX_NAME.fullmatch(last) else None))
        elif expected:
            own.update(n for n in found.notices if n.startswith("rigger: slot %s: expected " % row.path))
            rows.append((name, "MISSING", "expected %s is not enabled" % _shown(row.target),
                         "claude plugin install " + row.target if _FIX_NAME.fullmatch(row.target) else None))
        elif row.filled and row.kind == "hook" and row.path == "shell-guard" and row.fillers == (SHELLWISE,):
            status, state = _shellwise_state(config_dir)
            rows.append((name, status, "%s; %s" % (slots._target_cell(row), state), None))
        elif row.filled and row.kind == "hook":
            rows.append((name, "OK", slots._target_cell(row), None))
        elif row.filled:
            rows.append((name, "OK", "%s (%s)" % (slots._target_cell(row), _shown(row.source)), None))
        elif install is not None:
            # D57: the session's install line has this row of its own; the FIX is that line's command.
            own.update(n for n in found.notices if n.startswith("rigger: slot %s is empty: install " % row.path))
            command = slots.install_command(install, modules)
            rows.append((name, "MISSING", "empty: " + _empty_reason(row, level_one, modules, enabled),
                         command if _FIX_TARGET.fullmatch(command.rpartition(" ")[2]) else None))
        else:
            rows.append((name, "INFO", "empty: " + _empty_reason(row, level_one, modules, enabled), None))
        if row.path == "shell-guard" and row.filled:
            by_name = {m.name: m for m in modules}
            checkers = [(by_name[f], by_name[f].provides.get("shell-guard", {}).get("rule_checker"))
                        for f in row.fillers if f in by_name]
            checkers = [(m, c) for m, c in checkers if isinstance(c, str)]
            if checkers:
                module, checker = checkers[0]
                rows.append(("slot-checker shell-guard", "OK", _shown(root_text(module.root) + "/" + checker, 300),
                             None))
            else:
                rows.append(("slot-checker shell-guard", "INFO",
                             "no checker: live:<rule> lessons are reported as no checker", None))
    return rows


def _order_rows(found: Assembly) -> List[_Row]:
    """A config trigger row that loads process.tdd without testing before it (D47)."""
    rows = []  # type: List[_Row]
    for row in found.rows:
        if found.resolved is None or ("triggers", row.id, "before") not in found.resolved.sources:
            continue
        if "slot:process.tdd" in row.load and "slot:testing" not in row.load[:row.load.index("slot:process.tdd")]:
            rows.append(("slot-order " + _shown(row.id), "WARN", "loads process.tdd without testing before it", None))
    return rows


def _table_rows(text: str) -> List[Tuple[str, List[str]]]:
    """(before, load) for each body row of every `| Before | Skill |` table in a rules.d file."""
    found = []
    inside = False
    for line in text.splitlines():
        line = line.strip()
        if _TABLE_HEAD.fullmatch(line):
            inside = True
        elif not inside or not line.startswith("|"):
            inside = False
        else:  # the |---|---| line holds no skill name and is skipped as an empty row
            before, _, skill = line.strip("|").partition("|")
            # Split first: findall over a long cell with no colon rescans the rest of it at every position.
            load = [word for word in re.split(r"[\s`,;()]+", skill) if _SKILL_NAME.fullmatch(word)]
            if before.strip() and load:
                found.append((before.strip(), load))
    return found


def _json_or_none(path: Path):
    try:
        return _read_json(path)
    except _Unreadable:
        return None


def _dependency_rows(inputs: Inputs) -> List[_Row]:
    """D96: one row per dependency of each enabled, installed plugin. Static: it sees a dependency that is missing
    or not enabled, never whether the session loaded the plugin."""
    flags = _enabled_flags(inputs.config_dir, inputs.project_dir, [])
    data = _json_or_none(inputs.config_dir / INSTALLED)
    plugins = data.get("plugins") if isinstance(data, dict) else None
    plugins = plugins if isinstance(plugins, dict) else {}
    known = _json_or_none(inputs.config_dir / KNOWN)
    known = known if isinstance(known, dict) else {}

    def installed(key: str) -> bool:
        entries = plugins.get(key)
        return isinstance(entries, list) and any(
            isinstance(e, dict) and isinstance(e.get("installPath"), str) and e["installPath"] for e in entries)

    def present(key: str) -> bool:
        return flags.get(key) is True and installed(key)

    def allows(market: str, other: str) -> bool:
        entry = known.get(market)
        source = entry.get("source") if isinstance(entry, dict) and isinstance(entry.get("source"), dict) else {}
        folder = (entry.get("installLocation") if isinstance(entry, dict) else None) or source.get("path")
        listing = _json_or_none(Path(folder) / LISTING) if isinstance(folder, str) and folder else None
        allowed = listing.get("allowCrossMarketplaceDependenciesOn") if isinstance(listing, dict) else None
        return isinstance(allowed, list) and other in allowed

    rows = []  # type: List[_Row]
    for key in sorted(k for k in plugins if present(k)):
        market = key.rpartition("@")[2]
        entry = next(e for e in plugins[key]
                     if isinstance(e, dict) and isinstance(e.get("installPath"), str) and e["installPath"])
        manifest = _json_or_none(Path(entry["installPath"]) / ".claude-plugin" / "plugin.json")
        deps = manifest.get("dependencies") if isinstance(manifest, dict) else None
        for dep in deps if isinstance(deps, list) else ():
            if not isinstance(dep, str) or not dep:
                continue
            target = dep if "@" in dep else "%s@%s" % (dep, market)  # a bare name resolves in the same marketplace
            name = "dependency " + _shown(key)
            if present(target):
                rows.append((name, "OK", "needs %s: installed and enabled" % _shown(target), None))
                continue
            if installed(target):  # installed but disabled: enabling it is the fix, not a second install
                detail = "needs %s: installed but not enabled, so %s does not load" % (_shown(target), _shown(key))
                command = "claude plugin enable "
            else:
                detail = "needs %s: not installed or not enabled, so %s does not load" % (_shown(target), _shown(key))
                command = "claude plugin install "
                other = target.rpartition("@")[2]
                if other != market and not allows(market, other):
                    detail += ("; install skips it until %s's marketplace.json lists \"%s\" in "
                               "allowCrossMarketplaceDependenciesOn" % (_shown(market), _shown(other)))
            fix = command + target if _FIX_TARGET.fullmatch(target) else None
            rows.append((name, "MISSING", detail, fix))
    return rows


def _rules_d_rows(inputs: Inputs, found: Assembly, modules: List[Module]) -> List[_Row]:
    """A rules.d file that holds a trigger table, with its rows as `triggers` JSON (spec section 13, migration)."""
    folder = inputs.config_dir / "rigger" / PERSONAL_DIR
    try:
        names = sorted(n for n in os.listdir(str(folder)) if n.endswith(".md") and not n.startswith("."))
    except OSError:
        return []
    effective = found.resolved.effective if found.resolved is not None else {}
    shipped_rows = collect_rows(modules, effective)
    shipped = {row.before: row.id for row in shipped_rows}
    by_load = {}  # type: Dict[tuple, List[str]]
    for row in shipped_rows:
        by_load.setdefault(tuple(row.load), []).append(row.id)
    rows = []  # type: List[_Row]
    for name in names:
        try:
            table = _table_rows((folder / name).read_bytes().decode("utf-8", "replace"))
        except OSError:
            continue
        if not table:
            continue
        stem = slug(name[:-len(".md")]) or "rules-d"
        triggers = {}
        for number, (before, load) in enumerate(table, 1):
            # A shipped row whose wording changed is found by its load list, when only one row has that list.
            same_load = by_load.get(tuple(load), [])
            fallback = same_load[0] if len(same_load) == 1 else "personal.%s-%d" % (stem, number)
            row_id = shipped.get(before, fallback)
            if row_id in triggers:  # two rows with the same single load: the second keeps a personal id
                row_id = "personal.%s-%d" % (stem, number)
            triggers[row_id] = {"before": before, "load": load}
        text = json.dumps({"triggers": triggers}, ensure_ascii=False)
        text = _shown(text, len(text) + 1)  # one line: _shown writes a control character as a JSON \u escape
        if len(text) > TABLE_JSON_MAX:
            text = text[:TABLE_JSON_MAX] + " …"
        rows.append(("rules-d-table " + _shown("%s/%s" % (PERSONAL_DIR, name)), "INFO",
                     "rules file still holds a skill-trigger table; its rows as triggers for %s: %s"
                     % (_shown(_personal_config(inputs), 300), text), None))
    return rows


def _doctor(environ: Mapping[str, str]) -> bytes:
    """The doctor rows: rules-assembly first (WARN with the first notice that has no row of its own), then one
    rule-override, expects and config-inactive row per finding (D11), then the slot, slot-checker, slot-order
    and rules-d-table rows."""
    inputs = _inputs(environ, {})
    found = assemble(inputs, "main")
    modules = len([m for m in found.discovery.modules if m.origin != PERSONAL])
    how = "assemble.py --doctor"
    rows = []  # type: List[Tuple[str, str, str]]
    own = set()
    # An override inherits the replaced section's audience, so one of a subagent-only section is listed there only.
    for section in found.sections + assemble(_inputs(environ, {}), "subagent").sections:
        if section["layer"] == PERSONAL:
            line = OVERRIDE.format(file=section["file"], id=section["id"])
            if line in found.notices and line not in own:
                own.add(line)
                rows.append(("rule-override " + _shown(section["id"]), "INFO", line[len("rigger: "):]))
    if found.stale:
        own.add(_stale_notice(found.stale))  # the session notice: these rows stand for it
    for section_id, _, line in found.stale:  # D94: both rules print, so the row warns
        rows.append(("stale-override " + _shown(section_id), "WARN", _shown(line, 300)))
    fixes = {}  # type: Dict[int, str]  by position in rows: two long names can show as one row name
    expects = found.resolved.effective.get("expects") if found.resolved is not None else None
    for name in dict.fromkeys(expects if isinstance(expects, list) else ()):
        if name not in found.discovery.enabled:
            own.add(EXPECTS.format(name=_shown(name)))
            row = "expects " + _shown(name)
            rows.append((row, "MISSING", "not installed and enabled"))
            if isinstance(name, str) and _FIX_NAME.fullmatch(name):
                fixes[len(rows) - 1] = "claude plugin install " + name
    inactive = found.resolved.inactive if found.resolved is not None else {}
    for path, source in sorted(inactive.items()):
        key = _shown(".".join(path))
        where = _shown(source.partition(":")[2], 300)  # L3/L4: the file; L2: the company module
        rows.append(("config-inactive " + key, "INFO", "%s in %s: no effect in this release" % (key, where)))
    plain = [m for m in found.discovery.modules if m.origin != PERSONAL]
    for name, status, detail, fix in (_slot_rows(found, plain, own, inputs.config_dir) + _order_rows(found)
                                      + _rules_d_rows(inputs, found, plain) + _dependency_rows(inputs)):
        rows.append((name, status, detail))
        if fix is not None:
            fixes[len(rows) - 1] = fix
    others =[notice for notice in found.notices if notice not in own]
    if others:
        head = ("rules-assembly", "WARN", others[0])
    else:
        head = ("rules-assembly", "OK", "modules %d, sections %d" % (modules, len(found.sections)))
    lines = []
    for position, (name, status, detail) in enumerate([head] + rows, -1):
        lines.append("CHECK\t%s\t%s\t%s\t%s\n" % (name, status, detail.replace("\t", " "), how))
        if position in fixes:
            lines.append("FIX\t%s\t%s\n" % (name, fixes[position]))
    return "".join(lines).encode("utf-8", "replace")


def _part_index(argv: List[str]) -> int:
    value = _option_value(argv, "--part")
    count = SUBAGENT_PARTS if "--subagent" in argv else SESSION_PARTS
    if value is None or not _DIGITS.fullmatch(value) or not 1 <= int(value) <= count:
        raise ValueError("--part must be 1 to %d" % count)
    return int(value)


def main(argv: Optional[List[str]] = None, stdin: Optional[bytes] = None, stdout=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    out = stdout if stdout is not None else sys.stdout.buffer
    environ = os.environ
    subagent = "--subagent" in argv
    if "--part" in argv:
        index = None
        try:
            index = _part_index(argv)
            hook = _hook(sys.stdin.buffer.read() if stdin is None else stdin)
            inputs = _inputs(environ, hook)
            data = _subagent_part(inputs, hook, index) if subagent else _session_part(inputs, hook, index)
        except Exception as error:  # never a silent empty part: part 1 says what broke, a part above 1 names itself
            data = b""
            kind, text = type(error).__name__, _shown(error, 300)
            line = None
            if index == 1 or (index is None and _option_value(argv, "--part") == "1"):
                line = CRASH.format(kind=kind, text=text)
            elif index is not None:
                count = SUBAGENT_PARTS if subagent else SESSION_PARTS
                line = LOST.format(index=index, count=count, reason="%s: %s" % (kind, text))
            if line is not None:
                line_bytes = (line + "\n").encode("utf-8")
                data = wrap(line_bytes) if subagent else line_bytes
        out.write(data)
        out.flush()
        return 0 if data else EXIT_NOTHING
    if "--render" in argv:
        out.write(_render(argv, environ))
        code = 0
    elif "--check" in argv:
        code, data = _check(argv, environ)
        out.write(data)
    elif "--doctor" in argv:
        out.write(_doctor(environ))
        code = 0
    else:
        sys.stderr.write("usage: assemble.py --part I [--subagent] | --render | --check | --doctor\n")
        code = 2
    out.flush()
    return code


if __name__ == "__main__":
    sys.exit(main())
