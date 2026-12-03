# Process optimisation design: fewer tokens per merged part

The plan is `docs/superpowers/plans/2026-12-03-process-optimisation.md`.

## Objective

The weekly token window comes first and wall-clock second. Every change below says which of the two
it moves, by how much at most, and what stays fixed.

## Evidence base

The figures come from four working files of the measurement, cited by file name:

- `measure-process.md`: transcript measurements over 830 transcripts, 2026-11-15 to 2026-12-03. Rigger,
  its predecessor harness and the shellwise guard, plus one WordPress client build.
- `research-task-granularity.md`: research plus an adversarial review of the idea "many small tasks
  versus few large ones".
- `client-granularity-answer.md`: the client build's own numbers. This document cites the file
  under this alias, because its real name carries the client's name, and calls the project "a
  WordPress client build".
- `notes-task-granularity.md`: the owner's idea and the rule-change candidates R1-R3.

Marks: `[M]` is measured and `[E]` is estimated, as the client build's file and the research mark
them. `measure-process.md` uses no marks: all of its numbers are measured from transcripts. They are
cited as `[M, measure-process §n]`. A number this document computes from measured ones is marked
`[M, derived: a / b]`, with the arithmetic shown.

Caveats carried from `measure-process.md` (Limitations):

- Counted Critical and Important findings (C+I) are not de-duplicated across rounds. A finding open
  in rounds 2 and 3 counts twice.
- Severities are the reviewers' own labels.
- No control report held a Critical finding.
- Thread linking is heuristic. Rounds 4 and 5 rest on n=9 and n=6.
- Only 26 tree ids survived in gate logs.

### Where the tokens go

| Figure | Value | Source |
|---|---|---|
| Cache read, share of all tokens | 17,251M of all tokens, 98.2% | [M, measure-process §4] |
| Output, share of all tokens | 62.6M, 0.4% | [M, measure-process §4] |
| Cache write | 247.8M, 1.4% (185.4M of it 1-hour) | [M, measure-process §4] |
| Worker/implementer subagents | 7,074.7M cache read in 30,454 messages: 41% of cache read, ~232k per message | [M, derived: 7,074.7 / 17,250.9; 7,074.7M / 30,454] |
| Coordinator-like top-level sessions (9 files) | 3,476.3M cache read in 10,703 messages: 20% of cache read, ~325k per message | [M, derived: 3,476.3 / 17,250.9; 3,476.3M / 10,703] |
| Other top-level sessions | 4,263.6M in 16,552 messages: 25%, ~258k per message | [M, derived] |
| Reviewer subagents | 11.3M output, 1,804M cache read: 18% of output, 10% of cache read; ~162k per message | [M, measure-process §4; derived: 1,803.8M / 11,154] |
| Later review rounds (re-review + second round) | 4.26M of 10.55M reviewer output (40%), 677 of 1,690 Mtok reviewer cache read (40%), 29.5 of 68.9 reviewer wall-hours (43%) | [M, measure-process Summary 5, §4] |
| Later review rounds, share of all tokens | 6.8% of output, 3.9% of cache read | [M, derived: 4.26 / 62.56; 677 / 17,251] |

Cache reads scale with context length times turns. No review or gate rule moves more than a few
percent of them. The per-message context of coordinators (~325k) and workers (~232k) is the largest
lever (W4).

Weighted by the prices in `plugins/rigger-core/tools/token-audit/prices.json`, all at claude-opus-5-5
rates, cache read is still the largest line. The rates are 0.20 per Mtok for cache read, 20 for
output, 8 for a 1-hour cache write and 5 for a 5-minute one. The window's own weighting is not
published, so this is only a ranking check:

| Line | Cost | Share |
|---|---|---|
| Cache read | ≈3,450 | ≈53% |
| Cache write | ≈1,795 | ≈28% |
| Output | ≈1,251 | ≈19% |

[derived from the §4 token totals]. A cache write costs 40 times a cache read per token (8 / 0.20).
That decides when replacing a long session pays (W4).

## Workstreams

### W1: Review rounds scoped by evidence

**Evidence.**

- After round 1, 68 scoped re-reviews and 12 second whole-change rounds reported 148 C+I. Of these,
  65 were tagged Pre-existing: 59 in re-reviews and 6 in second rounds [M, measure-process §1b].
