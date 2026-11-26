"""A bounds mesh, the eight corners of a local bounding box without faces, which every stub builder draws."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    import bpy


def corners(bounds: Sequence[float]) -> list[tuple[float, float, float]]:
    """The eight corners of (min x, y, z, max x, y, z), or none for no bounds."""
    if not bounds:
        return []
    low, high = bounds[:3], bounds[3:]
    return [(x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]


def fill_bounds_mesh(mesh: bpy.types.Mesh, bounds: Sequence[float]) -> None:
    """Give an empty mesh bounds' corners as its vertices, or none for no bounds."""
    mesh.from_pydata(corners(bounds), [], [])
