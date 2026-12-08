"""The planner's snapshot is frozen: nothing after capture changes it, and what it lends outlives it (M6 plan, B1).

The snapshot is opaque to Python, so each check reads it through the minimal plan, on F-TRANSFORMS' cases
"snapshot-independence" (SNAP-10, SNAP-11).
"""

from __future__ import annotations

import gc
from typing import TYPE_CHECKING, Any

import pytest
from pxr import Gf, Usd

from fixtures import evaluation
from proscenium_sync import planner
from support.usd import open_stage_without_cache

from .plan_checks import CONTEXT, SETTINGS

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

EDITED, REMOVED = "/World/Ordered", "/World/Mirrored"


@pytest.fixture
def transforms(tmp_path: Path) -> Iterator[evaluation.TransformsScene]:
    with evaluation.transforms(tmp_path) as scene:
        yield scene


def _contents(plan: planner.Plan) -> tuple[Any, ...]:
    """Everything the plan holds, as plain values."""
    return (
        plan.time_code,
        [
            (r.role, r.source_entity_path, r.object_index_in_copy, r.source_entity_paths, r.dependency_resource_indices)
            for r in plan.resources
        ],
        [(c.object_resource_index, c.source_path) for c in plan.correspondence],
        [
            memoryview(b).tolist()
            for b in (plan.copy_world_matrices, plan.copy_object_resource_indices, plan.copy_translator_indices)
        ],
        [memoryview(b).tolist() for b in (plan.copy_content_indices, plan.placeholder_bounds)],
        [(c.representative_source_path, memoryview(c.extent).tolist(), c.content_key) for c in plan.mesh_contents],
    )


def _sources(plan: planner.Plan) -> set[str]:
    return {c.source_path for c in plan.correspondence}


def test_edits_and_time_changes_after_capture_leave_the_snapshot(transforms: evaluation.TransformsScene) -> None:
    stage = transforms.stage
    chain = planner.SceneIndexChain(stage)
    snapshot = chain.capture(Usd.TimeCode(0.0))
    before = _contents(planner.plan(snapshot, SETTINGS, CONTEXT))
    stage.GetPrimAtPath(EDITED).GetAttribute("xformOp:translate").Set(Gf.Vec3d(9, 9, 9))
    stage.RemovePrim(REMOVED)
    later = chain.capture(Usd.TimeCode(10.0))  # moves the chain and applies the edits
    try:
        assert _contents(planner.plan(snapshot, SETTINGS, CONTEXT)) == before
        # The edits reached the chain, so the check above could fail.
        assert f"{REMOVED}/Geom" in _sources(planner.plan(snapshot, SETTINGS, CONTEXT))
        assert f"{REMOVED}/Geom" not in _sources(planner.plan(later, SETTINGS, CONTEXT))
    finally:
        chain.release()


def test_lent_buffers_outlive_the_plan_snapshot_chain_and_stage(transforms: evaluation.TransformsScene) -> None:
    stage = open_stage_without_cache(transforms.root_layer_path)
    chain = planner.SceneIndexChain(stage)
    plan = planner.plan(chain.capture(Usd.TimeCode(0.0)), SETTINGS, CONTEXT)
    extents = [c.extent for c in plan.mesh_contents]
    # The Tetra's extent.
    assert extents and all(memoryview(e).tolist() == [0.0, 0.0, 0.0, 1.0, 1.0, 1.0] for e in extents)
    # A mesh's points and topology are Hydra's arrays, or the planner's, held past the plan (M8 plan, B4).
    topology = [b for c in plan.mesh_contents for b in (c.points, c.face_offsets, c.corner_points)]
    assert all(len(memoryview(b)) for b in topology)
    lent = [*extents, *topology, plan.copy_world_matrices, plan.copy_object_resource_indices, plan.copy_content_indices]
    values = [memoryview(b).tolist() for b in lent]
    chain.release()
    del plan, chain, stage
    gc.collect()
    assert [memoryview(b).tolist() for b in lent] == values
