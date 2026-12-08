"""Rewrap the comments of Python and C++ files by paragraph, so nobody rewraps them by hand.

    uv run python -m wrap_comments FILE...             # pre-commit: the paragraphs of too-long lines
    uv run python -m wrap_comments --changed FILE...   # Claude Code's PostToolUse hook: also those changed from HEAD

Each language finds its comments its own way (python_comments, cpp_comments), and both group and rewrap them into
paragraphs by the same rules (prose); cli picks the language by file suffix and the rows to rewrap.
"""
