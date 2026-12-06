<p align="center">
  <img src="assets/rigger-logo.webp" alt="Claude Code Rigger logo" width="560">
</p>

<p align="center">
  <a href="https://github.com/Borcioo/rigger-claude-code/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Borcioo/rigger-claude-code"></a>
  <a href="https://github.com/Borcioo/rigger-claude-code/actions/workflows/test.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/Borcioo/rigger-claude-code/test.yml?label=tests"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/github/license/Borcioo/rigger-claude-code"></a>
  <a href="https://github.com/Borcioo/rigger-claude-code/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/Borcioo/rigger-claude-code?style=flat"></a>
  <a href="https://borcioo.github.io/rigger-claude-code/"><img alt="Website" src="https://img.shields.io/badge/docs-website-blue"></a>
</p>

# Rigger

**A working harness for Claude Code: rules it follows, mistakes it stops repeating, sessions that
finish what they start.**

If you use Claude Code a lot, you know these moments:

- "Done, all tests pass", and the tests never ran.
- You correct the same mistake for the third time this week.
- A long session compacts and forgets what it was doing.
- A session ends its turn "waiting" while its own build is still running.

Rigger turns those corrections into plugins you install once:

- **It stops repeating mistakes.** A correction becomes a lesson, and repeats become rules every
  later session and subagent gets.
- **"Done" means done.** Rules and guards for verifying before claiming success, tests that can
  fail, and keeping to scope.
- **Long sessions survive compaction.** A state file keeps the plan; automatic compaction waits until
  it is safe, then the session continues from its next step.
- **A shell guard** checks every Bash and PowerShell command before it runs.
- **Parallel plans:** one command runs an approved plan across sessions in their own worktrees, with
  review and a test gate before merge.
- **A side panel** with context, cost, weekly limit, GitHub issues, and an inbox of what your other
  sessions wait on.

```
claude plugin marketplace add Borcioo/rigger-claude-code
claude plugin install rigger-core@rigger
```

