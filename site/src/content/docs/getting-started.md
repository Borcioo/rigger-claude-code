---
title: Getting started
description: Install Rigger, set it up once, keep it updated and remove it.
---

## Before you start

- Claude Code with plugin support.
- `git`, `sh` and Python 3.9 or newer. Without Python a hook that needs it does nothing, so its
  guard lets everything through.
- On Windows, install Git for Windows, which brings `sh`. Claude Code must find its Git Bash: at
  `CLAUDE_CODE_GIT_BASH_PATH`, in `Program Files\Git\bin` (or `Program Files (x86)\Git\bin`) on the
  C drive, or two folders above the `git` on your PATH. Otherwise every Rigger hook fails.
- The side panel (`rigger-panel`) needs a Claude Code build with function-hook plugins and a surface
  that docks panes. Its issues list needs `gh`, logged in, in a repository with a GitHub `origin`.

`/rigger-core:doctor` checks all of this after the install.

## Install

Add the marketplace and install the recommended plugins. "Recommended" is only this list: nothing is
installed for you.

```sh
claude plugin marketplace add Borcioo/rigger-claude-code
claude plugin install rigger-core@rigger
claude plugin install rigger-rules@rigger
claude plugin install rigger-lessons@rigger
claude plugin install rigger-shellwise@rigger
claude plugin install rigger-testing@rigger
claude plugin install rigger-review@rigger
```

Add any of these if you want them:

| Plugin | For |
|---|---|
| [`rigger-talk`](/rigger-claude-code/plugins/rigger-talk/) | rules for how replies are written: language, length, order |
| [`rigger-platform`](/rigger-claude-code/plugins/rigger-platform/) | native Windows |
| [`rigger-wp`](/rigger-claude-code/plugins/rigger-wp/) | WordPress development |
| [`rigger-panel`](/rigger-claude-code/plugins/rigger-panel/) | the side panel |

```sh
claude plugin install rigger-talk@rigger
claude plugin install rigger-platform@rigger
claude plugin install rigger-wp@rigger
claude plugin install rigger-panel@rigger
```

Every rules plugin needs `rigger-core`. Plugins are installed for your user; add `--scope project`
or `--scope local` to limit one to a repository.

Restart Claude Code (or run `/reload-plugins`) and check with `claude plugin list`.

## Set up once

In Claude Code, run:

```text
/rigger-core:harness-setup
```

It runs the doctor, then offers to add the Compact Instructions section to your user `CLAUDE.md`
and, if you agree, to set `autoCompactWindow`. It shows each change first and writes nothing without
your agreement. The compaction guards also work without that setting.

In a project, `/rigger-core:environments` fills `.claude/environments.json` from what the repository
already says.

## Update

```sh
claude plugin marketplace update rigger
claude plugin update rigger-core@rigger
```

Run `update` once for each plugin you installed, then restart Claude Code. A changed rule or hook
reaches a session only after both. Releases are listed in the
[Changelog](/rigger-claude-code/changelog/).

Auto-update is off until you turn it on in your user `settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "rigger": {
      "source": { "source": "github", "repo": "Borcioo/rigger-claude-code" },
      "autoUpdate": true
    }
  }
}
```

Claude Code then checks once per session, at a random moment in its first 10 minutes, and the new
version applies from the next session. If you set `DISABLE_AUTOUPDATER=1`, also set
`FORCE_AUTOUPDATE_PLUGINS=1`, or the check is skipped.

## Turn off or uninstall

To drop one part, disable its plugin. `claude plugin enable` brings it back, and `--scope local`
turns it off for one repository only.

```sh
claude plugin disable rigger-rules@rigger
```

The same command works for any other plugin. Disable or uninstall every plugin that depends on
`rigger-core` before `rigger-core` itself: Claude Code only warns, and those plugins then fail to
load. The panel does not depend on it.

```sh
claude plugin uninstall rigger-wp@rigger
claude plugin marketplace remove rigger
```

Uninstall the plugins before you remove the marketplace. `--keep-data` keeps a plugin's data folder.
