"""The mesh translator's builder. Provisional until M8's content: a mesh's copy draws its content's extent as a box."""

from __future__ import annotations

from typing import TYPE_CHECKING

import bpy

from .bounds_mesh import fill_bounds_mesh

if TYPE_CHECKING:
    from collections.abc import Sequence


class MeshBuilder:
    """Builds the mesh a mesh's copy draws: the mesh translator's builder (planner/translators/mesh/)."""

    translator: str = "mesh"

    def new(self, name: str) -> bpy.types.Mesh:
        """An empty mesh named name."""
        return bpy.data.meshes.new(name)

    def fill(self, datablock: bpy.types.Mesh, bounds: Sequence[float]) -> None:
        """The content's extent as a bounds mesh, or no vertices for none."""
        fill_bounds_mesh(datablock, bounds)
