#!/bin/sh
# Claude Code's PostToolUse hook for Write and Edit: fixes and formats the file just written, as the pre-commit hooks
# would, so an agent spends no turns on what they fix. It reads the hook's JSON on stdin, never fails the edit, and
# prints nothing.
# - Python and C++ both: tools/wrap_comments/ (python -m wrap_comments --changed) rewraps the comment paragraphs that
#   changed from Git's HEAD, all of an untracked file's, and those with too-long lines, since neither ruff nor
#   clang-format fills a line an edit left short. A generated file's are filled already, as its generator fills them
#   (tools/node_attributes.py), so this leaves the file as its generator's check expects.
# - Python: the wrapper runs before ruff format, which would otherwise parenthesize a line to fit its trailing comment;
#   then ruff's fixes (an unused import is left for the agent's next edit to use) and ruff format.
# - C++ in the planner, the cook, and the Hydra bridge, in this checkout or one of its worktrees: the wrapper runs before
#   clang-format, with the directory's .clang-format, which would otherwise run a too-long line's words on into the next
#   paragraph.
file=$(jq -r '.tool_input.file_path // empty')
cd "$CLAUDE_PROJECT_DIR" || exit 0
case "$file" in
  "$CLAUDE_PROJECT_DIR"/*.py | "$CLAUDE_PROJECT_DIR"/*.pyi)
    uv run --frozen --no-sync python -m wrap_comments --changed "$file" >/dev/null 2>&1
    uv run --frozen --no-sync ruff check --fix --unfixable F401 --exit-zero --force-exclude --quiet "$file" >/dev/null 2>&1
    uv run --frozen --no-sync ruff format --force-exclude --quiet "$file" >/dev/null 2>&1
    ;;
  "$CLAUDE_PROJECT_DIR"/*packages/proscenium_sync/src/proscenium_sync/planner/*.cpp | \
  "$CLAUDE_PROJECT_DIR"/*packages/proscenium_sync/src/proscenium_sync/planner/*.h | \
  "$CLAUDE_PROJECT_DIR"/*packages/proscenium_cook/src/proscenium_cook/tree_cook/*.cpp | \
  "$CLAUDE_PROJECT_DIR"/*packages/proscenium_cook/src/proscenium_cook/tree_cook/*.h | \
  "$CLAUDE_PROJECT_DIR"/*tools/feasibility/hydra_bridge/src/*.cpp | \
  "$CLAUDE_PROJECT_DIR"/*tools/feasibility/hydra_bridge/src/*.h)
    uv run --frozen --no-sync python -m wrap_comments --changed "$file" >/dev/null 2>&1
    uv run --frozen --no-sync clang-format -i "$file" >/dev/null 2>&1
    ;;
esac
exit 0
