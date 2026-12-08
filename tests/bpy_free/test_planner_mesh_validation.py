"""The mesh translator's validation through the plan, on M8's geometry fixtures (M8 plan, B3).

Each primvar, subset, and kind of tag that fails its rules is left out of a mesh still drawn, with its code, reported
once per USD prim and, for a primvar or subset, once per primvar or subset (PVAR-16, PVAR-17, PVAR-22, PVAR-49, MCLS-20,
MCLS-53, MCLS-55, MCLS-59). A primvar's diagnostic names the property Hydra read it from, on its source (B4). A time
change reaches what Hydra never flags as time-varying, so an incremental capture at each time code plans what a fresh
one does (B2). Expected values come from the fixtures, whose bpy_free tests check them against what their layers author;
until B4 converts all of a mesh, only the codes the planner reports so far are compared (support/mesh_forms.py).
F-MESH-VALIDITY, whose input could crash a careless planner, is planned in isolated/.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import pytest
from pxr import Sdf, Usd, UsdGeom

from fixtures import geometry
from proscenium_sync import planner
from support.mesh_forms import PLANNED_CODES, copy_forms, form_of, reported_codes
from support.time_codes import sampled

from .plan_checks import CONTEXT, SETTINGS, plan_at

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

MESH = geometry.MeshForm.MESH


def _time(time_code: float | None) -> Usd.TimeCode:
    return Usd.TimeCode.Default() if time_code is None else Usd.TimeCode(time_code)


def _messages(plan: planner.Plan, source: str, code: str) -> list[str]:
    return [d.message for d in plan.diagnostics if d.source_path == source and d.code == code]


def _property_paths(plan: planner.Plan, source: str, code: str, name: str) -> list[str]:
    return [
        d.property_path
        for d in plan.diagnostics
        if d.source_path == source and d.code == code and f"primvar {name} " in d.message
    ]


def _primvar_property(stage: Usd.Stage, path: str, name: str) -> str:
    """The path of the property Hydra reads a mesh's primvar `name` from.

    That is primvars:<name> where it has an authored value, but the point-based velocities and accelerations, whose
    namespaced primvars Hydra never reads (checked).
    """
    prim = stage.GetPrimAtPath(path)
    namespaced = UsdGeom.PrimvarsAPI(prim).GetPrimvar(name).GetAttr()
    plain = name in (UsdGeom.Tokens.velocities, UsdGeom.Tokens.accelerations) or not namespaced.HasAuthoredValue()
    return str((prim.GetAttribute(name) if plain else namespaced).GetPath())


@pytest.fixture
def primvars(tmp_path: Path) -> Iterator[geometry.PrimvarMatrixScene]:
    with geometry.primvar_matrix(tmp_path) as scene:
        yield scene


def test_primvars_failing_their_rules_are_reported_each_once(primvars: geometry.PrimvarMatrixScene) -> None:
    # PVAR-16, PVAR-17, PVAR-22, PVAR-49, PVAR-50: Invalid's wrongSize, badIndex, shortIndices, and unknownInterpolation
    # with invalid-primvar, and pairs, of elementSize 2, with unsupported-primvar, each once and named; every other mesh
    # drawn without either.
    plan = plan_at(primvars.stage, 0.0)
    forms, reported = copy_forms(plan), reported_codes(plan)
    for path, mesh in primvars.meshes.items():
        assert form_of(forms, path) is MESH, path
        expected = Counter(o.code for o in mesh.primvars.values() if o.code in PLANNED_CODES)
        assert reported.get(path, Counter()) == expected, path
        for name, outcome in mesh.primvars.items():
            if outcome.code is not None and outcome.code in PLANNED_CODES:
                assert any(f"primvar {name} " in m for m in _messages(plan, path, outcome.code)), (path, name)
                expected_path = _primvar_property(primvars.stage, path, name)
                assert _property_paths(plan, path, outcome.code, name) == [expected_path], (path, name)


def _triangle(stage: Usd.Stage, path: str) -> UsdGeom.Mesh:
    mesh = UsdGeom.Mesh.Define(stage, path)
    mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    mesh.CreateFaceVertexCountsAttr([3])
    mesh.CreateFaceVertexIndicesAttr([0, 1, 2])
    mesh.CreatePointsAttr([(0, 0, 0), (1, 0, 0), (0, 1, 0)])
    return mesh


def test_a_primvar_diagnostic_names_the_property_hydra_reads(primvars: geometry.PrimvarMatrixScene) -> None:
    # PVAR-50: each of normals, velocities, and accelerations authored both namespaced and not, each with too few
    # values for its points under one of them, and wrongSize under its namespace alone: each invalid-primvar names the
    # property whose size it reports, primvars:normals winning, as UsdGeomMesh specifies, and the point-based velocities
    # and accelerations. One for a constant primvar the mesh inherits, its index outside its values, names none.
    stage = primvars.stage
    mesh = _triangle(stage, "/Properties/Mesh")
    api = UsdGeom.PrimvarsAPI(mesh)
    vectors = UsdGeom.Tokens.vertex
    for name, plain in (("normals", mesh.CreateNormalsAttr), ("velocities", mesh.CreateVelocitiesAttr)):
        plain([(0, 0, 1)])
        api.CreatePrimvar(name, Sdf.ValueTypeNames.Vector3fArray, vectors).Set([(0, 0, 1), (0, 0, 1)])
    mesh.CreateAccelerationsAttr([(0, 0, 1)])
    api.CreatePrimvar("accelerations", Sdf.ValueTypeNames.Vector3fArray, vectors).Set([(0, 0, 1), (0, 0, 1)])
    api.CreatePrimvar("wrongSize", Sdf.ValueTypeNames.FloatArray, vectors).Set([0.0, 1.0])
    parent = UsdGeom.PrimvarsAPI(stage.GetPrimAtPath("/Properties"))
    inherited = parent.CreatePrimvar("inheritedIndex", Sdf.ValueTypeNames.FloatArray, UsdGeom.Tokens.constant)
    inherited.Set([0.0])
    inherited.SetIndices([3])
    plan = plan_at(stage, 0.0)
    expected = {
        "normals": ("/Properties/Mesh.primvars:normals", "has 2 values"),
        "velocities": ("/Properties/Mesh.velocities", "has 1 values"),
        "accelerations": ("/Properties/Mesh.accelerations", "has 1 values"),
        "wrongSize": ("/Properties/Mesh.primvars:wrongSize", "has 2 values"),
        "inheritedIndex": ("", "has an index outside its 1 values"),
    }
    ours = [d for d in plan.diagnostics if d.source_path == "/Properties/Mesh"]
    reported = {
        name: [(d.property_path, d.message) for d in ours if f"primvar {name} " in d.message] for name in expected
    }
    for name, (property_path, size) in expected.items():
        assert [(p, size in m) for p, m in reported[name]] == [(property_path, True)], name
    for name in ("normals", "velocities", "accelerations", "wrongSize"):
        assert expected[name][0] == _primvar_property(stage, "/Properties/Mesh", name), name


def test_normals_without_a_namespaced_value_are_named_as_hydra_reads_them(
    primvars: geometry.PrimvarMatrixScene,
) -> None:
    # PVAR-50: a mesh whose primvars:normals is only declared, and one whose primvars:normals is blocked, each with a
    # one-value normals for its three points: Hydra reads normals, so each invalid-primvar names normals.
    stage = primvars.stage
    for path, blocked in (("/Declared/Mesh", False), ("/Blocked/Mesh", True)):
        mesh = _triangle(stage, path)
        mesh.CreateNormalsAttr([(0, 0, 1)])
        namespaced = UsdGeom.PrimvarsAPI(mesh).CreatePrimvar(
            "normals", Sdf.ValueTypeNames.Normal3fArray, UsdGeom.Tokens.vertex
        )
        if blocked:
            namespaced.GetAttr().Block()
    plan = plan_at(stage, 0.0)
    for path in ("/Declared/Mesh", "/Blocked/Mesh"):
        reported = [
            (d.property_path, "has 1 values" in d.message)
            for d in plan.diagnostics
            if d.source_path == path and "primvar normals " in d.message
        ]
        assert reported == [(f"{path}.normals", True)], path
        assert _primvar_property(stage, path, "normals") == f"{path}.normals", path


LISTED = 10  # the diagnostics one problem gets before one counts the rest (with the user; diagnostics.h)


def test_a_repeated_primvar_problem_names_each_copys_property(primvars: geometry.PrimvarMatrixScene) -> None:
    # PVAR-50, DIAG-16: the same invalid primvar on fourteen prototypes' meshes, each its own USD prim, drawn through an
    # instance each: one problem, its first ten listed in source order, each with the property on its instance's copy,
    # then one counting the rest, which names neither source nor property.
    stage = primvars.stage
    for index in range(14):
        definition = stage.CreateClassPrim(f"/Definitions/Shard{index:02}")
        mesh = _triangle(stage, f"{definition.GetPath()}/Mesh")
        UsdGeom.PrimvarsAPI(mesh).CreatePrimvar("shardSize", Sdf.ValueTypeNames.FloatArray, UsdGeom.Tokens.vertex).Set(
            [0.0, 1.0]
        )
        instance = stage.DefinePrim(f"/Shards/I{index:02}")
        instance.GetReferences().AddInternalReference(definition.GetPath())
        instance.SetInstanceable(True)
    plan = plan_at(stage, 0.0)
    reports = [d for d in plan.diagnostics if "primvar shardSize " in d.message]
    sources = [f"/Shards/I{i:02}/Mesh" for i in range(LISTED)]
    assert [d.source_path for d in reports] == [*sources, ""]
    assert [d.property_path for d in reports] == [*(f"{s}.primvars:shardSize" for s in sources), ""]
    assert reports[-1].message.endswith("(and 4 more with the same problem, not listed)")


@pytest.fixture
def subsets(tmp_path: Path) -> Iterator[geometry.GeomSubsetsScene]:
    with geometry.geom_subsets(tmp_path) as scene:
        yield scene


def test_subsets_failing_their_rules_are_reported(subsets: geometry.GeomSubsetsScene) -> None:
    # MCLS-53, MCLS-55, MCLS-59, and Face Subsets' overlaps and element types: each mesh's codes at both sampled time
    # codes, TimeSampledPartition a partition at each, though ValidateFamily rejects it, and a face one subset lists
    # twice no overlap.
    for time_code in subsets.time_codes:
        plan = plan_at(subsets.stage, time_code)
        forms, reported = copy_forms(plan), reported_codes(plan)
        for path, mesh in subsets.meshes.items():
            assert form_of(forms, path) is MESH, (path, time_code)
            assert reported.get(path, Counter()) == Counter(mesh.codes & PLANNED_CODES), (path, time_code)


@pytest.fixture
def subdivision(tmp_path: Path) -> Iterator[geometry.SubdivisionScene]:
    with geometry.subdivision(tmp_path) as scene:
        yield scene


def test_invalid_tags_are_reported_once(subdivision: geometry.SubdivisionScene) -> None:
    # MCLS-20, MCLS-28: invalid-mesh-tags once for each mesh with a tag or token USD rejects, which stays a mesh.
    plan = plan_at(subdivision.stage, 0.0)
    forms, reported = copy_forms(plan), reported_codes(plan)
    for path, mesh in subdivision.meshes.items():
        assert form_of(forms, path) is MESH, path
        assert reported.get(path, Counter()) == Counter(mesh.codes & PLANNED_CODES), path


@pytest.fixture
def varying(tmp_path: Path) -> Iterator[geometry.VaryingMeshScene]:
    with geometry.varying_mesh(tmp_path) as scene:
        yield scene


def _forms_and_codes(plan: planner.Plan) -> tuple[dict[str, geometry.MeshForm], dict[str, Counter[str]]]:
    return copy_forms(plan), reported_codes(plan)


def test_forms_and_codes_at_each_time_code(varying: geometry.VaryingMeshScene) -> None:
    # MCLS-07, MCLS-20, MCLS-53, PVAR-48: each mesh's form and codes at each sampled time code, from a fresh capture.
    for time_code in sampled("F-VARYING-MESH", varying.variation).time_codes:
        chain = planner.SceneIndexChain(varying.stage)
        try:
            forms, reported = _forms_and_codes(planner.plan(chain.capture(_time(time_code)), SETTINGS, CONTEXT))
        finally:
            chain.release()
        for path in varying.meshes:
            assert form_of(forms, path) is varying.form(path, time_code), (path, time_code)
            assert reported.get(path, Counter()) == Counter(varying.codes(path, time_code)), (path, time_code)


def test_time_changes_reach_what_hydra_never_flags(varying: geometry.VaryingMeshScene) -> None:
    # B2: one chain moved through the sampled time codes in order, and back, plans at each what a fresh chain does,
    # though orientation, scheme, tags, and subsets' indices change only between time codes Hydra never dirties them
    # at, unless the source-info filter flags them.
    time_codes = [t for t in sampled("F-VARYING-MESH", varying.variation).time_codes if t is not None]
    chain = planner.SceneIndexChain(varying.stage)
    try:
        for time_code in [*time_codes, *reversed(time_codes)]:
            incremental = _forms_and_codes(planner.plan(chain.capture(_time(time_code)), SETTINGS, CONTEXT))
            assert incremental == _forms_and_codes(plan_at(varying.stage, time_code)), time_code
            forms, reported = incremental
            for path in varying.meshes:
                assert reported.get(path, Counter()) == Counter(varying.codes(path, time_code)), (path, time_code)
    finally:
        chain.release()
