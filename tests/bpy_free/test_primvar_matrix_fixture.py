"""F-PRIMVAR-MATRIX states what its layer authors, by an oracle from geometry.md's primvar rules and categories."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import TYPE_CHECKING

import numpy
import pytest
from pxr import Gf, Sdf, Usd, UsdGeom

from fixtures import geometry

if TYPE_CHECKING:
    from collections.abc import Iterator


# The names Blender gives a meaning of its own (Rules for Every Primvar: Reserved names).
RESERVED = frozenset(
    {"position", "material_index", "sharp_face", "sharp_edge", "crease_vert", "crease_edge", "uv_seam"}
    | {"custom_normal", "bevel_weight_vert", "bevel_weight_edge", "freestyle_edge", "freestyle_face"}
)
DOMAINS = {"vertex": geometry.POINT, "varying": geometry.POINT, "uniform": geometry.FACE}
DOMAINS["faceVarying"] = geometry.CORNER
TEXT = frozenset({"string", "token", "asset"})
COLORS = frozenset(f"color{n}{p}" for n in (3, 4) for p in "fdh")
FLOATS = frozenset({"float", "double", "half"})
VECTORS = {f"{base}{n}": n for n in (2, 3, 4) for base in ("float", "double", "half")}
VECTORS |= {f"{role}3{p}": 3 for p in "fdh" for role in ("vector", "normal", "point")}
INTEGERS = {"bool": geometry.BOOLEAN, "uchar": geometry.INT, "int": geometry.INT, "uint": geometry.INT}
INTEGERS |= {"int64": geometry.INT, "uint64": geometry.INT, "int2": geometry.INT2}
VECTOR_TYPES = {2: geometry.FLOAT2, 3: geometry.FLOAT3, 4: geometry.FLOAT4}


@pytest.fixture(scope="module")
def primvars(tmp_path_factory: pytest.TempPathFactory) -> Iterator[geometry.PrimvarMatrixScene]:
    with geometry.primvar_matrix(tmp_path_factory.mktemp("primvar_matrix")) as scene:
        yield scene


def _type(primvar: UsdGeom.Primvar) -> tuple[str, bool]:
    """A primvar's scalar type name as authored, without its array brackets, and whether it is an array.

    The strongest spec's: a schema attribute, such as displayColor, reports its schema's type whatever is authored.
    """
    spec = primvar.GetAttr().GetPropertyStack(Usd.TimeCode.Default())[0]
    assert isinstance(spec, Sdf.AttributeSpec)
    name = str(spec.typeName)
    return name.removesuffix("[]"), name.endswith("[]")


def _element_count(interpolation: str) -> int | None:
    """An interpolation's element count on </_Grid>: 6 points, 2 faces, 8 corners; none for one USD doesn't define."""
    return {"vertex": 6, "varying": 6, "uniform": 2, "faceVarying": 8}.get(interpolation)


def _sizes_valid(primvar: UsdGeom.Primvar) -> bool:
    values, indices = primvar.Get(), primvar.GetIndices() if primvar.IsIndexed() else None
    count = len(values) if _type(primvar)[1] else 1
    if indices is not None and not all(0 <= i < count for i in indices):
        return False
    interpolation = primvar.GetInterpolation()
    if interpolation == UsdGeom.Tokens.constant:
        return True
    elements = _element_count(interpolation)
    if elements is None:
        return False
    return (len(indices) if indices is not None else count) == elements * primvar.GetElementSize()


def _narrows(primvar: UsdGeom.Primvar) -> bool:
    values = primvar.Get()
    values = values if _type(primvar)[1] else [values]
    return any(not -(2**31) <= int(v) < 2**31 for v in values)


def _uv_set(name: str, scalar: str, interpolation: str, uv_set_names: tuple[str, ...]) -> bool:
    if scalar == "texCoord2f":
        return interpolation != UsdGeom.Tokens.constant
    globs = [glob.lower().replace("*", ".*").replace("?", ".") for glob in uv_set_names]
    matched = any(re.fullmatch(glob, name.lower()) for glob in globs)
    return scalar == "float2" and matched and interpolation in ("vertex", "varying", "faceVarying")


def _classify(
    name: str, primvar: UsdGeom.Primvar, mesh: UsdGeom.Mesh, names: set[str], uv_set_names: tuple[str, ...]
) -> geometry.PrimvarOutcome:
    """What geometry.md makes of a primvar, by Hydra's name for it: the rules, then the first category that matches."""
    interpolation = primvar.GetInterpolation()
    scalar, array = _type(primvar)
    domain = DOMAINS.get(interpolation, geometry.POINT)  # a constant one applies to every point
    constant = interpolation == UsdGeom.Tokens.constant
    if not _sizes_valid(primvar):
        return geometry.PrimvarOutcome(code="invalid-primvar")
    if primvar.GetElementSize() != 1:
        return geometry.PrimvarOutcome(code="unsupported-primvar")
    if name in RESERVED or name.startswith((".", "proscenium_")):
        return geometry.PrimvarOutcome(code="untransferred-primvar")
    if name == "normals":
        if mesh.GetSubdivisionSchemeAttr().Get() != UsdGeom.Tokens.none:
            return geometry.PrimvarOutcome()  # ignored, as UsdGeomMesh specifies
        if VECTORS.get(scalar) != 3:
            return geometry.PrimvarOutcome(code="untransferred-primvar")
        if "custom_normal" in names:
            return geometry.PrimvarOutcome(code="name-collision")
        return geometry.PrimvarOutcome(attribute=("custom_normal", geometry.FLOAT3, domain))
    if _uv_set(name, scalar, interpolation, uv_set_names):
        return geometry.PrimvarOutcome(attribute=(name, geometry.FLOAT2, geometry.CORNER))
    if scalar == "texCoord3f" and not constant:
        return geometry.PrimvarOutcome(attribute=(name, geometry.FLOAT3, domain), code="no-blender-equivalent")
    if name in ("displayColor", "displayOpacity"):
        if (scalar, array) != (("color3f" if name == "displayColor" else "float"), True):
            return geometry.PrimvarOutcome(code="untransferred-primvar")
        if constant:  # the object color; displayColor held on the points of a mesh whose one copy has it
            kind = geometry.COLOR
            return geometry.PrimvarOutcome(attribute=(name, kind, geometry.POINT) if name == "displayColor" else None)
        kind = geometry.COLOR if name == "displayColor" else geometry.FLOAT
        on = geometry.CORNER if interpolation == UsdGeom.Tokens.uniform else domain
        return geometry.PrimvarOutcome(attribute=(name, kind, on))
    if name == "velocities" and scalar == "vector3f" and interpolation in ("vertex", "varying"):
        if "velocity" in names:
            return geometry.PrimvarOutcome(code="name-collision")
        return geometry.PrimvarOutcome(attribute=("velocity", geometry.FLOAT3, geometry.POINT))
    if name == "accelerations" and scalar == "vector3f":
        return geometry.PrimvarOutcome(attribute=(name, geometry.FLOAT3, domain), code="no-blender-equivalent")
    if name.startswith("skel:") or scalar in TEXT:
        return geometry.PrimvarOutcome(code="unread-primvar")
    if constant:
        unheld = len(name.encode()) > 63 or scalar.startswith("quat") or (scalar.startswith("matrix") and array)
        if unheld or scalar not in COLORS | FLOATS | set(VECTORS) | set(INTEGERS) | {"matrix4d", "texCoord2f"}:
            return geometry.PrimvarOutcome(code="untransferred-primvar")
        code = "narrowed-primvar" if scalar in ("uint", "int64", "uint64") and _narrows(primvar) else None
        return geometry.PrimvarOutcome(id_property=name, code=code)
    kind = (
        geometry.COLOR
        if scalar in COLORS
        else geometry.FLOAT
        if scalar in FLOATS
        else VECTOR_TYPES.get(VECTORS.get(scalar, 0))
        or (geometry.QUATERNION if scalar.startswith("quat") else None)
        or (geometry.MATRIX if scalar in ("matrix2d", "matrix3d", "matrix4d") else None)
        or INTEGERS.get(scalar)
    )
    if kind is None:
        return geometry.PrimvarOutcome(code="untransferred-primvar")
    code = "narrowed-primvar" if scalar in ("uint", "int64", "uint64") and _narrows(primvar) else None
    return geometry.PrimvarOutcome(attribute=(name, kind, domain), code=code)


