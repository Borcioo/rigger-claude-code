# Proportional Rigor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Rigger's test and verification cost follow a computed risk class: cheap checks per change, the full gate once per PR, full rigor only on the floor.

**Architecture:** A new `risk_floor.py` prints the floor for a diff; coord_state records it and the reviewer checks it. Rules and skills collapse to two classes (floor, standard) with one table in the testing skill. The weak-test guard counts visual baselines; the Stop shadow gate is promoted to an opt-in `enforce` mode only if it meets measured thresholds.

**Tech Stack:** Python 3 stdlib (`-I`), unittest, git, `gh`; Markdown rules and skills; `claude -p` for the benchmark.

**Spec:** `docs/superpowers/specs/2026-12-04-proportional-rigor-design.md`

**Estimate:** 24 agent hours, ~780 code lines (rules and skills text counted as code), ~1,110 test lines; per-task cap 4.5 h. Simpler version: Tasks 3, 4, 5 only (~8 h); what it drops is in the spec.

## Global Constraints

- Everything under `plugins/` ships to macOS, Linux and Windows: no absolute paths, no personal, company or client names.
- Printed rules ≤ 26,700 B; `RULES_CEILING_BYTES` (in `plugins/rigger-rules/tests/test_plugin_rules.py`) lowered to the measured total rounded up to the next 100, never raised.
- Every rules wording change adds its pair to `RULES_WORDING` in `tests/test_assembly_golden.py` in the same commit; sentences pinned in `plugins/rigger-core/tests/test_core_wiring.py:26` and `plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py:322` follow.
- A test that reads a rules or skill file gets its entry in `tests/read_by.json` (so `--changed-modules` runs it).
- Tasks 2, 5, 6 and 7 change paths on Rigger's `## Risk floor` (or add one): full rigor, merge alone (`coordinate.md` step 5).
- No new hook handler (the `DuplicateHookTests` count stays).
- `bin/py.sh` copies stay byte-identical (no task changes them).
- Every `claude` command in Tasks 1 and 8 runs under a temp `CLAUDE_CONFIG_DIR`; real-model runs are the owner's plan usage, 6 runs total.
- Gate: `python -I scripts/gate.py --denylist <file> --rigger <Rigger checkout>` in the background, once per batch; between fixes `python -I scripts/run_tests.py --fix-round`.

## Review Focus

1. A repo whose `CLAUDE.md` has no `## Risk floor` section: `risk_floor.py` prints built-in hits only and says the section is missing; never exit 2. (Task 2 test `test_missing_section_uses_built_ins`.)
2. A Windows checkout with CRLF in `CLAUDE.md` and backslash paths in a diff: section parsing and path tokens still match. (Task 2 test `test_crlf_section_and_backslash_paths`.)
3. A renamed file: both old and new paths are matched (rename out of a floor path must still hit). (Task 2 test `test_rename_counts_old_and_new_path`.)
4. A commit that adds a new snapshot for a new test next to a changed one: only the changed one is a finding. (Task 5 test `test_new_snapshot_for_new_test_is_not_a_finding`.)
5. `coord_state move built` on a host with no git or a head outside the repo: refused with a reason line, never recorded as `floor: no`. (Task 7 test `test_built_refuses_when_floor_cannot_run`.)

---

### Task 1: Benchmark fixture, runner and baseline arms

**Files:**
- Create: `tools/bench-rigor/fixture/` (index.html, styles.css, src/cart.js, tests/cart.test.js with `node --test`, CLAUDE.md with no `## Risk floor`)
- Create: `tools/bench-rigor/brief.md` (the scripted batch: three style fixes, one copy change, one logic fix in `cart.js`, each with its `Job: bench.t<N>.build` line)
- Create: `tools/bench-rigor/run_bench.py`
- Test: `tests/test_bench_rigor.py`

**Interfaces:**
- Produces: `run_bench.py --arm <name> --plugins <dir> --runs <n> --out <dir> [--dry-run]` writing `<out>/<arm>-<i>.json` with keys `arm, run, wall_s, output_tokens, cache_read_tokens, new_test_files, red_runs, gate_runs, logic_test_red_shown`; `summarize(paths) -> dict` printing the spec's success table.

