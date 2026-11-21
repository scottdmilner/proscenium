"""Generators for M8's geometry fixtures (spec/support/geometry.md).

mesh_validity copies Scene.GEOMETRY, opens mesh_validity.usda as the caller's live stage, and yields each mesh's
outcome as geometry.md's Mesh Cases classify it, written out from the layer by hand: whether it is drawn, a placeholder
box or marker, or not drawn; the diagnostic codes its prim reports, each once; its drawn copies; and, where the case
checks them, the faces Blender keeps and their corners. primvar_matrix does the same for primvar_matrix.usda, yielding
each primvar's Blender attribute or ID property, values where a case checks them, and code, as geometry.md's Rules for
Every Primvar and Primvar Categories give them, with and without the binding's UV-set names. geom_subsets yields each
mesh's material slots and each face's slot at each time code, as Face Subsets assigns them. subdivision yields each
mesh's Subdivision Surface modifier, shading, creases, corners, and codes. varying_mesh yields how each mesh varies
over time, its form at each time code, and which meshes share. Each fixture's test in
tests/bpy_free/ (test_<fixture>_fixture.py) checks these against what its layer authors.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import TYPE_CHECKING

from support.time_codes import TimeVariation
from support.usd import open_stage_without_cache

from .scenes import Scene, copy_scene

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from pxr import Usd

    from .edit_sequence import CopyIdentity

WORLD = "/World"


class MeshForm(StrEnum):
    """What stands for a mesh's drawn copies."""

    MESH = "mesh"
    BOX = "box"  # a placeholder box of its usable bounds
    MARKER = "marker"  # a placeholder with no usable bounds
    NOT_DRAWN = "not drawn"  # a nonfinite world transform


@dataclass(frozen=True)
class MeshOutcome:
    """A mesh prim's classification, and what its drawn copies hold where the case checks it."""

    form: MeshForm
    codes: frozenset[str]  # each reported once for the prim, whatever its copy count
    copies: tuple[CopyIdentity, ...] = ()
    # Blender's faces, as the source faces they come from, in order; None where the case doesn't check them.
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


def _codes(*codes: str) -> frozenset[str]:
    return frozenset(codes)


