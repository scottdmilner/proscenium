"""F-VARYING-MESH's generator: how each mesh varies over time, its form at each time code, and what shares.

varying_mesh opens varying_mesh.usda as the caller's live stage and yields what of each mesh varies, its form at each
time code, the meshes that share, the synchronized time code, and groupings of time codes to cache.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from fixtures.scenes import Scene, copy_scene
from support.time_codes import TimeVariation
from support.usd import open_stage_without_cache

from .common import WORLD, MeshForm

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from pxr import Usd


class MeshVariation(StrEnum):
    """What of a mesh's content varies over time."""

    POINTS = "points"
    TOPOLOGY = "topology"  # face counts or indices, so topology-dependent data is replaced, not kept
    NORMALS = "normals"
    PRIMVARS = "primvars"


@dataclass(frozen=True)
class VaryingMesh:
    """How a mesh varies, and the time codes it is a placeholder at."""

    varying: frozenset[MeshVariation]
    box_from: tuple[float, float] | None = None  # [start, end): a box of its extent there; None: drawn at every one
    # At the default time code, where an attribute authored only as time samples has no value: a mesh without points
    # is a marker, having no extent, and one whose counts don't match its missing indices a box of its extent.
    default_form: MeshForm = MeshForm.MESH


@dataclass
class VaryingMeshScene:
    root_layer_path: Path
    stage: Usd.Stage  # the caller's live stage
    variation: TimeVariation
    meshes: dict[str, VaryingMesh]  # by mesh prim path
    shared: tuple[frozenset[str], ...]  # the meshes sharing one Blender mesh, each group of more than one
    synchronized: float  # the time code a test synchronizes at before caching
    cache_groupings: tuple[tuple[tuple[float, ...], ...], ...]  # as F-TIME-VARIATIONS': each grouping one display

    def form(self, path: str, time_code: float | None) -> MeshForm:
        """A mesh's form at a time code: a box where its topology is invalid, else a mesh."""
        if time_code is None:
            return self.meshes[path].default_form
        box_from = self.meshes[path].box_from
        inside = box_from is not None and box_from[0] <= time_code < box_from[1]
        return MeshForm.BOX if inside else MeshForm.MESH


@contextmanager
def varying_mesh(dest: Path) -> Generator[VaryingMeshScene]:
    """F-VARYING-MESH: see scenes/geometry/varying_mesh.usda."""
    root = copy_scene(Scene.GEOMETRY, dest) / "varying_mesh.usda"
    points, topology, normals, primvars = (
        MeshVariation.POINTS,
        MeshVariation.TOPOLOGY,
        MeshVariation.NORMALS,
        MeshVariation.PRIMVARS,
    )
    meshes = {
        "MovingPoints": VaryingMesh(frozenset({points}), default_form=MeshForm.MARKER),
        # At the default time code, its points and no faces: a mesh with nothing to draw.
        "ChangingTopology": VaryingMesh(frozenset({topology, primvars})),
        "GrowingPoints": VaryingMesh(frozenset({points, topology}), default_form=MeshForm.MARKER),
        "VaryingNormals": VaryingMesh(frozenset({normals})),
        "VaryingPrimvar": VaryingMesh(frozenset({primvars})),
        "InvalidAtTen": VaryingMesh(frozenset({topology}), box_from=(10.0, 20.0), default_form=MeshForm.BOX),
        "TwinA": VaryingMesh(frozenset({points}), default_form=MeshForm.MARKER),
        "TwinB": VaryingMesh(frozenset({points}), default_form=MeshForm.MARKER),
        "StillA": VaryingMesh(frozenset()),
        "StillB": VaryingMesh(frozenset()),
    }
    yield VaryingMeshScene(
        root_layer_path=root,
        stage=open_stage_without_cache(root),
        variation=TimeVariation(
            start=0.0, end=20.0, authored_sample_time_codes=(0.0, 10.0, 20.0), transitions=(10.0, 20.0)
        ),
        meshes={f"{WORLD}/{name}": mesh for name, mesh in meshes.items()},
        shared=(frozenset({f"{WORLD}/StillA", f"{WORLD}/StillB"}),),
        synchronized=0.0,
        # One call, the same time codes one at a time in another order, and two calls; 12.5 is a subframe.
        cache_groupings=(
            ((5.0, 10.0, 12.5, 15.0, 20.0),),
            ((20.0,), (12.5,), (5.0,), (15.0,), (10.0,)),
            ((15.0, 5.0), (20.0, 12.5, 10.0)),
        ),
    )
