"""A zone's context from its Context Hint, and a Viewer over it (docs/plans/cook-module.md step 12).

Expected values come from the note's sections on the zone's stage and the Viewer (docs/phase3/node-tree.md "The zone's
stage", "Viewer"), and from USD's own APIs on the returned stages and the files the tree reads.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from pxr import Ar, Sdf, Usd

import proscenium_cook
from fixtures.scenes import Scene, copy_scene
from proscenium_cook import DiagnosticCode, Severity

if TYPE_CHECKING:
    from pathlib import Path

WARNING = Severity.WARNING


def _tree(tmp_path: Path) -> proscenium_cook.TreeCook:
    stage = Usd.Stage.Open(str(copy_scene(Scene.COOK_TREES, tmp_path) / "contexts.usda"))
    return proscenium_cook.TreeCook(stage, base_directory=tmp_path)


def _sublayers(layer: Sdf.Layer) -> list[str]:
    # pxr's stubs don't make a sublayer proxy iterable, which USD's binding is.
    return list(layer.subLayerPaths)  # ty: ignore[invalid-argument-type]


def _codes(result: proscenium_cook.CookResult, node_id: str) -> list[tuple[Severity, DiagnosticCode]]:
    report = result.node_reports.get(node_id)
    return [] if report is None else [(d.severity, d.code) for d in report.diagnostics]


def _set_file(tmp_path: Path) -> Sdf.Layer:
    layer = Sdf.Layer.FindOrOpen(Ar.GetResolver().CreateIdentifier(str(tmp_path / "departments" / "set.usda")))
    assert layer is not None
    return layer


# The zone's stage


def test_zones_nodes_check_against_its_context(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook()
    layer = result.stage_outputs["DeptOut"].GetRootLayer()
    # SetRadius kept the context's radius, its schema's double, and MakeComponents matched World's children there.
    radius = layer.GetAttributeAtPath("/World/Ball.radius")
    assert radius.typeName == Sdf.ValueTypeNames.Double
    assert radius.default == 3
    for path in ("/World/Ball", "/World/Lamp"):
        assert layer.GetPrimAtPath(path).kind == "component", path
    for node_id in ("Dept", "SetRadius", "MakeComponents", "DeptEnd"):
        assert _codes(result, node_id) == [], node_id


def test_context_is_never_authored_into_the_zones_layer(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook()
    stage = result.stage_outputs["DeptOut"]
    layer = stage.GetRootLayer()
    assert _sublayers(layer) == []
    assert stage.GetLayerStack(includeSessionLayers=False) == [layer]
    # The prims the context defines have only overs in the zone's layer, each the node's that needed it.
    for path in ("/World", "/World/Ball", "/World/Lamp"):
        assert layer.GetPrimAtPath(path).specifier == Sdf.SpecifierOver, path
        assert layer.GetPrimAtPath(path).typeName == "", path
    specs = result.node_reports["Dept"].report_data["editedSpecs"]
    assert specs == {"/World": "SetRadius", "/World/Ball": "SetRadius", "/World/Lamp": "MakeComponents"}


def test_zone_without_a_context_checks_against_its_layer_alone(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook()
    assert _codes(result, "SetAloneRadius") == [(WARNING, DiagnosticCode.NO_MATCHED_PRIMS)]


def test_context_that_brings_nothing_stops_the_zone(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook()
    (warning,) = result.node_reports["Missing"].diagnostics
    assert (warning.severity, warning.code) == (WARNING, DiagnosticCode.NO_UPSTREAM_VALUE)
    assert '"Absent"' in warning.message
    assert warning.source_path == "/Tree/Missing.inputs:contextHint"
    (stopped,) = result.node_reports["MissingEnd"].diagnostics
    assert (stopped.severity, stopped.code) == (WARNING, DiagnosticCode.NO_UPSTREAM_VALUE)
    assert '"Missing"' in stopped.message


def test_context_from_another_zone(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook()
    layer = result.stage_outputs["DressingOut"].GetRootLayer()
    chair = layer.GetPrimAtPath("/World/Chair")
    assert chair.specifier == Sdf.SpecifierOver
    assert chair.kind == "component"
    assert _codes(result, "DressChair") == []


# The Viewer's Context


def _viewed(result: proscenium_cook.CookResult) -> Usd.Stage:
    assert result.viewer_stage is not None
    return result.viewer_stage


def test_viewer_composes_a_zones_layer_over_its_context(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook("View")
    stage = _viewed(result)
    root, zone, context = stage.GetLayerStack(includeSessionLayers=False)
    assert root.anonymous
    assert zone == result.stage_outputs["DeptOut"].GetRootLayer()
    assert context == _set_file(tmp_path)
    ball = stage.GetPrimAtPath("/World/Ball")
    assert ball.GetTypeName() == "Sphere"  # the context's
    assert ball.GetAttribute("radius").Get() == 3  # the zone's, stronger
    assert "View" not in result.node_reports


def test_viewer_with_context_off_composes_the_layer_alone(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook("ViewAlone")
    stage = _viewed(result)
    assert stage.GetLayerStack(includeSessionLayers=False) == [result.stage_outputs["DeptOut"].GetRootLayer()]
    assert not stage.GetPrimAtPath("/World/Ball").IsDefined()


def test_viewer_partway_down_a_chain_composes_its_copy_over_the_context(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook("ViewPartway")
    stage = _viewed(result)
    _, copy, context = stage.GetLayerStack(includeSessionLayers=False)
    assert copy.anonymous
    assert copy != result.stage_outputs["DeptOut"].GetRootLayer()
    assert context == _set_file(tmp_path)
    ball = stage.GetPrimAtPath("/World/Ball")
    assert ball.GetAttribute("radius").Get() == 3
    assert Usd.ModelAPI(ball).GetKind() == ""  # MakeComponents runs after the Viewer's point


def test_viewer_on_a_layer_from_file_has_no_context(tmp_path: Path) -> None:
    stage = _viewed(_tree(tmp_path).cook("ViewFile"))
    assert stage.GetLayerStack(includeSessionLayers=False) == [_set_file(tmp_path)]


def test_viewer_over_a_context_keeps_its_stage_across_cooks(tmp_path: Path) -> None:
    cook = _tree(tmp_path)
    first = _viewed(cook.cook("View"))
    assert _viewed(cook.cook("View")) == first


@pytest.mark.parametrize("time", [48, 96])
def test_stage_over_a_context_reads_time_samples_at_the_zones_rate(tmp_path: Path, time: int) -> None:
    # The zone's layer is at 48 time codes per second, and the context at USD's default 24. Read through a root at 24,
    # Pcp would scale the zone's samples; the root takes the zone's rate, so they read as on the zone's layer alone.
    result = _tree(tmp_path).cook("ViewAnimated")
    zone = result.stage_outputs["AnimatedOut"]
    assert zone.GetRootLayer().timeCodesPerSecond == 48
    assert _set_file(tmp_path).timeCodesPerSecond == 24
    stage = _viewed(result)
    assert stage.GetRootLayer().timeCodesPerSecond == 48
    path = "/World/Ball.userProperties:spin"
    expected = zone.GetAttributeAtPath(path).Get(time)
    assert expected == {48: 1, 96: 2}[time]
    assert stage.GetAttributeAtPath(path).Get(time) == expected