- [ ] **Step 1:** Write `test_dry_run_writes_one_row_per_run` (stub `claude` on PATH that prints a fixed stream-json; asserts 2 rows with every key), `test_counts_red_runs_from_transcript` (fixture transcript with one `safe_edit.py --run` and one plain test run: `red_runs == 1`), `test_summary_refuses_zero_rows` (0 files read → exit 2).
- [ ] **Step 2:** Run `python -I -m pytest tests/test_bench_rigor.py -q`; expected: fails on missing module.
- [ ] **Step 3:** Implement `run_bench.py`: copies the fixture into `<out>/<arm>-<i>/repo` (git init, one commit), runs `claude -p` with `--plugin-dir` for each plugin under `--plugins`, temp `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_PLUGIN_CACHE_DIR`, `HARNESS_LESSONS_INBOX` to scratch, `HARNESS_LESSONS_BATCH_OFF=1`, `Popen` streaming stdout; one short `curl` to the API host first; finds tokens with `plugins/rigger-core/tools/token-audit/token_audit.py job --job bench.t<N>.build`, never the newest file; counts new test files by `git diff --name-only --diff-filter=A` under `tests/`.
- [ ] **Step 4:** Run the tests; expected: 3 passed.
- [ ] **Step 5:** Find the incident session: transcript search for the presentational batch of 2026-12-03/04 in the client project's transcript directory; record its session id, wall time and `token_audit.py job` totals in `<scratch>/bench/incident.md` (outside the repo; the client name stays there).
- [ ] **Step 6:** Run arms `v0.9.1` (worktree at tag `v0.9.1`) and `main` (`11b3933`), 2 runs each; keep every run's logs; rows in `<scratch>/bench/`.
- [ ] **Step 7:** Commit: `test(bench): add the presentational-batch benchmark for rigor defaults`.

### Task 2: `risk_floor.py` with a measured token list

**Files:**
- Create: `plugins/rigger-core/tools/risk-floor/risk_floor.py`, `plugins/rigger-core/tools/risk-floor/tokens.json`
- Create: `plugins/rigger-core/tools/risk-floor/measure.py` (corpus measurement, not shipped as a hook)
- Modify: `CLAUDE.md` `## Risk floor` (add `plugins/rigger-core/tools/risk-floor/`)
- Test: `plugins/rigger-core/tools/risk-floor/tests/test_risk_floor_tool.py`

**Interfaces:**
- Produces: CLI `risk_floor.py --base <rev> --head <rev> [--claude-md <path>] [--repo <dir>]`; stdout lines `floor: <path> <rule>` then `risk-floor: <n> hits (<m> files read)`; exit 0, or 2 with `risk-floor: refused: <reason>` on a missing rev or 0 files read. Function `floor_hits(paths_old_new: list[tuple[str|None, str|None]], changed_lines: list[str], section: Section) -> list[Hit]`; `Hit = (path, rule)`; `parse_section(text: str) -> Section` with `paths: list[str]`, `symbols: list[re.Pattern]`, `present: bool`.

