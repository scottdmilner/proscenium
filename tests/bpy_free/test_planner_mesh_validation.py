"""The mesh translator's validation through the plan, on M8's geometry fixtures (M8 plan, B3).

Each primvar, subset, and kind of tag that fails its rules is left out of a mesh still drawn, with its code, reported
once per USD prim and, for a primvar or subset, once per primvar or subset (PVAR-16, PVAR-17, PVAR-22, PVAR-49,
MCLS-20, MCLS-53, MCLS-55, MCLS-59). A time change reaches what Hydra never flags as time-varying, so an incremental
capture at each time code plans what a fresh one does (B2). Expected values come from the fixtures, whose bpy_free
tests check them against what their layers author; until B4 converts meshes, only the validation's codes are compared
(support/mesh_forms.py). F-MESH-VALIDITY, whose input could crash a careless planner, is planned in isolated/.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import pytest
from pxr import Usd

from fixtures import geometry
from proscenium_sync import planner
from support.mesh_forms import VALIDATION_CODES, copy_forms, form_of, reported_codes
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


@pytest.fixture
def primvars(tmp_path: Path) -> Iterator[geometry.PrimvarMatrixScene]:
    with geometry.primvar_matrix(tmp_path) as scene:
        yield scene


def test_primvars_failing_their_rules_are_reported_each_once(primvars: geometry.PrimvarMatrixScene) -> None:
    # PVAR-16, PVAR-17, PVAR-22, PVAR-49: Invalid's wrongSize, badIndex, shortIndices, and unknownInterpolation with
    # invalid-primvar, and pairs, of elementSize 2, with unsupported-primvar, each once and named; every other mesh
    # drawn without either.
    plan = plan_at(primvars.stage, 0.0)
    forms, reported = copy_forms(plan), reported_codes(plan)
    for path, mesh in primvars.meshes.items():
        assert form_of(forms, path) is MESH, path
        expected = Counter(o.code for o in mesh.primvars.values() if o.code in VALIDATION_CODES)
        assert reported.get(path, Counter()) == expected, path
        for name, outcome in mesh.primvars.items():
            if outcome.code is not None and outcome.code in VALIDATION_CODES:
                assert any(f"primvar {name} " in m for m in _messages(plan, path, outcome.code)), (path, name)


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
            assert reported.get(path, Counter()) == Counter(mesh.codes & VALIDATION_CODES), (path, time_code)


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
        assert reported.get(path, Counter()) == Counter(mesh.codes & VALIDATION_CODES), path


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
