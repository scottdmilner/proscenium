"""The mesh translator's validation and topology on F-MESH-VALIDITY, through the plan (M8 plan, B3 and B4).

Every count and index is checked before use, so the planner reads no input past its arrays (GEOM-01, GEOM-11, DIAG-13).
Each mesh is drawn, a placeholder box of its usable bounds, a marker without them, or for a nonfinite world transform
not drawn (XFORM-15), as Mesh Cases classify it, with its codes each reported once for its USD prim, however many copies
draw it. A drawn mesh holds its points, the faces Blender keeps with their points in Blender's order, its hole faces,
the faces its subsets assign, and its doubleSided (GEOM-03, GEOM-08, GEOM-12). Expected values come from the fixture,
which its bpy_free test checks against what the layer authors, and points from the layer. WrappingCounts could make a
careless planner read past its arrays, so the plan is made in a fresh process.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from pxr import UsdGeom

from fixtures import geometry
from support.authored_faces import authored_faces, blender_face_points
from support.mesh_forms import PLANNED_CODES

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


def test_each_code_once_per_usd_prim(planned: dict[str, Any], scene: geometry.MeshValidityScene) -> None:
    # DIAG-13, PVAR-22's rule for meshes: a code once for the prim, at its first copy, whatever its copy count.
    for path, outcome in scene.meshes.items():
        sources = sorted(source for source, _context in outcome.copies)
        reported = [Counter(planned["codes"].get(source, {})) for source in sources]
        assert reported[0] == Counter(outcome.codes & PLANNED_CODES), path
        assert all(not counts for counts in reported[1:]), path


def test_a_placeholder_names_what_stands_in(planned: dict[str, Any], scene: geometry.MeshValidityScene) -> None:
    # MODEL-04, MODEL-05: a box of its usable bounds, which an inverted or nonfinite extent isn't, or a marker.
    descriptions = {geometry.MeshForm.BOX: "bounding box", geometry.MeshForm.MARKER: "empty marker"}
    for path, outcome in scene.meshes.items():
        if outcome.form in descriptions:
            first = min(source for source, _context in outcome.copies)
            assert planned["fallbacks"][first] == descriptions[outcome.form], path


def _drawn_meshes(planned: dict[str, Any], scene: geometry.MeshValidityScene) -> Iterator[tuple[str, Any, Any]]:
    """Each drawn mesh's path, outcome, and planned topology, at its one copy."""
    for path, outcome in scene.meshes.items():
        if outcome.form is geometry.MeshForm.MESH:
            ((source, _context),) = outcome.copies
            yield path, outcome, planned["topologies"][source]


def test_faces_blender_keeps_in_blenders_order(planned: dict[str, Any], scene: geometry.MeshValidityScene) -> None:
    # MCLS: faces of fewer than three corners, using a point twice, or on an earlier face's points in either winding
    # left out, a face on them in another cycle kept, and a left-handed face reversed keeping its first corner.
    # Each kept face's points come from the layer, so every drawn mesh is checked, not only those stating face points.
    for path, outcome, topology in _drawn_meshes(planned, scene):
        mesh = UsdGeom.Mesh(scene.stage.GetPrimAtPath(path))
        faces = authored_faces(mesh)
        left_handed = mesh.GetOrientationAttr().Get() == UsdGeom.Tokens.leftHanded
        assert outcome.kept_faces is not None, path
        expected = [blender_face_points(faces[face], left_handed) for face in outcome.kept_faces]
        assert [tuple(face) for face in topology["face_points"]] == expected, path
        if outcome.face_points is not None:
            assert expected == list(outcome.face_points), path


def test_every_point_kept_as_authored(planned: dict[str, Any], scene: geometry.MeshValidityScene) -> None:
    # Points are Blender's vertices, every one, as 32-bit floats, in a read-only (N, 3) 'f' buffer, which views flat
    # as the 1-D 'f' buffer foreach_set takes.
    for path, _outcome, topology in _drawn_meshes(planned, scene):
        authored = UsdGeom.Mesh(scene.stage.GetPrimAtPath(path)).GetPointsAttr().Get()
        assert topology["points"] == [float(c) for point in authored for c in point], path
        assert topology["points_format"] == ["f", 2, True], path
        assert topology["flat_points_format"] == ["f", 1, True], path


def test_hole_faces_and_sidedness(planned: dict[str, Any], scene: geometry.MeshValidityScene) -> None:
    # Hole faces kept as ordinary faces marked by proscenium_hole, none marked when the holes are dropped; doubleSided
    # held as authored.
    for path, outcome, topology in _drawn_meshes(planned, scene):
        hole_faces = topology["hole_faces"]
        assert (tuple(hole_faces) if hole_faces is not None else None) == outcome.hole_faces, path
        assert topology["double_sided"] == outcome.double_sided, path


def test_left_out_faces_take_their_subsets_indices(planned: dict[str, Any], scene: geometry.MeshValidityScene) -> None:
    # Face Subsets: a subset's faces are the Blender faces kept from its source faces.
    for path, outcome, topology in _drawn_meshes(planned, scene):
        slots = topology["face_material_slots"]
        for name, blender_faces in outcome.subset_faces.items():
            slot = topology["material_slot_subsets"].index(name) + 1
            assert tuple(face for face, held in enumerate(slots) if held == slot) == blender_faces, (path, name)
