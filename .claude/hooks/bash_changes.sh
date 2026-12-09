#!/bin/sh
# Claude Code's PreToolUse and PostToolUse hooks for Bash: formats the files a command changed, as
# format_edited_file.sh does for Write and Edit, since an edit made in the shell (sed, a Python heredoc) skips that
# hook and would otherwise leave its fixes to the next pre-commit run; and checks the README naming of the source files
# it created or moved, as readme_names.py does for Write.
#   bash_changes.sh start   # PreToolUse: mark when the command starts, and its directory
#   bash_changes.sh finish  # PostToolUse: format and check the files changed since the mark
# The mark is a file named by the tool call's id, so parallel commands don't share one; find compares its time with
# the files' to the nanosecond, where the shell's -nt may compare whole seconds.
# - Formatting: each modified or untracked Python or C++ file whose content changed since the mark (-newer) goes to
#   format_edited_file.sh, which picks the formatters by path.
# - README naming: each untracked file, or one staged as added or renamed, under src/proscenium/ or packages/ that was
#   created or moved since the mark (-cnewer: a rename, as git mv makes, keeps a file's modification time but not its
#   change time).
# The agent is told which files a formatter changed, since its next edit would otherwise match the text as it wrote
# it, and which READMEs don't name a new file. It never fails the command.
# Every Bash call runs both, so they read the hook's JSON with sed rather than starting jq, and start nothing else
# unless the command changed a file in the checkout. A quote inside the command's own text is escaped in the JSON, so
# the patterns match only the fields themselves.
input=$(cat)
field() { printf '%s' "$input" | sed -n "s/.*\"$1\" *: *\"\([^\"]*\)\".*/\1/p"; }
id=$(field tool_use_id)
[ -n "$id" ] || exit 0
marks="${TMPDIR:-/tmp}/proscenium-bash-marks"
mark="$marks/$id"
hooks=$(dirname "$0")
# Of the NUL-separated paths on stdin, those that find's test ($1: -newer or -cnewer) puts after the mark, one a line.
since_mark() { xargs -0 sh -c '[ $# -gt 1 ] || exit 0; test=$1 mark=$2; shift 2; find "$@" -prune -type f "$test" "$mark"' sh "$1" "$mark" | sort -u; }
case "$1" in
  start)
    mkdir -p "$marks" && field cwd >"$mark"
    ;;
  finish)
    [ -f "$mark" ] || exit 0
    top=$(git -C "$(cat "$mark")" rev-parse --show-toplevel 2>/dev/null)
    cd "$top" 2>/dev/null || { rm -f "$mark"; exit 0; }
    # Paths relative to the checkout's top.
    edited=$(git ls-files -z --modified --others --exclude-standard -- '*.py' '*.pyi' '*.cpp' '*.h' | since_mark -newer)
    added=$({
      git ls-files -z --others --exclude-standard -- src/proscenium packages
      git diff -z --cached --name-only --diff-filter=AR -- src/proscenium packages
    } | since_mark -cnewer)
    rm -f "$mark"
    reformatted=$(printf '%s\n' "$edited" | while IFS= read -r file; do
      [ -n "$file" ] || continue
      before=$(cksum <"$file")
      jq -n --arg file "$top/$file" '{tool_input: {file_path: $file}}' | "$hooks/format_edited_file.sh"
      [ "$(cksum <"$file")" = "$before" ] || printf '%s\n' "$file"
    done)
    context=""
    if [ -n "$reformatted" ]; then
      files=$(printf '%s' "$reformatted" | paste -sd ',' - | sed 's/,/, /g')
      context="The format hook reformatted $files after this command. Read the changed lines again before an edit matches their text."
    fi
    if [ -n "$added" ]; then
      unnamed=$(printf '%s\n' "$added" | tr '\n' '\0' | xargs -0 python3 "$hooks/readme_names.py" | paste -sd ' ' -)
      [ -z "$unnamed" ] || context="$context${context:+ }$unnamed Each source directory's README names every entry (packages/AGENTS.md)."
    fi
    [ -n "$context" ] || exit 0
    jq -n --arg context "$context" '{hookSpecificOutput: {hookEventName: "PostToolUse", additionalContext: $context}}'
    ;;
esac
exit 0
