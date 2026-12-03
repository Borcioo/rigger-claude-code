# Process optimisation design: fewer tokens per merged part

The plan is `docs/superpowers/plans/2026-12-03-process-optimisation.md`.

## Objective

The weekly token window comes first and wall-clock second. Every change below says which of the two
it moves, by how much at most, and what stays fixed.

## Evidence base

The figures come from five working files, cited by file name:

- `measure-process.md`: transcript measurements over 830 transcripts, 2026-11-15 to 2026-12-03,
  covering Rigger, its predecessor harness and the shellwise guard, plus one WordPress client
  build.
- `research-task-granularity.md`: research and an adversarial review of the idea "many small tasks
  versus few large ones".
- `client-granularity-answer.md`: the client build's own numbers. This document cites the file
  under this alias, because its real name carries the client's name.
- `notes-task-granularity.md`: the owner's idea and the rule-change candidates R1-R3.
- `review-process-opt.md`: an adversarial review of the first version of this spec. Its check
  scripts re-read the same corpus (837 files by then); a control reproduces the 13 same-tree reruns
  and 117 min exactly.

Marks:

- `[M]` is measured and `[E]` is estimated, as the client build's file and the research mark them.
- `measure-process.md` has no marks. All of its numbers are measured from transcripts and are cited
  as `[M, measure-process §n]`.
- A number computed here from measured ones is marked `[M, derived: a / b]`.

Caveats carried from the sources:

- Counted Critical and Important findings (C+I) are not de-duplicated across rounds.
- Severities are the reviewers' own labels.
- No control report of the measurement held a Critical finding.
- Thread linking is heuristic. Rounds 4 and 5 rest on n=9 and n=6.
- Only 26 tree ids survived in gate logs.
- The fix-like worker share uses a description regex and is an upper bound.

### Where the tokens go

| Figure | Value | Source |
|---|---|---|
| Cache read | 17,251M, 98.2% of all tokens | [M, measure-process §4] |
| Output | 62.6M, 0.4% | [M, measure-process §4] |
| Cache write | 247.8M, 1.4% (185.4M of it 1-hour) | [M, measure-process §4] |
| Worker/implementer subagents | 7,074.7M cache read in 30,454 messages: 41% of cache read, ~232k per message | [M, derived: 7,074.7 / 17,250.9; 7,074.7M / 30,454] |
| of which fix-like worker runs | 106 runs, 3,256M cache read, 18.7% of cache read, ~30.7M per run | [M, review-process-opt.md F6] |
| Coordinator-like top-level sessions (9 files) | 3,476.3M cache read in 10,703 messages: 20% of cache read, ~325k per message | [M, derived: 3,476.3 / 17,250.9; 3,476.3M / 10,703] |
| Side sessions started by a peer brief | 77 sessions, 23.0% of cache read | [M, review-process-opt.md §7] |
| Reviewer subagents | 11.3M output, 1,804M cache read: 18% of output, 10% of cache read, ~162k per message | [M, measure-process §4; derived: 1,803.8M / 11,154] |
| Later review rounds (re-review + second round) | 4.26M of 10.55M reviewer output (40%), 677 of 1,690 Mtok reviewer cache read (40%), 29.5 of 68.9 reviewer wall-hours (43%) | [M, measure-process Summary 5, §4] |
| Later review rounds, share of all tokens | 6.8% of output, 3.9% of cache read | [M, derived: 4.26 / 62.56; 677 / 17,251] |
| Shellwise re-reviews, share of the later rounds | 68% of later-round reviewer output, 71% of their cache read | [M, review-process-opt.md F5] |
| Session-start prefix (first-turn context × messages) | ~31% of all cache read. Subagents start at 57k (p25-p75 55-58k), top-level sessions at 95-100k | [M, review-process-opt.md F14] |
| Cache read on turns at 200k context or more | 75.6% of all cache read | [M, review-process-opt.md F11] |

Cache reads scale with context length times turns. No review or gate rule moves more than a few
percent of them. The session-start prefix and long contexts are the large pools. Fix-like worker
runs are 18.7% at most, after first and later reviews together. That is more than all later review
rounds (3.9%), so a round avoided saves more in its fix worker than in its reviewer.

