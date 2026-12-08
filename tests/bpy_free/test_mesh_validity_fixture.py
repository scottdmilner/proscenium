"""F-MESH-VALIDITY states what its layer authors, by USD's own APIs and geometry.md's Mesh Cases."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy
import pytest
from pxr import Gf, Sdf, Tf, Usd, UsdGeom, Vt

from fixtures import geometry
from support.authored_faces import authored_faces, blender_face_points

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from fixtures.edit_sequence import CopyIdentity

MeshForm = geometry.MeshForm
MESH = Tf.Type.Find(UsdGeom.Mesh)
INT_MAX = 2**31 - 1  # Blender indexes points and corners with 32-bit ints


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> Iterator[geometry.MeshValidityScene]:
    with geometry.mesh_validity(tmp_path_factory.mktemp("mesh_validity")) as scene:
        yield scene


def _finite(values: Iterable[Iterable[float]]) -> bool:
    return all(math.isfinite(x) for value in values for x in value)


def _finite_matrix(matrix: Gf.Matrix4d) -> bool:
    return bool(numpy.isfinite(numpy.array(matrix)).all())


def _float_points(points: Usd.Attribute) -> bool:
    """Whether points hold 32-bit float vectors, which is all Hydra reads.

    USD reports the schema's point3f[] type whatever type is authored, so the value's type tells.
    """
    return isinstance(points.Get(), Vt.Vec3fArray)


def _valid(mesh: UsdGeom.Mesh) -> bool:
    """Whether geometry.md's Mesh Cases draw the mesh, rather than make it a placeholder."""
    points = mesh.GetPointsAttr()
    counts = list(mesh.GetFaceVertexCountsAttr().Get() or [])
    indices = list(mesh.GetFaceVertexIndicesAttr().Get() or [])
    if not _float_points(points) or not points.Get():
        return False  # missing, empty, or of another type
    values = points.Get() or []
    corners = sum(counts)  # in Python ints, so a sum past 32 bits doesn't wrap
    return (
        _finite(values)
        and all(count >= 0 for count in counts)
        and corners == len(indices)
        and max(len(values), corners) <= INT_MAX
        and all(0 <= index < len(values) for index in indices)
    )


def _usable_bounds(mesh: UsdGeom.Mesh) -> bool:
    """Whether a placeholder has usable bounds.

    They are its authored extent, else one computed from its points, if finite and with no minimum past its maximum.
    """
    extent = mesh.GetExtentAttr().Get()
    if extent is None:
        points = mesh.GetPointsAttr()
        if not _float_points(points) or not points.Get():
            return False
        extent = UsdGeom.PointBased.ComputeExtent(points.Get())
    return (
        extent is not None
        and len(extent) == 2
        and _finite(extent)
        and all(low <= high for low, high in zip(extent[0], extent[1], strict=True))
    )


def _cycle(points: tuple[int, ...]) -> tuple[int, ...]:
    """A face's cycle of points, the same for either winding and any first corner."""
    windings = (points, tuple(reversed(points)))
    return min(winding[start:] + winding[:start] for winding in windings for start in range(len(points)))


def _kept(faces: list[tuple[int, ...]]) -> tuple[list[int], bool, bool]:
    """The source faces Blender keeps, and whether any were left out as short or as Mesh.validate() would.

    Mesh.validate() deletes a face using a point twice, and one on an earlier face's cycle of points in either winding,
    but not one on the same points in another cycle.
    """
    kept, seen, short, left_out = [], set(), False, False
    for face, points in enumerate(faces):
        if len(points) < 3:
            short = True
        elif len(set(points)) < len(points) or _cycle(points) in seen:
            left_out = True
        else:
            kept.append(face)
            seen.add(_cycle(points))
    return kept, short, left_out


def _drawn_copies(stage: Usd.Stage) -> set[CopyIdentity]:
    """Every mesh copy: its instance-proxy path and the instance roots it's drawn through."""
    copies = set()
    for prim in Usd.PrimRange(stage.GetPseudoRoot(), Usd.TraverseInstanceProxies()):
        if prim.IsA(MESH):
            roots, parent = [], prim.GetParent()
            while parent and not parent.IsPseudoRoot():
                if parent.IsInstance():
                    roots.insert(0, str(parent.GetPath()))
                parent = parent.GetParent()
            copies.add((str(prim.GetPath()), tuple(roots)))
    return copies


def test_copies_are_every_mesh_drawn(scene: geometry.MeshValidityScene) -> None:
    stated = [copy for outcome in scene.meshes.values() for copy in outcome.copies]
    assert len(stated) == len(set(stated))
    assert set(stated) == _drawn_copies(scene.stage)


def test_instanced_copies_share_one_prototype_mesh(scene: geometry.MeshValidityScene) -> None:
    # A prim with copies through instances: each copy is a proxy of one prim in one prototype, named as the prim.
    for path, outcome in scene.meshes.items():
        if not any(context for _, context in outcome.copies):
            continue
        prototypes = {scene.stage.GetPrimAtPath(copy).GetPrimInPrototype().GetPath() for copy, _ in outcome.copies}
        assert len(prototypes) == 1, path
        assert prototypes.pop().name == Sdf.Path(path).name, path


