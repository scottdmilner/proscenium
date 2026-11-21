"""What M8's geometry fixtures share: the stage's root, a mesh's form, and a set of diagnostic codes."""

from __future__ import annotations

from enum import StrEnum

WORLD = "/World"


class MeshForm(StrEnum):
    """What stands for a mesh's drawn copies."""

    MESH = "mesh"
    BOX = "box"  # a placeholder box of its usable bounds
    MARKER = "marker"  # a placeholder with no usable bounds
    NOT_DRAWN = "not drawn"  # a nonfinite world transform


def code_set(*codes: str) -> frozenset[str]:
    """The diagnostic codes given, as a set."""
    return frozenset(codes)
