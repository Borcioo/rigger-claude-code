# Process Optimisation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** spend fewer tokens of the weekly window per merged part, and less wall-clock second, by:

- a review stop rule with two finding tags, tooled in `coord_state.py`
- a two-way risk-floor list
- letting the gate refuse same-tree reruns
- one pull request per batch
- rescaled estimates and checkers built first
- context rules only where the measurement supports them
- making the next comparison measurable

**Architecture:** Three tool changes:

- `scripts/gate.py`: same-tree refusal, request hash, history under the git common dir
- `coord_state.py`: `--replan` for a second fix round
- `tests/test_risk_floor.py`: the floor list against every `hooks.json` handler

Everything else is rule text, pinned by the wiring tests. The context rules (Task 8) ship only
where Task 1's measurement meets the thresholds the spec fixes.

**Tech Stack:** Python 3 stdlib (`unittest`, `hashlib`, `os`), Markdown rule text.

**Spec:** `docs/superpowers/specs/2026-12-03-process-optimisation-design.md`

Estimate: ~19 agent hours; ~210 lines of code, ~630 of tests, ~127 of rule and doc text, plus ~400
lines of measurement scripts outside the repository. Per-task cap: 4 agent hours. Simpler version:
see the spec, Estimate.

## Global Constraints

- **Public repository.** Nothing under `plugins/`, `docs/` or `site/` names a company, a client, a
  person or an absolute personal path. A client project is "a WordPress client build".
- **Gate.**
  - Command: `python -I scripts/gate.py --denylist <file>`, run in the background; read the
    `status.txt` its first line names.
  - This repository's gate has no `--rigger` option.
  - Between fixes: `python -I scripts/run_tests.py --fix-round`, never as the gate.
  - Before a merge: `python -I scripts/gate.py --verify <status.txt>`.
- **Running one test file.** Use `python -I <file> [-k <name>]`.
  - `python -I -m unittest <path>` fails here with `No module named 'tests'`.
  - `test_token_audit.py` is not a unittest file: it ignores `-k` and prints
    `# all N checks passed`.
- **Rule edits.**
  - A change to a rules file or a skill runs `python -I plugins/rigger-rules/tests/test_plugin_rules.py`
    and `python -I plugins/rigger-core/tools/drift-lint/tests/test_drift_lint.py` in the same round
    as the edit, and again before the merge.
  - A stale row in `plugins/rigger-core/tools/drift-lint/tests/repo-baseline.txt` is a finding.
  - Rules are injected in parts under a 9,000-byte cap (`test_plugin_rules.py:46`). Each task
    reports the net byte change of every rules file it edits.
- **Rule size.** Rule text replaces rule text wherever it can, because every printed line is read
  again on every turn.
- **Changelog.** `CHANGELOG.md` `## [Unreleased]` lines are written by the coordinator on the
  batch's candidate branch, never by a task.
- **First line of every brief:** the bare line
  `Job: 2026-12-03-process-optimisation.t<N>.<stage>`, where `<stage>` is `build`, `review`, `fix`,
  `rereview` or `second`.
- **Pilots.** The first code task to merge (Task 2 or 3) is the pilot for code tasks, and the first
  rule-text task (Task 4, 5 or 7) the pilot for rule text. After each, rescale the remaining tasks
  of that kind from its build report, code and tests apart, excluding fixtures and test data, and
  record the ratios in the state file.
- **Risk.**
  - Task 2's refusal decision, Task 3's round counter and Task 4's floor test are on the floor:
    every branch, every key component and both test directions get a red run.
  - The rest is Risk low.

## Review Focus

- A pass under one environment must never satisfy a run under another. These must each rerun:
  `denylist: none` vs a denylist; changed-modules vs full; another `--base`; a skipped Linux leg vs
  WSL present; another Python version; another platform; a newly installed `sh`, `pwsh`, `node`,
  `shellcheck` or `php`; a pass older than 24 h.
- The refusal leaves `status.txt` byte-identical. A refusal that rewrites it destroys the evidence
  `--verify` reads.
- Two gates appending history at once never produce a torn or merged line. A history that cannot be
  written never fails or skips a gate.
- A finding in a part's own range (between its merge base and its head) never merges unfixed, even
  when a re-review's reviewer tags it Pre-existing against the pre-fix head.
