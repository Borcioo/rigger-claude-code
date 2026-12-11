# Unhobble Rigger: first five cuts (design)

Status: design, not implemented. Plan: `docs/superpowers/plans/2026-12-11-unhobble.md`.

## Intent

Two audits, one of the prompt text and one of the harness (hooks, agents, orchestration), checked
Rigger against the post "Unhobbling agent harnesses". The post's point: structure that was added to
make up for an older model's gaps now only costs tokens, and its cautions pile up between agents.
Its guidance reached this design through the audits' quotes of the per-model migration notes. The
post itself was not among the inputs. This design takes the first five items of the merged priority
list, plus one free duplicate. It cuts text that a current model or the harness already covers, and
it keeps every guard on security, data loss, approvals and irreversible actions.

The audit findings are inputs, not facts. Each one was checked against the files at `cf7aa60`. The
corrections are listed under "Audit findings corrected".

## Goals

1. **Briefs.** A brief stops carrying the project's CLAUDE.md pitfalls to agents that already load
   that CLAUDE.md. It carries only the session lessons that bear on its task.
2. **Main-session rules.** Text addressed only to the main session stops reaching subagents. The
   effect is measured with the assembler's own render, not estimated.
3. **No standing delegation push.** "Main-session context is the scarce budget" and the mapper's
   "use it instead of searching the repo yourself" are replaced by guidance on when delegation pays.
4. **Curation in its skill.** The curation procedure leaves the always-loaded `lessons.md` for
   `rigger-lessons:curate-lessons`. A one-line pointer stays, plus the capture-time rules a session
   needs before that skill loads.
5. **Context reminder.** The reminder fires once per threshold crossing instead of on every prompt
   from 200k to the 560k cap. It still fires on every prompt while compaction is waiting on the
   session.
6. **Free one.** The script bullet that prints twice on Windows prints once.

## Non-goals

- The rest of the priority list, items 7 to 10: the reviewer contract, the "thinking pass", the
  talk style and the stale Herd and "checkpoint" text.
- The decisions the summary leaves to the user: forced brainstorming, the second reviewer, the fix
  round cap, standby sessions, and on-demand loading of the CLAUDE.md pitfalls and the
  `windows-dev-env` skill.
- New thresholds. The 200k reminder threshold, the floors and the caps keep their values.
- The fixed Windows lines in the template's Pitfalls block. They repeat rules the `worker` agent
  already gets, but they are outside the approved items. They are reported, not changed.
- A behaviour measurement on a real model. Every run here is against the stub.

## Anti-goals (a change that does any of these is rejected)

None of the summary's must-stay guards may be lost, for any audience that has them today:

- shellwise, fail-closed;
- the weak-test, secrets and env-check guards;
- the plan stop list;
- the approvals for a merge, a release and a force-push;
- the compaction safe point (`compact_guard.py pre`) and the state file;
- the security classes in `defects.md`;
- the risk floor;
- the production-copy keys rule.

These come with it:

- A subagent keeps every approval guard it gets today. That covers `git.md` (never commit on or
  force-push the default branch; nothing reaches it without an OK) and `scope.md` (a merge or a
  deploy needs its own OK; a hook, settings, rules or CI change waits for an OK). A worker has a
  shell and can do each of these.
- No change may make the compaction guard allow a cut that it blocks today, or reach the hard cap
  more often while the session is still at `safe_to_compact: false` with compaction waiting.
- A section id and a `HARNESS_RULES_DROP` key keep their meaning: no rename, and no new section a
  user's drop list or a company override would miss.

## Baseline (measured at `cf7aa60`)

All figures come from `assemble.py --render` with every repo module and an enabled `superpowers`
stub, so the four process slots are filled as on a real install. The run used an isolated
`CLAUDE_CONFIG_DIR` and an empty project. The render prints each audience exactly as the hooks
assemble it. Figures without the stub are in brackets.

