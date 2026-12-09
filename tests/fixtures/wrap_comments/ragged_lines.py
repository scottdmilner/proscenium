# ruff: noqa: E501
"""Ragged comments and docstrings, for tests/bpy_free/test_wrap_python_comments.py, which drops the line above first.

Each paragraph is either prose that tools/wrap_comments/ refills with --changed, which says "refilled", or lines it
keeps as they are, which say "left alone". The noqa above keeps the wrapper from refilling this file when it's edited.
A paragraph of the docstring, refilled, whose lines
an edit left ragged.
"""

from __future__ import annotations

# A comment block's paragraph, refilled, whose
# first lines end short
# of the limit mid-sentence, so the wrapper joins them up to the limit of 120 columns.
# A sentence that ends short of the limit, where the next word would have fit, is left alone.
# So is this paragraph, which follows it without a blank line.
#
# A list, whose introduction ends in a colon, so its items stay apart from it, left alone:
# - The first item, refilled, whose continuation line
#   keeps its hanging indent.
# - The second item, left alone.


def documented(value: int) -> int:
    """A summary line, left alone.

    A paragraph of a function's docstring, refilled,
    at the docstring's indent.
    """
    return value + 1  # a trailing comment that fits, left alone on its line
