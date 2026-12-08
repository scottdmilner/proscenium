"""The comment wrapper's Python: comment blocks, docstrings, and trailing comments, rewrapped to ruff's limit.

Comments and docstrings come from Python's tokenizer and syntax tree, so a `#` in a string is never one. ruff gives the
rows too long for its line length (E501), that limit, and which rows it checks at all, where a changed paragraph may be
rewrapped:
- A paragraph of a comment block is the run of `#` lines at one column between `#` blank lines and list items. A list
  item ("- ", "* ", "1. ") and its indented continuation lines are a paragraph of their own, rewrapped with a hanging
  indent. Lines its author ended on purpose split a paragraph (prose.deliberate_part).
- A paragraph of a docstring is the run of lines at its indent between blank lines and list items. Its summary line is
  never rewrapped, since it must stay one line (D205); shortening it takes a rewrite.
- A trailing comment moves onto its own lines above its code line, at that line's indent.
Some lines are left alone, for ruff to report: pragma comments (`noqa`, `type:`, `ty:`, `fmt:`, ...), lines indented
further than their paragraph (code examples, tables), and lines whose words are too long for the line.
"""

from __future__ import annotations

import ast
import io
import json
import re
import subprocess
import sys
import tokenize
from pathlib import Path
from typing import Any

from wrap_comments.prose import ProseLine, Replacement, deliberate_part, paragraph, replaced_source, wrapped

DEFAULT_LINE_LENGTH = 120
# ruff's E501 message: "Line too long (130 > 120)".
LIMIT_PATTERN = re.compile(r"> (\d+)\)")
# ruff's --show-settings line for the line length E501 checks.
SETTING_PATTERN = re.compile(r"^linter\.pycodestyle\.max_line_length = (\d+)$", re.MULTILINE)
PRAGMA = re.compile(r"#\s*((?i:noqa)|type:|ty:|pyright:|mypy:|fmt:|ruff:|isort:|pragma|nosec|pylint:)")
DOCSTRING_OPENING = re.compile(r"[rRuU]?('''|\"\"\")")


def line_length_violations(paths: list[str], *options: str) -> list[dict[str, Any]]:
    """Ruff's E501 violations in paths, as JSON objects, under its config and options; none in files it excludes."""
    completed = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--select", "E501", "--force-exclude", "--output-format", "json"]
        + ["--exit-zero", "--quiet", "--no-cache", *options, *paths],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout or "[]")


def flagged_rows(paths: list[str]) -> dict[Path, tuple[int, set[int]]]:
    """Each file ruff flags with E501, with ruff's line length for it and the rows it flags."""
    flagged: dict[Path, tuple[int, set[int]]] = {}
    for violation in line_length_violations(paths):
        match = LIMIT_PATTERN.search(violation["message"])
        limit = int(match.group(1)) if match else DEFAULT_LINE_LENGTH
        path = Path(violation["filename"]).resolve()
        flagged.setdefault(path, (limit, set()))[1].add(violation["location"]["row"])
    return flagged


def checked_rows(paths: list[str]) -> dict[Path, set[int]]:
    """The rows of each file whose length ruff checks at all: E501 at a line length of 1 flags every one of them.

    So a changed paragraph is rewrapped only where ruff would hold it to its limit, never in a file it excludes or one
    whose `# ruff: noqa` covers E501, such as a fixture of too-long lines.
    """
    checked: dict[Path, set[int]] = {}
    for violation in line_length_violations(paths, "--line-length", "1"):
        checked.setdefault(Path(violation["filename"]).resolve(), set()).add(violation["location"]["row"])
    return checked


def line_length(path: Path) -> int:
    """The line length ruff's E501 holds path to, from its resolved settings."""
    completed = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--show-settings", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    match = SETTING_PATTERN.search(completed.stdout)
    return int(match.group(1)) if match else DEFAULT_LINE_LENGTH


