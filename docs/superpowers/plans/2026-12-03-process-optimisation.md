# Process Optimisation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** spend fewer tokens of the weekly window per merged part, and less wall-clock second, by:

- scoping review rounds by evidence
- letting the gate refuse same-tree reruns
- rescaling estimates
- building checkers first
- trimming context cost where the measurement supports it
- making the next comparison measurable

**Architecture:** One tool change: `scripts/gate.py` gains a same-tree refusal, a request line and an
append-only history. Everything else is rule text in:

- `orchestrating-subagents`
- `coordinate.md`
- `tests.md`
- `plans.md`
- the implementer brief template
- Rigger's CLAUDE.md

Each rule change is pinned by the wiring tests. The context rules (Task 6) ship only where Task 1's
measurement meets thresholds fixed in the spec.

**Tech Stack:** Python 3 stdlib (`unittest`, `hashlib`), Markdown rule text.

**Spec:** `docs/superpowers/specs/2026-12-03-process-optimisation-design.md`

Estimate: ~13 agent hours; ~90 lines of code, ~335 of tests, ~85 of rule and doc text, plus ~250
lines of measurement scripts outside the repository. Simpler version (spec, Estimate): Tasks 2, 3
and 4 only.

## Global Constraints

- **Public repository.** Nothing under `plugins/` or `docs/` names a company, a client, a person or
  an absolute personal path. A client project is "a WordPress client build".
- **Gate.**
  - Command: `python -I scripts/gate.py --denylist <file>`, run in the background; read the
    `status.txt` its first line names.
  - This repository's gate has no `--rigger` option.
  - Between fixes: `python -I scripts/run_tests.py --fix-round`, never as the gate.
  - A single test file runs as `python -I <file> [-k <name>]`. `python -I -m unittest <path>` fails
    with `No module named 'tests'` here. `test_token_audit.py` is not a unittest file: it ignores
    `-k` and prints `# all N checks passed`.
  - Before a merge: `python -I scripts/gate.py --verify <status.txt>`.
- **Rule edits.** A change to a rules file or a skill runs
  `python -I plugins/rigger-rules/tests/test_plugin_rules.py` and
  `python -I plugins/rigger-core/tools/drift-lint/tests/test_drift_lint.py` in the same
  round as the edit, and again before the merge. A stale row in
  `plugins/rigger-core/tools/drift-lint/tests/repo-baseline.txt` is a finding.
- **Rule size.** Rule text replaces rule text wherever it can, because every printed line is read
  again on every turn. Each task's report gives the net line change of the files it edits under
  `rules/`, `skills/`, `commands/` and `templates/`.
- **Changelog.** `CHANGELOG.md` `## [Unreleased]` lines are written by the coordinator at each merge,
  never by a task, so the tasks share no file.
- **First line of every brief:** `Job: 2026-12-03-process-optimisation.t<N>.<stage>`, where
  `<stage>` is `build`, `review`, `fix`, `rereview` or `second`.
- **Pilot.** Task 2 is the pilot. After it merges, rescale the remaining estimates by its code and
  test ratios (excluding fixtures and test data) and record them in the state file. This is W3
  applied to this plan.
- **Risk.**
  - Task 2 is Risk full, for the refusal decision only: the check that decides "already passed".
    Every branch of `earlier_pass` and every component of `request_key` gets a red run.
  - Tasks 3-6 are Risk low (rule text).

## Review Focus

- A `denylist: none` pass must never satisfy a run with `--denylist`. The same holds for a
  changed-modules pass against a full run, a changed-modules pass on one `--base` against another,
  and a run with a skipped Linux leg against one where WSL is present. Each must rerun.
- A status file written by the current `gate.py` (no `request` line) must rerun, never refuse.
- The refusal must leave `status.txt` byte-identical. A refusal that rewrites it destroys the
  evidence `--verify` reads.
- A history file that cannot be written (read-only temp folder, locked file) must not fail or skip a
  gate. It prints one `# history not written: <reason>` line.
- The rule text for "a check on the risk floor" must fall back to the `tests.md` class when a project
  has no `## Risk floor` section. It must never fall back to "no second reviewer".

---

### Task 1: Measure context length times turns (W4)

Independent. Writes no repository file.

**Files:**
- Create, outside the repository: the transcript measurement scripts' folder gets
  `context_turns.py`. Its outputs go to a scratch folder named in the brief.
