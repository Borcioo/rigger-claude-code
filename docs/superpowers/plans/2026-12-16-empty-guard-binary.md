# Empty guard binary (re-plan of the shellwise timeout fix)

**Why a plan:** the second review of `fix/shellwise-timeout` found an Important gap after the one fix round.

**Problem:** the shell runs a 0-byte executable as an empty script with status 0. The hook then reads as "allow", so
`onFailure` never applies, and the installer reports `ready`, so the file is never replaced. On POSIX a binary
without its exec bit is not replaced either.

**Decision:** a file that is there but cannot guard refuses; only no file at all runs unguarded, as today.

| Case | Launcher | Next session start |
|---|---|---|
| no `current`, or the file is gone | command runs (unchanged) | downloads, says "commands run unguarded" |
| empty file | refuses, names the file on stderr | downloads, says commands are refused until then |
| POSIX, not executable | command runs (unchanged) | downloads (new), says "commands run unguarded" |

**Rejected:** deleting the empty file at session start. It would reopen the guard during the download and could race
another session that just placed a good binary.

**Not covered:** Windows, where the hook's own outer shell is killed; no text in the hook can report that. README only.

### Task 1: Launcher, installer, texts

- [ ] `bin/shellwise.sh`: an empty binary prints one line to stderr and exits 1.
- [ ] `shellwise_install.py`: `resolve()` is `ready` only for a file that is not empty and, on POSIX, executable; the
      notice for an empty file says commands are refused.
- [ ] Tests, each red without its check: launcher in both shells, a stub session per hook entry, the installer's
      empty and not-executable files, the notice text.
- [ ] README lists the killed hook shell; `shellwise.toml` no longer calls 5 s the host's timeout.

- [ ] Review follow-up: the launcher tests for an empty file before the exec bit, so it and the notice agree; the
      fixture of `scripts/hook_latency.py` gets the exec bit the installer sets.

**Left open:** `assemble.py`'s slot report still shows an empty binary as ready until the next session start.

**Estimate:** 1 hour, 15 lines of code, 35 of tests. **Simpler version:** README text only; it leaves the gap open.
