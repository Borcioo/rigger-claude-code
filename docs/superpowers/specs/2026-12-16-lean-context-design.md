# Lean context and a closed guard (design)

Status: design, not implemented. Plan: `docs/superpowers/plans/2026-12-16-lean-context.md`.

## Intent

Make sessions that run Rigger cheaper and less idle, without losing a guard. The owner asked for the
largest improvement the evidence supports and delegated the internals. The inputs are 14 days of
local transcripts and a reading of pstack (`cursor/plugins`, MIT), whose recent history is mostly
removal: its orchestrator scripts were deleted and its skill texts cut.

## Evidence (14 days to 2026-12-16, 46,871 requests, aggregates only)

Costs are effective tokens at billed weights (cache read 0.1, 1-hour write 2.0, output 5).

| Finding | Value |
|---|---|
| Main sessions / subagents | 62% / 38% of cost |
| Cache reads | 69% of cost: context size times requests |
| First request, p50 | main 97k tokens, subagents 46k |
| Rigger's own rules in it (2026-12-11 render) | about 8k main, 4.5k subagent |
| Automatic compaction, p50 | at 367k; the next request starts at 130k |
| Skills re-attached after a compaction | p50 42k characters, p90 94k |
| Foreground calls that sleep | 47.5 h of 151 h of tool time: gate 23 h, agent output 19 h, CI 6 h |
| shellwise `PreToolUse` timeouts | 6 since 2026-12-03; the command ran in all 6 |

Claude Code re-attaches only the first 5,000 tokens of each skill after a compaction, 25,000 in all
(its skills documentation). Skills longer than that lose their end in long sessions.

## Goals

1. A shell command never runs because the guard timed out or failed.
2. Rigger's agents start smaller: tools and servers their role does not use leave the first request.
3. Every Rigger skill and command body fits the 5,000-token re-attach limit, rules that prevent
   damage first.
4. The owner can see what each MCP server and plugin costs at start next to how often it is used.
5. A session waits through a background notification, not a foreground sleep.
6. A project can keep a tested recipe for driving its app, and a report says how strong its proof is.

## Non-goals

- Hook speed (about 3.5 h in 14 days over all plugins) and a rule to batch read-only calls (about 3%
  of cost at most).
- New orchestrator code. `coord_state.py` and `session_watch.py` stay as they are.
- Changing the owner's settings, MCP servers or plugins. Task 7 proposes them with numbers.
- The rules benchmark, which is on hold.

## Anti-goals

A change is rejected when it drops a guard on security, data loss, approvals or irreversible actions
for any reader who has it today, or takes a tool away from an agent role that used it in the last 30
days.

## Approaches

- **A. Lower the compaction window only.** Simulated saving 13% of main cost at 250k. It is one
  setting, but with a 130k restart it compacts far more often and is the owner's setting. Proposed,
  not the core.
- **B. Cut what each request carries, then propose the window (chosen).** At a 90k restart the same
  window saves 22%. Each part is measurable without a model.
- **C. Install pstack beside Rigger.** It brings its own mode, review and autonomy rules, some of
  which contradict this repo's approvals. Rejected; single ideas are taken with attribution.

## Measurement

- **Deterministic, gates the merge:** bytes of the first request recorded by the stub API, skill body
  sizes, the guard's red and green runs.
- **Observational, reported 14 days after the merge:** cost per request, context after compaction and
  foreground sleep hours, with the same scripts. No threshold is claimed before that.
- No run uses a real model, so no claim is made about answer quality. Moved skill text is checked by
  a line map from old to new, never by a feeling that it reads the same.
- The simulation replays recorded context growth. It ignores rework after a compaction.

## Estimate

About 9 agent hours; 250 lines of code, 350 of tests, 200 of new skill text, about 45 KB of skill text
rearranged. **Simpler version:** goals 1, 2 and 4 only, about 4 hours; it drops the re-attach fix, the
waiting change and the verification skill.
