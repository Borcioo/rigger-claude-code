# Contributing to Rigger

Bug reports, rule proposals and pull requests are welcome. Open an issue first for anything larger
than a fix, so we can agree on the shape before you write it.

## Ground rules

- Everything under `plugins/` ships to other machines (macOS, Linux, Windows): no absolute paths,
  no personal, company or client names, no private hosts.
- A rule changes in its rules file (`plugins/<plugin>/rules/*.md`), never in a `CLAUDE.md`. A rule
  holds only what changes what the reader does. A new rules file is listed in its plugin's
  `rigger-module.json`. rigger-core's assembler prints every section; each section stays under 9,000
  bytes with LF endings (the hook text cap is 10,000 characters). The tests and
  `plugins/rigger-core/tools/assemble/assemble.py --check` enforce it.
- `bin/py.sh` exists once per plugin as byte-identical copies: change all of them in one commit.
- A dependency on a plugin of another marketplace is written `<plugin>@<marketplace>`, and the
  depending plugin's `marketplace.json` lists that marketplace in
  `allowCrossMarketplaceDependenciesOn`. Without it `claude plugin install` exits 0, skips the
  dependency, and the plugin does not load. Exit status proves nothing here: check the debug log
  (`dependency-unsatisfied`) or the doctor's `dependency` row.
- Every new test gets a red run: break the code it covers once and show the failing assertion.
- Run every `claude` command, including `claude plugin validate`, under a temporary
  `CLAUDE_CONFIG_DIR`, because it writes into the config directory. `CLAUDE.md` lists the other
  pitfalls of this repo; read it before your first test.

## Test

```
python -I scripts/run_tests.py
```

On Windows, also the Linux run under WSL (dash as `/bin/sh`, no `claude`):

```
wsl -d <distro> --cd <clone path as seen from WSL> -e python3 -I scripts/run_tests.py --no-claude
```

`--agent` prints only failures and totals and names a log with every file's whole output.
`--fix-round` runs only the files your change can affect (against the merge base with `main`), the
ones that failed first, and stops at the first failure; it never replaces the full suite. A change
to a rules file or a skill also runs `plugins/rigger-rules/tests/test_plugin_rules.py` and
`plugins/rigger-core/tools/drift-lint/tests/test_drift_lint.py`.

`python -I scripts/run_tests.py --changed-modules [--base REV]` is a fast local pre-check for a
change inside one module's folder: it runs that module's tests, its dependents', the tests that
read it and four repository-wide files, then the sweep. Exit 2 means a shared file changed, so only
the full gate says anything. A pull request whose every changed path lies in module folders may
take `python -I scripts/gate.py --changed-modules [--base REV]` as its gate; a release, and a
change with a shared path, take the full gate.

When a test starts reading another module's files (a path, a module name, a loop over `plugins/`),
add it to `tests/read_by.json`: `{"<test file, or a test folder ending in />": ["<module>", …] or
["*"]}`. `tests/test_read_by.py` fails on a read the map does not declare; a key that matches no
test file makes the mode exit 2. A `tests/test_*.py` file the map does not list reads every module.

A plugin that fills a slot ships its contract fixtures in `tests/contract/<slot>/` and names the
slot in `tests.contract` of its `rigger-module.json`. Each folder holds `pass*` files that must pass
and one `fail-<rule id>*` file for every rule of that slot's contract
(`plugins/rigger-core/tools/slot-check/slot_check.py` `RULES`), each failing on that rule alone.
`tests/test_module_contracts.py` runs every fixture through `slot_check.py`, and fails when a rule
has no `fail-` file. The `reviewer` fixtures live in the review module,
`plugins/rigger-review/tests/contract/reviewer/`; a new `slot_check.py reviewer` rule gets its
`fail-` file there.

## Website

`site/` is the Astro Starlight site that `.github/workflows/pages.yml` deploys to GitHub Pages. In
`site/`, run `npm ci`, then `npm run dev` (Node 22.23.4 or newer). The plugin pages come from each
`plugins/<plugin>/README.md` and the changelog page from `CHANGELOG.md`: `site/scripts/sync-docs.mjs`
generates them before `dev` and `build`, and fails on a relative link to a file that does not exist.
Edit those sources, never the generated pages; restart `npm run dev` to pick a change up.

## The gate

`scripts/gate.py` runs the suite, its planted control, the sweep and its control at once, then, on
Windows, the suite again under WSL, and writes a `status.txt` you read instead of rerunning:

```
python -I scripts/gate.py
```