@contextmanager
def mesh_validity(dest: Path) -> Generator[MeshValidityScene]:
    """F-MESH-VALIDITY: see scenes/geometry/mesh_validity.usda."""
    root = copy_scene(Scene.GEOMETRY, dest) / "mesh_validity.usda"
    mesh, box, marker = MeshForm.MESH, MeshForm.BOX, MeshForm.MARKER
    invalid = _codes("invalid-mesh")
    # By name under World; each is drawn once, at its own path.
    by_name = {
        "Plain": MeshOutcome(mesh, _codes(), kept_faces=(0,), face_points=((0, 1, 2, 3),)),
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
        "ShortFaces": MeshOutcome(
            mesh,
            _codes("invalid-faces"),
            kept_faces=(0, 4),
            face_points=((0, 1, 2, 3), (3, 4, 5)),
            primvar_values={"faceValue": (10.0, 14.0), "cornerValue": (0.0, 1.0, 2.0, 3.0, 7.0, 8.0, 9.0)},
            subset_faces={"Kept": (1,)},
        ),
        "RepeatedPoint": MeshOutcome(mesh, _codes("faces-left-out"), kept_faces=(1,), face_points=((0, 2, 3),)),
        "DuplicateFaces": MeshOutcome(
            mesh, _codes("faces-left-out"), kept_faces=(0, 3), face_points=((0, 1, 2), (0, 2, 3))
        ),
        "Degenerate": MeshOutcome(
            mesh, _codes(), kept_faces=(0, 1, 2), face_points=((0, 1, 2), (3, 4, 5), (6, 7, 8, 9))
        ),
        "LeftHanded": MeshOutcome(
            mesh,
            _codes(),
            kept_faces=(0,),
            face_points=((0, 3, 2, 1),),
            primvar_values={"cornerValue": (0.0, 3.0, 2.0, 1.0)},
        ),
        "SingleSided": MeshOutcome(mesh, _codes()),
        "DoubleSided": MeshOutcome(mesh, _codes(), double_sided=True),
        "Holes": MeshOutcome(mesh, _codes("hole-faces"), kept_faces=(0, 1, 2), hole_faces=(False, True, False)),
        "SubdividedHoles": MeshOutcome(
            mesh, _codes("hole-faces"), kept_faces=(0, 1, 2), hole_faces=(False, True, False)
        ),
        "BadHoleIndex": MeshOutcome(mesh, _codes("invalid-mesh-tags"), kept_faces=(0, 1)),
        "NonfiniteTransform/Hidden": MeshOutcome(MeshForm.NOT_DRAWN, _codes("invalid-transform")),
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


# --- F-PRIMVAR-MATRIX -------------------------------------------------------------------------------------------------

UV_SET_NAMES = ("st", "uv*")  # the binding's UV-set names in the case that sets them; the default is none

# Blender's attribute types and domains, as bpy names them.
POINT, FACE, CORNER = "POINT", "FACE", "CORNER"
FLOAT, FLOAT2, FLOAT3, FLOAT4, COLOR = "FLOAT", "FLOAT2", "FLOAT_VECTOR", "FLOAT4", "FLOAT_COLOR"
QUATERNION, MATRIX, BOOLEAN, INT, INT2 = "QUATERNION", "FLOAT4X4", "BOOLEAN", "INT", "INT32_2D"

type Value = float | int | bool | tuple[Value, ...]


@dataclass(frozen=True)
class PrimvarOutcome:
    """What a primvar becomes in Blender, and its code; nothing at all for one ignored without a diagnostic."""

    attribute: tuple[str, str, str] | None = None  # its Blender name, type, and domain; a UV map is FLOAT2 on corners
    id_property: str | None = None  # the ID property on the copy's object, for a constant primvar
    values: tuple[Value, ...] | Value | None = (
        None  # the attribute's per element, or the ID property's; None: unchecked
    )
    code: str | None = None


@dataclass(frozen=True)
class PrimvarMesh:
    """A mesh's primvars by name, as Hydra names them, and what its copy shows."""

    primvars: dict[str, PrimvarOutcome]
    # The outcomes that differ under UV_SET_NAMES.
    with_uv_set_names: dict[str, PrimvarOutcome] = field(default_factory=dict)
    object_color: tuple[float, float, float, float] | None = None  # the copy's, from constant displayColor and opacity
    active_color: str | None = None  # the mesh's active color attribute


@dataclass
class PrimvarMatrixScene:
    root_layer_path: Path
    stage: Usd.Stage  # the caller's live stage
    meshes: dict[str, PrimvarMesh]  # by mesh prim path


def _attr(
    name: str, kind: str, domain: str, values: tuple[Value, ...] | None = None, code: str | None = None
) -> PrimvarOutcome:
    return PrimvarOutcome(attribute=(name, kind, domain), values=values, code=code)


def _prop(name: str, value: Value | None = None, code: str | None = None) -> PrimvarOutcome:
    return PrimvarOutcome(id_property=name, values=value, code=code)


def _not(code: str) -> PrimvarOutcome:
    return PrimvarOutcome(code=code)


# Corner c's point, on </_Grid>'s two quads.
GRID_CORNER_POINTS = (0, 1, 4, 3, 1, 2, 5, 4)


def _per_corner(per_point: tuple[Value, ...]) -> tuple[Value, ...]:
    return tuple(per_point[point] for point in GRID_CORNER_POINTS)


def _per_face_corners(per_face: tuple[Value, ...]) -> tuple[Value, ...]:
    return tuple(value for value in per_face for _ in range(4))


def _widened(rows: tuple[tuple[float, ...], ...]) -> tuple[float, ...]:
    """A 2x2 or 3x3 matrix in the upper left of the 4x4 identity, as 16 values, row by row."""
    size = len(rows)
    return tuple(float(rows[i][j]) if i < size and j < size else float(i == j) for i in range(4) for j in range(4))


@contextmanager
def primvar_matrix(dest: Path) -> Generator[PrimvarMatrixScene]:
    """F-PRIMVAR-MATRIX: see scenes/geometry/primvar_matrix.usda."""
    root = copy_scene(Scene.GEOMETRY, dest) / "primvar_matrix.usda"
    untransferred, unread, no_equivalent = "untransferred-primvar", "unread-primvar", "no-blender-equivalent"
    invalid, collision, narrowed = "invalid-primvar", "name-collision", "narrowed-primvar"
    uv_points = ((0.0, 0.0), (0.5, 0.0), (1.0, 0.0), (0.0, 1.0), (0.5, 1.0), (1.0, 1.0))
    meshes = {
        "Interpolations": PrimvarMesh(
            {
                "fUniform": _attr("fUniform", FLOAT, FACE, (1.0, 2.0)),
                "fVertex": _attr("fVertex", FLOAT, POINT),
                "fVarying": _attr("fVarying", FLOAT, POINT),
                "fFaceVarying": _attr("fFaceVarying", FLOAT, CORNER),
                "fIndexed": _attr("fIndexed", FLOAT, CORNER, (5.0,) * 4 + (6.0,) * 4),
                "dVertex": _attr("dVertex", FLOAT, POINT),
                "hVertex": _attr("hVertex", FLOAT, POINT),
                "velocities": _attr("velocity", FLOAT3, POINT),
                "accelerations": _attr("accelerations", FLOAT3, POINT, code=no_equivalent),
            }
        ),
        "Types": PrimvarMesh(
            {
                "cVertex": _attr("cVertex", COLOR, POINT, ((1.0, 0.0, 0.0, 1.0),) * 3 + ((0.0, 1.0, 0.0, 1.0),) * 3),
                "cCorner": _attr("cCorner", COLOR, CORNER),
                "cDouble": _attr("cDouble", COLOR, FACE, ((1.0, 0.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0))),
                "cHalf": _attr("cHalf", COLOR, POINT),
                "f2": _attr("f2", FLOAT2, POINT),
                "f3": _attr("f3", FLOAT3, POINT),
                "bentNormal": _attr("bentNormal", FLOAT3, POINT),
                "d3": _attr("d3", FLOAT3, POINT),
                "f4": _attr("f4", FLOAT4, POINT),
                "q": _attr("q", QUATERNION, FACE, ((1.0, 0.0, 0.0, 0.0), (0.7071068, 0.0, 0.0, 0.7071068))),
                "qd": _attr("qd", QUATERNION, FACE, ((0.7071068, 0.0, 0.0, 0.7071068), (1.0, 0.0, 0.0, 0.0))),
                "m4": _attr("m4", MATRIX, FACE),
                "m3": _attr(
                    "m3",
                    MATRIX,
                    FACE,
                    (_widened(((1, 2, 3), (4, 5, 6), (7, 8, 9))), _widened(((1, 0, 0), (0, 1, 0), (0, 0, 1)))),
                ),
                "m2": _attr("m2", MATRIX, FACE, (_widened(((1, 2), (3, 4))), _widened(((1, 0), (0, 1))))),
                "b": _attr("b", BOOLEAN, POINT, (True, False, True, False, True, False)),
                "u8": _attr("u8", INT, POINT, (0, 1, 2, 3, 200, 255)),
                "i": _attr("i", INT, POINT),
                "i64Small": _attr("i64Small", INT, POINT),
                "i64Big": _attr("i64Big", INT, FACE, (7, 0), narrowed),
                "ui": _attr("ui", INT, FACE, (-1, 1), narrowed),
                "u64": _attr("u64", INT, FACE),
                "i2": _attr("i2", INT2, FACE),
                "i3": _not(untransferred),
                "s": _not(unread),
                "t": _not(unread),
                "a": _not(unread),
                "skel:jointIndices": _not(unread),
                "tc": _not(untransferred),
            }
        ),
        "UvSets": PrimvarMesh(
            {
                "st": _attr("st", FLOAT2, CORNER, ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)) * 2),
                "perfuv": _attr("perfuv", FLOAT2, CORNER, _per_corner(uv_points)),
                "faceuv": _attr("faceuv", FLOAT2, CORNER, _per_face_corners(((0.0, 0.0), (1.0, 1.0)))),
                "stConst": _prop("stConst", (0.5, 0.5)),
                "st3": _attr("st3", FLOAT3, CORNER, code=no_equivalent),
                "uv0": _attr("uv0", FLOAT2, POINT),
                "uvFace": _attr("uvFace", FLOAT2, FACE),
                "uvShift": _prop("uvShift", (0.25, 0.75)),
            },
            with_uv_set_names={"uv0": _attr("uv0", FLOAT2, CORNER, _per_corner(uv_points))},
        ),
        "Normals": PrimvarMesh(
            {"normals": _attr("custom_normal", FLOAT3, CORNER, ((0.0, 0.0, 2.0),) * 4 + ((0.0, 1.0, 1.0),) * 4)}
        ),
        "UniformNormals": PrimvarMesh({"normals": _attr("custom_normal", FLOAT3, FACE)}),
        "ConstantNormals": PrimvarMesh({"normals": _attr("custom_normal", FLOAT3, POINT, ((0.0, 0.0, 1.0),) * 6)}),
        "SubdividedNormals": PrimvarMesh({"normals": PrimvarOutcome()}),
        "Float2Normals": PrimvarMesh({"normals": _not(untransferred)}),
        "Invalid": PrimvarMesh(
            {
                "wrongSize": _not(invalid),
                "badIndex": _not(invalid),
                "shortIndices": _not(invalid),
                "pairs": _not("unsupported-primvar"),
                "sharp_face": _not(untransferred),
                "proscenium_weight": _not(untransferred),
                "custom_normal": _not(untransferred),
                "normals": _not(collision),
                "velocity": _attr("velocity", FLOAT3, POINT),
                "velocities": _not(collision),
            }
        ),
        "FaceVelocities": PrimvarMesh({"velocities": _attr("velocities", FLOAT3, FACE)}),
        "DisplayVarying": PrimvarMesh(
            {
                "displayColor": _attr(
                    "displayColor", COLOR, CORNER, _per_face_corners(((1.0, 0.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0)))
                ),
                "displayOpacity": _attr("displayOpacity", FLOAT, POINT, (1.0, 0.5, 0.0, 1.5, -0.5, 1.0)),
            },
            active_color="displayColor",
        ),
        # Its one copy's color is held on its points, and its opacity is that color's alpha.
        "DisplayConstant": PrimvarMesh(
            {
                "displayColor": _attr("displayColor", COLOR, POINT, ((0.2, 0.4, 0.6, 0.25),) * 6),
                "displayOpacity": PrimvarOutcome(),
            },
            object_color=(0.2, 0.4, 0.6, 0.25),
            active_color="displayColor",
        ),
        "DisplayWrongType": PrimvarMesh({"displayColor": _not(untransferred)}),
        "Constants": PrimvarMesh(
            {
                "cScalar": _prop("cScalar", 0.5),
                "cOneElement": _prop("cOneElement", 2.0),
                "cArray": _prop("cArray", (1.0, 2.0, 3.0)),
                "cVectors": _prop("cVectors", ((1.0, 2.0, 3.0), (4.0, 5.0, 6.0))),
                "cMatrix": _prop(
                    "cMatrix", ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0), (1.0, 2.0, 3.0, 1.0))
                ),
                "cIndexed": _prop("cIndexed", 8.0),
                "cBig": _prop("cBig", 7, narrowed),
                "cQuat": _not(untransferred),
                "cMatrices": _not(untransferred),
                "cNameOfSixtyFourBytesThatIsOnePastWhatAnIdPropertyNameCanHoldXXX": _not(untransferred),
                "cLabel": _not(unread),
                "cTexture": _not(unread),
            }
        ),
        "Parent/Child": PrimvarMesh({"tint": _prop("tint", (1.0, 0.0, 0.0)), "rough": _prop("rough", 0.7)}),
    }
    yield PrimvarMatrixScene(
        root_layer_path=root,
        stage=open_stage_without_cache(root),
        meshes={f"{WORLD}/{name}": mesh for name, mesh in meshes.items()},
    )


