"""Set Attribute, the zone's stage, and its recorded reads (docs/plans/cook-module.md step 9).

Expected values come from the note's sections on Set Attribute, the zone's stage, and provenance
(docs/phase3/node-tree.md "Set Attribute", "The zone's stage", "Cooking the layers", "Provenance"), from USD's schemas
for the built-in attributes' types and variability, and from USD's composition of the returned layer over a weaker one.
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

ERROR, WARNING = Severity.ERROR, Severity.WARNING


def _cook(tmp_path: Path, tree: str) -> proscenium_cook.CookResult:
    stage = Usd.Stage.Open(str(copy_scene(Scene.COOK_TREES, tmp_path) / tree))
    return proscenium_cook.TreeCook(stage, base_directory=tmp_path).cook()


def _codes(result: proscenium_cook.CookResult, node_id: str) -> list[tuple[Severity, DiagnosticCode]]:
    report = result.node_reports.get(node_id)
    return [] if report is None else [(d.severity, d.code) for d in report.diagnostics]


def _only(result: proscenium_cook.CookResult, node_id: str) -> proscenium_cook.NodeDiagnostic:
    (diagnostic,) = result.node_reports[node_id].diagnostics
    return diagnostic


def _attribute(layer: Sdf.Layer, path: str) -> Sdf.AttributeSpec:
    spec = layer.GetAttributeAtPath(Sdf.Path(path))
    assert spec is not None, path
    return spec


# Value mode


def test_schema_attributes_keep_their_type_variability_and_custom_flag(tmp_path: Path) -> None:
    # The note's checks: Sphere.radius is a double, and a Mesh's subdivisionScheme a uniform token, neither custom.
    stage = _cook(tmp_path, "set_attributes.usda").stage_outputs["Out"]  # it holds its root layer
    layer = stage.GetRootLayer()
    radius = _attribute(layer, "/World/Ball.radius")
    assert (radius.typeName, radius.variability, radius.custom, radius.default) == (
        Sdf.ValueTypeNames.Double,
        Sdf.VariabilityVarying,
        False,
        2.0,
    )
    scheme = _attribute(layer, "/World/Grid.subdivisionScheme")
    assert (scheme.typeName, scheme.variability, scheme.custom, scheme.default) == (
        Sdf.ValueTypeNames.Token,
        Sdf.VariabilityUniform,
        False,
        "none",
    )


def test_template_spec_of_a_schemas_attribute_keeps_its_variability(tmp_path: Path) -> None:
    # The Template authors Plane's subdivisionScheme varying; its spec keeps that, and USD composes the schema's
    # uniform.
    stage = _cook(tmp_path, "set_attributes.usda").stage_outputs["Out"]  # it holds its root layer
    scheme = _attribute(stage.GetRootLayer(), "/World/Plane.subdivisionScheme")
    assert (scheme.variability, scheme.default) == (Sdf.VariabilityVarying, "none")
    assert stage.GetAttributeAtPath("/World/Plane.subdivisionScheme").GetVariability() == Sdf.VariabilityUniform


def test_template_spec_of_another_type_takes_the_schemas_so_the_value_keeps_its_precision(tmp_path: Path) -> None:
    # The Template authors Marble's radius as a float, which USD composes as the Sphere's double; the spec becomes a
    # double, so the value isn't narrowed to a float's precision.
    stage = _cook(tmp_path, "set_attributes.usda").stage_outputs["Out"]  # it holds its root layer
    radius = _attribute(stage.GetRootLayer(), "/World/Marble.radius")
    assert (radius.typeName, radius.default) == (Sdf.ValueTypeNames.Double, 0.123456789)
    assert stage.GetAttributeAtPath("/World/Marble.radius").Get() == 0.123456789


def test_new_attributes_are_custom_with_their_types_role(tmp_path: Path) -> None:
    stage = _cook(tmp_path, "set_attributes.usda").stage_outputs["Out"]  # it holds its root layer
    layer = stage.GetRootLayer()
    note = _attribute(layer, "/World/Props.userProperties:note")  # on the Prim node Props, linked into Prims
    assert (note.typeName, note.custom, note.default) == (Sdf.ValueTypeNames.String, True, "hello")
    # An unauthored Value is its type's default, and the new attribute takes Type's role.
    color = _attribute(layer, "/World/Props.userProperties:color")
    assert (color.typeName, color.custom, tuple(color.default)) == (Sdf.ValueTypeNames.Color3f, True, (0, 0, 0))


def test_type_differing_only_in_role_warns_and_keeps_the_attributes_role(tmp_path: Path) -> None:
    result = _cook(tmp_path, "set_attributes.usda")
    tint = _attribute(result.stage_outputs["Out"].GetRootLayer(), "/World/Props.tint")
    assert (tint.typeName, tuple(tint.default)) == (Sdf.ValueTypeNames.Color3f, (0, 1, 0))
    diagnostic = _only(result, "SetTint")
    assert (diagnostic.severity, diagnostic.code) == (WARNING, DiagnosticCode.ATTRIBUTE_ROLE_MISMATCH)
    assert diagnostic.message == "Type is float3, but /World/Props.tint's type is color3f, which keeps its role"
    assert diagnostic.source_path == "/Tree/SetTint.props:type"


def test_linked_value_widens_to_the_attributes_type(tmp_path: Path) -> None:
    # Mass's float is linked into a double Value, and authored as a double.
    stage = _cook(tmp_path, "set_attributes.usda").stage_outputs["Out"]  # it holds its root layer
    mass = _attribute(stage.GetRootLayer(), "/World/Props.mass")
    assert (mass.typeName, mass.default) == (Sdf.ValueTypeNames.Double, 1.5)


def test_prims_matching_no_prim_authors_nothing(tmp_path: Path) -> None:
    # A prim the zone's stage lacks matches nothing, and the node warns (docs/phase3/node-tree.md "Match Prims").
    result = _cook(tmp_path, "set_attributes.usda")
    assert result.stage_outputs["Out"].GetRootLayer().GetPrimAtPath(Sdf.Path("/World/Missing")) is None
    diagnostic = _only(result, "Missing")
    assert (diagnostic.severity, diagnostic.code) == (WARNING, DiagnosticCode.NO_MATCHED_PRIMS)
    assert diagnostic.message == 'inputs:prims "/World/Missing" matches no prim on the zone\'s stage'
    assert diagnostic.source_path == "/Tree/Missing.inputs:prims"


# Block mode


def test_block_falls_back_to_the_schemas_value_over_weaker_values_and_samples(tmp_path: Path) -> None:
    result = _cook(tmp_path, "set_attributes.usda")
    zone_layer = result.stage_outputs["Out"].GetRootLayer()
    # Type is left at its default, float: a block keeps the attribute's own type, a double, and doesn't check Type.
    pebble = _attribute(zone_layer, "/World/Pebble.radius")
    assert (pebble.typeName, pebble.default) == (Sdf.ValueTypeNames.Double, Sdf.ValueBlock())
    assert _codes(result, "BlockRadius") == []
    # The zone's layer over a weaker one with a default of 5 and time samples, which the block hides: at a time,
    # Pebble reads the Sphere's fallback, 1, and at the default time USD gives no value, though it resolves to the
    # fallback there too.
    root = Sdf.Layer.CreateAnonymous(".usda")
    root.subLayerPaths.append(zone_layer.identifier)
    root.subLayerPaths.append(str(tmp_path / "under_blocks.usda"))
    composed = Usd.Stage.Open(root)  # it holds the prim the attribute is on
    radius = composed.GetAttributeAtPath("/World/Pebble.radius")
    assert [radius.Get(time) for time in (Usd.TimeCode.Default(), 1, 2)] == [None, 1.0, 1.0]
    assert radius.GetResolveInfo(Usd.TimeCode.Default()).GetSource() == Usd.ResolveInfoSourceFallback


def test_block_takes_an_array_attribute(tmp_path: Path) -> None:
    # A block needs no value socket, so an array, which no socket carries, can be blocked.
    result = _cook(tmp_path, "set_attributes.usda")
    sizes = _attribute(result.stage_outputs["Out"].GetRootLayer(), "/World/Props.sizes")
    assert (sizes.typeName, sizes.default) == (Sdf.ValueTypeNames.FloatArray, Sdf.ValueBlock())
    assert _codes(result, "BlockSizes") == []


def test_block_of_a_missing_attribute_warns_and_authors_nothing(tmp_path: Path) -> None:
    result = _cook(tmp_path, "set_attributes.usda")
    assert result.stage_outputs["Out"].GetRootLayer().GetAttributeAtPath(Sdf.Path("/World/Props.absent")) is None
    diagnostic = _only(result, "BlockMissing")
    assert (diagnostic.severity, diagnostic.code) == (WARNING, DiagnosticCode.NOTHING_TO_BLOCK)
    assert diagnostic.message == "/World/Props.absent has no attribute to block"
    assert diagnostic.source_path == "/Tree/BlockMissing.props:name"


# Time samples


def test_value_and_block_clear_the_specs_own_time_samples(tmp_path: Path) -> None:
    # A spec's time samples are stronger than its default at every numeric time, so each mode clears the Template's,
    # and its value holds at every time, with no warning.
    result = _cook(tmp_path, "set_attributes.usda")
    stage = result.stage_outputs["Out"]  # it holds its root layer
    layer = stage.GetRootLayer()
    times = (Usd.TimeCode.Default(), 1, 1.5)
    spinning = _attribute(layer, "/World/Spinning.radius")
    assert (spinning.default, spinning.HasInfo("timeSamples")) == (5.0, False)
    assert [stage.GetAttributeAtPath("/World/Spinning.radius").Get(time) for time in times] == [5.0, 5.0, 5.0]
    swinging = _attribute(layer, "/World/Swinging.radius")
    assert (swinging.default, swinging.HasInfo("timeSamples")) == (Sdf.ValueBlock(), False)
    # The Sphere's fallback, 1, at a time, and no value at the default time, as a block over a weaker layer gives.
    assert [stage.GetAttributeAtPath("/World/Swinging.radius").Get(time) for time in times] == [None, 1.0, 1.0]
    assert _codes(result, "SetSpinning") == []
    assert _codes(result, "BlockSwinging") == []


# Value, which Block mode doesn't use


def test_block_leaves_out_a_link_into_value_with_a_warning(tmp_path: Path) -> None:
    # A link into Value does nothing in Block mode, so the chain goes on whatever it brings: a muted node's nothing, or
    # a string a float Value can't take.
    result = _cook(tmp_path, "unused_inputs.usda")
    for node_id in ("BlockPebble", "BlockBall"):
        diagnostic = _only(result, node_id)
        assert (diagnostic.severity, diagnostic.code) == (WARNING, DiagnosticCode.UNUSED_INPUT)
        assert diagnostic.message == "inputs:value is used only when props:mode is value, so its link does nothing"
        assert diagnostic.source_path == f"/Tree/{node_id}.inputs:value"
    layer = result.stage_outputs["Out"].GetRootLayer()
    assert _attribute(layer, "/World/Pebble.radius").default == Sdf.ValueBlock()
    assert _attribute(layer, "/World/Ball.radius").default == Sdf.ValueBlock()
    assert _codes(result, "BlockZoneEnd") == []


def test_value_mode_uses_value_so_a_link_bringing_nothing_stops_the_chain(tmp_path: Path) -> None:
    result = _cook(tmp_path, "unused_inputs.usda")
    assert _codes(result, "SetPebble") == [(WARNING, DiagnosticCode.NO_UPSTREAM_VALUE)]
    assert _codes(result, "ValueZoneEnd") == [(WARNING, DiagnosticCode.NO_UPSTREAM_VALUE)]


# The edit table, typed asset paths, and recorded reads


def test_edit_table_gives_each_default_opinion_to_the_node_that_wrote_it(tmp_path: Path) -> None:
    result = _cook(tmp_path, "set_attributes.usda")
    fields = result.node_reports["Zone"].report_data["editedFields"]
    opinions = {path: by_field["default"] for path, by_field in fields.items() if "default" in by_field}
    assert opinions == {
        "/World/Ball.radius": "SetRadius",
        "/World/Pebble.radius": "BlockRadius",
        "/World/Marble.radius": "SetMarble",
        "/World/Grid.subdivisionScheme": "SetScheme",
        "/World/Plane.subdivisionScheme": "SetPlane",
        "/World/Props.file": "BareFile",
        "/World/Props.mass": "SetMass",
        "/World/Props.other": "BareMissing",
        "/World/Props.size": "SetSizeAgain",
        "/World/Props.sizes": "BlockSizes",
        "/World/Props.x": "Zone",  # the Template's, which no node replaced
        "/World/Props.texture": "Anchored",
        "/World/Props.tint": "SetTint",
        "/World/Props.userProperties:color": "NewColor",
        "/World/Props.userProperties:note": "NewNote",
        "/World/Spinning.radius": "SetSpinning",
        "/World/Swinging.radius": "BlockSwinging",
    }


def test_replaced_default_opinion_warns_its_node_but_not_the_templates(tmp_path: Path) -> None:
    result = _cook(tmp_path, "set_attributes.usda")
    assert _attribute(result.stage_outputs["Out"].GetRootLayer(), "/World/Props.size").default == 4
    diagnostic = _only(result, "SetSize")
    assert (diagnostic.severity, diagnostic.code) == (WARNING, DiagnosticCode.REPLACED_EDIT)
    assert '"SetSizeAgain"' in diagnostic.message
    # /World/Props.size is a path on the zone's stage, not the tree's layer, so the message names it.
    assert diagnostic.source_path is None
    # SetSize replaced the Template's size, which warns no one.
    assert _codes(result, "Zone") == []
    assert _codes(result, "SetSizeAgain") == []


def test_typed_asset_paths_anchor_to_the_zones_file(tmp_path: Path) -> None:
    result = _cook(tmp_path, "set_attributes.usda")
    layer = result.stage_outputs["Out"].GetRootLayer()
    # As USD's resolver identifies each file, with / on Windows too.
    resolver = Ar.GetResolver()
    texture = resolver.CreateIdentifier(str(tmp_path / "textures" / "wood.png"))
    chair = resolver.CreateIdentifier(str(tmp_path / "chair.usda"))
    # ./ always anchors; a bare path anchors only when a file beside the zone's has its name.
    assert _attribute(layer, "/World/Props.texture").default == Sdf.AssetPath(texture)
    assert _attribute(layer, "/World/Props.file").default == Sdf.AssetPath(chair)
    assert _attribute(layer, "/World/Props.other").default == Sdf.AssetPath("nowhere.png")
    # The write table keeps each anchored path as typed, for Write.
    written = dict(result.node_reports["Zone"].report_data["writtenPaths"])
    assert written == {
        texture: {"origin": "typed", "authored": "./textures/wood.png"},
        chair: {"origin": "typed", "authored": "chair.usda"},
    }


def test_each_matched_attributes_type_is_reported(tmp_path: Path) -> None:
    # For the front end to fill in Type from (docs/phase3/node-tree.md "Set Attribute"): each type the attributes have
    # on the zone's stage, with its role, whether a schema's built-in or authored, and an attribute that has it.
    result = _cook(tmp_path, "set_attributes.usda")
    assert dict(result.node_reports["SetRadius"].report_data["attributeTypes"]) == {"double": "/World/Ball.radius"}
    assert dict(result.node_reports["SetTint"].report_data["attributeTypes"]) == {"color3f": "/World/Props.tint"}
    # A new attribute has no type yet.
    assert "NewNote" not in result.node_reports


def test_an_attributes_type_is_reported_even_when_type_doesnt_fit_it(tmp_path: Path) -> None:
    # Mistyped's Type is float, Ball's radius a double: the error stops the chain, and the type to fill in is reported.
    report = _cook(tmp_path, "set_attribute_errors.usda").node_reports["Mistyped"]
    assert dict(report.report_data["attributeTypes"]) == {"double": "/World/Ball.radius"}
    assert proscenium_cook.set_attribute_type(report) == "double"


@pytest.mark.parametrize(
    ("attribute_types", "expected"),
    [
        ({"color3f": "/World/Props.tint"}, "color3f"),
        ({"float": "/A.power", "double": "/B.power"}, None),  # two types
        ({"float[]": "/A.weights"}, None),  # Type's menu has no array type
        ({}, None),  # no report data: each matched attribute is a new one
    ],
)
def test_type_to_fill_in_is_the_one_type_types_menu_offers(
    attribute_types: dict[str, str], expected: str | None
) -> None:
    report = proscenium_cook.NodeReport((), {"attributeTypes": attribute_types} if attribute_types else {})
    assert proscenium_cook.set_attribute_type(report) == expected


def test_reads_of_the_zones_stage_are_recorded(tmp_path: Path) -> None:
    reads = _cook(tmp_path, "set_attributes.usda").node_reports["Zone"].report_data["recordedReads"]
    # A prim read for each Prims, matched or not, and a property read for each matched prim's attribute.
    assert list(reads["prims"]) == [
        "/World/Ball",
        "/World/Grid",
        "/World/Marble",
        "/World/Missing",
        "/World/Pebble",
        "/World/Plane",
        "/World/Props",
        "/World/Spinning",
        "/World/Swinging",
    ]
    assert list(reads["properties"]) == [
        "/World/Ball.radius",
        "/World/Grid.subdivisionScheme",
        "/World/Marble.radius",
        "/World/Pebble.radius",
        "/World/Plane.subdivisionScheme",
        "/World/Props.absent",
        "/World/Props.file",
        "/World/Props.mass",
        "/World/Props.other",
        "/World/Props.size",
        "/World/Props.sizes",
        "/World/Props.texture",
        "/World/Props.tint",
        "/World/Props.userProperties:color",
        "/World/Props.userProperties:note",
        "/World/Spinning.radius",
        "/World/Swinging.radius",
    ]


# Errors, each stopping its zone's chain


@pytest.mark.parametrize(
    ("node_id", "code", "message", "source"),
    [
        (
            "BadName",
            DiagnosticCode.INVALID_ATTRIBUTE_NAME,
            'Name "not valid" isn\'t a valid attribute name',
            "props:name",
        ),
        (
            "Relationship",
            DiagnosticCode.NOT_AN_ATTRIBUTE,
            "/World/Props.target is a relationship, not an attribute",
            "props:name",
        ),
        (
            "Array",
            DiagnosticCode.ARRAY_ATTRIBUTE,
            "/World/Props.sizes holds an array, float[], which no value socket carries",
            "props:name",
        ),
        (
            "Mistyped",
            DiagnosticCode.ATTRIBUTE_TYPE_MISMATCH,
            "Type is float, but /World/Ball.radius's type is double",
            "props:type",
        ),
        (
            "Mystery",
            DiagnosticCode.ATTRIBUTE_TYPE_MISMATCH,
            "/World/Props.x's type isn't one USD knows",
            "props:name",
        ),
        # The last of step 3's shared checks: a Mode outside its closed menu, and a Prims that doesn't parse.
        ("BadMode", DiagnosticCode.INVALID_TOKEN, None, "props:mode"),
        ("BadPrims", DiagnosticCode.INVALID_PRIMS_EXPRESSION, None, "inputs:prims"),
    ],
)
def test_set_attribute_errors(
    tmp_path: Path, node_id: str, code: DiagnosticCode, message: str | None, source: str
) -> None:
    result = _cook(tmp_path, "set_attribute_errors.usda")
    diagnostic = _only(result, node_id)
    assert (diagnostic.severity, diagnostic.code, diagnostic.source_path) == (ERROR, code, f"/Tree/{node_id}.{source}")
    if message is not None:
        assert diagnostic.message == message
    # The error stops the chain, so its end gets nothing.
    assert _codes(result, f"{node_id}ZoneEnd") == [(WARNING, DiagnosticCode.NO_UPSTREAM_VALUE)]


# link_problem, as a front end checks a link into Value while it's drawn


@pytest.mark.parametrize(
    ("output_value_type", "input_value_type", "problem"),
    [
        ("float", "double", None),  # widens
        ("float3", "color3f", None),  # a role's socket is its stored type's
        ("double", "float", "a double output can't link to a float input without losing precision; use a Convert node"),
        ("int", "float", "an int output can't link to a float input without losing precision; use a Convert node"),
        ("float", "float3", "a float output can't link to a float3 input"),  # another width: no Convert
        ("string", "token", "a string output can't link to a token input"),  # text converts to nothing
    ],
)
def test_link_problem_into_value_follows_both_types(
    output_value_type: str, input_value_type: str, problem: str | None
) -> None:
    assert (
        proscenium_cook.link_problem(
            "Value",
            "outputs:value",
            "SetAttribute",
            "inputs:value",
            output_value_type=output_value_type,
            input_value_type=input_value_type,
        )
        == problem
    )
