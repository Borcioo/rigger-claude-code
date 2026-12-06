# Proof ledger: red runs that expire (experiment)

Status: stopped at step 0, 2026-12-06 (see "Result of step 0"). The maintainer delegated the choices;
every choice below is the author's call.

## Intent

The Tests rule asks for a red run on every risk-floor check: break the code, show the test fail. Today
that proof lives only in a report or a transcript. Once the covered code changes, nobody knows whether
the test still catches the break, and nothing asks for the red run again.

A proof ledger keeps one row per proof: the files it covers, their hash, the check command and the
mutation that made it fail. A tool, never the agent's hand, writes the row after it watched the check
pass clean and fail under the mutation. When the covered code changes, the row goes stale; `refresh`
replays the stored mutation, and a mutation that no longer applies or no longer fails is surfaced.

The idea is credited to the verify ledger of the 100x skill (MIT); nothing is copied from it.

## Goals

- A row exists only after the tool observed green without the mutation and red with it.
- `check` says, per row, whether the covered code changed since the proof (stale), or is missing.
- `refresh` re-proves stale rows from the stored mutation without a person, or says why it cannot.
- `check --floor` lists risk-floor files that no row covers.
- Measure on this repository whether the ledger pays for itself before anything enforces it.

## Non-goals

- No enforcement in this round: no hook, no gate failure, no rule change, no new plugin behaviour in
  user projects. The tool ships inside `rigger-testing` but nothing calls it outside this repository.
- No automatic mutation generator: mutations are the literal find/replace a red run already uses.
- No signing (HMAC) of rows: the agent that would forge a row can read any key.
- No model, cost or reviewer records.

## Anti-goals

- A ledger that is updated by hand to make `check` pass.
- A refresh that turns a row fresh without running the check.
- Work the agent must do on every PR for rows nobody reads.

## Design

Tool: `plugins/rigger-testing/tools/proof-ledger/proof_ledger.py`, Python stdlib only, next to
`safe_edit.py`, whose `--run` mode performs every red run (no second mutation engine).

Ledger: one JSON file, path passed with `--ledger` (this repository: `tests/proof-ledger.json`), a list
of rows sorted by `id`, written with LF and a trailing newline. Row:

| Field | Meaning |
|---|---|
| `id` | short kebab-case name, unique |
| `covers` | tracked file paths, repo-relative, forward slashes: the code under test (the mutated file is one of them) and every test file the check runs, so a weakened test also turns the row stale |
| `covers_sha256` | hash over the covered files: for each path in sorted order, the path, a NUL, the file's bytes with CRLF turned to LF, a NUL |
| `check` | the command, run from the repository root through safe_edit's platform shell (pwsh on Windows, sh elsewhere), so it must be shell-neutral: `python -I <path> …` with no quotes, pipes or globs |
| `expect_ran` | regex a line of the check's output must match (safe_edit's `--expect-ran`) |
| `mutation` | `path`, `find`, `replace`, `count` |
| `green` | exit code 0 and the time it was observed |
| `red` | safe_edit's exit code (0 = red as expected), the check's exit code it printed, a SHA-256 of the captured output, the time |

Commands (exit 0 success, 1 tool failure, 2 refused):

- `record --ledger L --id ID --covers P [--covers P …] --check CMD --expect-ran RE --mutate-path P
  --find F --replace R [--count N]`: refuses when the mutated file is not in `covers`, `covers` holds
  no file other than the mutated one (the test must be covered too), a covered path
  is not a tracked file, or the id exists (`--replace-row` overwrites). Runs the check clean (must exit
  0 and match `expect_ran`), then safe_edit `--run` with the mutation (must report red), then writes
  the row. Any other outcome writes nothing and prints why.
- `check --ledger L [--floor CLAUDE.md] [--strict]`: per row `fresh`, `stale` (hash differs) or
  `missing` (a covered file is gone); with `--floor`, every tracked file the `## Risk floor` patterns
  match that no row covers is listed as `uncovered`. Last line:
  `proof-ledger: N rows, F fresh, S stale, M missing, U uncovered`. Exit 0 unless `--strict` and any
  row is stale or missing.
- `refresh --ledger L [--id ID]`: for each stale row (or the named one) runs the same green and red
  steps from the stored fields; on success rewrites hash and times. On failure keeps the row stale and
  names the reason: `mutation gone` (find no longer matches `count` times), `not red` (the check
  passed with the mutation: the test stopped catching it), `no evidence`, `green failed`.