- All 27 Critical findings after round 1 came from fail-closed guard code: the shell-guard hooks 16
  and shellwise 11 [M, measure-process Summary 2, §1c].
- Rigger general had 10 later-round runs: 3 Important, 0 Critical [M, §1c].
- The client build had 17 later-round runs: 13 clean, 8 Important, 0 Critical [M, §1c]. All 8 come
  from its 5 second rounds (table §1d: 1+2+0+1+4), so its re-reviews reported 0 C+I. Summary 2 says
  "13 runs"; the tables give 17 − 5 = 12 re-review runs. 13 is the clean-run count. The difference
  does not change the reading.
- Phase 3b: four re-review reports, 0 new C+I. The three second rounds reported 3 Important, 0
  Critical [M, §1f].
- Later rounds rarely reach zero: mean C+I per review is 3.0, 1.6, 1.6, 3.2, 2.0 and 2.0 for rounds
  1-6+. The long tails are shellwise threads [M, §1e].
- A re-review takes a mean 19 min and a second round 39 min [M, §1a].
- In the client build, both post-merge security fixes were paths around a guard. One escaped a task
  reviewed several times, the other a task merged 17 minutes after its PR opened [M,
  research-task-granularity §A]. The number of rounds ranked neither.

**Change.**

1. **Risk floor.** The class `tests.md` already names forms each project's risk floor: checks that
   enforce security, money or data integrity (capability, ownership, validation guarding storage,
   visibility, sanitiser, lock, amount). A project may add path or symbol patterns under a
   `## Risk floor` section of its CLAUDE.md. Nobody lowers the floor. A project without that section
   uses the `tests.md` class alone. Rigger's own section lists its fail-closed guards: the shellwise
   module, the side-session and turn guards, the sweep and its denylist control, and `gate.py`'s
   tree check.
2. **Second fresh reviewer.** It runs only for a change that touches a check on the floor. It no
   longer runs for every Risk-full change or for "shared infrastructure". Risk-full keeps its red
   runs and its per-task first review.
3. **Re-review scope.** A re-review covers the fix diff and the findings it answers. Files the first
   review never saw are reviewed whole. The rule's "or on a Risk-full change" whole-change clause
   goes.
4. **Pre-existing findings.** They never open a round. The re-review brief tells the reviewer to
   list them under their own heading. The orchestrator files them to the phase backlog (Minor) or to
   a separate session (Critical and Important), as the rules already say. A Pre-existing Critical in
   floor code gets that separate session at once. It does not block the part: the defect is already
   in the base.
5. **Stop rule.** A re-review that reports no C+I in fix-round code ends the part's review. A
   re-review with C+I in fix code gets one more fix round and one more scoped re-review. A second fix
   round on one task means re-planning (existing rule).
6. **Confirming a Critical.** Two fresh agents confirm a Critical finding only when the author
   disputes it, with a quoted `file:line`. An undisputed Critical goes straight to the fix round.

**What it saves.** At most the later-round share: 3.9% of cache read and 6.8% of output [derived],
plus up to 43% of reviewer wall-hours. Re-reviews stay, so the real saving is smaller. This is
mainly a wall-clock lever.

**Risk.** Second rounds outside guard code still found Important findings:

- the client build: 8 in 5 runs [M, §1d]
- Rigger: 2, run #125 [M, §1d]
- the phase 3b second rounds: 3 [M, §1f]

Those findings move to the plan-end final review, which finds a mean 3.40 C+I per run [M, §1a]. The
risk is that they reach the integration branch first. Both security escapes of the client build sat
on the floor, so they would keep a second reviewer.

**Non-negotiable.**

- A per-task first review for security, data, money and shared infrastructure.
- A non-author review before the default branch.
- Red runs on every floor check.
- A finding marked `disputed` only with a quoted line.
- A blocked review when the `reviewer` slot is empty.

### W2: Gate dedupe, tooled

**Evidence.**

- 284 gate runs, 38.8 gate-hours, median 8.5 min [M, measure-process §2].
- 13 reruns on an unchanged tree after a green run cost 117 min [M, §2], 5.0% of gate time
  [derived: 117 / (38.8 × 60)].
