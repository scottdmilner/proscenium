"""The mesh translator's subdivision surfaces through the plan, on F-SUBDIVISION (M8 plan, B4).

Each mesh's Subdivision Surface modifier settings, its faces' shading, its creases on Blender's edges and its corners
on its points, as USD sharpness clamped at 10 until Phase C settles Blender's crease values, and the reasons its one
approximated-subdivision names (GEOM-09, MCLS-40, MCLS-57, MCLS-58). Expected values come from the fixture, whose
bpy_free test checks them against what its layer authors.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from fixtures import geometry

from .plan_checks import plan_at

if TYPE_CHECKING:
    from collections.abc import Iterator

    from proscenium_sync import planner

Reason = geometry.SubdivisionReason
# The clause the planner's message gives each reason.
REASON_CLAUSES = {
    Reason.LOOP: "its loop scheme is drawn as Catmull-Clark",
    Reason.BOUNDARY_NONE: "its interpolateBoundary none smooths every boundary",
    Reason.FACE_VARYING: "its face-varying primvars other than UV maps",
    Reason.SMOOTH_TRIANGLES: "its triangleSubdivisionRule smooth",
    Reason.VARYING: "its varying primvars",
}


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> Iterator[geometry.SubdivisionScene]:
    with geometry.subdivision(tmp_path_factory.mktemp("subdivision")) as scene:
        yield scene


@pytest.fixture(scope="module")
def plan(scene: geometry.SubdivisionScene) -> planner.Plan:
    return plan_at(scene.stage, 0.0)


def _contents(plan: planner.Plan) -> dict[str, planner.MeshContent]:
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


def test_modifier_and_shading(scene: geometry.SubdivisionScene, plan: planner.Plan) -> None:
    contents = _contents(plan)
    for path, mesh in scene.meshes.items():
        content = contents[path]
        modifier = (
            geometry.SubdivisionModifier(content.subdivision_type, content.boundary_smooth, content.uv_smooth)
            if content.subdivision_type
            else None
        )
        assert modifier == mesh.modifier, path
        assert content.smooth_faces == mesh.smooth_faces, path


def test_creases_on_blenders_edges_and_corners_on_points(scene: geometry.SubdivisionScene, plan: planner.Plan) -> None:
    contents = _contents(plan)
    for path, mesh in scene.meshes.items():
        content = contents[path]
        edges = memoryview(content.edge_points).tolist()
        pairs = [frozenset(edges[i : i + 2]) for i in range(0, len(edges), 2)]
        creased = {
            pair: value for pair, value in zip(pairs, memoryview(content.edge_creases).tolist(), strict=True) if value
        }
        assert creased == {frozenset(pair): value for pair, value in mesh.crease_sharpness.items()}, path
        corners = {point: value for point, value in enumerate(memoryview(content.point_creases).tolist()) if value}
        assert corners == mesh.corner_sharpness, path
        # Only a crease or corner above 0 gives the arrays: a mesh with none lets Blender calculate its edges.
        if not mesh.crease_sharpness:
            assert not edges, path
            assert not len(memoryview(content.corner_edges)), path
        if not mesh.corner_sharpness:
            assert not len(memoryview(content.point_creases)), path


def test_corner_edges_join_each_corner_to_the_next(scene: geometry.SubdivisionScene, plan: planner.Plan) -> None:
    # A mesh given edges gives every corner's: the edge from its point to the next corner's, in its face.
    contents = _contents(plan)
    given = [path for path in scene.meshes if len(memoryview(contents[path].edge_points))]
    assert given  # the creased meshes
    for path in given:
        content = contents[path]
        edges = memoryview(content.edge_points).tolist()
        offsets, points = memoryview(content.face_offsets).tolist(), memoryview(content.corner_points).tolist()
        corner_edges = memoryview(content.corner_edges).tolist()
        assert len(corner_edges) == len(points), path
        assert len(set(map(frozenset, zip(edges[::2], edges[1::2], strict=True)))) == len(edges) // 2, path
        for start, end in zip(offsets, [*offsets[1:], len(points)], strict=True):
            for corner in range(start, end):
                following = points[corner + 1] if corner + 1 < end else points[start]
                edge = corner_edges[corner]
                assert {edges[2 * edge], edges[2 * edge + 1]} == {points[corner], following}, (path, corner)


def test_one_approximation_names_each_reason(scene: geometry.SubdivisionScene, plan: planner.Plan) -> None:
    for path, mesh in scene.meshes.items():
        messages = [
            d.message for d in plan.diagnostics if d.source_path == path and d.code == "approximated-subdivision"
        ]
        assert len(messages) == (1 if mesh.reasons else 0), path
        named = {reason for reason, clause in REASON_CLAUSES.items() if messages and clause in messages[0]}
        assert named == mesh.reasons, path


def test_buffers_are_blenders_types(scene: geometry.SubdivisionScene, plan: planner.Plan) -> None:
    content = _contents(plan)[f"{geometry.WORLD}/CreasesPerCrease"]
    for buffer, element in (
        (content.edge_points, "i"),
        (content.corner_edges, "i"),
        (content.edge_creases, "f"),
        (content.point_creases, "f"),
    ):
        view = memoryview(buffer)
        assert (view.format, view.ndim, view.readonly) == (element, 1, True)
