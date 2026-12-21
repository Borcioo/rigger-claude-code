"""Golden test: with no config file, the assembler prints what release 0.4.0's rules handlers print.

The baseline runs the frozen handlers of tests/fixtures/golden-34e7713 through a real sh; the new side
runs the working tree's assemble.py, discovering its modules from a temp config dir as a session
does. Both trees sit at the same paths under a folder named `rigger p1 zażółć`, so root lines can be
compared as they are printed. The measure is plan decision D1 (see golden_baseline.py).

Each scenario is one test method; `# scenarios N` names how many there are.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import golden_baseline as gb  # noqa: E402

WORK_PLUGINS = gb.ROOT / "plugins"
MARKET = "rigger"
WINDOWS_MODULES = ("rigger-core", "rigger-rules", "rigger-lessons", "rigger-talk", "rigger-wp", "rigger-platform",
                   "rigger-panel", "rigger-review", "rigger-testing")
# The baseline's `rigger-windows` is rigger-platform since phase 3b (D83); its rule and rows require os:windows, so a
# host that is not Windows prints neither.
OLD_WINDOWS_ROWS_SHOWN = os.name == "nt"
SESSION_PARTS = 6
SUBAGENT_PARTS = 4
SKIPPED_AGENTS = ("Explore", "Plan", "rigger-core:implementer", "rigger-core:mapper")
TALK_LANGUAGE = "Polski, zażółć gęślą jaźń"
TALK_ENV = {"CLAUDE_PLUGIN_OPTION_REPLY_LANGUAGE": TALK_LANGUAGE, "CLAUDE_PLUGIN_OPTION_REPLY_LINES": "7",
            "CLAUDE_PLUGIN_OPTION_REPORT_LINES": "20"}
# As spike S2 found the store: numbers as JSON numbers, under <plugin>@<marketplace>.
TALK_STORE = {"reply_language": TALK_LANGUAGE, "reply_lines": 7, "report_lines": 20}
GIT_HEADING = "## Git (procedure and naming: `rigger-core:git-workflow`)"
OVERRIDE_NOTICE = b"rigger: rules.d/tests.md replaces rule tests.tests\n"
MINE = b"## Tests\n- mine\n"
# An enabled plugin named superpowers with no manifest: it fills the four process slots (D39, D40).
STUB = "superpowers"
STUB_KEY = STUB + "@stub-market"

# --- the allowed differences of plan decision D40, applied to the baseline side -------------------
TABLE_HEADER = b"| Before | Skill |\n|---|---|\n"
SKILLS = "## Skill triggers"
OLD_INTRO = (b"- Load the skill before the first step of its kind; the `superpowers:` rows apply when the\n"
             b"  superpowers plugin is installed:\n")
NEW_INTRO = b"- Load the skill before the first step of its kind:\n"
WINDOWS_TABLE = "## Windows skills, loaded before the first step of their kind"


def _review_row() -> bytes:
    """The review module's one trigger row as the merged table prints it, read from its manifest."""
    data = json.loads((WORK_PLUGINS / "rigger-review" / "rigger-module.json").read_bytes().decode("utf-8"))
    (row,) = data["triggers"]
    return ("| %s | %s |\n" % (row["before"], ", ".join("`%s`" % name for name in row["load"]))).encode("utf-8")


REVIEW_ROW = _review_row()
WP_OLD = "## WordPress skill, loaded before the first step of its kind"
WP_NEW = "## WordPress site copies"
PLANS = "## Plans: main session"
PLANS_OLD = (b"- A brief or full requirements never waive brainstorming or planning (with superpowers installed:\n"
             b"  `superpowers:brainstorming`, then `superpowers:writing-plans`), the thinking pass (goal, reader,\n")
PLANS_NEW = (b"- A brief or full requirements never waive brainstorming or planning (load the brainstorm and\n"
             b"  plans skills the Skill triggers table names), the thinking pass (goal, reader,\n")
STATE = "## State file for long sessions"
STATE_OLD = (gb.ROOT / "tests" / "fixtures" / "golden-34e7713" / "plugins" / "rigger-core" / "rules"
             / "state-file.md").read_bytes().replace(b"\r\n", b"\n").rstrip(b"\n") + b"\n"
STATE_NEW = (  # phase 3b D87, written by hand: work items go through the state tool
    b"## State file for long sessions\n"
    b"- **Long sessions keep a state file; they never hand off.** Main session only (subagents never\n"
    b"  write one). From a plan's first task boundary or the context reminder, keep\n"
    b"  `<config dir>/state/<CLAUDE_CODE_SESSION_ID>.md` (`CLAUDE_CONFIG_DIR`, else `~/.claude`):\n"
    b"  `---` / `safe_to_compact: true` / `updated: <ISO time>` / `plan:`, `stop:` when set / `---`,\n"
    b"  then goal, plan file, commits, running agents, `## Next step`, `## Items`, `## Keep verbatim`\n"
    b"  (exact errors, file:line, commands, ids, decisions and why), lessons. Rewrite it at each task\n"
    b"  boundary (commit, green tests, subagent result), refreshing Next step and Keep verbatim,\n"
    b"  with `true`; set `false` before a step that must not be cut (merge, multi-file edit,\n"
    b"  migration). Compaction waits for `true` (up to a hard cap); after it, continue from Next step\n"
    b"  without asking or writing a handoff.\n"
    b"- **The state file stays under 9 000 characters,** all that comes back after compaction.\n"
    b"  `## Next step` is the first section: rewrite it, never append to it, at most ~15 lines. History\n"
    b"  goes to `<session id>.log.md`, linked\n"
    b"  from the state file.\n"
    b"- **Change `## Items` only with `<Plugin root>/tools/state/state.py add|set|note|done`**; act\n"
    b"  on stale items named at session start.\n")
SLOT_ROWS = [  # D36, written by hand: every slot at its default, superpowers enabled
    b"| reviewer | agent | rigger-review:reviewer | by-rule | default |\n",
    b"| worker | agent | rigger-core:worker | by-rule | default |\n",
    b"| implementer | agent | rigger-core:implementer | pinned | default |\n",
    b"| mapper | agent | rigger-core:mapper | pinned | default |\n",
    b"| testing | skill | rigger-testing:testing | \xe2\x80\x94 | default |\n",
    # The default names rigger-shellwise on every system; no golden layout installs it, so the row is empty.
    b"| shell-guard | hook | \xe2\x80\x94 | \xe2\x80\x94 | default |\n",
    b"| lessons | hook | rigger-lessons (failure mode: undeclared) | \xe2\x80\x94 | default |\n",
    b"| process.brainstorm | skill | superpowers:brainstorming | \xe2\x80\x94 | default |\n",
    b"| process.plans | skill | superpowers:writing-plans | \xe2\x80\x94 | default |\n",
    b"| process.tdd | skill | superpowers:test-driven-development | \xe2\x80\x94 | default |\n",
    b"| process.debug | skill | superpowers:systematic-debugging | \xe2\x80\x94 | default |\n",
]


def expected_slots(layout: str) -> bytes:
    """`## Slots`: the same 11 rows on every system and layout."""
    return b"## Slots\n\n| Slot | Kind | Target | Model | From |\n|---|---|---|---|---|\n" + b"".join(SLOT_ROWS)


def split_table(piece: bytes) -> Tuple[bytes, List[bytes], bytes]:
    """(text before the table header, the row lines, text after the last row) of a piece with one table."""
    before, _, rest = piece.partition(TABLE_HEADER)
    lines = rest.splitlines(True)
    rows = [line for line in lines if line.startswith(b"| ")]
    return before, rows, b"".join(lines[len(rows):])


def _piece(pieces: Dict[str, List[Tuple[str, bytes]]], module: str, key: str) -> Optional[int]:
    found = [i for i, (k, _) in enumerate(pieces.get(module, [])) if k == key]
    return found[0] if found else None


def _merged_table(scenario, roots, pieces) -> bool:
    """The rigger-rules table moves to rigger-core with the new intro and every row of the three tables (D38)."""
    at = _piece(pieces, "rigger-rules", SKILLS)
    if at is None:
        return False
    _, old = pieces["rigger-rules"].pop(at)
    before, rows, after = split_table(old)
    core = [row for row in rows if b"`superpowers:" not in row]
    slot_rows = [row for row in rows if b"`superpowers:" in row]
    others = []  # type: List[bytes]
    for module, key in (("rigger-windows", WINDOWS_TABLE), ("rigger-wp", WP_OLD)):
        where = _piece(pieces, module, key)
        if where is not None and (module != "rigger-windows" or OLD_WINDOWS_ROWS_SHOWN):
            others += [row.replace(b"`rigger-windows:", b"`rigger-platform:")
                       for row in split_table(pieces[module][where][1])[1]]
    if OLD_INTRO not in before:
        raise AssertionError("the frozen intro moved: %r" % before)
    merged = before.replace(OLD_INTRO, NEW_INTRO) + TABLE_HEADER + b"".join(core + others + slot_rows) + after
    pieces.setdefault("rigger-core", []).append((SKILLS, merged))
    return True