- `cover --ledger L PATH`: the rows covering PATH, or `NO PROOF`.

Floor patterns are read the way `tests/test_risk_floor.py` reads them (trailing `/` covers a folder,
`*` one segment); the shared parsing moves to one helper both use, or the tool reimplements it with a
test that compares both on the real CLAUDE.md (builder's call).

## The experiment

0. **History replay (spike, before the build).** A throwaway script in a scratch folder outside the
   repo: pick 3–5 risk-floor checks, write their rows by hand at an old commit (about 70 PRs back),
   then walk every later commit on `main` that touches a covered file and, at each, replay the stored
   mutation with safe_edit in a detached worktree. Count stale events, `mutation gone`, `not red`, and
   minutes per replay. Read each `not red` and `mutation gone` by hand: was coverage really lost, or
   did the code just move? This answers "does it make sense" in hours, from data we already have.
1. Only if the replay found at least one real loss of coverage: build the tool and seed rows for five
   risk-floor checks with existing tests (builder picks; candidates: weak-test guard, side-session
   turn guard, context-guard `safe_to_compact`, slot-check reviewer rule, report-gate status line).
2. CI (`.github/workflows/test.yml`) runs `check --floor CLAUDE.md` and `refresh` on a scratch copy as
   an informational step that never fails the job and writes its counts to the job summary. Nothing is
   asked of the session on each PR.
3. After ten PRs that touch a covered file, or three weeks, read the CI summaries.

Decision rule: keep and enforce (`--strict` in the gate, the tool on the risk floor, a later design for
user projects) only if replay or CI found real losses of coverage (a `not red`, or a `mutation gone`
that hid one) and a refresh costs under a minute. Refreshes that merely succeed prove nothing. If the
replay finds no real loss, stop at step 0 and record why in this file.

## Result of step 0 (2026-12-06): stop

The history replay found no real loss of coverage, so the tool is not built.

- Six rows on risk-floor checks (coord_state `merged` OK, weak-test guard reason length, review-scope
  lockfile skip, slot-check skipped tests, sweep personal e-mail, side-session guard deny), each one
  literal mutation that flips the decision.
- 33 replays at every later commit that touched the covered files: all red. The only event was a
  mutation that matched twice after a later commit copied the same line (49602ea); a longer find text
  was red at every commit. Pre-existence cases (the rule not written yet) were read and excluded.
- Known-answer controls on main gave the expected labels (red, not red, gone, failed clean run).
- A refresh costs 2–24 s per row (one outlier 190 s on an old, unsplit test file), so cost was not the
  problem; value was.
- Limits: the whole history is 71 commits, each row saw 2–8 touching commits, five of six mutations
  were chosen on today's code, and each is a gross flip. A ledger may still pay off later, with a
  longer history or subtler mutations; rerun this replay before reopening the design.

Taken from the replay into future work: a refresh needs a "count changed" outcome apart from "gone";
rows must cover imported modules too, not only the code and its test file.

## Approaches considered

| Approach | Trade-off | Verdict |
|---|---|---|
| Tool-run rows with stored mutation and replay (above) | more code; evidence cannot be hand-typed; stale rows heal themselves | chosen |
| Hash check only, rows written by hand | ~100 lines; the evidence is whatever the agent types, the 100x weakness | rejected |
| Shipped feature with a commit hook in every project now | reaches users at once; costs every project work before we know it pays | later, if the experiment passes |

## Constraints

- Windows, macOS and Linux; Git Bash quirks from CLAUDE.md apply to tests that start shells.
- Output parsing normalises CRLF.
- No absolute paths or names in anything under `plugins/`.

## Estimate

Step 0 (replay spike): about 2 agent hours, ~150 lines of throwaway script, no tests, nothing
committed but the result in this file.
Steps 1–2, only if step 0 passes: about 5 agent hours, ~300 lines of code, ~350 lines of tests, five
seed rows and one CI step.
The simpler version (hash check only, rows by hand) is ~100 + 120 lines and drops tool-run evidence and
replay.

## Left to the builder

Exact CLI help text, how the shared floor-pattern parser is placed, which five checks seed the ledger,
the output digest format.
