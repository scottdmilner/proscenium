"""F-MESH-SHARING states which meshes share, derived from its layer by geometry.md's Mesh Content."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy
import pytest
from pxr import Tf, UsdGeom

from fixtures import geometry

if TYPE_CHECKING:
    from collections.abc import Iterator

MESH = Tf.Type.Find(UsdGeom.Mesh)


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> Iterator[geometry.MeshSharingScene]:
    with geometry.mesh_sharing(tmp_path_factory.mktemp("mesh_sharing")) as scene:
        yield scene


def _floats(value: object) -> tuple[float, ...]:
    """Values as Blender holds them: 32-bit floats."""
    return tuple(numpy.asarray(value, dtype=numpy.float32).ravel().tolist())


def _faces(mesh: UsdGeom.Mesh) -> tuple[tuple[int, ...], ...]:
    """The faces Blender keeps, in its corner order.

    Short, repeated-point, and repeated faces are left out, and a left-handed face is reversed keeping its first corner.
    """
    counts, indices = list(mesh.GetFaceVertexCountsAttr().Get()), list(mesh.GetFaceVertexIndicesAttr().Get())
    left_handed = mesh.GetOrientationAttr().Get() == UsdGeom.Tokens.leftHanded
    kept, seen, start = [], set(), 0
    for count in counts:
        face = tuple(indices[start : start + count])
        start += count
        if count < 3 or len(set(face)) < count or frozenset(face) in seen:
            continue
        seen.add(frozenset(face))
        kept.append((face[0], *reversed(face[1:])) if left_handed else face)
    return tuple(kept)


def _content(mesh: UsdGeom.Mesh) -> tuple[object, ...]:
    """Mesh Content's key, for this scene's meshes, each drawn once: what the mesh draws, and nothing a copy holds."""
    subsets = UsdGeom.Subset.GetGeomSubsets(mesh, familyName="materialBind")
    slots = tuple(sorted(tuple(s.GetIndicesAttr().Get()) for s in subsets))
    primvars = UsdGeom.PrimvarsAPI(mesh).GetAuthoredPrimvars()
    attributes = tuple(
        sorted(
            (pv.GetPrimvarName(), pv.GetInterpolation(), _floats(pv.ComputeFlattened()))
            for pv in primvars
            if pv.GetInterpolation() != UsdGeom.Tokens.constant
        )
    )
    held = tuple(
        _floats(pv.ComputeFlattened())
        for pv in primvars
        if pv.GetPrimvarName() == "displayColor" and pv.GetInterpolation() == UsdGeom.Tokens.constant
    )
    return (
        _floats(mesh.GetPointsAttr().Get()),
        _faces(mesh),
        slots,
        attributes,
        held,
        str(mesh.GetSubdivisionSchemeAttr().Get()),
        bool(mesh.GetDoubleSidedAttr().Get()),
    )


def test_meshes_are_every_mesh(scene: geometry.MeshSharingScene) -> None:
    assert scene.meshes == {str(p.GetPath()) for p in scene.stage.Traverse() if p.IsA(MESH)}


def test_shared_follow_mesh_content(scene: geometry.MeshSharingScene) -> None:
    by_key: dict[tuple[object, ...], set[str]] = {}
    for path in scene.meshes:
        by_key.setdefault(_content(UsdGeom.Mesh(scene.stage.GetPrimAtPath(path))), set()).add(path)
    assert scene.shared == {frozenset(group) for group in by_key.values() if len(group) > 1}


def test_per_copy_pair_differs_in_what_copies_hold(scene: geometry.MeshSharingScene) -> None:
    # So its sharing shows that a copy's transform, constant primvars, material, and purpose never split a mesh.
    a, b = (scene.stage.GetPrimAtPath(f"{geometry.WORLD}/PerCopy{side}") for side in "AB")
    cache = UsdGeom.XformCache()
    assert cache.GetLocalToWorldTransform(a) != cache.GetLocalToWorldTransform(b)
    rough = [UsdGeom.PrimvarsAPI(p).GetPrimvar("rough").Get() for p in (a, b)]
    assert rough[0] != rough[1]
    bindings = [p.GetRelationship("material:binding").GetTargets() for p in (a, b)]
    assert bindings[0] != bindings[1]
    assert UsdGeom.Imageable(a).ComputePurpose() != UsdGeom.Imageable(b).ComputePurpose()


def test_precision_pair_differs_until_held_as_floats(scene: geometry.MeshSharingScene) -> None:
    # The double values aren't the float ones in double precision; only as Blender holds them are they equal.
    a, b = (UsdGeom.PrimvarsAPI(scene.stage.GetPrimAtPath(f"{geometry.WORLD}/Precision{side}")) for side in "AB")
    doubles, floats = list(a.GetPrimvar("weight").Get()), list(b.GetPrimvar("weight").Get())
    assert doubles != [float(numpy.float32(x)) for x in floats]
    assert _floats(doubles) == _floats(floats)
