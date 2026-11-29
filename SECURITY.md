# Security

## Supported versions

Only the latest release on `main` is supported.

## What Rigger protects against

Rigger's guards and rules guard against the careless mistakes of an agent that means well. They are
not a security boundary: an agent or a command that sets out to get past them can, and several
guards fail open by design (without Python, the Python hooks do nothing). That is not treated as a
vulnerability. Do not rely on Rigger to contain untrusted code or an untrusted agent.

A guard that blocks good work, or lets a careless mistake pass, is an ordinary bug: open a public
issue.

## What to report privately

- a Rigger hook, tool or panel itself doing harm: writing or deleting files, running a command or
  sending data that its documentation does not describe;
- a way for content Rigger reads (a repository, a transcript, a session note) to make a hook or
  tool run commands or reveal data;
- a problem in how `rigger-shellwise` downloads and checks its pinned binary, or in this
  repository's workflows.

Report these through GitHub's private vulnerability reporting on this repository (Security →
Report a vulnerability). Please include the plugin, the version (the release tag or commit), the
operating system and the steps to reproduce. A problem in the `shellwise` binary itself goes to the
shellwise repository the same way.
