"""The schema translators' builders (M8 plan, settled 7): each translator's half that runs in Blender.

A translator is a pair: its planner half (planner/translators/) fills its content table in the plan, and its builder,
here, builds the datablock its copies draw from it, the copy pipeline making the object around it. Each builder names
its translator, as the planner does (Plan.translator_names, Plan.copy_translator_indices), and builders_for gives the
builders in that order. The application layer reaches a builder only through this registry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from .bounds_mesh import corners
from .mesh import MeshBuilder
from .placeholder import PlaceholderBuilder

if TYPE_CHECKING:
    from collections.abc import Sequence

    import bpy


class Builder(Protocol):
    """What a translator's builder does: makes the datablock its copies draw, then fills it from the plan.

    Making and filling are apart so the pipeline holds the datablock in its prepared work before anything can fail
    (TXN-08). Provisional until M8's content: the stub application layer draws every copy as its local bounds.
    """

    translator: str  # its translator's name, as the planner gives it

    def new(self, name: str) -> bpy.types.Mesh:
        """The datablock, named name and empty."""
        ...

    def fill(self, datablock: bpy.types.Mesh, bounds: Sequence[float]) -> None:
        """Fill the datablock new made, here from the copy's local bounds as (min x, y, z, max x, y, z)."""
        ...


BUILDERS: dict[str, Builder] = {builder.translator: builder for builder in (MeshBuilder(), PlaceholderBuilder())}


def builders_for(translator_names: Sequence[str]) -> tuple[Builder, ...]:
    """Each translator's builder, in the order of translator_names. KeyError: a translator with no builder."""
    return tuple(BUILDERS[name] for name in translator_names)


__all__ = ["BUILDERS", "Builder", "builders_for", "corners"]