**Weighted by price.** With the rates in `plugins/rigger-core/tools/token-audit/prices.json`
(claude-opus-5-5: 0.20 per Mtok cache read, 20 output, 8 for a 1-hour cache write, 5 for a 5-minute
one), cache read is about 53% of cost, cache write about 28% and output about 19% [derived from the
§4 totals]. The review recomputed it per model: 55 / 26 / 19% [M, review-process-opt.md §1]. The
window's own weighting is not published, so this only ranks the pools.

A cache write costs a multiple of a cache read per token:

| Model and write | Multiple |
|---|---|
| claude-opus-5-5, 1-hour write | 40x |
| claude-opus-5-5, 5-minute write | 25x |
| sonnet | 20x |
| claude-fable-5-1 | 80x |

Every break-even below is computed per model, never with one constant.

## Workstreams

### W1: Review rounds scoped by evidence

**Evidence.**

- After round 1, 68 scoped re-reviews and 12 second whole-change rounds reported 148 C+I, 65 of them
  tagged Pre-existing [M, measure-process §1b].
- All 27 Critical findings after round 1 came from fail-closed guard code: the shell-guard hooks 16
  and shellwise 11 [M, measure-process §1c].
- The client build ran 13 re-reviews (12 counted) with 0 C+I. Its 5 second rounds found 8
  Important, 0 Critical [M, measure-process §1c, §1d].
- **Second rounds earn their run on floor code.** Of the 13 Important findings later second rounds
  reported (client build 8, Rigger 2, phase 3b 3), 12 sit on floor-class checks: ownership,
  capability, validation guarding storage, and fail-open paths in `review_scope` and `slot_check`.
  The thirteenth is a README line [M, review-process-opt.md §2]. 8 of those 10 second rounds found
  at least one.
- **The reviewer's Pre-existing tag is relative to the base of the diff it is given.**
  `plugins/rigger-review/agents/reviewer.md:12` says "the base commit already had". In a re-review
  of a fix diff, that base is the pre-fix head. So the tag also covers the part's own unmerged code:
  7 of 16 re-review Criticals carry it, all fail-open paths [M, review-process-opt.md F1].
- **The re-plan rule was not enforced.** Shellwise threads ran to F + 9 re-reviews (T9) and F + 6
  (T6) while "a second fix round means re-plan" was already a rule [M, measure-process §1e].
  `coord_state.py` counts no rounds.
- **Confirmation runs cost little.** 8 confirmation runs, 44k output tokens (0.07% of all output),
  median 1.3 min; one refuted a claim [M, review-process-opt.md F18].
- In the client build, both post-merge security fixes were paths around a guard [M,
  research-task-granularity §A].

**Change.**

1. **Risk floor.** The floor is a class of checks plus a project list.
   - The class: checks that enforce security, money or data integrity (capability, ownership,
     validation guarding storage, visibility, sanitiser, lock, amount), and data migrations and
     schema changes.
   - The list: path and symbol patterns under a `## Risk floor` section of the project's CLAUDE.md.
     Nobody lowers the floor. A project without the section uses the class alone.
   - Rigger's own list holds every hook handler named in any plugin's `hooks.json`, plus the tools
     the review found missing: weak-test-guard, test-evidence, the lessons inbox guard, the context
     and compaction guards, review-scope, slot-check, `coord_state.py`, `run_tests.py`, `sweep.py`
     and `gate.py`.
   - A wiring test checks both directions, so a stale list fails: every handler in any `hooks.json`
     matches a pattern, and every pattern matches a tracked file.
   - The coordinator matches the part's changed paths against the patterns and names the hits in
     the brief.
2. **Second fresh reviewer.** It runs for every change on the floor. Today's text says
   "Risk-full"; the floor replaces that word. Migrations and schema stay in, and nothing on the
   floor loses its second reviewer. R2's combined pass is not adopted: second rounds are the
   productive later round, finding C+I in 8 of 10 runs.
3. **Two tags for findings outside the fix diff.** The re-review brief names three commits: the
   part's merge base, the part's head before the fix, and the fix diff.
   - *In the part's range*: introduced between the merge base and the part's head. It enters the
     fix round, blocks the merge and counts for the stop rule, whatever the fix diff was.
   - *Pre-existing*: present at the part's merge base. It never opens a round. The orchestrator
     files it to the phase backlog (Minor) or to a separate session (Critical and Important). A
     Pre-existing Critical in floor code gets that session at once.
