"""F-SUBDIVISION states what its layer authors, by USD's own validation and geometry.md's Subdivision Surfaces."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pytest
from pxr import PxOsd, Tf, Usd, UsdGeom, Vt

from fixtures import geometry

if TYPE_CHECKING:
    from collections.abc import Iterator

MESH = Tf.Type.Find(UsdGeom.Mesh)
Reason = geometry.SubdivisionReason
SCHEMES = {"catmullClark", "loop", "bilinear", "none"}
ORIENTATIONS = {"rightHanded", "leftHanded"}
BOUNDARIES = {"none": geometry.SMOOTH_ALL, "edgeOnly": geometry.SMOOTH_ALL, "edgeAndCorner": geometry.KEEP_CORNERS}
TRIANGLE_RULES = {"catmullClark", "smooth"}
INFINITELY_SHARP = 10.0


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> Iterator[geometry.SubdivisionScene]:
    with geometry.subdivision(tmp_path_factory.mktemp("subdivision")) as scene:
        yield scene


def _token(attribute: Usd.Attribute, allowed: set[str] | dict[str, str], fallback: str) -> tuple[str, bool]:
    """An authored token, or its fallback when unknown, and whether it was unknown."""
    value = str(attribute.Get())
    return (value, False) if value in allowed else (fallback, True)


def _ints(attribute: Usd.Attribute) -> list[int]:
    return [int(x) for x in attribute.Get() or []]


def _floats(attribute: Usd.Attribute) -> list[float]:
    return [float(x) for x in attribute.Get() or []]


def _validates(mesh: UsdGeom.Mesh, **tags: list[int] | list[float]) -> bool:
    """Whether USD's topology validation accepts one kind of tag on the mesh's faces."""
    subdiv_tags = PxOsd.SubdivTags()
    for name, values in tags.items():
        array = Vt.FloatArray(values) if name.endswith("Weights") else Vt.IntArray(values)
        getattr(subdiv_tags, f"Set{name}")(array)
    topology = PxOsd.MeshTopology(
        PxOsd.OpenSubdivTokens.catmullClark,
        PxOsd.OpenSubdivTokens.rightHanded,
        Vt.IntArray(_ints(mesh.GetFaceVertexCountsAttr())),
        Vt.IntArray(_ints(mesh.GetFaceVertexIndicesAttr())),
    ).WithSubdivTags(subdiv_tags)
    return bool(topology.Validate())


def _edges(mesh: UsdGeom.Mesh) -> set[frozenset[int]]:
    counts, indices = _ints(mesh.GetFaceVertexCountsAttr()), _ints(mesh.GetFaceVertexIndicesAttr())
    edges: set[frozenset[int]] = set()
    start = 0
    for count in counts:
        face = indices[start : start + count]
        edges |= {frozenset((face[i], face[(i + 1) % count])) for i in range(count)}
        start += count
    return edges


def _creases(mesh: UsdGeom.Mesh) -> tuple[dict[tuple[int, int], float], bool]:
    """Each creased edge's sharpness, clamped, and whether the creases are dropped as invalid."""
    indices, lengths = _ints(mesh.GetCreaseIndicesAttr()), _ints(mesh.GetCreaseLengthsAttr())
    sharpnesses = _floats(mesh.GetCreaseSharpnessesAttr())
    # USD's validation accepts a NaN sharpness, which Mesh Cases rejects too.
    if any(math.isnan(s) for s in sharpnesses) or not _validates(
        mesh, CreaseIndices=indices, CreaseLengths=lengths, CreaseWeights=sharpnesses
    ):
        return {}, True
    per_edge = len(sharpnesses) != len(lengths)
    edges, creased, start, edge_index = _edges(mesh), {}, 0, 0
    for crease, length in enumerate(lengths):
        points = indices[start : start + length]
        for a, b in zip(points, points[1:], strict=False):
            sharpness = sharpnesses[edge_index if per_edge else crease]
            edge_index += 1
            # A pair no edge joins isn't creased, nor is a sharpness of 0.
            if frozenset((a, b)) in edges and sharpness > 0:
                creased[(a, b)] = min(float(sharpness), INFINITELY_SHARP)
        start += length
    return creased, False


