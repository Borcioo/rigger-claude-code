---
title: How it works
description: Where the rules come in, how a session survives compaction, how lessons become rules and how a plan runs in parallel.
---

Rigger is plain Markdown, POSIX `sh` and Python hooks in Claude Code plugins. You can read a rules
file before you install it. The details live in each plugin's page, starting with
[`rigger-core`](/rigger-claude-code/plugins/rigger-core/).

## The plugins

The ten plugins, what each one adds and which of them depend on `rigger-core` (a solid arrow means "depends on"):

<div class="diagram-door">
<iframe class="diagram diagram-architecture" src="/rigger-claude-code/diagrams/architecture.html?embed=1" title="Diagram: the ten Rigger plugins around rigger-core" loading="lazy" tabindex="-1" inert></iframe>
<a class="diagram-door-link" href="/rigger-claude-code/diagrams/architecture.html">Open the interactive diagram<span class="sr-only">: Diagram: the ten Rigger plugins around rigger-core</span></a>
</div>

<p><a href="/rigger-claude-code/diagrams/architecture.html">Open full screen<span class="sr-only">: Diagram: the ten Rigger plugins around rigger-core</span></a></p>

## Where the rules are injected

- **Main session:** when a session starts, is cleared or is compacted, `rigger-core` prints the rules
  of every Rigger plugin that has them. A resumed session gets nothing new: its transcript already
  holds the rules.
- **Subagents:** each one gets the part of the rules meant for subagents. Agents that run without
  `CLAUDE.md` (Explore, Plan, `rigger-core:implementer` and `rigger-core:mapper`) get none.
- **Your own rules:** with `rigger-rules` installed, every `*.md` file in `rigger/rules.d/` inside
  your Claude config folder (`~/.claude` by default) is printed too. Subagents get it unless its name
  ends in `-main.md`. Plugin updates never touch these files. See
  [`rigger-rules`](/rigger-claude-code/plugins/rigger-rules/).

## State file and compaction

A long session keeps a short state file: the goal, what is done, the next step and the details it
must not lose. It rewrites the file at each task boundary and marks whether compaction is safe.

While the file says it is not safe, Rigger holds automatic compaction, up to a hard size cap so that
a session can never get stuck. After compaction the state file is put back into the context, next
step first, and the session continues from there. A compaction you start yourself is never held.
These guards fail open: if one hits an error, compaction goes ahead.

One session from start to resume, with the hooks that run on the way:

<div class="diagram-door">
<iframe class="diagram diagram-session" src="/rigger-claude-code/diagrams/session.html?embed=1" title="Diagram: one session with Rigger's hooks" loading="lazy" tabindex="-1" inert></iframe>
<a class="diagram-door-link" href="/rigger-claude-code/diagrams/session.html">Open the interactive diagram<span class="sr-only">: Diagram: one session with Rigger's hooks</span></a>
</div>

<p><a href="/rigger-claude-code/diagrams/session.html">Open full screen<span class="sr-only">: Diagram: one session with Rigger's hooks</span></a></p>

## The lessons loop

1. When you correct Claude, or a test or review catches a mistake, the session writes a lesson into
   an inbox file. A lesson that only matters to one project is proposed for that project's
   `CLAUDE.md` instead.
2. Every session start shows how many lessons are open.
3. When you ask for it, `/rigger-lessons:curate-lessons` merges repeats, sharpens the wording and
   sends each lesson where it belongs. A lesson for all your work goes into `rules.d/lessons.md`,
   which `rigger-rules` prints from the next session on.

Background curation exists too. It is off by default and costs model usage; see
[`rigger-lessons`](/rigger-claude-code/plugins/rigger-lessons/).

The path of a lesson, from the mistake to the rule a later session reads:

<div class="diagram-door">
<iframe class="diagram diagram-lessons" src="/rigger-claude-code/diagrams/lessons.html?embed=1" title="Diagram: the lessons loop" loading="lazy" tabindex="-1" inert></iframe>
<a class="diagram-door-link" href="/rigger-claude-code/diagrams/lessons.html">Open the interactive diagram<span class="sr-only">: Diagram: the lessons loop</span></a>
</div>

<p><a href="/rigger-claude-code/diagrams/lessons.html">Open full screen<span class="sr-only">: Diagram: the lessons loop</span></a></p>

## Parallel plans with coordinate

`/rigger-core:coordinate <plan file>` runs a plan you approved. One session leads and does not write
the code itself: it splits the plan into lanes of parts that depend on each other, starts a side
session for each lane in its own worktree, sends the work to review and merges the results. Parts
that wait for another part start after it is merged.

It needs the Claude desktop app's session tools and the superpowers plugin. In the terminal it
follows its own instructions for that host, and without a way to start sessions it uses background
subagents.

The order of events in one run, from your command to the final summary:

<div class="diagram-door">
<iframe class="diagram diagram-coordinate" src="/rigger-claude-code/diagrams/coordinate.html?embed=1" title="Diagram: a plan run by /rigger-core:coordinate" loading="lazy" tabindex="-1" inert></iframe>
<a class="diagram-door-link" href="/rigger-claude-code/diagrams/coordinate.html">Open the interactive diagram<span class="sr-only">: Diagram: a plan run by /rigger-core:coordinate</span></a>
</div>

<p><a href="/rigger-claude-code/diagrams/coordinate.html">Open full screen<span class="sr-only">: Diagram: a plan run by /rigger-core:coordinate</span></a></p>
