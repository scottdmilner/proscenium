"""F-VARYING-MESH states what its layer authors at every sampled time code, by USD's own APIs."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy
import pytest
from pxr import Tf, Usd, UsdGeom

from fixtures import geometry
from support.time_codes import sampled

if TYPE_CHECKING:
    from collections.abc import Iterator

MESH = Tf.Type.Find(UsdGeom.Mesh)
Variation = geometry.MeshVariation
type Content = tuple[tuple[object, ...], ...]


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> Iterator[geometry.VaryingMeshScene]:
    with geometry.varying_mesh(tmp_path_factory.mktemp("varying_mesh")) as scene:
        yield scene


def _time_codes(scene: geometry.VaryingMeshScene) -> tuple[float | None, ...]:
    return sampled("F-VARYING-MESH", scene.variation).time_codes


def _values(attribute: Usd.Attribute, time: Usd.TimeCode) -> tuple[object, ...]:
    value = attribute.Get(time)
    return () if value is None else tuple(numpy.asarray(value).ravel().tolist())


def _aspects(mesh: UsdGeom.Mesh, time_code: float | None) -> dict[geometry.MeshVariation, tuple[object, ...]]:
    """A mesh's content at a time code, by what may vary."""
    time = Usd.TimeCode.Default() if time_code is None else Usd.TimeCode(time_code)
    primvars = tuple(
        (pv.GetPrimvarName(), _values(pv.GetAttr(), time)) for pv in UsdGeom.PrimvarsAPI(mesh).GetAuthoredPrimvars()
    )
    return {
        Variation.POINTS: _values(mesh.GetPointsAttr(), time),
        Variation.TOPOLOGY: _values(mesh.GetFaceVertexCountsAttr(), time)
        + _values(mesh.GetFaceVertexIndicesAttr(), time),
        Variation.NORMALS: _values(mesh.GetNormalsAttr(), time),
        Variation.PRIMVARS: primvars,
    }


def _form(mesh: UsdGeom.Mesh, time_code: float | None) -> geometry.MeshForm:
    """A mesh's form by Mesh Cases at a time code.

    Points missing, counts not matching the indices, or an index out of range make a placeholder: a box of an authored
    extent, else a marker.
    """
    time = Usd.TimeCode.Default() if time_code is None else Usd.TimeCode(time_code)
    points = mesh.GetPointsAttr().Get(time)
    counts = list(mesh.GetFaceVertexCountsAttr().Get(time) or [])
    indices = list(mesh.GetFaceVertexIndicesAttr().Get(time) or [])
    valid = points is not None and sum(counts) == len(indices) and all(0 <= i < len(points) for i in indices)
    if valid:
        return geometry.MeshForm.MESH
    return geometry.MeshForm.BOX if mesh.GetExtentAttr().HasAuthoredValue() else geometry.MeshForm.MARKER


def test_meshes_are_every_mesh(scene: geometry.VaryingMeshScene) -> None:
    assert set(scene.meshes) == {str(p.GetPath()) for p in scene.stage.Traverse() if p.IsA(MESH)}


def test_what_varies(scene: geometry.VaryingMeshScene) -> None:
    for path, stated in scene.meshes.items():
        mesh = UsdGeom.Mesh(scene.stage.GetPrimAtPath(path))
        by_time = [_aspects(mesh, time_code) for time_code in _time_codes(scene)]
        varying = {aspect for aspect in Variation if len({content[aspect] for content in by_time}) > 1}
        assert stated.varying == varying, path


def test_forms(scene: geometry.VaryingMeshScene) -> None:
    for path in scene.meshes:
        mesh = UsdGeom.Mesh(scene.stage.GetPrimAtPath(path))
        for time_code in _time_codes(scene):
            assert scene.form(path, time_code) == _form(mesh, time_code), (path, time_code)


def test_topology_returns(scene: geometry.VaryingMeshScene) -> None:
    # The mesh cached at 20 is the one at 0 again, with its corner and face values.
    for name in ("ChangingTopology", "GrowingPoints"):
        mesh = UsdGeom.Mesh(scene.stage.GetPrimAtPath(f"{geometry.WORLD}/{name}"))
        assert _aspects(mesh, 0.0) == _aspects(mesh, 20.0), name
        assert _aspects(mesh, 0.0)[Variation.TOPOLOGY] != _aspects(mesh, 10.0)[Variation.TOPOLOGY], name


def test_sharing(scene: geometry.VaryingMeshScene) -> None:
    # Mesh Content: equal content shares, except that a varying mesh keys on its own source as well.
    keys: dict[object, set[str]] = {}
    for path, stated in scene.meshes.items():
        mesh = UsdGeom.Mesh(scene.stage.GetPrimAtPath(path))
        content = tuple(_aspects(mesh, scene.synchronized).values())
        keys.setdefault((content, path if stated.varying else None), set()).add(path)
    assert set(scene.shared) == {frozenset(group) for group in keys.values() if len(group) > 1}


def test_twins_are_equal_at_every_time_code(scene: geometry.VaryingMeshScene) -> None:
    # So only the varying rule keeps them apart.
    twin_a, twin_b = (UsdGeom.Mesh(scene.stage.GetPrimAtPath(f"{geometry.WORLD}/Twin{x}")) for x in "AB")
    for time_code in _time_codes(scene):
        assert _aspects(twin_a, time_code) == _aspects(twin_b, time_code), time_code


def test_cache_groupings(scene: geometry.VaryingMeshScene) -> None:
    first, *others = scene.cache_groupings
    expected = sorted(time_code for call in first for time_code in call)
    assert scene.synchronized not in expected
    assert any(time_code != int(time_code) for time_code in expected)  # a subframe
    for grouping in others:
        assert sorted(time_code for call in grouping for time_code in call) == expected