def _review_row_joins(scenario, roots, pieces) -> bool:
    """The review module's trigger row follows rigger-core's own rows in the merged table (phase 3a D56), and the
    platform module's rows (rigger-platform sorts before rigger-review)."""
    at = _piece(pieces, "rigger-core", SKILLS)
    if at is None or "rigger-review" not in scenario.modules():
        return False
    key, text = pieces["rigger-core"][at]
    before, rows, after = split_table(text)
    core = [i for i, row in enumerate(rows)
            if (b"`rigger-core:" in row or b"`rigger-platform:" in row) and b"`superpowers:" not in row]
    if not core:
        raise AssertionError("the merged table holds no rigger-core row: %r" % text[:300])
    rows.insert(core[-1] + 1, REVIEW_ROW)
    pieces["rigger-core"][at] = (key, before + TABLE_HEADER + b"".join(rows) + after)
    return True


def _testing_cell(scenario, roots, pieces) -> bool:
    """The testing slot's cell in the merged table names the testing module's skill (phase 3a D57)."""
    at = _piece(pieces, "rigger-core", SKILLS)
    if at is None or "rigger-testing" not in scenario.modules():
        return False
    key, text = pieces["rigger-core"][at]
    if text.count(b"`rigger-core:testing`") != 1:
        raise AssertionError("the merged table names rigger-core:testing other than once: %r" % text[:300])
    pieces["rigger-core"][at] = (key, text.replace(b"`rigger-core:testing`", b"`rigger-testing:testing`"))
    return True


def _windows_table_goes(scenario, roots, pieces) -> bool:
    at = _piece(pieces, "rigger-windows", WINDOWS_TABLE)
    if at is None:
        return False
    pieces["rigger-windows"].pop(at)
    if not pieces["rigger-windows"]:
        del pieces["rigger-windows"]
        roots.discard("Plugin root: " + gb.root_text(FIXTURE.tree(scenario) / "rigger-windows"))
    return True


SCRIPT_BULLET = (b"- A script over ~10 lines, or one with nested quotes, goes through the Write tool into the scratch\n"
                 b"  folder and runs by path, both calls in one message; a heredoc saves nothing and breaks on quoting.\n")


def _without_script_bullet(text: bytes) -> bytes:
    if text.count(SCRIPT_BULLET) != 1:
        raise AssertionError("the frozen windows piece holds the script bullet %d times, not once" % text.count(SCRIPT_BULLET))
    return text.replace(SCRIPT_BULLET, b"")


def _windows_becomes_platform(scenario, roots, pieces) -> bool:
    """D83: the Windows rules module is rigger-platform, and its rules file lost the root-name preamble; its rule
    requires os:windows, so off Windows nothing of it prints (no root line either). The frozen script bullet
    ("A script over ~10 lines, ... breaks on quoting.") moved to the windows-dev-env skill; it is stripped
    here, where the pieces are copied, so the entry applies on every OS."""
    old = pieces.pop("rigger-windows", None)
    if old is None:
        return False
    tree = FIXTURE.tree(scenario)
    roots.discard("Plugin root: " + gb.root_text(tree / "rigger-windows"))
    if OLD_WINDOWS_ROWS_SHOWN:
        roots.add("Plugin root: " + gb.root_text(tree / "rigger-platform"))
        pieces["rigger-platform"] = [(key, _without_script_bullet(text)) for key, text in old if key != gb.PREAMBLE]
    return True


def _wp_sentence(scenario, roots, pieces) -> bool:
    at = _piece(pieces, "rigger-wp", WP_OLD)
    if at is None:
        return False
    before, _, after = split_table(pieces["rigger-wp"][at][1])
    heading = WP_OLD.encode("utf-8") + b"\n"
    if not before.startswith(heading) or not before.endswith(b"\n\n"):
        raise AssertionError("the frozen wp piece changed shape: %r" % before)
    pieces["rigger-wp"][at] = (WP_NEW, WP_NEW.encode("utf-8") + b"\n" + before[len(heading):-1] + after)
    return True


def _slots_section(scenario, roots, pieces) -> bool:
    if scenario.subagent or _piece(pieces, "rigger-core", SKILLS) is None:
        return False
    pieces["rigger-core"].append(("## Slots", expected_slots(scenario.layout)))
    return True


def _core_root_for_subagents(scenario, roots, pieces) -> bool:
    if not scenario.subagent or _piece(pieces, "rigger-core", SKILLS) is None:
        return False
    roots.add("Plugin root: " + gb.root_text(FIXTURE.tree(scenario) / "rigger-core"))
    return True


def _plans_wording(scenario, roots, pieces) -> bool:
    at = _piece(pieces, "rigger-rules", PLANS)
    if at is None:
        return False
    key, text = pieces["rigger-rules"][at]
    if PLANS_OLD not in text:
        raise AssertionError("the frozen plans piece changed: %r" % text[:300])
    pieces["rigger-rules"][at] = (key, text.replace(PLANS_OLD, PLANS_NEW))
    return True


LOFI_BULLET = (b"- **Lo-fi means no styling, not no design.** Design each screen from its role's task and decisions\n"
               b"  (what they must do, what they see, what comes next), with the UI that task needs: statuses,\n"
               b"  filters, history, empty and error states.\n")
UI_ROW_OLD = b"| UI components, optimistic updates, "
UI_ROW_NEW = b"| UI components, lo-fi screens, optimistic updates, "


def _lofi_leaves_plans(scenario, roots, pieces) -> bool:
    """The lo-fi trap moves out of ## Plans: main session into the web-ui-traps skill (phase 3b D99)."""
    at = _piece(pieces, "rigger-rules", PLANS)
    if at is None:
        return False
    key, text = pieces["rigger-rules"][at]
    if text.count(LOFI_BULLET) != 1:
        raise AssertionError("the frozen plans piece holds the lo-fi bullet other than once: %r" % text[-400:])
    pieces["rigger-rules"][at] = (key, text.replace(LOFI_BULLET, b""))
    return True


def _ui_row_names_lofi(scenario, roots, pieces) -> bool:
    """The web-ui-traps trigger row names lo-fi screens (phase 3b D99)."""
    at = _piece(pieces, "rigger-core", SKILLS)
    if at is None:
        return False
    key, text = pieces["rigger-core"][at]
    if text.count(UI_ROW_OLD) != 1:
        raise AssertionError("the merged table holds the UI row other than once: %r" % text[:300])
    pieces["rigger-core"][at] = (key, text.replace(UI_ROW_OLD, UI_ROW_NEW))
    return True


def _state_items(scenario, roots, pieces) -> bool:
    at = _piece(pieces, "rigger-core", STATE)
    if at is None:
        return False
    key, text = pieces["rigger-core"][at]
    if text.count(STATE_OLD) != 1:
        raise AssertionError("the frozen state-file piece changed: %r" % text[:300])
    pieces["rigger-core"][at] = (key, text.replace(STATE_OLD, STATE_NEW))
    return True


SAFE_EDIT_WORDING = [  # phase 3b: the tool that rigger-windows shipped is rigger-testing's safe_edit.py
    (b"`safe-edit.ps1 -Run` (needs rigger-windows).",
     b'`python "<rigger-testing plugin folder>/tools/safe-edit/safe_edit.py"` with `--run` (needs rigger-testing).'),
    (b"`safe-edit.ps1 -Find -Replace -Count` (literal, counted; needs rigger-windows)",
     b"`safe_edit.py --path FILE --find TEXT --replace TEXT --count N` (literal, counted; needs rigger-testing)"),
]


def _safe_edit_wording(scenario, roots, pieces) -> bool:
    """The two rules that name the in-place red-run tool name rigger-testing's safe_edit.py (phase 3b)."""
    done = False
    for i, (key, text) in enumerate(pieces.get("rigger-rules", [])):
        for old, new in SAFE_EDIT_WORDING:
            if old in text:
                if text.count(old) != 1:
                    raise AssertionError("the frozen piece %s holds %r other than once" % (key, old))
                text = text.replace(old, new)
                done = True
        pieces["rigger-rules"][i] = (key, text)
    return done