def _primvars_of(mesh: UsdGeom.Mesh) -> dict[str, UsdGeom.Primvar]:
    """The mesh's primvars as Hydra gives them: authored ones and inherited constants.

    primvars:normals wins over the normals attribute.
    """
    found = {pv.GetPrimvarName(): pv for pv in UsdGeom.PrimvarsAPI(mesh).FindPrimvarsWithInheritance() if pv.HasValue()}
    if "normals" not in found and mesh.GetNormalsAttr().HasAuthoredValue():
        found["normals"] = UsdGeom.Primvar(mesh.GetNormalsAttr())
    return found


def _without_values(outcome: geometry.PrimvarOutcome) -> geometry.PrimvarOutcome:
    return replace(outcome, values=None)


@pytest.mark.parametrize("uv_set_names", [(), geometry.UV_SET_NAMES], ids=["default", "uv-set-names"])
def test_primvar_forms_follow_the_matrix(primvars: geometry.PrimvarMatrixScene, uv_set_names: tuple[str, ...]) -> None:
    for path, stated in primvars.meshes.items():
        mesh = UsdGeom.Mesh(primvars.stage.GetPrimAtPath(path))
        found = _primvars_of(mesh)
        outcomes = stated.primvars | (stated.with_uv_set_names if uv_set_names else {})
        assert set(outcomes) == set(found), path
        for name, outcome in outcomes.items():
            expected = _classify(name, found[name], mesh, set(found), uv_set_names)
            assert _without_values(outcome) == expected, (path, name)


