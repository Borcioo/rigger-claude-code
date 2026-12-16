# Lean context Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Cheaper, less idle sessions with Rigger, and a shell guard that fails closed.

**Architecture:** Independent parts, one pull request each. Every part has a deterministic check that
needs no model; behaviour is observed for 14 days afterwards.

**Tech Stack:** Python 3.9+ standard library, POSIX sh, Markdown skills, the repo's stub API.

**Spec:** `docs/superpowers/specs/2026-12-16-lean-context-design.md`

## Global Constraints

- A real `claude` runs only against `plugins/rigger-rules/tests/stub_api.py` or the test helpers, in an
  isolated `CLAUDE_CONFIG_DIR`. Never a real model.
- Transcripts are read-only; only aggregates leave them, never command text, paths or names.
- Shipped files hold no absolute path and no personal, client or company name.
- No guard, approval rule or stop condition disappears for a reader who has it today.
- Nothing merges into `main` without the owner's OK. No attribution lines in commits or pull requests.
- The full gate runs once per pull request, on its head.

## Review Focus

- An agent loses a tool it needs: every tool its type used in the last 30 days stays.
- A moved skill section is no longer found: each move leaves a line naming when to read which file.
- The start-cost report reads no transcripts and says "unused": it must fail, not recommend.
- A background wait never ends: each one has a time bound and prints why it stopped.
- A generated verification skill runs against production: it refuses a host the project did not name.

## Order

Tasks 1, 2, 3 and 4 have disjoint files and start at once. Task 5 waits for Task 3 (same skill files).
Task 6 waits for Task 2 (same agent files). Task 7 is last.

### Task 1: The shell guard blocks on timeout and failure

**Files:** `plugins/rigger-shellwise/{hooks/hooks.json,bin/shellwise.sh,README.md,tests/test_launcher.py}`,
`plugins/rigger-core/tools/assemble/tests/test_stub_session.py`, `CHANGELOG.md`. Risk: full.

- [ ] Reproduce on the stub: a guard that outlives its timeout lets the command run.
- [ ] `PreToolUse` gets `"onFailure": "block"` and `"timeout": 15`; `PreSkillShellCommand` gets 15.
- [ ] One stub test per failure kind (timeout, non-zero exit, hook that cannot start), each red on the
      old `hooks.json` because the command ran.
- [ ] README: what is refused, and a tested way back when the binary itself is broken.

### Task 2: Smaller agents

**Files:** `plugins/rigger-core/agents/{worker,implementer,mapper}.md`,
`plugins/rigger-review/agents/reviewer.md`, their tests, `CHANGELOG.md`. Risk: low for the size, full for
any tool an agent keeps or loses.

- [ ] Count, from 30 days of transcripts, the tools each Rigger agent type used (aggregate counts).
- [ ] Spike on the stub with three scratch MCP servers (instructions, 20 tools each) and 60 scratch
      skills: record the bytes of an agent's first request by part, for `disallowedTools`, `tools`,
      `mcpServers` and `skills` in the frontmatter. Output: a table of what each field removes.
- [ ] Apply only fields that remove bytes and no used tool. An agent that needs a browser or a docs
      server when its brief names one keeps a way to it.
- [ ] Test: the first request of each agent holds every kept tool and none of the removed ones. Red run:
      restore the old frontmatter.
- [ ] Success: the first request of `worker` and `reviewer` is at least 20% smaller in the spike setup.
      Below that, report and drop the task.

### Task 3: Skill bodies that survive compaction

**Files:** `SKILL.md` and new `references/*.md` of `rigger-platform:windows-dev-env` (23,195 B),
`rigger-core:orchestrating-subagents` (17,558 B), `rigger-wp:rigger-wp-traps` (17,502 B),
`plugins/rigger-core/commands/coordinate.md`; tests that pin their text; a size test in
`tests/test_repo.py`; `CHANGELOG.md`.

- [ ] Size test: no shipped skill or command body exceeds 14,000 bytes (5,000 tokens at 2.8 bytes per
      token, a cautious rate for dense text). Upstream copies under `wordpress-router/references` are
      excluded and their count is printed. Red on the base for the files above.
- [ ] In each file keep first the rules that prevent damage, then what every use needs. Move the rest to
      `references/<topic>.md`, each with one line in the body: when to read it.
- [ ] Delete only exact duplicates of a rules file or of another section, and list each deletion.
- [ ] Line map old to new as a table in the pull request: kept, moved (file) or deleted (duplicate of).
      A script checks that every old bullet appears in the new set or in the deletion list.

### Task 4: Start-cost report

**Files:** `plugins/rigger-core/tools/token-audit/{token_audit.py,tests/}`,
`plugins/rigger-core/commands/doctor.md`, `CHANGELOG.md`.

**Interfaces:** `token_audit.py start [--days 30]` prints one row per MCP server and per plugin: start
tokens (p50 over sessions, from the same parts as `prefix`), calls and sessions that used it, and effective
tokens spent carrying it. Rows with zero use come first, sorted by cost.

- [ ] Tests on fixture transcripts: a used server, an unused one, the same server under two names, a
      plugin used only through its skills or agents, no transcripts (exit 1, no table).
- [ ] The report recommends nothing about a server it saw no start cost for; it lists it as unknown.
- [ ] `/rigger-core:doctor` names the command in one line. It never changes settings.

### Task 5: Waiting without holding the turn

**Files:** the places that tell a session to wait inside its turn (`orchestrating-subagents`,
`coordinate.md`, `templates/implementer-brief.md`), pinned tests, `CHANGELOG.md`.

- [ ] First explain the 47.5 h: split foreground sleeps by main, side session and subagent, and by whether
      a Rigger text asked for the wait. If less than a third traces to Rigger text, stop and report.
- [ ] A main or side session starts the wait in the background and goes on with other work; a subagent,
      which has no later turn, keeps waiting inside its turn. Each wait has a bound and prints its reason.
- [ ] Remove the sentences that contradict this; add no new section.

### Task 6: Verification skill and evidence level

**Files:** `plugins/rigger-testing/skills/verify-app/SKILL.md` with `references/feature-map.md`,
`plugins/rigger-review/agents/reviewer.md`, `plugins/rigger-core/templates/implementer-brief.md`, the skill
trigger row, tests, `CHANGELOG.md`, a licence notice for text adapted from pstack (MIT).

- [ ] The skill writes `.claude/skills/verify-<app>/` in the project: launch, health check, drive, evidence,
      cleanup, and one file per user-facing feature. It reads `.claude/environments.json` for hosts and
      refuses production. It runs its own recipe once before it reports done.
- [ ] Reports gain one line, `EVIDENCE: live | test | types | blocked`, defined in the template; a claim that
      needs the running app and has only `types` is a finding. The reviewer JSON contract does not change.
- [ ] Pilot on a small fixture web app: launch, one feature, evidence kept after cleanup.

### Task 7: Before and after

- [ ] Rerun the render, the first-request sizes and the skill sizes on base and head; one table.
- [ ] Commit the two analysis passes as `token_audit` subcommands only if Task 4 did not cover them;
      otherwise leave them in scratch.
- [ ] Give the owner the settings to decide: the compaction window, and the servers and plugins the start
      report shows as unused.
