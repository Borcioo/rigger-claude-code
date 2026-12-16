# rigger-shellwise

A pinned [shellwise](https://github.com/Borcioo/shellwise) binary as the `shell-guard` filler on
Windows, macOS and Linux. It checks Bash and PowerShell commands before they run and denies the ones
its rules name.

Install: `claude plugin install rigger-shellwise@rigger` (with the `rigger` marketplace added, as
rigger-core's README says). Nothing else to install: the binary comes with the first session. The module
fills rigger-core's `shell-guard` slot and fails closed (`failure_mode: closed`).

- `pin.json` holds the pinned release: the version and, per target, the archive name and its
  SHA-256. The module downloads that release and trusts only these committed hashes.
- `tools/install/shellwise_install.py` downloads the pinned archive at session start in a detached
  process, checks its hash and the binary's version, and places it under the plugin data folder.
  Until then the session start prints one line and commands run unguarded.
- The hooks cover Claude's shell calls (`PreToolUse`) and the commands a skill injects as it loads
  (`PreSkillShellCommand`). Claude Code before 2.1.332 ignores the second, so there a skill's own
  commands run unguarded. A refused one leaves its reason in the skill text and the skill still loads, and a
  warning on one that runs is not shown.
  From shellwise 0.3.0 on `# shellwise: allow` has no effect in an injected command, since the skill's
  author wrote it, not you. After an update the old binary, which accepts it, stays until 0.3.0 is installed.
- A command is refused when the hook passes its 15 s timeout, or the binary is there but is empty, exits with an
  error, crashes or fails to start. Needs Claude Code 2.1.295 or later; an older one runs the command.
- A command still runs unguarded when there is no binary to ask: none is downloaded yet, the file `current` names
  is gone or not executable (an antivirus quarantine, for example, with no notice until the next session start), or
  the launcher is missing. It also runs when the binary exits 0 with no reply or one that is not valid JSON, and on
  Windows when something kills the hook's own shell. The session start downloads a missing, empty or (on macOS and
  Linux) not executable binary again; a refused `shellwise_path` override is not replaced, and commands run unguarded.
- If the guard fails on every call, Claude has no shell. To run unguarded at once, delete `shellwise/current` in the
  plugin data folder (`~/.claude/plugins/data/rigger-shellwise-rigger/`); the next start, clear, resume or
  compaction can bring the same binary back. To switch it off for good, run
  `claude plugin disable rigger-shellwise@rigger` in your own terminal and start a new session.
- `bin/shellwise.sh` is the launcher of both hooks (Bash and PowerShell): it runs the binary named in
  `shellwise/current` as `hook claude-code --config shellwise.toml` and passes its reply through. With no
  binary yet it prints nothing and the command runs.
- `shellwise.toml` is the integration config the guard runs with: the release's example, with
  `gate_commands = ["safe-edit*", "safe_edit*"]`.
- `tools/rule-checker/rule_checker.py` answers `live:<rule>` lessons for rigger-lessons' lint through the
  binary's `check`.
- `SHELLWISE=off` in the environment switches the guard off for a session; the binary reads it, so a command
  whose hook times out or fails is still refused. A command that holds
  `# shellwise: allow` carries the marker that a danger finding's fix names. `shell_guard.shellwise_path` in your personal config
  replaces the downloaded binary (rigger-core's README).
- A gate started through a script host other than pwsh (`python -I scripts/gate.py | head`) is not matched by
  `gate-truncated-pipeline`.
- Bumping the pin: "Updating shellwise" in `CONTRIBUTING.md`.
- Licence: the downloaded shellwise binary keeps its own GPL-3.0 licence (its repository's `LICENSE`);
  this plugin's files, `shellwise.toml` included, are MIT like the rest of Rigger.
