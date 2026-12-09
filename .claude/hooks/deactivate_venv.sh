#!/bin/sh
# Claude Code's SessionStart hook: deactivates the virtualenv that Claude Code's shell inherits from the terminal that
# started it. That's the main checkout's .venv, so in a worktree uv warns on every command that VIRTUAL_ENV doesn't
# match the project's environment, and PATH finds the main checkout's tools before the worktree's. uv finds each
# checkout's own .venv without it. The commands go in CLAUDE_ENV_FILE, which Claude Code sources before each Bash
# command; hooks don't source it.
[ -n "$VIRTUAL_ENV" ] && [ -n "$CLAUDE_ENV_FILE" ] || exit 0
path=$(printf '%s' "$PATH" | tr ':' '\n' | grep -vxF "$VIRTUAL_ENV/bin" | paste -sd ':' -)
printf "unset VIRTUAL_ENV VIRTUAL_ENV_PROMPT\nexport PATH='%s'\n" "$path" >>"$CLAUDE_ENV_FILE"
exit 0
