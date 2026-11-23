"""F-MESH-SHARING's generator: which meshes share one Blender mesh, by geometry.md's Mesh Content.

mesh_sharing opens mesh_sharing.usda as the caller's live stage and yields the groups of meshes sharing one mesh; every
other mesh has one of its own.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from fixtures.scenes import Scene, copy_scene
from support.usd import open_stage_without_cache

from .common import WORLD

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from pxr import Usd

# Each pair, A and B, and whether its two meshes share.
SHARING_PAIRS = {
    "Equal": True,
    "Points": False,  # a point differs
    "LeftOut": True,  # equal once A's repeated face is left out
    "Reversed": True,  # equal once A's left-handed face is reversed
    "Slots": False,  # A's face is in a materialBind subset
    "Attribute": False,  # A has a primvar B lacks
    "HeldSame": True,  # equal held display colors
    "HeldDiffer": False,  # held display colors that differ
    "Scheme": False,  # unsubdivided beside Catmull-Clark
    "Sided": False,  # doubleSided differs
    "Precision": True,  # double values equal to float ones as Blender holds them
    "PerCopy": True,  # differing only in transform, a constant primvar, material binding, and purpose
}


@dataclass
class MeshSharingScene:
    root_layer_path: Path
    stage: Usd.Stage  # the caller's live stage
    meshes: frozenset[str]  # every mesh prim's path
    shared: frozenset[frozenset[str]]  # the meshes sharing one Blender mesh, each group of more than one


@contextmanager
def mesh_sharing(dest: Path) -> Generator[MeshSharingScene]:
    """F-MESH-SHARING: see scenes/geometry/mesh_sharing.usda."""
    root = copy_scene(Scene.GEOMETRY, dest) / "mesh_sharing.usda"
    meshes = frozenset(f"{WORLD}/{pair}{side}" for pair in SHARING_PAIRS for side in "AB")
    shared = frozenset(
        frozenset({f"{WORLD}/{pair}A", f"{WORLD}/{pair}B"}) for pair, shares in SHARING_PAIRS.items() if shares
    )
    yield MeshSharingScene(root_layer_path=root, stage=open_stage_without_cache(root), meshes=meshes, shared=shared)
