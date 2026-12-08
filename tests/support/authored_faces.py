"""A USD mesh's faces as its layer authors them, and a face's points in Blender's order.

Tests derive what Blender holds from these and the spec, never from the planner's output.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pxr import UsdGeom


def authored_faces(mesh: UsdGeom.Mesh) -> list[tuple[int, ...]]:
    """Each source face's points, as authored at the default time code."""
    # As lists: a VtIntArray's empty slice is None.
    counts, indices = list(mesh.GetFaceVertexCountsAttr().Get()), list(mesh.GetFaceVertexIndicesAttr().Get())
    faces, start = [], 0
    for count in counts:
        faces.append(tuple(indices[start : start + count]))
        start += count
    return faces


def blender_face_points(points: tuple[int, ...], left_handed: bool) -> tuple[int, ...]:
    """A face's points in Blender's order: reversed for a left-handed mesh, keeping its first corner."""
    return (points[0], *reversed(points[1:])) if left_handed else points
