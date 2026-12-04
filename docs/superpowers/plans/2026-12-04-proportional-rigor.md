# Proportional Rigor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Rigger's test and verification cost follow a computed risk floor: cheap checks per change, the full gate once per PR, full rigor only on the floor.

**Architecture:** A new `risk_floor.py` prints the project and token hits for a diff or a path list; coord_state records them and any raised class; the reviewer checks them. Rules and skills collapse to two classes (floor, standard) with one table in the testing skill. The weak-test guard counts visual baselines; the commit evidence gate gets an opt-in `enforce` mode if its existing trial passes.

**Tech Stack:** Python 3 stdlib (`-I`), unittest (test files run directly), git, `gh`; Markdown rules and skills; `claude -p` for the benchmark; Node 20 `node --test` in the fixture.

**Spec:** `docs/superpowers/specs/2026-12-04-proportional-rigor-design.md`

**Order:** Tasks 1, 2, 3, 7, 4, 5, 6, 8 (Task 4 names options Task 7 adds).

**Estimate:** 26 agent hours, ~1,190 code lines (rules and skills text counted as code), ~1,660 test lines; per-task cap 4.5 h. Simpler version: Tasks 3, 4, 5 with the tool-free floor sentence (~9.5 h); what it drops is in the spec.

## Global Constraints

