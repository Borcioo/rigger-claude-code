# PowerShell details

- **Windows PowerShell 5.1** (`powershell.exe`) is still installed. Only if you end up in it:
  no `&&`/`||` (chain with `;` and `if ($?) { … }`), no ternary/`??`/`?.`, no
  `ConvertFrom-Json -AsHashtable`, `Set-Content`/`Out-File` default to ANSI/UTF-16 (pass
  `-Encoding utf8`), `2>&1` on a native exe raises `NativeCommandError` even on exit 0. Do not
  call `pwsh -Command "…"` from 5.1 (quotes get mangled); write a `.ps1` and run
  `pwsh -NoProfile -File script.ps1`.
- **`ConvertFrom-Json` turns ISO-8601 strings into `DateTime`**, and `ConvertTo-Json` writes one
  with an offset back in local time (`+00:00` in, `+02:00` out). Look at the raw text, or use
  `ConvertFrom-Json -DateKind String` (7.5+), before reporting a date-format bug in an API.
- **`@( @('a','b') )` flattens to two strings**, so a "list of pairs" loop with one pair iterates
  strings. Build a one-pair list as `,@('a','b')`, or make one replacement with the Edit tool.
- **An empty native argument is `''`, never `'""'`.** `ssh-keygen -N '""'` sets the passphrase to
  two quote characters. Run any command that may prompt (`ssh-add`, `ssh`, `git credential`)
  through `Start-Process … -PassThru` + `WaitForExit(<ms>)` so a prompt fails fast instead of
  hanging until the tool timeout.
- **Small traps:** `,` binds tighter than `+` (`@('a' + $nl + 'b', 'c')` is three strings);
  `[switch]$Flag` and `$flag` are one variable; `[math]::Min(30, 9.5)` returns 10 — cast `[double]`;
  `(a; b)` is a parse error (spike a shell shape before it enters a test table); under StrictMode an
  assert message that reads `$empty.Name` throws while being built — build it lazily.
- **`$files.Length` on an array is its count, not bytes:** sum sizes with `($files | Measure-Object Length -Sum).Sum`.
- **`Set-Content` at the end of a pipeline creates its file at once:** wait on a final marker line, never on the file's existence.
- **pwsh wraps exception text to the console width:** match a long error message after collapsing whitespace.
- In Windows PowerShell 5.1 `New-Item -ItemType SymbolicLink` needs elevation even in Developer Mode; `cmd /c mklink` works in both shells.

## Event log entries whose formatted Message is not enough

- For the raw record pipe `Get-WinEvent … -MaxEvents 3` into ` | ForEach-Object { $_.ToXml() }` instead (the localised Message drops fields the raw XML carries; compare at a precision where twin fields differ).