- 19 of 261 heads were gated twice [M, §2].
- `--verify` was called 160 times, 140 of them matching [M, §2].
- Cross-merge duplication cannot be measured, because tree ids were logged for only 26 runs. The
  upper-bound proxy is 48 of 59 green feature-branch runs followed within 24 h by another session's
  gate on a develop or main checkout [M, §2].
- `coordinate.md` step 3 prescribes a branch gate per part plus a merge-point gate
  [research-task-granularity, Conflicts row 7].

**Change: `gate.py`.** It refuses to rerun on content it has already passed:

- **When it refuses.** The run's `status.txt` holds a pass line whose tree id equals the current
  tree id, and a matching request line. `gate.py` then prints the earlier pass and exits 0.
  - It checks before it opens `status.txt` for writing. The earlier file stays as it was.
  - `--force` always runs.
- **What a match means.** A same tree id alone is not enough: the earlier run must have covered this
  request. Each run writes a `request <sha256>` line after `TREE` and the notes. The hash covers:
  - every leg's name, command and skip reason, which captures `--release`, the denylist path, the
    distro, a skipped Linux leg and `--no-claude`
  - every note line. The `mode:` line carries the changed-modules base, merge base and modules, and
    the changed-modules leg's command names only the list file. Without the notes, a pass on one
    `--base` would cover another.
  - the denylist file's content hash
- **When it runs anyway.** A status file without a request line, a different hash or a failed last
  run all mean the gate runs. Any doubt means run.
  - A `denylist: none` pass therefore never satisfies a `--denylist` run.
  - A changed-modules pass never satisfies a full run.
- **History.** Every run, a refused one included, appends one line to an append-only history file
  beside the per-checkout gate folders: `<temp>/harness-tests/gate-history.tsv`. Its columns are
  ISO time, checkout root, tree, request hash, outcome (`pass`, `fail` or `same-tree`), `forced` or
  `-`, and seconds. This is W6's "the gate always logs TREE". The status file already holds the tree id,
  but it is overwritten per run, which is why only 26 survived.
- **Scope.** The default `--out` is per checkout, so the refusal catches same-checkout reruns, the
  measured 117 min. A `--snapshot` run writes into the main checkout's gate folder and is deduped
  there. Cross-checkout reuse stays with `--verify`.

**Change: `coordinate.md` and `orchestrating-subagents`.** A merge point reuses a gate that ran on
the same content:

- **Same tree.** If the merged tree equals the tree the side session's gate passed on, that pass is
  the merge-point gate.
  - Rigger: `gate.py --verify <its status.txt>` in the merged checkout.
  - Elsewhere: `git rev-parse HEAD^{tree}` compared with the tree id the side session reported.
- **Different tree.** When the tree differs (the base moved, or a batch), the coordinator runs one
  full gate on the merged tree.
- **Batches.** Parts that are ready together merge as a batch onto a candidate branch. One snapshot
  gate runs on the batch, and the integration branch fast-forwards only when it is green.
- **A red batch.** The failing tests' files name the part that goes back (`move <part> started`).
  The rest merge as a new batch with its own gate. Nothing is reverted on the integration branch.
- **Evidence.** Side sessions report the tree id their gate passed on with their five closing
  lines.

**What it saves.** The 117 min of same-tree reruns, and part of the cross-merge duplication, whose
upper bound is unknown. Gate runs are local processes, so this is mainly wall-clock. The token saving
is the coordinator turns spent waiting.

**Risk.**

- An environment change outside the tree, such as the Python version, WSL contents or a tool on
  PATH, is not in the request hash. `--force` covers it, and the refusal line names `--force`.
- A batch hides which part broke the gate. The candidate branch keeps the integration branch green.

**Non-negotiable.**

- The full gate at every merge point. A verified identical tree counts as that gate.
- No gate skipped for a lighter path.
- The sweep runs on every gate.

### W3: Estimates and task size

**Evidence.**

- Line estimates were 3-6x low on every task of the client build [M, client-granularity-answer §1]:
  - t3: 2850 vs 930 code, 2124 vs 540 tests
  - t5: 2274 vs 730 code, 1243 vs 240 tests
  - t8: 2160 vs 730 code, 1500 vs 230 tests
  - t6: about 3.8x code and 5.7x tests
- The plan went on with the same estimates [research-task-granularity, Conflicts row 10].
- The 66 h estimate was never clocked; actual was about 30-40 agent hours [E].
- The superpowers writing-plans skill holds both "bite-sized tasks" and "split only where a reviewer
  could meaningfully reject one task while approving its neighbor"
  [research-task-granularity, Review].

