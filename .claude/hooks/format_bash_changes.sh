#!/bin/sh
# Claude Code's PreToolUse and PostToolUse hooks for Bash: formats the files a command changed, as
# format_edited_file.sh does for Write and Edit, since an edit made in the shell (sed, a Python heredoc) skips that
# hook and would otherwise leave its fixes to the next pre-commit run.
#   format_bash_changes.sh start   # PreToolUse: mark when the command starts, and its directory
#   format_bash_changes.sh finish  # PostToolUse: format each modified or untracked file changed since the mark
# The mark is a file named by the tool call's id, so parallel commands don't share one; find compares its time with
# the files' to the nanosecond, where the shell's -nt may compare whole seconds. Each Python or C++ file goes to
# format_edited_file.sh, which picks the formatters by path. When a formatter changes a file, the hook tells the agent,
# whose next edit would otherwise match the text as it wrote it. It never fails the command.
# Every Bash call runs both, so they read the hook's JSON with sed rather than starting jq, and start nothing else
# unless the command changed a Python or C++ file. A quote inside the command's own text is escaped in the JSON, so
# the patterns match only the fields themselves.
input=$(cat)
field() { printf '%s' "$input" | sed -n "s/.*\"$1\" *: *\"\([^\"]*\)\".*/\1/p"; }
id=$(field tool_use_id)
[ -n "$id" ] || exit 0
marks="${TMPDIR:-/tmp}/proscenium-bash-marks"
mark="$marks/$id"
case "$1" in
  start)
    mkdir -p "$marks" && field cwd >"$mark"
    ;;
  finish)
    [ -f "$mark" ] || exit 0
    top=$(git -C "$(cat "$mark")" rev-parse --show-toplevel 2>/dev/null)
    # Paths relative to the checkout's top, limited to what format_edited_file.sh formats.
    changed=$(cd "$top" 2>/dev/null &&
      git ls-files -z --modified --others --exclude-standard -- '*.py' '*.pyi' '*.cpp' '*.h' |
      xargs -0 sh -c '[ $# -eq 0 ] || find "$@" -prune -type f -newer "$0"' "$mark" | sort -u)
    rm -f "$mark"
    [ -n "$changed" ] || exit 0
    reformatted=$(printf '%s\n' "$changed" | while IFS= read -r file; do
      path="$top/$file"
      before=$(cksum <"$path")
      jq -n --arg file "$path" '{tool_input: {file_path: $file}}' | "$(dirname "$0")/format_edited_file.sh"
      [ "$(cksum <"$path")" = "$before" ] || printf '%s\n' "$file"
    done)
    [ -n "$reformatted" ] || exit 0
    jq -n --arg files "$(printf '%s' "$reformatted" | paste -sd ',' - | sed 's/,/, /g')" '{hookSpecificOutput: {
      hookEventName: "PostToolUse",
      additionalContext: "The format hook reformatted \($files) after this command. Read the changed lines again before an edit matches their text."}}'
    ;;
esac
exit 0
