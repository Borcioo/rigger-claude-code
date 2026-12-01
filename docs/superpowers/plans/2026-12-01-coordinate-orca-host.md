# Coordinate under Orca Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/rigger-core:coordinate` recognises the Orca app and runs plan parts as Orca workers instead of falling back to background subagents.

**Architecture:** `coord_state.py host` gains a fourth value, `orca`; `coordinate.md` step 1 sends that host to a new `tools/coord-state/orca-host.md`, which maps every app session tool to an `orca orchestration` verb, as `cli-host.md` does for the terminal.

**Tech Stack:** Python 3 stdlib (`unittest`), Markdown command text.

**Spec:** the short design approved in the session (2026-12-01): host `orca` when `CLAUDE_CODE_ENTRYPOINT=orca` and `ORCA_CLI_COMMAND` names a file; `orca-host.md` covers start, brief/report, wait, follow-up, review, close, and what does not exist there.

Estimate: ~1.5 agent hours; ~10 lines of code, ~40 of tests, ~50 of command text. Simpler version: only the `host` value and a one-line note, dropping `orca-host.md` (the coordinator would not know the Orca verbs).

## Global Constraints

- Nothing under `plugins/` names a user, a company or an absolute path.
- Facts from the probe (Orca 1.4.285): a `--worktree new-child` worker gets its worktree at `<worktree root>/<repo>/<name>` and a branch `<git user>/<name>`; it loads the same Claude config (Rigger rules and skills present); it cannot see its permission mode; `orca worktree rm` may refuse with "open in another program" right after `worker-release`.
- Orca guide rules carried into `orca-host.md`: multiline text goes through `--spec-file`/`--body-file`, never heredocs; never poll, Orca wakes the coordinator; a failed `send`/`worker-start` is not retried with a new id; on Windows call `orca.exe`, not `orca.cmd`.

## Review Focus

- `CLAUDE_CODE_ENTRYPOINT=orca` with `ORCA_CLI_COMMAND` unset or pointing at a missing file: must read `none`, not `orca` (a copied env var must not send the coordinator to a CLI that is not there).
- `claude -p` started inside Orca may rewrite the entrypoint (as it rewrites `cli` to `sdk-cli`): the stub test proves what a real session sees.
- A worker's branch keeps the Orca default name: the brief's first step renames it.
- Closing a worker leaves its worktree: close removes it, and a refused removal is retried later, not forced.

---

### Task 1: host `orca`

**Files:**
- Modify: `plugins/rigger-core/tools/coord-state/coord_state.py` (`host`)
- Test: `plugins/rigger-core/tools/coord-state/tests/test_coord_state.py` (`Host`), `plugins/rigger-core/tools/coord-state/tests/test_coordinate_host_stub.py`

**Interfaces:**
- Produces: `host(environ, which) -> "desktop" | "cli" | "orca" | "none"`; the `host` command line `coord-state: ok host orca <mode>`.

- [ ] **Step 1: Write the failing tests**: in `test_host_from_entrypoint_and_path` add rows: entrypoint `orca` with `ORCA_CLI_COMMAND` = an existing temp file → `orca` (with and without `claude` on PATH); `orca` with the variable unset → `none`; `orca` with a missing path → `none`; `cli` with `ORCA_CLI_COMMAND` set → `cli`. In the stub test add `test_inherited_orca_entrypoint_reads_orca`: env `CLAUDE_CODE_ENTRYPOINT=orca`, `ORCA_CLI_COMMAND` = a temp file → `coord-state: ok host orca`.
- [ ] **Step 2: Run** `python -I -m unittest plugins/rigger-core/tools/coord-state/tests/test_coord_state.py -k host -v`; expected FAIL on the `orca` rows.
- [ ] **Step 3: Implement**: `host` returns `orca` when the entrypoint is `orca` and `os.path.isfile(environ["ORCA_CLI_COMMAND"])`.
- [ ] **Step 4: Run** both test files; expected PASS (stub test: `1 passed` for the new case).
- [ ] **Step 5: Commit** `feat(core): recognise the Orca app as a coordinate host`.

### Task 2: `orca-host.md` and step 1 of `coordinate.md`

**Files:**
- Create: `plugins/rigger-core/tools/coord-state/orca-host.md`
- Modify: `plugins/rigger-core/commands/coordinate.md` (step 1, the closing "Where this environment" paragraph)
- Test: `plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py` (new `OrcaHostWiring`, `RIGGER_ORCA_HOST_MD` override like `RIGGER_CLI_HOST_MD`)

**Interfaces:**
- Consumes: the `host` value `orca` from Task 1.

- [ ] **Step 1: Write the failing tests**: step 1 matches `` `orca` \(the Orca app\): also read `\$\{CLAUDE_PLUGIN_ROOT\}/tools/coord-state/orca-host\.md` and follow it ``; `orca-host.md` contains each verb: `orchestration worker-start --environment local --spec-file <brief file>`, `--worktree new-child --name <part>`, `--agent claude --model <model>`, `git branch -m <branch>`, `orchestration ask`, `worker_done`, `orchestration send --to dispatch:<dispatch id>`, `orchestration reply --id <message id>`, `--worktree path:<part worktree>`, `orchestration worker-release --dispatch <dispatch id>`, `orca worktree rm`, `## Side sessions kept`, `## Keep verbatim`, `move <part> started --session <dispatch id> --branch <branch>`; and says the coordinator never polls and runs no session watcher.
- [ ] **Step 2: Run** `python -I -m unittest plugins/rigger-core/tools/coord-state/tests/test_coordinate_wiring.py -v`; expected FAIL (file missing / step 1 regex).
- [ ] **Step 3: Write `orca-host.md`** with the sections After compaction, Start, Brief, Wait, Follow-up/fix round/re-review, Review, Close, Not here; edit step 1 and the closing paragraph of `coordinate.md`.
- [ ] **Step 4: Run** the wiring test and `test_plugin_rules`, `test_drift_lint`; expected PASS.
- [ ] **Step 5: Commit** `feat(core): coordinate through Orca workers under host orca`.

### Task 3: gate and PR

- [ ] Red runs: remove the `isfile` check (the missing-path row fails); point `RIGGER_ORCA_HOST_MD` at a copy without `worker-release` (wiring test fails).
- [ ] `python -I scripts/gate.py` in the background, then `--verify` its status file.
- [ ] Reviewer agent on the branch; PR to `main`.