# The process-optimisation plan's rule wording: (section heading, frozen text, new text). Later tasks append
# pairs only. A section the scenario prints must hold the frozen text exactly once.
HEAD_DEFECTS = '## Recurring defect classes — check while writing, not after review'
HEAD_ENVIRONMENT = '## Working environment'
HEAD_PLANS_MAIN = '## Plans: main session'
HEAD_PLANS = '## Plans'
HEAD_SCOPE = '## Scope of changes'
HEAD_VERIFY = '## Verify in the real environment early, and show me'
HEAD_TESTS = '## Tests'
HEAD_LESSONS = '## Learn continuously, without being asked (hard rule)'
HEAD_VERIFY_MAIN = '## Verify in the real environment: main session'
HEAD_TALK = '## Talking to me'
WORDING_USED = set()  # indices of the pairs that matched a printed section in some scenario
RULES_WORDING = [
    # defects.md
    (HEAD_DEFECTS,
     b'  (case, trailing slash, default ports, encoding); prefer identifying a route by its handler over\n  a regex on the path.\n  A test proves such a gate only when it probes a spelling the framework still accepts (one of\n  those variants or another route form), never the canonical one alone.\n- **User-supplied URLs** used later for links or redirects: same-site check on input and on use.\n',
     b'  (case, trailing slash, default ports, encoding); prefer to identify a route by its handler, not a regex\n  on the path. A test proves such a gate only when it probes a spelling the framework still accepts (one of\n  those variants or another route form), not the canonical one alone.\n- **User-supplied URLs** used for links or redirects: same-site check on input and on use.\n'),
    (HEAD_DEFECTS,
     b'- **Text encoding is explicit:** never rely on the platform default when a script writes a file;\n  pass UTF-8, and match text in Unicode mode. Source edits go through the Edit tool or\n',
     b'- **Text encoding is explicit:** a script that writes a file passes UTF-8, never the platform\n  default; match text in Unicode mode. Source edits go through the Edit tool or\n'),
    (HEAD_DEFECTS,
     b'  Decode a file that came from someone else or an e-mail strictly as UTF-8 and look for "?" where\n  letters belong before using it. Never write a `\\uXXXX` escape through the Write/Edit tool\n',
     b'  Decode a file from someone else or an e-mail strictly as UTF-8 and check for "?" where\n  letters belong before use. Never write a `\\uXXXX` escape through the Write/Edit tool\n'),
    (HEAD_DEFECTS,
     b'  replacement state the hit count it expects and fail on a mismatch.\n',
     b'  replacement state its expected hit count and fail on a mismatch.\n'),
    (HEAD_DEFECTS,
     b'  folder outside the repo (the session scratchpad when there is one) and runs by path, both calls\n',
     b'  folder outside the repo and runs by path, both calls\n'),
    # environment.md
    (HEAD_ENVIRONMENT,
     b'- When something is out of place (loose files, temp output in a repo, a stale worktree, the same\n  thing in two places), mention it once at the end of the task in one line and propose the move;\n',
     b'- When something is out of place, mention it once at the end of the task in one line and propose the move;\n'),
    (HEAD_ENVIRONMENT,
     b'  a sign-in, dev server or temp account I can see stays until the task ends and is listed in the\n  final report.\n- In the Claude desktop app, a side session is a session you started from this one for a part of\n  the work. When one has its result checked and relayed, archive it in that same turn, unless it\n  holds a decision, review, report or discussion I would open it for; archived transcripts stay for\n  audits. With rigger-core installed, its side-session guard refuses a `wrap_up` call or the end of\n  the turn once per finished result while such a session is open and not listed in the state file\n  (rigger-core\'s "State file for long sessions" rule): archive it, or add\n  `<session id>: <why it stays open>` under `## Side sessions kept` in that file.\n',
     b'  a sign-in, dev server or temp account I can see stays until the task ends, listed in the final\n  report.\n- In the Claude desktop app, a side session is one you started from this one. When it has its\n  result checked and relayed, archive it that same turn unless I would open it for a decision,\n  review, report or discussion (transcripts stay). With rigger-core installed, its side-session\n  guard refuses a `wrap_up` call or the end of the turn once per finished result while such a\n  session is open and not listed in the state file: archive it, or add\n  `<session id>: <why it stays open>` under `## Side sessions kept` there.\n'),
    (HEAD_ENVIRONMENT,
     b'  project folder). Any server, plugin or integration counts as installed only after one real call\n  returns a known answer.\n',
     b'  project folder). A server, plugin or integration counts as installed only after one real call returns a known\n  answer.\n'),
    (HEAD_ENVIRONMENT,
     b'  step), write it into that file. Never write a password, token, key or a connection string with\n  credentials, in any field.\n',
     b'  step), write it into that file. Never write a password, token, key or credentialed connection string in any field.\n'),
    # plans-main.md
    (HEAD_PLANS_MAIN,
     b'  plans skills the Skill triggers table names), the thinking pass (goal, reader,\n  what exists, what can go wrong).\n',
     b'  plans skills the Skill triggers table names), the thinking pass (goal, reader, what\n  exists, what can go wrong).\n'),
    (HEAD_PLANS_MAIN,
     b'  the simpler version and what it drops.\n',
     b"  the simpler version and what it drops, and a per-task cap in its header (default: 4 agent\n  hours); split only where a reviewer could meaningfully reject one task while approving its\n  neighbor. After the first task of each kind merges, take its ratio from its build report (code\n  and tests apart, excluding fixtures, `.po`/`.pot`, lock files and build output), rescale that\n  kind's other tasks and record the ratios in the state file.\n- Task 1 of a plan builds the cheap machine checks later tasks rely on; write the expected\n  values of low-risk tests in the plan.\n"),
    (HEAD_PLANS_MAIN,
     b'  and execution is subagent-driven unless the work is mechanical; otherwise the main session\n  implements it. Review once, at the end, by a strongest-model subagent; per task only for\n  security, data, money and shared infrastructure.\n',
     b'  and execution is subagent-driven unless mechanical; otherwise the main session implements it.\n  Review once, at the end, by a strongest-model subagent; per task only for security, data, money,\n  shared infrastructure.\n'),
    # plans.md
    (HEAD_PLANS,
     b'  runtime with the exact call and input form the code will use; add dependencies with the install\n',
     b'  runtime with the exact call and input the code will use; add dependencies with the install\n'),
    (HEAD_PLANS,
     b"  external tool's mechanism apart from its package: a wrong platform rejects the code, never the\n  idea.\n- Work past twice its estimate (code and test lines each against their own estimate) stops and\n",
     b"  external tool's mechanism apart from its package: a wrong platform rejects the code, not the idea.\n- Work past twice its estimate (code and test lines each against their own estimate, the rescaled estimate where the state file records one) stops and\n"),
    # scope.md
    (HEAD_SCOPE,
     b'  options or abstractions for a single use, no reformatting or renaming of adjacent code; removing\n',
     b'  options or abstractions for a single use, no reformatting or renaming adjacent code; removing\n'),
    (HEAD_SCOPE,
     b'  A request that\n  turns out to need another kind (content that needs a code release) gets one line naming the\n  cheapest route before you start. Word questions by the goal (what the user of the product gets),\n',
     b'  A request that turns out to need another kind gets one line naming the\n  cheapest route first. Word questions by the goal (what the user of the product gets),\n'),
    # verify.md
    (HEAD_VERIFY,
     b'- After each task that changes what I see (a coherent visible change, not every edit), do a short\n',
     b'- After each task that changes what I see (a coherent visible change), do a short\n'),
    (HEAD_VERIFY,
     b"  Before reporting something removed, fixed or absent, look where it is served or stored now; a 403\n  or a guessed name proves nothing. Before blaming code for a before/after mismatch, list what you\n  ran in between; snapshot the baseline before the first step. Async work (a queued job, a bulk\n  API, a UI still filling) is judged after it settles: poll, don't peek. Before debugging an error,\n",
     b'  Before reporting something removed, fixed or absent, look where it is served or stored now; a 403 or\n  a guessed name proves nothing. Before blaming code for a before/after mismatch, list what you\n  ran in between; snapshot the baseline before the first step. Async work is judged after it settles: poll. Before debugging an error,\n'),
    # tests.md
    (HEAD_TESTS,
     b'  specs. Say which tests ran and why. Lint every file the commit holds (or everything), never a\n',
     b'  specs. Say which tests ran and why. Lint every file the commit holds, never a\n'),
    (HEAD_TESTS,
     b'- A test is evidence only if it can fail: show it red on its own assertion, not on an import or\n',
     b'- A test is evidence only if it can fail: show it red on its own assertion, not an import or\n'),
    (HEAD_TESTS,
     b'  nothing relies on gets no test but is listed with why. Everything else gets one test per\n  behaviour a user would notice and one red run per test. A brief or report names which checks it\n  treated as full.\n- Tests check the requirement; they do not define it. Never special-case or hard-code to pass one;\n',
     b"  nothing relies on gets no test but is listed with why. The risk floor (nobody lowers it) is that\n  class, data migrations, schema changes and the path and symbol patterns under the project\n  CLAUDE.md's `## Risk floor`, if any. Everything else gets one test per behaviour a user would\n  notice and one red run per test; CSS and layout get neither: a visual check proves them.\n  A brief or report names the checks it treated as full.\n- Tests check the requirement, never define it. Never special-case or hard-code to pass one;\n"),
    (HEAD_TESTS,
     b'- Anything that can report "nothing" (a leak check, a sweep, a lint, an audit, an aggregate, an\n  eval score, an exclusion pattern) fails on 0 files read or a missing input and gets a positive\n  control it must catch; a diagnostic or a spike gets an input whose answer you already know.\n',
     b'- Anything that can report "nothing" (leak check, sweep, lint, audit, aggregate, eval\n  score, exclusion pattern) fails on 0 files read or a missing input and gets a positive\n  control; a diagnostic or spike gets a known-answer input.\n'),
    (HEAD_TESTS,
     b'- A "test" on the real code path writes real data: before running one against a shared database,\n  site or device, check what it writes and force its dry-run flag.\n',
     b'- A test on the real code path writes real data: on a shared database, site or device, check\n  what it writes and force its dry-run flag first.\n'),
    (HEAD_TESTS,
     b'  nothing relies on gets no test but is listed with why. The risk floor (nobody lowers it) is that\n  class, data migrations,',
     b'  nothing relies on gets no test but is listed with why. The risk floor (nobody lowers it) is those\n  checks, data migrations,'),
    # lessons.md
    (HEAD_LESSONS,
     b'     entry (and its signal_type, if stronger) instead of a new entry; otherwise append it to the\n',
     b'     entry (and its signal_type, if stronger); otherwise append it to the\n'),
    (HEAD_LESSONS,
     b'  `~/.claude`), created if missing: the rigger-rules loader prints every file in that folder at\n  session start, so the rule applies from the next session (without rigger-rules installed nothing\n  prints that folder). Files in the plugin cache are never edited, and nothing needs updating.\n',
     b'  `~/.claude`), created if missing: the rigger-rules loader, when installed, prints every file in\n  that folder at session start, so the rule applies from the next session. Files in the plugin cache are never edited, and nothing needs updating.\n'),
    (HEAD_LESSONS,
     b'  (shared helper, a lint or test that fails on the pattern, template, review-checklist item, hook)\n',
     b'  (shared helper, lint or test failing on the pattern, template, review-checklist item, hook)\n'),
    # talk.md
    (HEAD_TALK,
     b'- Write like reference docs, not prose: anything beyond one fact goes into a table, a short list\n  or a small diagram (flow, structure) when that is clearer; terse cells, no walls of text.\n',
     b'- Write like reference docs: anything beyond one fact goes into a table, a short list or a\n  small diagram when clearer; terse cells, no walls of text.\n'),
    # proportional rigor
    (HEAD_TESTS,
     b'- While changing code, run the tests covering what you touched and its direct dependents. Full\n  suite after a group of related tasks, before a commit others build on, before and after every\n  merge, and for shared infrastructure (auth, routing, build, schema, a helper with several\n  callers; fix rounds too); full e2e only at merges and shared infrastructure, else the changed\n  specs. Say which tests ran and why. Lint every file the commit holds, never a\n  hand-picked list.\n',
     b'- After each change, run only the fast checks: the tests covering what you touched and its direct\n  callers, the changed e2e specs, lint and types. The full suite, full e2e and the gate run once\n  per pull request, on its head. Say which tests ran and why. Lint every file the commit holds,\n  never a hand-picked list.\n'),
    (HEAD_TESTS,
     b"- Rigor follows risk, check by check. A check that enforces security, money or data integrity\n  (capability, ownership, validation guarding storage, visibility, sanitiser, lock, amount) is\n  broken once per branch, table row, stage and wiring; other shared infrastructure and migrations\n  once per branch up to 5 per check, the rest listed in the report; there only, a surviving mutant\n  nothing relies on gets no test but is listed with why. The risk floor (nobody lowers it) is those\n  checks, data migrations, schema changes and the path and symbol patterns under the project\n  CLAUDE.md's `## Risk floor`, if any. Everything else gets one test per behaviour a user would\n  notice and one red run per test; CSS and layout get neither: a visual check proves them.\n  A brief or report names the checks it treated as full.\n",
     b"- Rigor follows risk. The risk floor is a check that enforces security, money or data integrity\n  (capability, ownership, validation guarding storage, visibility, sanitiser, lock, amount), a\n  data migration, a schema change, a public API or data contract, concurrency, an action users\n  cannot undo, and the paths and symbols under the project CLAUDE.md's `## Risk floor`; anyone\n  raises a change to it, nobody lowers it. There a security, money or data check is broken once\n  per branch, table row, stage and wiring, other checks once per branch up to 5, the rest listed;\n  a surviving mutant nothing relies on gets no test but is listed with why. Everything else gets\n  one test per behaviour a user would notice and one red run per new test; style, copy and markup\n  get neither: compare the real output with its reference. A brief or report names its floor.\n"),
    (HEAD_PLANS_MAIN,
     b'- Plan size decides the process: more than 5 tasks, or touching security, data, migrations or\n  shared infrastructure (auth, routing, build, schema): a reviewer subagent checks the plan first\n  and execution is subagent-driven unless mechanical; otherwise the main session implements it.\n  Review once, at the end, by a strongest-model subagent; per task only for security, data, money,\n  shared infrastructure.\n',
     b'- Plan size decides the process: more than 5 tasks, or touching the risk floor (Tests rule): a\n  reviewer subagent checks the plan first and execution is subagent-driven unless mechanical;\n  otherwise the main session implements it. Review once, at the end, by a strongest-model\n  subagent; per task only on the risk floor.\n'),
    (HEAD_VERIFY,
     b'- After each task that changes what I see (a coherent visible change), do a short\n  hands-on check in the real app (browser, real data, my locale; look at caches, fonts, scroll,\n  theme CSS, permissions), then send me a screenshot and one short question ("is this what you\n  want?"), inside a plan in the final summary.\n',
     b'- Compare each visible change with its reference (design, prototype, the page before), if any.\n  Once per pull request (per task without one) do a short hands-on check in the\n  real app (browser, real data, my locale; look at caches, fonts, scroll, theme CSS,\n  permissions), then send me a screenshot and one short question ("is this what you want?"),\n  inside a plan in the final summary.\n'),
    (HEAD_LESSONS,
     b'  duplicates, sharpen vague rules, delete rules that proved wrong, keep the rules files short: cut\n  before you add.\n',
     b'  duplicates, sharpen vague rules, delete rules that proved wrong; a rule enters a rules file only\n  for a second occurrence or one severe incident (security, data loss, money, production down);\n  cut before you add.\n'),
    (HEAD_LESSONS,
     b'  that folder at session start, so the rule applies from the next session. Files in the plugin cache are never edited, and nothing needs updating.\n',
     b'  that folder at session start, so the rule applies from the next session.\n'),
    (HEAD_LESSONS,
     b'     tell the user in one line and put it into every brief dispatched after it.\n',
     b'     tell the user in one line and put it into each later brief whose task it bears on\n     (a lesson about a tool or step the brief does not use stays out).\n'),
    (HEAD_LESSONS,
     b"- Curation is on request. When the SessionStart line reports waiting proposals, or the inbox has\n  grown, propose `/rigger-lessons:curate-lessons` in one line (only in a session the user drives;\n  a session another session started never proposes or runs curation) and, after the user's OK, run\n  it at the end of the current task: a strongest-model subagent checks each proposal (general?\n  already covered? precise and short?); rules go where their scope says; a project class becomes a\n  skill or global rule only when a second project has it; then clear the entries. Merge\n  duplicates, sharpen vague rules, delete rules that proved wrong; a rule enters a rules file only\n  for a second occurrence or one severe incident (security, data loss, money, production down);\n  cut before you add.\n- Background batches are off by default. When the user sets `RIGGER_LESSONS_BATCH=1`, the\n  SessionStart hook starts a batch of 5 entries at most every 2 hours; it calls `claude -p`, which\n  uses the user's plan or API credit (`plugins/rigger-lessons/README.md`: cost per batch). A batch merges repeats, moves entries a rule or\n  skill already covers to `lessons-archive.md` and queues rule and skill edits in\n  `lessons-proposals.md`, both next to the inbox.\n- One curation run reviews one slice of the inbox, at most 15 entries, those past their review\n  date first, then those with evidence; an entry it leaves in the inbox waits behind the others.\n- A `global` rule goes to `<config dir>/rigger/rules.d/lessons.md` (`$CLAUDE_CONFIG_DIR`, else\n  `~/.claude`), created if missing: the rigger-rules loader, when installed, prints every file in\n  that folder at session start, so the rule applies from the next session.\n  Each rule is one short bullet under a heading for its topic. To suggest a rule for the Rigger\n  plugins themselves, draft an issue body for `Borcioo/rigger-claude-code` into a local file and\n  file it only after the user's OK.\n- Second occurrence = process failure: a written rule was not enough. Propose a process guard\n  (shared helper, lint or test failing on the pattern, template, review-checklist item, hook)\n  the way Scope of changes says (if rigger-rules is installed), and record it. A process guard must cost less than it prevents:\n  measure it before claiming or proposing it (ms and spawned processes on a matching and a\n  non-matching call; tokens; a detector's catch and false-positive rate over the real\n  corpus), prefer zero-cost fixes, scope hooks to the commands they check.\n",
     b"- Curation is on request. When the SessionStart line reports waiting proposals, or the inbox has\n  grown, propose `/rigger-lessons:curate-lessons` in one line (only in a session the user drives;\n  a session another session started never proposes or runs curation) and run it after the user's\n  OK, at the end of the current task. That skill holds the review, the routing, where a `global`\n  rule goes and when a rule may enter a rules file; one run reviews one slice of the inbox.\n- Background batches are off by default. When the user sets `RIGGER_LESSONS_BATCH=1`, each batch\n  calls `claude -p` on the user's plan or API credit (`plugins/rigger-lessons/README.md`: cost\n  per batch).\n- Second occurrence = process failure: a written rule was not enough. Propose a process guard\n  the way Scope of changes says (if rigger-rules is installed), and record it. Measure its cost\n  before proposing it (`rigger-lessons:curate-lessons`, Second occurrence).\n"),
    # verify.md: the screenshot request moves to verify-main.md
    (HEAD_VERIFY,
     b'  permissions), then send me a screenshot and one short question ("is this what you want?"),\n  inside a plan in the final summary.\n',
     b'  permissions).\n'),
    (HEAD_VERIFY_MAIN,
     b'- **Fix the environment at its source.**',
     b'- After the hands-on check of a visible change in the real app, send me a screenshot and one short\n  question ("is this what you want?"), inside a plan in the final summary.\n- **Fix the environment at its source.**'),
    # test budget, one full gate per plan, scripted edits
    (HEAD_TESTS,
     b'- After each change, run only the fast checks: the tests covering what you touched and its direct\n  callers, the changed e2e specs, lint and types. The full suite, full e2e and the gate run once\n  per pull request, on its head. Say which tests ran and why. Lint every file the commit holds,\n  never a hand-picked list.\n',
     b"- After each change, run only the fast checks: the tests covering what you touched and its direct\n  callers, the changed e2e specs, lint and types. A plan's part, its review and its merge run no\n  more. The full suite, full e2e and the gate run once, on the final head of the pull request or of\n  the whole plan. Fix all failures of a run, then rerun. Say which tests ran and why. Lint\n  every file the commit holds, never a hand-picked list.\n"),
    (HEAD_TESTS,
     b"- Rigor follows risk. The risk floor is a check that enforces security, money or data integrity\n  (capability, ownership, validation guarding storage, visibility, sanitiser, lock, amount), a\n  data migration, a schema change, a public API or data contract, concurrency, an action users\n  cannot undo, and the paths and symbols under the project CLAUDE.md's `## Risk floor`; anyone\n  raises a change to it, nobody lowers it. There a security, money or data check is broken once\n  per branch, table row, stage and wiring, other checks once per branch up to 5, the rest listed;\n  a surviving mutant nothing relies on gets no test but is listed with why. Everything else gets\n  one test per behaviour a user would notice and one red run per new test; style, copy and markup\n  get neither: compare the real output with its reference. A brief or report names its floor.\n",
     b"- Rigor follows risk. The risk floor is a check that enforces security, money or data integrity\n  (capability, ownership, validation guarding storage, visibility, sanitiser, lock, amount), a\n  data migration, a schema change, a public API or data contract, concurrency, an action users\n  cannot undo, and the paths and symbols under the project CLAUDE.md's `## Risk floor`; anyone\n  raises a change to it, nobody lowers it. There also break the checks themselves, security, money\n  and data first. Everything else gets one test per behaviour a user would notice and one red run\n  per new test; style, copy and markup get neither: compare the real output with its reference. A\n  brief or report names its floor.\n- **Red runs: about 10 breaks and 10 minutes per part in all,** in one `--batch`; a second only\n  for breaks that hid each other. Red once counts. A survivor on the floor gets a test; list what was\n  not broken, it never holds up the part.\n"),
    (HEAD_DEFECTS,
     b', never a heredoc or regex script.\n',
     b', many at once\n  through a script of counted literal ones, never a regex.\n'),
    (HEAD_DEFECTS,
     b'- A script over ~10 lines, or one with nested quotes, goes through the Write tool into a scratch\n  folder outside the repo and runs by path, both calls\n  in one message; a heredoc saves nothing and breaks on quoting.\n',
     b''),
]