- Read: the transcript corpus the earlier measurement used (same project directories, files with
  mtime ≥ 2026-11-15, the same pinned session list).

**Interfaces:**
- Produces: `context-turns.md` in the scratch folder. It holds a per-role table: role, transcripts,
  turns, mean, p90 and max context per turn, cache read, cache write. It also holds a per-session
  table for long-lived sessions (context at each part boundary) and a brief table (brief tokens,
  share of mean context). It ends with one decision line per candidate:
  `C<n>: ships | does not ship: <measured value> vs <threshold>`.

- [ ] **Step 1: Pin the corpus.** Save the session ids and file sizes of the corpus to
  `corpus.json`. The script refuses to run on 0 files and on any pinned file that is missing.
- [ ] **Step 2: Write known-answer controls first.**
  - One worker transcript and one coordinator transcript whose per-turn context (input + cache read
    + cache write of each unique `message.id`) you compute by hand for the first 5 turns.
  - One resumed or forked transcript, to prove duplicate message ids count once.
  - One side session whose part boundaries you mark by hand from its `turnOrigin: peer` messages.

  The script must reproduce all of these before any table is read.
- [ ] **Step 3: Classify roles.**
  - Coordinator: a top-level session with ≥ 5 Agent calls, or `coordinator: true` in its state
    file.
  - Lane, review or standby: a side session, by its first brief. A standby's first message is the
    `standby: ready` turn.
  - Worker or reviewer: the subagent's `agentType`.

  Control: 3 hits per role read by hand, and one known non-hit per role.
- [ ] **Step 4: Run and fill the tables.** Normalise `\r\n` before any `$`-anchored regex. Mark
  every number `[M]`. Mark computed numbers `[M, derived: a / b]`.
- [ ] **Step 5: Decide C1-C3** against the thresholds in the spec (W4 table), unchanged. A
  threshold may not move after the numbers are read. For C1, also report the median break-even turn
  count, `40 × new context / Δcontext`, and list it against the 200k floor, the 450k hard cap, the
  950k coordinator cap and the 200k reminder. Count the cache write on the first turn after an
  idle gap longer than the cache lifetime, and state C1(c) for the warm case and the expired case
  apart.
- [ ] **Step 6: Report.** Give the path of `context-turns.md`, the decision lines, and the controls
  with their expected and actual values.

Estimate: 2 agent hours; ~250 script lines outside the repository; 0 repository lines.

### Task 2: `gate.py` refuses a same-tree rerun and keeps a history (W2, W6)

Independent of every other task. This is the pilot.

**Files:**
- Modify:
  - `scripts/gate.py`: the docstring (options list), `run_gate`, `main`, `build_parser`, and the
    forwarded-option list for `--snapshot`
  - `CONTRIBUTING.md`: the gate options table, with rows for `--force` and the history file
- Test: `tests/test_gate.py`, a new class `SameTreeTests(TreeRepoCase)`, plus one row each in
  `GateTreeTests` and `PublicGateTests`

**Interfaces:**
- Produces:
  - `request_key(stages: list[list[Leg]], notes: list[str], denylist: Optional[str]) -> str`: a
    64-hex sha256 over every leg's `(name, command, skip)` in order, every note line (the `mode:`
    line carries the changed-modules base, merge base and modules; that leg's command names only the
    list file), and the sha256 of the denylist file's bytes (`"none"` without one). A denylist that cannot be read raises `ValueError`, and `main` turns it
    into `fail_early`.
  - `earlier_pass(status_path: Path, tree: str, request: str) -> Optional[str]`: the last line of the
    file when that line is a pass line ending `tree <tree>` and the file holds exactly one line
    `request <request>`. Otherwise `None`: a missing or unreadable file, no request line, two request
    lines, a fail line or another tree.
  - `HISTORY = "gate-history.tsv"`, at `run_tests.log_path(root).parent.parent / HISTORY`.
  - `append_history(root: Path, tree: str, request: str, outcome: str, forced: bool, seconds: float, path: Optional[Path] = None) -> Optional[str]`:
    appends `<ISO UTC time>\t<root>\t<tree>\t<request>\t<outcome>\t<forced|->\t<seconds>\n`, opened
    in append mode with UTF-8 and LF. It returns `None`, or the line `# history not written: <reason>`.
    `outcome` is one of `pass`, `fail` or `same-tree`.
  - `run_gate(stages, root, out, notes=(), request=None, force=False)`: writes `request <key>` as the
    line after the notes, so `TREE` stays line 1 and the notes line 2 on (the docstring's format and
    `test_notes_follow_the_tree_line` hold). It appends the history line at the end.
  - `--force`: always run. With `--verify` it is a parser error (`--force needs a gate run`).
    `--snapshot` forwards it.
  - The refusal: `main` prints `# status <path>`, then
    `# gate already passed on tree <id>: <earlier pass line> (rerun with --force)`, and returns 0.
    It runs after `build_stages` and before `run_gate`, and does not open `status.txt` for writing.
  - A `TreeError` while computing the current tree means no refusal: the gate runs and fails as it
    does today.