4. **Re-review scope.** A re-review reads the fix diff and the findings it answers. Files the first
   review never saw are reviewed whole. Today's "or on a Risk-full change" whole-change read goes;
   the second fresh reviewer (2) covers floor parts.
5. **Stop rule.** A part gets at most one fix round and one scoped re-review.
   - A re-review with no Critical or Important finding in the part's range ends the part's review.
   - A re-review with one stops the part for a re-plan.
   - `coord_state.py` enforces it: it refuses a part's second move into `started` from `built` or
     `reviewed`, or from `blocked` entered from one of them, since its last re-plan (the first is its
     one fix round; the build's move from `planned` and moves from `blocked` entered from `planned`
     or `started` do not count) unless `--replan <plan path>` names an existing file. The move
     records the re-plan path.
6. **Confirming a Critical.** Two fresh agents confirm a Critical only when the author disputes it,
   with a quoted `file:line`. An undisputed Critical goes straight to the fix round. This saves
   wall-clock on every undisputed Critical, not measurable tokens.

**What it saves, stated honestly.**

- Change 2 saves almost nothing. With the floor applied correctly it removes at most the two
  non-floor second rounds (#115, #125): 233k output (0.4% of all output) and 43.6M cache read
  (0.25%) [M, review-process-opt.md F2].
- The gains come from changes 3-6:
  - the stop rule caps the long tails, which are 68% of later-round reviewer output in shellwise
    alone;
  - scoped re-reviews;
  - fewer confirmation runs.
- Each round avoided saves one review run (about 8M cache read) plus one fix worker (about 30.7M)
  [M, review-process-opt.md F6]. W1's token saving is the rounds avoided times about 39M cache read.
  Task 1 measures fix-round worker tokens per round, and Task 9 counts the rounds.

**Risk.** A re-plan stop on a long-tail part costs a planning pass. The measured tails (9 re-reviews)
cost more. The floor list goes stale when a new guard lands; the two-way wiring test turns that into
a red test.

**Non-negotiable.**

- A per-task first review for security, data, money and shared infrastructure.
- A second fresh reviewer for everything on the floor.
- A non-author review before the default branch.
- Red runs on every floor check.
- A finding marked `disputed` only with a quoted line.
- A blocked review when the `reviewer` slot is empty.
- A finding in the part's own range never merges unfixed.

### W2: Gate dedupe, tooled

**Evidence.**

- 284 gate runs, 38.8 gate-hours, median 8.5 min [M, measure-process §2].
- 13 reruns on an unchanged tree after a green run cost 117 min [M, §2], 5.0% of gate time
  [derived: 117 / (38.8 × 60)]. All 13 pairs had the same options, and all came within 83 min of the
  earlier run [M, review-process-opt.md §1, F7].
- 19 of 261 heads were gated twice [M, §2].
- `--verify` was called 160 times, 140 of them matching [M, §2].
- Cross-merge duplication cannot be measured, because tree ids were logged for only 26 runs [M,
  §2].

**Change: `gate.py`.** It refuses to rerun on content it has already passed.

- **The check.** Before it opens `status.txt` for writing, `gate.py` reads the earlier one.
  - It refuses when that file's last line is a pass line on the current tree id.
  - The file must hold exactly one matching `request <sha256>` line.
  - The file must be younger than 24 h.
- **On a refusal.** It prints the earlier pass line, its age and its skipped-leg count, plus
  "rerun with --force", and exits 0. `status.txt` stays byte-identical. `--force` always runs.
- **The request hash.** It is written after `TREE` and the notes, and covers:
  - every leg's name, command and skip reason, which captures `--release`, the denylist path, the
    distro, a skipped Linux leg and `--no-claude`;
  - every note line, including the `mode:` line, which carries the changed-modules base, merge base
    and modules. The changed-modules leg's command names only its list file;
  - the denylist file's content hash;
  - `sys.version` and `platform.platform()`;
  - the resolved path of each tool whose presence turns a test file into a SKIP (`sh`, `pwsh`,
    `node`, `shellcheck`, `php`, `claude`, `wsl`), from one list in `run_tests.py` that the tests
    import.
- **When it runs anyway.** A missing or unreadable status file, no request line, two request
  lines, another hash, a fail line, an older pass, or a tree id it cannot compute all mean run. Any
  doubt means run.
- **History.** Every run, a refused one included, appends one line to
  `<git common dir>/rigger-gate/gate-history.tsv`. That is one file for every worktree and snapshot
  of the repository, outside the tree, and it survives temp cleanup. The columns are:
  - ISO time
  - checkout root
  - tree
  - request hash
  - outcome (`pass`, `fail` or `same-tree`)
  - `forced` or `-`
  - seconds

  Without a common dir it falls back to the temp gate folder; a same-tree refusal prints the path
  it used (`# history <path>`), a run that executes its legs prints only a failed write. It writes
  each line with a single `os.write` on an `O_APPEND` descriptor, so two gates at once never
  interleave a line. This is W6's "the gate always logs TREE": `status.txt` already holds the tree
  id, but it is overwritten per run.
- **`--snapshot`.** It forwards `--force` only when the commit's own `gate.py` accepts it. A ref
  older than this change gets no `--force` and prints why.
- **Scope.** The refusal catches same-checkout reruns, which are the measured 117 min. Reuse across
  checkouts stays with `--verify`.

**Change: `coordinate.md` and `orchestrating-subagents`.** Merge points use one pull request per
batch:

- **Batches.** Parts that are ready together merge as one batch.
  - A batch holds at most 4 parts.
  - A part on the risk floor merges alone.
  - The batch's pull request is a candidate branch that holds the parts' merges and the
    coordinator's `CHANGELOG.md` lines. Its body lists each part with its head sha.
- **The gate.** The coordinator gates the batch's head once (`--snapshot`) and merges the batch's
  pull request only on a green batch gate. After the merge it verifies the merged tree against the
  gated one (`--verify`, or a tree-id compare elsewhere).
- **A red batch.** The coordinator gates the batch without the part it suspects. If that is red
  too, it splits the batch in half. The part found sends back with `move <part> started`.
- **No reuse of a side session's pass.** The coordinator's `CHANGELOG.md` line is on the
  candidate branch, so the batch head's tree never equals a part's gated tree: every batch gets its
  own gate, and `gate.py`'s same-tree refusal saves only identical reruns.
- **Evidence.** The side session's closing lines name its `status.txt` path and tree id.
  - Rigger: `gate.py --verify <its status.txt>` checks a part's head before it joins a batch.
  - Elsewhere: the coordinator computes `git rev-parse <checked sha>^{tree}` itself and compares it
    with the tree id the side session's gate printed.
- Part branches stay until the plan ends.

**What it saves.** The 117 min of same-tree reruns, one gate and one CI run per batch instead of per
part, and the coordinator turns spent waiting. Gate runs are local processes, so this is mainly
wall-clock.

**Risk.**

- A batch squash is one commit, so revert and bisect work per batch. The 4-part cap and
  floor-alone keep that small.
- An environment change outside the request hash, such as WSL contents, can still be refused for
  up to 24 h. `--force` covers it, and every refusal line says so.

**Non-negotiable.**

- The full gate on every tree that merges into the integration branch. A verified identical tree
  counts as that gate.
- No gate skipped for a lighter path.
- The sweep runs on every gate.

### W3: Estimates and task size

**Evidence.**

- On the 4 tasks the client build recorded, line estimates were low by 3.0-3.8x for code and
  3.9-6.5x for tests [M, client-granularity-answer §1]:
  - t3: 2850 vs 930 code, 2124 vs 540 tests
  - t5: 2274 vs 730 code, 1243 vs 240 tests
  - t8: 2160 vs 730 code, 1500 vs 230 tests
  - t6: about 3.8x code and 5.7x tests
- The plan went on with the same estimates [research-task-granularity, Conflicts row 10].
- The superpowers writing-plans skill holds both "bite-sized tasks" and "split only where a reviewer
  could meaningfully reject one task while approving its neighbor" [research-task-granularity,
  Review].