def _rules_wording(scenario, roots, pieces) -> bool:
    """The process-optimisation plan's rule wording replaces frozen text inside the rules sections of any module;
    a user's rules.d text (`personal`) is never frozen plugin text."""
    done = False
    for module in [m for m in pieces if m != "personal"]:
        for i, (key, text) in enumerate(pieces[module]):
            for at, (heading, old, new) in enumerate(RULES_WORDING):
                if key == heading:
                    WORDING_USED.add(at)
                    if text.count(old) != 1:
                        raise AssertionError("the frozen piece %s holds %r %d times, not once" % (key, old, text.count(old)))
                    text = text.replace(old, new)
                    done = True
            pieces[module][i] = (key, text)
    return done


# D40's fixed list, in the order it is applied; every entry must apply in at least one scenario.
ALLOWED = [
    ("the rigger-rules table moves to rigger-core and merges the three tables", _merged_table),
    ("the reviewer slot names the review module, whose trigger row joins the merged table", _review_row_joins),
    ("the testing slot names the testing module", _testing_cell),
    ("the rigger-windows table section goes", _windows_table_goes),
    ("the rigger-wp section keeps its sentence under a new heading", _wp_sentence),
    ("rigger-windows' rules module is rigger-platform, Windows only, without its preamble", _windows_becomes_platform),
    ("rigger-core gains ## Slots for the main session", _slots_section),
    ("subagents get rigger-core's root line", _core_root_for_subagents),
    ("## Plans: main session names the table, not the slots", _plans_wording),
    ("the process-optimisation plan's rule wording", _rules_wording),
    ("the lo-fi trap leaves ## Plans: main session for the web-ui-traps skill", _lofi_leaves_plans),
    ("the web-ui-traps trigger row names lo-fi screens", _ui_row_names_lofi),
    ("the state-file section sends work items through the state tool", _state_items),
    ("the safe-edit wording names rigger-testing's safe_edit.py", _safe_edit_wording),
]


