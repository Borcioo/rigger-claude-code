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
| `agents` | every Agent call after the first; `Explore`, `fork`, `claude-code-guide` and `web-fetch` are neither counted nor gated |

- A file outside a git working tree (no `.git` in any parent) is scratch: no gate.
- **Skill names** come from the session snapshot (`rigger/state/<session>.resolved.json`), from a new optional key
  `gates`: row id to the skills the table printed for it, after its size limit. The stored `rows` are not enough: they keep entries of
  plugins that are not enabled, which the table drops. So company rows, personal rows, slot changes and `requires`
  hold. No snapshot, no key or no such row: no gate.
- **Loaded** means the main transcript holds, for the row's first skill, a `Skill` call, a typed `/<skill>`
  (`<command-name>`), or a `Read` of its `SKILL.md`; a call counts only with a result that is not an error. Names
  compare without the plugin prefix. The deny text lists every
  skill of the row that is not loaded, so the company's git skill is named too.
- **Denied until the reason reached the model.** When several hooks deny one call, the model gets one reason, so a
  denial may go unseen. Calls of one message cannot react to each other's denial. So a denial counts as delivered only
  when an error result in the transcript holds our text and its call belongs to another message than the current call.
  A message is the pair (`message.id`, `requestId`) of an assistant line; a missing `requestId` compares as missing. Per gate, in this order:
  1. `<session>.<gate>.done.skill-gate` exists: allow, before the snapshot or the transcript is read.
  2. `agents` only: the dispatch that makes `<session>.agents.first.skill-gate` is allowed.
  3. The skill is loaded: make `done`, allow.
  4. A denial was made (marker `0` is there) and delivered: the transcript holds an error result with our text, the assistant line of its call names a
     message, and that message is not the current call's. A current call without a line of its own belongs to a message
     that still streams; none of that message's lines are there yet, so a denied call that has a line is from an earlier
     one. Make `done`, allow.
  5. Otherwise deny if this call makes one of `<session>.<gate>.<0 to 11>.skill-gate`, else allow.
- This rests on the lines of a message landing together. A Claude Code version that writes them one by one could let a
  sibling through; the paced stub session shows it.
- **Why 12:** the bound only stops an endless denial (a proxy that repeats ids, another hook that hides every reason).
  It must hold every call of one message: the widest of 14 days held 9. A gateway that gives every message one id and
  sends no request id is asked 12 times. A call that matches both `if` filters runs the
  gate twice and uses two; it needs no rule of its own, as both processes deny and nothing is marked `done`.
- Every marker is an empty file made with `O_EXCL` before anything is printed; one that cannot be made allows.
  `snapshot.cleanup` deletes markers and snapshots after 14 days, so a session that old may be asked again.
- The message lookup is a second pass over the transcript, made only when a denial of ours is in it. A repeat that
  passes makes `done`, so it happens about once per gate.

**Measured** (Claude Code 2.1.334 against the stub, three runs per pacing; real main transcripts of 14 days)

- The lines of a message reach the transcript together, when the message ends. A hook of an earlier call of a message
  that still streams finds nothing of that message, its own call included (the line came 1.5 and 3.0 s later). The last
  call, and every call when the message arrives at once, finds its own line at the start. In 168 hook
  starts none saw a sibling's result without its own line.
- First gated message of a session with three or more calls of one gate: agents 21 of 212, tests 14 of 138, wp 13 of 70,
  git 0 of 349. So siblings have to be held, not let through after two.
- The first gated call was not the last tool call of its message in 1,053 of 1,300 messages (tests), 702 of 1,671 (wp),
  1,243 of 3,978 (agents) and 809 of 5,402 (git). So a repeat usually streams, and must pass then too.
- 258,251 calls in 120,917 messages: no call under two messages, no message with two `requestId`s, none without one.

- **Fails open:** any error prints nothing and the wiring ends in `|| true`, without `onFailure`.
- **Off switch:** config `skill_gate.enabled: false`, levels 2 to 4, read from the snapshot, so from the next new or cleared session.
- **No gate in a forked session** until a compaction writes its snapshot.
- `commit_shadow` writes a row for a denied commit too, as it does for a commit weak-test-guard denies.

**Decisions**