**Change in `plans-main.md`** (audience: main sessions, which plan and coordinate), with one clause
in `plans.md`:

1. **The ratio.** After the first task of each kind merges (code, rule text, docs), the coordinator
   takes that task's actual-to-estimate ratio from its build report.
   - Code and tests count apart.
   - The counts come from `git diff --numstat <base> <head>`, excluding fixtures, `.po`/`.pot`,
     lock files and build output.
2. **The rescale.** The coordinator rescales the remaining tasks of that kind and records the
   ratios in the state file.
3. **Over the cap.** A plan states its per-task cap in its header (default: 4 agent hours). A task
   whose rescaled estimate exceeds the cap is cut before it starts.
4. **The comparison.** The "twice its estimate" rule in `plans.md` compares against the rescaled
   estimate where the state file records one.
5. **Cutting tasks.** Plans cut tasks where a reviewer could reject one apart from its neighbour,
   never by steps.

**Risk.** One pilot per kind may not be typical. The next merged task of that kind updates the
ratio.

**Non-negotiable.** Stop and report on twice the estimate outside an approved plan.

### W4: Context cost, the largest token lever

**Evidence.**

- The session-start prefix is about 31% of all cache read [M, review-process-opt.md F14].
- 75.6% of cache read is on turns at 200k or more [M, review-process-opt.md F11].
- Workers run a median mean context of 193-206k from a 57k start [M, review-process-opt.md §7].
- 23 of 77 side sessions had a gap over an hour. 32.8M of 249.5M cache write (13%) was written on
  the first turn after such a gap [M, review-process-opt.md §5].