| Audience | Bytes | ≈ tokens (bytes / 3.5) |
|---|---|---|
| main session, startup | 28,654 (28,287) | 8.2k |
| `worker`, `reviewer`, `general-purpose` subagent (same text) | 15,779 (15,525) | 4.5k |
| `implementer`, `mapper`, Explore, Plan | 0 | 0 |

Subagent text per section, in bytes. These are the assembler's blocks, read through the
`Assembled` helper of `test_plugin_rules.py`, without the stub:

| Section | Bytes |
|---|---|
| Recurring defect classes | 3,599 |
| Tests | 2,343 |
| Scope of changes | 2,033 |
| Skill triggers | 1,811 (2,065 with the four process rows) |
| Verify … and show me | 1,728 |
| Plans | 990 |
| Git | 984 |
| Code is written in English | 674 |
| Windows shell | 503 |
| WordPress site copies | 192 |
| `00-scope.md` preamble | 163 |
| Lessons (subagents) | 104 |

The blocks sum to 15,124 B. The `Plugin root:` lines make up the other 401 B of the 15,525 B
render.

`test_plugin_rules.py` `RULES_CEILING_BYTES` is 27,200. The rendered sum it checks is 27,185, so
there are 15 bytes of headroom. A change that adds even one heading to the main session's sections
fails that test unless another change frees bytes first.

Other sizes:

- `CLAUDE.md` is 13,938 B. Its `## Pitfalls` section is 12,329 B.
- `lessons.md` is 4,264 B; its curation part, lines 24 to 51, is 2,510 B.
- The orchestrating "scarce budget" bullet is 459 B.

## Design per item

### 1. Briefs stop pasting the pitfalls and every lesson

**Found.** These places carry the instruction:

- `orchestrating-subagents/SKILL.md:113-118`: "Every brief carries the project's pitfalls list …,
  every lesson captured this session".
- `templates/implementer-brief.md:59-61`: "`<project CLAUDE.md, Pitfalls section>` — read it
  first" and "<paste every lesson captured so far>".
- `lessons.md:17`: "put it into every brief dispatched after it".
- `SKILL.md:143-144`: "put it in the next briefs".
- `/rigger-core:coordinate` step 3: "a rule found mid-wave is repeated in the next brief".

**Who loads CLAUDE.md.**

- `worker`, `reviewer` and `general-purpose` set no `omitClaudeMd`, so they load the session's
  project CLAUDE.md.
- `implementer` and `mapper` set `omitClaudeMd: true`. The assembler also skips them, so they get
  neither CLAUDE.md nor rules (render: 0 B).
- A side session is a full session and loads the CLAUDE.md of its own working folder.
- Assumption, to be checked by the plan's Task 1 spike: a subagent loads the CLAUDE.md of the
  session's working folder, not of a repo its brief points at outside that folder.

**Cost.** The skill says "carries", which reads as a paste of up to 12,329 B (3.5k tokens) per
brief. The template's placeholder reads as a pointer, and the one brief observed (the brief for this
plan) used a pointer. The pitfalls therefore cost between 0 and 3.5k tokens per brief, depending on how
the orchestrator reads the text. The lessons part is always a paste: every lesson of the session
goes into every brief, whatever its task.

Approaches:

- **A. Pointer only.** Every brief says "read the Pitfalls of the project CLAUDE.md". This costs
  nothing to write. It is a no-op for agents that already have CLAUDE.md in context, and it is
  wrong for `implementer`, which has no Read path to it under its brief contract.
