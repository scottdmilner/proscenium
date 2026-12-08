"""tools/wrap_comments/ on Python: comments and docstrings rewrapped by paragraph.

Each case of tests/fixtures/wrap_comments/long_lines.py is prose the tool rewraps to fit, or a line it leaves alone,
which says "left alone"; so is each paragraph of ragged_lines.py, which --changed refills. The tool runs on a copy,
without its file-level noqa, under a ruff config of 120 columns: outside Git, where every row counts as changed, and in
a repository of its own, where only the rows changed from HEAD do.
"""

from __future__ import annotations

import ast
import io
import json
import subprocess
import sys
import tokenize
from pathlib import Path

import pytest

from wrap_comments.cli import main

FIXTURE = Path(__file__).parents[1] / "fixtures" / "wrap_comments" / "long_lines.py"
RAGGED_FIXTURE = FIXTURE.with_name("ragged_lines.py")
LINE_LENGTH = 120
LEFT_ALONE = "left alone"
REFILLED = "refilled"


@pytest.fixture
def long_lines(tmp_path: Path) -> Path:
    """A copy of the fixture without its file-level noqa, so ruff flags its long lines, under a 120-column config."""
    (tmp_path / "ruff.toml").write_text(f"line-length = {LINE_LENGTH}\n")
    copy = tmp_path / "long_lines.py"
    copy.write_text(FIXTURE.read_text().split("\n", 1)[1])
    return copy


@pytest.fixture
def ragged_lines(tmp_path: Path) -> Path:
    """A copy of the ragged fixture without its file-level noqa, under a 120-column config."""
    (tmp_path / "ruff.toml").write_text(f"line-length = {LINE_LENGTH}\n")
    copy = tmp_path / "ragged_lines.py"
    copy.write_text(RAGGED_FIXTURE.read_text().split("\n", 1)[1])
    return copy


def flagged_lines(path: Path) -> list[str]:
    """The lines of path that ruff flags as too long."""
    completed = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--select", "E501", "--output-format", "json", "--exit-zero", path],
        capture_output=True,
        text=True,
        check=True,
    )
    lines = path.read_text().splitlines()
    return [lines[violation["location"]["row"] - 1] for violation in json.loads(completed.stdout)]


def comment_words(source: str) -> list[str]:
    """The words of every comment in source, in order."""
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return [word for token in tokens if token.type == tokenize.COMMENT for word in token.string[1:].split()]


def code_without_layout(source: str) -> str:
    """The source's syntax tree, with each docstring's whitespace collapsed, so only its words count."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            node.value = " ".join(node.value.split())
    return ast.dump(tree)


def test_only_lines_left_alone_stay_too_long(long_lines: Path) -> None:
    before = long_lines.read_text()
    left_alone = [line for line in flagged_lines(long_lines) if LEFT_ALONE in line]
    assert len(left_alone) < len(flagged_lines(long_lines))  # the fixture has prose to rewrap, too

    main([str(long_lines)])

    assert flagged_lines(long_lines) == left_alone
    after = long_lines.read_text()
    assert all(line in after.splitlines() for line in left_alone)
    assert code_without_layout(after) == code_without_layout(before)
    assert comment_words(after) == comment_words(before)


def test_paragraph_shapes(long_lines: Path) -> None:
    main([str(long_lines)])
    lines = long_lines.read_text().splitlines()

    # A rewrapped paragraph's lines stay prose at the block's column, and the next paragraph stays as it was.
    first = next(index for index, line in enumerate(lines) if line.startswith("# A comment block's first paragraph"))
    separator = lines.index("#", first)
    assert separator - first >= 2
    assert all(line.startswith("# ") and not line.startswith("#  ") for line in lines[first:separator])
    assert lines[separator + 1] == "# A second paragraph, short, which stays as it is."

    # A list item keeps its marker, and its continuation lines its hanging indent; the next item stays as it was.
    item = next(index for index, line in enumerate(lines) if line.startswith("# - The first item"))
    next_item = lines.index("# - The second item, which stays as it is.", item)
    assert next_item - item >= 2
    assert all(line.startswith("#   ") and not line.startswith("#    ") for line in lines[item + 1 : next_item])

    # A trailing comment moves above its code line, at its indent.
    code = lines.index("        value,")
    opening = lines.index("    values = [")
    assert lines[opening + 1].startswith("        # a trailing comment")
    assert all(line.startswith("        # ") for line in lines[opening + 1 : code])

    # A docstring's description paragraph wraps at the docstring's indent; the closing quotes stay on their own line.
    description = next(index for index, line in enumerate(lines) if "The description's paragraph" in line)
    assert lines[description + 1].startswith("    ") and not lines[description + 1].startswith("     ")
    assert lines[description + 2] == '    """'