def rewrapped_source(source: str, rows: set[int], too_long: set[int], limit: int) -> str:
    """The source with the paragraph of each row given, or too long, rewrapped to limit columns, where it can be.

    A trailing comment moves above its line only if its row is too long.
    """
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
        tree = ast.parse(source)
    except (SyntaxError, tokenize.TokenError):
        return source
    lines = source.splitlines()
    comments = {token.start[0]: token for token in tokens if token.type == tokenize.COMMENT}
    token_starts = {token.start for token in tokens}
    docstrings = docstring_nodes(tree)

    replacements: list[Replacement] = []
    for row in sorted(rows | too_long):
        replacement = None
        comment = comments.get(row)
        docstring = next((node for node in docstrings if node.lineno <= row <= (node.end_lineno or 0)), None)
        if comment is not None and not lines[row - 1][: comment.start[1]].strip():
            replacement = comment_block_replacement(lines, comments, row, limit)
        elif comment is not None and row in too_long:
            replacement = trailing_comment_replacement(lines, comment, token_starts, limit)
        elif docstring is not None:
            replacement = docstring_replacement(lines, docstring, row, limit)
        if replacement is not None:
            replacements.append(replacement)
    return replaced_source(source, lines, replacements)


def docstring_nodes(tree: ast.Module) -> list[ast.Constant]:
    """The docstrings of the module and of each class and function in it."""
    owners = [tree] + [
        node for node in ast.walk(tree) if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    nodes = []
    for owner in owners:
        first = owner.body[0] if owner.body else None
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            nodes.append(first.value)
    return nodes


def comment_block_replacement(
    lines: list[str], comments: dict[int, tokenize.TokenInfo], row: int, limit: int
) -> Replacement | None:
    """The paragraph of a comment block holding row, rewrapped."""
    column = comments[row].start[1]
    prose_lines = {}
    for comment_row, token in comments.items():
        stands_alone = token.start[1] == column and not lines[comment_row - 1][:column].strip()
        if stands_alone and token.string.startswith("# ") and not PRAGMA.match(token.string):
            body = token.string[2:]
            prose_lines[comment_row] = ProseLine(comment_row, len(body) - len(body.lstrip()), body.strip())
    if row not in prose_lines:
        return None
    members = paragraph(prose_lines, row)
    if members is None:
        return None
    members = deliberate_part(lines, members, row, limit)
    prefix = " " * column + "# "
    new_lines = wrapped(members, prefix, prefix, limit)
    if new_lines is None:
        return None
    return Replacement(members[0].row, members[-1].row, tuple(new_lines))


def trailing_comment_replacement(
    lines: list[str], comment: tokenize.TokenInfo, token_starts: set[tuple[int, int]], limit: int
) -> Replacement | None:
    """A trailing comment, moved onto its own lines above its code line."""
    row, column = comment.start
    line = lines[row - 1]
    indent = line[: len(line) - len(line.lstrip())]
    # Not a pragma, which applies to its own line, nor on a line that continues a string or a backslash's line, where
    # no comment line can go above it.
    starts_with_token = (row, len(indent)) in token_starts and not (row > 1 and lines[row - 2].endswith("\\"))
    if PRAGMA.match(comment.string) or not comment.string.startswith("# ") or not starts_with_token:
        return None
    new_lines = wrapped([ProseLine(row, 0, comment.string[2:].strip())], indent + "# ", indent + "# ", limit)
    if new_lines is None:
        return None
    return Replacement(row, row, (*new_lines, line[:column].rstrip()))


def docstring_replacement(lines: list[str], node: ast.Constant, row: int, limit: int) -> Replacement | None:
    """The paragraph of a docstring holding row, rewrapped; never its summary line."""
    first_row, last_row = node.lineno, node.end_lineno or node.lineno
    opening = DOCSTRING_OPENING.match(lines[first_row - 1], node.col_offset)
    closing = lines[last_row - 1].rstrip()
    if row == first_row or opening is None or not closing.endswith(opening.group(1)):
        return None
    quotes = opening.group(1)
    indent = node.col_offset
    prose_lines = {}
    for docstring_row in range(first_row + 1, last_row + 1):
        text = lines[docstring_row - 1]
        if docstring_row == last_row:
            text = text.rstrip()[: -len(quotes)]
        body = text[indent:] if not text[:indent].strip() else None
        # A blank line ends a paragraph, as does one that doesn't reach the docstring's indent or ends in a backslash.
        if body and body.strip() and not text.endswith("\\"):
            prose_lines[docstring_row] = ProseLine(docstring_row, len(body) - len(body.lstrip()), body.strip())
    if row not in prose_lines:
        return None
    members = paragraph(prose_lines, row)
    if members is None:
        return None
    members = deliberate_part(lines, members, row, limit)
    if members[-1].row == last_row:
        return None  # its closing quotes share its last line, which D209 doesn't allow; ruff's fix moves them
    prefix = " " * indent
    new_lines = wrapped(members, prefix, prefix, limit)
    if new_lines is None:
        return None
    return Replacement(members[0].row, members[-1].row, tuple(new_lines))