**Change in `plans.md`.**

1. **Rescale after the pilot.** The pilot is the first task merged. The coordinator computes the
   actual-to-estimate ratio, code and tests apart. The counts come from
   `git diff --numstat <base> <head>` with fixtures, `.po`/`.pot`, lock files and build output
   excluded. It multiplies the remaining tasks' estimates by the ratios and records ratio and
   rescaled totals in the state file. From then on the "twice its estimate" rule compares against
   the rescaled estimates. A rescaled task over the plan's per-task size is cut before it starts.
2. **Cutting tasks.** Plans cut tasks where a reviewer could reject one apart from its neighbour,
   never by steps.

**Risk.** A pilot unlike the rest skews the ratio. The state file shows the ratio and the next
merged task updates it.

**Non-negotiable.** The stop-and-report on twice the estimate outside an approved plan.

### W4: Context cost, the largest token lever

**Evidence.**

- Cache reads are 98.2% of tokens [M, §4].
- Per-message context is ~325k for coordinators, ~258k for other top-level sessions, ~232k for
  workers and ~162k for reviewers [derived above].
- Side sessions with 20 or more turns run a median 120 assistant turns. In those that got a later
  fix or review message, 47% of the turns came after it [M, §3].
- The compaction guard lets automatic compaction run at a floor of 200k, a hard cap of 450k and a
  coordinator cap of 950k (`compact_guard.py` defaults).
- The context guard reminds at 200k.

**Change.** Measure first, in the plan's Task 1. For each session and subagent transcript the
measurement records:

- turns
- per-turn context: input + cache read + cache write of the message
- mean, p90 and max context
- the cache read and cache write sums
- the role: coordinator, lane, review, standby, worker or reviewer
- for long-lived sessions, the context at each part boundary (a peer message arriving)
- for subagents, the brief size and its share of the mean context

The thresholds below are fixed now, before the numbers are read. Only a candidate whose threshold is
met ships (plan Task 6). The report says which shipped and which did not.

| Candidate | Ships when | Rule shape if shipped |
|---|---|---|
| C1. Replace a long-lived standby or review session by a fresh one | (a) Turns at a context of 200k or more hold at least 15% of all cache read. (b) In review or standby sessions with 2 or more parts, the median context at the start of part k≥2 is at least 100k above part 1's start. (c) The break-even holds for the median case. With the old session's cache warm: remaining turns × Δcontext × 0.20 > new context × 8, that is remaining turns > 40 × new context / Δcontext. With its cache expired (idle past the cache lifetime), its next turn rewrites its whole context anyway, so a fresh session is cheaper whenever its context is smaller. The measurement counts both cases. | After N parts, or when a part would start above T tokens, the coordinator closes the session and gives the next part to a fresh standby. N and T come from the measured median, below the 450k hard cap. |
| C2. Coordinators keep their own turns few | Coordinator sessions hold at least 15% of cache read (already 20% [derived]). Turns that only read or check (file reads over 200 lines, git evidence checks, report reads) are at least 30% of coordinator turns. | Step 4's evidence check (head sha, clean status, gate pass line, tree id) runs in a `sonnet` subagent that returns those four facts. The coordinator reads only report heads, which exists already. |
| C3. Briefs point to files instead of pasting | Median brief ≥ 8k tokens, brief share of the subagent's mean context ≥ 10%, and pasted reports or findings ≥ 50% of the brief | A brief names report and findings files by path. Pitfalls and lessons stay pasted, because an agent that skips reading them repeats them. |

Every rule line printed at session start is read again on every turn. Each candidate's rule text
replaces text, and the plan reports the net line change of the rules.

**Risk.**

- A fresh session pays its context again as cache write, at 40 times the read price per token.
  Replacing too early costs more than it saves; the break-even in C1 guards this.
- A threshold set between the compaction limits interacts with them. Before any threshold change,
  list every other limit compared against it: the 200k floor, the 450k hard cap, the 950k
  coordinator cap and the 200k reminder.
- C2 moves reading into a subagent that has its own context. It pays only when the subagent's
  context stays far below the coordinator's.

**Non-negotiable.**

- The compaction guard's safe-point rule.
- The coordinator checks evidence, not reports.