def test_rewrap_is_stable(long_lines: Path) -> None:
    main([str(long_lines)])
    once = long_lines.read_text()
    main([str(long_lines)])
    assert long_lines.read_text() == once


def test_a_file_that_fits_is_untouched(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "ruff.toml").write_text(f"line-length = {LINE_LENGTH}\n")
    fits = tmp_path / "fits.py"
    fits.write_text(FIXTURE.read_text())  # its file-level noqa keeps ruff from flagging anything
    main([str(fits)])
    assert fits.read_text() == FIXTURE.read_text()
    assert capsys.readouterr().out == ""


def paragraph_holding(lines: list[str], text: str) -> list[str]:
    """The lines from the one holding text through the end of its sentence, the shape of each refilled case."""
    first = next(index for index, line in enumerate(lines) if text in line)
    last = next(index for index in range(first, len(lines)) if lines[index].rstrip().endswith("."))
    return lines[first : last + 1]


def is_filled(paragraph: list[str]) -> bool:
    """Whether no line of paragraph but its last could have taken the next line's first word."""
    return all(
        len(line) + 1 + len(below.split()[1 if below.lstrip().startswith("#") else 0]) > LINE_LENGTH
        for line, below in zip(paragraph, paragraph[1:], strict=False)
    )


def run_git(directory: Path, *arguments: str) -> None:
    """Run a Git command in directory, as a committer with no global config."""
    subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *arguments],
        cwd=directory,
        check=True,
        capture_output=True,
    )


def test_changed_paragraphs_are_refilled(ragged_lines: Path) -> None:
    before = ragged_lines.read_text()
    main(["--changed", str(ragged_lines)])
    after = ragged_lines.read_text()
    lines = after.splitlines()

    for line in before.splitlines():
        if LEFT_ALONE in line:
            assert line in lines
    for text in (
        "A paragraph of the docstring, refilled",
        "A comment block's paragraph, refilled",
        "- The first item, refilled",
        "A paragraph of a function's docstring, refilled",
    ):
        paragraph = paragraph_holding(lines, text)
        assert is_filled(paragraph), paragraph
        assert len(paragraph) < len(paragraph_holding(before.splitlines(), text))
    assert code_without_layout(after) == code_without_layout(before)
    assert comment_words(after) == comment_words(before)


def test_only_changed_paragraphs_are_refilled(ragged_lines: Path) -> None:
    directory = ragged_lines.parent
    run_git(directory, "init", "--quiet")
    run_git(directory, "add", "ragged_lines.py", "ruff.toml")
    run_git(directory, "commit", "--quiet", "-m", "fixture")
    committed = ragged_lines.read_text()

    # An edit to the function's docstring alone: the comment block, unchanged since HEAD, keeps its ragged lines.
    ragged_lines.write_text(committed.replace("    at the docstring's indent.", "    at its indent."))
    main(["--changed", str(ragged_lines)])
    lines = ragged_lines.read_text().splitlines()

    assert "    A paragraph of a function's docstring, refilled, at its indent." in lines
    assert "# first lines end short" in lines


def test_a_file_whose_noqa_covers_line_length_is_untouched(tmp_path: Path) -> None:
    (tmp_path / "ruff.toml").write_text(f"line-length = {LINE_LENGTH}\n")
    ragged = tmp_path / "ragged_lines.py"
    ragged.write_text(RAGGED_FIXTURE.read_text())  # its file-level noqa keeps ruff from checking its lines' length
    main(["--changed", str(ragged)])
    assert ragged.read_text() == RAGGED_FIXTURE.read_text()