- [ ] **Step 1: Write the failing tests** in `SameTreeTests`. Every test patches `gate.run_stage`
  (and `gate.run_snapshot_child` where `--snapshot` is used), even one that expects a refusal: an
  unpatched mutant runs the whole suite recursively.
  - `test_a_pass_on_the_same_tree_and_request_is_not_rerun`: `run_stage` is not called, the exit is
    0, stdout holds `gate already passed on tree <id>`, the `status.txt` bytes are equal before and
    after, and the history's last line ends `\tsame-tree\t-\t0.0`.
  - `test_force_reruns_the_same_tree`: `run_stage` is called; the history line holds `pass` and
    `forced`.
  - `test_a_changed_modules_pass_on_another_base_reruns`: the same tree and legs, but another `mode:`
    line; it reruns.
  - `test_another_tree_reruns`: add an untracked file, then `run_stage` is called.
  - `test_a_denylist_none_pass_does_not_cover_a_denylist_run`: the first run has no `--denylist`,
    the second has one; it reruns.
  - `test_a_changed_denylist_reruns`: the same path with one byte changed reruns.
  - `test_a_changed_modules_pass_does_not_cover_a_full_run`: it reruns.
  - `test_a_skipped_linux_leg_pass_does_not_cover_a_run_with_wsl`: patch `shutil.which` for `wsl`;
    it reruns.
  - `test_a_status_without_a_request_line_reruns`: a status in today's format reruns.
  - `test_a_failed_last_run_reruns`.
  - `test_two_request_lines_rerun`.
  - `test_a_tree_error_runs_the_gate`.
  - `test_an_unwritable_history_prints_one_line_and_the_gate_still_runs`: point `path` at a
    directory.
  - `test_force_with_verify_is_refused`.
  - `test_snapshot_forwards_force`: the existing forwarded-option test must list it.
  - In `GateTreeTests`: `test_the_request_line_follows_the_notes` (the line after the last note
    matches `^request [0-9a-f]{64}$`; `test_notes_follow_the_tree_line` still passes unchanged).
  - In `PublicGateTests`: `test_every_run_appends_one_history_line`, a pass and a fail, 7
    tab-separated columns each.
- [ ] **Step 2: Run** `python -I tests/test_gate.py -k SameTree -k request_line -k history -v`.
  Expected: FAIL on the new assertions (not on an import error). Paste the `FAILED (failures=…)`
  line.
- [ ] **Step 3: Implement** the interfaces above in `scripts/gate.py`. Update the docstring's option
  list and the `CONTRIBUTING.md` table.
- [ ] **Step 4: Red runs** (Risk full for the refusal decision), each on a copy of the file in a
  worktree, naming the mutation and the failing test:
  1. Drop the request comparison from `earlier_pass`.
  2. Drop the tree comparison.
  3. Accept a fail line.
  4. Drop the denylist hash from `request_key`.
  5. Drop `skip` from `request_key`.
  6. Drop the notes from `request_key`.
  7. Open `status.txt` before the refusal check.
- [ ] **Step 5: Run** `python -I tests/test_gate.py -v`. Expected: all pass, the count
  printed.
- [ ] **Step 6: Gate.** Run `python -I scripts/gate.py --denylist <file>` in the background, then
  run it a second time on the unchanged tree. The second run must print the refusal line within
  seconds. Paste both pass/refusal lines and the two new history lines.
- [ ] **Step 7: Commit.** `git add scripts/gate.py tests/test_gate.py CONTRIBUTING.md && git commit -m "feat(gate): refuse a rerun on a tree that already passed"`

Estimate: 3 agent hours; ~90 code lines, ~220 test lines, ~15 doc lines.

### Task 3: Review rounds scoped by evidence (W1)

Independent of Tasks 1, 2 and 5. Task 4 waits for it, because both edit `orchestrating-subagents`
and `coordinate.md`.

