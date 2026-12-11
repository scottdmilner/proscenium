"""Sublayer, and a zone that sublayers another (docs/plans/cook-module.md step 12).

Expected values come from the note's Sublayer and Provenance sections (docs/phase3/node-tree.md "Sublayer",
"Provenance", "Cooking the layers"), and from USD's own APIs on the returned stages and the files the tree reads.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pxr import Ar, Sdf, Usd

import proscenium_cook
from fixtures.scenes import Scene, copy_scene
from proscenium_cook import DiagnosticCode, Severity

if TYPE_CHECKING:
    from pathlib import Path

WARNING = Severity.WARNING


def _cook(tmp_path: Path) -> proscenium_cook.CookResult:
    stage = Usd.Stage.Open(str(copy_scene(Scene.COOK_TREES, tmp_path) / "sublayers.usda"))
    return proscenium_cook.TreeCook(stage, base_directory=tmp_path).cook()


def _file(tmp_path: Path, relative: str) -> str:
    # As a Layer from File's layer identifies its file, with / on Windows too.
    return Ar.GetResolver().CreateIdentifier(str(tmp_path / relative))


def _sublayers(layer: Sdf.Layer) -> list[str]:
    # pxr's stubs don't make a sublayer proxy iterable, which USD's binding is.
    return list(layer.subLayerPaths)  # ty: ignore[invalid-argument-type]


def _codes(result: proscenium_cook.CookResult, node_id: str) -> list[tuple[Severity, DiagnosticCode]]:
    report = result.node_reports.get(node_id)
    return [] if report is None else [(d.severity, d.code) for d in report.diagnostics]


def test_sublayer_appends_its_layers_in_link_order_after_those_the_layer_has(tmp_path: Path) -> None:
    result = _cook(tmp_path)
    set_zone = result.stage_outputs["SetOut"].GetRootLayer()
    set_file = _file(tmp_path, "departments/set.usda")
    lighting = result.stage_outputs["LightingOut"].GetRootLayer()
    # A zone's layer by its anonymous identifier, and a file's by its identifier.
    assert _sublayers(lighting) == [set_zone.identifier, set_file]
    # The Template's sublayer stays first, anchored to the Template's file.
    template = Sdf.Layer.FindOrOpen(str(tmp_path / "templates" / "template.usda"))
    (authored,) = template.subLayerPaths
    templated = result.stage_outputs["TemplatedOut"].GetRootLayer()
    assert _sublayers(templated) == [Sdf.ComputeAssetPathRelativeToLayer(template, authored), set_file]


def test_zones_task_runs_after_the_zone_it_sublayers_whatever_their_ids(tmp_path: Path) -> None:
    # Lighting's nodes sort before Set's, so its task runs first by ID, unless its Sublayer link orders it after.
    assert "Lighting" < "Set"
    result = _cook(tmp_path)
    stage = result.stage_outputs["LightingOut"]
    assert stage.GetLayerStack(includeSessionLayers=False)[1] == result.stage_outputs["SetOut"].GetRootLayer()
    # AddLamp took its Parent from Set's Chair, before either task ran, and authored overs for the prims Set defines.
    lamp = stage.GetPrimAtPath("/World/Chair/Lamp")
    assert lamp.IsDefined()
    assert lamp.GetTypeName() == "Xform"
    assert stage.GetPrimAtPath("/World/Chair").GetTypeName() == "Xform"
    layer = stage.GetRootLayer()
    assert layer.GetPrimAtPath("/World/Chair").specifier == Sdf.SpecifierOver
    for node_id in ("Lighting", "AddLamp", "AddSet", "LightingEnd", "Set", "SetWorld", "SetChair", "SetEnd"):
        assert _codes(result, node_id) == [], node_id


def test_each_sublayer_is_an_item_in_the_edit_table(tmp_path: Path) -> None:
    result = _cook(tmp_path)
    set_zone = result.stage_outputs["SetOut"].GetRootLayer().identifier
    set_file = _file(tmp_path, "departments/set.usda")
    lighting = result.node_reports["Lighting"].report_data["editedFields"]["/"]
    assert lighting["subLayers"] == {set_zone: "AddSet", set_file: "AddSet"}
    # The Template's are the begin's, item by item.
    templated = result.node_reports["Templated"].report_data["editedFields"]["/"]
    sub = result.stage_outputs["TemplatedOut"].GetRootLayer().subLayerPaths[0]
    assert templated["subLayers"] == {sub: "Templated", set_file: "AddSub"}


def test_write_table_names_a_sublayered_zone_and_file(tmp_path: Path) -> None:
    result = _cook(tmp_path)
    set_zone = result.stage_outputs["SetOut"].GetRootLayer().identifier
    written = result.node_reports["Lighting"].report_data["writtenPaths"]
    assert written == {
        set_zone: {"origin": "zone", "node": "Set"},
        _file(tmp_path, "departments/set.usda"): {"origin": "file"},
    }


def test_layer_listed_again_warns_naming_who_listed_it(tmp_path: Path) -> None:
    result = _cook(tmp_path)
    (again,) = result.node_reports["AddSetAgain"].diagnostics
    assert (again.severity, again.code) == (WARNING, DiagnosticCode.DUPLICATE_SUBLAYER)
    assert '"AddSet"' in again.message
    assert again.source_path == "/Tree/AddSetAgain.inputs:layers"
    # The Template's, and the node's own earlier link: two Layer from Files reading one file give one layer.
    template_listed, own = result.node_reports["AddSub"].diagnostics
    assert (template_listed.code, own.code) == (DiagnosticCode.DUPLICATE_SUBLAYER, DiagnosticCode.DUPLICATE_SUBLAYER)
    assert "Template" in template_listed.message
    assert '"Templated"' in template_listed.message
    assert "this node's" in own.message
    # Each keeps its first place, once.
    lighting = result.stage_outputs["LightingOut"].GetRootLayer()
    assert len(set(_sublayers(lighting))) == len(_sublayers(lighting)) == 2


def test_muted_sublayer_passes_its_editable_layer_through(tmp_path: Path) -> None:
    result = _cook(tmp_path)
    lighting = result.stage_outputs["LightingOut"].GetRootLayer()
    assert _file(tmp_path, "templates/sub.usda") not in _sublayers(lighting)
    assert lighting.GetPrimAtPath("/World/Chair/Lamp") is not None
    assert _codes(result, "Muted") == []