# --- F-GEOM-SUBSETS ---------------------------------------------------------------------------------------------------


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
        return SubsetMesh(slots, dict.fromkeys(times, faces), _codes(*codes))

    meshes = {
        "Partition": still((None, "Bottom", "Top"), (1, 1, 2, 2)),
        "NonOverlapping": still((None, "Left", "Upper"), (1, 0, 2, 0)),
        "PartitionGap": still((None, "Bottom", "Corner"), (1, 1, 2, 0), "invalid-subset"),
        "Overlapping": still((None, "Alpha", "Zeta"), (1, 1, 2, 0), "overlapping-subsets"),
        "PointSubset": still((None, "Faces"), (0, 0, 0, 1), "unsupported-subset"),
        "OutOfRange": still((None, "Valid"), (0, 1, 0, 0), "invalid-subset"),
        "OtherFamily": still((None,), (0, 0, 0, 0)),
        "TimeSampledPartition": SubsetMesh((None, "Bottom", "Top"), {0.0: (1, 1, 2, 2), 10.0: (1, 1, 1, 2)}, _codes()),
    }
    yield GeomSubsetsScene(
        root_layer_path=root,
        stage=open_stage_without_cache(root),
        meshes={f"{WORLD}/{name}": mesh for name, mesh in meshes.items()},
        time_codes=times,
    )


