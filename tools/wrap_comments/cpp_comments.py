"""The comment wrapper's C++: the paragraphs of `//` comment blocks, and trailing comments, by clang-format's limit.

clang-format's comment reflow splits a line too long for its column limit, but it never fills a line left short, and
the words it carries over run on through the following lines to the next blank `//` line, joining paragraphs. This
rewraps whole paragraphs instead, to the ColumnLimit clang-format uses for the file, before clang-format runs:
- A paragraph is the run of standalone `// ` lines at one column between blank `//` lines and list items, split where
  its author ended a line on purpose (prose.deliberate_part). A list item ("- ", "1. ") and its indented continuation
  lines are a paragraph of their own, rewrapped with a hanging indent.
- A too-long trailing comment moves onto its own lines above its code line, at that line's indent.
Some lines are left alone, for clang-format: pragma comments (NOLINT, clang-format, IWYU), the lines between
`// clang-format off` and `on`, lines inside a macro's continued lines, lines indented further than their paragraph
(code examples, tables), and lines whose words are too long for the line.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from wrap_comments.prose import ProseLine, Replacement, deliberate_part, paragraph, replaced_source, wrapped

DEFAULT_COLUMN_LIMIT = 120
COLUMN_LIMIT_PATTERN = re.compile(r"^ColumnLimit:\s*(\d+)", re.MULTILINE)
PRAGMA = re.compile(r"//\s*(NOLINT|clang-format\b|IWYU pragma)")
FORMAT_OFF = re.compile(r"//\s*clang-format off\b")
FORMAT_ON = re.compile(r"//\s*clang-format on\b")
# The prefixes a raw string literal's opening quote can follow.
RAW_PREFIX = re.compile(r"(?:u8|[uUL])?R")


@dataclass(frozen=True)
class LineComment:
    """A `//` comment: its row (1-based), its column, and its text from the slashes to the end of the line."""

    row: int
    column: int
    text: str


def line_comments(lines: list[str]) -> dict[int, LineComment]:
    """The `//` comment of each row that has one, past string, character, and raw string literals and block comments."""
    comments: dict[int, LineComment] = {}
    raw_end: str | None = None  # the `)delim"` that closes the raw string being read
    in_block = False
    for row, line in enumerate(lines, start=1):
        index = 0
        while index < len(line):
            if raw_end is not None:
                end = line.find(raw_end, index)
                if end < 0:
                    break
                index, raw_end = end + len(raw_end), None
            elif in_block:
                end = line.find("*/", index)
                if end < 0:
                    break
                index, in_block = end + 2, False
            elif line.startswith("//", index):
                comments[row] = LineComment(row, index, line[index:])
                break
            elif line.startswith("/*", index):
                index, in_block = index + 2, True
            elif line[index] == '"' and RAW_PREFIX.fullmatch(identifier(line, index)):
                opening = line.find("(", index)
                delimiter = line[index + 1 : opening] if opening >= 0 else ""
                raw_end, index = f'){delimiter}"', (opening + 1 if opening >= 0 else len(line))
            elif line[index] in "\"'":
                if line[index] == "'" and identifier(line, index)[:1].isdigit():
                    index += 1  # a digit separator, as in 1'000
                    continue
                index = literal_end(line, index)
            else:
                index += 1
    return comments


def identifier(line: str, index: int) -> str:
    """The identifier or number that ends just before index, or "" if none does."""
    start = index
    while start > 0 and (line[start - 1].isalnum() or line[start - 1] == "_"):
        start -= 1
    return line[start:index]


def literal_end(line: str, index: int) -> int:
    """The index just past the string or character literal that opens at index, or the line's end if it continues."""
    quote, position = line[index], index + 1
    while position < len(line):
        if line[position] == "\\":
            position += 2
        elif line[position] == quote:
            return position + 1
        else:
            position += 1
    return len(line)


def macro_rows(lines: list[str]) -> set[int]:
    """The rows that continue a line ending in a backslash, where no comment line can go above the code."""
    return {row for row in range(2, len(lines) + 1) if lines[row - 2].endswith("\\")}


