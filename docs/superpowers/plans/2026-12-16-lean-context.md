# Lean context Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Cheaper, less idle sessions with Rigger, and a shell guard that fails closed.

**Architecture:** Independent parts. Every built part has a deterministic check that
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

- A moved skill section is no longer found: the body names when to read which file.
- The start-cost report reads no transcripts and says "unused": it must fail, not recommend.
- The same server under two names: both rows show, neither is called unused because of the other.
- A crashed guard binary locks every shell call: the README names a tested way back.
- A skill passes the size test but a pinned guard sentence left the body: the pins stay on the body.

## Order

Tasks 1, 2, 3 and 4 start at once. The coordinator writes every `CHANGELOG.md` line at merge. Task 5 is last.

### Task 1: The shell guard blocks on timeout and failure

**Files:** `plugins/rigger-shellwise/{hooks/hooks.json,bin/shellwise.sh,README.md,tests/test_launcher.py}`,
`plugins/rigger-core/tools/assemble/tests/test_stub_session.py`. Risk: full.

- [ ] Reproduce on the stub: a guard that outlives its timeout lets the command run.
- [ ] `PreToolUse` gets `"onFailure": "block"` and `"timeout": 15`; `PreSkillShellCommand` gets 15.
- [ ] One stub test per failure kind (timeout, non-zero exit, hook that cannot start), each red on the
      old `hooks.json` because the command ran.
- [ ] README: what is refused, and a tested way back when the binary itself is broken.

### Task 2: `windows-dev-env` survives compaction

**Files:** `plugins/rigger-platform/skills/windows-dev-env/{SKILL.md,references/*.md}`, its wiring test, a size
test in `tests/test_repo.py`.

- [ ] Size test: no shipped skill or command body exceeds 19,500 characters; upstream copies under
      `wordpress-router/references` are excluded and their count is printed. Red on the base.
- [ ] Damage-preventing rules stay in the body, first. Rarely needed detail moves to `references/`, each with one
      body line saying when to read it. Pins in `test_platform_wiring.py` stay on the body.
- [ ] Every old bullet is kept, moved or deleted as a named duplicate; a script proves it.

### Task 3: Start-cost report

**Files:** `plugins/rigger-core/tools/token-audit/{token_audit.py,tests/}`,
`plugins/rigger-core/commands/doctor.md`.

**Interfaces:** `token_audit.py start [--days 30]` prints one row per MCP server and per plugin: start
tokens (p50 over sessions, from the same parts as `prefix`), calls and sessions that used it, and effective
tokens spent carrying it. Rows with zero use come first, sorted by cost.

- [ ] Tests on fixture transcripts: a used server, an unused one, the same server under two names, a
      plugin used only through its skills or agents, no transcripts (exit 1, no table).
- [ ] The report recommends nothing about a server it saw no start cost for; it lists it as unknown.
- [ ] `/rigger-core:doctor` names the command in one line. It never changes settings.

- [ ] `build_prefix` counts hook text twice (`content` and `stdout`): count it once. Transcripts without a
      request shape and hooks logged without a name are reported as unknown, with their count.

Result: built and run, not shipped. Over 30 days unused servers and plugins are 0.2% of all cost and everything
the report can attribute is 5.9%, too little for 750 lines. Only the `prefix` double-count fix ships.

### Task 4: Explain the two open pools

Read-only analysis, no repo change. Hand-classify about 100 consecutive single shell calls, and profile
the requests of the ten most expensive sessions by purpose. Output: share of cost that one scripted
command or one batched call could replace, with examples in general words. Below 5% of cost: no follow-up.

Result: no scripted command reaches 2% of cost (landing a pull request: at most 1.3% since 4 December).
Independent calls sent one by one are the only pool above 2% (ceiling about 5 to 7%, likely 0.7 to 4.2%),
and subagents do it most. Follow-up built here: one sentence in `worker.md` and `reviewer.md`. Its effect
is observed for 14 days, not proved by a test; it is removed if the share of such pairs does not fall.

### Task 5: Before and after

- [ ] One table: guard cases, skill size, and the start report's totals on the owner's machine.
- [ ] The owner decides the compaction window. It fires about 33k below the setting, and a per-model value
      (`modelSettings.<model>.autoCompactWindow`) wins over the general one.