# --- F-SUBDIVISION ----------------------------------------------------------------------------------------------------

CATMULL_CLARK, SIMPLE = "CATMULL_CLARK", "SIMPLE"  # the modifier's subdivision_type
KEEP_CORNERS, SMOOTH_ALL = "PRESERVE_CORNERS", "ALL"  # its boundary_smooth
# Its uv_smooth for each faceVaryingLinearInterpolation, whose options are OpenSubdiv's.
UV_SMOOTH = {
    "none": "SMOOTH_ALL",
    "cornersOnly": "PRESERVE_CORNERS",
    "cornersPlus1": "PRESERVE_CORNERS_AND_JUNCTIONS",
    "cornersPlus2": "PRESERVE_CORNERS_JUNCTIONS_AND_CONCAVE",
    "boundaries": "PRESERVE_BOUNDARIES",
    "all": "NONE",
}
VIEWPORT_LEVELS, RENDER_LEVELS = 0, 2  # every modifier's, with adaptive subdivision on


class SubdivisionReason(StrEnum):
    """A reason an approximated-subdivision diagnostic names."""

    LOOP = "loop"  # Catmull-Clark approximating Loop's surface
    BOUNDARY_NONE = "boundary none"  # interpolateBoundary none, smoothed all
    FACE_VARYING = "face-varying"  # a face-varying primvar other than a UV set, under a rule other than all
    SMOOTH_TRIANGLES = "smooth triangles"  # triangleSubdivisionRule smooth, subdivided by Catmull-Clark's rule
    VARYING = "varying"  # a varying primvar, interpolated as a vertex one


