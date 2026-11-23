"""F-BATCHES states the batches each synchronization makes, derived from its layer by the batch key.

DECISIONS.md "Geometry sharing": copies batch when their content, destinations, constant primvars' names and types,
object color, and rank among coincident copies, ordered by source path, are equal, in groups of at least 3.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy
import pytest
from pxr import Tf, Usd, UsdGeom

from fixtures import geometry

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fixtures.edit_sequence import CopyIdentity

MESH = Tf.Type.Find(UsdGeom.Mesh)
COLOR_PRIMVARS = ("displayColor", "displayOpacity")


@pytest.fixture
def scene(tmp_path: Path) -> Iterator[geometry.BatchesScene]:
    # Function-scoped: the edits change the live stage.
    with geometry.batches(tmp_path) as scene:
        yield scene


def _copies(stage: Usd.Stage) -> dict[CopyIdentity, Usd.Prim]:
    found = {}
    for prim in Usd.PrimRange(stage.GetPseudoRoot(), Usd.TraverseInstanceProxies()):
        if prim.IsA(MESH):
            instance = prim.GetParent()
            found[(str(prim.GetPath()), (str(instance.GetPath()),))] = prim
    return found


def _constant(primvar: UsdGeom.Primvar) -> tuple[float, ...]:
    return tuple(float(x) for x in numpy.asarray(primvar.ComputeFlattened(), dtype=float).ravel().tolist())


def _key(prim: Usd.Prim) -> tuple[object, ...]:
    """A copy's batch key, before its rank among coincident copies."""
    content = str(prim.GetPrimInPrototype().GetPath())  # each prototype's mesh has content of its own
    inherited = {pv.GetPrimvarName(): pv for pv in UsdGeom.PrimvarsAPI(prim).FindPrimvarsWithInheritance()}
    constants = {name: pv for name, pv in inherited.items() if pv.GetInterpolation() == UsdGeom.Tokens.constant}
    signature = tuple(
        sorted((name, str(pv.GetTypeName())) for name, pv in constants.items() if name not in COLOR_PRIMVARS)
    )
    color = tuple(
        _constant(constants[name]) if name in constants and constants[name].HasValue() else ()
        for name in COLOR_PRIMVARS
    )
    visible = UsdGeom.Imageable(prim).ComputeVisibility() != UsdGeom.Tokens.invisible
    return (content, visible, signature, color)


def _batches(stage: Usd.Stage) -> frozenset[frozenset[CopyIdentity]]:
    cache, groups, repeats = UsdGeom.XformCache(), {}, {}
    for identity, prim in sorted(_copies(stage).items()):  # by source path
        key = _key(prim)
        # The world transform as Blender holds it, in 32-bit floats, as a pick sees it.
        placed = (key, numpy.asarray(cache.GetLocalToWorldTransform(prim), dtype=numpy.float32).tobytes())
        rank = repeats.get(placed, 0)
        repeats[placed] = rank + 1
        groups.setdefault((key, rank), set()).add(identity)
    return frozenset(frozenset(group) for group in groups.values() if len(group) >= geometry.BATCH_MINIMUM)


def test_copies_are_every_mesh_copy(scene: geometry.BatchesScene) -> None:
    assert scene.copies == set(_copies(scene.stage))


def test_first_synchronization(scene: geometry.BatchesScene) -> None:
    assert scene.batches == _batches(scene.stage)


def test_after_each_edit(scene: geometry.BatchesScene) -> None:
    for edit in scene.edits:
        edit.apply(scene.stage)
        assert set(_copies(scene.stage)) == scene.copies, edit.name
        assert edit.batches == _batches(scene.stage), edit.name


def test_every_edit_changes_or_keeps_what_it_says(scene: geometry.BatchesScene) -> None:
    # Each edit but tint-value changes the batches; tint-value changes a value inside one.
    before = scene.batches
    for edit in scene.edits:
        assert (edit.batches == before) == (edit.name == "tint-value"), edit.name
        before = edit.batches


def test_pebble_is_one_prim_drawn_three_times(scene: geometry.BatchesScene) -> None:
    # Its wrong-sized primvar is one diagnostic for one prim with three copies (PVAR-22).
    prototypes = {
        str(prim.GetPrimInPrototype().GetPath())
        for identity, prim in _copies(scene.stage).items()
        if identity[1][0].startswith(f"{geometry.WORLD}/Trio")
    }
    assert len(prototypes) == 1


def test_varying_batch(scene: geometry.BatchesScene) -> None:
    # Flutter's mesh varies, so its key is its source and its batch the same at each time code, though its points
    # differ there.
    assert scene.varying_batch in scene.batches
    copy = sorted(scene.varying_batch)[0]
    mesh = UsdGeom.Mesh(scene.stage.GetPrimAtPath(copy[0]).GetPrimInPrototype())
    first, second = scene.resynchronized_time_codes
    assert mesh.GetPointsAttr().Get(first) != mesh.GetPointsAttr().Get(second)
    assert mesh.GetPointsAttr().GetNumTimeSamples() > 1
