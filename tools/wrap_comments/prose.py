"""The comment wrapper's paragraphs, whatever the language: how lines group into them, and how they're rewrapped."""

from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass

LIST_MARKER = re.compile(r"([-*+]|\d+[.)]) +")
SENTENCE_END = re.compile(r"[.;!?][)\"']*$")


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


def deliberate_part(lines: list[str], members: list[ProseLine], row: int, limit: int) -> list[ProseLine]:
    """The part of a paragraph holding row, split after each line its author ended on purpose.

    That's a line ending in a colon, or a sentence that ends short of the limit by more than the next line's first word:
    wrapping would have filled it, so the break is the author's, not an edit's.
    """
    part: list[ProseLine] = []
    for member, below in zip(members, [*members[1:], None], strict=True):
        part.append(member)
        ends_sentence = SENTENCE_END.search(member.text) is not None
        next_word_fits = below is not None and len(lines[member.row - 1]) + 1 + len(below.text.split()[0]) <= limit
        if below is None or member.text.endswith(":") or (ends_sentence and next_word_fits):
            if any(each.row == row for each in part):
                return part
            part = []
    return part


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


def replaced_source(source: str, lines: list[str], replacements: list[Replacement]) -> str:
    """The source's lines with each replacement made, the first one for any row only, and its final newline kept."""
    by_first_row: dict[int, Replacement] = {}
    for replacement in replacements:
        by_first_row.setdefault(replacement.first_row, replacement)
    lines = list(lines)
    # From the bottom up, so each replacement's rows are still where they were.
    for replacement in sorted(by_first_row.values(), key=lambda each: each.first_row, reverse=True):
        lines[replacement.first_row - 1 : replacement.last_row] = replacement.new_lines
    ending = "\n" if source.endswith("\n") else ""
    return "\n".join(lines) + ending
