# Git Bash (MSYS2) failure modes

When a Bash command fails oddly, suspect these first and switch to PowerShell rather than fight:

- **`$'\r': command not found`** — CRLF line endings in the script or heredoc.
- **Path mangling** — an argument starting with `/` is rewritten to a Windows path
  (`--path=/api/v1` → `<Git install folder>/api/v1`). Use `MSYS_NO_PATHCONV=1 cmd …` or `//api/v1`.
- **Backslashes eaten** — `src\app\x` loses its separators. Use forward slashes.
- **Nested quotes / `;` in compound commands** re-parsed across the Windows→MSYS boundary →
  nonsensical "unexpected token" errors.
- **Interactive/TTY tools hang** instead of failing.
- **Start Git's shell as `bin\sh.exe` / `bin\bash.exe`, never `usr\bin\*`** (no `/usr/bin` on PATH:
  exit 127 in 30 ms looks like a fast pass — benchmarks print each call's exit code). `bin\bash.exe`
  prepends its own folders, so a stub `git` on PATH loses to the real one: stub with a shell
  function, and read the control before the results.
