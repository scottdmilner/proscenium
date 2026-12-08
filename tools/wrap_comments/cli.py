"""The comment wrapper's command: which files are Python and which C++, and which of their rows to rewrap."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from wrap_comments import cpp_comments, python_comments

PYTHON_SUFFIXES = frozenset({".py", ".pyi"})
CPP_SUFFIXES = frozenset({".cpp", ".cc", ".cxx", ".h", ".hh", ".hpp"})
CHANGED_FLAG = "--changed"
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def changed_rows(path: Path, row_count: int) -> set[int]:
    """The rows of path that differ from Git's HEAD, and those beside lines deleted from it; all if it's untracked."""
    directory = path.parent
    tracked = subprocess.run(
        ["git", "-C", str(directory), "ls-files", "--error-unmatch", path.name], capture_output=True, check=False
    )
    diff = subprocess.run(
        ["git", "-C", str(directory), "diff", "--no-ext-diff", "--no-color", "-U0", "HEAD", "--", path.name],
        capture_output=True,
        text=True,
        check=False,
    )
    if tracked.returncode != 0 or diff.returncode != 0:
        return set(range(1, row_count + 1))
    rows: set[int] = set()
    for match in HUNK.finditer(diff.stdout):
        start, count = int(match.group(1)), int(match.group(2) or "1")
        # A deletion's hunk starts at the row above it; the rows on both sides of it are its paragraph's, if any.
        rows.update(range(start, start + count) if count else (start, start + 1))
    return rows


def rewrite(path: Path, new_source: str, source: str) -> None:
    """Write new_source to path if it differs from source, printing the path."""
    if new_source != source:
        path.write_text(new_source, encoding="utf-8")
        print(f"rewrapped {path}")


def main(arguments: list[str]) -> int:
    """Rewrap the comments of each Python and C++ file in arguments, printing each file it changes.

    Every file's too-long comment lines are rewrapped; with --changed, its paragraphs changed from HEAD too, in Python
    only where ruff checks line length.
    """
    changed = CHANGED_FLAG in arguments
    paths = [Path(argument).resolve() for argument in arguments if argument != CHANGED_FLAG]

    python_paths = [path for path in paths if path.suffix in PYTHON_SUFFIXES]
    if python_paths:
        names = [str(path) for path in python_paths]
        flagged = python_comments.flagged_rows(names)
        checked = python_comments.checked_rows(names) if changed else {}
        for path in python_paths:
            source = path.read_text(encoding="utf-8")
            limit, too_long = flagged.get(path, (None, set()))
            # Only the changed rows ruff holds to its limit, so a file it excludes, or a fixture of too-long lines whose
            # noqa covers E501, keeps its lines.
            rows = changed_rows(path, len(source.splitlines())) & checked.get(path, set()) if changed else set()
            if too_long or rows:
                limit = limit or python_comments.line_length(path)
                rewrite(path, python_comments.rewrapped_source(source, rows, too_long, limit), source)

    for path in (path for path in paths if path.suffix in CPP_SUFFIXES):
        source = path.read_text(encoding="utf-8")
        rows = changed_rows(path, len(source.splitlines())) if changed else set()
        rewrite(path, cpp_comments.rewrapped_source(source, rows, cpp_comments.column_limit(path)), source)
    return 0
