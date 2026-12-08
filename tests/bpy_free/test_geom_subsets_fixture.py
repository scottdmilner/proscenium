"""F-GEOM-SUBSETS states what its layer authors, by USD's own APIs and geometry.md's Face Subsets."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from pxr import Tf, Usd, UsdGeom

from fixtures import geometry

if TYPE_CHECKING:
    from collections.abc import Iterator

FAMILY = "materialBind"
MESH = Tf.Type.Find(UsdGeom.Mesh)


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> Iterator[geometry.GeomSubsetsScene]:
    with geometry.geom_subsets(tmp_path_factory.mktemp("geom_subsets")) as scene:
        yield scene


def _face_slots(mesh: UsdGeom.Mesh, time: float) -> tuple[tuple[str | None, ...], tuple[int, ...], set[str]]:
    """Face Subsets' assignment at a time code: the slots, each face's slot, and the codes reported."""
    faces = len(mesh.GetFaceVertexCountsAttr().Get())
    codes, slots = set(), [None]
    face_slot = [0] * faces
    subsets = sorted(UsdGeom.Subset.GetGeomSubsets(mesh, familyName=FAMILY), key=lambda s: s.GetPrim().GetName())
    covered: list[int] = []
    for subset in subsets:
        if subset.GetElementTypeAttr().Get() != UsdGeom.Tokens.face:
            codes.add("unsupported-subset")
            continue
        indices = list(subset.GetIndicesAttr().Get(Usd.TimeCode(time)) or [])
        if not all(0 <= index < faces for index in indices):
            codes.add("invalid-subset")
            continue
        slots.append(subset.GetPrim().GetName())
        for index in indices:
            covered.append(index)
            if face_slot[index] == len(slots) - 1:
                continue  # listed twice in this subset: in it once, no overlap
            if face_slot[index] == 0:
                face_slot[index] = len(slots) - 1
            else:
                codes.add("overlapping-subsets")
    family_type = UsdGeom.Subset.GetFamilyType(mesh, FAMILY)
    if family_type == UsdGeom.Tokens.partition and sorted(covered) != list(range(faces)):
        codes.add("invalid-subset")  # a partition leaving faces unassigned or covering one twice
    if family_type == UsdGeom.Tokens.nonOverlapping and len(covered) != len(set(covered)):
        codes.add("invalid-subset")  # overlapping subsets, or a face one subset lists twice
    return tuple(slots), tuple(face_slot), codes


def test_meshes_are_every_mesh(scene: geometry.GeomSubsetsScene) -> None:
    meshes = {str(p.GetPath()) for p in scene.stage.Traverse() if p.IsA(MESH)}
    assert set(scene.meshes) == meshes


def test_slots_follow_face_subsets(scene: geometry.GeomSubsetsScene) -> None:
    for path, stated in scene.meshes.items():
        mesh = UsdGeom.Mesh(scene.stage.GetPrimAtPath(path))
        codes: set[str] = set()
        for time in scene.time_codes:
            slots, face_slots, at = _face_slots(mesh, time)
            assert stated.slots == slots, (path, time)
            assert stated.face_slots[time] == face_slots, (path, time)
            codes |= at
        assert stated.codes == codes, path


def test_usd_rejects_the_time_sampled_partition(scene: geometry.GeomSubsetsScene) -> None:
    # The reason no assignment depends on ValidateFamily: it rejects a partition each of whose samples is one.
    mesh = UsdGeom.Imageable(scene.stage.GetPrimAtPath(f"{geometry.WORLD}/TimeSampledPartition"))
    valid, _ = UsdGeom.Subset.ValidateFamily(mesh, UsdGeom.Tokens.face, FAMILY)
    assert not valid


def test_usd_judges_a_repeated_face_by_the_family_type(scene: geometry.GeomSubsetsScene) -> None:
    # Why a face one subset lists twice isn't an overlap, though it breaks a nonOverlapping family (MCLS-59).
    def valid(name: str) -> bool:
        mesh = UsdGeom.Imageable(scene.stage.GetPrimAtPath(f"{geometry.WORLD}/{name}"))
        return bool(UsdGeom.Subset.ValidateFamily(mesh, UsdGeom.Tokens.face, FAMILY)[0])

    assert valid("RepeatedFace")
    assert not valid("RepeatedNonOverlapping")