def apply_allowed(scenario, roots: set, pieces: dict) -> List[str]:
    """Apply ALLOWED in place to a normalised baseline's roots and pieces; return the names of the entries used."""
    used = [name for name, effect in ALLOWED if effect(scenario, roots, pieces)]
    for module in [m for m, p in pieces.items() if not p]:
        del pieces[module]
    return used


@dataclass(frozen=True)
class Scenario:
    id: str
    event: str = "SessionStart"
    source: Optional[str] = "startup"
    agent: Optional[str] = None
    layout: str = "windows"  # or "macos": without rigger-platform
    eol: str = "lf"
    rules_d: str = ""  # "", "hostile", "main_budget" or "override"
    drop: str = ""
    talk: bool = False
    discovery: str = "installed"  # or "dirs": RIGGER_MODULE_DIRS with an empty installed_plugins.json
    mark_personal: bool = True
    stub: bool = True  # the superpowers stub is installed and enabled

    @property
    def subagent(self) -> bool:
        return self.event == "SubagentStart"

    def modules(self) -> List[str]:
        return [m for m in WINDOWS_MODULES if not (self.layout == "macos" and m == "rigger-platform")]

    def plugins_with_rules(self) -> List[str]:
        # The frozen baseline calls rigger-platform rigger-windows.
        return [m for m in gb.PLUGINS_WITH_RULES
                if ("rigger-platform" if m == "rigger-windows" else m) in self.modules()]

    def baseline_key(self) -> tuple:
        return (self.event, self.source, self.agent, self.layout, self.eol, self.rules_d, self.drop, self.talk)


def scenario_list() -> List[Scenario]:
    events = [("startup", "SessionStart", "startup", None), ("clear", "SessionStart", "clear", None),
              ("compact", "SessionStart", "compact", None), ("resume", "SessionStart", "resume", None)]
    events += [("sub_" + agent.replace(":", "_").replace("-", "_").lower(), "SubagentStart", None, agent)
               for agent in ("general-purpose", "rigger-core:worker") + SKIPPED_AGENTS]
    result = [Scenario("base_" + name, event=event, source=source, agent=agent) for name, event, source, agent in events]
    axes = [("macos", {"layout": "macos"}), ("crlf", {"eol": "crlf"}), ("rules_d", {"rules_d": "hostile"}),
            ("drop_basename", {"drop": "tests.md"}), ("drop_heading", {"drop": "## Tests"}),
            ("drop_git_heading", {"drop": GIT_HEADING}), ("drop_windows", {"drop": "windows.md"}),
            ("talk", {"talk": True}), ("module_dirs", {"discovery": "dirs"})]
    for name, change in axes:
        result.append(Scenario(name + "_startup", **change))
        result.append(Scenario(name + "_sub", event="SubagentStart", source=None, agent="general-purpose", **change))
    result += [
        Scenario("crlf_rules_d_startup", eol="crlf", rules_d="hostile"),
        Scenario("crlf_rules_d_sub", event="SubagentStart", source=None, agent="general-purpose", eol="crlf",
                 rules_d="hostile"),
        Scenario("drop_heading_compact", source="compact", drop="## Tests"),
        Scenario("macos_talk_startup", layout="macos", talk=True),
        # The subagent budget leaves *-main.md files out before counting: c.md fits only there.
        Scenario("main_budget_startup", rules_d="main_budget"),
        Scenario("main_budget_sub", event="SubagentStart", source=None, agent="general-purpose",
                 rules_d="main_budget"),
    ]
    return result