- `plugins/rigger-core/hooks/hooks.json` runs the compaction guard with `--hard-cap 560000
  --coordinator-cap 650000`. The guard's floor is 200k and the context reminder fires at 200k.

**Change.** Measure first (plan Task 1). Task 1 records, per role and model:

- turns, and the first-turn context with its sources: the bytes Rigger's own hooks print, against
  the host's tools, MCP servers and skill list
- mean, p90 and max context
- cache read and cache write
- fix-round worker tokens per round
- for review and standby sessions, the context at each part boundary
- the cost of a fresh session (start context, onboarding reads and output) against compaction at a
  part boundary (context after compaction, cache write)
- cache write on the first turn after a gap longer than the cache lifetime
- worker tool-output tokens by tool
- the merged parts in the window, so every saving is per merged part

The thresholds below are fixed now and can fail either way. A candidate ships (plan Task 8) only
when its condition holds and its projected saving in weighted cost per merged part is positive. The
report says which shipped and which did not.

The break-even for replacing a session, per model:
`(new context × write rate + onboarding reads × read rate + onboarding output × output rate) / (Δcontext × read rate)`,
in turns.

| Candidate | Ships when | Rule shape if shipped |
|---|---|---|
| C1. A fresh session for a warm review or standby session at a part boundary | (a) Review and standby sessions hold at least 5% of all cache read. (b) Their median context at the start of part k≥2 is at least 100k above part 1's start. (c) The median remaining turns per part exceed the measured break-even for the session's model. (d) A fresh session beats compaction at the boundary on weighted cost. | After the part where (b) and (c) hold, the coordinator gives the next part to a fresh standby. The threshold is a context T below the 560k hard cap. |
| C1x. A fresh session when the cache has expired | Part boundaries after a gap longer than the cache lifetime, where the session's context exceeds a fresh session's measured start, make up at least 2% of all cache write | A review or standby session idle past the cache lifetime at a part boundary is replaced by a fresh one. It needs no context threshold. |
| C2. A coordinator evidence script | Evidence checks (head sha, clean status, gate pass line, tree id) cost the coordinator at least 3 turns per merged part. Saving those turns at the coordinator's mean context is at least 1% of a merged part's weighted cost. | `coord_state.py evidence <part>` prints the four facts in one call from the commands it runs. The coordinator still checks evidence, not a report. |
| C3. Tool output kept out of the context | One tool kind's results are at least 20% of worker context growth | That tool's output goes to a file, and the agent reads the count lines (as the gate already does). |
| C4. The session-start prefix | Rigger's own hook output is at least 10k tokens, or at least 15% of the subagent first-turn context | The subagent rule parts are cut to a target fixed from the measurement. `/rigger-core:doctor` prints the host's prefix (tools, MCP servers, skills) as a configuration finding. |

Every rule line printed at session start is read again on every turn. Each candidate's rule text
replaces text, and the plan reports the net line change.

**Risk.**

- A fresh session pays its context again as cache write; the break-even guards that.
- A threshold set between the compaction limits interacts with them. Before any threshold change,
  list every other limit compared against it: the 200k floor, the 560k hard cap, the 650k
  coordinator cap and the 200k reminder, read from `hooks.json`, not from the script's defaults.