### W5: The checker before the code

**Evidence.**

- The client build's second plan merged 77 PRs, 52 of them titled "fix". 35 of its last 41 were
  parity fixes [M, client-granularity-answer §3, §5].
- The user found visible gaps by eye ("lanes checked by eye"). They needed a computed-style diff tool
  and about 40 parity PRs [M, client-granularity-answer §5].
- Tests generated after faulty code detect fewer faults [research-task-granularity §C.4].

**Change in `plans.md`.**

1. Task 1 of a plan builds the cheap machine checks later tasks rely on. That means a visual diff
   against a reference where one exists (a design board, a static site), and a completeness test for
   field lists.
2. A plan writes the expected values of low-risk tests next to the task, so a test written after
   the code still comes from the requirement.

**Risk.** Task 1 grows. The check pays once two or more later tasks rely on it; a plan with none
skips it with a one-line reason.

**Non-negotiable.** `tests.md`: expected values from the requirement, and a positive control for
every check that can report nothing.

### W6: Measurability

**Evidence.** The research lists Measurements 1-4: tokens per stage, wall-clock per stage, whether
the branch gate earns its run, and what each review pass finds. Each needs data the transcripts do
not carry today:

- no stage label in briefs
- tree ids in only 26 runs [M, §2]
- per-finding attribution only through the state file's `## Findings`

**Change.**

1. **Job line.** Every brief's first line is `Job: <plan>.<task>.<stage>`.
   - `<plan>` is the plan file name without `.md`.
   - `<task>` is `t<N>`.
   - `<stage>` is one of `build`, `review`, `fix`, `rereview` or `second`.
   - `token_audit.py`'s `Job: (\S+)` already reads it. The implementer brief template and
     `orchestrating-subagents` make it mandatory, where today it is optional.
2. **Gate history.** The gate writes its history file (W2).
3. **Coordinator moves.** These already keep timestamps: `coord_state.py` appends
   `{from, to, at, evidence}` to each part's `history`, and `state.py clean` keeps `parts.json` 14
   days plus 60 archived. No code change. The merge-point evidence now carries the tree id (W2).

`token_audit.py job` reads subagent transcripts only. Side-session briefs carry the same line,
and the transcript measurement scripts read it there.

**Risk.** None to correctness. A wrong Job label only misfiles a measurement.

**Non-negotiable.** A measurement fails on 0 files read and has a known-answer control. A threshold
is fixed before its numbers are read.

## Dropped (from the research)

- The project-level time curve "code first, tests later".
- Size and layer as plan fields.
- Deny-only stubs, and the stub lane as a default.
- Any light path that skips the gate or the sweep.

## Estimate

| Part | Agent hours | Code lines | Test lines | Rule and doc lines |
|---|---|---|---|---|
| Measurement (W4) | 2 | ~250 of scripts outside the repo | 0 | 0 |
| `gate.py` (W2, W6) | 3 | ~90 | ~220 | ~15 |
| Review rules (W1) | 2 | 0 | ~40 | ~25 |
| Merge-point rules and Job line (W2, W6) | 1.5 | 0 | ~30 | ~20 |
| `plans.md` (W3, W5) | 1 | 0 | ~15 | ~10 |
| Context rules (W4, conditional) | 1.5 | 0 | ~30 | ~15 |
| Re-measurement | 2 | 0 | 0 | 0 |
| Total | ~13 | ~90 | ~335 | ~85 |

The client build's estimates ran 3-6x low. The first merged task is this plan's pilot, and W3's
rescale applies to the plan itself.

Simpler version: the `gate.py` refusal, W1 and W6 only. It drops W3, W5 and the context rules. It
keeps the tooled saving and the review saving, and loses the largest token lever (W4) and the
estimate fix.

## Open questions

1. The re-measurement needs a comparable window: a plan of 10 or more parts run under the new rules.
   Until one runs, the comparison waits.
2. Batch merges where parts land by pull request with a squash merge: is the candidate branch one
   PR that holds the batch, or do the parts' PRs merge in order after the candidate's gate passes
   on their combined tree? Task 4 must pick one. The second keeps one PR per part, but only the
   last merge's tree equals the gated one.
3. The risk floor's upkeep: who adds a pattern when a new guard lands? The plan makes the reviewer
   check the diff against the floor, but nothing fails on a stale list.