SCENARIOS = scenario_list()
OVERRIDE = Scenario("override_startup", rules_d="override", mark_personal=False)
OVERRIDE_SUB = replace(OVERRIDE, id="override_sub", event="SubagentStart", source=None, agent="general-purpose")
LONE_ROOT = Scenario("lone_root_startup", drop="## Talking to me")
# Spec section 8.2: a rules.d override inherits the audience of the section it replaces (0.4.0 printed it to both).
LESSONS_MINE = b"## Lessons (mine)\n- my lessons words\n"
STATE_MINE = b"## State file for long sessions (mine)\n- my state words\n"
AUD_SUB = Scenario("aud_sub_startup", rules_d="aud_sub", mark_personal=False)
AUD_SUB_SUB = replace(AUD_SUB, id="aud_sub_sub", event="SubagentStart", source=None, agent="general-purpose")
AUD_MAIN = Scenario("aud_main_startup", rules_d="aud_main", mark_personal=False)
AUD_MAIN_SUB = replace(AUD_MAIN, id="aud_main_sub", event="SubagentStart", source=None, agent="general-purpose")
NAMED = [OVERRIDE, OVERRIDE_SUB, LONE_ROOT, AUD_SUB, AUD_SUB_SUB, AUD_MAIN, AUD_MAIN_SUB]
# Review Focus 7: rules.d files named after the sections the merge moves (skills.md) or removes (windows-skills.md).
MY_TABLE = b"## Skill triggers\n- my own table\n"
MY_WINDOWS = b"## Windows skills, loaded before the first step of their kind\n- my windows words\n"
TABLE_OVERRIDES = Scenario("table_overrides_startup", rules_d="table_overrides")
TABLE_OVERRIDES_SUB = replace(TABLE_OVERRIDES, id="table_overrides_sub", event="SubagentStart", source=None,
                              agent="general-purpose")


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def hostile_rules_d(folder: Path) -> None:
    """The plan's hostile set; f.md (9,500 bytes) goes over the cap, and g.md after it must go too."""
    write(folder / "a.md", b"## Alpha zaz\xc3\xb3\xc5\x82\xc4\x87\r\nline one\x01 with a control\r\n\ttabbed\r\n")
    write(folder / "b-main.md", b"## Main only\nmain words, no final newline")
    write(folder / "c.md", b"## Placeholders\n{{slot:testing}} and {{reply_language}}\n\n\n")
    write(folder / "d.md", b"")
    (folder / "e.md").mkdir(parents=True)
    write(folder / "f.md", b"## Big\n" + b"x" * 9492 + b"\n")
    write(folder / "g.md", b"## G\ng123\n")


def to_crlf(tree: Path) -> None:
    for path in tree.glob("*/rules/*.md"):
        write(path, path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))


def child_env(home: Path) -> Dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE_", "HARNESS_", "RIGGER_"))}
    env["HOME"] = str(home)
    return env


class Fixture:
    """The temp layout, every scenario's baseline (phase 1, frozen tree) and the working tree in its place."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="golden-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.project = self.tmp / "project"
        self.project.mkdir()
        self.trees = {eol: self.tmp / eol / "rigger p1 zażółć" / "cache" / MARKET for eol in ("lf", "crlf")}
        self.baselines = {}  # type: Dict[tuple, Dict[str, List[bytes]]]
        self.crlf_md = {}  # type: Dict[str, Tuple[int, int]]
        for eol, tree in self.trees.items():
            for plugin in gb.PLUGINS_WITH_RULES:
                shutil.copytree(str(gb.FIXTURE / "plugins" / plugin), str(tree / plugin))
            if eol == "crlf":
                to_crlf(tree)
        self.crlf_md["frozen"] = self._crlf_counts(self.trees["crlf"])
        started = time.time()
        for scenario in SCENARIOS + NAMED:
            key = scenario.baseline_key()
            if key not in self.baselines:
                self.baselines[key] = self._baseline(scenario)
        self.baseline_seconds = time.time() - started
        for eol, tree in self.trees.items():
            shutil.rmtree(str(tree))
            for plugin in WINDOWS_MODULES:
                shutil.copytree(str(WORK_PLUGINS / plugin), str(tree / plugin),
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            write(tree / STUB / ".claude-plugin" / "plugin.json", json.dumps({"name": STUB}).encode("utf-8"))
            if eol == "crlf":
                to_crlf(tree)
        self.crlf_md["work"] = self._crlf_counts(self.trees["crlf"])

    @staticmethod
    def _crlf_counts(tree: Path) -> Tuple[int, int]:
        """(rules .md files holding CRLF, .sh files holding CR) in a tree."""
        md = sum(1 for p in tree.glob("*/rules/*.md") if b"\r\n" in p.read_bytes())
        sh = sum(1 for p in tree.rglob("*.sh") if b"\r" in p.read_bytes())
        return md, sh

    def config_dir(self, scenario: Scenario, side: str) -> Path:
        folder = self.tmp / "config" / side / scenario.id
        if scenario.rules_d == "hostile":
            hostile_rules_d(folder / "rigger" / "rules.d")
        elif scenario.rules_d == "override":
            write(folder / "rigger" / "rules.d" / "tests.md", MINE)
        elif scenario.rules_d == "aud_sub":
            write(folder / "rigger" / "rules.d" / "lessons-subagent.md", LESSONS_MINE)
        elif scenario.rules_d == "aud_main":
            write(folder / "rigger" / "rules.d" / "state-file.md", STATE_MINE)
        elif scenario.rules_d == "table_overrides":
            write(folder / "rigger" / "rules.d" / "skills.md", MY_TABLE)
            write(folder / "rigger" / "rules.d" / "windows-skills.md", MY_WINDOWS)
        elif scenario.rules_d == "main_budget":
            write(folder / "rigger" / "rules.d" / "b-main.md", b"## Main budget\n" + b"m" * 5985 + b"\n")
            write(folder / "rigger" / "rules.d" / "c.md", b"## After main\n" + b"c" * 3986 + b"\n")
        return folder

    def _baseline(self, scenario: Scenario) -> Dict[str, List[bytes]]:
        env = child_env(self.home)
        env["CLAUDE_CONFIG_DIR"] = str(self.config_dir(scenario, "baseline-%d" % len(self.baselines)))
        if scenario.drop:
            env["HARNESS_RULES_DROP"] = scenario.drop
        if scenario.talk:
            env.update(TALK_ENV)
        return gb.run_baseline(self.trees[scenario.eol], scenario.plugins_with_rules(), scenario.event,
                               scenario.source, scenario.agent, env, cwd=self.project)

    def tree(self, scenario: Scenario) -> Path:
        return self.trees[scenario.eol]

    def root_names(self, scenario: Scenario) -> Dict[str, str]:
        return {"Plugin root: " + gb.root_text(self.tree(scenario) / m): m for m in scenario.modules()}

    def new_config(self, scenario: Scenario) -> Path:
        """A config dir as a session sees it: installed and enabled plugins, the talk store, rules.d."""
        config = self.config_dir(scenario, "new")
        tree = self.tree(scenario)
        installed = {} if scenario.discovery == "dirs" else {
            "%s@%s" % (m, MARKET): [{"scope": "user", "installPath": str(tree / m), "version": "0.4.0"}]
            for m in scenario.modules()}
        if scenario.discovery != "dirs" and scenario.stub:
            installed[STUB_KEY] = [{"scope": "user", "installPath": str(tree / STUB), "version": "1.0.0"}]
        write(config / "plugins" / "installed_plugins.json",
              json.dumps({"version": 2, "plugins": installed}).encode("utf-8"))
        settings = {"enabledPlugins": {"%s@%s" % (m, MARKET): True for m in scenario.modules()}}
        if scenario.stub:
            settings["enabledPlugins"][STUB_KEY] = True
        if scenario.talk:
            market = "inline" if scenario.discovery == "dirs" else MARKET
            settings["pluginConfigs"] = {"rigger-talk@" + market: {"options": TALK_STORE}}
        write(config / "settings.json", json.dumps(settings).encode("utf-8"))
        return config

    def new_env(self, scenario: Scenario, config: Path) -> Dict[str, str]:
        env = child_env(self.home)
        env["CLAUDE_CONFIG_DIR"] = str(config)
        env["CLAUDE_PLUGIN_ROOT"] = gb.root_text(self.tree(scenario) / "rigger-core")
        env["CLAUDE_PROJECT_DIR"] = str(self.project)
        if scenario.drop:
            env["HARNESS_RULES_DROP"] = scenario.drop
        if scenario.discovery == "dirs":
            dirs = [self.tree(scenario) / m for m in scenario.modules()] + ([self.tree(scenario) / STUB]
                                                                           if scenario.stub else [])
            env["RIGGER_MODULE_DIRS"] = os.pathsep.join(str(path) for path in dirs)
        return env

    def assembler(self, scenario: Scenario, env: Dict[str, str], args: List[str], stdin: bytes = b"") -> \
            Tuple[int, bytes]:
        script = self.tree(scenario) / "rigger-core" / "tools" / "assemble" / "assemble.py"
        done = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(script)] + args, input=stdin,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=str(self.project),
                              timeout=60)
        if done.stderr:
            raise AssertionError("assemble.py %s wrote to stderr: %r" % (args, done.stderr[:2000]))
        return done.returncode, done.stdout

    def run_new(self, scenario: Scenario) -> Tuple[bytes, bytes, Path, bytes]:
        """(--render output, the hook parts joined, config dir, --render output without --mark-personal) of the
        working tree's assembler."""
        config = self.new_config(scenario)
        env = self.new_env(scenario, config)
        session = "golden-" + scenario.id.replace("_", "-")
        startup = gb.hook_input("SessionStart", "startup", None, session, self.project)
        if scenario.source == "compact" or scenario.subagent:
            # The session started first: part 1 on startup writes the snapshot compact and subagents read.
            code, _ = self.assembler(scenario, env, ["--part", "1"], startup)
            if code != 0:
                raise AssertionError("startup part 1 exited %d" % code)
        if scenario.source == "compact":
            render_args = ["--render", "--source", "compact", "--session-id", session]
        elif scenario.subagent:
            render_args = ["--render", "--subagent", "--agent-type", scenario.agent]
        else:
            render_args = ["--render", "--source", scenario.source]
        if scenario.mark_personal and scenario.source != "compact":
            render_args.append("--mark-personal")
        code, rendered = self.assembler(scenario, env, render_args)
        if code != 0:
            raise AssertionError("%s exited %d" % (render_args, code))
        plain = rendered
        if "--mark-personal" in render_args:
            plain_args = [arg for arg in render_args if arg != "--mark-personal"]
            code, plain = self.assembler(scenario, env, plain_args)
            if code != 0:
                raise AssertionError("%s exited %d" % (plain_args, code))

        count = SUBAGENT_PARTS if scenario.subagent else SESSION_PARTS
        stdin = gb.hook_input(scenario.event, scenario.source, scenario.agent, session, self.project)
        flag = ["--subagent"] if scenario.subagent else []
        with ThreadPoolExecutor(max_workers=count) as pool:
            parts = list(pool.map(lambda i: self.assembler(scenario, env, ["--part", str(i)] + flag, stdin),
                                  range(1, count + 1)))
        joined = b""
        for index, (code, out) in enumerate(parts, 1):
            if code != (0 if out else 10):
                raise AssertionError("--part %d exited %d with %d bytes" % (index, code, len(out)))
            joined += gb.decode_subagent(out) if scenario.subagent else out
        return rendered, joined, config, plain


