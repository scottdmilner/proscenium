"""tools/wrap_cpp_comments.py, which rewraps C++ `//` comments by paragraph before clang-format.

Each paragraph of tests/fixtures/wrap_comments/comments.cpp is prose the tool refills, which says "refilled", or lines
it keeps as they are, which say "left alone". The tool runs on a copy, under a .clang-format of 120 columns: outside
Git, where every row counts as changed, and in a repository of its own, where only the rows changed from HEAD do.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import wrap_cpp_comments

FIXTURE = Path(__file__).parents[1] / "fixtures" / "wrap_comments" / "comments.cpp"
COLUMN_LIMIT = 120
LEFT_ALONE = "left alone"
# The first words of each paragraph the fixture says is refilled, after the tool's run.
REFILLED_STARTS = (
    "A paragraph left ragged by an edit",
    "A paragraph with a line too long",
    "- The first item, refilled",
    "A ragged paragraph, refilled",
    "An indented paragraph, refilled",
)
CLANG_FORMAT = shutil.which("clang-format", path=str(Path(sys.executable).parent)) or "clang-format"


@pytest.fixture
def comments(tmp_path: Path) -> Path:
    """A copy of the fixture, under a .clang-format of 120 columns."""
    (tmp_path / ".clang-format").write_text(f"BasedOnStyle: Google\nColumnLimit: {COLUMN_LIMIT}\n")
    copy = tmp_path / "comments.cpp"
    shutil.copyfile(FIXTURE, copy)
    return copy


def paragraphs(lines: list[str]) -> list[list[str]]:
    """The fixture's runs of standalone `// ` lines, split at blank `//` lines, list items, and code."""
    runs: list[list[str]] = [[]]
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("// ") or stripped.startswith("// - "):
            runs.append([])
        if stripped.startswith("// "):
            runs[-1].append(line)
    return [run for run in runs if run]


def tokens(source: str) -> list[str]:
    """The source's whitespace-separated tokens but `//`, sorted: what no rewrapping changes."""
    return sorted(token for token in source.split() if token != "//")


def code_lines(source: str) -> list[str]:
    """The source's lines that aren't comment lines."""
    return [line for line in source.splitlines() if not line.strip().startswith("//")]


def run_git(directory: Path, *arguments: str) -> None:
    """Run a Git command in directory, as a committer with no global config."""
    subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *arguments],
        cwd=directory,
        check=True,
        capture_output=True,
    )


def test_outside_git_every_paragraph_is_refilled_or_left_alone(comments: Path) -> None:
    before = comments.read_text()
    wrap_cpp_comments.main(["--changed", str(comments)])
    after = comments.read_text()
    lines = after.splitlines()

    # Every line a case says is left alone is still there, as it was.
    for line in before.splitlines():
        if LEFT_ALONE in line:
            assert line in lines

    # No comment line runs past the limit but those left alone.
    assert [line for line in lines if len(line) > COLUMN_LIMIT and "//" in line] == [
        line for line in lines if len(line) > COLUMN_LIMIT and LEFT_ALONE in line and "//" in line
    ]

    # Each refilled paragraph is filled: no line but its last could have taken the next line's first word.
    for start in REFILLED_STARTS:
        run = next(run for run in paragraphs(lines) if run[0].strip().removeprefix("// ").startswith(start))
        # Each of the fixture's refilled paragraphs ends at its first line that ends a sentence.
        end = next(index for index, line in enumerate(run) if line.endswith("."))
        for line, below in zip(run[:end], run[1 : end + 1], strict=True):
            next_word = below.split("//", 1)[1].split()[0]
            assert len(line) + 1 + len(next_word) > COLUMN_LIMIT, line

    # The ragged paragraphs each became fewer lines; the colon kept the list's items apart; a pragma kept its line.
    assert "// its first lines end short" not in lines
    assert "  // ragged" not in lines
    assert lines[
        lines.index("// - The first item, refilled, whose continuation line keeps its hanging indent.") - 1
    ].endswith("left alone:")
    pragma = next(index for index, line in enumerate(lines) if line.startswith("// NOLINTNEXTLINE"))
    assert lines[pragma + 1].startswith("int Example(")
    assert lines[pragma - 1].startswith("// A ragged paragraph, refilled")

    # The example keeps its lines, though the second would fit on the first.
    example = lines.index("//     uv run python tools/wrap_cpp_comments.py --changed")
    assert lines[example + 1] == "//     packages/proscenium_cook/src/proscenium_cook/tree_cook/graph.cpp"

    # The too-long trailing comment moved above its line, at its indent; the tokens and the other code are as they were.
    url_line = next(index for index, line in enumerate(lines) if line.startswith('  const std::string url = "https'))
    assert lines[url_line - 1].startswith("  // ")
    assert lines[url_line].endswith(";")
    assert tokens(after) == tokens(before)
    old_url_line = next(line for line in code_lines(before) if line.startswith('  const std::string url = "https'))
    assert code_lines(after) == [lines[url_line] if line == old_url_line else line for line in code_lines(before)]


def test_clang_format_keeps_what_it_rewraps(comments: Path) -> None:
    wrap_cpp_comments.main(["--changed", str(comments)])
    rewrapped = comments.read_text()
    completed = subprocess.run(
        [CLANG_FORMAT, f"--assume-filename={comments}"], input=rewrapped, capture_output=True, text=True, check=True
    )
    # clang-format changes nothing, so it neither splits nor joins what the tool wrote.
    assert completed.stdout == rewrapped


def test_rewrap_is_stable(comments: Path) -> None:
    wrap_cpp_comments.main(["--changed", str(comments)])
    once = comments.read_text()
    wrap_cpp_comments.main(["--changed", str(comments)])
    assert comments.read_text() == once


def test_only_changed_paragraphs_and_too_long_lines_are_refilled(comments: Path) -> None:
    directory = comments.parent
    run_git(directory, "init", "--quiet")
    run_git(directory, "add", "comments.cpp", ".clang-format")
    run_git(directory, "commit", "--quiet", "-m", "fixture")
    committed = comments.read_text()

    # An edit to the indented paragraph alone: of the other ragged paragraphs, only the too-long one is refilled.
    edited = committed.replace("  // at the function body's indent.", "  // at the body's indent.")
    comments.write_text(edited)
    wrap_cpp_comments.main(["--changed", str(comments)])
    lines = comments.read_text().splitlines()

    assert "  // ragged" not in lines
    assert "  // An indented paragraph, refilled, left ragged at the body's indent." in lines
    assert "// its first lines end short" in lines  # unchanged since HEAD, and short: left for whoever edits it
    assert "// Its second line." not in lines  # its paragraph's too-long line is refilled whatever changed


def test_without_changed_only_too_long_lines_are_refilled(comments: Path) -> None:
    wrap_cpp_comments.main([str(comments)])
    lines = comments.read_text().splitlines()
    assert "// its first lines end short" in lines
    assert "  // ragged" in lines
    assert all(len(line) <= COLUMN_LIMIT or LEFT_ALONE in line for line in lines if "//" in line)