- Deny, not `additionalContext`: the added text reaches the model with the tool's result, after the action.
- A load in the same message counts, so a call after it may run although an earlier one was denied (19 messages of 14 days).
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
- A 65 MB transcript stays well under the 10 s timeout, and is read at most three times per gate.

### Task 1: Config key and cleanup

**Files:** `tools/assemble/config.py`, `tools/assemble/snapshot.py`, their tests.

- [x] `skill_gate` next to `turn_guard` in `KEYS` and `ACTIVE_ABOVE_L1`; one shared validator `_enabled_only(key, value, where)`
      replaces `_turn_guard`, notices unchanged for `turn_guard`.
- [x] `CLEANUP_PATTERNS` gains `*.skill-gate`.
- [x] The snapshot stores `gates`, filled where `render._fitted_table` prints; not in `SNAPSHOT_KEYS`. Tested with a
      row whose plugin is not enabled and one whose first entry is an empty slot.
- [x] Tests: true/false at levels 2 to 4, a bad value and an unknown key dropped with one notice, level 1 refused; an old
      `.skill-gate` file deleted, a new one kept.

### Task 2: The gate

**Files:** `tools/skill-gate/skill_gate.py`, `tools/skill-gate/tests/test_skill_gate.py`.

- [x] `matched(event) -> List[str]`: gate names for a tool call (a WordPress test file gives `tests` and `wp`).
- [x] `Transcript(path, skills)`: one streamed pass that finds loaded skills and delivered gates; a line without a needle is not parsed.
- [x] `main()`: skip on `agent_id`; per gate the order above; several denials print as one text.
- [x] Deny text: `skill-gate[<gates>]: load <skills> with the Skill tool, then repeat this call. If no skill fits this
      step, repeat the call as it is.`
- [x] Tests through the script with a temp config: each gate denies once and the repeat passes; each way of loading
      allows; a quoted load does not; `git commit-tree`, `git log --grep commit`, a scratch file, a production `.php`
      outside WordPress, a subagent event allow; first dispatch allows, second denies; the count holds with nothing in the transcript, an excluded type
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

### Task 4: After the second review

Findings: a sibling's denial counted as delivered (Important), one call that matches both filters spent both denials
(Important), and tests, claims and missed commands below.

- [x] `skill_gate.py`: the order above. `Transcript` keeps the ids of denied calls per gate; `messages(path, ids)` is the
      second pass: assistant lines only, first one wins, an id that is not a string is unknown.
- [x] Stub: `sse` gives every message its own id; a script entry may be a list of blocks (one message) and the handler
      can pause between blocks. Session tests, each with both pacings where it says so:
      three commits in one message, none runs, the repeat commits (both); the same three repeated in one message all run (both, and without `request-id`); a repeated commit followed by `git log` runs (paced); `git commit && gh pr create` whose reason another hook hides is asked for
      again; `gh.exe pr new` starts the gate.
- [x] Unit rows: step 4 with each side's line there, missing and naming no message; the same `message.id` with another
      `requestId` is another message; a user line or a line of another type that quotes a call is no message; 12 denials,
      then allow; markers that cannot be made.
- [x] `test_parallel_hooks…`: 16 children, every stdin closed before any output is read, 12 denials. Red run: `made is not None`.
- [x] Commands: `.lower()` back for the program name, with a test; `*gh* pr *` in both `if`s, so `gh.exe` starts the gate;
      `git -C ${DIR} commit`, `git commit>log`, `2>/dev/null git commit`, `[string]$x = git commit`, `$r.out = git commit`
      and `$m += git commit` recognised. Files: `hooks/hooks.json`, `tests/test_repo.py`.
      Known limits, in the README: `$'…'` quoting, `exec`, `nohup`, `return`, backticks.
- [x] Linear reader: here-string pieces are joined once, assignments are skipped by index; both shapes join the time test.
- [x] `gates`: assert `shown` where module rows alone overflow the part, and `gates` where the main and the subagent table
      differ. Red runs: `printed(high, line=False)` → `build`, `main.shown` → `sub.shown`.
- [x] README, CHANGELOG, the docstring and the latency cases follow. `scripts/sweep.py` on every changed file before the gate.
- [x] The commit's `Test-change:` trailer names the tests the fix round removed: the same-message rule, the two-handler test,
      the `done`-failure case, and what replaces each.

**Merge:** alone
