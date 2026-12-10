"""Verification: a zone's edits that a stronger opinion hides in a Stage Output's stage (plan step 12).

The plan is docs/plans/cook-module.md. Expected values come from the note's verification rule (docs/phase3/node-tree.md
"The zone's stage"), and from USD's own APIs on the Stage Output's stage, which name the layer whose opinion wins.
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


def _tree(tmp_path: Path) -> proscenium_cook.TreeCook:
    stage = Usd.Stage.Open(str(copy_scene(Scene.COOK_TREES, tmp_path) / "verification.usda"))
    return proscenium_cook.TreeCook(stage, base_directory=tmp_path)


def _hidden(result: proscenium_cook.CookResult, node_id: str) -> list[proscenium_cook.NodeDiagnostic]:
    report = result.node_reports.get(node_id)
    diagnostics = () if report is None else report.diagnostics
    return [d for d in diagnostics if d.code == DiagnosticCode.HIDDEN_EDIT]


def _strong(tmp_path: Path) -> str:
    return Ar.GetResolver().CreateIdentifier(str(tmp_path / "departments" / "strong.usda"))


@pytest.mark.parametrize(
    ("node_id", "what"),
    [
        ("SetRadius", "the default opinion of /World/Ball.radius"),
        ("SetIntensity", "the default opinion of /World/Lamp.userProperties:intensity"),
        ("Assemble", "the kind of /World/Ball"),
        ("ApplyBinding", "MaterialBindingAPI in the apiSchemas of /World/Ball"),
    ],
)
def test_edit_a_stronger_opinion_hides_warns_naming_the_stage_output(tmp_path: Path, node_id: str, what: str) -> None:
    result = _tree(tmp_path).cook()
    (warning,) = _hidden(result, node_id)
    assert warning.severity == Severity.WARNING
    assert what in warning.message
    assert '"ShotOut"' in warning.message
    assert f"@{_strong(tmp_path)}@" in warning.message


def test_hidden_edits_agree_with_the_stage_output(tmp_path: Path) -> None:
    # USD's own resolution on ShotOut's stage: strong.usda's opinions win where the cook warns.
    result = _tree(tmp_path).cook()
    stage = result.stage_outputs["ShotOut"]
    ball = stage.GetPrimAtPath("/World/Ball")
    assert ball.GetAttribute("radius").Get() == 5
    assert ball.GetAttribute("radius").GetPropertyStack()[0].layer.identifier == _strong(tmp_path)
    assert Usd.ModelAPI(ball).GetKind() == "subcomponent"
    assert "MaterialBindingAPI" not in ball.GetAppliedSchemas()
    lamp = stage.GetPrimAtPath("/World/Lamp")
    assert lamp.GetAttribute("userProperties:intensity").Get(1) == 2  # its time samples, over the zone's default
    # What shows has no warning.
    assert ball.GetAttribute("userProperties:note").Get() == "dept"
    assert Usd.ModelAPI(lamp).GetKind() == "component"
    assert _hidden(result, "SetNote") == []
    assert _hidden(result, "LampKind") == []


def test_one_warning_per_node_names_its_first_hidden_edit_and_counts_the_rest(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook()
    (warning,) = _hidden(result, "SetShades")
    assert warning.message.startswith("2 of the node's edits are hidden")
    assert "/World/Ball.userProperties:shade" in warning.message  # first in the edit table's order


def test_stage_where_the_zone_is_strongest_hides_nothing(tmp_path: Path) -> None:
    result = _tree(tmp_path).cook()
    for node_id in ("SetRadius", "SetShades", "Assemble"):
        assert all('"DeptOut"' not in d.message for d in _hidden(result, node_id)), node_id


def test_zone_no_stage_output_composes_is_not_verified(tmp_path: Path) -> None:
    # LooseShot sublayers strong.usda over Loose's layer, as Shot does over Dept's, but no Stage Output composes it.
    result = _tree(tmp_path).cook()
    assert _hidden(result, "SetLooseRadius") == []


def test_verification_runs_every_cook_and_sees_the_session_layer(tmp_path: Path) -> None:
    # A binding's tools author in the session layer of the stage the Stage Output returns, which is kept across cooks.
    cook = _tree(tmp_path)
    stage = cook.cook().stage_outputs["ShotOut"]
    lamp = Sdf.CreatePrimInLayer(stage.GetSessionLayer(), "/World/Lamp")
    lamp.kind = "group"
    result = cook.cook()
    assert result.stage_outputs["ShotOut"] == stage
    (warning,) = _hidden(result, "LampKind")
    assert "the kind of /World/Lamp" in warning.message
    assert "the stage's session layer" in warning.message
