"""Match Prims, and matching a Prims on the zone's stage (docs/plans/cook-module.md step 10).

Expected values come from the note's sections on Match Prims and recorded reads (docs/phase3/node-tree.md "Match
Prims", "Cooking the layers"), from how templates/match_prims.usda is built, and from USD's own matching of each
wildcard expression on the Template's stage, through `Usd.CollectionAPI.ComputeIncludedPaths`, with the predicate a
wildcard matches under: active, loaded, and non-abstract prims, whether or not a def defines them.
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


def _cook(tmp_path: Path, tree: str) -> proscenium_cook.CookResult:
    stage = Usd.Stage.Open(str(copy_scene(Scene.COOK_TREES, tmp_path) / tree))
    return proscenium_cook.TreeCook(stage, base_directory=tmp_path).cook()


def _only(result: proscenium_cook.CookResult, node_id: str) -> proscenium_cook.NodeDiagnostic:
    (diagnostic,) = result.node_reports[node_id].diagnostics
    return diagnostic


def _marked(layer: Sdf.Layer, name: str) -> list[str]:
    # The prims a Set Attribute's bool marks, each with a spec of it in the layer.
    marked: list[str] = []

    def visit(path: Sdf.Path | str) -> None:
        path = Sdf.Path(path)
        if path.IsPropertyPath() and path.name == f"userProperties:{name}":
            marked.append(str(path.GetPrimPath()))

    layer.Traverse(Sdf.Path.absoluteRootPath, visit)
    return sorted(marked)


def _usd_matches(tmp_path: Path, expression: str) -> list[str]:
    # USD's own matching of expression on the Template's stage, with a wildcard's predicate.
    stage = Usd.Stage.Open(str(tmp_path / "templates" / "match_prims.usda"))
    collection = Usd.CollectionAPI.Apply(stage.GetPrimAtPath("/Other"), "probe")
    collection.CreateMembershipExpressionAttr(Sdf.PathExpression(expression))
    predicate = Usd.PrimIsActive & Usd.PrimIsLoaded & ~Usd.PrimIsAbstract
    paths = Usd.CollectionAPI.ComputeIncludedPaths(collection.ComputeMembershipQuery(), stage, predicate)
    return sorted(str(path) for path in paths if path.IsPrimPath())


@pytest.fixture
def result(tmp_path: Path) -> proscenium_cook.CookResult:
    return _cook(tmp_path, "match_prims.usda")


@pytest.mark.parametrize(
    ("name", "expression", "expected"),
    [
        # Neither the inactive LampOff, Proto's LampC under a class, nor Instance's LampC, an instance proxy.
        ("lamp", "//Lamp*", ["/World/Set/LampA", "/World/Set/Sub/LampB"]),
        ("sphere", "/World/Set//*{isa:Sphere}", ["/World/Set/Chair", "/World/Set/LampA", "/World/Set/Sub/LampB"]),
        # Not Set, nor the inactive LampOff, but the over Undefined, which no def defines.
        ("world", "/World/* - /World/Set", ["/World/Floor", "/World/Instance", "/World/Undefined"]),
        ("outside", "~/World//", ["/Other"]),
        ("named", "/World/Set/LampA + /World/Instance/LampC", ["/World/Set/LampA"]),
    ],
)
def test_expression_edits_the_prims_it_matches(
    tmp_path: Path, result: proscenium_cook.CookResult, name: str, expression: str, expected: list[str]
) -> None:
    layer = result.stage_outputs["Out"].GetRootLayer()
    assert _marked(layer, name) == expected == _usd_matches(tmp_path, expression)


def test_a_literal_path_matches_an_over_a_class_and_an_inactive_prim(result: proscenium_cook.CookResult) -> None:
    # The node names each, so it edits each, though no wildcard would match one.
    layer = result.stage_outputs["Out"].GetRootLayer()
    assert _marked(layer, "literal") == ["/Proto", "/World/LampOff", "/World/Undefined"]
    assert "SetLiterals" not in result.node_reports


def test_a_prim_under_create_prims_overs_is_matched(result: proscenium_cook.CookResult) -> None:
    # CreateLamp's Sphere has over ancestors, so USD's default predicate, which wants a def all the way up, would leave
    # it out; Set Attribute sets it.
    stage = result.stage_outputs["CreatedOut"]
    assert not stage.GetPrimAtPath("/World/A/B").IsDefined()
    spec = stage.GetRootLayer().GetAttributeAtPath(Sdf.Path("/World/A/B.radius"))
    assert spec is not None
    assert spec.default == 2.0
    report = result.node_reports["SetCreated"]
    assert report.diagnostics == ()
    assert dict(report.report_data["attributeTypes"]) == {"double": "/World/A/B.radius"}  # the Sphere schema's


def test_wildcards_leave_out_instance_proxies_without_a_warning(result: proscenium_cook.CookResult) -> None:
    for node_id in ("SetLamps", "SetSpheres", "SetWorld", "SetOutside"):
        assert node_id not in result.node_reports


def test_a_literal_path_inside_an_instance_warns(result: proscenium_cook.CookResult) -> None:
    diagnostic = _only(result, "SetNamed")
    assert (diagnostic.severity, diagnostic.code) == (WARNING, DiagnosticCode.INSIDE_INSTANCE)
    assert diagnostic.message.startswith("/World/Instance/LampC is inside the instance /World/Instance,")
    assert diagnostic.source_path == "/Tree/SetNamed.inputs:prims"


@pytest.mark.parametrize(
    ("node_id", "pattern"),
    [
        ("SetInside", "/World/Instance/Lamp*"),  # its prefix is the instance
        ("SetDeeper", "/World/Instance/LampC//*"),  # its prefix is inside the instance
    ],
)
def test_a_wildcard_reaching_only_into_an_instance_warns(
    result: proscenium_cook.CookResult, node_id: str, pattern: str
) -> None:
    # In place of no-matched-prims, the warning names the instance that explains why nothing matched.
    diagnostic = _only(result, node_id)
    assert (diagnostic.severity, diagnostic.code) == (WARNING, DiagnosticCode.INSIDE_INSTANCE)
    assert diagnostic.message == (
        f"{pattern} reaches only prims inside the instance /World/Instance, whose prototype the zone's stage composes "
        "in their place, so it edits none; edit the prototype's source, or make /World/Instance not instanceable"
    )
    assert diagnostic.source_path == f"/Tree/{node_id}.inputs:prims"


def test_an_expression_matching_nothing_warns_on_the_node_using_it(result: proscenium_cook.CookResult) -> None:
    diagnostic = _only(result, "SetNothing")
    assert (diagnostic.severity, diagnostic.code) == (WARNING, DiagnosticCode.NO_MATCHED_PRIMS)
    assert diagnostic.message == 'inputs:prims "/World//Nothing*" matches no prim on the zone\'s stage'
    assert diagnostic.source_path == "/Tree/SetNothing.inputs:prims"
    # The warning doesn't stop the chain, and Match Prims reports nothing of its own.
    assert "MatchNothing" not in result.node_reports
    assert "Out" in result.stage_outputs


def test_set_attribute_reports_each_type_its_matched_attributes_have_once(result: proscenium_cook.CookResult) -> None:
    # Each with the first attribute in the stage's order that has it. The front end fills in Type only from one type
    # (docs/phase3/node-tree.md "Set Attribute"), so not from these.
    report = result.node_reports["BlockPower"]
    assert dict(report.report_data["attributeTypes"]) == {
        "float": "/World/Set/LampA.userProperties:power",
        "double": "/World/Set/Sub/LampB.userProperties:power",
    }
    assert proscenium_cook.set_attribute_type(report) is None


def test_each_pattern_is_a_recorded_read(result: proscenium_cook.CookResult) -> None:
    reads = result.node_reports["Zone"].report_data["recordedReads"]
    # A literal prim path is a prim read; any other pattern a subtree read at its fixed prefix, and a complement one
    # at /, since what it matches lies anywhere outside its operand.
    assert list(reads["prims"]) == [
        "/Proto",
        "/World/Instance/LampC",
        "/World/LampOff",
        "/World/Set",
        "/World/Set/LampA",
        "/World/Undefined",
    ]
    assert list(reads["subtrees"]) == ["/", "/World", "/World/Instance", "/World/Instance/LampC", "/World/Set"]


# Errors


@pytest.mark.parametrize(
    ("node_id", "code", "message"),
    [
        ("Unparsed", DiagnosticCode.INVALID_PRIMS_EXPRESSION, None),
        (
            "Relative",
            DiagnosticCode.INVALID_PRIMS_EXPRESSION,
            'props:expression is "Lamp*", which isn\'t absolute: each of its patterns starts with / or //',
        ),
        (
            "Weaker",
            DiagnosticCode.INVALID_PRIMS_EXPRESSION,
            'props:expression is "%_", which refers to another expression; a Prims holds only path patterns',
        ),
        (
            "Collection",
            DiagnosticCode.INVALID_PRIMS_EXPRESSION,
            'props:expression is "%/World:lights", which refers to another expression; a Prims holds only path '
            "patterns",
        ),
        (
            "Bogus",
            DiagnosticCode.INVALID_PRIMS_EXPRESSION,
            "props:expression is \"/World//*{bogus}\", whose predicates don't link: No registered function 'bogus'",
        ),
        ("Empty", DiagnosticCode.MISSING_EXPRESSION, "Expression is empty"),
    ],
)
def test_match_prims_errors(tmp_path: Path, node_id: str, code: DiagnosticCode, message: str | None) -> None:
    diagnostic = _only(_cook(tmp_path, "match_prims_errors.usda"), node_id)
    assert (diagnostic.severity, diagnostic.code) == (ERROR, code)
    assert diagnostic.source_path == f"/Tree/{node_id}.props:expression"
    if message is not None:
        assert diagnostic.message == message


def test_good_expression_reports_nothing(tmp_path: Path) -> None:
    assert "Good" not in _cook(tmp_path, "match_prims_errors.usda").node_reports


def test_a_relative_prims_on_the_node_using_it_stops_its_chain(tmp_path: Path) -> None:
    result = _cook(tmp_path, "match_prims_errors.usda")
    diagnostic = _only(result, "RelativePrims")
    assert (diagnostic.severity, diagnostic.code) == (ERROR, DiagnosticCode.INVALID_PRIMS_EXPRESSION)
    assert diagnostic.source_path == "/Tree/RelativePrims.inputs:prims"
    assert [d.code for d in result.node_reports["ZoneEnd"].diagnostics] == [DiagnosticCode.NO_UPSTREAM_VALUE]
