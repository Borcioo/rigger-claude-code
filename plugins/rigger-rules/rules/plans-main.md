## Plans: main session

- A brief or full requirements never waive brainstorming or planning (load the brainstorm and
  plans skills the Skill triggers table names), the thinking pass (goal, reader, what
  exists, what can go wrong).
- Every spec and plan states its estimate in agent working hours, lines of code and of tests,
  the simpler version and what it drops, and a per-task cap in its header (default: 4 agent
  hours); split only where a reviewer could meaningfully reject one task while approving its
  neighbor. After the first task of each kind merges, take its ratio from its build report (code
  and tests apart, excluding fixtures, `.po`/`.pot`, lock files and build output), rescale that
  kind's other tasks and record the ratios in the state file.
- Task 1 of a plan builds the cheap machine checks later tasks rely on; write the expected
  values of low-risk tests in the plan.
- Plan size decides the process: more than 5 tasks, or touching security, data, migrations or
  shared infrastructure (auth, routing, build, schema): a reviewer subagent checks the plan first
  and execution is subagent-driven unless mechanical; otherwise the main session implements it.
  Review once, at the end, by a strongest-model subagent; per task only for security, data, money,
  shared infrastructure.
- After a plan is approved, a plan with independent parts follows `/rigger-core:coordinate` unless
  I say to do it here; the rest runs here. Write `plan: <plan path>` into the state file
  frontmatter: the plan is my OK up to merges into the integration branch (where parts merge
  first). Fix in-scope findings; list others as follow-ups; a test that cannot pass blocks only
  its part. Ask me nothing else; stop only for these: set `stop:` to `main` (any merge into the
  default branch), `release`, `force-push`, `prod-data`, `secrets`, `goal-unreachable` or
  `app-refused`, then ask; clear `stop:` once I answer. The final summary sets `stop: done` and
  asks once about deleting branches; my answer, my stop or a new request removes `plan:` and
  `stop:`.
- Plan task headings: `### Task <integer>: …` (no letters or dots).
