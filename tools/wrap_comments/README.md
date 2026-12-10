# `tools/wrap_comments`

The comment wrapper: it rewraps the comments of Python and C++ files by paragraph, so nobody rewraps them by hand. It runs as `python -m wrap_comments FILE...` in the uv environment, where the editable install puts `tools/` on `sys.path`. Pre-commit runs it on Python and C++ files to rewrap the paragraphs of too-long comment lines, before ruff and clang-format, which would otherwise parenthesize a line to fit its trailing comment, or run a too-long line's words on into the next paragraph. Claude Code's PostToolUse hook (`.claude/hooks/format_edited_file.sh`) runs it with `--changed`, which also rewraps the paragraphs changed from Git's HEAD, since neither ruff nor clang-format fills a line an edit left short. An untracked file has no HEAD, so its every paragraph counts as changed. A generator whose files these hooks see fills their comments with it first, as `tools/node_attributes.py` does, so neither hook changes a generated file, tracked or not. In Python, it rewraps them only on the rows ruff checks for length, so a file ruff excludes, or one whose `# ruff: noqa` covers E501, such as a fixture of too-long lines, keeps its lines.

| Path | Holds |
|---|---|
| `__main__.py` | `python -m wrap_comments`. |
| `cli.py` | The command: picks each file's language by its suffix, and the rows to rewrap: the too-long ones, and with `--changed` those changed from HEAD. |
| `prose.py` | What both languages share: how prose lines group into paragraphs and list items, where an author ended a line on purpose, and the wrapping. |
| `python_comments.py` | Python's comment blocks, docstrings, and trailing comments, from its tokenizer and syntax tree, with ruff's line length, the rows it flags as too long (E501), and those whose length it checks at all. |
| `cpp_comments.py` | C++'s `//` comment blocks and trailing comments, past literals, macros, and `clang-format off` regions, with clang-format's ColumnLimit. |