- **B. Paste only where it is not loaded (chosen).** The condition is that the brief's reader does
  not load that project's CLAUDE.md itself. Today that means:
  - an agent with `omitClaudeMd`, which the default `implementer` slot uses, as would any slot
    reconfigured to such an agent;
  - a `command` slot (an external tool run with the slot's command);
  - an agent or session that starts outside the project: another folder, or a worktree where the
    project's CLAUDE.md is not tracked (`CLAUDE.local.md`, a git-ignored file).

  The skill and template state the condition and give these as examples, not as a closed list.

  Lessons go into a later brief only when they bear on its task. A lesson about a tool or step the
  brief does not use stays out. This removes the duplicate and the piled caution where the agent
  already has the text, and keeps the one real gap.
- **C. B plus the template's fixed Windows lines.** Those lines also repeat rules and skills that
  `worker` gets. That reaches past the approved item, so it is reported, not done.

The coordinate step 3 sentence and `SKILL.md:144` narrow the same way: "a rule found mid-wave is
repeated in the next briefs it bears on". `lessons.md:17` takes the harness audit's wording: "put it
into each later brief whose task it bears on (a lesson about a tool or step the brief does not use
stays out)". The concrete example keeps the test of "bears on" from being read as "always".

### 2. Main-session rules stop reaching subagents

**Mechanism.** Each rules file is listed in its plugin's `rigger-module.json` with
`audience: main | subagent | both`. The SubagentStart hook runs `assemble/part.sh 1-4 --subagent`.
`assemble.py` drops `main` files for subagents (`assemble.py:530`) and skips built-in agents,
`omitClaudeMd` agents and manifest `none` entries (`skip_set`). Trigger rows (`TriggerRow`) have
no audience: every row goes to every audience whose `requires` it meets. A `*-main.md` name is only
a convention; the manifest audience decides.

**What is main-only, line by line.** This is where the audits overreach:

| Text | Audience today | Main-only? |
|---|---|---|
| `verify.md:3-5` "Compare each visible change with its reference" and the hands-on check | both | no: verification steps a worker or reviewer with a browser carries out |
| `verify.md:6-7` ", then send me a screenshot and one short question … in the final summary." (115 B) | both | yes: a subagent reports to its caller, never to the user |
| `scope.md:12-17` "One OK covers the whole request …" (478 B) | both | no. It also says "a merge into the default branch or a deploy needs its own" OK, a guard a worker needs. Its "do later points instead of asking again" is anti-caution that suits subagents too. |
| `scope.md:25-27` hook, settings, rules or CI change waits for an OK (241 B) | both | no: an approval guard (anti-goal) |
| `git.md:3-5` never commit on or force-push the default branch | both | no: a data-loss and approval guard (anti-goal) |
| Trigger row "dispatching subagents …" → `orchestrating-subagents` (137 B) | all | yes: `worker` and `reviewer` have no Agent tool and their prompt forbids dispatching skills |
| Trigger row "new behaviour, a spec or a plan" → brainstorming, writing-plans (123 B) | all | yes, by the same agent prompts |

The main-only text that can move without losing a guard or a verification step is therefore 115 B
of rules per spawn, plus 260 B of trigger rows that would need an assembler change. That is about
30 to 110 tokens of 4.5k. The harness audit's "up to 1.5k tokens per spawn" counted guards as
main-only.

Approaches:

- **A. Move the screenshot clause of `verify.md:6-7` into `verify-main.md` (chosen; the
  coordinator's narrowing).** `verify.md` keeps the reference comparison and the hands-on check for
  every audience. `verify-main.md` (audience `main` already) gains one bullet: "After that check,
  send me a screenshot and one short question ("is this what you want?"), inside a plan in the
  final summary." No heading is added, so the section ids stay. The subagent text loses 115 B per
  spawn. The main session gains 15 B net, which fits under the ceiling once item 4 has lowered it.
  The verify heading keeps "and show me": renaming it would change the section id and every drop
  key that names it.
- **B. New `scope-main.md` and `git-main.md` holding the user-addressed sentences.** This adds two
  sections, about 70 B of headings in the main session, which overflows the 15-byte ceiling
  headroom. Their ids would be new, so a user's drop list or a company layer that replaces `## Git`
  would miss them, and they would print next to the override.
  The guard sentences would need a subagent form anyway. Rejected: little saving, an anti-goal
  risk.
- **C. An `audience` field on trigger rows.** A change to `assemble/manifest.py` and `render.py`,
  both on the risk floor, to save 260 B per spawn. Dropped by the coordinator as not worth a
  risk-floor change. Plan Task 8 keeps it only as a record.

`00-scope.md` (the preamble that tells subagents that "me" rules are for the main session) stays.
`scope.md` and `git.md` still say "my OK".

### 3. No standing delegation push

**Found.**

- `orchestrating-subagents/SKILL.md:96-100` makes "Main-session context is the scarce budget" a
  standing rule. It tells the orchestrator to send any file over about 200 lines, any dump and any
  unfamiliar repo to an Explore or mapper agent, and to repeat that in session briefs.
- `mapper.md:3` says "use it instead of searching the repo yourself".
- No rules file pushes delegation. The `plans-main.md` "subagent-driven unless mechanical" line is
  conditional (more than 5 tasks, or the risk floor) and stays.

The two diffs offer different wording:

- **A. Prompt-audit wording.** It renames the mapper phrase to "the `mapper` slot's agent for
  locations". That breaks the pin `plugins/rigger-core/tests/test_core_wiring.py:368` ("the `mapper`
  slot's agent (locations only)").
- **B. Harness-audit wording (chosen, trimmed).** "Delegate a read only when it pays", with the cost
  first: a cold start, a re-read and a lossy summary. It keeps "the `mapper` slot's agent
  (locations only)", so the pin holds. The mapper description becomes: "Worth a dispatch for a
  search across many files or an unfamiliar repo whose text you will not reuse; for one or two
  files, search yourself."
- **C. Delete the bullet outright.** This loses the half of it that is still true: a dump you need
  one fact from, and parallel surveys. Rejected.

The bullet's last clause stays in all three: a session brief names each skill with the step it
covers and never says to read skills up front. Only "repeats this" goes.

### 4. Curation procedure moves into `curate-lessons`

Checked line by line against `curate-lessons/SKILL.md`:

| `lessons.md` text (lines 24-51) | Where it lives after the move |
|---|---|
| propose `/rigger-lessons:curate-lessons` only in a user-driven session, run after the user's OK at the end of the task | stays (one-line pointer). The proposal happens before the skill loads; this is the guard against side sessions curating. |
| strongest-model subagent, the three questions, routing by scope, second project rule, clear entries | already in the skill (Steps 1-3) |
| merge duplicates, sharpen, delete, "a rule enters a rules file only for a second occurrence or one severe incident", cut before you add | already in the skill (Step 2, last bullet) |
| batch of 5, every 2 hours, what a batch writes | `plugins/rigger-lessons/README.md` (already there) and Step 0 of the skill |
| `claude -p` uses the user's plan or API credit | stays, one clause (a money fact). Pinned by `test_lessons_rules.py:95-98`. |
| one slice, at most 15 entries, order | the skill (`inbox_lint.py --slice` enforces `SLICE_SIZE = 15`). "reviews one slice of the inbox" stays in the pointer (pin `test_lessons_rules.py:113`). |
| global rule path, "one short bullet under a heading", issue drafting for the Rigger repo | the skill's routing row has all three. The `lessons.md` copy goes; the pin at `test_lessons_rules.py:76-86` keeps checking the routing row only. |
| second occurrence means a process guard; measure its cost; prefer zero-cost; scope hooks to their commands | the guard-and-record sentence stays (capture step 1 sends "a hit is a second occurrence (below)" here, and it is pinned at `:105-106`). The measuring detail moves to the skill, which gains "review-checklist item" and "scope a hook to the commands it checks". |

Approaches:

- **A. Pointer plus the capture-time rules (chosen).** This keeps what a session needs while
  capturing a lesson, before any skill loads: when and where curation may be proposed, the
  second-occurrence duty and the batch cost. Everything used only during curation moves. The text
  (plan Task 4) was measured on a scratch copy: the file goes from 4,264 B to 2,785 B, which is
  −1,479 B per main session.
- **B. The prompt audit's four bullets.** About 2,770 B, the same size. They keep the global rule
  path in `lessons.md` as well as in the skill, so the fact sits in two places, and they drop the
  pointer to the guard-cost measurement. A is chosen for the single place, not for bytes.

This keeps three bullets, not the single line the request named. The two extra bullets are needed
before the skill loads: the batch cost is a money fact, and the second-occurrence duty applies at
capture time.
- **C. One literal line.** This loses the second-occurrence duty at capture time. Rejected.

### 5. Context reminder once per crossing

**Today.** `context_guard.py` runs on every UserPromptSubmit. When the last main-chain request was
200k tokens or more, it prints the 330-character reminder on every prompt until compaction.

**Why the reminder matters.** `INSTALL.md` says it: the block reason of `compact_guard.py pre`
never reaches the model. The reminder and the `state-file.md` rule are the only things that make a
session write `safe_to_compact: true`. Every limit involved:

| Limit | Value | Where |
|---|---|---|
| reminder threshold | 200,000 | `context_guard.py` `DEFAULT_THRESHOLD` |
| compaction floor | 200,000 | `compact_guard.py` `DEFAULT_FLOOR` |
| hard cap | 450,000 script default, 560,000 passed by `hooks.json` | PreCompact `--hard-cap` |
| coordinator cap | 950,000 script default, 650,000 passed by `hooks.json` | `--coordinator-cap` |
| stale state file | 30 min (`STALE_SECONDS`) | coordinator rows 5a and 5b |
| idle compaction | 45 min after an `end_turn` | row 7 |
| fire point | window − 33k (about 500k at `autoCompactWindow` 533,000) | Claude Code |

Below the fire point, compaction is not wanted yet, so a repeated reminder is pure cost. Between
the fire point and the cap, a forgotten `false` makes the guard block every attempt. In that window
the repeated reminder is what moves the cut to a safe point instead of the hard cap.

Approaches:

- **A. Bands only.** Remind at 200k, 300k, 400k, 500k and so on, once each, with a per-session
  record. That is at most four reminders up to 560k. But a session that ignores the 500k reminder
  gets no other nudge before 560k, so more cuts would land on the hard cap at an unsafe point. That
  breaks the anti-goal.
- **B. The harness audit's hunk: silent while the state file is `true` and under 30 minutes old.**
  The safe point is unchanged: it nags whenever the file is `false` or stale. But the saving is
  unbounded, because a session that keeps `false` while it works still pays on every prompt. It is
  also not what was approved ("once per threshold crossing").
- **C. Bands low, every prompt high, and every prompt while compaction waits (chosen).** The
  reminder prints:
  1. once per band crossing from the threshold up to `--every-from` (the threshold, then each
     `--step` above it: 200k and 300k with the defaults `--step 100000` and
     `--every-from 400000`);
  2. on every prompt at or above `--every-from`, as today;
  3. on every prompt after `compact_guard.py pre` has blocked an automatic compaction in this
     session, until compaction runs. This covers a session whose fire point is below
     `--every-from` (a lower `autoCompactWindow`).

  The defaults sit in the code, so `hooks.json` does not change. 400k is 100k below the fire point
  at `autoCompactWindow` 533,000 and 160k below the 560k hard cap. The prompt just below the fire
  point (about 480k) therefore still carries the reminder, as today. The saving comes from the
  200k-400k span, where today every prompt carries it and after the change at most two do.

  Residual risk, the same as today: a long turn with no user prompt gets no reminder at all,
  because UserPromptSubmit fires only on prompts. A session whose `autoCompactWindow` puts the fire
  point below 400k gets band reminders only, until the guard's first block turns on case 3. Its
  first blocked attempt can therefore go out without a reminder in front of it.

  Coordinators: a coordinator file fails closed up to 650k, so it is in the every-prompt zone from
  400k anyway. Rows 5a and 5b block on `false`, a
  stale `true` and a bad state, so the "blocked" flag is set there too, and the coordinator is
  reminded on every prompt until compaction runs (`post`) or a prompt falls below the threshold.
  Writing `true` does not clear the flag; only those two do. That covers the stale-coordinator
  case.

**Mechanics (C).**

- One per-session file, `<state dir>/<session id>.context-guard.json`, holds
  `{"band": <int>, "blocked": <bool>}`. It is written atomically (temp file plus `os.replace`, as
  `compact_guard._write_atomic`).
- `context_guard.py`:
  - below the threshold, it resets the file to band 0 and unblocked, writing only on a change;
  - from the threshold up to `--every-from`, it prints when `band(tokens) > stored band`, or when
    `blocked` is set, and stores the new band;
  - at or above `--every-from`, it prints on every prompt;
  - a file it cannot read, or a corrupt one, counts as band 0 and unblocked, so the reminder prints;
  - a file it cannot write prints the reminder on every prompt, as today;
  - with no valid session id there is no record, so it prints on every prompt, as today.

  Every failure leads to more reminders, never fewer.
- `compact_guard.py pre`, on a block, first prints the block line as today, then sets
  `blocked: true` inside `try/except Exception`. No failure of the flag write can turn a block into
  an allow, even though `main`'s catch-all exits 0.
- `compact_guard.py post` resets the record to band 0, not blocked, but only when a record exists.
  It does this in a `finally` around the state reset, so it still happens when the state file is
  read-only or malformed. A prompt below the threshold also clears it. A compaction boundary makes
  `last_context` return 0, so the next crossing reminds again.
- `record_path` refuses any session id that `SESSION_ID` rejects, so an id such as `../../x` can
  never name a file outside the state folder.
- `state.py` `SUFFIXES` gains `context-guard.json`. `archive_idle` moves every file of an idle
  session whatever its suffix, but `restore_files` brings back only names whose suffix is listed.
  Without the entry, an archived record would never come back.
- `hooks.json` is unchanged: the same handlers and commands. `tests/test_repo.py`
  `DuplicateHookTests` is not touched.
- `context-guard/` and `state/` are both on the project risk floor. Every branch gets a red run.

### 6. The duplicated script bullet

`windows.md:6-7` and `defects.md:41-43` say the same thing: a script over about 10 lines goes
through the Write tool into a scratch folder. `windows.md` requires `os:windows`, so the bullet
prints twice only on Windows (200 B per session start and per spawn there). The harness audit said
"every session"; that is wrong off Windows.

Approaches:

- **A. Delete the `windows.md` copy.** rigger-platform depends only on rigger-core, so a
  rigger-platform install without rigger-rules loses the rule.
- **B. Move the `windows.md` copy into the `windows-dev-env` skill (chosen).** That skill's trigger
  is "a shell script, loop or pipeline …", exactly when the rule applies, and a platform-only
  install keeps it. Rules text shrinks by 200 B on Windows, which frees ceiling headroom for the
  other tasks.
- **C. Delete the `defects.md` copy.** Off Windows the rule would be lost. Rejected.

## Rule-change evidence (CLAUDE.md "Rule changes")

A pull request that changes `plugins/*/rules/` must name the repeated incidents, or the one severe
incident, it answers. These changes remove or move rule text; they add none. No incident in this
repo's history motivates them. Each PR body says so plainly, and cites:

- **`lessons.md` (items 1 and 4):** the prompt audit F1 and F7 and the harness audit F1. The quoted
  guidance is the migration notes' "keep caution from piling up", which covers cautions passed
  between agents. The measured sizes: 4,264 B before and 2,785 B after.
- **`verify.md` and `verify-main.md` (item 2):** the measured render, 115 B per spawn off the
  subagent text, and the line table above. No guard and no verification step moves.
- **`windows.md` (item 6):** the duplicate, quoted from both files, at 200 B per Windows session and
  spawn. No incident; a pure duplicate.

The coordinator accepted this for removal-only changes.

## Measurement

Both measurements run against the plan's base and against the finished branch. Neither uses a real
model.

1. **Render (deterministic).** A scratch script runs `assemble.py --render` for the main session and
   for the `worker`, `reviewer`, `general-purpose` and `implementer` subagents. It uses an isolated
   `CLAUDE_CONFIG_DIR`, every repo module in `RIGGER_MODULE_DIRS` and an enabled `superpowers` stub,
   and it prints bytes per section. Expected after: subagent −115 B, and Windows main and
   subagent −200 B. Main drops 1,479 B from `lessons.md` and gains 15 B from `verify-main.md`. The script
   lives in the agent work folder, not in the repo.
2. **Stub session and eval.** This runs `claude plugin eval --no-publish --trust-plugin` on a
   scratch eval suite (staged with `scripts/eval_stage.py`), with `ANTHROPIC_BASE_URL` pointing at a
   scripted stub derived from `plugins/rigger-rules/tests/stub_api.py`. It uses a fresh temporary
   `CLAUDE_CONFIG_DIR` per run, with `CLAUDE_CODE_PLUGIN_CACHE_DIR` and `HARNESS_LESSONS_INBOX` in
   scratch and `RIGGER_LESSONS_BATCH` unset. The stub's recorded request bodies are the evidence:
   - **(a) the main session's first request:** the bytes of rules text in it;
   - **(b) a dispatched `rigger-core:worker` and `rigger-core:implementer`:** the stub answers with
     an Agent tool_use. Recorded per subagent: the SubagentStart text bytes, and whether a sentinel
     line from the project's CLAUDE.md is present (expected for `worker`, absent for
     `implementer`). This checks item 1's premise.
   - **(c) the context reminder:** a stream-json session of six prompts in which the stub reports
     usage at 250k, 260k, 320k, 330k, 410k and 420k on replies 1 to 6. Prompt k reads the usage
     of reply k−1. Today the reminder appears in prompts 2 to 6. After, it appears in prompt 2
     (250k, band 1), prompt 4 (320k, band 2) and prompt 6 (410k, the every-prompt zone). Prompt 3
     (260k) and prompt 5 (330k) stay silent, and no prompt reads the 420k. Item (c) uses `claude -p
     --input-format stream-json` rather than `plugin eval`, because an eval case is one prompt.

   The stub replies with fixed text, so the run proves what reached the model, not how the model
   behaves. Items 1 and 3 change brief and skill text that no hook prints, so neither measurement
   can see them. For those two, the evidence is static bytes and the reasoning above.

## Audit findings corrected

- **Harness F3, "4.8k tokens per spawn, up to 1.5k movable".** The render measures 15,779 B (about
  4.5k tokens). The movable main-only text is 115 B of rules (plus 260 B of trigger rows):
  `scope.md` and `git.md` hold approval guards, and the verify steps apply to workers too.
- **Harness F1, "about 3.5k per brief".** That assumes a paste. The template reads as a pointer, so
  the real cost is 0 to 3.5k tokens, depending on the orchestrator.
- **Harness F5 hunk.** It implements "silent while fresh and true", not the approved "once per
  crossing". The audit also treats the reminder as redundant once the file is fresh, but
  `INSTALL.md` makes it the only nudge toward the safe point while the guard blocks.
- **Harness F10, "injected twice in every session".** Only on Windows: `windows.md` requires
  `os:windows`.
- **Prompt F5 wording.** It breaks the pin at `test_core_wiring.py:368`. The audit says no test pins
  that text.
- **Both audits, the token totals.** These were estimated at chars / 3.5 from file sizes, and the
  superpowers rows were missing from the static sum. The render figures above replace them.

## Estimate

About 11.5 agent hours for the six items and both measurements. That is roughly 70 lines of code,
300 lines of tests and 60 lines of rules, skill and template text, plus golden-test wording pairs.
The plan has the per-task split.

**Simpler version.** Items 1, 3, 4 and 6 (text only), item 2A, and item 5 as approach B, the audit
hunk with its tests. It takes about 7 agent hours. It drops the bounded saving of item 5: a session
that keeps `false` still pays on every prompt.

## Decisions recorded (coordinator)

- The trigger-row audience (item 2C, plan Task 8) is dropped: 260 B per subagent is not worth a
  change on the risk floor.
- The rules PRs cite the audits and the measured sizes, and say plainly that no incident motivates
  them: they only remove or move text.
- Item 2 moves only the user-addressed screenshot clause. The reference comparison and the hands-on
  check stay with subagents.
