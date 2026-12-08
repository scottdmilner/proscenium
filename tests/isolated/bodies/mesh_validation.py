"""Isolated body: plan F-MESH-VALIDITY in a fresh process.

Its WrappingCounts would make a planner that sums corner counts in 32 bits read past its arrays. Runs in a fresh
process (isolated/harness.py); see tests/isolated/test_mesh_validation.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pxr import Usd

from fixtures import evaluation, geometry
from proscenium_sync import planner
from support.mesh_forms import copy_forms, reported_codes


def plan_mesh_validity(dest: str) -> dict[str, Any]:
    """Each drawn copy's form, and each source's validation codes with their counts and fallback descriptions."""
    with geometry.mesh_validity(Path(dest)) as scene:
        chain = planner.SceneIndexChain(scene.stage)
        try:
            plan = planner.plan(
                chain.capture(Usd.TimeCode(0.0)),
                planner.PlanSettings(evaluation.VIEWPORT_PURPOSES, evaluation.RENDER_PURPOSES),
                planner.PlanningContext(unit_scale=1.0, representation_version=1),
            )
        finally:
            chain.release()
        return {
            "forms": {source: str(form) for source, form in copy_forms(plan).items()},
            "codes": {source: dict(counts) for source, counts in reported_codes(plan).items()},
            "fallbacks": {d.source_path: d.fallback_description for d in plan.diagnostics if d.code == "invalid-mesh"},
        }