def _outcomes(scene: geometry.MeshValidityScene) -> Iterator[tuple[str, geometry.MeshOutcome, UsdGeom.Mesh]]:
    for path, outcome in scene.meshes.items():
        yield path, outcome, UsdGeom.Mesh(scene.stage.GetPrimAtPath(path))


def test_forms_follow_the_mesh_cases(scene: geometry.MeshValidityScene) -> None:
    for path, outcome, mesh in _outcomes(scene):
        world = UsdGeom.XformCache().GetLocalToWorldTransform(mesh.GetPrim())
        if not _finite_matrix(world):
            expected = MeshForm.NOT_DRAWN
        elif _valid(mesh):
            expected = MeshForm.MESH
        else:
            expected = MeshForm.BOX if _usable_bounds(mesh) else MeshForm.MARKER
        assert outcome.form == expected, path


def test_codes_follow_the_mesh_cases(scene: geometry.MeshValidityScene) -> None:
    for path, outcome, mesh in _outcomes(scene):
        if outcome.form is MeshForm.NOT_DRAWN:
            assert outcome.codes == {"invalid-transform"}, path
            continue
        if outcome.form is not MeshForm.MESH:
            assert outcome.codes == {"invalid-mesh"}, path
            continue
        faces = authored_faces(mesh)
        kept, short, left_out = _kept(faces)
        holes = list(mesh.GetHoleIndicesAttr().Get() or [])
        bad_holes = any(not 0 <= hole < len(faces) for hole in holes)
        # Only a kept face is drawn, so only a kept hole face is reported.
        kept_holes = not bad_holes and any(face in holes for face in kept)
        expected = {
            code
            for code, present in (
                ("invalid-faces", short),
                ("faces-left-out", left_out),
                ("invalid-mesh-tags", bad_holes),
                ("hole-faces", kept_holes),
            )
            if present
        }
        assert outcome.codes == expected, path


def test_kept_faces_and_their_values(scene: geometry.MeshValidityScene) -> None:
    for path, outcome, mesh in _outcomes(scene):
        if outcome.form is not MeshForm.MESH:
            continue
        # Every drawn mesh states its kept faces, which the plan tests derive face points from.
        assert outcome.kept_faces is not None, path
        faces = authored_faces(mesh)
        kept, _, _ = _kept(faces)
        left_handed = mesh.GetOrientationAttr().Get() == UsdGeom.Tokens.leftHanded
        if outcome.kept_faces is not None:
            assert outcome.kept_faces == tuple(kept), path
        if outcome.face_points is not None:
            assert outcome.face_points == tuple(blender_face_points(faces[f], left_handed) for f in kept), path
        starts = [sum(len(face) for face in faces[:f]) for f in range(len(faces))]
        for name, values in outcome.primvar_values.items():
            primvar = UsdGeom.PrimvarsAPI(mesh).GetPrimvar(name)
            authored = primvar.Get()
            if primvar.GetInterpolation() == UsdGeom.Tokens.uniform:
                expected = tuple(float(authored[f]) for f in kept)
            else:  # faceVarying: each kept face's corners, in Blender's order
                corners = [
                    blender_face_points(tuple(range(starts[f], starts[f] + len(faces[f]))), left_handed) for f in kept
                ]
                expected = tuple(float(authored[c]) for face in corners for c in face)
            assert values == expected, (path, name)
        for name, blender_faces in outcome.subset_faces.items():
            subset = UsdGeom.Subset(mesh.GetPrim().GetChild(name))
            assert blender_faces == tuple(kept.index(f) for f in subset.GetIndicesAttr().Get() if f in kept), path


def test_holes_and_sidedness(scene: geometry.MeshValidityScene) -> None:
    for path, outcome, mesh in _outcomes(scene):
        if outcome.form is not MeshForm.MESH:
            continue
        faces, holes = authored_faces(mesh), list(mesh.GetHoleIndicesAttr().Get() or [])
        valid = holes and all(0 <= hole < len(faces) for hole in holes)
        marked = tuple(face in holes for face in _kept(faces)[0])
        # No attribute unless a kept face is a hole.
        expected = marked if valid and any(marked) else None
        assert outcome.hole_faces == expected, path
        assert outcome.double_sided == mesh.GetDoubleSidedAttr().Get(), path


def test_wrapping_counts_wrap_to_their_index_count(scene: geometry.MeshValidityScene) -> None:
    # The case is meant to defeat a 32-bit sum: in 32 bits its counts sum to its index count.
    mesh = UsdGeom.Mesh(scene.stage.GetPrimAtPath(f"{geometry.WORLD}/WrappingCounts"))
    counts = mesh.GetFaceVertexCountsAttr().Get()
    assert min(counts) >= 3
    assert sum(counts) % 2**32 == len(mesh.GetFaceVertexIndicesAttr().Get())
    assert sum(counts) > INT_MAX


def test_nonfinite_transform_is_nan(scene: geometry.MeshValidityScene) -> None:
    prim = scene.stage.GetPrimAtPath(f"{geometry.WORLD}/NonfiniteTransform/Hidden")
    world = UsdGeom.XformCache().GetLocalToWorldTransform(prim)
    assert isinstance(world, Gf.Matrix4d)
    assert numpy.isnan(numpy.array(world)).any()
