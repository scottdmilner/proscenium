"""F-MESH-VALIDITY's generator: each mesh's outcome as geometry.md's Mesh Cases classify it.

mesh_validity copies Scene.GEOMETRY, opens mesh_validity.usda as the caller's live stage, and yields each mesh's
outcome, written out from the layer by hand: whether it is drawn, a placeholder box or marker, or not drawn; the
diagnostic codes its prim reports, each once; its drawn copies; for a drawn mesh, the faces Blender keeps; and, where
the case checks them, their corners.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from fixtures.scenes import Scene, copy_scene
from support.usd import open_stage_without_cache

from .common import WORLD, MeshForm, code_set

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from pxr import Usd

    from fixtures.edit_sequence import CopyIdentity


@dataclass(frozen=True)
class MeshOutcome:
    """A mesh prim's classification, and what its drawn copies hold where the case checks it."""

    form: MeshForm
    codes: frozenset[str]  # each reported once for the prim, whatever its copy count
    copies: tuple[CopyIdentity, ...] = ()
    # Blender's faces, as the source faces they come from, in order; given for every drawn mesh.
    kept_faces: tuple[int, ...] | None = None
    # Each Blender face's points, in Blender's corner order; None where the case doesn't check them.
    face_points: tuple[tuple[int, ...], ...] | None = None
    # A primvar's values on Blender's faces or corners, by name, where the case checks them.
    primvar_values: dict[str, tuple[float, ...]] = field(default_factory=dict)
    # Blender faces in the materialBind subset of that name, where the case checks them.
    subset_faces: dict[str, tuple[int, ...]] = field(default_factory=dict)
    hole_faces: tuple[bool, ...] | None = None  # proscenium_hole per Blender face; None: no hole attribute
    double_sided: bool = False  # as the plan holds it; every mesh shows both sides


@dataclass
class MeshValidityScene:
    root_layer_path: Path
    stage: Usd.Stage  # the caller's live stage
    meshes: dict[str, MeshOutcome]  # by mesh prim path; a prototype's mesh by its path under the class


@contextmanager
def mesh_validity(dest: Path) -> Generator[MeshValidityScene]:
    """F-MESH-VALIDITY: see scenes/geometry/mesh_validity.usda."""
    root = copy_scene(Scene.GEOMETRY, dest) / "mesh_validity.usda"
    mesh, box, marker = MeshForm.MESH, MeshForm.BOX, MeshForm.MARKER
    invalid = code_set("invalid-mesh")
    # By name under World; each is drawn once, at its own path.
    by_name = {
        "Plain": MeshOutcome(mesh, code_set(), kept_faces=(0,), face_points=((0, 1, 2, 3),)),
        "NoPoints": MeshOutcome(box, invalid),
        "EmptyPoints": MeshOutcome(marker, invalid),
        "DoublePoints": MeshOutcome(box, invalid),
        "NonfinitePoint": MeshOutcome(box, invalid),
        "NonfiniteUnbounded": MeshOutcome(marker, invalid),
        "NegativeCount": MeshOutcome(box, invalid),
        "CountsDontSum": MeshOutcome(box, invalid),
        "WrappingCounts": MeshOutcome(box, invalid),
        "IndexOutOfRange": MeshOutcome(box, invalid),
        "NegativeIndex": MeshOutcome(box, invalid),
        "InvertedExtent": MeshOutcome(marker, invalid),
        "ShortFaces": MeshOutcome(
            mesh,
            code_set("invalid-faces"),
            kept_faces=(0, 4),
            face_points=((0, 1, 2, 3), (3, 4, 5)),
            primvar_values={"faceValue": (10.0, 14.0), "cornerValue": (0.0, 1.0, 2.0, 3.0, 7.0, 8.0, 9.0)},
            subset_faces={"Kept": (1,)},
        ),
        "RepeatedPoint": MeshOutcome(mesh, code_set("faces-left-out"), kept_faces=(1,), face_points=((0, 2, 3),)),
        "DuplicateFaces": MeshOutcome(
            mesh, code_set("faces-left-out"), kept_faces=(0, 3), face_points=((0, 1, 2), (0, 2, 3))
        ),
        "PermutedFace": MeshOutcome(mesh, code_set(), kept_faces=(0, 1), face_points=((0, 1, 2, 3), (0, 2, 1, 3))),
        "Degenerate": MeshOutcome(
            mesh, code_set(), kept_faces=(0, 1, 2), face_points=((0, 1, 2), (3, 4, 5), (6, 7, 8, 9))
        ),
        "LeftHanded": MeshOutcome(
            mesh,
            code_set(),
            kept_faces=(0,),
            face_points=((0, 3, 2, 1),),
            primvar_values={"cornerValue": (0.0, 3.0, 2.0, 1.0)},
        ),
        "SingleSided": MeshOutcome(mesh, code_set(), kept_faces=(0,)),
        "DoubleSided": MeshOutcome(mesh, code_set(), kept_faces=(0,), double_sided=True),
        "Holes": MeshOutcome(mesh, code_set("hole-faces"), kept_faces=(0, 1, 2), hole_faces=(False, True, False)),
        "SubdividedHoles": MeshOutcome(
            mesh, code_set("hole-faces"), kept_faces=(0, 1, 2), hole_faces=(False, True, False)
        ),
        "LeftOutHole": MeshOutcome(mesh, code_set("faces-left-out"), kept_faces=(0,), face_points=((0, 1, 2),)),
        "BadHoleIndex": MeshOutcome(mesh, code_set("invalid-mesh-tags"), kept_faces=(0, 1)),
        "NonfiniteTransform/Hidden": MeshOutcome(MeshForm.NOT_DRAWN, code_set("invalid-transform")),
    }
    meshes = {
        f"{WORLD}/{name}": replace(outcome, copies=((f"{WORLD}/{name}", ()),)) for name, outcome in by_name.items()
    }
    # The prototype's mesh, drawn through both instances: two copies, one diagnostic.
    instances = ("InvalidInstanceA", "InvalidInstanceB")
    meshes["/InvalidPrototype/Broken"] = MeshOutcome(
        box, invalid, tuple((f"{WORLD}/{name}/Broken", (f"{WORLD}/{name}",)) for name in instances)
    )
    yield MeshValidityScene(root_layer_path=root, stage=open_stage_without_cache(root), meshes=meshes)
