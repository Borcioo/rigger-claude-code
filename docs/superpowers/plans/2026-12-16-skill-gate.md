# Skill gate: design and plan

**Goal:** a main session loads the skill a step calls for before it takes that step, without relying on the model to
remember the trigger table.

## Why

Main sessions of 14 days, the skill listed as available in every one of them; a miss is "never loaded" or "loaded
after the first such action":

| Trigger row | Sessions that needed it | Missed |
|---|---|---|
| `rigger-core.orchestrating-subagents` | 36 | 22, of them 11 with a single dispatch |
| `rigger-core.testing` | 33 | 15 |
| `rigger-wp.rigger-wp-traps` | 22 | 9 |
| `rigger-core.git-workflow` | 52 | 12 |

Subagents missed 1 to 8 % (their brief names the skills), so they are not gated.

## Design

A PreToolUse hook in rigger-core, `tools/skill-gate/skill_gate.py`. On the first matching action of a main session
whose skill is not loaded it denies the call and names the skills to load. Once the model has seen that text, every
later call passes, loaded or not.

| Gate | Action | Trigger row |
|---|---|---|
| `git` | Bash/PowerShell: `git … commit`, `gh … pr create`, `gh … pr merge` at a command position, outside quotes and heredocs | `rigger-core.git-workflow` |
| `tests` | Edit/Write of `test_*.py`, `*_test.py`, `*_test.go`, `*.test.*`/`*.spec.*` (js, ts, jsx, tsx), `*Test.php` | `rigger-core.testing` |
| `wp` | Edit/Write of `*.php` under `wp-content/`, or under `plugins/<name>/` or `themes/<name>/` | `rigger-wp.rigger-wp-traps` |
| `agents` | an Agent call while the transcript holds two or more, siblings in the same message included; `Explore`, `fork`, `claude-code-guide` and `web-fetch` are neither counted nor gated | `rigger-core.orchestrating-subagents` |

- A file outside a git working tree (no `.git` in any parent) is scratch: no gate.
- **Skill names** come from the session snapshot (`rigger/state/<session>.resolved.json`), from a new optional key
  `gates`: row id to the skills the printed table shows for it. The stored `rows` are not enough: they keep entries of
  plugins that are not enabled, which the table drops. So company rows, personal rows, slot changes and `requires`
  hold. No snapshot, no key or no such row: no gate.
- **Loaded** means the main transcript holds, for the row's first skill, a `Skill` call, a typed `/<skill>`
  (`<command-name>`), or a `Read` of its `SKILL.md`; a call counts only with a result that is not an error. Names
  compare without the plugin prefix. The deny text lists every
  skill of the row that is not loaded, so the company's git skill is named too.
- **Delivered once, at most two messages denied.** When several hooks deny one call, the model gets one reason, so a
  denial may go unseen. Two marker files per gate in `rigger/state/`, made with `O_EXCL` before anything is printed:
  - `<session>.<gate>.done.skill-gate` exists: allow, before the snapshot or the transcript is read.
  - `<session>.<gate>.asked.skill-gate` holds the `tool_use_id` first denied. A call of the same message is denied too
    (one message id, and no answer to the first call before it: a proxy may give every message one id).
    For a later message: the transcript holds our text in an error result, or the skill is loaded: make `done`, allow;
    otherwise make `done` and deny a last time.
  - neither: the skill is loaded: make `done`, allow; otherwise make `asked` and deny.
  - A marker that cannot be made: allow. `snapshot.cleanup` deletes markers and snapshots after 14 days, so a session
    that old may be asked again.
- **Fails open:** any error prints nothing and the wiring ends in `|| true`, without `onFailure`.
- **Off switch:** config `skill_gate.enabled: false`, levels 2 to 4, read from the snapshot, so from the next new or cleared session.
- **No gate in a forked session** until a compaction writes its snapshot.
- `commit_shadow` writes a row for a denied commit too, as it does for a commit weak-test-guard denies.

**Decisions**

- Deny, not `additionalContext`: the added text reaches the model with the tool's result, after the action.
- A load before a compaction counts: Claude Code attaches loaded skills again, up to a cap.
- No gate for PHP commands (32 of 33 sessions never loaded the skill, and the commands read were right without it) and
  none for UI files (1 miss in 3).

**Simpler version:** gate `git` and `tests` only, with fixed skill names. It drops the company rows, slot changes and
the WordPress and agent gates.

