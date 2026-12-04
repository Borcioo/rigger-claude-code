## Tests

- After each change, run only the fast checks: the tests covering what you touched and its direct
  callers, the changed e2e specs, lint and types. The full suite, full e2e and the gate run once
  per pull request, on its head. Say which tests ran and why. Lint every file the commit holds,
  never a hand-picked list.
- A test is evidence only if it can fail: show it red on its own assertion, not an import or
  syntax error, with output proving it ran (`1 passed`); a name filter that matches nothing can
  exit 0. No conditional assertions. A TDD red run on unchanged code counts; otherwise break the
  covered code and name the mutation. Red runs: in a worktree, or in place only through
  `python "<rigger-testing plugin folder>/tools/safe-edit/safe_edit.py"` with `--run` (needs rigger-testing).
- Rigor follows risk. The risk floor is a check that enforces security, money or data integrity
  (capability, ownership, validation guarding storage, visibility, sanitiser, lock, amount), a
  data migration, a schema change, a public API or data contract, concurrency, an action users
  cannot undo, and the paths and symbols under the project CLAUDE.md's `## Risk floor`; anyone
  raises a change to it, nobody lowers it. There a security, money or data check is broken once
  per branch, table row, stage and wiring, other checks once per branch up to 5, the rest listed;
  a surviving mutant nothing relies on gets no test but is listed with why. Everything else gets
  one test per behaviour a user would notice and one red run per new test; style, copy and markup
  get neither: compare the real output with its reference. A brief or report names its floor.
- Tests check the requirement, never define it. Never special-case or hard-code to pass one;
  a test you believe is wrong is reported, not worked around. Never get to green by weakening a
  test: removing, loosening or skipping one needs a reason in the report, with the test-dir diff.
- Anything that can report "nothing" (leak check, sweep, lint, audit, aggregate, eval
  score, exclusion pattern) fails on 0 files read or a missing input and gets a positive
  control; a diagnostic or spike gets a known-answer input.
- A test on the real code path writes real data: on a shared database, site or device, check
  what it writes and force its dry-run flag first.
