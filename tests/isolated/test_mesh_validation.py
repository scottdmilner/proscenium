"""The mesh translator's validation on F-MESH-VALIDITY, through the plan (M8 plan, B3).

Every count and index is checked before use, so the planner reads no input past its arrays (GEOM-01, GEOM-11, DIAG-13).
Each mesh is drawn, a placeholder box of its usable bounds, a marker without them, or for a nonfinite world transform
not drawn (XFORM-15), as Mesh Cases classify it, with its validation codes each reported once for its USD prim,
however many copies draw it. Expected values come from the fixture, which its bpy_free test checks against what the
layer authors. WrappingCounts could make a careless planner read past its arrays, so the plan is made in a fresh
process.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from fixtures import geometry
from support.mesh_forms import VALIDATION_CODES

from .harness import Runtime, run_isolated

if TYPE_CHECKING:
    from collections.abc import Iterator

BODY = Path(__file__).parent / "bodies/mesh_validation.py"


@pytest.fixture
def planned(wheel: Runtime, tmp_path: Path) -> dict[str, Any]:
    return run_isolated(wheel, BODY, "plan_mesh_validity", tmp_path, dest=str(tmp_path / "scene"))


@pytest.fixture
def scene(tmp_path: Path) -> Iterator[geometry.MeshValidityScene]:
    with geometry.mesh_validity(tmp_path / "expected") as scene:
        yield scene


def test_forms_follow_the_mesh_cases(planned: dict[str, Any], scene: geometry.MeshValidityScene) -> None:
    # MCLS: each copy of each mesh as the classification gives it; a nonfinite transform's copy has no object.
    for path, outcome in scene.meshes.items():
        for source, _context in outcome.copies:
            assert planned["forms"].get(source, str(geometry.MeshForm.NOT_DRAWN)) == str(outcome.form), (path, source)


def test_each_validation_code_once_per_usd_prim(planned: dict[str, Any], scene: geometry.MeshValidityScene) -> None:
    # DIAG-13, PVAR-22's rule for meshes: a code once for the prim, at its first copy, whatever its copy count.
    for path, outcome in scene.meshes.items():
        sources = sorted(source for source, _context in outcome.copies)
        reported = [Counter(planned["codes"].get(source, {})) for source in sources]
        assert reported[0] == Counter(outcome.codes & VALIDATION_CODES), path
        assert all(not counts for counts in reported[1:]), path


def test_a_placeholder_names_what_stands_in(planned: dict[str, Any], scene: geometry.MeshValidityScene) -> None:
    # MODEL-04, MODEL-05: a box of its usable bounds, which an inverted or nonfinite extent isn't, or a marker.
    descriptions = {geometry.MeshForm.BOX: "bounding box", geometry.MeshForm.MARKER: "empty marker"}
    for path, outcome in scene.meshes.items():
        if outcome.form in descriptions:
            first = min(source for source, _context in outcome.copies)
            assert planned["fallbacks"][first] == descriptions[outcome.form], path