def format_off_rows(lines: list[str], comments: dict[int, LineComment]) -> set[int]:
    """The rows from each `// clang-format off` through its `// clang-format on`."""
    rows: set[int] = set()
    off = False
    for row in range(1, len(lines) + 1):
        comment = comments.get(row)
        if comment is not None and FORMAT_OFF.match(comment.text):
            off = True
        if off:
            rows.add(row)
        if comment is not None and FORMAT_ON.match(comment.text):
            off = False
    return rows


def column_limit(path: Path) -> int:
    """The ColumnLimit clang-format uses for path, from the .clang-format it finds above it."""
    # The environment's clang-format, beside its Python, which pre-commit and the hook run under `uv run`.
    executable = shutil.which("clang-format", path=str(Path(sys.executable).parent)) or "clang-format"
    completed = subprocess.run(
        [executable, "--dump-config", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    match = COLUMN_LIMIT_PATTERN.search(completed.stdout)
    return int(match.group(1)) if completed.returncode == 0 and match else DEFAULT_COLUMN_LIMIT


def prose_line_from(comment: LineComment, column: int) -> ProseLine | None:
    """The comment as prose at column, or None if it's a blank `//`, a pragma, or no `// ` prose."""
    if comment.column != column or not comment.text.startswith("// ") or PRAGMA.match(comment.text):
        return None
    body = comment.text[3:].rstrip()
    return ProseLine(comment.row, len(body) - len(body.lstrip()), body.strip()) if body.strip() else None


def comment_block_replacement(
    lines: list[str], comments: dict[int, LineComment], skipped: set[int], row: int, limit: int
) -> Replacement | None:
    """The paragraph of a comment block holding row, rewrapped."""
    column = comments[row].column
    prose_lines = {}
    for comment_row, comment in comments.items():
        if comment_row in skipped or lines[comment_row - 1][:column].strip():
            continue
        prose_line = prose_line_from(comment, column)
        if prose_line is not None:
            prose_lines[comment_row] = prose_line
    if row not in prose_lines:
        return None
    members = paragraph(prose_lines, row)
    if members is None:
        return None
    members = deliberate_part(lines, members, row, limit)
    prefix = " " * column + "// "
    new_lines = wrapped(members, prefix, prefix, limit)
    if new_lines is None:
        return None
    return Replacement(members[0].row, members[-1].row, tuple(new_lines))


def trailing_comment_replacement(lines: list[str], comment: LineComment, limit: int) -> Replacement | None:
    """A trailing comment, moved onto its own lines above its code line."""
    if not comment.text.startswith("// ") or PRAGMA.match(comment.text):
        return None
    line = lines[comment.row - 1]
    indent = line[: len(line) - len(line.lstrip())]
    prefix = indent + "// "
    new_lines = wrapped([ProseLine(comment.row, 0, comment.text[3:].strip())], prefix, prefix, limit)
    if new_lines is None:
        return None
    return Replacement(comment.row, comment.row, (*new_lines, line[: comment.column].rstrip()))


def rewrapped_source(source: str, rows: set[int], limit: int) -> str:
    """The source with the paragraph of each given row, and of each too-long comment line, rewrapped to limit."""
    lines = source.splitlines()
    comments = line_comments(lines)
    skipped = macro_rows(lines) | format_off_rows(lines, comments)
    too_long = {row for row in comments if len(lines[row - 1]) > limit}

    replacements: list[Replacement] = []
    for row in sorted((rows | too_long) & comments.keys() - skipped):
        comment = comments[row]
        if not lines[row - 1][: comment.column].strip():
            replacement = comment_block_replacement(lines, comments, skipped, row, limit)
        elif row in too_long:
            replacement = trailing_comment_replacement(lines, comment, limit)
        else:
            replacement = None  # a changed trailing comment that fits
        if replacement is not None:
            replacements.append(replacement)
    return replaced_source(source, lines, replacements)
