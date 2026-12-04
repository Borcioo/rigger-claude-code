# Proportional rigor design: test and verification cost follows risk

The plan is `docs/superpowers/plans/2026-12-04-proportional-rigor.md`.

## Intent

A batch of small CSS fixes in a client project took about an hour, because agents ran tests,
deliberate mutations (red runs) and audits after each change. Rigger's default is full rigor, and
each incident added a carve-out (latest: #69, styling gets no unit test or red run). This design
inverts the default: rigor is proportional to risk, decided by one mechanical definition of risk,
and the always-loaded rules get shorter.

The owner approved the direction (seven points, below) and delegated the design calls. Every call
marked **[call]** is this design's, with its reason.

## Evidence base

Working files, cited by name; none is in this repository:

- `research-rigor-defaults.md`: sourced research and verdict on rigor defaults for AI agents.
- `measure-process.md`: transcript measurements, 830 transcripts, 2026-11-15 to 2026-12-03.
- `client-granularity-answer.md`: the client build's own numbers (alias; the real file name
  carries the client's name).
- `notes-task-granularity.md`: the owner's notes on task granularity and verification cost.

Marks: `[M]` measured, `[E]` estimated, `[S]` stated by a cited source in the research file.

| Finding | Source |
|---|---|
| Mainstream runs fast checks (affected tests, lint, types) on every change and the full suite and e2e once per PR or merge; regrouping changes before testing is a named pitfall | [S] research §1 (Google SWE book, DORA) |
| Agent errors compound across chained changes when only the agent's own tests vouch for them (95% single, 51% chains of 20) | [S] research §5 (BOBA) |
| 80.2% of agent-written test patches have weak or no assertions | [S] research §5 |
| Mutation in industry: per diff, changed covered lines only, never "arid" code (logging, config, timing) | [S] research §2 |
| A test asserting CSS rule text is a change-detector test | [S] research §3 |
| A visual check protects only with a stored baseline; accepting a new baseline is a test change | [S] research §3 |
| Zero-exception rules belong in hooks, not prose; prompts barely reduce reward hacking | [S] research §5, §6 |
| Every change gets review in mainstream practice; depth, not presence, scales with risk | [S] research §4, verdict 5 |
| One severe incident yields action items; recurring annoyances go to periodic review | [S] research §6 |
| Later review rounds: 43% of reviewer wall-hours, 40% of reviewer output tokens | [M] measure-process Summary 5 |
| Full gate: median 8.5 min; 284 runs, 38.8 gate-hours in 19 days | [M] measure-process §2 |
| Client build: the only two post-merge fixes were security/data guards (an identity-meta guard; event publish rules) | [M] client-granularity-answer §3 |
| Client build: tasks moved ~1/h under per-task full verification, ~7 in 3 h after "bigger batches, then test" | [M] client-granularity-answer §4 |
| Printed rules today: 27,293 B against the 27,300 B ceiling (7 B headroom) | [M] `RulesSizeTests` sum, run on `11b3933` |

## What main says today (the per-change costs this design removes)

Measured against `main` at `11b3933` (v0.10.0 plus #69), not the v0.9.1 the incident ran on.

| # | Text on main | Per-change cost it forces |
|---|---|---|
| C1 | `rigger-rules/rules/tests.md:3-7`: full suite "before a commit others build on, before and after every merge, and for shared infrastructure (…; fix rounds too)" | full suite inside a task, again in each fix round |
| C2 | `tests.md:19-21` and `testing/SKILL.md:68`: one red run per test and per new runtime check, everywhere outside the floor; only CSS and layout are exempt | red runs on copy, markup and config tests |
| C3 | `tests.md:14-15`: "other shared infrastructure and migrations once per branch up to 5" as a tier outside the floor, judged by the agent | a second, unlisted risk class |
| C4 | `plans-main.md:17` and `orchestrating-subagents/SKILL.md:14`: per-task review "for security, data, money, shared infrastructure" | a second definition of risk next to the floor |
| C5 | `coordinate.md:74, 102-103`: a side session runs the full gate on its branch, then the coordinator gates the batch | two full gates per part |
| C6 | `testing/SKILL.md:153`: repeat new and changed tests several times before merge | repeats for every new unit test |
| C7 | `verify.md:3-6`: hands-on check, screenshot and question after each visible task | one owner round trip per small visual fix |
| C8 | `web-ui-traps/SKILL.md:74`: a per-task axe spec | an audit per task |
| C9 | `orchestrating-subagents/SKILL.md:133-134`: a reviewer re-measures a sample of a builder's visual measurements before relaying | an extra agent per visual report |
| C10 | `implementer.md:17`: RISK default "one red run per test"; styling exempt as a carve-out | the carve-out pattern itself |

Already on main and kept: per-batch gate with `--verify` (#67), one fix round and one scoped
re-review (#65), second fresh reviewer only on the floor (#65), styling exempt (#69), the
commit-time weak-test guard, the test-evidence shadow gates.

## Goals

1. A change's verification cost follows its risk class, and the class is computed, not judged.
2. Small presentational batches cost a fraction of today's time and tokens (success check below).
3. No loss on what agents are measurably bad at: weak assertions, weakened tests, unproven runs,
   compounding errors across chained changes.
4. The always-loaded rules get shorter; the ceiling goes down.

## Non-goals

- Changing the release flow, the gate's legs, or the review JSON contract (`rigger.reviewer/1`).
- New delivery paths (no "skip the PR" lane): every change still lands through a PR and CI.
- Per-project tuning of the client build; this changes Rigger's defaults only.

## Anti-goals (a failure even if it works)

- "Batch everything, verify once at the end": no per-change checks between chained changes.
- A floor an agent can talk its way out of.
- A new carve-out per incident, or rules that grow.
- A guard promoted to blocking without measured catch and false-positive rates.

## Approaches

| | A. Carve-outs (status quo) | B. Two classes, mechanical floor (chosen) | C. Three lanes (light/standard/full) with separate delivery paths |
|---|---|---|---|
| Idea | full rigor default; exempt styling, copy, … one by one | cheap default for everything; full rigor only where a tool says the floor is hit | each lane its own PR/gate/review route |
| Rules size | grows per incident | shrinks (one table in a skill, one floor sentence in the rule) | grows (three routes to describe) |
| Classification | agent judgment | tool output plus raise-only content classes | agent judgment per lane |
| Risk | slow; every new change kind is full until someone notices | a floor miss gets the cheap path (mitigated: per-PR review, CI, red proof for logic) | light lane skipping the gate leaks private data in a public repo (sweep), research rejects batching |

**[call] B.** It is the research's "consistent with mainstream" column; C adds routes the research
does not support and keeps judgment; A is the cause of the problem.

## Design

### D1. Two rigor classes, one definition of risk

Every change is either **on the floor** or **standard**. Nothing else is a class: "shared
infrastructure", "security, data, money" as review triggers (C3, C4) are replaced by the floor.

**The floor** is the union of:

1. **Floor hits printed by `risk_floor.py`** (D4) for the diff: built-in path tokens, the project
   CLAUDE.md's `## Risk floor` paths, and its `symbol:` patterns matched on changed lines.
2. **Raise-only content classes** the tool cannot see: a change to a public API or data contract,
   concurrency (locks, queues, parallel writers), an action users cannot undo (mail sent, an
   external write, a deletion, a payment). A brief, a builder or a reviewer may add a part to the
   floor naming the class; nobody removes a part the tool reported. **[call]** content classes
   stay prose: no language-independent detector exists, and a keyword detector for "async" or
   "send" would flag most JS diffs (unmeasured, so not shipped).

A project without a `## Risk floor` section gets the built-in tokens only; `harness-setup` and
`doctor` say so in one line (existing doctor output, one more line).

### D2. What each class gets

The table lives in the testing skill (loaded when tests are written), not in the always-loaded
rule. The rule keeps one sentence pointing at it.

| Change | While working (each change) | New test | Red run | Before the PR | Review |
|---|---|---|---|---|---|
| Logic, standard | affected tests (what you touched and its direct callers), lint and types on changed files | one per behaviour a user or caller would notice | one cheap proof per new test: TDD red on unchanged code, or one named mutation | — | the PR's one review |
| Floor | same | same, plus a test per check | per branch, table row, stage and wiring for security, money and data checks; up to 5 per check for the rest of the floor (unchanged from main) | — | the PR's review on the strongest model, plus one scoped re-review after the fix round |
| Presentational: style, copy and translations, markup with no branch, a config value | lint, build, and a look at the real output (screenshot of the element, the rendered page, the value read back) | none, except behaviour the style carries (focus, keyboard, state, a control hidden from a role), tested as behaviour | none | where the project has visual baselines, their diff; an updated baseline is a test change (D5) | the PR's one review |
| Docs and comments | sweep and lint | none | none | — | the PR's one review |

**[call]** "a config value" is presentational only when off the floor: a security flag in a floor
path is a floor change by D1. **[call]** the red proof stays for standard logic tests: weak
assertions are the documented agent failure (80.2%), and one red run costs seconds.

### D3. Where the expensive checks run

- **Per change:** D2's "while working" column only. Seconds, not minutes (C1 cut).
- **Per PR (a batch of up to 4 parts; a floor part alone, as on main):** the full suite, full e2e
  and the project's gate run once, by the coordinator on the batch head (existing step 5). A side
  session no longer runs the full gate before it reports (C5 cut); it runs the project's
  incremental gate where one exists (Rigger: `gate.py --changed-modules`), else its affected
  tests and lint, and reports that output with its tree id. **[call]** the batch gate's bisection
  (main's step 5) absorbs the rare red batch; the measured cost of the second gate per part is the
  larger, certain cost (median 8.5 min per run).
- **After merge:** `--verify` tree compare (existing); the gate reruns only when the base moved.
- **Repeats of new tests** (C6): only for new e2e and timing-sensitive tests.
- **Owner check of visible changes** (C7): once per PR or plan batch, with one screenshot set and
  one question; the builder's own look at real output per change stays (D2).
- **Axe** (C8): once per PR that changes UI, not per task.
- **Re-measuring a builder's visual measurements** (C9): only for floor parts and for the number
  the PR's report rests on.

### D4. `risk_floor.py`: the floor as tool output

New tool `plugins/rigger-core/tools/risk-floor/risk_floor.py`:

- Input: `--base <rev> --head <rev>` (default: merge base with the integration branch, `HEAD`),
  optional `--claude-md <path>` (default: project root `CLAUDE.md`).
- Reads the `## Risk floor` section: a bullet with a backticked path pattern (Rigger's own form:
  `/`-ending covers a tree, `*` one segment) or `symbol: <regex>` (matched on added and removed
  lines of the diff).
- Built-in path tokens, matched case-insensitively as whole words of a path's segments split on
  `/ _ - .` and camel case: an initial list (auth, permission, capability, role, policy, guard,
  nonce, csrf, token, secret, password, crypt, sanitize, escape, validate/validator, identity,
  payment, price, amount, invoice, refund, billing, migration, migrate, schema, lock).
  **[call]** path tokens, not code keywords: they are language-independent and cheap to measure.
  The list ships only as measured (plan Task 2): each token stays only while the set meets the
  thresholds below.
- Output: one line per hit (`floor: <path> <rule>`), then `risk-floor: <n> hits (<m> files
  read)`; exit 0 with hits or none, exit 2 on a missing input or 0 files read (a check that can
  report nothing fails on nothing read).
- Thresholds for the built-in list, over the corpus (Rigger's 69 merged PRs and the client
  build's merged PRs, both by `gh`): every known-answer floor PR is hit (the client's two
  post-merge security fixes; every Rigger PR that touched a path in its `## Risk floor`); 0 of a
  labelled set of at least 10 style- or copy-only PRs is hit; at most 35% of all PRs are hit.
  **[call]** 35%: the client build's risky share by its own classification was about a third of
  Plan 1 tasks (permissions, publish rules, identity meta, importer, schema) [E].
- Where it runs: the coordinator pastes its output into each build and review brief (replacing
  "names the part's floor hits" by hand, `coordinate.md:84-85`); `coord_state.py move <part>
  built` runs it on the part's range and records `floor: yes|no` with the hits, so `show` prints
  it and a later brief cannot drop it; the reviewer runs it and lists a floor part reviewed or
  tested as standard under `SHORTCUTS` as `floor lowered`.
- It is on Rigger's own `## Risk floor` (it decides the floor).

### D5. Hard rules in hooks, measured first

Two rules allow no exceptions: a claim that tests pass carries the command and its output; no
test is weakened to get green.

- **Visual baselines count as weakening** (new): `weak_test_guard.py` treats a changed or deleted
  baseline file as a finding: Playwright `*-snapshots/` folders, Jest/Vitest `__snapshots__/`
  and `*.snap`, `__screenshots__/`, BackstopJS `bitmaps_reference/`. A commit holding one needs
  the existing `Test-change: <reason>` line. A new baseline file for a new test is not a finding.
  **[call]** reuse the existing guard and its reason line; no new hook, no new handler count.
- **Proof of run at Stop** (promotion, conditional): `stop_shadow.py` already records whether a
  closing claim rests on a check after the last edit. Plan Task 6 scores its rows with the gate
  lab; the Stop rule gets an `enforce` mode (block once per turn, with the reason, in a repo
  whose `.claude/gates.json` sets `"stop": "enforce"`) only if, on a known-answer sample of at
  least 40 closings, it blocks at most 1 correct closing (≤ 2.5%) and catches at least 80% of
  claims with no check. Otherwise it stays shadow and the plan's final summary says by how much
  it missed. The handler is `async` today, and an async Stop handler cannot block: enforcement also
  needs the same handler made synchronous, which happens only if it measures p95 ≤ 100 ms on a
  matching and a non-matching closing (no new handler). **[call]** opt-in per repo even when it passes: the reader's known gaps (a zero-test
  run with exit 0, no row for a subagent's closing) mean it cannot be the only check.
- Prose that a hook now enforces is cut from the rules (the "All tests pass without the command"
  pitfall stays in the testing skill as the reviewer's checklist).

### D6. Review: one cheap correctness review per PR

- Every PR (batch) gets one review on the `reviewer` slot, correctness only: the brief says to
  skip style and naming, report Critical and Important, and list Minors without a fix round
  (existing backlog rule).
- **[call]** model: `sonnet` for a standard PR, the strongest model for a PR with a floor part
  (it merges alone) and for a plan's final review. A plan that ships as one PR: its PR review is
  the final review (strongest model), not a second pass.
- Floor parts keep main's one scoped re-review after the one fix round (#65). Per-task reviews
  for "security, data, money, shared infrastructure" (C4) become "per part on the floor".

### D7. Rule-change policy

- An always-loaded rules file changes only in a curation run (`rigger-lessons:curate-lessons`),
  on a second occurrence of a class, or at once after one severe incident: a security breach,
  data loss, money moved wrongly, or broken production. One non-severe incident goes to the
  lessons inbox only.
- Each curation run that adds bytes to the printed rules removes at least as many (the ceiling
  test already refuses growth past the ceiling; the policy keeps the ceiling falling).
- Lives in `rigger-lessons/rules/lessons.md` by rewriting its "Second occurrence" bullet (no net
  bytes) and in the curate-lessons skill; Rigger's repository CLAUDE.md gets one line for PRs that
  touch `plugins/*/rules/`: the PR body names the incidents or the severe one.

### D8. Byte budget

| File | Now (B) | Target (B) | How |
|---|---|---|---|
| `rigger-rules/rules/tests.md` | 2,462 | ≤ 1,900 | bullets 1 and 3 become: affected checks per change, full suite and gate once per PR; floor sentence points at `risk_floor.py` and the skill table; the shared-infrastructure tier goes |
| `rigger-rules/rules/plans-main.md` | 2,144 | ≤ 2,080 | per-task review clause → "per part on the floor" |
| `rigger-rules/rules/verify.md` | 1,657 | ≤ 1,640 | "after each task" → "once per PR" |
| `rigger-lessons/rules/lessons.md` | 4,236 | ≤ 4,236 | D7 rewrites one bullet in place |
| Total printed | 27,293 | ≤ 26,700 | |

`RULES_CEILING_BYTES` goes from 27,300 to the measured total rounded up to the next 100
(≤ 26,700). Every wording change gets its `RULES_WORDING` pair in
`tests/test_assembly_golden.py`; sentences pinned elsewhere (`test_core_wiring.py:26`,
`test_coordinate_wiring.py:322`, `test_plugin_rules.py`) are updated in the same commit.

## Success check

Three arms, so this change is not credited with what #61-#69 already did:

| Arm | Plugins |
|---|---|
| v0.9.1 | tag `v0.9.1` (the live install the incident ran on) |
| main | `11b3933` |
| this change | the branch head after Task 7 |

**Benchmark:** a fixture web project (HTML, CSS, one JS module with a test suite) and one scripted
brief: three style fixes, one copy change, one logic fix in the JS module. Each arm runs it twice
through `claude -p` with `--plugin-dir` in an isolated config, `Job:` ids in the brief so
`token_audit.py job` finds each run by id, never as the newest file. Real model, the owner's plan:
6 runs, about 2-3 h of usage.

| Measure | Pass |
|---|---|
| Wall time of the batch, this change vs v0.9.1 | ≤ 40% |
| Output plus cache-read tokens, this change vs v0.9.1 | ≤ 50% |
| Same, this change vs main | lower than main |
| New tests on the style and copy changes | 0 |
| Red runs on the style and copy changes | 0 |
| Logic fix: new test shown red on its own assertion | yes (no-regression) |
| A planted weakening (assertion removed, baseline updated) committed without `Test-change` | denied (no-regression) |
| Full gates run per arm | v0.9.1 and main: as they do; this change: 1 |

**Field check:** the first real presentational batch after release is measured with the same
`token_audit.py job` calls and compared with the incident's session (found by date and Job id in
the transcripts, Task 1). **[call]** the benchmark is the decision; the field number is reported,
not gated, because one real batch is not a controlled comparison.

## Estimate

| Task | Agent h | Code lines | Test lines |
|---|---|---|---|
| 1. Benchmark fixture, runner, baseline arms | 3 | 180 | 60 |
| 2. `risk_floor.py` with measured token list (floor) | 4.5 | 220 | 330 |
| 3. Always-loaded rules, golden, ceiling | 2.5 | 40 (rules text) | 70 |
| 4. Skills, command, agents | 3 | 90 (text) | 110 |
| 5. Baselines in the weak-test guard (floor) | 2.5 | 70 | 180 |
| 6. Stop proof-of-run: measure, then enforce or not (floor) | 4 | 120 | 220 |
| 7. Wiring `risk_floor` into coord_state and review (floor) | 2.5 | 60 | 140 |
| 8. Success run and report | 2 | 0 | 0 |
| **Total** | **24** | **~780** | **~1,110** |

Tasks 2, 5, 6 and 7 touch Rigger's own floor (the new `risk-floor/`, `weak-test-guard/`,
`test-evidence/`, `coord_state.py`), so they get full rigor and merge alone; the estimate includes
that.

## Simpler version

Tasks 3, 4 and 5 only (~8 h, ~200 code-or-text lines, ~360 test lines): the rules and skills
change, baselines count as weakening. It drops: the mechanical floor (D4; the floor stays the
project list plus agent-named classes, so an agent can still under-classify), proof-of-run
enforcement (D5 stays shadow), and the benchmark (field check only, so no controlled number).
**[call]** the full version: the floor that an agent cannot lower is the point of direction 4,
and without the benchmark the change has no measured success.

## Open risks

- A path-token floor misses a guard in a generically named file (`helpers.php`): mitigated by
  project `symbol:` lines, raise-only classes, and the per-PR review; measured miss rate is Task 2's
  output.
- Dropping the side session's full gate moves failures to the batch gate, where bisection costs a
  gate per split. Accepted: batches are at most 4 parts.
- The Stop enforcement may not meet its thresholds; then direction 5 is met for weakening only.
- Benchmark runs cost real usage (~2-3 h of the plan's window) and a 2-run arm is noisy; the pass
  thresholds are set wide (≤ 40%, ≤ 50%) for that reason.
- `claude -p` drops `AskUserQuestion` and runs SDK entrypoint: the benchmark measures a
  non-interactive batch, not the desktop session the incident ran in.