- Cutting the prefix removes text agents act on. C4 cuts only text no subagent rule test pins.

**Non-negotiable.**

- The compaction guard's safe-point rule.
- The coordinator checks evidence, not reports.

### W5: The checker before the code

**Evidence.**

- The client build's second plan merged 77 PRs, 52 of them titled "fix", and 35 of its last 41 were
  parity fixes [M, client-granularity-answer §3, §5].
- Visible gaps were found by eye and needed a computed-style diff tool and about 40 parity PRs [M,
  client-granularity-answer §5].
- Tests generated after faulty code detect fewer faults [research-task-granularity §C.4].

**Change in `plans-main.md`.**

1. Task 1 of a plan builds the cheap machine checks later tasks rely on: a visual diff against a
   reference where one exists, and a completeness test for field lists.
2. A plan writes the expected values of low-risk tests next to the task.

**Risk.** Task 1 grows. The check pays once two or more later tasks rely on it; a plan with none
skips it with a one-line reason.

**Non-negotiable.** Expected values come from the requirement, and every check that can report
nothing has a positive control.

### W6: Measurability

**Evidence.** The research's Measurements 1-4 need data the transcripts lack today: a stage label
in briefs, tree ids (only 26 [M, §2]), and per-finding attribution beyond `## Findings`.

**Change.**

1. **The Job line.** Every brief's first line is the bare `Job: <plan>.<task>.<stage>`:
   - `<plan>` is the plan file name without `.md`.
   - `<task>` is `t<N>`.
   - `<stage>` is one of `build`, `review`, `fix`, `rereview` or `second`.

   `token_audit.py` fullmatches line 1 against `Job: (\S+)` and matches the id exactly, so a total
   for a stage is one `job` call per id. A plan total is the sum of those calls; the transcript
   measurement scripts group by prefix. `job` reads subagent transcripts only. Side-session briefs
   carry the same line for the measurement scripts.
2. **Gate history.** The gate writes its history file (W2).
3. **Coordinator moves.** These already keep timestamps: `coord_state.py` appends
   `{from, to, at, evidence}` to each part's `history`, and `state.py clean` keeps `parts.json` 14
   days plus 60 archived. The new `--replan` move records its path (W1).

**Risk.** A wrong Job label misfiles a measurement.

**Non-negotiable.** A measurement fails on 0 files read and has a known-answer control. A threshold
is fixed before its numbers are read and is judged per merged part.

## Dropped (from the research)

- The project-level time curve "code first, tests later".
- Size and layer as plan fields.
- Deny-only stubs, and the stub lane as a default.
- Any light path that skips the gate or the sweep.
- R2's merged re-review and second round (W1 change 2).

## Estimate

| Part | Agent hours | Code lines | Test lines | Rule and doc lines |
|---|---|---|---|---|
| Measurement (W4) | 3 | ~400 of scripts outside the repo | 0 | 0 |
| `gate.py` (W2, W6) | 4 | ~140 | ~330 | ~20 |
| `coord_state.py --replan` (W1) | 1.5 | ~30 | ~60 | ~5 |
| Risk floor list and wiring test (W1) | 1.5 | 0 | ~80 | ~25 |
| Review rules (W1) | 2 | 0 | ~40 | ~25 |
| Merge-point rules and Job line (W2, W6) | 2 | 0 | ~40 | ~25 |
| `plans-main.md` (W3, W5) | 1 | 0 | ~20 | ~12 |
| Context rules (W4, conditional) | 2 | ~40 (C2 only) | ~60 | ~15 |
| Re-measurement | 2 | 0 | 0 | 0 |
| Total | ~19 | ~210 | ~630 | ~127 |

Simpler version: the `gate.py` refusal, the stop rule with `--replan`, the two tags and the Job line.
It drops the batch merges, W3, W5 and the context rules. It keeps the tooled savings and the
long-tail cap, and loses the largest token lever (W4).

## Open questions

1. The re-measurement needs a comparable window: one plan of 10 or more parts run under the new
   rules.
2. A `floor` mark printed by `review_scope.py` for paths matching the project's patterns would make
   the floor check mechanical for reviewers too. This design leaves that to the coordinator's path
   match in the brief.