@dataclass(frozen=True)
class SubdivisionModifier:
    """The Subdivision Surface modifier on every object showing a mesh."""

    subdivision_type: str
    boundary_smooth: str
    uv_smooth: str


@dataclass(frozen=True)
class SubdivisionMesh:
    """How a mesh subdivides in Blender, and its codes."""

    modifier: SubdivisionModifier | None  # None: unsubdivided
    smooth_faces: bool
    # USD's sharpness of each creased edge, by its points in order, and of each cornered point, clamped at 10, which
    # OpenSubdiv treats as infinitely sharp and Blender's crease 1 is. C's probe settles the crease values of the rest.
    crease_sharpness: dict[tuple[int, int], float]
    corner_sharpness: dict[int, float]
    codes: frozenset[str]
    reasons: frozenset[SubdivisionReason]  # those the one approximated-subdivision names


@dataclass
class SubdivisionScene:
    root_layer_path: Path
    stage: Usd.Stage  # the caller's live stage
    meshes: dict[str, SubdivisionMesh]  # by mesh prim path


@contextmanager
def subdivision(dest: Path) -> Generator[SubdivisionScene]:
    """F-SUBDIVISION: see scenes/geometry/subdivision.usda."""
    root = copy_scene(Scene.GEOMETRY, dest) / "subdivision.usda"
    reason = SubdivisionReason
    plus1 = UV_SMOOTH["cornersPlus1"]

    def subdivided(
        creases: dict[tuple[int, int], float] | None = None,
        corners: dict[int, float] | None = None,
        *,
        kind: str = CATMULL_CLARK,
        boundary: str = KEEP_CORNERS,
        uv: str = plus1,
        reasons: tuple[SubdivisionReason, ...] = (),
        invalid_tags: bool = False,
    ) -> SubdivisionMesh:
        codes = (("approximated-subdivision",) if reasons else ()) + (("invalid-mesh-tags",) if invalid_tags else ())
        return SubdivisionMesh(
            SubdivisionModifier(kind, boundary, uv),
            kind == CATMULL_CLARK,
            creases or {},
            corners or {},
            _codes(*codes),
            frozenset(reasons),
        )

    unsubdivided = SubdivisionMesh(None, True, {}, {}, _codes(), frozenset())
    face_varying = {
        f"FaceVarying{name}": subdivided(uv=UV_SMOOTH[token], reasons=() if token == "all" else (reason.FACE_VARYING,))
        for name, token in (
            ("None", "none"),
            ("CornersOnly", "cornersOnly"),
            ("CornersPlus2", "cornersPlus2"),
            ("Boundaries", "boundaries"),
            ("All", "all"),
        )
    }
    meshes = {
        "Fallbacks": subdivided(),
        "Bilinear": subdivided(kind=SIMPLE),
        "Loop": subdivided(reasons=(reason.LOOP,)),
        "Unsubdivided": unsubdivided,
        "CreasesPerCrease": subdivided({(0, 1): 2.0, (1, 2): 2.0, (0, 3): 10.0, (3, 6): 10.0}, {2: 5.0, 8: 10.0}),
        "CreasesPerEdge": subdivided({(0, 1): 1.0, (1, 2): 3.0}),
        "CreaseNoEdge": subdivided(),
        "NegativeSharpness": subdivided(corners={8: 3.0}, invalid_tags=True),
        "ShortCrease": subdivided(invalid_tags=True),
        "SharpnessCount": subdivided(invalid_tags=True),
        "CornerOutOfRange": subdivided({(0, 1): 2.0}, invalid_tags=True),
        "UnknownTokens": subdivided(invalid_tags=True),
        "EdgeOnly": subdivided(boundary=SMOOTH_ALL),
        "BoundaryNone": subdivided(boundary=SMOOTH_ALL, reasons=(reason.BOUNDARY_NONE,)),
        **face_varying,
        "SmoothTriangles": subdivided(reasons=(reason.SMOOTH_TRIANGLES,)),
        "Varying": subdivided(reasons=(reason.VARYING,)),
        "VaryingUnsubdivided": unsubdivided,
        "ManyReasons": subdivided(
            boundary=SMOOTH_ALL, reasons=(reason.LOOP, reason.BOUNDARY_NONE, reason.FACE_VARYING)
        ),
    }
    yield SubdivisionScene(
        root_layer_path=root,
        stage=open_stage_without_cache(root),
        meshes={f"{WORLD}/{name}": mesh for name, mesh in meshes.items()},
    )


# --- F-VARYING-MESH ---------------------------------------------------------------------------------------------------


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