Every input is optional. Without `--denylist` the sweep runs with `--no-denylist` and the status
says `denylist: none`. Without `claude` on PATH the suite runs with `--no-claude` (its
`claude plugin validate` test is skipped) and the status says so. On Windows the WSL leg needs
`wsl` and a distribution with `python3` (Ubuntu unless `--distro` names another); without `wsl` on
PATH it prints `SKIP wsl: wsl not on PATH`. Skipped legs are counted on the pass line.

| Flag | What it adds |
|---|---|
| `--denylist <file>` | the sweep also looks for each term of your own denylist (one case-insensitive regex per line, kept outside the repo) |
| `--release` | requires `--denylist`; plants one term of it and requires the sweep to find it exactly once |
| `--distro <name>` | the WSL distribution of the Linux leg (default `Ubuntu`) |
| `--out <folder>` | where the logs and `status.txt` go (default: a `gate` folder in the temp directory, named in the first line) |
| `--changed-modules [--base REV]` | the gate of a module-only change: the changed modules' tests (and their readers) in place of the suite, here and under WSL, from one changed-file list the host writes; not with `--release` |
| `--verify <status.txt>` | runs nothing; checks that the status file's pass line is about the current tree, names the mode (`full` or `changed-modules: <modules>`), and refuses a changed-modules result once the change holds a shared path or its recorded merge base is not the merge base of `--into <branch>` (default `main`) and HEAD |
| `--snapshot <ref>` | gates that commit in a detached worktree at `.claude/worktrees/gate-<short sha>` of the main checkout (git-ignored, not there yet; else refused), with the commit's own `gate.py` and the other flags, so an edit in any checkout cannot change the tree mid-run; prints the commit and tree first, removes the worktree afterwards (on a failure too); not with `--verify` |
| `--force` | runs the gate even when `status.txt` already holds a pass on this tree and request; not with `--verify`; `--snapshot` forwards it only to a commit whose `gate.py` defines the option |

The last line is `# gate passed, <seconds> s[, skipped N], tree <id>` or `# gate failed: <legs>`.
A line `request <key>` follows the notes: a sha256 of the legs, the notes, the denylist's bytes, the
Python version, the platform and where each tool a test needs is (`run_tests.SKIP_TOOLS`). When
`status.txt` is under 24 hours old, ends with a pass on the current tree and holds that same request,
the gate runs nothing, leaves the file as it is, prints
`# gate already passed on tree <id> <age> s ago (skipped <n>): <pass line> (rerun with --force)` and
exits 0. The key does not see what lies behind an unchanged path: the WSL distribution's contents, a
tool upgraded in place, or environment variables such as `RIGGER_*`, `CI` and `GITHUB_ACTIONS`; after
changing one of those, run with `--force`.

Every gate that runs its legs, and every refusal (`same-tree`), appends one line to
`<git common dir>/rigger-gate/gate-history.tsv` (without git: `gate-history.tsv` in the temp
`harness-tests` folder), shared by every worktree of the repository: time, root, tree, request,
outcome, `forced` or `-`, seconds. A gate that fails before its first leg (a changed list git cannot
give, an unreadable denylist) appends nothing. A history that cannot be written prints
`# history not written: <reason>` and changes nothing else.

## The sweep

```
python -I scripts/sweep.py --no-denylist
```

It must print `# files N, findings 0` with N > 0. It flags local paths (drive, home, WSL mount and
UNC forms), e-mail addresses, IPv4 addresses, tokens and private keys, hosts outside
`ALLOWED_DOMAINS`, binary files, files that are not UTF-8, denylisted terms, and `stale-allow` lines
in `scripts/sweep-allow.txt` that no longer suppress anything. A public documentation host you cite
gets an exact entry in `ALLOWED_DOMAINS`; an accepted exception is an exact `path<TAB>text` line in
`scripts/sweep-allow.txt`. The docstring of `scripts/sweep.py` has the details.

## Other tools

- `scripts/eval_suite_check.py --cases evals/CASES.md plugins/<plugin>` checks a plugin's `evals/`
  cases against `evals/CASES.md`; `scripts/eval_summary.py --plugin <name> --model <model>
  <aggregate-result.json>...` turns `claude plugin eval` results into a per-plugin table.
- `scripts/eval_stage.py plugins/<plugin> <scratch folder>` copies a plugin and the plugins it depends on
  into a scratch folder so an eval case's `plugins:` can load them; `eval_summary.py` refuses a result whose
  traces show a plugin that failed to load.
- `scripts/mutate_parse.py` is a library for mutation scripts: it reads a test run and says whether a
  mutant's run is red, green or invalid.
