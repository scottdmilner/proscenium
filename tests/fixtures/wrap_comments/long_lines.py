# ruff: noqa: E501
"""Lines too long for 120 columns, for tests/bpy_free/test_wrap_python_comments.py, which drops the line above first.

Each case's lines are either prose that the tools/wrap_comments/ package rewraps, or lines it keeps as they are, whose words say so.
This paragraph is the module docstring's description, long enough that its second line runs past the limit of 120 columns.

    uv run python -m wrap_comments FILE...   # an indented example, left alone though it runs past the limit of 120 columns
"""

from __future__ import annotations

# A comment block's first paragraph, long enough that its first line runs past the limit of 120 columns, so the whole of it
# is rewrapped.
#
# A second paragraph, short, which stays as it is.

# A list in a comment block, whose first item is long enough that it runs past the limit of 120 columns, with a hanging indent:
# - The first item, long enough with its continuation line that it runs past the limit of 120 columns when it is wrapped.
#   Its continuation line.
# - The second item, which stays as it is.

# An example in a comment block, indented further than its paragraph:
#     uv run python -m wrap_comments --this-example-line-is-left-alone-though-it-runs-past-the-limit FILE...


def documented(value: int) -> int:
    """A summary line that is left alone, since a docstring's summary must stay one line however far it runs past 120 columns.

    The description's paragraph, long enough that it runs past the limit of 120 columns, so the whole paragraph is rewrapped.
    """
    values = [
        value,  # a trailing comment, long enough that its line runs past the limit of 120 columns, so it moves above its line
    ]
    message = "a string literal in code, left alone though its line runs past the limit of 120 columns, as ruff format leaves it"
    return sum(values) + len(message)
