"""Composition errors on the node that authored the arc: here a missing sublayer (docs/plans/cook-module.md step 12).

Expected values come from the note's Diagnostics and Provenance sections (docs/phase3/node-tree.md), and from USD's own
composition errors on a stage opened on the Template's file. The cook reads them from the stages it composes anyway:
each Stage Output's, the active Viewer's, and a zone's stage a node read.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pxr import Pcp, Sdf, Usd

import proscenium_cook
from fixtures.scenes import Scene, copy_scene
from proscenium_cook import DiagnosticCode, Severity

if TYPE_CHECKING:
    from pathlib import Path


def _tree(tmp_path: Path) -> proscenium_cook.TreeCook:
    stage = Usd.Stage.Open(str(copy_scene(Scene.COOK_TREES, tmp_path) / "composition_errors.usda"))
    return proscenium_cook.TreeCook(stage, base_directory=tmp_path)


def _missing(tmp_path: Path) -> str:
    # The sublayer USD itself reports missing, on the Template's own stage, as the Template's copy anchors it.
    template = Sdf.Layer.FindOrOpen(str(tmp_path / "departments" / "broken.usda"))
    # pxr's stubs lack GetCompositionErrors, which USD 0.26 binds.
    (error,) = Usd.Stage.Open(template).GetCompositionErrors()  # ty: ignore[missing-attribute]
    assert error.errorType == Pcp.ErrorType_InvalidSublayerPath
    return Sdf.ComputeAssetPathRelativeToLayer(template, template.subLayerPaths[0])


def _sublayer_warnings(result: proscenium_cook.CookResult, node_id: str) -> list[proscenium_cook.NodeDiagnostic]:
    report = result.node_reports.get(node_id)
    diagnostics = () if report is None else report.diagnostics
    return [d for d in diagnostics if d.code == DiagnosticCode.MISSING_SUBLAYER]


def test_missing_sublayer_is_reported_on_the_node_that_authored_it_once(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook()
    # Two Stage Outputs compose Shown's layer, and one warning names the sublayer.
    (warning,) = _sublayer_warnings(result, "Shown")
    assert warning.severity == Severity.WARNING
    assert f"@{_missing(tmp_path)}@" in warning.message
    assert "Template" in warning.message
    # The zone still gives its layer out, and the stage composes the rest.
    stage = result.stage_outputs["ShownOut"]
    assert stage.GetPrimAtPath("/World/Ball").IsDefined()  # from the sublayer that loads


def test_missing_sublayer_is_read_from_the_zones_stage_a_node_read(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook()
    assert "ReadOut" not in result.stage_outputs  # no Stage Output composes Read
    (warning,) = _sublayer_warnings(result, "Read")
    assert f"@{_missing(tmp_path)}@" in warning.message


def test_missing_sublayer_on_a_stage_no_one_composes_is_not_reported(tmp_path: Path) -> None:
    # No node reads Unread's stage and no Stage Output composes it, so nothing composes its layer until its Viewer does.
    cook = _tree(tmp_path)
    assert _sublayer_warnings(cook.cook(), "Unread") == []
    (warning,) = _sublayer_warnings(cook.cook("ViewUnread"), "Unread")
    assert f"@{_missing(tmp_path)}@" in warning.message