- A new hook handler with no floor pattern, or a floor pattern that matches no file, makes a test
  red.

---

### Task 1: Measure context, fix rounds and the session-start prefix (W4)

Independent. Writes no repository file.

**Files:**
- Create, outside the repository: `context_turns.py` in the transcript measurement scripts' folder.
  Its outputs go to a scratch folder named in the brief.
- Read: the transcript corpus of the earlier measurement (same directories, mtime ≥ 2026-11-15, the
  same pinned session list), `plugins/rigger-core/hooks/hooks.json` (caps),
  `plugins/rigger-core/tools/token-audit/prices.json` (rates).

**Interfaces:**
- Produces `context-turns.md`, holding:
  - the per-role and per-model tables the spec lists under W4, "Task 1 records"
  - the merged-part count of the window: `merged` moves in the coordinators' `parts.json`, plus
    merged task PRs where no coordinator ran
  - the baseline per merged part: weighted cost (per role and total), gate-hours, review rounds,
    fix rounds, and post-merge fix PRs over all merged parts
  - one decision line per candidate:
    `C<n>: ships | does not ship: <measured value> vs <threshold>; projected saving per merged part <value>`

- [ ] **Step 1: Pin the corpus** in `corpus.json` (session ids and sizes). The script refuses to run
  on 0 files and on any pinned file that is missing.
- [ ] **Step 2: Write known-answer controls first.**
  - A worker and a coordinator transcript whose first 5 turns' context you compute by hand.
  - A resumed or forked transcript, to prove duplicate message ids count once.
  - A side session whose part boundaries you mark by hand from its `turnOrigin: peer` messages.
  - A session with a known gap over one hour.
  - A transcript holding a compaction.

  The script reproduces all of these before any table is read.
