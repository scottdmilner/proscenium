"""Value, the first dynamically typed node (docs/plans/cook-module.md step 9).

Expected values come from the note's sections on Value and on value types (docs/phase3/node-tree.md "Value and
Convert", "Values and USD types"): a Value's socket is the stored type its Type names, an unauthored Value is that
type's default, and a link takes a value only of its input's type, or one that widens to it. Until Set Attribute, a
Value is observed through Create Prim's Name, a string.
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

ERROR, WARNING = Severity.ERROR, Severity.WARNING


def _cook(tmp_path: Path) -> proscenium_cook.CookResult:
    stage = Usd.Stage.Open(str(copy_scene(Scene.COOK_TREES, tmp_path) / "values.usda"))
    return proscenium_cook.TreeCook(stage, base_directory=tmp_path).cook()


def _codes(result: proscenium_cook.CookResult, node_id: str) -> list[tuple[Severity, DiagnosticCode]]:
    report = result.node_reports.get(node_id)
    return [] if report is None else [(d.severity, d.code) for d in report.diagnostics]


def _only(result: proscenium_cook.CookResult, node_id: str) -> proscenium_cook.NodeDiagnostic:
    (diagnostic,) = result.node_reports[node_id].diagnostics
    return diagnostic


# A Value's constant, through a link


def test_string_value_names_the_prim_it_is_linked_into(tmp_path: Path) -> None:
    result = _cook(tmp_path)
    layer = result.stage_outputs["Out"].GetRootLayer()
    assert layer.GetPrimAtPath(Sdf.Path("/Chair")) is not None
    for node_id in ("ChairName", "Zone", "Chair", "ZoneEnd", "Typed"):
        assert _codes(result, node_id) == [], node_id


def test_unauthored_value_is_its_types_default_not_its_definitions(tmp_path: Path) -> None:
    # The definition's default is the float 0; a string Value unauthored is "", so the Name it feeds is empty.
    diagnostic = _only(_cook(tmp_path), "FromUnnamed")
    assert (diagnostic.severity, diagnostic.code) == (ERROR, DiagnosticCode.INVALID_PRIM_NAME)
    assert diagnostic.source_path == "/Tree/FromUnnamed.inputs:name"


# The shared checks on a Value


def test_value_of_another_type_than_its_types_is_refused(tmp_path: Path) -> None:
    result = _cook(tmp_path)
    diagnostic = _only(result, "MistypedValue")
    assert (diagnostic.severity, diagnostic.code) == (ERROR, DiagnosticCode.WRONG_ATTRIBUTE_TYPE)
    assert diagnostic.message == "props:value is a float, not a string"
    # It doesn't run, so the node it feeds gets nothing.
    assert _codes(result, "FromMistyped") == [(WARNING, DiagnosticCode.NO_UPSTREAM_VALUE)]


def test_type_outside_its_menu_is_refused(tmp_path: Path) -> None:
    # A role isn't in the menu: Value's sockets are the role-less stored types.
    diagnostic = _only(_cook(tmp_path), "UnknownType")
    assert (diagnostic.severity, diagnostic.code) == (ERROR, DiagnosticCode.INVALID_TOKEN)
    assert diagnostic.source_path == "/Tree/UnknownType.props:type"


def test_link_from_a_value_of_another_type_is_incompatible(tmp_path: Path) -> None:
    # FloatName's Type is unauthored, so its socket is its definition's float, which a string Name doesn't take.
    diagnostic = _only(_cook(tmp_path), "FromFloat")
    assert (diagnostic.severity, diagnostic.code) == (ERROR, DiagnosticCode.INCOMPATIBLE_LINK)
    assert diagnostic.message == "inputs:name: a float output can't link to a string input"


# link_problem, as a front end checks a Value's link while it's drawn


@pytest.mark.parametrize(
    ("value_type", "problem"),
    [
        ("string", None),
        ("", "a float output can't link to a string input"),  # the definition's type
        ("token", "a token output can't link to a string input"),  # text converts to nothing
        ("asset", "an asset output can't link to a string input"),  # an asset is a string only as the tree holds it
        ("int", "an int output can't link to a string input"),
    ],
)
def test_link_problem_follows_a_values_type(value_type: str, problem: str | None) -> None:
    assert (
        proscenium_cook.link_problem(
            "Value", "outputs:value", "CreatePrim", "inputs:name", output_value_type=value_type
        )
        == problem
    )


@pytest.mark.parametrize("value_type", ["float[]", "quatf", "nonsense"])
def test_link_problem_raises_for_a_type_no_socket_carries(value_type: str) -> None:
    # Arrays have no socket, and quaternions and matrices wait for Set Transform (docs/plans/cook-module.md step 17).
    with pytest.raises(ValueError, match="no value socket"):
        proscenium_cook.link_problem(
            "Value", "outputs:value", "CreatePrim", "inputs:name", output_value_type=value_type
        )


@pytest.mark.parametrize(
    ("type_name", "authored"),
    [
        ("float", "float"),
        ("color3f", "float3"),  # a role is authored as its stored type
        ("texCoord2h", "half2"),
        ("asset", "string"),  # the tree keeps the path as typed
        ("float[]", None),
        ("quatf", None),
        ("nonsense", None),
    ],
)
def test_tree_value_type_is_the_type_a_tree_authors(type_name: str, authored: str | None) -> None:
    assert proscenium_cook.tree_value_type(type_name) == authored