- [ ] **Step 1:** Write tests: `test_path_pattern_tree_and_segment` (`plugins/x/` hits `plugins/x/a/b.py`; `plugins/*/bin/py.sh` hits one segment only), `test_symbol_matches_changed_lines_only`, `test_builtin_tokens_split_camel_and_separators` (`inc/ContentModel/Projects/EditionIdentity.php` → `identity`; `inc/ContentModel/Events/EventPublishLock.php` → `lock`; `EventValidator.php` → `validator`), `test_style_only_paths_hit_nothing` (`styles/home.css`, `languages/pl_PL.po`, `templates/card.html`), `test_missing_section_uses_built_ins`, `test_crlf_section_and_backslash_paths`, `test_rename_counts_old_and_new_path`, `test_zero_files_read_exits_2`, `test_rigger_floor_list_matches_claude_md` (the tool's parse of Rigger's `CLAUDE.md` returns the same patterns `tests/test_risk_floor.py` reads).
- [ ] **Step 2:** Run them; expected: fail on missing module.
- [ ] **Step 3:** Implement. Path tokens from `tokens.json` (the spec's initial list); a path's words = segments split on `/ \ _ - .` and lower-to-upper camel boundaries, lower-cased; `validate`/`validator`, `migrate`/`migration`, `sanitize`/`sanitizer` as listed forms, no stemming. Diff read with `git diff --no-renames --name-status` and `-U0` for lines. Red run: one mutation per branch, row of `tokens.json` (each kept token), stage (section parse, path match, symbol match) and wiring (CLI → `floor_hits`), listed in the report.
- [ ] **Step 4:** Run `measure.py` over Rigger's merged PRs (`gh pr list --state merged --limit 200 --json number,files`) and the client build's merged PRs (repo name passed as an argument, never written in the repo). Thresholds from the spec: every known-answer floor PR hit (the client's two post-merge security fixes; every Rigger PR touching a path in its `## Risk floor`), 0 of ≥ 10 labelled style- or copy-only PRs, ≤ 35% of all PRs. Drop tokens until met; write the per-token counts in the PR body, not in the repo.
- [ ] **Step 5:** Run the tests and `python -I -m pytest tests/test_risk_floor.py -q`; expected: pass.
- [ ] **Step 6:** Commit: `feat(core): print the risk floor of a diff`.

### Task 3: Always-loaded rules, golden table and ceiling

**Files:**
- Modify: `plugins/rigger-rules/rules/tests.md`, `plans-main.md`, `verify.md`; `plugins/rigger-lessons/rules/lessons.md` (the "Second occurrence" bullet)
- Modify: `tests/test_assembly_golden.py` (`RULES_WORDING`), `plugins/rigger-rules/tests/test_plugin_rules.py` (`RULES_CEILING_BYTES`, wording asserts), `plugins/rigger-core/tests/test_core_wiring.py:26`, `tests/read_by.json`

**Interfaces:**
- Consumes: Task 2's CLI name and output line `risk-floor: <n> hits`.
- Produces: the floor sentence later tasks pin: "The risk floor is what `risk_floor.py` prints for the diff, plus a change any agent raises to it (an API or data contract, concurrency, an action users cannot undo); nobody lowers it."

- [ ] **Step 1:** Write asserts in `test_plugin_rules.py`: `test_tests_rule_runs_full_suite_once_per_pr` ("full suite, e2e and the gate run once per pull request"), `test_tests_rule_has_one_floor_definition` (floor sentence above; no "shared infrastructure" outside it), `test_plans_main_reviews_per_part_on_the_floor_only`, `test_lessons_rule_change_needs_repeat_or_severe` ("a second occurrence or one severe incident"), `test_verify_owner_check_once_per_pr`.
- [ ] **Step 2:** Run them; expected: 5 fail.
- [ ] **Step 3:** Rewrite per spec D2, D3, D6, D7 and D8: `tests.md` bullet 1 (affected tests, lint and types per change; full suite, e2e and gate once per PR; say which ran), bullet 3 (floor sentence; floor gets the skill's floor row; everything else one test per behaviour and one red proof per new logic test; "the testing skill's table says what each kind of change gets"), drop the shared-infrastructure tier; `plans-main.md:17` per-task review → "per part only on the risk floor"; `verify.md:3` "after each task that changes what I see" → "once per pull request that changes what I see"; `lessons.md` bullet rewritten in place with D7, no net bytes.
- [ ] **Step 4:** Add each `RULES_WORDING` pair; update the pinned sentence in `test_core_wiring.py:26`; take the printed total from the sum `RulesSizeTests` computes (print it once from a scratch script outside the repo); set `RULES_CEILING_BYTES` to the total rounded up to the next 100 (≤ 26,700).
- [ ] **Step 5:** Run `python -I scripts/run_tests.py --fix-round`; expected: green.
- [ ] **Step 6:** Commit: `feat(rules): rigor follows the computed risk floor`.

### Task 4: Skills, coordinate command and agents

**Files:**
- Modify: `plugins/rigger-testing/skills/testing/SKILL.md` (change-kind table from spec D2; red runs line 68; repeats line 153)
- Modify: `plugins/rigger-core/skills/orchestrating-subagents/SKILL.md` (lines 13-16, 119-120, 133-134, 194-196)
- Modify: `plugins/rigger-core/commands/coordinate.md` (step 3 lines 72-75 and 84-85; step 4 lines 97-107)
- Modify: `plugins/rigger-core/agents/implementer.md:17` (RISK default points at the table: presentational gets no test and no red run as a class, not a carve-out)
- Modify: `plugins/rigger-review/agents/reviewer.md` (correctness only; run `risk_floor.py`; `floor lowered` shortcut kind), `plugins/rigger-review/skills/review/SKILL.md`
- Modify: `plugins/rigger-core/skills/web-ui-traps/SKILL.md:74` (axe once per UI pull request)
- Modify: `plugins/rigger-lessons/skills/curate-lessons/SKILL.md` (D7: bytes added are bytes removed)
- Modify: `CLAUDE.md` (one line: a PR touching `plugins/*/rules/` names its incidents or the severe one)
- Test: `plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py:322` and new asserts there, `plugins/rigger-testing/tests/test_testing_wiring.py`, `plugins/rigger-review/tests/` wiring test for the reviewer text

**Interfaces:**
- Consumes: Task 3's floor sentence; Task 2's CLI.
- Produces: shortcut kind string `floor lowered`; coordinate step 3 wording "runs the project's incremental gate where one exists, else its affected tests and lint" (pinned by Task 7).

- [ ] **Step 1:** Write wiring asserts: `test_side_session_runs_no_full_gate`, `test_brief_pastes_risk_floor_output`, `test_reviewer_reports_floor_lowered`, `test_review_is_correctness_only_and_model_by_floor` (sonnet standard; strongest for a floor PR and the final review; a one-PR plan's PR review is the final review), `test_testing_skill_table_has_four_kinds`, `test_axe_once_per_ui_pull_request`.
- [ ] **Step 2:** Run them; expected: fail.
- [ ] **Step 3:** Edit the files per spec D2-D6. Each edited sentence's distinctive phrase is `rg`'d under the test folders first; pinned tests follow in this commit.
- [ ] **Step 4:** Run `python -I scripts/run_tests.py --fix-round`; expected: green.
- [ ] **Step 5:** Commit: `feat(core): one gate per pull request and a computed floor in briefs`.

### Task 5: Visual baselines count as weakening

**Files:**
- Modify: `plugins/rigger-testing/tools/weak-test-guard/weak_test_guard.py` (`findings`, the docstring's "snapshot updates are not detected" at line 92)
- Test: `plugins/rigger-testing/tools/weak-test-guard/tests/test_weak_test_guard.py`

**Interfaces:**
- Produces: `is_baseline_path(path: str) -> bool`; finding kind `baseline changed: <path>`.

- [ ] **Step 1:** Write tests on real git repos: `test_changed_playwright_snapshot_is_a_finding` (`e2e/home.spec.ts-snapshots/home-chromium-win32.png` modified → denied), `test_deleted_jest_snap_is_a_finding` (`__snapshots__/cart.test.js.snap`), `test_backstop_reference_is_a_finding` (`backstop_data/bitmaps_reference/x.png`), `test_new_snapshot_for_new_test_is_not_a_finding`, `test_test_change_reason_lets_baseline_through`.
- [ ] **Step 2:** Run them; expected: the first three fail (allowed today).
- [ ] **Step 3:** Implement `is_baseline_path`: a path segment ending `-snapshots` or equal to `__snapshots__`, `__screenshots__`, `bitmaps_reference`, or a file ending `.snap`; a finding when such a path is modified, deleted or renamed away (status `M`, `D`, `R`); added (`A`) is no finding. Binary files have no hunks: use `--name-status`, not the text diff. Red runs: per branch of `is_baseline_path` (each pattern row) and the status filter, plus the wiring (finding reaches the deny message).
- [ ] **Step 4:** Run the guard's tests and `plugins/rigger-testing/tests/test_testing_wiring.py`; expected: pass.
- [ ] **Step 5:** Commit: `feat(testing): count a changed visual baseline as a test change`.

### Task 6: Stop proof-of-run: measure, then enforce or not

**Files:**
- Create: `plugins/rigger-testing/tools/gate-lab/known_closings.json` (≥ 40 labelled closings: transcript id, closing message index, label `claim-with-check | claim-no-check | no-claim`), built from the shadow rows and transcripts
- Modify: `plugins/rigger-testing/tools/test-evidence/stop_shadow.py` (read `"stop": "enforce"` from `.claude/gates.json`; when enforcing and the verdict is no check after the last edit, print the Stop `decision: block` JSON with the reason, once per turn)
- Modify: `plugins/rigger-testing/tools/test-evidence/README.md`
- Test: `plugins/rigger-testing/tools/test-evidence/tests/test_stop_enforce.py`

**Interfaces:**
- Consumes: `turn_evidence.py` verdicts (`fresh`, `verified`, `same_call`, `unknown/hidden`, none).
- Produces: config key `"stop": "shadow" | "enforce"` (absent = shadow).

- [ ] **Step 1:** Score the shadow gate: `tools/gate-lab/report.py --data <plugin data folder>` plus a replay over `known_closings.json`; record catch rate (claim-no-check blocked) and false blocks (claim-with-check blocked). Labels are set by reading each closing and its tool calls, one control per label read back first.
- [ ] **Step 2:** Decide: enforce mode is built only if false blocks ≤ 1 of ≥ 40 and catch ≥ 80%. Not met: write the numbers into the PR body for Task 8's report, skip Steps 3-6, commit `known_closings.json` only.
- [ ] **Step 3:** Write tests: `test_enforce_blocks_claim_without_check`, `test_enforce_passes_claim_with_fresh_check`, `test_enforce_blocks_once_per_turn` (`stop_hook_active` true → no second block), `test_shadow_never_prints`, `test_malformed_gates_json_stays_shadow`.
- [ ] **Step 4:** Run them; expected: fail.
- [ ] **Step 5:** The Stop handler in `plugins/rigger-testing/hooks/hooks.json` is `async: true`, and an async handler cannot block. First spike it through `tests/stub_api.py` (debug log `Hooks: Stop`, output that differs per firing): confirm an async handler's block is ignored. Then measure the handler run synchronously: ms and processes on a closing with a claim in an opted-in repo and on one in a repo with no `gates.json`, 20 runs each. Flip the existing handler to synchronous (same handler, count unchanged, `rigger-testing/hooks/hooks.json`) only if p95 ≤ 100 ms on both; otherwise keep it async, skip enforcement, and report the numbers. Then implement the enforce branch.
- [ ] **Step 6:** Run tests; commit: `feat(testing): opt-in Stop gate for unproven test claims`.

### Task 7: Floor wiring into coord_state and review

**Files:**
- Modify: `plugins/rigger-core/tools/coord-state/coord_state.py` (`init --into <branch>`; `move <part> built` runs `risk_floor.py --base $(git merge-base <into> <head>) --head <head>` and stores `floor` and `floor_hits`; `show` prints a `floor` column)
- Modify: `plugins/rigger-core/tools/review-scope/review_scope.py` only if the reviewer cannot call `risk_floor.py` directly (prefer not)
- Test: `plugins/rigger-core/tools/coord-state/tests/test_coord_state.py`, `test_coordinate_wiring.py`

**Interfaces:**
- Consumes: Task 2's CLI and exit codes.
- Produces: state entry keys `floor: bool`, `floor_hits: list[str]`; `show` column `floor` (`yes`/`no`).

- [ ] **Step 1:** Write tests: `test_built_records_floor_from_the_tool` (stub `risk_floor.py` printing 2 hits → `floor: yes`), `test_built_records_no_floor`, `test_built_refuses_when_floor_cannot_run` (exit 2 → `coord-state: refused: risk floor: <reason>`, state unchanged), `test_floor_is_not_an_option` (`move built --floor no` → refused as an unknown option), `test_show_prints_floor_column`.
- [ ] **Step 2:** Run them; expected: fail.
- [ ] **Step 3:** Implement; `risk_floor.py` found next to coord_state through the plugin root (same plugin, so a relative path inside rigger-core is allowed). Red runs: per branch of the new code, the refusal stage and the wiring into `show`.
- [ ] **Step 4:** Run the coord-state tests; expected: pass.
- [ ] **Step 5:** Commit: `feat(core): coord_state records the computed risk floor of each part`.

### Task 8: Success run and report

**Files:**
- Create: nothing in the repo; report at `<scratch>/bench/report.md`, its table pasted into the release PR body.

- [ ] **Step 1:** Run arm `change` (branch head after Task 7), 2 runs, same fixture and brief as Task 1.
- [ ] **Step 2:** Run `run_bench.py summarize` over all 6 rows; expected: every pass row of the spec's success table met. A miss is reported with its numbers; no threshold is changed after the run.
- [ ] **Step 3:** No-regression: in the `change` arm's repo, commit an assertion removal and a changed snapshot without `Test-change` → both denied (paste both deny lines).
- [ ] **Step 4:** Final summary: per-task actual vs estimated hours and lines, Task 6's decision with its numbers, the field check to run on the first real presentational batch after release.