**Files:**
- Modify:
  - `plugins/rigger-core/skills/orchestrating-subagents/SKILL.md`: lines 14-16 (header sentence),
    163-174 (Pre-existing, Critical confirmation, re-review scope, second round, disputed)
  - `plugins/rigger-core/commands/coordinate.md`: lines 109-111 (the Risk-full `move reviewed`
    sentence)
  - `plugins/rigger-rules/rules/tests.md`: lines 14-20 (one sentence naming the risk floor)
  - `CLAUDE.md`: a new `## Risk floor` section
- Test:
  - `plugins/rigger-core/tests/test_core_wiring.py`: lines 238 and 260-270, plus the `tests.md`
    risk-floor assertion. It reads `plugins/rigger-rules/rules/tests.md` from the repository root,
    so this task leaves `test_plugin_rules.py` to Task 5.
  - `plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py`: lines 291-294
  - `plugins/rigger-core/tools/drift-lint/tests/repo-baseline.txt`, if a row goes stale

**Interfaces:**
- Produces: the term **risk floor**, defined once in `tests.md`, which Tasks 4 and 6 use verbatim:

  > The risk floor is that class of checks plus the path and symbol patterns under the project
  > CLAUDE.md's `## Risk floor`; nobody lowers it, and a project without the section uses the class
  > alone.

- [ ] **Step 1: Write the failing tests.** In `test_core_wiring.py`, replace the D65 assertions with:
  - `assertIn("a change that touches a check on the risk floor also gets a second fresh reviewer", header)`
  - `assertNotIn("a Risk-full change also gets a second fresh reviewer", header)`
  - `assertIn("goes to two fresh read-only agents of the `reviewer` slot only when the author disputes it", rounds)`
  - `assertIn("A re-review ends the part's review when it reports no Critical or Important finding in fix-round code", rounds)`
  - `assertIn("A `Pre-existing` finding never opens a round", rounds)`
  - `assertIn("lists `Pre-existing` findings under their own heading", rounds)`, for the re-review
    brief
  - `assertNotIn("or on a Risk-full change", rounds)`

  In `test_coordinate_wiring.py` `test_coordinate_marks_a_full_risk_part_reviewed_after_round_two`,
  rename the test to `..._a_risk_floor_part_...` and assert
  `"For a part that touches a check on the risk floor, `move <part> reviewed` comes after the second round"`.

  In `test_core_wiring.py`, also assert that `tests.md` holds the risk-floor sentence above.
- [ ] **Step 2: Run** the three test files with `-v`. Expected: FAIL on exactly the new assertions.
- [ ] **Step 3: Edit the rule text** to the spec's W1 items 1-6, replacing sentences rather than
  adding new ones.
- [ ] **Step 4: Add `## Risk floor` to `CLAUDE.md`.** List these as path patterns:
  - `plugins/rigger-shellwise/`
  - `plugins/rigger-core/tools/side-session-guard/` (the side-session and turn guards)
  - `scripts/sweep.py` and its denylist control
  - `scripts/gate.py`, the whole file, which also covers Task 2's refusal without waiting for it

  Check each path with `git ls-files` and paste the counts.
- [ ] **Step 5: Run** the three wiring files, `test_plugin_rules` and `test_drift_lint`. Expected: all
  pass. Report the net rule-line change.
- [ ] **Step 6: Commit.** `git add plugins/rigger-core/skills/orchestrating-subagents/SKILL.md plugins/rigger-core/commands/coordinate.md plugins/rigger-rules/rules/tests.md CLAUDE.md plugins/rigger-core/tests/test_core_wiring.py plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py && git commit -m "feat(core): scope later review rounds to the risk floor"`

Estimate: 2 agent hours; 0 code lines, ~40 test lines, ~25 rule lines.

### Task 4: Merge-point gate reuse, batches and the Job line (W2 rules, W6)

Waits for Task 3 (same files). Independent of Task 2: the rule names only the existing `--verify`
and `git rev-parse HEAD^{tree}`.

**Files:**
- Modify:
  - `plugins/rigger-core/commands/coordinate.md`: step 3 (lines 72-75 and the five closing lines,
    84-87) and step 4 (lines 95-103)
  - `plugins/rigger-core/skills/orchestrating-subagents/SKILL.md`: lines 122-125 (Job line) and
    183-184 (merge-point gate)
  - `plugins/rigger-core/templates/implementer-brief.md`: line 9. The first line of the brief
    becomes the bare `Job: <plan>.t<N>.<stage>`, with nothing else on it and no bold:
    `token_audit.py` fullmatches line 1 against `Job: (\S+)`. `token_audit.py job` reads subagent
    transcripts only; side-session briefs carry the same line for the measurement scripts.