FIXTURE = None  # type: Optional[Fixture]


def setUpModule():
    global FIXTURE
    FIXTURE = Fixture()


def tearDownModule():
    if FIXTURE is not None:
        shutil.rmtree(str(FIXTURE.tmp), True)


def keys(pieces: List[Tuple[str, bytes]]) -> List[str]:
    return [key for key, _ in pieces]


class GoldenTest(unittest.TestCase):
    maxDiff = None

    def compare(self, scenario: Scenario):
        baseline = FIXTURE.baselines[scenario.baseline_key()]
        old_roots, old = gb.normalize(baseline, scenario.subagent)
        rendered, joined, config, plain = FIXTURE.run_new(scenario)
        names = FIXTURE.root_names(scenario)
        new_roots, new = gb.normalize_render(rendered, names)
        self.assertNotIn(b"\r", rendered + joined, "CR in the assembler's output")
        self.check_preconditions(scenario, baseline, old_roots, old, config)
        apply_allowed(scenario, old_roots, old)
        self.assertEqual(new_roots, old_roots, "root-line sets differ")
        self.assertEqual(new, old, "module pieces differ")
        if scenario.rules_d:
            # Personal text carries no marker in the parts: they must give the unmarked --render, root lines aside.
            self.assertEqual(gb.without_root_lines(joined), gb.without_root_lines(plain),
                             "hook parts differ from the unmarked --render")
        else:
            # The hook path: every part as Claude Code runs it, joined (personal text carries no marker).
            part_roots, from_parts = gb.normalize_render(joined, names)
            self.assertEqual(part_roots, old_roots, "root-line sets of the hook parts differ")
            self.assertEqual(from_parts, old, "module pieces of the hook parts differ")

    def check_preconditions(self, scenario, baseline, old_roots, old, config):
        """Each axis really applied to the baseline, so equality cannot pass on two empty sides."""
        quiet = scenario.source == "resume" or scenario.agent in SKIPPED_AGENTS
        if quiet:
            self.assertEqual(old, {})
            self.assertEqual(old_roots, set())
            self.assertTrue(all(out == b"" for outs in baseline.values() for out in outs))
            return
        self.assertIn("rigger-rules", old)
        rules = keys(old["rigger-rules"])
        if scenario.subagent:
            self.assertNotIn("rigger-core", old, "state-file.md is main-only")
            self.assertNotIn("## Working environment", rules)
        else:
            self.assertIn("## Working environment", rules)
            self.assertIn("rigger-core", old)
        if scenario.layout == "macos":
            self.assertNotIn("rigger-windows", old)
        else:
            self.assertIn("rigger-windows", old)
        if scenario.eol == "crlf":
            self.assertEqual(FIXTURE.crlf_md["frozen"], (19, 0))
            self.assertEqual(FIXTURE.crlf_md["work"], (18, 0))  # windows-skills.md is gone (D38)
        if scenario.rules_d == "hostile":
            personal = b"".join(v for _, v in old["personal"])
            self.assertIn(b"rules_extra: cannot read e.md\n", personal)
            self.assertIn(b"rules_extra: left out over the hook cap: f.md, g.md\n", personal)
            self.assertIn(b"{{slot:testing}} and {{reply_language}}\n", personal)
            self.assertNotIn(b"\x01", personal)
            self.assertEqual(b"main words" in personal, not scenario.subagent)
        elif scenario.rules_d == "main_budget":
            personal = b"".join(v for _, v in old["personal"])
            if scenario.subagent:
                self.assertEqual(keys(old["personal"]), ["## After main"])
            else:
                self.assertEqual(keys(old["personal"]), ["## Main budget"])
                self.assertTrue(personal.endswith(b"rules_extra: left out over the hook cap: c.md\n"))
        else:
            self.assertNotIn("personal", old)
        if scenario.drop in ("tests.md", "## Tests"):
            self.assertNotIn("## Tests", rules)
        if scenario.drop == GIT_HEADING:
            self.assertNotIn(GIT_HEADING, rules)
            self.assertIn("## Tests", rules)
        if scenario.drop == "windows.md":
            self.assertEqual(keys(old["rigger-windows"]), ["## Windows skills, loaded before the first step of their kind"])
        elif scenario.layout == "windows":
            self.assertIn("## Windows shell", keys(old["rigger-windows"]))
        if not scenario.drop:
            self.assertIn("## Tests", rules)
            self.assertIn(GIT_HEADING, rules)
        if scenario.talk and not scenario.subagent:
            talk = b"".join(v for _, v in old["rigger-talk"])
            self.assertIn(TALK_LANGUAGE.encode("utf-8"), talk)
            self.assertIn(b"7", talk)
        if scenario.source == "compact" or scenario.subagent:
            session = "golden-" + scenario.id.replace("_", "-")
            self.assertTrue((config / "rigger" / "state" / (session + ".resolved.json")).is_file(),
                            "startup part 1 wrote no snapshot")
        if scenario.discovery == "dirs":
            data = json.loads((config / "plugins" / "installed_plugins.json").read_bytes().decode("utf-8"))
            self.assertEqual(data["plugins"], {})

    # --- named tests ---------------------------------------------------------------------------

    def test_windows_layout_is_every_shipped_plugin_but_the_shell_guard_filler(self):
        """D84: rigger-windows is gone, so the Windows layout is the marketplace's list and the plugin folders without
        rigger-shellwise, which no golden layout installs (its shell-guard row stays empty)."""
        market = json.loads((gb.ROOT / ".claude-plugin" / "marketplace.json").read_bytes().decode("utf-8"))
        listed = sorted(entry["name"] for entry in market["plugins"])
        folders = sorted(path.parent.parent.name for path in WORK_PLUGINS.glob("*/.claude-plugin/plugin.json"))
        layout = sorted(WINDOWS_MODULES + ("rigger-shellwise",))
        self.assertEqual(listed, layout)
        self.assertEqual(folders, layout)

    def test_baseline_ran_every_handler(self):
        """Control: the windows startup baseline holds 19 handler outputs; rigger-rules' 12 share one root line."""
        baseline = FIXTURE.baselines[SCENARIOS[0].baseline_key()]
        self.assertEqual(sum(len(outs) for outs in baseline.values()), 19)
        firsts = [out.split(b"\n", 1)[0] for out in baseline["rigger-rules"]]
        self.assertEqual(len(firsts), 12)
        self.assertEqual(len(set(firsts)), 1)
        self.assertTrue(firsts[0].startswith(b"Plugin root: ") and firsts[0].endswith(b"/rigger-rules"))
        self.assertIn("rigger p1 zażółć".encode("utf-8"), firsts[0])

    def test_accidental_override_is_the_only_difference(self):
        """rules.d/tests.md replacing tests.tests: the piece moves into rigger-rules, and part 1 starts with a notice."""
        for scenario in (OVERRIDE, OVERRIDE_SUB):
            with self.subTest(scenario.id):
                old_roots, old = gb.normalize(FIXTURE.baselines[scenario.baseline_key()], scenario.subagent)
                self.assertEqual(old["personal"], [("## Tests", MINE)])
                apply_allowed(scenario, old_roots, old)
                expected = {m: list(p) for m, p in old.items() if m != "personal"}
                at = keys(expected["rigger-rules"]).index("## Tests")
                expected["rigger-rules"][at] = ("## Tests", MINE)
                expected[gb.HEAD] = [(gb.PREAMBLE, OVERRIDE_NOTICE)]
                rendered, joined, _, _ = FIXTURE.run_new(scenario)
                names = FIXTURE.root_names(scenario)
                new_roots, new = gb.normalize_render(rendered, names)
                self.assertEqual(new_roots, old_roots)
                self.assertEqual(new, expected)
                self.assertTrue(joined.startswith(OVERRIDE_NOTICE), joined[:200])
                self.assertEqual(gb.normalize_render(joined, names), (old_roots, expected))

    def check_narrowing(self, scenarios, words, notice, reaches, owner):
        """0.4.0 printed the rules.d `words` to both audiences; the assembler prints them to `reaches` only, under
        the replaced section's module `owner`, and the other audience gets the override `notice` instead."""
        for scenario in scenarios:
            _, old = gb.normalize(FIXTURE.baselines[scenario.baseline_key()], scenario.subagent)
            self.assertTrue(any(words in v for _, v in old.get("personal", [])),
                            "%s: 0.4.0 printed no %r" % (scenario.id, words))
        for scenario in scenarios:
            rendered, joined, _, _ = FIXTURE.run_new(scenario)
            audience = "subagent" if scenario.subagent else "session"
            for name, out in (("--render", rendered), ("hook parts", joined)):
                where = "%s, %s" % (scenario.id, name)
                if audience == reaches:
                    _, new = gb.normalize_render(out, FIXTURE.root_names(scenario))
                    self.assertTrue(any(words in v for _, v in new.get(owner, [])), where)
                else:
                    self.assertNotIn(words, out, where)
                    self.assertIn(notice, out, where)

    def test_override_of_a_subagent_only_section_reaches_subagents_only(self):
        """rules.d/lessons-subagent.md replaces rigger-lessons' subagent-only section: the session gets the notice."""
        self.check_narrowing((AUD_SUB, AUD_SUB_SUB), b"my lessons words",
                             b"rigger: rules.d/lessons-subagent.md replaces rule lessons-subagent.lessons\n",
                             "subagent", "rigger-lessons")

    def test_override_of_a_main_only_section_reaches_the_session_only(self):
        """rules.d/state-file.md replaces rigger-core's main-only section: subagents get the notice."""
        self.check_narrowing((AUD_MAIN, AUD_MAIN_SUB), b"my state words",
                             b"rigger: rules.d/state-file.md replaces rule state-file.state-file-for-long-sessions\n",
                             "session", "rigger-core")

    def test_every_allowed_difference_applies_somewhere(self):
        used = set()
        WORDING_USED.clear()
        for scenario in SCENARIOS + NAMED:
            roots, pieces = gb.normalize(FIXTURE.baselines[scenario.baseline_key()], scenario.subagent)
            used.update(apply_allowed(scenario, roots, pieces))
        self.assertEqual([name for name, _ in ALLOWED if name not in used], [])
        self.assertEqual([i for i in range(len(RULES_WORDING)) if i not in WORDING_USED], [])

    def test_merged_table_holds_every_row_of_the_three_tables(self):
        """D40: the 13 rows of the frozen tables and the review module's row, as a multiset, then in D38's order."""
        frozen = {}
        for module, name in (("rigger-rules", "skills.md"), ("rigger-windows", "windows-skills.md"),
                             ("rigger-wp", "wp-skills.md")):
            lines = (gb.FIXTURE / "plugins" / module / "rules" / name).read_bytes().splitlines(True)
            frozen[module] = [line for line in lines if line.startswith(b"| ") and line != b"| Before | Skill |\n"]
        # The testing slot's cell names the testing module, and the UI row names lo-fi screens (ALLOWED).
        frozen["rigger-rules"] = [line.replace(b"`rigger-core:testing`", b"`rigger-testing:testing`")
                                  .replace(UI_ROW_OLD, UI_ROW_NEW) for line in frozen["rigger-rules"]]
        self.assertEqual([len(frozen[m]) for m in ("rigger-rules", "rigger-windows", "rigger-wp")], [8, 3, 2])
        frozen["rigger-windows"] = [row.replace(b"`rigger-windows:", b"`rigger-platform:")
                                    for row in frozen["rigger-windows"]]
        shown = frozen["rigger-windows"] if OLD_WINDOWS_ROWS_SHOWN else []
        every = frozen["rigger-rules"] + shown + frozen["rigger-wp"] + [REVIEW_ROW]
        core = [row for row in frozen["rigger-rules"] if b"`superpowers:" not in row]
        self.assertEqual(len(core), 5)
        ordered = (core + shown + [REVIEW_ROW] + frozen["rigger-wp"]
                   + [row for row in frozen["rigger-rules"] if b"`superpowers:" in row])
        for scenario in (SCENARIOS[0], next(s for s in SCENARIOS if s.agent == "general-purpose")):
            with self.subTest(scenario.id):
                rendered, _, _, _ = FIXTURE.run_new(scenario)
                _, new = gb.normalize_render(rendered, FIXTURE.root_names(scenario))
                at = _piece(new, "rigger-core", SKILLS)
                self.assertIsNotNone(at, "rigger-core prints no %s" % SKILLS)
                rows = split_table(new["rigger-core"][at][1])[1]
                self.assertEqual(sorted(rows), sorted(every))
                self.assertEqual(rows, ordered)

    def test_overrides_of_merged_table_sections(self):
        """Review Focus 7: rules.d/skills.md replaces the merged table with the override notice; a
        rules.d/windows-skills.md with the removed heading prints as a personal section."""
        notice = b"rigger: rules.d/skills.md replaces rule skills.skill-triggers\n"
        for scenario in (TABLE_OVERRIDES, TABLE_OVERRIDES_SUB):
            with self.subTest(scenario.id):
                rendered, joined, _, _ = FIXTURE.run_new(scenario)
                _, new = gb.normalize_render(rendered, FIXTURE.root_names(scenario))
                self.assertEqual(new[gb.HEAD], [(gb.PREAMBLE, notice)])
                self.assertEqual(new["personal"], [(SKILLS, MY_TABLE), (WINDOWS_TABLE, MY_WINDOWS)])
                self.assertNotIn(SKILLS, keys(new.get("rigger-core", [])))
                self.assertNotIn(TABLE_HEADER, rendered + joined)
                for text in (notice, MY_TABLE, MY_WINDOWS):
                    self.assertIn(text, joined)

    def test_lone_root_line_is_the_only_root_difference(self):
        """D1: a handler whose every section is dropped prints a lone root line today; the assembler prints none."""
        old_roots, old = gb.normalize(FIXTURE.baselines[LONE_ROOT.baseline_key()], False)
        rendered, joined, _, _ = FIXTURE.run_new(LONE_ROOT)
        names = FIXTURE.root_names(LONE_ROOT)
        new_roots, new = gb.normalize_render(rendered, names)
        talk_root = "Plugin root: " + gb.root_text(FIXTURE.tree(LONE_ROOT) / "rigger-talk")
        self.assertIn(talk_root, old_roots)
        self.assertNotIn("rigger-talk", old)
        apply_allowed(LONE_ROOT, old_roots, old)
        self.assertEqual(old_roots - new_roots, {talk_root})
        self.assertEqual(new_roots - old_roots, set())
        self.assertEqual(new, old)
        self.assertEqual(gb.normalize_render(joined, names), (new_roots, old))


def _make(scenario: Scenario):
    def test(self):
        self.compare(scenario)
    test.__doc__ = "golden scenario %s" % scenario.id
    return test


for _scenario in SCENARIOS:
    setattr(GoldenTest, "test_scenario_" + _scenario.id, _make(_scenario))


if __name__ == "__main__":
    print("# scenarios %d, named tests 9" % len(SCENARIOS))
    sys.stdout.flush()
    started = time.time()
    try:
        program = unittest.main(verbosity=2, exit=False)
    finally:
        print("# golden wall time %.1f s" % (time.time() - started))
    sys.exit(0 if program.result.wasSuccessful() else 1)