def _components(value: object) -> tuple[float, ...]:
    """A Gf vector's or matrix's components, row by row; pxr's stubs don't declare them iterable."""
    return tuple(float(x) for x in numpy.asarray(value, dtype=float).ravel().tolist())


def _blender_value(value: object) -> geometry.Value:
    """One USD value as Blender holds it.

    Quaternions real part first, matrices as 16 values row by row (a 2x2 or 3x3 widened), integers narrowed to 32 bits,
    and vectors as tuples.
    """
    if isinstance(value, (Gf.Quatf, Gf.Quatd, Gf.Quath)):
        return (float(value.GetReal()), *_components(value.GetImaginary()))
    if isinstance(value, (Gf.Matrix2d, Gf.Matrix3d, Gf.Matrix4d)):
        size = int(len(_components(value)) ** 0.5)
        flat = _components(value)
        return geometry.widened(tuple(flat[i * size : (i + 1) * size] for i in range(size)))
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return (value + 2**31) % 2**32 - 2**31
    if isinstance(value, float):
        return value
    return _components(value)


def _attribute_values(primvar: UsdGeom.Primvar, domain: str, scalar: str) -> tuple[geometry.Value, ...]:
    """A non-constant primvar's values on its Blender domain, its indices expanded.

    On corners, a per-point or per-face value is on each of its corners.
    """
    values = [_blender_value(v) for v in primvar.ComputeFlattened()]
    if scalar in ("color3f", "color3d", "color3h"):
        values = [(*_components(v), 1.0) for v in values]
    interpolation = primvar.GetInterpolation()
    if domain == geometry.CORNER and interpolation in ("vertex", "varying"):
        values = [values[p] for p in geometry.GRID_CORNER_POINTS]
    elif domain == geometry.CORNER and interpolation == "uniform":
        values = [v for v in values for _ in range(4)]
    return tuple(values)


def _flat(value: object) -> list[float]:
    return list(_components(value))


def test_primvar_values_follow_the_conversions(primvars: geometry.PrimvarMatrixScene) -> None:
    for path, stated in primvars.meshes.items():
        mesh = UsdGeom.Mesh(primvars.stage.GetPrimAtPath(path))
        found = _primvars_of(mesh)
        for name, outcome in (stated.primvars | stated.with_uv_set_names).items():
            if outcome.values is None:
                continue
            primvar = found[name]
            if outcome.id_property is not None:
                flattened = primvar.ComputeFlattened()
                if _type(primvar)[1] and len(flattened) == 1:
                    expected: object = _blender_value(flattened[0])  # a one-element array as its element
                elif _type(primvar)[1]:
                    expected = tuple(_blender_value(v) for v in flattened)
                else:
                    expected = _blender_value(flattened)
            elif primvar.GetInterpolation() == UsdGeom.Tokens.constant:  # on every point: normals, or a held color
                value = _blender_value(primvar.ComputeFlattened()[0])
                if name == "displayColor":
                    value = (*_components(value), float(found["displayOpacity"].ComputeFlattened()[0]))
                expected = (value,) * 6
            else:
                assert outcome.attribute is not None
                expected = _attribute_values(primvar, outcome.attribute[2], _type(primvar)[0])
            assert _flat(outcome.values) == pytest.approx(_flat(expected), abs=1e-6), (path, name)


def test_display_colors(primvars: geometry.PrimvarMatrixScene) -> None:
    for path, stated in primvars.meshes.items():
        found = _primvars_of(UsdGeom.Mesh(primvars.stage.GetPrimAtPath(path)))
        color, opacity = found.get("displayColor"), found.get("displayOpacity")
        valid = color is not None and _type(color) == ("color3f", True)
        if color is not None and valid and color.GetInterpolation() == UsdGeom.Tokens.constant:
            alpha = float(opacity.ComputeFlattened()[0]) if opacity is not None else 1.0
            expected = (*_components(color.ComputeFlattened()[0]), alpha)
            assert stated.object_color == pytest.approx(expected), path
        else:
            assert stated.object_color is None, path
        assert stated.active_color == ("displayColor" if valid else None), path
