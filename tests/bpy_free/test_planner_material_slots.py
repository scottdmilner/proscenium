"""The mesh translator's material slots through the plan, on F-GEOM-SUBSETS (M8 plan, B4).

Slot 0 is a mesh's own binding, and each materialBind subset kept is a slot after it, by name. A face takes the first
kept subset by name holding it, or slot 0 (GEOM-08, MCLS-53, MCLS-55, MCLS-59), at each time code, so a partition
authored only as time samples assigns its faces at each. Expected values come from the fixture, whose bpy_free test
checks them against what its layer authors.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from fixtures import geometry

from .plan_checks import plan_at

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from proscenium_sync import planner


@pytest.fixture
def subsets(tmp_path: Path) -> Iterator[geometry.GeomSubsetsScene]:
    with geometry.geom_subsets(tmp_path) as scene:
        yield scene


def _contents_by_source(plan: planner.Plan) -> dict[str, planner.MeshContent]:
    """Each mesh copy's content, by its source path."""
    names = plan.translator_names
    translators = memoryview(plan.copy_translator_indices).tolist()
    indices = memoryview(plan.copy_content_indices).tolist()
    contents = plan.mesh_contents
    return {
        entry.source_path: contents[index]
        for entry, translator, index in zip(plan.correspondence, translators, indices, strict=True)
        if names[translator] == "mesh"
    }


def test_faces_take_their_subsets_slots(subsets: geometry.GeomSubsetsScene) -> None:
    for time_code in subsets.time_codes:
        contents = _contents_by_source(plan_at(subsets.stage, time_code))
        for path, mesh in subsets.meshes.items():
            content = contents[path]
            assert (None, *content.material_slot_subsets) == mesh.slots, (path, time_code)
            face_count = len(memoryview(content.face_offsets))
            # An empty buffer is every face at slot 0, as Blender's material_index is without the attribute.
            face_slots = tuple(memoryview(content.face_material_slots).tolist()) or (0,) * face_count
            assert face_slots == mesh.face_slots[time_code], (path, time_code)


def test_slots_buffer_is_blenders_type(subsets: geometry.GeomSubsetsScene) -> None:
    content = _contents_by_source(plan_at(subsets.stage, 0.0))[f"{geometry.WORLD}/Partition"]
    view = memoryview(content.face_material_slots)
    assert (view.format, view.ndim, view.readonly) == ("i", 1, True)