- `.claude/gates.json` opts this repo in to the shadow checks of `rigger-testing`: with
  `"commit": "shadow"` each `git commit` logs whether a passing check (the `checks` patterns) ran
  after the newest file it commits, and at Stop whether a closing claim rests on a check after the
  last edit; neither ever blocks. `scope_commit` and `scope_stop` name the files that count. The file lives
  at `.claude/gates.json` in the repository root; rigger-testing reads it, in
  `tools/test-evidence/commit_shadow.py` (the commit rule) and `tools/test-evidence/stop_shadow.py` (the
  Stop rule). Their rows go to rigger-testing's plugin data folder, where `tools/gate-lab/` reads them.
  See "Shadow gates" in `plugins/rigger-testing/tools/test-evidence/README.md`.

## Updating shellwise

`plugins/rigger-shellwise/pin.json` pins one shellwise release; the module downloads that release at
session start and trusts only the SHA-256 values committed there. A new release is a pin bump. Do it
on a branch, with a network connection:

1. **Download all assets** of the release (the archives, their `.sha256` files and `SHA256SUMS`) into a
   new empty folder, from `https://github.com/Borcioo/shellwise/releases/download/v<version>/<asset>`
   (the installer's `DEFAULT_BASE` has the same form). The pin takes five archives:
   `shellwise-v<version>-<target>.zip` for `x86_64-pc-windows-msvc` and
   `shellwise-v<version>-<target>.tar.gz` for `x86_64-unknown-linux-musl` and
   `aarch64-unknown-linux-musl` (the static builds: the `-gnu` one needs a recent glibc),
   `aarch64-apple-darwin` and `x86_64-apple-darwin`.
2. **The hash check.** Compute each archive's SHA-256 yourself and compare it with three sources: its
   `.sha256` file, its line in `SHA256SUMS` and the `digest` of
   `gh release view v<version> --repo Borcioo/shellwise --json assets`. All four values must agree for
   every archive; stop at the first mismatch. The `.sha256` of the Windows archive writes ` *<name>`:
   compare the first field only.
3. **Look inside each archive.** Each holds a top-level folder `shellwise-v<version>-<target>/` with
   `LICENSE`, `README.md`, `CHANGELOG.md` and the binary (`shellwise.exe` on Windows, `shellwise`
   elsewhere), and nothing else. The installer unpacks only that one binary member. Run the binary of
   your own system: `--version` must print `shellwise <version>`.
4. **Rules.** `explain <id>` must exit 0 for every id in `RULES` of
   `plugins/rigger-shellwise/tools/rule-checker/rule_checker.py`; list the release's rule ids
   (the `docs/rules/` folder of its tag) and add each new one, drop each removed one. Probe the
   rows of `docs/superpowers/spikes/phase-3b/shellwise-v0.1.1.md` (`check --shell <shell> --cwd <repo> --json`
   with your command on stdin) and record each row the new binary answers differently in the PR body. Compare the
   release's `examples/integration-config.toml` with `plugins/rigger-shellwise/shellwise.toml`: keep
   `gate_commands = ["safe-edit*", "safe_edit*"]`, and probe that no `config-*` finding appears with the
   file.
5. **Edit.** `pin.json`: `version`, the five asset names and the five `sha256` values. Then the files
   that repeat them: `VERSION` and `TABLE` in `plugins/rigger-shellwise/tests/test_pin.py`, `RULES` in
   `rule_checker.py` with its copy and the captured `check --json` replies in
   `tools/rule-checker/tests/test_rule_checker.py`, and the shellwise version named in the comment of
   `plugins/rigger-core/tools/slot-check/slot_check.py` when the deny reason changed.
6. **Test.**

   ```
   python -I plugins/rigger-shellwise/tests/test_pin.py
   python -I plugins/rigger-shellwise/tests/test_launcher.py
   python -I plugins/rigger-shellwise/tools/install/tests/test_shellwise_install.py
   python -I plugins/rigger-shellwise/tools/rule-checker/tests/test_rule_checker.py
   python -I scripts/run_tests.py --changed-modules
   ```

   The stub session cases of `plugins/rigger-core/tools/assemble/tests/test_stub_session.py` install a
   real pinned archive: give them the downloaded folder in `SHELLWISE_ASSETS` (they also need `claude` on PATH), and they check
   the archive against the new `pin.json`. Without it they skip.

## Pull requests

Branch off `main` (`feature/<slug>`, `fix/<slug>`, `chore/<slug>`), write commits as Conventional
Commits in English, and open a pull request to `main`. The description says why, and how you
checked it: the commands you ran and their last lines. A user-visible change adds a line under
`## [Unreleased]` in `CHANGELOG.md`. Pull requests are squash-merged; releases are tagged from
`main`.

## License

By contributing you agree that your contribution is licensed under the GNU General Public License
v3.0 or later, the license of this repository (`LICENSE`).
