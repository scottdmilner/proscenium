# `tools/wrap_comments`

The comment wrapper: it rewraps the comments of Python and C++ files by paragraph, so nobody rewraps them by hand. It runs as `python -m wrap_comments FILE...` in the uv environment, where the editable install puts `tools/` on `sys.path`. Pre-commit runs it on Python and C++ files to rewrap the paragraphs of too-long comment lines, before ruff and clang-format, which would otherwise parenthesize a line to fit its trailing comment, or run a too-long line's words on into the next paragraph. Claude Code's PostToolUse hook (`.claude/hooks/format_edited_file.sh`) runs it with `--changed`, which also rewraps the C++ paragraphs changed from Git's HEAD, since clang-format never fills a line an edit left short.

| Path | Holds |
|---|---|
| `__main__.py` | `python -m wrap_comments`. |
| `cli.py` | The command: picks each file's language by its suffix, and the rows to rewrap: the too-long ones, and with `--changed` those changed from HEAD. |
| `prose.py` | What both languages share: how prose lines group into paragraphs and list items, where an author ended a line on purpose, and the wrapping. |
| `python_comments.py` | Python's comment blocks, docstrings, and trailing comments, from its tokenizer and syntax tree, with the rows ruff flags as too long (E501) and its line length. |
| `cpp_comments.py` | C++'s `//` comment blocks and trailing comments, past literals, macros, and `clang-format off` regions, with clang-format's ColumnLimit. |
