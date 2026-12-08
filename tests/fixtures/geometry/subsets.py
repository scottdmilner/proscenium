"""F-GEOM-SUBSETS' generator: each mesh's material slots, as geometry.md's Face Subsets assigns them.

geom_subsets opens geom_subsets.usda as the caller's live stage and yields each mesh's slots and each face's slot at
each time code, and its codes.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from fixtures.scenes import Scene, copy_scene
from support.usd import open_stage_without_cache

from .common import WORLD, code_set

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from pxr import Usd


@dataclass(frozen=True)
class SubsetMesh:
    """A mesh's material slots from its materialBind subsets, and the slot of each face, at the time codes given."""

    slots: tuple[str | None, ...]  # each slot's subset by name; slot 0, None, is the mesh's own binding
    face_slots: dict[float, tuple[int, ...]]  # by time code: each face's slot
    codes: frozenset[str]


@dataclass
class GeomSubsetsScene:
    root_layer_path: Path
    stage: Usd.Stage  # the caller's live stage
    meshes: dict[str, SubsetMesh]  # by mesh prim path
    time_codes: tuple[float, ...]  # the time codes each mesh's face_slots names


@contextmanager
def geom_subsets(dest: Path) -> Generator[GeomSubsetsScene]:
    """F-GEOM-SUBSETS: see scenes/geometry/geom_subsets.usda."""
    root = copy_scene(Scene.GEOMETRY, dest) / "geom_subsets.usda"
    times = (0.0, 10.0)

    def still(slots: tuple[str | None, ...], faces: tuple[int, ...], *codes: str) -> SubsetMesh:
        return SubsetMesh(slots, dict.fromkeys(times, faces), code_set(*codes))

    meshes = {
        "Partition": still((None, "Bottom", "Top"), (1, 1, 2, 2)),
        "NonOverlapping": still((None, "Left", "Upper"), (1, 0, 2, 0)),
        "PartitionGap": still((None, "Bottom", "Corner"), (1, 1, 2, 0), "invalid-subset"),
        "Overlapping": still((None, "Alpha", "Zeta"), (1, 1, 2, 0), "overlapping-subsets"),
        "PointSubset": still((None, "Faces"), (0, 0, 0, 1), "unsupported-subset"),
        "OutOfRange": still((None, "Valid"), (0, 1, 0, 0), "invalid-subset"),
        "OtherFamily": still((None,), (0, 0, 0, 0)),
        "RepeatedFace": still((None, "Bottom"), (1, 1, 0, 0)),
        "RepeatedNonOverlapping": still((None, "Bottom"), (1, 1, 0, 0), "invalid-subset"),
        "TimeSampledPartition": SubsetMesh(
            (None, "Bottom", "Top"), {0.0: (1, 1, 2, 2), 10.0: (1, 1, 1, 2)}, code_set()
        ),
    }
    yield GeomSubsetsScene(
        root_layer_path=root,
        stage=open_stage_without_cache(root),
        meshes={f"{WORLD}/{name}": mesh for name, mesh in meshes.items()},
        time_codes=times,
    )
