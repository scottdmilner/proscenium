"""F-PRIMVAR-MATRIX's generator: each primvar's Blender form, as geometry.md's primvar rules and categories give it.

primvar_matrix opens primvar_matrix.usda as the caller's live stage and yields each primvar's Blender attribute or ID
property, its values where a case checks them, and its code, with and without the binding's UV-set names.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from fixtures.scenes import Scene, copy_scene
from support.usd import open_stage_without_cache

from .common import WORLD

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from pxr import Usd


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


def widened(rows: tuple[tuple[float, ...], ...]) -> tuple[float, ...]:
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
                    (widened(((1, 2, 3), (4, 5, 6), (7, 8, 9))), widened(((1, 0, 0), (0, 1, 0), (0, 0, 1)))),
                ),
                "m2": _attr("m2", MATRIX, FACE, (widened(((1, 2), (3, 4))), widened(((1, 0), (0, 1))))),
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
                "unknownInterpolation": _not(invalid),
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
