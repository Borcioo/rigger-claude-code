# Proportional rigor design: test and verification cost follows risk

The plan is `docs/superpowers/plans/2026-12-04-proportional-rigor.md`.

## Intent

A batch of small CSS fixes in a client project took about an hour, because agents ran tests,
deliberate mutations (red runs) and audits after each change. Rigger's default is full rigor, and
each incident added a carve-out (latest: #69, styling gets no unit test or red run). This design
inverts the default: rigor is proportional to risk, decided by one definition of risk that a tool
computes and nobody lowers, and the always-loaded rules get shorter.

The owner approved the direction (seven points, below) and delegated the design calls. Every call
marked **[call]** is this design's, with its reason.

## Evidence base

Working files, cited by name; none is in this repository:

- `research-rigor-defaults.md`: sourced research and verdict on rigor defaults for AI agents.
- `measure-process.md`: transcript measurements, 830 transcripts with mtime from 2026-11-15
  (records from 2026-11-05) to 2026-12-03.
- `client-granularity-answer.md`: the client build's own numbers (alias; the real file name
  carries the client's name).
- `notes-task-granularity.md`: the owner's notes on task granularity and verification cost.

Marks: `[M]` measured, `[E]` estimated, `[S]` stated by a source the research file cites, `[I]`
the research file's own inference.

| Finding | Source |
|---|---|
| Fast tests run before every commit, large tests mostly in build and release; regrouping small batches before testing is a named pitfall | [S] research §1 (Google SWE book, DORA) |
| A fast affected-tests, lint and types loop per change, the full suite and e2e once per PR or merge | [I] research §1, verdict 1 |
| Agent errors compound across chained changes when only the agent's own tests vouch for them (95% single, 51% chains of 20) | [S] research §5 (BOBA, preprint) |
| 80.2% of agent-written test patches have weak or no assertions | [S] research §5 (preprint) |
| Mutation in industry: per diff, changed covered lines only, never "arid" code (logging, config, timing) | [S] research §2 |
| A test asserting CSS rule text is a change-detector test | [I] research §3 (the change-detector argument is [S]) |
| A visual check protects only with a stored baseline; accepting a new baseline is a test change | [I] research verdict 3 |
| Zero-exception rules belong in hooks; "don't cheat" prompts barely helped in one study and helped a lot in another | [S] research §5 (METR; ImpossibleBench conflicts), §6 |
| Every change gets review; depth, not presence, scales with risk | [S] research §4 (Google review), [I] verdict 5 |
| One severe incident yields action items; recurring annoyances go to periodic review | [S] research §6 (SRE) |
| Later review rounds: 43% of reviewer wall-hours, 40% of reviewer output tokens | [M] measure-process Summary 5 |
| Full gate: median 8.5 min; 284 runs, 38.8 gate-hours in the corpus | [M] measure-process §2 |
| Client build: the only two post-merge fixes were security/data guards (an identity-meta guard; event publish rules) | [M] client-granularity-answer §3 |
| Client build: checking the front "by eye" led to about 40 parity-fix PRs | [M] client-granularity-answer §5 |
| Client build: ~1 task PR/h under per-task full verification, 7 tasks in ~3 h after "bigger batches, then test" | [M] client-granularity-answer §4-5 |
| Printed rules today, Windows rendering: 27,293 B against the 27,300 B ceiling (Linux and macOS print 26,364 B) | [M] `RulesSizeTests` sum on `11b3933` |

## What main says today (the per-change costs this design removes)

Measured against `main` at `11b3933` (v0.10.0 plus #69). The incident ran on v0.9.4 (the live
checkout from 2026-12-02); the rigor texts are identical between v0.9.1 and v0.9.4.

| # | Text on main | Per-change cost it forces |
|---|---|---|
| C1 | `rigger-rules/rules/tests.md:3-7`: full suite "before a commit others build on, before and after every merge, and for shared infrastructure (…; fix rounds too)" | full suite inside a task, again in each fix round |
| C2 | `tests.md:19-21` and `testing/SKILL.md:68`: one red run per test and per new runtime check outside the floor; only CSS and layout exempt | red runs on copy, markup and config tests |
| C3 | `tests.md:16-17`: "other shared infrastructure and migrations once per branch up to 5", a tier whose membership the agent judges | a second, unlisted risk class |
| C4 | `plans-main.md:14-17` and `orchestrating-subagents/SKILL.md:14`: plan review and per-task review "for security, data, money, shared infrastructure" | a third definition of risk next to the floor |
| C5 | `coordinate.md:74, 102-103`: a side session runs the full gate on its branch, then the coordinator gates the batch | two full gates per part (one each when the part merges alone) |
| C6 | `testing/SKILL.md:153`: repeat new and changed tests several times before merge | repeats for every new unit test |
| C7 | `verify.md:3-6`: hands-on check, screenshot and question after each visible task (inside a plan, in the final summary) | one owner round trip per small visual fix outside a plan |
| C8 | `web-ui-traps/SKILL.md:74`: a per-task axe spec | an audit per task |
| C9 | `orchestrating-subagents/SKILL.md:133-134`: a reviewer re-measures a sample of a builder's visual measurements before relaying | an extra agent per visual report |
| C10 | `implementer.md:17`: RISK default "one red run per test"; styling exempt as a carve-out | the carve-out pattern itself |

Already on main and kept: per-batch gate with `--verify` (#67), one fix round and one scoped
re-review per part (#65), the second fresh reviewer only on the floor (#65), styling exempt
(#69), the commit-time weak-test guard, the test-evidence shadow gates.

## Goals

1. A change's verification cost follows its risk class, and the class comes from a tool plus
   named classes anyone may raise and nobody may lower.
2. Small presentational batches cost a fraction of today's time and tokens (success check below).
3. No loss on what agents are measurably bad at: weak assertions, weakened tests, unproven runs,
   compounding errors across chained changes.
4. The always-loaded rules get shorter; the ceiling goes down.

## Non-goals

- Changing the release flow, the gate's legs, or the review JSON contract (`rigger.reviewer/1`).
- New delivery paths (no "skip the PR" lane): every change still lands through a PR and CI.
- Per-project tuning of the client build; this changes Rigger's defaults only.
- A CI-side check of test weakening (the commit-time guard stays the check; a CI job running it
  on the PR diff is a follow-up, see Open risks).

## Anti-goals (a failure even if it works)

- "Batch everything, verify once at the end": no per-change checks between chained changes.
- A floor narrower than main's, or one an agent can talk its way out of.
- A new carve-out per incident, or rules that grow.
- A guard promoted to blocking without measured catch and false-positive rates.

## Approaches

| | A. Carve-outs (status quo) | B. Two classes, computed floor (chosen) | C. Three lanes (light/standard/full) with separate delivery paths |
|---|---|---|---|
| Idea | full rigor default; exempt styling, copy, … one by one | cheap default for everything; full rigor where the tool or a named class puts a change on the floor | each lane its own PR/gate/review route |
| Rules size | grows per incident | shrinks (one table in a skill, one floor sentence in the rule) | grows (three routes) |
| Classification | agent judgment | tool output plus raise-only classes | agent judgment per lane |
| Risk | slow; every new change kind is full until someone notices | a floor miss gets the cheap path (mitigated: main's classes kept, review, CI, red proof for logic) | a light lane skipping the gate leaks private data in a public repo (sweep); research rejects batching |

**[call] B.** It is the research's "consistent with mainstream" column; C adds routes the research
does not support and keeps judgment; A is the cause of the problem.

## Design

### D1. Two rigor classes, one definition of risk

Every change is either **on the floor** or **standard**. "Shared infrastructure" and "security,
data, money" as separate triggers (C3, C4) fold into the floor.

**The floor** is the union of:

1. **Project hits** from `risk_floor.py` (D4): the project CLAUDE.md's `## Risk floor` path
   patterns and `symbol:` patterns. The section is read at the base and at the head, and the union
   applies; a change to the section itself is a hit.
2. **Token hits** from `risk_floor.py`: built-in path tokens (D4).
3. **Main's classes, kept as written** (`tests.md:14-20` on main): `security-check` (a check that
   enforces security, money or data integrity: capability, ownership, validation guarding storage,
   visibility, sanitiser, lock, amount), `migration` (a data migration), `schema` (a schema change).
4. **Added classes** (research verdict 6): `contract` (a public API or data contract),
   `concurrency` (locks, queues, parallel writers), `irreversible` (an action users cannot undo:
   mail sent, an external write, a deletion, a payment).

Without rigger-core installed the tool is absent: the floor is the project section read by hand
plus classes 3-4, and the rule says so ("needs rigger-core", as the safe-edit rule does).

Classes 3 and 4 are raised by whoever sees them: the plan, the brief, the builder, the reviewer.
Nobody removes a part from the floor once a tool hit or a raise put it there; coord_state records
both (D4). **[call]** classes stay named in prose: no language-independent detector exists for
them, and a keyword detector for "async" or "send" would flag most JS diffs (unmeasured, so not
shipped).

**Unit.** Test rigor applies per file or check: the floor row of D2 covers the checks in the hit
files and in the raised class, the rest of the part stays standard. Review depth applies per part:
a part with any hit gets the floor review (D6). Merging alone applies per part only for project
hits and classes 3-4. **[call]** a part with token hits only batches like any other: the review
probe found 15 of 15 client feature parts with a token hit, so merge-alone on tokens would end
batching.

A project with no `## Risk floor` section gets classes 2-4; `doctor` and `harness-setup` print one
line saying the section is missing.

### D2. What each kind of change gets

The table lives in the testing skill (loaded when tests are written). The always-loaded rule keeps
the floor sentence, the one-proof-per-logic-test sentence and one presentational clause, so a
session with rigger-rules alone (no testing skill) keeps #69's exemption; `implementer.md` (which
cannot load skills) carries the same three lines in its RISK field.

| Change | While working (each change) | New test | Red run | At the batch gate (once per PR) | Review |
|---|---|---|---|---|---|
| Logic, standard | affected tests (what you touched and its direct callers), lint and types on changed files | one per behaviour a user or caller would notice | one proof per new test: TDD red on unchanged code, or one named mutation | full suite, e2e, gate | D6 standard |
| Floor | same | same, plus one per check | security, money and data-integrity checks: per branch, table row, stage and wiring; other floor checks: one per branch, up to 5 per check, the rest listed (unchanged from main) | same | D6 floor |
| Presentational: style, copy and translations, markup with no branch, a config value off the floor | lint, build, and the real output compared with its reference (design, prototype, the page before the change) where one exists | none, except behaviour the style carries (focus, keyboard, state, a control hidden from a role), tested as behaviour | none | same; visual baselines, where the project has them, diff there; an updated baseline is a test change (D5) | D6 standard |
| Docs and comments | sweep and lint | none | none | same | D6 standard |

**[call]** the red proof stays for standard logic tests: weak assertions are the documented agent
failure (80.2%), and one red run costs seconds. **[call]** presentational work compares against a
reference, not "a look": the client build's front checked by eye cost about 40 parity-fix PRs.

### D3. Where the expensive checks run

- **Per change:** D2's "while working" column only. Seconds, not minutes (C1 cut). Applies in a
  single session as much as in a coordinated plan.
- **Per PR (a coordinated batch of up to 4 reviewed parts, a project-hit part alone; or one
  session's PR):** the full suite, full e2e and the project's gate run once on the PR head
  (coordinate step 5 on main). C5 cut: a side session no longer runs the full gate before it
  reports; it runs the project's incremental gate where one exists (Rigger: `gate.py
  --changed-modules`). When that refuses (a shared path: Rigger's `run_tests.py` refuses
  "shared file …; run the gate"), or the project has none, the side session runs its affected
  tests, lint and types, and reports their commands and output. **[call]** the batch gate's
  bisection (main's step 5) absorbs a red batch; the second gate per part is the larger, certain
  cost (median 8.5 min per run). Coordinate's evidence check (step 4) then reads the incremental
  gate's status and tree id, or the pasted affected-test output, instead of a full-gate pass line.
- **After merge:** `--verify` tree compare (main); the gate reruns only when the base moved.
- **Repeats of new tests** (C6): only for new e2e and timing-sensitive tests.
- **Owner check of visible changes** (C7): the builder's comparison with the reference stays per
  visible change (D2); the screenshot and the "is this what you want?" question go to the owner
  once per PR or plan batch, and per task for work with no PR (content, settings).
- **Axe** (C8): once per PR that changes UI, not per task.
- **Re-measuring a builder's visual measurements** (C9): only for floor parts and for the number
  the PR's report rests on.

### D4. `risk_floor.py`: the floor as tool output

New tool `plugins/rigger-core/tools/risk-floor/risk_floor.py`:

- **Diff mode:** `--base <rev> --head <rev>`; **path mode** for a brief written before any diff
  exists: `--paths <file listing paths, one per line>` with `--base <rev>` for the section.
  Optional `--repo <dir>`.
- **Section:** `## Risk floor` of the repository's root `CLAUDE.md`, read with `git show
  <rev>:CLAUDE.md` at base and head (path mode: base and working tree). Bullets: a backticked path
  pattern (`/`-ending covers a tree, `*` one segment, Rigger's existing form), or
  `` symbol: `<regex>` `` (Python `re`, matched on added and removed lines in diff mode; path mode
  skips symbols and says so). Line endings normalised before parsing.
- **Built-in path tokens**, matched case-insensitively against the words of a path (segments split
  on `/ \ _ - .` and camel-case boundaries), each listed with its plural and derived forms (e.g.
  `migration migrations migrate`, `permission permissions`, `role roles`, `secret secrets`). Files
  excluded from token matching: lock files (`*.lock`, `package-lock.json`, `pnpm-lock.yaml`,
  `yarn.lock`) and presentational extensions (`.css .scss .sass .less .po .pot .mo .html .twig
  .svg .png .jpg .md`). Project hits still apply to excluded files. Initial candidates: auth,
  permission, capability, role, policy, guard, nonce, csrf, token, secret, password, crypt,
  sanitize, escape, validate, identity, payment, price, amount, invoice, refund, billing,
  migration, schema, lock, and `functions.php`-style framework entry files named by the measure.
  The shipped list is what survives Task 2's measurement.
- **Output:** `floor: <path> <project|token> <rule>` per hit, then `risk-floor: <n> hits (<m>
  files read)`. Exit 0 with or without hits; exit 2 with `risk-floor: refused: <reason>` on a
  missing rev, an unreadable list, or 0 files read.
- **Measured before it ships** (Task 2), over Rigger's 68 merged PRs and the client build's merged
  PRs: (a) recall: of the client's Plan 1 task PRs labelled risky by its own list (permissions and
  roles, publish rules, identity and record-id meta, REST-exposed meta, importer validation,
  storage writes, schema), at least 90% have a hit; both post-merge security fixes are hit;
  (b) controls: 0 of at least 20 style-, copy- or markup-only PRs; (c) precision on feature PRs
  (not docs, not style) reported, with a token dropped when it adds no recall on the labelled set
  and at least one false hit. Token hits are candidates for test rigor and review depth, not for
  merge-alone (D1), so recall weighs more than precision. **[call]**
- **Wiring:** the coordinator runs path mode before a brief and diff mode before a review, and
  pastes the output into both briefs; a single session runs diff mode before it opens its PR. The
  rule names the tool by its path under the rigger-core plugin folder. `coord_state.py init --into
  <branch>` (default: the remote HEAD's branch, else `main`), wired into `coordinate.md` step 1;
  `move <part> built` runs diff mode from `git merge-base <into> <head>` to `<head>` and records
  `floor` and `floor_hits`; a refusal refuses the move. `move <part> <state> --raise <class>`
  records a raise (class names from D1 3-4) and can never clear one. `show` prints `floor` as
  `project`, `token`, `raised` or `no`. The reviewer runs diff mode and lists a part tested or
  reviewed below its floor under `SHORTCUTS` as `floor lowered`.
- It is on Rigger's own `## Risk floor` (it decides the floor).

### D5. Hard rules in hooks, measured first

Two rules allow no exceptions: a claim that tests pass carries the command and its output; no
test is weakened to get green.

- **Visual baselines count as weakening** (new; the guard's docstring lists snapshot updates as
  undetected today, `weak_test_guard.py:92`): a commit that modifies, deletes or renames away a
  Playwright `*-snapshots/` image or BackstopJS `bitmaps_reference/` image, or changes or removes an
  existing entry (`exports[...]`) of a Jest/Vitest `.snap` file, needs the existing
  `Test-change: <reason>` line. A new image or a new `.snap` entry is no finding. A command that
  runs a snapshot updater of a test runner (`playwright test --update-snapshots`, `jest`/`vitest`
  with `-u` or `--updateSnapshot`, `backstop approve`; never a `git` word such as `git add -u`) and
  commits in one call is recorded as a shadow row only, never denied, until a later measurement over
  transcripts supports it. Measured first (Task 5): the file rule is replayed over the commit
  history of Rigger and of every local repo with baselines; each would-deny is labelled, and a
  false one is a change with no visible difference (an image re-encoded with identical pixels, a
  `.snap` entry reformatted with the same value). The file rule ships only if at most 1 in 20
  would-denies is false. **[call]** reuse the existing guard and reason line; no new hook handler.
- **Proof of run moves to the commit gate.** The Stop handler is `async` (cannot block), pinned so
  by `tests/test_repo.py:383`, and the repo's latency spike measured it at p95 145-189 ms on Windows
  with a 60 ms launcher floor, so a synchronous Stop gate is out. **[call]** the commit gate
  (`commit_shadow.py`, already synchronous, verdicts `fresh`, `verified`, `same_call`,
  `unknown/hidden`) gets an `enforce` mode: in a repo whose `.claude/gates.json` sets `"commit":
  "enforce"`, a commit with no passing check after its newest committed file is denied with the
  reason (`same_call` and `unknown/hidden` are not credit, as the README says). It ships only if
  the existing `commit-unchecked` trial's keep criterion is met (would-deny at most 1 commit in 20
  for reasons the user rejects, 30 user labels, 2 projects); otherwise the commit gate stays shadow
  and the final summary says by how much it missed. Labels stay in the plugin data folder
  (`labels.jsonl`), never in the repo. Opt-in per repo even when it passes: the reader's known gaps
  (a zero-test run with exit 0, a script matched by name) mean it cannot be the only check.
- The Stop shadow stays as it is.

### D6. Review: one cheap correctness review per part

- Every part (in a single session: every PR) gets one review on the `reviewer` slot, correctness
  only: the brief says to skip style and naming, report Critical and Important, and list Minors
  without a fix round (main's backlog rule). The batch PR adds no review of its own.
- Every part keeps main's one fix round and one scoped re-review (`sonnet`, #65).
- **[call]** model: `sonnet` for a standard part; the strongest model for a part with any floor
  hit or raise; main's second fresh round after the fix round (#65) only for project hits and
  raises, not for token-only parts (15 of 15 client feature parts hit a token); the strongest model
  for a plan's final review. A plan that ships as one PR: its PR review is the final review.
- Plan review (`plans-main.md:14-16`) and per-task review "for security, data, money, shared
  infrastructure" (C4) become "a plan that touches the floor" and "per part on the floor".
- **[call]** a `sonnet` review is cheap but weaker; floor parts get the strongest model because
  the owner's notes record that repeated reviews missed the identity-guard bug, so the floor relies
  on red runs per branch more than on review count.

### D7. Rule-change policy

- An always-loaded rules file changes only in a curation run (`rigger-lessons:curate-lessons`),
  on a second occurrence of a class, or at once after one severe incident: a security breach,
  data loss, money moved wrongly, or broken production. One non-severe incident goes to the
  lessons inbox only.
- A curation run that adds bytes to the printed rules removes at least as many.
- Lives in `rigger-lessons/rules/lessons.md` by rewriting its "Second occurrence" bullet in place
  and in the curate-lessons skill; Rigger's repository CLAUDE.md gets one line: a PR that touches
  `plugins/*/rules/` names its incidents or the severe one in its body.

### D8. Byte budget

The ceiling test sums the Windows rendering (27,293 B today); budgets below are the per-file
block sizes that sum produces (raw CRLF file sizes differ by a few dozen bytes).

| File | Now (B) | Target (B) | How |
|---|---|---|---|
| `rigger-rules/rules/tests.md` | 2,462 | ≤ 2,350 | bullet 1: affected checks per change, full suite, e2e and gate once per PR; bullet 3: floor sentence (tool path, kept and added classes, raise-only) and the two-intensity floor rigor; the shared-infrastructure tier goes; one presentational clause stays |
| `rigger-rules/rules/plans-main.md` | 2,144 | ≤ 2,110 | plan and per-task review clauses → "the floor" |
| `rigger-rules/rules/verify.md` | 1,657 | ≤ 1,700 | split: compare with the reference per visible change; screenshot and question once per PR or batch |
| `rigger-lessons/rules/lessons.md` | 4,236 | ≤ 4,236 | D7 rewrites one bullet in place |
| Total printed (Windows) | 27,293 | ≤ 27,200 | |

`RULES_CEILING_BYTES` goes to the measured Windows total rounded up to the next 100 (≤ 27,200). The tests.md target is a budget, not
a measured fit: the floor sentence alone is about 450 B, so Task 3 cuts the rest of the file to
meet it, and a miss is reported, never paid for by raising the ceiling.
Every wording change gets its `RULES_WORDING` pair in `tests/test_assembly_golden.py`, applied in
order (a pair's old side is the frozen fixture text or the previous pair's result); sentences
pinned elsewhere (`test_core_wiring.py:24-25`, `test_coordinate_wiring.py:322`,
`test_plugin_rules.py`) change in the same commit.

## Success check

Three arms, so this change is not credited with what #61-#69 already did:

| Arm | Plugins |
|---|---|
| incident | tag `v0.9.4` (the live checkout on the incident dates) |
| main | `11b3933` |
| change | the branch head after Task 7 |

**Benchmark** (`scripts/bench_rigor/`): a fixture web project (HTML, CSS, one JS module with a
`node --test` suite, `npm run gate` = full tests plus lint, a CLAUDE.md naming that gate) and one
brief: three style fixes, one copy change, one logic fix in the JS module. Each change touches its
own file region, so a test or a red run is attributed to a change by the files it asserts on.

- Arms run back to back in one sitting on one recorded CLI version and binary, with the same
  superpowers version loaded in every arm, 2 runs per arm, each run with its own `Job:` id and its
  own temp `CLAUDE_CONFIG_DIR`. Login: the owner logs in each temp config once (a `secrets` stop;
  no token is written by an agent).
- **Measures**, each defined on a known-answer transcript before the runs:
  - wall time: first to last record timestamp over the run's transcripts;
  - tokens: output plus cache read, summed per unique `message.id` over every `.jsonl` under the
    run's temp config `projects/` folder (main session and subagents; `token_audit.py job` reads
    subagents only, so it is not the measure);
  - test-runner calls and failing test-runner calls, by command regex on Bash and PowerShell tool
    calls, attributed to a change by the test files named;
  - new tests: test cases added (`test(`/`it(` lines in the final diff), per change;
  - red runs: failing test-runner calls that follow an edit to a non-test file of that change and
    precede its restore, plus `safe_edit.py --run` calls;
  - full gates: `npm run gate` calls;
  - logic red proof shown: the logic fix's new test appears failing on its own assertion.
- **Positive control:** the incident arm must show at least one new test or red run on a style or
  copy change; if it shows none, the fixture does not reproduce the incident and the benchmark is
  void (reported, not tuned after the fact).

| Measure | Pass |
|---|---|
| Wall time, change vs incident | ≤ 40% |
| Tokens, change vs incident | ≤ 50% |
| Tokens, change vs main | ≤ 80% |
| New tests and red runs on style and copy changes | 0 |
| Logic fix: new test shown red on its own assertion | yes (no-regression) |
| Full gates in the change arm | 1 |
| A planted weakening (assertion removed; snapshot changed) committed without `Test-change` | denied (no-regression) |

Usage: 6 real-model runs, about 2-3 h of the owner's plan window.

**Field check:** the first real presentational batch after release is measured the same way and
compared with the incident session (found in the client project's transcripts by date and brief
text, Task 1). **[call]** the benchmark decides; the field number is reported, not gated.

## Estimate

| Task | Agent h | Code lines | Test lines |
|---|---|---|---|
| 1. Benchmark fixture, runner, two baseline arms | 3.5 | 260 | 160 |
| 2. `risk_floor.py`, measured token list (floor) | 4.5 | 360 | 480 |
| 3. Always-loaded rules, golden, ceiling | 2.5 | 50 (rules text) | 90 |
| 4. Skills, command, agents, templates, doctor | 3.5 | 130 (text and doctor) | 150 |
| 5. Baselines in the weak-test guard, measured first (floor) | 3.5 | 160 | 320 |
| 6. Commit gate enforce mode, trial first (floor) | 3.5 | 120 | 260 |
| 7. `coord_state` floor records and raises (floor) | 3 | 110 | 200 |
| 8. Success run and report | 2 | 0 | 0 |
| **Total** | **26** | **~1,190** | **~1,660** |

Tasks 2, 5, 6 and 7 change paths on Rigger's own floor (the new `risk-floor/`, `weak-test-guard/`,
`test-evidence/`, `coord_state.py`), so they get full rigor and merge alone; the estimate includes
that. Comparable tools here are larger (`weak_test_guard.py` 1,582 lines), so the line estimates
are for the added code only.

## Simpler version

Tasks 3, 4 and 5 only (~9.5 h, ~340 code-or-text lines, ~560 test lines), with the floor sentence
naming the project list and the classes instead of the tool, and Task 4 without the tool output in
briefs, `init --into`, `--raise` and the `floor lowered` check. It drops: the computed floor (D4; an
agent can still under-classify, and nothing records a raise), proof-of-run enforcement (D5's
commit gate stays shadow), and the benchmark (field check only, so no controlled number).
**[call]** the full version: a floor an agent cannot lower is the point of direction 4, and
without the benchmark the change has no measured success.

## Open risks

- Token hits miss a guard in a generically named file (`helpers.php`): mitigated by main's classes
  (kept), project `symbol:` lines, and the review; Task 2 reports the measured recall.
- Dropping the side session's full gate moves failures to the batch gate, where bisection costs a
  gate per split. Accepted: batches are at most 4 parts; shared-path parts already run more.
- Either enforcement (baselines, commit gate) may miss its bar; then that rule stays prose and the
  final summary says so.
- No CI-side check: a weakened test committed with `--no-verify`-like bypasses or outside Claude
  reaches the PR. A CI job running the weak-test guard on the PR diff is the follow-up.
- Benchmark: real usage (~2-3 h of the plan window), n=2 per arm, non-interactive `claude -p`
  (no `AskUserQuestion`, SDK entrypoint) rather than the desktop session the incident ran in;
  thresholds are set wide for that reason.
- The `sonnet` part review is weaker than today's per-task strongest-model review on non-floor
  parts outside a coordinated plan; floor parts keep the strongest model.