Then add the plugins you want ([Install](#install)). Everything is plain Markdown, POSIX `sh` and
Python hooks: read a rules file before you install it, and remove any plugin with one command.

**Website, docs and interactive diagrams:** <https://borcioo.github.io/rigger-claude-code/>

> If Rigger saves you a correction or two, a star helps other Claude Code users find it.

> Rigger is an independent community project. It is not affiliated with, endorsed by or
> sponsored by Anthropic. Claude and Claude Code are trademarks of Anthropic, PBC.

## What is in it

Rigger is a Claude Code plugin marketplace with ten plugins: working rules (verification, tests,
scope, git) injected at session start and into every subagent, a lessons inbox that turns mistakes
into rules, portable skills and agents, context and compaction guards, a side panel, and opt-in packs
for native Windows and WordPress development. Install the plugins you want; every plugin that holds
rules (`rigger-rules`, `rigger-lessons`, `rigger-talk`, `rigger-platform`, `rigger-wp`) requires
`rigger-core`.

## Plugins

| Plugin | Install | Adds | Depends on |
|---|---|---|---|
| `rigger-core` | default | skills (git-workflow, orchestrating-subagents, stack-tooling, e2e-playwright-speed, web-ui-traps), agents (mapper, implementer, worker), context-guard and compact-guard hooks, the turn guard (holds a turn a person did not start while the session's own background work runs), the side-session guard (desktop app), the session watcher, token-audit, variant-run, drift-lint, `harness_start`, `/rigger-core:doctor`, `/rigger-core:harness-setup`, `/rigger-core:coordinate`, `/rigger-core:environments`, the state-file rule (main session) | none |
| `rigger-rules` | default | the working rules, injected at session start and into subagents, plus every `*.md` file of your own `rules.d` folder | `rigger-core` |
| `rigger-lessons` | default | lessons inbox count at session start, the capture rule, the `curate-lessons` skill, a lint for lessons, and opt-in background curation batches | `rigger-core` |
| `rigger-talk` | opt-in | reply-format rules (language, length, report order) for the main session, configured through `userConfig` | `rigger-core` |
| `rigger-platform` | opt-in, native Windows only | the Windows shell rule, skills windows-dev-env, php-herd-tooling, node-versions | `rigger-core` |
| `rigger-shellwise` | default | a pinned shellwise binary as the shell guard (checks Bash and PowerShell commands before they run), on Windows, macOS and Linux | `rigger-core` |
| `rigger-testing` | default | the `testing` skill, the commit-time weak-test guard, `safe_edit.py` (in-place red runs) and the test-evidence and gate-lab tools | `rigger-core` |
| `rigger-review` | default | the reviewer agent and the `review` skill: every changed file covered, per-language checklists, per-path review rules, and a closing JSON that rigger-core checks | `rigger-core` |
| `rigger-wp` | opt-in, for WordPress developers | the `rigger-wp-traps` skill, the rule that says when to load it, the `wp-outbound-block` template, and the upstream WordPress agent skills behind `wordpress-router` | `rigger-core` |
| `rigger-panel` | opt-in | the `/harness` command and five panes beside the chat: Rigger (the session's context, cost and limits, harness state), Issues (your open GitHub issues in this repository, read-only, through `gh`), Plan (the task list), Environments (the project's `.claude/environments.json`) and Inbox (what other sessions on this machine wait on); tabs a module declares in its `rigger-module.json`; each tab but Rigger switched on or off per project | none to run; the Rigger pane's version and Compaction rows read `rigger-core` files and its Lessons row reads the `rigger-lessons` inbox (a `?` without them) |

"Default" means this README recommends it; nothing is installed for you. Each plugin has its own
`plugins/<plugin>/README.md`.

## Requirements

- Claude Code with plugin support.
- `git`, `sh` and Python 3.9 or newer for the Python hooks. A hook that needs Python exits 0 without
  it, so the guards fail open.
- On Windows, `sh` comes from Git for Windows, and Claude Code must find its Git Bash: at
  `CLAUDE_CODE_GIT_BASH_PATH`, in `Program Files\Git\bin` (or `Program Files (x86)\Git\bin`) on the
  C drive, or two folders above the `git` on PATH. Otherwise it runs every hook in PowerShell, where
  every Rigger hook fails.
- `rigger-panel` needs a Claude Code build with function-hook plugins and a surface that docks
  panes; its issues list needs `gh`, logged in, in a repo with a GitHub `origin`; a module tab needs
  the MCP server or command its module names.

`/rigger-core:doctor` checks all of this.

## Install

```
claude plugin marketplace add Borcioo/rigger-claude-code
claude plugin install rigger-core@rigger
claude plugin install rigger-rules@rigger
claude plugin install rigger-lessons@rigger
claude plugin install rigger-shellwise@rigger
claude plugin install rigger-testing@rigger
claude plugin install rigger-review@rigger
```

Opt-in plugins install the same way:

```
claude plugin install rigger-talk@rigger
claude plugin install rigger-platform@rigger
claude plugin install rigger-wp@rigger
claude plugin install rigger-panel@rigger
```

Plugins install at user scope; add `--scope project` or `--scope local` to limit one to a repo.
Restart Claude Code (or run `/reload-plugins`), then check with `claude plugin list`. Then run once:

```
/rigger-core:harness-setup
```

It runs `/rigger-core:doctor` first, then offers to write the Compact Instructions section into
your user `CLAUDE.md` (Claude Code reads Compact Instructions only from `CLAUDE.md`, so a plugin
cannot supply them) and, if you agree, the `autoCompactWindow` setting. It shows
each change first and writes nothing without your agreement. The compaction guards also work
without the setting, with Claude Code's default window.

In a project, `/rigger-core:environments` fills `.claude/environments.json` from what the repo
already says. For a large approved plan, `/rigger-core:coordinate <plan file>` runs it through
separate sessions.

### Installing with an agent

An agent asked to install Rigger from a link can do it in one go:

1. Check, reading only: the OS, `claude --version`, `git`, Python 3.9+ (`python3 --version`, on
   Windows `py -3 --version`), and on native Windows Git Bash where Claude Code finds it. Name what
   is missing and how to get it; install nothing without the user's yes.
2. Ask once what to leave out (`rigger-talk`, `rigger-wp`, `rigger-panel`, the separate
   `superpowers` plugin, plugin auto-update). `rigger-core`, `rigger-rules`, `rigger-lessons`,
   `rigger-shellwise` (the shell guard), `rigger-testing` (the commit and Stop shadows) and `rigger-review`
   are always installed; `rigger-platform` goes on native Windows and never elsewhere.
3. Install what is kept with the commands above. Superpowers, unless left out:
   `claude plugin marketplace add obra/superpowers-marketplace`, then
   `claude plugin install superpowers@superpowers-marketplace`.
4. On native Windows set `CLAUDE_CODE_USE_POWERSHELL_TOOL` to `1` under `env` in the user
   `settings.json`, keeping what is there.
5. Check `claude plugin list`, then tell the user to restart Claude Code and run
   `/rigger-core:harness-setup`.

## Your own rules

`rigger-rules` prints, after its own rules, every `*.md` file in
`${CLAUDE_CONFIG_DIR:-~/.claude}/rigger/rules.d/`, sorted by name: at session start, and into
subagents too unless the name ends in `-main.md`. A missing folder prints nothing. Output stops
before the hook's size cap and names the files it left out. `rigger-lessons` writes the lessons you
mark as global into `rules.d/lessons.md`. Your files live in your config directory, so plugin
updates never touch them.

## What is optional

"Depends on" in the table is the only hard requirement. A plugin from another marketplace that
depends on a Rigger plugin writes the dependency as `rigger-core@rigger`, and its own
`marketplace.json` lists `"rigger"` in `allowCrossMarketplaceDependenciesOn`. Without that entry
`claude plugin install` exits 0 but skips the dependency, and the plugin does not load (the debug log
says `dependency-unsatisfied`). `/rigger-core:doctor` shows a `dependency` row for each enabled
plugin's dependency. The rest works without the other plugin; text that names it then points at
nothing:

- **Sibling plugins.** A rule or skill that names a skill of another plugin (`rigger-core:<skill>`,
  `rigger-platform:<skill>`, the `safe_edit.py` of `rigger-testing`) works only when that plugin is
  installed and enabled.
- **Superpowers.** A separate plugin, not required. It fills the four `process` slots (brainstorm,
  plans, TDD, debugging); without it those slots are empty and the Skill triggers table drops their
  entries. Other text that names it (`/rigger-core:coordinate`, a few rule and skill sentences, the question format of `rigger-talk`)
  applies only if it is installed.
- **Lessons curation batches.** Off by default. With `RIGGER_LESSONS_BATCH=1` in the environment,
  `rigger-lessons` curates the inbox in the background with up to two `claude -p` runs per batch, billed
  to your plan usage or API credit (capped at $2 + $3 a batch, typically about $0.5).
  `plugins/rigger-lessons/README.md` has the details.
- **`HARNESS_LESSONS_ARCHIVE`.** Points at an optional folder of archived cases, one file per case
  (layout: `plugins/rigger-lessons/templates/archive/README.md`). `curate-lessons` writes applied
  lessons there, and the verify rule searches it for an error text before debugging. Unset, both
  steps are skipped.
- **PowerShell tool.** `rigger-platform` assumes Claude Code has a PowerShell tool;
  `CLAUDE_CODE_USE_POWERSHELL_TOOL=1` adds it. Without it the "default shell" rule names a tool
  that does not exist, and the model uses Bash; the Bash guard still runs.

## Cost

Context added by the rules hooks with all ten plugins installed: about 28 KB (about 7k tokens) in a
main session and about 16 KB (about 4k tokens) per subagent spawn, nothing for the built-in Explore
and Plan agents, plus whatever your `rules.d` holds. `resume` re-injects nothing. The `Skill` tool adds the skills listing,
about 3k more per worker or reviewer spawn.

## Update

```
claude plugin marketplace update rigger
claude plugin update rigger-core@rigger
```

Run `update` once per installed plugin, then restart Claude Code; a change to a rules file or a hook
reaches a session only after both. A plugin has no `version` in its `plugin.json`, so its version is
the git commit of the marketplace. Releases are tagged and listed in `CHANGELOG.md`.

### Auto-update

Auto-update is off for this marketplace until you turn it on in your user `settings.json`:

```json
"extraKnownMarketplaces": {
  "rigger": {
    "source": { "source": "github", "repo": "Borcioo/rigger-claude-code" },
    "autoUpdate": true
  }
}
```

Claude Code checks once per session, at a random moment in its first 10 minutes. Every installed
plugin moves to the new commit, and the change reaches the next session. If `DISABLE_AUTOUPDATER=1`
is set, also set `FORCE_AUTOUPDATE_PLUGINS=1`, or the check is skipped.

## Opting out and uninstalling

To drop a set of rules, disable its plugin; `enable` brings it back. Add `--scope local` to disable
it for one repo only.

| To drop | Run |
|---|---|
| working rules and your `rules.d` | `claude plugin disable rigger-rules@rigger` |
| lessons rules and the inbox count | `claude plugin disable rigger-lessons@rigger` |
| reply-format rules | `claude plugin disable rigger-talk@rigger` |
| Windows rules and skills | `claude plugin disable rigger-platform@rigger` |
| the shell guard | `claude plugin disable rigger-shellwise@rigger` |
| the testing skill, weak-test guard and shadows | `claude plugin disable rigger-testing@rigger` |
| the reviewer agent | `claude plugin disable rigger-review@rigger` |
| WordPress rule and skills | `claude plugin disable rigger-wp@rigger` |
| the side panel and `/harness` | `claude plugin disable rigger-panel@rigger` |
| skills, agents, guards and the state-file rule | `claude plugin disable rigger-core@rigger` (disable every plugin that depends on it first: `rigger-rules`, `rigger-lessons`, `rigger-talk`, `rigger-platform`, `rigger-shellwise`, `rigger-testing`, `rigger-review` and `rigger-wp`) |

The skills and agents of `rigger-core` stay available without `rigger-rules`; that is why they are
separate plugins.

```
claude plugin uninstall rigger-wp@rigger
claude plugin marketplace remove rigger
```

`--keep-data` keeps a plugin's data directory. Uninstall the plugins before removing the
marketplace, and **uninstall `rigger-rules`, `rigger-lessons`, `rigger-talk`, `rigger-platform`, `rigger-shellwise`,
`rigger-testing`, `rigger-review` and `rigger-wp` before `rigger-core`**: `claude plugin uninstall rigger-core` succeeds with only a warning, and those plugins then fail to load.
`claude plugin uninstall rigger-rules@rigger --prune -y` also removes `rigger-core` when it came in
as a dependency.

## Where the rules are injected

- Main session: rigger-core has six `SessionStart` part handlers on `startup|clear|compact`. Together they print the rules of
  every Rigger plugin that holds a `rigger-module.json`, after a `Plugin root: <path>` line so the rules can name plugin tools
  without an absolute path. The other rules plugins only check that rigger-core is current. `resume` is left out: the
  resumed transcript already holds the rules.
- Subagents: four `SubagentStart` part handlers in rigger-core print the subset marked for subagents (working rules and
  `rules.d`, report lessons to the main session, root name and default shell). Nothing is printed for the agents that run
  without `CLAUDE.md` (Explore, Plan, `rigger-core:implementer`, `rigger-core:mapper`). See "Rules assembly" in the
  `rigger-core` README.

## userConfig

`rigger-talk` has options you set once per user:

| Option | Meaning | Default |
|---|---|---|
| `reply_language` | language of replies; empty follows Claude Code's `language` setting | empty |
| `reply_lines` | default reply length in lines | 5 |
| `report_lines` | final-report length in lines | 15 |

```
claude plugin configure rigger-talk@rigger
echo '{"reply_language":"en","reply_lines":"5"}' | claude plugin configure rigger-talk@rigger --values-stdin
```

Or at install time: `claude plugin install rigger-talk@rigger --config reply_lines=8`. Restart
Claude Code to apply. Values are stored in your user settings (`pluginConfigs`), so updates keep
them; an option you never set is not exported to hooks, which then apply their own defaults.

## Migrating a hand-made setup

If you already copied similar hooks, rules or skills into `~/.claude`, installing the plugins runs
them twice. Start a new session after installing and read the `harness_start` warnings: they name
each hook that runs twice (in `settings.json` or `settings.local.json` and in a plugin, or in two
plugins) and each `## ` heading of your user `CLAUDE.md` that an enabled plugin's `rules/*.md` also
has, matched exactly. Remove the named duplicates, keep your machine-specific lines, and restart.
Hooks in a project's `.claude/settings.json` and plugins installed at project scope are not
scanned: check those by hand.

## Platforms

Windows is the platform used day to day. Every pull request runs the full gate on Linux and the test
suite on macOS and Windows (`.github/workflows/test.yml`); Linux is also checked under WSL (Ubuntu,
dash as `/bin/sh`) with a fresh isolated config. Please open an issue with the command and its output
when something fails.

## Contributing and license

See `CONTRIBUTING.md` for the test gate and how to propose a change. Rigger is licensed under the MIT
License (`LICENSE`). The skills under
`plugins/rigger-wp/skills/wordpress-router/references/skills/` are upstream copies, shipped
unchanged under their own licence (GPL-2.0-or-later); their origin is in `plugins/rigger-wp/skills/wordpress-router/references/UPSTREAM.md`.
