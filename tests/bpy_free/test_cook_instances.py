"""Edits an instance ignores: a prim inside an instance isn't edited or created, and its node warns.

Expected values come from the note's sections on Set Attribute and Create Prim (docs/phase3/node-tree.md "Set
Attribute", "Create Prim", "Diagnostics") and from USD's instancing: the stage composes an instance's prototype in
place of anything a layer authors under it, so an edit there would be ignored.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from pxr import Sdf, Usd

import proscenium_cook
from fixtures.scenes import Scene, copy_scene
from proscenium_cook import DiagnosticCode, Severity

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def result(tmp_path: Path) -> proscenium_cook.CookResult:
    stage = Usd.Stage.Open(str(copy_scene(Scene.COOK_TREES, tmp_path) / "instances.usda"))
    return proscenium_cook.TreeCook(stage, base_directory=tmp_path).cook()


@pytest.mark.parametrize(
    ("node_id", "message", "source"),
    [
        (
            "SetChild",
            "/World/Instance/Child is inside the instance /World/Instance, whose prototype the zone's stage composes "
            "in its place, so it isn't edited; edit the prototype's source, or make /World/Instance not instanceable",
            "inputs:prims",
        ),
        (
            "CreateUnder",
            "/World/Instance/Added would be inside the instance /World/Instance, whose prototype the zone's stage "
            "composes in its place, so it isn't created; make /World/Instance not instanceable to add it",
            "inputs:parent",
        ),
        (
            "CreateDeeper",
            "/World/Instance/Child/Deeper would be inside the instance /World/Instance, whose prototype the zone's "
            "stage composes in its place, so it isn't created; make /World/Instance not instanceable to add it",
            "inputs:parent",
        ),
    ],
)
def test_an_edit_inside_an_instance_warns_naming_it(
    result: proscenium_cook.CookResult, node_id: str, message: str, source: str
) -> None:
    (diagnostic,) = result.node_reports[node_id].diagnostics
    assert (diagnostic.severity, diagnostic.code, diagnostic.message, diagnostic.source_path) == (
        Severity.WARNING,
        DiagnosticCode.INSIDE_INSTANCE,
        message,
        f"/Tree/{node_id}.{source}",
    )


def test_nothing_is_authored_inside_the_instance(result: proscenium_cook.CookResult) -> None:
    stage = result.stage_outputs["Out"]  # it holds its root layer
    layer = stage.GetRootLayer()
    for path in ("/World/Instance/Child", "/World/Instance/Added", "/World/Instance/Child/Deeper"):
        assert layer.GetPrimAtPath(Sdf.Path(path)) is None, path
    # The radius is still the schema's, as the stage composes the prototype's Child in the instance.
    assert stage.GetPrimAtPath("/World/Instance/Child").GetAttribute("radius").Get() == 1.0


def test_the_instance_itself_is_edited_and_the_chain_goes_on(result: proscenium_cook.CookResult) -> None:
    assert "SetInstance" not in result.node_reports
    assert "ZoneEnd" not in result.node_reports  # warnings don't stop the chain
    stage = result.stage_outputs["Out"]
    assert stage.GetPrimAtPath("/World/Instance").GetAttribute("userProperties:size").Get() == 2.0
