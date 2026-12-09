#!/bin/sh
# Claude Code's PreToolUse hook for Bash: refuses a pytest run that would test a stale compiled module. `uv run` builds
# the planner and the cook when their sources changed, but `--no-sync` (or the venv's pytest, without uv) skips that,
# and an edit or the format hook's clang-format may have changed the C++ since the last build. The tests would then
# load the old module, and the isolated layer fails with "_planner is missing or out of date".
# A command that syncs, or that sets PROSCENIUM_SKIP_NATIVE_BUILD to test the old build on purpose, runs as it is.
# The check is native_build.sync_module with write=False, which builds nothing.
input=$(cat)
# Every Bash call runs this, so a command that doesn't mention pytest leaves before anything starts (jq, uv).
case "$input" in *pytest*) ;; *) exit 0 ;; esac
command=$(printf '%s' "$input" | jq -r '.tool_input.command // empty')
case "$command" in *pytest*) ;; *) exit 0 ;; esac
case "$command" in *"uv sync"* | *SKIP_NATIVE_BUILD*) exit 0 ;; esac
case "$command" in *"uv run"*) case "$command" in *--no-sync*) ;; *) exit 0 ;; esac ;; esac
top=$(git -C "$(printf '%s' "$input" | jq -r '.cwd // "."')" rev-parse --show-toplevel 2>/dev/null) || exit 0
[ -f "$top/tools/build/native_build.py" ] || exit 0
stale=$(cd "$top" && uv run --frozen --no-sync python -c '
from native_build import COOK, PLANNER, sync_module
for module in (PLANNER, COOK):
    try:
        sync_module(module, write=False)
    except SystemExit:
        print(module.name)
' 2>/dev/null | paste -sd ' ' -)
[ -n "$stale" ] || exit 0
jq -n --arg stale "$stale" '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny",
  permissionDecisionReason: "The built \($stale) module is out of date with its C++ sources, so these tests would load the old build. Run `uv sync` first (or drop --no-sync, since `uv run` syncs), or put PROSCENIUM_SKIP_NATIVE_BUILD=1 in the command to test the old build on purpose."}}'
exit 0
