"""The fallback translator's builder: a placeholder's copy draws its bounds as a box (MODEL-04).

A marker's object holds no data (MODEL-05), so the pipeline asks for none.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import bpy

from .bounds_mesh import fill_bounds_mesh

if TYPE_CHECKING:
    from collections.abc import Sequence


class PlaceholderBuilder:
    """Builds the bounds mesh a placeholder's copy draws: the fallback translator's builder.

    Its planner half is planner/translators/placeholder/.
    """

    translator: str = "placeholder"

    def new(self, name: str) -> bpy.types.Mesh:
        """An empty mesh named name."""
        return bpy.data.meshes.new(name)

    def fill(self, datablock: bpy.types.Mesh, bounds: Sequence[float]) -> None:
        """The placeholder's bounds as a bounds mesh."""
        fill_bounds_mesh(datablock, bounds)
