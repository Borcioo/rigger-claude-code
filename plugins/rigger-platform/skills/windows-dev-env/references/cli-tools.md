# Command-line tools on Windows

Also on PATH in both shells where installed (winget):
- **yq** (`MikeFarah.yq`): jq syntax for YAML (workflows, frontmatter, `pnpm-workspace.yaml`):
  `yq -r '[.jobs[].steps[] | select(.uses) | .uses] | unique | join(", ")' .github/workflows/ci.yml`.
- **actionlint** (`rhysd.actionlint`): run `actionlint -no-color` in a repo before committing a
  workflow change. It checks syntax, keys, `${{ }}` expressions and runs shellcheck on `run:`
  scripts, but checks an action's inputs only for versions in its own data: silence on a new major
  is not a pass.
- **shellcheck** (`koalaman.shellcheck`): `shellcheck -f gcc script.sh` for bash hooks and
  helper scripts; variables set through `eval` show up as SC2154 false positives.

Where Python is the Microsoft Store build (MSIX), its writes under `%LOCALAPPDATA%\<folder>` and
`%APPDATA%` land in `Packages\PythonSoftwareFoundation.Python.<version>_…\LocalCache\` instead, where
other programs do not see them. `AppData\Local\Temp` (the Claude scratchpad) and programs Python
starts are not redirected. Files Python shares with another program, and
headless browser profiles (`--user-data-dir`), go in `<scratch root>\<task>`; after a Python write that
another program reads, `Test-Path` it from PowerShell once.

## Coreutils in PowerShell

`Microsoft.Coreutils` (winget) puts `grep`, `head`, `tail` and other GNU-style tools in
`%ProgramFiles%\coreutils\bin` (on PATH; a new terminal/session is needed to see it). They work
in pipelines from PowerShell (`... | grep -n x`). The shell guard still denies such a command (`ps-unix-command`); end the command with `# shellwise: allow` when you mean it. **Not included: `sed`** — use
`-replace` / `rg -r` instead. **Aliases win:** `ls`, `cat`, `rm`, `cp`, `mv` still resolve to
PowerShell cmdlets (`Get-ChildItem`…); call `ls.exe` / `cat.exe` when you need GNU flags.
For searching code prefer `rg` (where installed) or the Grep tool.
