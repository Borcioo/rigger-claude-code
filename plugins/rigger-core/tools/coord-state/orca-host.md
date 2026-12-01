# Coordinate in the Orca app (`host orca`)

Read by `/rigger-core:coordinate` when `host` prints `orca`. The Claude desktop app's session tools do not exist
here; each step of the command that names one uses the matching item below instead. A part's session is an Orca
worker: a Claude session in its own Orca worktree, with the same Claude config as this one. `ORCA` is the executable
in `ORCA_CLI_COMMAND` (on Windows `orca.exe`, never `orca.cmd`); `<prefix>` is the coord_state.py call prefix from
step 1 of the command. Before the first start, load the version-matched guide once: `ORCA skills get orchestration`.

- **After compaction.** Write `host orca: read orca-host.md again before the next session step` into the state
  file's `## Keep verbatim` when you start the first part.
- **Multiline text** (briefs, follow-ups) goes into a file in the scratch folder with the Write tool and through
  `--spec-file` or `--body-file`; never a heredoc or here-string.
- **Start.** Save the brief, then `ORCA orchestration worker-start --environment local --spec-file <brief file>
  --task-title <plan slug>-<part> --worktree new-child --name <part> --agent claude --model <model> --json`. Orca
  creates the worktree and its branch; do not create them yourself. The start counts only with `"ok":true` and a
  `dispatchId`; record `<dispatch id>: <part>, <worktree path>` under `## Side sessions kept`, then
  `move <part> started --session <dispatch id> --branch <branch>`. A failed `worker-start` is never rerun on your
  own or with a new id: read its `failedStage` and do only what its output says, else stop that step and put the
  output line into the state file. Start up to 4 workers at once; the rest as those report.
- **Branch.** Orca names the branch after the worktree, with a user prefix, not `feature/`. The brief's first step
  is `git branch -m <branch>` with the plan's branch name; use that `<branch>` in `move`.
- **Mode.** A worker runs in the mode the user's Orca settings give new agents and cannot see it; a brief never
  relies on a permission prompt reaching you.
- **Brief.** Instead of a scratch report path and `SendMessage`, the brief says: ask the coordinator with
  `ORCA orchestration ask` and end your turn (Orca wakes you with the answer); report with `worker_done`, whose
  text opens with the STATUS line and the Summary and ends with the five lines of step 3; save a longer report in
  your worktree's git-ignored scratch folder and name its path there.
- **Wait.** End your turn: Orca wakes you with each `worker_done`, question or escalation. Never poll, and run no
  session watcher and no `wait` loop: a polling `check` takes the mail that would wake you. Answer a worker's
  question with `ORCA orchestration reply --id <message id> --body-file <file>`. An escalation with a stop reason
  means the worker stopped without `worker_done`: read `ORCA orchestration worker-show --dispatch <dispatch id>`
  first; silence or `unverifiable` liveness never proves it stopped.
- **Read.** `ORCA orchestration worker-read --dispatch <dispatch id>` reads its recent output; never type into or
  read its terminal.
- **Follow-up, fix round, re-review.** `ORCA orchestration send --to dispatch:<dispatch id> --subject "<part>"
  --body-file <file>`, in any state: a finished worker gets it as a follow-up Task and reports with
  `worker_done` again.
- **Review.** A review session is a worker started the same way, but in the part's existing worktree with
  `--worktree path:<part worktree>` and no `--name`: no new worktree or branch.
- **Close** on every end state (merged, dropped, given up): `ORCA orchestration worker-release --dispatch
  <dispatch id>`, then, for a builder, `ORCA worktree rm --worktree path:<part worktree> --json`; the branch stays.
  A review worker gets `worker-release` only. A removal refused because the folder "is open in another program"
  is retried at the next close or the final summary, never forced; delete the kept line once it is gone. After
  compaction or a restart, compare the kept lines with `ORCA orchestration worker-list --environment local --json`
  and close any orphan.
- **Not here:** `start_session`, `list_sessions`, `list_events`, `wrap_up` buttons, the session watcher, `quiet`
  lines, standby sessions and the refused-start paragraphs: an Orca start is never refused for the turn that asks
  for it, so start each worker when its stage is due. Where a step says to give a session's link, give its
  dispatch id and worktree name.