- Everything under `plugins/` ships to macOS, Linux and Windows: no absolute paths, no personal, company or client names, no path or identifier copied from a client repository (tests use synthetic paths).
- Printed rules (Windows rendering, the sum `RulesSizeTests` computes) ≤ 27,000 B; `RULES_CEILING_BYTES` in `plugins/rigger-rules/tests/test_plugin_rules.py` lowered to that total rounded up to the next 100, never raised.
- Every rules wording change adds its pair to `RULES_WORDING` in `tests/test_assembly_golden.py` in the same commit, in order (old side = frozen fixture text or the previous pair's result); pinned sentences in `plugins/rigger-core/tests/test_core_wiring.py:24-25` and `plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py:322` follow.
- A test that reads a rules, skill, command or agent file gets its entry in `tests/read_by.json`.
- Tasks 2, 5, 6 and 7 change paths on Rigger's `## Risk floor` (or add one): full rigor, merge alone.
- No hook handler is added or removed (`tests/test_repo.py` `DuplicateHookTests` and `test_the_stop_shadow_handler_is_async` stay as they are).
- Data the measurements read (client PRs, transcripts, labels) stays outside the repo: in the scratch folder or the plugin data folder; PR bodies carry counts only.
- Every `claude` command runs under its own temp `CLAUDE_CONFIG_DIR` with `CLAUDE_CODE_PLUGIN_CACHE_DIR` in scratch and `RIGGER_LESSONS_BATCH` unset; one short `curl` to the API host first; `Popen` streaming stdout with a bounded timeout. Hook wiring proofs use `plugins/rigger-rules/tests/stub_api.py` behind `ANTHROPIC_BASE_URL` and read `Hooks: <Event>:<matcher>` from the debug log.
- Tests run as `python -I <test file>`; between fixes `python -I scripts/run_tests.py --fix-round`; the gate `python -I scripts/gate.py --denylist <file>` in the background, once per batch, `gate.py --verify <status.txt>` before merge.

## Review Focus

1. A repo whose `CLAUDE.md` has no `## Risk floor` section: `risk_floor.py` prints token hits only and a `risk-floor: no project section` line; never exit 2. (Task 2 `test_missing_section_uses_tokens_only`.)
2. A diff that deletes its own floor line from `CLAUDE.md`: the base section still applies and the section edit is itself a hit. (Task 2 `test_section_read_at_base_and_head`.)
3. A Windows checkout with CRLF in `CLAUDE.md` and backslash paths in a path list: section parsing and tokens still match. (Task 2 `test_crlf_section_and_backslash_paths`.)
4. A renamed file: both old and new paths are matched. (Task 2 `test_rename_counts_old_and_new_path`.)
5. `coord_state move built` with no git or a head outside the repo: refused with a reason line, never recorded as `floor: no`. (Task 7 `test_built_refuses_when_floor_cannot_run`.)

---

### Task 1: Benchmark fixture, runner and two baseline arms

**Files:**
- Create: `scripts/bench_rigor/fixture/` (`index.html`, `styles.css`, `src/cart.js`, `tests/cart.test.js`, `package.json` with `"test": "node --test"` and `"gate": "node --test && node scripts/lint.js"`, `scripts/lint.js`, `CLAUDE.md` naming `npm run gate` and no `## Risk floor`)
- Create: `scripts/bench_rigor/brief.md` (three style fixes, one copy change in `index.html`, one logic fix in `cart.js`: a discount rounding bug; `Job: bench.<arm>.<run>` as its first line, filled by the runner)
- Create: `scripts/bench_rigor/run_bench.py`, `scripts/bench_rigor/measures.py`
- Create: `tests/fixtures/bench_rigor/` (known-answer transcripts, synthetic)
- Test: `tests/test_bench_rigor.py`

**Interfaces:**
- Produces: `run_bench.py run --arm <incident|main|change> --plugins <dir> --runs <n> --out <dir>`; `run_bench.py summarize <out>`. `measures.measure(config_dir: Path, repo: Path) -> dict` with keys `wall_s, output_tokens, cache_read_tokens, test_calls, failing_test_calls, new_tests_by_change, red_runs_by_change, gate_calls, logic_red_shown`; change keys `style1 style2 style3 copy logic`.

- [ ] **Step 1:** Write tests on the synthetic known-answer transcripts: `test_tokens_sum_every_jsonl_by_message_id` (main + one subagent file, one duplicated message id counted once), `test_wall_time_first_to_last_record`, `test_red_run_needs_edit_failure_restore` (edit `styles.css`, failing test call, restore → `red_runs_by_change["style1"] == 1`; a failing call with no preceding edit → 0), `test_new_tests_attributed_by_asserted_file`, `test_gate_calls_counted`, `test_logic_red_shown`, `test_summarize_refuses_zero_rows` (exit 2), `test_positive_control_voids_benchmark` (incident rows with zero style tests and red runs → summary prints `benchmark void`).
- [ ] **Step 2:** Run `python -I tests/test_bench_rigor.py`; expected: fails on missing modules.
- [ ] **Step 3:** Implement `measures.py` (rules from the spec's Measures list) and `run_bench.py` (copy the fixture to `<out>/<arm>-<i>/repo`, `git init` and one commit, temp config per run, `--plugin-dir` per plugin under `--plugins` plus the pinned superpowers copy, records the CLI version and binary path in each row).
- [ ] **Step 4:** Run the tests; expected: all pass.
- [ ] **Step 5:** Find the incident session in the client project's transcripts (by date 2026-12-03/04 and the brief's CSS wording); write its id, wall time and tokens by `measures.measure` to `<scratch>/bench/incident.md`, outside the repo.
- [ ] **Step 6:** Commit: `test(bench): add the presentational-batch benchmark for rigor defaults`. The arm runs happen in Task 8, all in one sitting.

### Task 2: `risk_floor.py` with a measured token list

**Files:**
- Create: `plugins/rigger-core/tools/risk-floor/risk_floor.py`, `plugins/rigger-core/tools/risk-floor/tokens.json`
- Create: `scripts/measure_risk_floor.py` (corpus measurement; reads PR file lists with `gh`, takes the client repo name and the label file as arguments; writes results to `--out` in scratch)
- Modify: `CLAUDE.md` `## Risk floor` (add `plugins/rigger-core/tools/risk-floor/`)
- Test: `plugins/rigger-core/tools/risk-floor/tests/test_risk_floor_tool.py`, `tests/test_measure_risk_floor.py`

**Interfaces:**
- Produces: CLI `risk_floor.py (--base <rev> --head <rev> | --base <rev> --paths <file>) [--repo <dir>]`; stdout `floor: <path> <project|token> <rule>` lines, then `risk-floor: <n> hits (<m> files read)`; exit 0, or 2 with `risk-floor: refused: <reason>`. Functions `parse_section(text: str) -> Section` (`paths: list[str]`, `symbols: list[re.Pattern]`, `present: bool`); `floor_hits(changes: list[tuple[str | None, str | None]], lines: list[str], sections: list[Section], tokens: dict[str, list[str]]) -> list[Hit]`; `Hit = tuple[str, str, str]` (path, kind, rule).

- [ ] **Step 1:** Write tests with synthetic paths only: `test_path_pattern_tree_and_segment` (`plugins/x/` hits `plugins/x/a/b.py`; `plugins/*/bin/py.sh` matches one segment), `test_symbol_matches_changed_lines_only`, `test_symbol_syntax` (`` - symbol: `check_access\(` ``), `test_tokens_split_camel_and_separators` (`src/Accounts/OwnerIdentity.php` → identity; `src/Orders/OrderLock.php` → lock; `src/Forms/InputValidator.php` → validate), `test_plural_and_derived_forms` (`database/migrations/2024_create_users.php`, `config/secrets.yml`, `src/permissions.ts`, `inc/roles.php` all hit), `test_lock_files_and_presentational_files_excluded` (`package-lock.json`, `composer.lock`, `styles/payment-form.css`, `templates/privacy-policy.html` → no token hit), `test_project_hit_applies_to_excluded_file`, `test_missing_section_uses_tokens_only`, `test_section_read_at_base_and_head`, `test_crlf_section_and_backslash_paths`, `test_rename_counts_old_and_new_path`, `test_paths_mode_skips_symbols_and_says_so`, `test_zero_files_read_exits_2`, `test_rigger_floor_list_matches_claude_md` (same patterns as `tests/test_risk_floor.py` reads).
- [ ] **Step 2:** Run `python -I plugins/rigger-core/tools/risk-floor/tests/test_risk_floor_tool.py`; expected: fails on missing module.
- [ ] **Step 3:** Implement per spec D4 (section via `git show <rev>:CLAUDE.md`; diff via `git diff --no-renames --name-status` and `-U0`; CRLF normalised).
- [ ] **Step 4:** Red runs: per branch of `parse_section` and `floor_hits`, per row of `tokens.json` that ships, per stage (section parse, base/head union, path match, symbol match, exclusion) and the wiring (CLI → `floor_hits`). List each mutation and its failing assertion in the report.
- [ ] **Step 5:** Write `tests/test_measure_risk_floor.py` (`test_recall_and_controls_on_known_answer_corpus`: 3 labelled risky PRs, 2 style PRs, a token that only adds false hits is reported droppable), run it red then green, then run `scripts/measure_risk_floor.py` over Rigger's 68 merged PRs and the client's merged PRs with a label file built in scratch from the client's risky list (spec D4). Ship the token list that meets: recall ≥ 90% on labelled risky Plan 1 task PRs, both post-merge fixes hit, 0 of ≥ 20 style/copy/markup PRs hit; drop tokens that add no recall and a false hit. Counts go in the PR body.
- [ ] **Step 6:** Run the tool's tests and `python -I tests/test_risk_floor.py`; expected: pass.
- [ ] **Step 7:** Commit: `feat(core): print the risk floor of a diff or a path list`.

### Task 3: Always-loaded rules, golden table and ceiling

**Files:**
- Modify: `plugins/rigger-rules/rules/tests.md`, `plans-main.md` (lines 14-17), `verify.md` (bullet 1); `plugins/rigger-lessons/rules/lessons.md` ("Second occurrence" bullet)
- Modify: `tests/test_assembly_golden.py` (`RULES_WORDING`), `plugins/rigger-rules/tests/test_plugin_rules.py` (`RULES_CEILING_BYTES`, wording asserts), `plugins/rigger-core/tests/test_core_wiring.py:24-25`, `tests/read_by.json`

**Interfaces:**
- Consumes: Task 2's CLI path `tools/risk-floor/risk_floor.py` under the rigger-core plugin folder.
- Produces: the floor sentence Task 4 and Task 7 pin: "The risk floor is what `<rigger-core plugin folder>/tools/risk-floor/risk_floor.py` prints for the change, plus any of these raised by whoever sees it: a check that enforces security, money or data integrity, a data migration, a schema change, a public API or data contract, concurrency, an action users cannot undo; nobody lowers it."

- [ ] **Step 1:** Write asserts in `test_plugin_rules.py`: `test_tests_rule_full_suite_once_per_pull_request`, `test_tests_rule_one_floor_definition` (the floor sentence; no "shared infrastructure" elsewhere in `tests.md`), `test_tests_rule_keeps_presentational_clause` ("style, copy and markup get no test and no red run"), `test_tests_rule_keeps_one_proof_per_logic_test`, `test_plans_main_review_on_the_floor`, `test_verify_compares_per_change_and_asks_once_per_pull_request`, `test_lessons_rule_change_needs_repeat_or_severe`.
- [ ] **Step 2:** Run `python -I plugins/rigger-rules/tests/test_plugin_rules.py`; expected: 7 fail.
- [ ] **Step 3:** Rewrite per spec D1, D2, D3, D6, D7 and the D8 budget (`tests.md` bullets 1 and 3; `plans-main.md` plan-review and per-task review clauses; `verify.md` bullet 1 split in two sentences; `lessons.md` bullet in place).
- [ ] **Step 4:** Add each `RULES_WORDING` pair in order; update `test_core_wiring.py:24-25`; print the Windows total once from a scratch script outside the repo that calls `RulesSizeTests`'s sum; set `RULES_CEILING_BYTES` to it rounded up to the next 100 (≤ 27,000).
- [ ] **Step 5:** Run `python -I scripts/run_tests.py --fix-round`; expected: green.
- [ ] **Step 6:** Commit: `feat(rules): rigor follows the computed risk floor`.

### Task 4: Skills, coordinate command, agents, templates and doctor

**Files:**
- Modify: `plugins/rigger-testing/skills/testing/SKILL.md` (the D2 table; lines 68 and 76-80; line 153)
- Modify: `plugins/rigger-core/skills/orchestrating-subagents/SKILL.md` (lines 13-23, 119-120, 133-134, 194-196)
- Modify: `plugins/rigger-core/commands/coordinate.md` (step 1 line 31: `init --into`; step 2 lines 46-47; step 3 lines 72-75 and 84-88; step 4 lines 97-111)
- Modify: `plugins/rigger-core/templates/implementer-brief.md:53-58` (Risk field: floor output pasted, the two intensities)
- Modify: `plugins/rigger-core/agents/implementer.md:17` (RISK: the floor sentence, one proof per new logic test, the presentational clause; no pointer to a skill)
- Modify: `plugins/rigger-review/agents/reviewer.md` (correctness only; run `risk_floor.py`; shortcut kind `floor lowered`; lines 17-20: an incremental gate or affected-test output with a stated refusal is not "a gate not run"), `plugins/rigger-review/skills/review/SKILL.md`
- Modify: `plugins/rigger-core/skills/web-ui-traps/SKILL.md:74`; `plugins/rigger-core/skills/e2e-playwright-speed/SKILL.md:57`
- Modify: `plugins/rigger-core/tools/doctor/doctor.sh`, `doctor.ps1`, `plugins/rigger-core/commands/harness-setup.md` (one line when `## Risk floor` is missing)
- Modify: `plugins/rigger-lessons/skills/curate-lessons/SKILL.md` (D7)
- Modify: `CLAUDE.md` (one line: a PR touching `plugins/*/rules/` names its incidents or the severe one)
- Test: `plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py`, `plugins/rigger-testing/tests/test_testing_wiring.py`, `plugins/rigger-review/tests/test_review_module.py`, `plugins/rigger-core/tools/doctor/tests/`

**Interfaces:**
- Consumes: Task 3's floor sentence; Task 2's CLI; Task 7's `init --into` and `--raise` (Task 7 is merged first).
- Produces: shortcut kind `floor lowered`; coordinate wording "runs the project's incremental gate; where it refuses or none exists, its affected tests, lint and types" (pinned by Task 7's wiring test).

- [ ] **Step 1:** Write wiring asserts: `test_side_session_runs_incremental_gate_not_full`, `test_side_session_fallback_on_shared_path`, `test_evidence_check_reads_incremental_or_affected_output`, `test_briefs_paste_risk_floor_output` (path mode before build, diff mode before review), `test_reviewer_reports_floor_lowered`, `test_review_model_by_floor` (sonnet standard; strongest for any floor hit or raise and for the final review; a one-PR plan's PR review is the final review), `test_testing_skill_table_has_four_kinds`, `test_axe_once_per_ui_pull_request`, `test_doctor_reports_missing_risk_floor_section` (both doctor scripts).
- [ ] **Step 2:** Run them; expected: fail.
- [ ] **Step 3:** Edit the files per spec D2-D7. Before each edit, `rg` a distinctive phrase of the old sentence under the test folders and update every pin in this commit.
- [ ] **Step 4:** Run `python -I scripts/run_tests.py --fix-round`; expected: green.
- [ ] **Step 5:** Commit: `feat(core): one gate per pull request and a computed floor in briefs`.

### Task 5: Visual baselines count as weakening, measured first

**Files:**
- Modify: `plugins/rigger-testing/tools/weak-test-guard/weak_test_guard.py` (`check()` reads `--name-status` for baseline paths; `findings()` parses `.snap` hunks; docstring line 92)
- Create: `scripts/measure_baseline_rule.py` (replays the rule over commit histories; output to scratch)
- Test: `plugins/rigger-testing/tools/weak-test-guard/tests/test_weak_test_guard.py`, `tests/test_measure_baseline_rule.py`

**Interfaces:**
- Produces: `is_baseline_image(path: str) -> bool`; `snap_entries_changed(hunk_lines: list[str]) -> list[str]`; finding text `baseline changed: <path>`; updater regex list `BASELINE_UPDATERS`.

- [ ] **Step 1:** Measure: implement `scripts/measure_baseline_rule.py` against a known-answer repo built in the test (`tests/test_measure_baseline_rule.py`: one changed image, one re-encoded image with identical pixels, one new image, one `.snap` with an added entry, one with a changed entry → would-deny 3, false 1), then run it over Rigger's history and every local repo with baselines found under the user's project folders; label each would-deny in scratch. Ship Steps 2-6 only if at most 1 in 20 would-denies is false (no visible difference); otherwise stop and report the numbers.
- [ ] **Step 2:** Write guard tests on real git repos: `test_changed_playwright_snapshot_is_a_finding`, `test_deleted_backstop_reference_is_a_finding`, `test_changed_snap_entry_is_a_finding`, `test_added_snap_entry_is_not_a_finding`, `test_new_snapshot_image_is_not_a_finding`, `test_updater_and_commit_in_one_call_writes_shadow_row_only`, `test_git_add_u_is_not_an_updater`, `test_test_change_reason_lets_baseline_through`.
- [ ] **Step 3:** Run `python -I plugins/rigger-testing/tools/weak-test-guard/tests/test_weak_test_guard.py`; expected: the new finding tests fail.
- [ ] **Step 4:** Implement per spec D5. Red runs: per pattern row of `is_baseline_image`, per status branch (M, D, R; A not), per branch of `snap_entries_changed`, the updater rule, and the wiring into the deny message.
- [ ] **Step 5:** Run the guard tests and `python -I plugins/rigger-testing/tests/test_testing_wiring.py`; expected: pass.
- [ ] **Step 6:** Commit: `feat(testing): count a changed visual baseline as a test change`.

### Task 6: Commit gate `enforce` mode, trial first

**Files:**
- Modify: `plugins/rigger-testing/tools/test-evidence/commit_shadow.py` (around line 1451: accept `"commit": "enforce"`; deny with the reason when the verdict is not `fresh` or `verified`)
- Modify: `plugins/rigger-testing/tools/test-evidence/README.md`, `plugins/rigger-testing/README.md`
- Test: `plugins/rigger-testing/tools/test-evidence/tests/test_commit_gate.py`, `plugins/rigger-testing/tests/test_testing_wiring.py`

**Interfaces:**
- Consumes: commit verdicts `fresh`, `verified`, `same_call`, `unknown/hidden`; trial `commit-unchecked` in `tools/gate-lab/trials.template.json`.
- Produces: config value `"commit": "enforce"` (`"shadow"` and absent unchanged).

- [ ] **Step 1:** Read the trial: `python -I plugins/rigger-testing/tools/gate-lab/report.py --data <plugin data folder>` (from the installed plugin, as `replay.py`'s docstring says). If the `commit-unchecked` trial has under 30 user labels or 2 projects, label the newest rows into the data folder's `labels.jsonl` (one read-back control per label value first) until it has them or the rows run out.
- [ ] **Step 2:** Decide by the trial's keep criterion (would-deny at most 1 in 20 for reasons the user rejects). Not met: report the numbers and stop this task (nothing committed).
- [ ] **Step 3:** Write tests: `test_enforce_denies_commit_without_fresh_check`, `test_enforce_allows_fresh_and_verified`, `test_enforce_denies_same_call_and_unknown`, `test_shadow_and_absent_unchanged`, `test_malformed_gates_json_stays_shadow`, and a wiring row in `test_testing_wiring.py`: both PowerShell and Bash handlers deny through the shell Claude Code starts hooks with, plus a stub `claude -p` session (`plugins/rigger-rules/tests/stub_api.py`) whose `git commit` is denied in an opted-in repo.
- [ ] **Step 4:** Run them; expected: fail.
- [ ] **Step 5:** Implement. Red runs: per branch of the mode switch and the verdict check, and the wiring (deny JSON reaches the hook output).
- [ ] **Step 6:** Run the test-evidence tests and the wiring test; expected: pass. Commit: `feat(testing): opt-in commit gate for unproven test runs`.

### Task 7: Floor records and raises in coord_state

**Files:**
- Modify: `plugins/rigger-core/tools/coord-state/coord_state.py` (`COMMANDS` line 56: `init` takes `into`, `move` takes `raise`; `move <part> built` runs `risk_floor.py`; `show` prints `floor`)
- Test: `plugins/rigger-core/tools/coord-state/tests/test_coord_state.py`, `test_coordinate_wiring.py`

**Interfaces:**
- Consumes: Task 2's CLI and exit codes; D1's class names (spec D1, items 3-4).
- Produces: state keys `into: str`, per part `floor: "project" | "token" | "raised" | "no"`, `floor_hits: list[str]`, `raised: list[str]`.

- [ ] **Step 1:** Write tests: `test_init_records_into_default_from_remote_head`, `test_built_on_state_without_into_uses_the_default_and_records_it`, `test_built_records_project_floor` (stub tool printing a `project` hit), `test_built_records_token_floor`, `test_built_records_no_floor`, `test_built_refuses_when_floor_cannot_run` (tool exit 2 → `coord-state: refused: risk floor: <reason>`, state unchanged), `test_raise_records_class_and_never_clears` (a later `built` with no hits keeps `raised`), `test_raise_refuses_unknown_class`, `test_no_option_lowers_the_floor` (`--floor no` refused as unknown), `test_show_prints_floor_column`.
- [ ] **Step 2:** Run `python -I plugins/rigger-core/tools/coord-state/tests/test_coord_state.py`; expected: fail.
- [ ] **Step 3:** Implement; `risk_floor.py` is found inside the same plugin (`../risk-floor/risk_floor.py` from coord_state's folder). Red runs: per branch of the new code, the refusal stage, the never-clear rule and the wiring into `show`.
- [ ] **Step 4:** Run the coord-state tests; expected: pass.
- [ ] **Step 5:** Commit: `feat(core): coord_state records the computed and raised risk floor`.

### Task 8: Success run and report

**Files:**
- None in the repo; report at `<scratch>/bench/report.md`, its table in the release PR body.

- [ ] **Step 1:** In one sitting, record `claude --version` and the binary path, then run arms `incident` (worktree at tag `v0.9.4`), `main` (`11b3933`) and `change` (branch head after Task 7), 2 runs each, each in its own temp config the owner has logged in (`stop: secrets` until done); keep every run's logs.
- [ ] **Step 2:** `python -I scripts/bench_rigor/run_bench.py summarize <out>`; expected: the positive control holds and every pass row of the spec's success table is met. A miss is reported with its numbers; no threshold changes after the run.
- [ ] **Step 3:** No-regression in the `change` arm's repo: commit an assertion removal, then a changed snapshot image, each without `Test-change` from a stub `claude -p` session with the plugins loaded; paste both deny lines.
- [ ] **Step 4:** Final summary: per-task actual vs estimated hours and lines, the decisions of Tasks 2, 5 and 6 with their numbers, and the field check to run on the first real presentational batch after release.