- Test:
  - `plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py`, `test_one_owner_of_the_full_gate`
    (256-262)
  - `plugins/rigger-core/tests/test_core_wiring.py`

**Interfaces:**
- Consumes: "risk floor" (Task 3).
- Produces: the side session's closing lines gain `the tree id its gate passed on`. The merge-point
  evidence is the reused pass line or the batch gate's pass line.

- [ ] **Step 1: Write the failing tests.**
  - In `test_one_owner_of_the_full_gate`, keep `"A side session runs the full gate on its branch before it reports"`
    and replace the "once per merge point" assertion with:
    - `"when the merged tree equals the tree its gate passed on, that pass is the merge-point gate"`
    - `"Parts ready together merge as one batch on a candidate branch"`
    - `"the integration branch fast-forwards only on a green batch gate"`
    - `"a red batch sends back the part whose files the failing tests name"`
  - Assert the closing-lines sentence names the tree id.
  - In `test_core_wiring.py`:
    - assert `"Every brief's first line is `Job: <plan>.<task>.<stage>`"`
    - assert the stage list `build`, `review`, `fix`, `rereview`, `second`
    - assert the template's first line after `## Brief` is exactly `Job: <plan>.t<N>.<stage>`
- [ ] **Step 2: Run** both files `-v`. Expected: FAIL on exactly the new assertions.
- [ ] **Step 3: Edit the text** to the spec's W2 coordinator change and W6 item 1. Replace "you run
  the full gate only once per merge point" and the optional Job paragraph rather than adding beside
  them.
- [ ] **Step 4: Run** both files, `test_plugin_rules`, `test_drift_lint` and
  `python -I plugins/rigger-core/tools/token-audit/tests/test_token_audit.py` (the whole file).
  The last proves that a dotted id such as `plan.t3.review` is read; add that row to the existing
  `agent-yes-*` table if missing, and show it red first by changing the expected id. Expected: all
  pass.
- [ ] **Step 5: Commit.** `git add plugins/rigger-core/commands/coordinate.md plugins/rigger-core/skills/orchestrating-subagents/SKILL.md plugins/rigger-core/templates/implementer-brief.md plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py plugins/rigger-core/tests/test_core_wiring.py plugins/rigger-core/tools/token-audit/tests/test_token_audit.py && git commit -m "feat(core): reuse a same-tree gate at merge points and batch ready parts"`

Estimate: 1.5 agent hours; 0 code lines, ~30 test lines, ~20 rule lines.

### Task 5: Rescale estimates and build checkers first (W3, W5)

Independent of Tasks 1-4.

**Files:**
- Modify: `plugins/rigger-rules/rules/plans.md`: lines 11-13, plus one new bullet
- Test: `plugins/rigger-rules/tests/test_plugin_rules.py`, a new class `PlansRuleTests`

- [ ] **Step 1: Write the failing tests.** Assert `plans.md` holds:
  - `"After the pilot task merges, rescale the remaining estimates by the observed ratio"`
  - `"code and tests apart"`
  - the exclusion list `"fixtures, `.po`/`.pot`, lock files and build output"`
  - `"record the ratio in the state file"`
  - `"the twice-its-estimate rule then compares against the rescaled estimate"`
  - `"split only where a reviewer could meaningfully reject one task while approving its neighbor"`,
    the superpowers wording, quoted
  - `"Task 1 of a plan builds the cheap machine checks later tasks rely on"`
  - `"expected values of low-risk tests are written in the plan"`

  Assert that `"stops and reports before going on"` is still present.
- [ ] **Step 2: Run** `python -I plugins/rigger-rules/tests/test_plugin_rules.py -k Plans -v`.
  Expected: FAIL on exactly those assertions.
- [ ] **Step 3: Edit `plans.md`** to the spec's W3 and W5 changes.
- [ ] **Step 4: Run** `test_plugin_rules` and `test_drift_lint` in full. Expected: pass. Report the
  net rule-line change.
- [ ] **Step 5: Commit.** `git add plugins/rigger-rules/rules/plans.md plugins/rigger-rules/tests/test_plugin_rules.py && git commit -m "feat(rules): rescale estimates after the pilot and build checkers first"`

