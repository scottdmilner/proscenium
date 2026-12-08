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


def _topology(content: planner.MeshContent) -> dict[str, Any]:
    """A mesh content's points, each Blender face's points, slots, holes, and sidedness, as plain values."""
    offsets = memoryview(content.face_offsets).tolist()
    corners = memoryview(content.corner_points).tolist()
    ends = [*offsets[1:], len(corners)]
    points = memoryview(content.points)
    flat = points.cast("B").cast("f")  # as a builder gives them to foreach_set
    return {
        "points": flat.tolist(),
        "points_format": (points.format, points.ndim, points.readonly),
        "flat_points_format": (flat.format, flat.ndim, flat.readonly),
        "face_points": [corners[start:end] for start, end in zip(offsets, ends, strict=True)],
        "hole_faces": memoryview(content.hole_faces).tolist() or None,
        "material_slot_subsets": list(content.material_slot_subsets),
        "face_material_slots": memoryview(content.face_material_slots).tolist(),
        "double_sided": content.double_sided,
    }


def plan_mesh_validity(dest: str) -> dict[str, Any]:
    """Each drawn copy's form and mesh topology, and each source's codes with their counts and fallback descriptions."""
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
        names = plan.translator_names
        translators = memoryview(plan.copy_translator_indices).tolist()
        contents = memoryview(plan.copy_content_indices).tolist()
        meshes = plan.mesh_contents
        topologies = {
            entry.source_path: _topology(meshes[content])
            for entry, translator, content in zip(plan.correspondence, translators, contents, strict=True)
            if names[translator] == "mesh"
        }
        return {
            "forms": {source: str(form) for source, form in copy_forms(plan).items()},
            "topologies": topologies,
            "codes": {source: dict(counts) for source, counts in reported_codes(plan).items()},
            "fallbacks": {d.source_path: d.fallback_description for d in plan.diagnostics if d.code == "invalid-mesh"},
        }
