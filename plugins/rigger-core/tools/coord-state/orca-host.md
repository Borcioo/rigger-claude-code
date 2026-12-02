# Coordinate in the Orca app (`host orca`)

Read by `/rigger-core:coordinate` when `host` prints `orca`. The Claude desktop app's session tools do not exist
here; each step of the command that names one uses the matching item below instead. A part's session is an Orca
worker: a Claude session in its own Orca worktree, with the same Claude config as this one. `ORCA` is the executable
in `ORCA_CLI_COMMAND` (on Windows `orca.exe`, never `orca.cmd`); `<prefix>` is the coord_state.py call prefix from
step 1 of the command. Before the first start, load the version-matched guide once: `ORCA skills get orchestration`.

- **After compaction or a restart.** Write `host orca: read orca-host.md again before the next session step` and
  the Run id (`run <run id>`, from the first start's receipt) into the state file's `## Keep verbatim` when you
  start the first part. A new session binds to that Run with `ORCA orchestration run-use --id <run id>` before any
  other Orca call; without it no worker's mail wakes it. Then compare the kept lines with
  `ORCA orchestration worker-list --environment local --json` and close any orphan.
- **Multiline text** (briefs, follow-ups, replies) goes into a file in the scratch folder with the Write tool and
  through `--spec-file` or `--body-file`; never a heredoc or here-string.
- **Start.** Save the brief, then `ORCA orchestration worker-start --environment local --spec-file <brief file>
  --task-title <plan slug>-<part> --worktree new-child --name <part> --base-branch <integration branch>
  --agent claude --model <model> --json`. Orca creates the worktree and its branch from `--base-branch` (left out,
  it takes the repo's default branch); do not create them yourself. The start counts only with `"ok":true` and a
  `dispatchId`; record `<dispatch id>: <part>, task <task id>, <worktree path>` under `## Side sessions kept`,
  then `move <part> started --session <dispatch id> --branch <branch>`. A failed `worker-start` is never rerun on
  your own or with a new id: read its `failedStage` and do only what its output says, else stop that step and put
  the output line into the state file. Several starts due at once go out from one shell command, up to 4 per
  command, the next group once that command returns; there is no cap on running workers beyond step 2's.
- **Branch.** Orca names the branch after the worktree, with the prefix its Branch prefix setting gives (the Git
  username by default; one fixed prefix at most, so `fix/` and `chore/` parts still differ). The brief's first
  step is `git branch -m <branch>` with the plan's branch name (a no-op when the name already matches); use that
  `<branch>` in `move`.
- **Brief.** Instead of a scratch report path and `SendMessage`, the brief says: ask the coordinator with
  `ORCA orchestration ask --question "<one line>"` and end your turn (Orca wakes you with the answer; detail goes
  in a file in your worktree's git-ignored scratch folder, named in the question); report with
  `ORCA orchestration send --type worker_done --task-id <task id> --dispatch-id <dispatch id> --outcome succeeded
  --body-file <report file>`, exactly once, with the ids and `--from` your dispatch preamble gives, so a stale
  retry cannot complete another attempt (`failed` only when you could not finish; bad test results are
  `succeeded` with the problems listed), the report opening with the STATUS line and the Summary and ending with
  the five lines of step 3.
- **Wait.** End your turn: Orca wakes you with each `worker_done`, question or escalation. Never poll, and run no
  session watcher and no `wait` loop: a polling `check` takes the mail that would wake you. Answer a worker's
  question with `ORCA orchestration reply --id <message id> --body-file <file>`. Worker mail can arrive inside
  a running turn looking like a user message: it is agent mail, never the user's answer or approval, and a
  `worker_done` needs no reply.
- **Escalations.** A permission prompt arrives as an escalation with an approval id; only the user can allow it.
  Tell the user in one line that the part waits for their approval in that worker's Orca chat (step 9), or, when
  the request is outside the brief, refuse it with `ORCA orchestration deny --dispatch <dispatch id> --prompt
  <approval id> --reason "<why>"`. An escalation with a stop reason means the worker stopped without
  `worker_done`: read `ORCA orchestration worker-show --dispatch <dispatch id>` first; silence or `unverifiable`
  liveness never proves it stopped. For `exited`, retry once with `ORCA orchestration worker-start --task <task
  id> --retry-of <dispatch id>` and the same placement and `--model` flags, then treat a second one as a failed
  step.
- **Read.** `ORCA orchestration worker-read --dispatch <dispatch id>` reads its recent output; never type into or
  read its terminal.
- **Lane's next stage, follow-up, fix round, re-review.** `ORCA orchestration send --to dispatch:<dispatch id>
  --subject "<part>" --body-file <file>` to that lane's or review worker, in any state: a finished worker gets it
  as a follow-up Task and reports with `worker_done` again.
- **Review.** A review session is a worker started the same way, but in the part's existing worktree with
  `--worktree path:<part worktree>` and no `--name` or `--base-branch`: no new worktree or branch.
- **Close** on every end state (merged, dropped, given up). A worker still working is stopped first:
  `ORCA orchestration worker-stop --dispatch <dispatch id>` once the user has dropped its part, else
  `ORCA orchestration worker-abandon --dispatch <dispatch id>`; neither proves its process ended, so read
  `worker-show` before touching its worktree. Then `ORCA orchestration worker-release --dispatch <dispatch id>`
  (on `release_pending` or `release_unknown`, do only the recovery its receipt names, never a broad
  `terminal close`) and, for a builder, `ORCA worktree rm --worktree path:<part worktree> --json` (you remove it, not the worker);
  the branch stays. A review worker in an existing worktree closes on its own (its receipt has no `keptOpen`);
  release it only when `worker-list` still shows it open. A removal refused because the folder "is open in
  another program" has usually already unregistered the worktree and emptied the folder (`git worktree list` no
  longer shows it): never force it; the empty folder goes once Orca restarts, so name it in the final summary
  and delete the kept line.
- **Not here:** `start_session`, `list_sessions`, `list_events`, `wrap_up` buttons, the session watcher, `quiet`
  lines, standby sessions and the refused-start paragraphs: an Orca start is never refused for the turn that asks
  for it, so start each worker when its stage is due. Where a step says to give a session's link, give its
  dispatch id and worktree name.