def _corners(mesh: UsdGeom.Mesh) -> tuple[dict[int, float], bool]:
    indices, sharpnesses = _ints(mesh.GetCornerIndicesAttr()), _floats(mesh.GetCornerSharpnessesAttr())
    if any(math.isnan(s) for s in sharpnesses) or not _validates(
        mesh, CornerIndices=indices, CornerWeights=sharpnesses
    ):
        return {}, True
    pairs = zip(indices, sharpnesses, strict=True)
    return {int(i): min(float(s), INFINITELY_SHARP) for i, s in pairs if s > 0}, False


def _expected(mesh: UsdGeom.Mesh) -> geometry.SubdivisionMesh:
    """What Subdivision Surfaces and Mesh Cases make of a mesh's scheme, rules, and tags."""
    scheme, bad_scheme = _token(mesh.GetSubdivisionSchemeAttr(), SCHEMES, "catmullClark")
    _, bad_orientation = _token(mesh.GetOrientationAttr(), ORIENTATIONS, "rightHanded")
    if scheme == "none":
        codes = {"invalid-mesh-tags"} if bad_scheme or bad_orientation else set()
        return geometry.SubdivisionMesh(None, True, {}, {}, frozenset(codes), frozenset())
    boundary, bad_boundary = _token(mesh.GetInterpolateBoundaryAttr(), BOUNDARIES, "edgeAndCorner")
    face_varying, bad_fv = _token(mesh.GetFaceVaryingLinearInterpolationAttr(), geometry.UV_SMOOTH, "cornersPlus1")
    triangles, bad_triangles = _token(mesh.GetTriangleSubdivisionRuleAttr(), TRIANGLE_RULES, "catmullClark")
    creases, bad_creases = _creases(mesh)
    corners, bad_corners = _corners(mesh)
    primvars = UsdGeom.PrimvarsAPI(mesh).GetAuthoredPrimvars()
    counts = _ints(mesh.GetFaceVertexCountsAttr())
    generic_face_varying = any(
        pv.GetInterpolation() == UsdGeom.Tokens.faceVarying and str(pv.GetTypeName()) != "texCoord2f[]"
        for pv in primvars
    )
    reasons = {
        reason
        for reason, present in (
            (Reason.LOOP, scheme == "loop"),
            (Reason.BOUNDARY_NONE, boundary == "none"),
            (Reason.FACE_VARYING, generic_face_varying and face_varying != "all"),
            (Reason.SMOOTH_TRIANGLES, triangles == "smooth" and scheme == "catmullClark" and 3 in counts),
            (Reason.VARYING, any(pv.GetInterpolation() == UsdGeom.Tokens.varying for pv in primvars)),
        )
        if present
    }
    invalid = any((bad_scheme, bad_orientation, bad_boundary, bad_fv, bad_triangles, bad_creases, bad_corners))
    codes = {
        code for code, present in (("approximated-subdivision", reasons), ("invalid-mesh-tags", invalid)) if present
    }
    kind = geometry.SIMPLE if scheme == "bilinear" else geometry.CATMULL_CLARK
    modifier = geometry.SubdivisionModifier(kind, BOUNDARIES[boundary], geometry.UV_SMOOTH[face_varying])
    return geometry.SubdivisionMesh(
        modifier, kind == geometry.CATMULL_CLARK, creases, corners, frozenset(codes), frozenset(reasons)
    )


def test_meshes_are_every_mesh(scene: geometry.SubdivisionScene) -> None:
    assert set(scene.meshes) == {str(p.GetPath()) for p in scene.stage.Traverse() if p.IsA(MESH)}


def test_meshes_follow_subdivision_surfaces(scene: geometry.SubdivisionScene) -> None:
    for path, stated in scene.meshes.items():
        assert stated == _expected(UsdGeom.Mesh(scene.stage.GetPrimAtPath(path))), path


def test_the_crease_between_unjoined_points_passes_usd(scene: geometry.SubdivisionScene) -> None:
    # USD's validation accepts it, so skipping it is the planner's own rule, not a rejected tag.
    mesh = UsdGeom.Mesh(scene.stage.GetPrimAtPath(f"{geometry.WORLD}/CreaseNoEdge"))
    indices = _ints(mesh.GetCreaseIndicesAttr())
    assert _validates(mesh, CreaseIndices=indices, CreaseLengths=[2], CreaseWeights=[2.0])
    assert frozenset(indices) not in _edges(mesh)
