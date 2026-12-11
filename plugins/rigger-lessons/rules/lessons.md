## Learn continuously, without being asked (hard rule)

- Signals: a review finding, a bug you caused, a test that could not fail, an extra fix round, a
  user correction or "why does this keep happening?" (a second occurrence), wasted time (slow
  test runs, idle waiting, rework), a wrong assumption in a plan.
- When it happens, scope it: `global`, `skill:<name>`, or `project:<name>` when only that project
  would hit it. A `project:` lesson is not an inbox entry: propose it in one line for that
  project's CLAUDE.md ("Pitfalls", created if missing) and add it after the user's OK. For the
  others:
  1. Search the inbox the lessons SessionStart line names, the rules files and the skill the lesson belongs to for the
     same class; a hit is a second occurrence (below). Find a skill's text under `plugins/cache/` in the config dir,
     or in its source repo when you have a clone.
  2. Main session: when step 1 found the class in the inbox, add this case's source_ref to that
     entry (and its signal_type, if stronger); otherwise append it to the
     inbox at once, in English, with the Edit tool (date · scope · project · what happened ·
     proposed rule · signal_type · source_ref · target · why, optional review date; low bar),
     tell the user in one line and put it into each later brief whose task it bears on
     (a lesson about a tool or step the brief does not use stays out).
     Subagent: put it in your report under "Lessons"; the main session
     appends it.
     `signal_type` is the evidence behind the signal, not its name: `user-correction`,
     `test-failure`, `review-finding`, or `agent-observation` for what only you saw (an extra fix
     round, wasted time, a wrong assumption nothing has tested yet). Each field is `key: value`; a
     hook refuses a new entry without them.
- Curation is on request. When the SessionStart line reports waiting proposals, or the inbox has
  grown, propose `/rigger-lessons:curate-lessons` in one line (only in a session the user drives;
  a session another session started never proposes or runs curation) and run it after the user's
  OK, at the end of the current task. That skill holds the review, the routing, where a `global`
  rule goes and when a rule may enter a rules file; one run reviews one slice of the inbox.
- Background batches are off by default. When the user sets `RIGGER_LESSONS_BATCH=1`, each batch
  calls `claude -p` on the user's plan or API credit (`plugins/rigger-lessons/README.md`: cost
  per batch).
- Second occurrence = process failure: a written rule was not enough. Propose a process guard
  the way Scope of changes says (if rigger-rules is installed), and record it. Measure its cost
  before proposing it (`rigger-lessons:curate-lessons`, Second occurrence).
