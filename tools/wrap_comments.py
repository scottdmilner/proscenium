"""Rewrap the comments and docstrings that ruff flags as too long (E501), so nobody rewraps them by hand.

    uv run python tools/wrap_comments.py FILE...   # a pre-commit hook, and Claude Code's PostToolUse hook

It asks ruff for the E501 lines of the files it's given, and reads only the files ruff flags, so a run over files that
fit costs one ruff call. Each flagged line's paragraph is rewrapped to ruff's line length, and nothing else changes:
- A paragraph of a comment block is the run of `#` lines at one column between `#` blank lines and list items. A list
  item ("- ", "* ", "1. ") and its indented continuation lines are a paragraph of their own, rewrapped with a hanging
  indent.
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
import textwrap
import tokenize
from dataclasses import dataclass
from pathlib import Path

DEFAULT_LINE_LENGTH = 120
# ruff's E501 message: "Line too long (130 > 120)".
LIMIT_PATTERN = re.compile(r"> (\d+)\)")
LIST_MARKER = re.compile(r"([-*+]|\d+[.)]) +")
PRAGMA = re.compile(r"#\s*((?i:noqa)|type:|ty:|pyright:|mypy:|fmt:|ruff:|isort:|pragma|nosec|pylint:)")
DOCSTRING_OPENING = re.compile(r"[rRuU]?('''|\"\"\")")


@dataclass(frozen=True)
class Replacement:
    """Lines first_row..last_row (1-based, inclusive) of a file, replaced by new_lines."""

    first_row: int
    last_row: int
    new_lines: tuple[str, ...]


@dataclass(frozen=True)
class ProseLine:
    """One line of a comment block or docstring: its words after the prefix, and how far they're indented in it."""

    row: int
    lead: int  # columns between the prefix and the first word
    text: str  # the words, stripped

    @property
    def marker_width(self) -> int:
        """The width of the list marker the line starts with, or 0 if it starts no list item."""
        match = LIST_MARKER.match(self.text)
        return match.end() if match else 0


def flagged_rows(paths: list[str]) -> dict[Path, tuple[int, set[int]]]:
    """Each file ruff flags with E501, with ruff's line length for it and the rows it flags."""
    completed = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--select", "E501", "--force-exclude", "--output-format", "json"]
        + ["--exit-zero", "--quiet", "--no-cache", *paths],
        capture_output=True,
        text=True,
        check=True,
    )
    flagged: dict[Path, tuple[int, set[int]]] = {}
    for violation in json.loads(completed.stdout or "[]"):
        match = LIMIT_PATTERN.search(violation["message"])
        limit = int(match.group(1)) if match else DEFAULT_LINE_LENGTH
        path = Path(violation["filename"])
        flagged.setdefault(path, (limit, set()))[1].add(violation["location"]["row"])
    return flagged


def rewrapped_source(source: str, rows: set[int], limit: int) -> str:
    """The source with the paragraph of each flagged row rewrapped to fit in limit columns, where it can be."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
        tree = ast.parse(source)
    except (SyntaxError, tokenize.TokenError):
        return source
    lines = source.splitlines()
    comments = {token.start[0]: token for token in tokens if token.type == tokenize.COMMENT}
    token_starts = {token.start for token in tokens}
    docstrings = docstring_nodes(tree)

    replacements: dict[int, Replacement] = {}
    for row in sorted(rows):
        replacement = None
        comment = comments.get(row)
        docstring = next((node for node in docstrings if node.lineno <= row <= (node.end_lineno or 0)), None)
        if comment is not None and not lines[row - 1][: comment.start[1]].strip():
            replacement = comment_block_replacement(lines, comments, row, limit)
        elif comment is not None:
            replacement = trailing_comment_replacement(lines, comment, token_starts, limit)
        elif docstring is not None:
            replacement = docstring_replacement(lines, docstring, row, limit)
        if replacement is not None and replacement.first_row not in replacements:
            replacements[replacement.first_row] = replacement

    # From the bottom up, so each replacement's rows are still where they were.
    for replacement in sorted(replacements.values(), key=lambda each: each.first_row, reverse=True):
        lines[replacement.first_row - 1 : replacement.last_row] = replacement.new_lines
    ending = "\n" if source.endswith("\n") else ""
    return "\n".join(lines) + ending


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


def paragraph(prose_lines: dict[int, ProseLine], row: int) -> list[ProseLine] | None:
    """The paragraph holding row, from prose lines keyed by row, or None if row isn't prose (e.g. an indented example).

    A paragraph is a line at lead 0 or a list item, with its following lines at its words' indent.
    """
    line = prose_lines[row]
    first = line
    if not line.marker_width:
        # Up through the lines at row's lead, to the paragraph's first line or the list item row continues.
        while (above := prose_lines.get(first.row - 1)) is not None:
            if above.marker_width and above.lead + above.marker_width == line.lead:
                first = above
                break
            if above.marker_width or above.lead != line.lead:
                break
            first = above
        if line.lead and not first.marker_width:
            return None  # indented further than any list item: an example or a table, not prose
    continuation_lead = first.lead + first.marker_width
    members = [first]
    while (below := prose_lines.get(members[-1].row + 1)) is not None:
        if below.lead != continuation_lead or below.marker_width:
            break
        members.append(below)
    return members


def wrapped(members: list[ProseLine], first_prefix: str, prefix: str, limit: int) -> list[str] | None:
    """A paragraph's words, wrapped to limit columns behind prefix, or None if a word is too long to fit."""
    first, continuation_lead = members[0], members[0].lead + members[0].marker_width
    words = " ".join(member.text for member in members)
    new_lines = textwrap.wrap(
        words,
        width=limit,
        initial_indent=first_prefix + " " * first.lead,
        subsequent_indent=prefix + " " * continuation_lead,
        break_long_words=False,
        break_on_hyphens=False,
    )
    if not new_lines or any(len(new_line) > limit for new_line in new_lines):
        return None
    return new_lines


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
    if members[-1].row == last_row:
        return None  # its closing quotes share its last line, which D209 doesn't allow; ruff's fix moves them
    prefix = " " * indent
    new_lines = wrapped(members, prefix, prefix, limit)
    if new_lines is None:
        return None
    return Replacement(members[0].row, members[-1].row, tuple(new_lines))


def main(paths: list[str]) -> int:
    """Rewrap the flagged lines of each file in paths, printing each file it changes."""
    if not paths:
        return 0
    for path, (limit, rows) in flagged_rows(paths).items():
        source = path.read_text(encoding="utf-8")
        new_source = rewrapped_source(source, rows, limit)
        if new_source != source:
            path.write_text(new_source, encoding="utf-8")
            print(f"rewrapped {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