Estimate: 1 agent hour; 0 code lines, ~15 test lines, ~10 rule lines.

### Task 6: Context rules the measurement supports (W4)

Waits for Task 1 (its decision lines) and Task 4 (same files). It ships only the candidates Task 1
marked `ships`.

**Files:** only those a shipped candidate needs.
- C1 and C2: `plugins/rigger-core/commands/coordinate.md` (step 4, step 5),
  `plugins/rigger-core/skills/orchestrating-subagents/SKILL.md` (Briefs)
- C3: `plugins/rigger-core/templates/implementer-brief.md`
- Tests: the wiring tests of those files

**Interfaces:**
- Consumes: `context-turns.md` decision lines, and C1's N and T taken from the measured medians
  (Task 1, Step 5).

- [ ] **Step 1: Quote** the decision lines and the measured values. A candidate marked
  `does not ship` gets no text, and the report says why in one line each.
- [ ] **Step 2: Write the failing wiring assertion** per shipped candidate, with N and T as measured
  and the spec's rule shape. Run it: FAIL.
- [ ] **Step 3: Edit the rule text.** Before writing a C1 threshold, list it against the 200k floor,
  the 450k hard cap, the 950k coordinator cap and the 200k context reminder. A threshold at or above
  a cap is refused.
- [ ] **Step 4: Run** the wiring files, `test_plugin_rules` and `test_drift_lint`. Expected: pass.
  Report the net rule-line change.
- [ ] **Step 5: Commit.** `feat(core): <the shipped context rule>`, one commit per shipped candidate.

Estimate: 1.5 agent hours if all three ship; 0 code lines, ~30 test lines, ~15 rule lines. Zero if
none ships.

### Task 7: Re-measure with the same scripts

Waits for every other task to be merged, and for a comparable window: one plan of 10 or more parts
run under the new rules, briefed with Job lines.

**Files:** none in the repository. It uses the transcript measurement scripts, with
`context_turns.py` from Task 1, over the new window's pinned corpus. It also reads the gate history
file, the coordinator's `parts.json` history and the state file's `## Findings` and estimate ratio
lines.

- [ ] **Step 1: Pin the new corpus** (session ids and sizes). Rerun the known-answer controls of the
  original measurement and Task 1; all must match.
- [ ] **Step 2: Rerun** the same counts: reviewer runs by class, later-round share of reviewer output,
  cache read and wall-hours, gate runs, same-tree reruns, cache read per message per role, and
  estimate ratios. Add the new sources:
  - same-tree refusals from the history file
  - per-stage tokens grouped by Job stage (research Measurement 1)
  - per-stage wall-clock from `parts.json` `history` (Measurement 2)
  - branch gate versus merge-point gate catches (Measurement 3)
  - findings per pass, including what second reviewers found that the first did not (Measurement 4)
- [ ] **Step 3: Compare** with the baseline in the spec's evidence tables, normalised per merged part.
  Mark each number `[M]` and each ratio `[M, derived]`. The thresholds are fixed here, before
  reading:
  - W1 holds if the later-round share of reviewer output falls below 25% and no post-merge fix
    touches a check on the risk floor.
  - W2 holds if same-tree reruns are 0 outside `--force` runs.
  - W4 holds if cache read per message for the roles a shipped candidate targets falls by at least
    15%.
- [ ] **Step 4: Report.** One comparison table, the decision per workstream (keep, revise or revert),
  and the window's limits: one plan is an anecdote, and the report says so.

Estimate: 2 agent hours; 0 repository lines.

## Order and independence (for `/rigger-core:coordinate`)

| Lane | Tasks | Waits on | Why |
|---|---|---|---|
| A | 1, then 6 | Task 6 also waits on Task 4 | 6 needs 1's decisions and 4's files |
| B | 2 | none | only `scripts/gate.py`, `tests/test_gate.py`, `CONTRIBUTING.md` |
| C | 3, then 4 | none | both edit `orchestrating-subagents` and `coordinate.md` |
| D | 5 | none | only `plans.md` and `test_plugin_rules.py` |
| (after all) | 7 | every merge and a 10-part plan | re-measurement |

Tasks 1, 2, 3 and 5 start at once. Task 2 is the pilot for the estimate rescale. Merge points follow
Task 4's own rule once it has merged, and the gate's refusal once Task 2 has merged.
