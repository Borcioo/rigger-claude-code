#!/bin/sh
# PreToolUse and PreSkillShellCommand launcher, sourced by the hook command (`. "$0"`, so $0 is this
# file's path): execs the shellwise binary named on the one line of $CLAUDE_PLUGIN_DATA/shellwise/current (written by
# tools/install at session start) as `hook claude-code --config <plugin root>/shellwise.toml`, with
# the hook's stdin. The binary's stdout is the decision. Its exit code reaches the hook: v0.3.0
# always exits 0, and any other status (a panic, a binary that cannot start) refuses the command, as a
# timeout does: both entries set onFailure block. A signal's status reads as 0 under Git Bash, so
# both entries end in `|| exit $?`. A binary that denies everything is fail-closed, as failure_mode closed declares. No data folder, no `current`, or a line that names no
# executable file: exit 0 with no output, so the command runs unguarded (exit 2 would deny every call). An empty
# file is refused here: the shell would run it as an empty script with status 0, which reads as "allow".
# Keep this file POSIX (dash, bash 3.2, busybox) and free of awk.

current="${CLAUDE_PLUGIN_DATA-}/shellwise/current"
[ -f "$current" ] && [ -r "$current" ] || exit 0
binary=
IFS= read -r binary <"$current" || :   # a last line without a newline still sets binary
cr=$(printf '\r')
binary=${binary%"$cr"}
[ -f "$binary" ] || exit 0
if [ ! -s "$binary" ]; then
  printf 'shellwise: the binary is empty: %s\n' "$binary" >&2
  exit 1
fi
[ -x "$binary" ] || exit 0

case $0 in
  */*) here=${0%/*} ;;
  *) here=. ;;
esac
exec "$binary" hook claude-code --config "$here/../shellwise.toml"