- [ ] **Step 3: Classify roles.** Coordinator, lane, review, standby, worker (build vs fix by the
  measurement's own regex, marked as an upper bound) and reviewer. Read 3 hits and one known
  non-hit per role by hand.
- [ ] **Step 4: Fill the tables.** Normalise `\r\n` before any `$`-anchored regex. Mark measured
  numbers `[M]` and computed ones `[M, derived: a / b]`.
  - First-turn sources: the bytes of the `part.sh` and other hook outputs in the transcript, against
    the rest.
  - The fresh-session vs compaction comparison: the context after each compaction and the cache
    write it caused, against a fresh session's start and its onboarding turns.
- [ ] **Step 5: Decide C1, C1x, C2, C3 and C4** against the spec's W4 table, unchanged. A threshold
  may not move after the numbers are read.
  - Compute break-evens per model with the `prices.json` rates.
  - Read the caps from `hooks.json` (`--hard-cap 560000 --coordinator-cap 650000`). List C1's T
    against them, the 200k floor and the 200k reminder.
- [ ] **Step 6: Report.** Give the file's path, the decision lines, and every control with its
  expected and actual value.

Estimate: 3 agent hours; ~400 script lines outside the repository; 0 repository lines.

### Task 2: `gate.py` refuses a same-tree rerun and keeps a history (W2, W6)

Independent of every other task.

**Files:**
- Modify:
  - `scripts/gate.py`: docstring, `run_gate`, `main`, `build_parser`, `snapshot_argv` and its
    forwarded-option list
  - `scripts/run_tests.py`: a new `SKIP_TOOLS` tuple
  - `CONTRIBUTING.md`: the gate options table, plus `--force` and the history file
- Test: `tests/test_gate.py`, a new class `SameTreeTests(TreeRepoCase)`, plus rows in
  `GateTreeTests` and `PublicGateTests`; `tests/test_run_tests.py`, one completeness test

**Interfaces:**
- **`run_tests.SKIP_TOOLS`**: `("sh", "pwsh", "node", "shellcheck", "php", "claude", "wsl")`, the
  tools whose absence turns a test file into a SKIP.
- **`request_key(stages, notes, denylist) -> str`**
  (`stages: list[list[Leg]]`, `notes: list[str]`, `denylist: Optional[str]`).
  - A 64-hex sha256 over every leg's `(name, command, skip)` in order and every note line.
  - Plus the sha256 of the denylist bytes (`"none"` without one).
  - Plus `sys.version` and `platform.platform()`.
  - Plus `shutil.which(t)` or `"-"` for each `t` in `SKIP_TOOLS`.
  - An unreadable denylist raises `ValueError`, and `main` turns it into `fail_early`.
- **`earlier_pass(status_path, tree, request, now, max_age=86400) -> Optional[tuple[str, float, int]]`**
  (`status_path: Path`, `tree: str`, `request: str`, `now: float`).
  - Returns (pass line, age in seconds, skipped count) only when all of these hold:
    - the file's mtime is within `max_age`
    - its last line is a pass line ending `tree <tree>`
    - it holds exactly one line `request <request>`
  - Otherwise `None`.
- **`history_path(root) -> Path`**: `<git rev-parse --path-format=absolute --git-common-dir>/rigger-gate/gate-history.tsv`.
  It falls back to `run_tests.log_path(root).parent.parent / "gate-history.tsv"` when git fails.
- **`append_history(path, root, tree, request, outcome, forced, seconds) -> Optional[str]`**
  (`path: Path`, `root: Path`, `tree: str`, `request: str`, `outcome: str`, `forced: bool`,
  `seconds: float`).
  - It writes one line
    `<ISO UTC>\t<root>\t<tree>\t<request>\t<outcome>\t<forced|->\t<seconds>\n` with a single
    `os.write` on an `os.O_APPEND | os.O_CREAT | os.O_WRONLY` descriptor, after creating the folder.
  - It returns `None`, or `# history not written: <reason>`.
  - `outcome` is one of `pass`, `fail` or `same-tree`.
- **`run_gate(stages, root, out, notes=(), request=None, force=False)`**: writes `request <key>`
  after the notes (`TREE` stays line 1, and `test_notes_follow_the_tree_line` holds unchanged). It
  appends history at the end.
- **The refusal.** `main` computes the key after `build_stages`, then runs `earlier_pass` before
  `run_gate` and before anything opens `status.txt` for writing. On a hit it prints:
  - `# status <path>`
  - `# gate already passed on tree <id> <age> ago (skipped <n>): <pass line> (rerun with --force)`
  - `# history <path>`

  It appends a `same-tree` history line and returns 0. A `TreeError` means no refusal.
- **`--force`.**
  - With `--verify` it is a parser error (`--force needs a gate run`).
  - `--snapshot` forwards it only when the commit's `scripts/gate.py` text contains `"--force"`.
    Otherwise it prints `# snapshot: <sha> predates --force; not forwarded`.

- [ ] **Step 1: Stub the new names** so every new test fails on its own assertion, not on an
  `AttributeError` or a parser exit:
  - `SKIP_TOOLS = ()`
  - `request_key` returns `""`
  - `earlier_pass` returns `None`
  - `history_path` returns the temp path
  - `append_history` returns `None` and writes nothing
  - `--force` is accepted and ignored
- [ ] **Step 2: Write the failing tests.** Every test patches `gate.run_stage`, and
  `gate.run_snapshot_child` where `--snapshot` is used, even when it expects a refusal: an unpatched
  mutant runs the suite recursively.
  - **A rerun is refused only on the same tree and request.**
    - `test_a_pass_on_the_same_tree_and_request_is_not_rerun`: `run_stage` is not called, the exit
      is 0, stdout holds `gate already passed on tree <id>` with an age and `skipped 0`, the
      `status.txt` bytes are equal, and the last history line ends `\tsame-tree\t-\t0.0`.
    - `test_force_reruns_the_same_tree`: the history line holds `pass` and `forced`.
    - `test_another_tree_reruns`.
  - **Every request input forces a rerun.**
    - `test_a_denylist_none_pass_does_not_cover_a_denylist_run`.
    - `test_a_changed_denylist_reruns`.
    - `test_a_changed_modules_pass_does_not_cover_a_full_run`.
    - `test_a_changed_modules_pass_on_another_base_reruns`.
    - `test_a_skipped_linux_leg_pass_does_not_cover_a_run_with_wsl`.
    - `test_another_python_version_reruns`: patch `gate.sys.version`.
    - `test_another_platform_reruns`: patch `gate.platform.platform`.
    - `test_a_newly_found_tool_reruns`: patch `shutil.which("sh")` from `None` to a path.
  - **A status that cannot vouch for the tree reruns.**
    - `test_a_pass_older_than_a_day_reruns`: set the mtime back 86,401 s.
    - `test_a_status_without_a_request_line_reruns`.
    - `test_two_request_lines_rerun`.
    - `test_a_failed_last_run_reruns`.
    - `test_a_pass_line_that_is_not_the_last_line_reruns`.
    - `test_a_tree_error_runs_the_gate`.
  - **Bad inputs are refused.**
    - `test_an_unreadable_denylist_fails_early`: a directory as `--denylist`; exit 1, the status
      ends `# gate failed`, and `run_stage` is not called.
    - `test_force_with_verify_is_refused`.
  - **History.**
    - `test_the_history_lives_in_the_git_common_dir`: run from a linked worktree of the test repo;
      the path is under the main repository's git dir.
    - `test_the_history_falls_back_to_temp_without_git`.
    - `test_two_appenders_never_tear_a_line`: two processes append 300 lines each; the file holds
      600 lines of 7 tab-separated columns.
    - `test_an_unwritable_history_prints_one_line_and_the_gate_still_runs`: the path is a directory.
  - **Snapshot.**
    - `test_snapshot_forwards_force_to_a_gate_that_knows_it`.
    - `test_snapshot_drops_force_for_an_older_gate`.
  - In `GateTreeTests`: `test_the_request_line_follows_the_notes`.
  - In `PublicGateTests`: `test_every_run_appends_one_history_line`, a pass and a fail.
  - In `tests/test_run_tests.py`: `test_every_probed_tool_is_in_skip_tools`. Every
    `shutil.which("<name>")` literal in a file under a `tests/` folder is in `SKIP_TOOLS`, except
    `git`, which the gate requires. It fails on 0 files read and has a positive control: a fixture
    file probing `which("zzz")` is reported.
- [ ] **Step 3: Run** `python -I tests/test_gate.py -k SameTree -k request_line -k history` and
  `python -I tests/test_run_tests.py -k skip_tools`. Expected: FAIL on assertions only (no `E`);
  paste the `FAILED (failures=N)` line.
- [ ] **Step 4: Implement** the interfaces above, the docstring and the `CONTRIBUTING.md` table.
- [ ] **Step 5: Red runs.** Mutate a copy in a worktree once per mutation; each must fail a named
  test:
  1. Drop the request comparison.
  2. Drop the tree comparison.
  3. Accept a fail line.
  4. Accept two request lines.
  5. Accept a pass line that is not last.
  6. Drop the age check.
  7. Drop the leg name or command from the key.
  8. Drop `skip`.
  9. Drop the notes.
  10. Drop the denylist hash.
  11. Drop `sys.version`.
  12. Drop `platform.platform()`.
  13. Drop the tool paths.
  14. Ignore `--force`.
  15. Refuse on `TreeError`.
  16. Open `status.txt` before the check.
  17. Write the history line in two `os.write` calls. A race may survive one run: repeat the
      test against this mutant until it is red, at most 20 runs, and state the run count; still
      green after 20, strengthen the test (more lines, a barrier start) before going on.
- [ ] **Step 6: Run** `python -I tests/test_gate.py` and `python -I tests/test_run_tests.py`.
  Expected: OK, count printed.
- [ ] **Step 7: Gate.** Run the gate twice on the unchanged tree; the second must print the refusal
  within seconds. Paste both lines and the two history lines.
- [ ] **Step 8: Commit.** `git add scripts/gate.py scripts/run_tests.py tests/test_gate.py tests/test_run_tests.py CONTRIBUTING.md && git commit -m "feat(gate): refuse a rerun on a tree and request that already passed"`

Estimate: 4 agent hours; ~140 code lines, ~330 test lines, ~20 doc lines.

### Task 3: `coord_state.py` refuses a second fix round without `--replan` (W1)

Independent.

**Files:**
- Modify: `plugins/rigger-core/tools/coord-state/coord_state.py`: docstring, `move` parsing, the
  transition check
- Test: `plugins/rigger-core/tools/coord-state/tests/test_coord_state.py`

**Interfaces:**
- Produces: `move <part> started --evidence <text> [--replan <plan path>]`.
- A part's fix rounds are its moves into `started` from `built` or `reviewed`, or from `blocked`
  when the move into `blocked` came from `built` or `reviewed`, since its last `--replan` move.
- With one fix round recorded, another such move is refused:
  `coord-state: refused: <part> had its fix round; a second needs --replan <plan path>`, exit 2.
- With `--replan`:
  - the path must name an existing file, else `coord-state: refused: --replan <path> is not a file`;
  - the move is accepted, the history entry carries `"replan": "<path>"`, and the count restarts.
- Moves from `blocked` entered from `planned` or `started`, and the first move from `planned`, do
  not count.

- [ ] **Step 1: Write the failing tests.**
  - `test_one_fix_round_is_allowed`.
  - `test_a_second_fix_round_without_replan_is_refused`: checks the exact line and exit 2.
  - `test_replan_with_a_file_allows_it_and_is_recorded`.
  - `test_replan_with_a_missing_file_is_refused`.
  - `test_a_move_from_blocked_entered_from_planned_or_started_does_not_count`.
  - `test_a_fix_round_through_blocked_counts`: `built`/`reviewed` → `blocked` → `started` is the
    fix round.
  - `test_the_count_restarts_after_a_replan`: one more fix round is allowed, then refused again.
  - `test_reviewed_to_started_counts`.
  - `test_the_build_move_from_planned_does_not_count`: `planned → started`, then one fix round,
    is accepted.
  - `test_only_a_non_empty_replan_string_restarts_the_count`: a hand-edited `replan` that is not a
    non-empty string leaves the count.
- [ ] **Step 2: Run** `python -I plugins/rigger-core/tools/coord-state/tests/test_coord_state.py -k fix_round -k replan`.
  Expected: FAIL on assertions. Stub `--replan` as accepted and ignored first, so the parser does
  not exit.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Red runs.**
  1. Drop the count check.
  2. Count moves from `blocked` entered from `planned` or `started`.
  3. Skip the file check.
  4. Do not restart the count after a re-plan.
  5. Count only moves from `built` (a `reviewed → started` move is not counted).
  6. Count the first move from `planned`.
- [ ] **Step 5: Run** the whole file and `test_coordinate_wiring.py`. Expected: OK.
- [ ] **Step 6: Commit.** `feat(core): refuse a second fix round without a re-plan`

Estimate: 1.5 agent hours; ~30 code lines, ~60 test lines.

### Task 4: Rigger's risk floor, checked both ways (W1)

Independent.

**Files:**
- Modify: `CLAUDE.md`: a new `## Risk floor` section, one backticked pattern per bullet. A pattern
  ending in `/` matches every path under it; `*` matches one path segment.
- Create: `tests/test_risk_floor.py`

**Interfaces:**
- Produces the `## Risk floor` patterns:
  - `plugins/rigger-shellwise/`
  - `plugins/rigger-core/tools/side-session-guard/`
  - `plugins/rigger-core/tools/context-guard/`
  - `plugins/rigger-core/tools/review-scope/`
  - `plugins/rigger-core/tools/slot-check/`
  - `plugins/rigger-core/tools/coord-state/coord_state.py`
  - `plugins/rigger-core/tools/harness_start/`
  - `plugins/rigger-core/tools/state/`
  - `plugins/rigger-core/tools/assemble/`
  - `plugins/rigger-core/tools/env-check/`
  - `plugins/rigger-core/tools/report-gate/`
  - `plugins/rigger-testing/tools/weak-test-guard/`
  - `plugins/rigger-testing/tools/test-evidence/`
  - `plugins/rigger-lessons/hooks/`
  - `plugins/rigger-rules/hooks/worktree_root.sh`
  - `plugins/*/hooks/core_check.sh`
  - `plugins/*/bin/py.sh`
  - `scripts/gate.py`
  - `scripts/run_tests.py`
  - `scripts/sweep.py`

  Data migrations and schema changes are on the floor by class. Rigger has none.
- `floor_patterns(text: str) -> list[str]`
- `handler_paths(plugins_dir: Path) -> list[str]`: every `${CLAUDE_PLUGIN_ROOT}/<path>` token in
  every command of every `plugins/*/hooks/hooks.json`, as `plugins/<plugin>/<path>`.
- `on_floor(path: str, patterns: list[str]) -> bool`

- [ ] **Step 1: Write the failing tests.**
  - `test_every_hook_handler_is_on_the_floor`: names each missing handler.
  - `test_every_floor_pattern_matches_a_tracked_file`: `git ls-files` with `tests/test_repo.py`'s
    `git_env()`.
  - `test_no_patterns_or_no_handlers_fails`: an empty section and an empty plugins dir each fail.
  - `test_a_new_handler_in_a_fixture_is_caught`: a fixture `hooks.json` with one extra handler.
  - `test_a_renamed_path_is_caught`: a fixture section naming a path that does not exist.
- [ ] **Step 2: Run** `python -I tests/test_risk_floor.py`. Expected: FAIL, because the section is
  missing.
- [ ] **Step 3: Write the section.** Paste `git ls-files <pattern> | wc -l` per pattern.
- [ ] **Step 4: Red runs.**
  1. Delete one bullet: the handler test is red.
  2. Misspell one bullet: the tracked-file test is red.
- [ ] **Step 5: Run** the file, then `python -I tests/test_repo.py`. Expected: OK.
- [ ] **Step 6: Commit.** `test(repo): pin the risk floor to every hook handler`

Estimate: 1.5 agent hours; 0 code lines, ~80 test lines, ~25 doc lines.

### Task 5: Review rounds: floor, two tags, stop rule (W1)

Waits for Task 3, because the text names `--replan`.

**Files:**
- Modify:
  - `plugins/rigger-core/skills/orchestrating-subagents/SKILL.md`: lines 14-16, 163-174
  - `plugins/rigger-core/commands/coordinate.md`: lines 108-111
  - `plugins/rigger-rules/rules/tests.md`: lines 14-20
- Test:
  - `plugins/rigger-core/tests/test_core_wiring.py`: lines 238 and 260-270, plus the `tests.md`
    sentence, read from the repository root
  - `plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py`: lines 291-294

**Interfaces:**
- Produces the term **risk floor**, defined once in `tests.md`:

  > The risk floor is that class of checks, data migrations and schema changes, plus the path and
  > symbol patterns under the project CLAUDE.md's `## Risk floor`; nobody lowers it, and a project
  > without the section uses the class alone.

- [ ] **Step 1: Write the failing tests.** In `test_core_wiring.py`, replace the D65 assertions with:
  - `"a change on the risk floor also gets a second fresh reviewer"`; and `assertNotIn("a Risk-full change also gets a second fresh reviewer")`.
  - `"only when the author disputes it"`, about the two confirming agents.
  - `"names the part's merge base, its head before the fix and the fix diff"`.
  - `"A finding introduced between the part's merge base and its head enters the fix round and blocks the merge"`.
  - `"Only a defect present at the part's merge base is `Pre-existing`"`.
  - `"A part gets at most one fix round and one scoped re-review"`.
  - `"a finding in the part's range after that re-review stops the part for a re-plan"`.
  - `"--replan <plan path>"`.
  - `assertNotIn("or on a Risk-full change")`.
  - The `tests.md` risk-floor sentence, including `"data migrations and schema changes"`.

  In `test_coordinate_wiring.py`, rename the test to
  `test_coordinate_marks_a_floor_part_reviewed_after_round_two` and assert
  `"For a part on the risk floor, `move <part> reviewed` comes after the second round"`.
- [ ] **Step 2: Run** both files. Expected: FAIL on exactly the new assertions.
- [ ] **Step 3: Edit the text** to the spec's W1 changes 1-6, replacing sentences.
- [ ] **Step 4: Run** both files, `test_plugin_rules` and `test_drift_lint`. Expected: OK. Report the
  net bytes of `tests.md`.
- [ ] **Step 5: Commit.** `feat(core): scope later review rounds and cap them at one fix round`

Estimate: 2 agent hours; ~40 test lines, ~25 rule lines.

### Task 6: One pull request per batch, and the Job line (W2 rules, W6)

Waits for Task 5 (same files).

**Files:**
- Modify:
  - `plugins/rigger-core/commands/coordinate.md`: step 3 (lines 72-75, closing lines 84-87), step 4
    (lines 95-103), step 5 (merges)
  - `plugins/rigger-core/skills/orchestrating-subagents/SKILL.md`: lines 122-125, 183-184
  - `plugins/rigger-core/templates/implementer-brief.md`: line 9 becomes the bare
    `Job: <plan>.t<N>.<stage>`
  - `site/public/diagrams/coordinate.html`: line 5710 ("once per merge point")
- Test:
  - `plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py`: 256-262
  - `plugins/rigger-core/tests/test_core_wiring.py`
  - `plugins/rigger-core/tools/token-audit/tests/test_token_audit.py`
  - `tests/test_site.py`, if it pins the diagram text

- [ ] **Step 1: Write the failing tests.** In `test_one_owner_of_the_full_gate`, keep the side-session
  sentence and replace the "once per merge point" assertion with:
  - `"Parts ready together merge as one batch through one pull request"`
  - `"at most 4 parts"`
  - `"a part on the risk floor merges alone"`
  - `"the body lists each part with its head sha"`
  - `"merges only on a green batch gate, and the merged tree is verified against the gated one"`
  - `"gate the batch without the part you suspect; red again, split it in half"`
  - the closing lines naming `status.txt` and the tree id
  - `"compute `git rev-parse <checked sha>^{tree}` yourself"`

  In `test_core_wiring.py`:
  - `"Every brief's first line is the bare `Job: <plan>.<task>.<stage>`"`
  - the stages `build`, `review`, `fix`, `rereview` and `second`
  - `"one `job` call per id"`
  - the template's first line after `## Brief` is exactly `Job: <plan>.t<N>.<stage>`

  In `test_token_audit.py`, add an `agent-yes-dotted` row `Job: plan.t3.review`. Show it red by
  changing the expected id.
- [ ] **Step 2: Run** the three files. Expected: FAIL on exactly the new assertions.
- [ ] **Step 3: Edit the text** to the spec's W2 coordinator change and W6 item 1, replacing "you run
  the full gate only once per merge point" and the optional-Job paragraph. Update the diagram line.
- [ ] **Step 4: Run** the files above, `tests/test_site.py`, `test_plugin_rules` and
  `test_drift_lint`. Expected: OK.
- [ ] **Step 5: Commit.** `feat(core): one pull request and one gate per batch of parts`

Estimate: 2 agent hours; ~40 test lines, ~25 rule lines.

### Task 7: Rescale estimates and build checkers first (W3, W5)

Independent of Tasks 1-6. Coupling: `tests.md` (Task 5) and these files share the 9,000-byte part
cap. Whichever of the two merges second reruns `test_plugin_rules` on the merged tree, and trims if
it is red.

**Files:**
- Modify:
  - `plugins/rigger-rules/rules/plans-main.md`: new bullets
  - `plugins/rigger-rules/rules/plans.md`: lines 11-13, one clause
- Test: `plugins/rigger-rules/tests/test_plugin_rules.py`, a new class `PlansRuleTests`

- [ ] **Step 1: Write the failing tests.**
  - `plans-main.md` holds:
    - `"After the first task of each kind merges"`
    - `"from its build report"`
    - `"code and tests apart"`
    - `"fixtures, `.po`/`.pot`, lock files and build output"`
    - `"record the ratios in the state file"`
    - `"per-task cap in its header (default: 4 agent hours)"`
    - `"split only where a reviewer could meaningfully reject one task while approving its neighbor"`
    - `"Task 1 of a plan builds the cheap machine checks later tasks rely on"`
    - `"expected values of low-risk tests"`
  - `plans.md` holds `"the rescaled estimate where the state file records one"` and still holds
    `"stops and reports before going on"`.
- [ ] **Step 2: Run** `python -I plugins/rigger-rules/tests/test_plugin_rules.py -k Plans`.
  Expected: FAIL on exactly those assertions.
- [ ] **Step 3: Edit both files.**
- [ ] **Step 4: Run** `test_plugin_rules` and `test_drift_lint` in full. Expected: OK. Report the net
  bytes.
- [ ] **Step 5: Commit.** `feat(rules): rescale estimates per task kind and build checkers first`

Estimate: 1 agent hour; ~20 test lines, ~12 rule lines.

### Task 8: Context rules the measurement supports (W4)

Waits for Task 1 (its decisions), Task 6 (same rule files) and Task 3 (`coord_state.py`, for C2).

**Files:** only those a shipped candidate needs.
- C1 and C1x: `coordinate.md` step 5.
- C2: `coord_state.py` `evidence <part>` and `test_coord_state.py`.
- C3: `orchestrating-subagents` Briefs.
- C4: the subagent rule parts under `plugins/rigger-rules/rules/`, plus `doctor`'s prefix line.
- Wiring tests: those of each file.

- [ ] **Step 1: Quote** the decision lines and their projected saving per merged part. A candidate
  marked `does not ship` gets no text, with one line why.
- [ ] **Step 2: Write the failing tests** per shipped candidate. C2 is code: one test per printed
  fact, and a red run that drops each. Run them: FAIL.
- [ ] **Step 3: Edit or implement.** Before writing C1's T, list it against the 200k floor, the
  560k hard cap, the 650k coordinator cap and the 200k reminder, read from `hooks.json`. A T at or
  above a cap is refused.
- [ ] **Step 4: Run** the touched test files, `test_plugin_rules` and `test_drift_lint`. Expected: OK.
  Report the net rule bytes.
- [ ] **Step 5: Commit** one per shipped candidate.

Estimate: 2 agent hours if all ship (~40 code lines for C2, ~60 test, ~15 rule); 0 if none.

### Task 9: Re-measure with the same scripts

Waits for every merge and one plan of 10 or more parts run under the new rules, briefed with Job
lines.

**Files:** none in the repository. Inputs:
- the transcript measurement scripts and `context_turns.py`, over a newly pinned corpus
- the gate history file
- the coordinators' `parts.json`
- the state files' `## Findings` and ratio lines
- `gh pr list --state merged`

- [ ] **Step 1: Pin the corpus** and rerun every known-answer control of the earlier measurement and
  of Task 1. All must match.
- [ ] **Step 2: Rerun** the same counts, plus:
  - tokens per Job stage (research Measurement 1)
  - wall-clock per stage from `parts.json` (Measurement 2)
  - branch gate vs batch gate catches (Measurement 3)
  - findings per pass by tag (Measurement 4)
  - refusals and `--force` runs from the history
  - `--replan` moves
- [ ] **Step 3: Compare** with Task 1's baseline, everything per merged part. The thresholds are fixed
  here, on the objective, not on shares a rule changes by construction:
  - **Objective:** weighted cost per merged part (prices.json rates, all roles) falls by at least
    10%.
  - **Safety:** the escape rate (post-merge fix PRs over all merged parts, floor and non-floor
    apart) is no higher than the baseline. Final-review C+I per 1,000 changed lines is no higher
    than the baseline. With small counts, say so: 0 escapes in 10 parts happens about one time in
    four at the baseline rate.
  - **W1:** review plus fix-worker cache read per merged part falls.
  - **W2:** gate-hours per merged part falls.
  - **W4:** weighted cost per merged part falls for each role a shipped candidate targets.
- [ ] **Step 4: Report** one comparison table and a keep, revise or revert decision per workstream,
  with the window's limits (one plan is an anecdote).

Estimate: 2 agent hours; 0 repository lines.

## Order and independence (for `/rigger-core:coordinate`)

| Lane | Tasks | Waits on | Why |
|---|---|---|---|
| A | 1, then 8 | Task 8 also waits on 3 and 6 | 8 needs 1's decisions, 6's rule files, 3's `coord_state.py` |
| B | 2 | none | `scripts/gate.py`, `scripts/run_tests.py`, their tests, `CONTRIBUTING.md` |
| C | 3, then 5, then 6 | none | 5 names 3's flag; 5 and 6 edit the same rule files |
| D | 4 | none | `CLAUDE.md`, `tests/test_risk_floor.py` |
| E | 7 | none | `plans-main.md`, `plans.md`, `test_plugin_rules.py`; byte-cap coupling with 5, checked at the second merge |
| (after all) | 9 | every merge and a 10-part plan | re-measurement |

Tasks 1, 2, 3, 4 and 7 start at once. Merge points follow Task 6's batch rule once it has merged,
and the gate's refusal once Task 2 has merged.