**Estimate:** 5 hours, 220 lines of code, 420 of tests.

## Global constraints

- Python 3.9, standard library, `python -I -S`; English; no absolute path, personal or company name.
- The hook never writes outside `<config dir>/rigger/state/`, and never creates `<config dir>`.
- Risk: full. Every gate pattern, branch and stage gets a red run.

## Review focus

- A skill that cannot be loaded is demanded → the second call must pass.
- A snapshot of another format, or rows of another shape → allow.
- A quoted `Skill` call inside a tool result or a user's text is not a load.
- Windows paths with `\`, `\\wsl.localhost\…`, a relative `file_path`.
- A 65 MB transcript stays well under the 10 s timeout, and is read at most twice per gate, plus once for a first Agent call.

### Task 1: Config key and cleanup

**Files:** `tools/assemble/config.py`, `tools/assemble/snapshot.py`, their tests.

- [x] `skill_gate` next to `turn_guard` in `KEYS` and `ACTIVE_ABOVE_L1`; one shared validator `_enabled_only(key, value, where)`
      replaces `_turn_guard`, notices unchanged for `turn_guard`.
- [x] `CLEANUP_PATTERNS` gains `*.skill-gate`.
- [x] The snapshot stores `gates`, built by the same `render.visible` the table uses; not in `SNAPSHOT_KEYS`. Tested with a
      row whose plugin is not enabled and one whose first entry is an empty slot.
- [x] Tests: true/false at levels 2 to 4, a bad value and an unknown key dropped with one notice, level 1 refused; an old
      `.skill-gate` file deleted, a new one kept.

### Task 2: The gate

**Files:** `tools/skill-gate/skill_gate.py`, `tools/skill-gate/tests/test_skill_gate.py`.

- [x] `matched(event) -> List[str]`: gate names for a tool call (a WordPress test file gives `tests` and `wp`).
- [x] `Transcript(path, skills)`: one streamed pass that finds loaded skills, delivered gates, the counted Agent calls and
      the message of each tool call; a line without a needle is not parsed.
- [x] `main()`: skip on `agent_id`; per gate the order above; several denials print as one text.
- [x] Deny text: `skill-gate[<gates>]: load <skills> with the Skill tool, then repeat this call. Asked once per
      session; if no skill fits this step, repeat the call as it is.`
- [x] Tests through the script with a temp config: each gate denies once and the repeat passes; each way of loading
      allows; a quoted load does not; `git commit-tree`, `git log --grep commit`, a scratch file, a production `.php`
      outside WordPress, a subagent event allow; first dispatch allows, second denies; two and three Agent calls in one message all denied, an excluded type
      not counted, no `subagent_type`; a denial whose text was not delivered is repeated once; a failed `Skill` call is no
      load; `echo 'git commit'`, `rg "git commit"` and a heredoc allow; unknown row, missing snapshot,
      unsafe session id, unwritable state folder, broken stdin allow with no output; switch off allows; company row
      lists both skills.

### Task 3: Wiring

**Files:** `hooks/hooks.json`, `tests/test_repo.py`, `tests/test_hook_latency.py`, `scripts/hook_latency.py`, `CLAUDE.md`, core `README.md`,
`CHANGELOG.md`, `tools/assemble/tests/test_stub_session.py`.

- [x] Handlers: `Edit|Write`; `Agent`; `Bash` and `PowerShell`, each with `if` `*commit*` and `*gh *pr *`; timeout 20.
- [x] `## Risk floor` gains `plugins/rigger-core/tools/skill-gate/`; the handler counts in both tests follow; one latency
      case per handler, with a pinned session, its snapshot and the markers removed before each run, with a small and a large transcript and a non-match.
- [x] Stub sessions: a commit is denied and the reason reaches the next request, no commit exists, the repeated call
      commits; the same for a test file through `Write`; a `Skill` call first, then a commit that passes; a second
      `Agent` call is denied; a commit that a second, slower hook denies too is asked for again.
- [x] `test_commit_writes_one_row_from_the_testing_module` turns the gate off in its config; run the file with
      `SHELLWISE_ASSETS` set.
- [x] Measure: ms per match, non-match and 65 MB transcript; false denials and catches when the finished matchers run
      over the 14 days of transcripts.

**Merge:** alone, on the user's OK.
