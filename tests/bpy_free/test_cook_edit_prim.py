"""Edit Prim, the check hook, and the edit table's prim metadata and apiSchemas (docs/plans/cook-module.md step 11).

Expected values come from the note's sections on Edit Prim, list edits, and provenance (docs/phase3/node-tree.md "Edit
Prim", "List edits", "Provenance"), from USD's own UsdPrim.AddAppliedSchema and RemoveAppliedSchema, which the
apiSchemas edits must match, and from USD's composition of the returned layers.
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


def _codes(result: proscenium_cook.CookResult, node_id: str) -> list[tuple[Severity, DiagnosticCode]]:
    report = result.node_reports.get(node_id)
    return [] if report is None else [(d.severity, d.code) for d in report.diagnostics]


def _only(result: proscenium_cook.CookResult, node_id: str) -> proscenium_cook.NodeDiagnostic:
    (diagnostic,) = result.node_reports[node_id].diagnostics
    return diagnostic


def _layer(tmp_path: Path, tree: str, output: str = "Out") -> tuple[Usd.Stage, Sdf.Layer]:
    """A Stage Output's stage, which holds its root layer, and that layer."""
    stage = _cook(tmp_path, tree).stage_outputs[output]
    return stage, stage.GetRootLayer()


def _prim(layer: Sdf.Layer, path: str) -> Sdf.PrimSpec:
    spec = layer.GetPrimAtPath(Sdf.Path(path))
    assert spec is not None, path
    return spec


# Fields


def test_each_set_field_is_authored_on_each_matched_prim(tmp_path: Path) -> None:
    _stage, layer = _layer(tmp_path, "edit_prims.usda")
    # A literal path matches the Template's inactive Hidden, which Activate makes active.
    assert _prim(layer, "/World/Hidden").active is True
    assert _prim(layer, "/World/Chair").kind == "group"
    shape = _prim(layer, "/World/Shape")  # the Template's typeless over
    assert (shape.specifier, shape.typeName) == (Sdf.SpecifierDef, "Sphere")
    assert _prim(layer, "/World/Blank").active is False
    # Through a wildcard, each of Grid's children.
    assert [_prim(layer, f"/World/Grid/{name}").instanceable for name in "AB"] == [True, True]


def test_fields_left_unset_stay_unauthored(tmp_path: Path) -> None:
    # Unauthored differs from a field's fallback: it lets a weaker layer's opinion through.
    _stage, layer = _layer(tmp_path, "edit_prims.usda")
    assert sorted(_prim(layer, "/World/Blank").ListInfoKeys()) == ["active", "specifier", "typeName"]
    assert sorted(_prim(layer, "/World/Grid/A").ListInfoKeys()) == ["instanceable", "specifier", "typeName"]


def test_composed_stage_shows_the_fields(tmp_path: Path) -> None:
    stage = _cook(tmp_path, "edit_prims.usda").stage_outputs["Out"]
    assert stage.GetPrimAtPath("/World/Hidden").IsActive()
    assert not stage.GetPrimAtPath("/World/Blank").IsActive()
    assert Usd.ModelAPI(stage.GetPrimAtPath("/World/Chair")).GetKind() == "group"
    assert stage.GetPrimAtPath("/World/Shape").GetTypeName() == "Sphere"
    # Instanceable, though not an instance, since nothing composes it.
    assert stage.GetPrimAtPath("/World/Grid/A").IsInstanceable()


# API schemas


def _prim_fields(result: proscenium_cook.CookResult) -> dict[str, dict[str, object]]:
    """The zone's edit table's fields, by prim path: each prim spec's, without the layer's or an attribute's."""
    fields = result.node_reports["Zone"].report_data["editedFields"]
    return {path: dict(by_field) for path, by_field in fields.items() if path != "/" and "." not in path}


def _applied_by_usd(tmp_path: Path) -> Sdf.Layer:
    """The Template, with the fixture's apiSchemas edits made in chain order through USD's own API."""
    template = Sdf.Layer.FindOrOpen(str(tmp_path / "templates" / "edit_prims.usda"))
    layer = Sdf.Layer.CreateAnonymous()
    layer.TransferContent(template)
    stage = Usd.Stage.Open(layer)
    lamp, explicit = stage.GetPrimAtPath("/World/Lamp"), stage.GetPrimAtPath("/World/Explicit")
    appended = stage.GetPrimAtPath("/World/Appended")
    lamp.AddAppliedSchema("GeomModelAPI")  # ApplyModel
    lamp.AddAppliedSchema("CollectionAPI:lights")  # ApplyLights
    lamp.RemoveAppliedSchema("MaterialBindingAPI")  # RemoveBinding
    explicit.AddAppliedSchema("GeomModelAPI")  # ApplyExplicit
    explicit.RemoveAppliedSchema("MaterialBindingAPI")  # RemoveExplicit
    appended.AddAppliedSchema("GeomModelAPI")  # ApplyAppended
    return layer


@pytest.mark.parametrize("path", ["/World/Lamp", "/World/Explicit", "/World/Appended"])
def test_api_schema_edits_match_usds_own(tmp_path: Path, path: str) -> None:
    # Lamp's Template prepends MaterialBindingAPI, Explicit's lists it explicitly, and Appended's appends GeomModelAPI,
    # which applying again leaves as it is.
    _stage, layer = _layer(tmp_path, "edit_prims.usda")
    by_usd = _applied_by_usd(tmp_path)
    assert _prim(layer, path).GetInfo("apiSchemas") == _prim(by_usd, path).GetInfo("apiSchemas")


def test_composed_stage_applies_the_api_schemas(tmp_path: Path) -> None:
    stage = _cook(tmp_path, "edit_prims.usda").stage_outputs["Out"]
    assert stage.GetPrimAtPath("/World/Lamp").GetAppliedSchemas() == ["GeomModelAPI", "CollectionAPI:lights"]
    assert stage.GetPrimAtPath("/World/Explicit").GetAppliedSchemas() == ["GeomModelAPI"]


def test_an_applied_schemas_attribute_keeps_its_schemas_type_and_variability(tmp_path: Path) -> None:
    # The note: an attribute the zone's stage has keeps its type and variability, including those of API schemas Edit
    # Prim applied. SetRule sets the expansionRule ApplyLights's CollectionAPI:lights gives Lamp.
    _stage, layer = _layer(tmp_path, "edit_prims.usda")
    rule = layer.GetAttributeAtPath("/World/Lamp.collection:lights:expansionRule")
    assert (rule.typeName, rule.variability, rule.custom, rule.default) == (
        Sdf.ValueTypeNames.Token,
        Sdf.VariabilityUniform,
        False,
        "expandPrims",
    )


# The edit table and recorded reads


def test_edit_table_gives_each_prim_metadata_field_to_the_node_that_wrote_it(tmp_path: Path) -> None:
    fields = _prim_fields(_cook(tmp_path, "edit_prims.usda"))
    # The Template's fields are the begin's, and a Create Prim's specifier and type its own.
    template = {"specifier": "Zone", "typeName": "Zone"}
    metadata = {
        path: {field: author for field, author in by_field.items() if field != "apiSchemas"}
        for path, by_field in fields.items()
    }
    assert metadata == {
        "/World": template,
        "/World/Appended": template,
        "/World/Blank": {**template, "active": "Deactivate"},
        "/World/Chair": {**template, "kind": "Reassemble"},
        "/World/Explicit": template,
        "/World/Grid": template,
        "/World/Grid/A": {**template, "instanceable": "Instance"},
        "/World/Grid/B": {**template, "instanceable": "Instance"},
        "/World/Hidden": {**template, "active": "Activate"},
        "/World/Lamp": template,
        "/World/Legacy": template,
        "/World/Made": {"specifier": "Made", "typeName": "RetypeMade"},
        # New took the implicit over Child made, with TypeNew's kind, and dropped its type.
        "/World/New": {"kind": "TypeNew", "specifier": "New"},
        "/World/New/Child": {"specifier": "Child"},
        "/World/Shape": {"specifier": "Retype", "typeName": "Retype"},  # the Template's over has no typeName
    }


def test_edit_table_gives_each_api_schemas_item_to_the_node_that_wrote_it(tmp_path: Path) -> None:
    fields = _prim_fields(_cook(tmp_path, "edit_prims.usda"))
    items = {path: by_field["apiSchemas"] for path, by_field in fields.items() if "apiSchemas" in by_field}
    # ApplyAppended changed nothing, so Appended's item stays the Template's, as does Legacy's add, USD's older form.
    assert items == {
        "/World/Appended": {"GeomModelAPI": "Zone"},
        "/World/Explicit": {"GeomModelAPI": "ApplyExplicit", "MaterialBindingAPI": "RemoveExplicit"},
        "/World/Lamp": {
            "CollectionAPI:lights": "ApplyLights",
            "GeomModelAPI": "ApplyModel",
            "MaterialBindingAPI": "RemoveBinding",
        },
        "/World/Legacy": {"GeomModelAPI": "Zone"},
    }


@pytest.mark.parametrize(
    ("node_id", "message"),
    [
        ("Assemble", 'the kind of /World/Chair is replaced by "Reassemble"'),
        ("Made", 'the type name of /World/Made is replaced by "RetypeMade"'),
        # A Create Prim with no type takes the implicit over, whose type an earlier node gave, without it.
        ("TypeNew", 'the type name of /World/New is replaced by "New"'),
    ],
)
def test_replaced_field_warns_the_node_that_wrote_it(tmp_path: Path, node_id: str, message: str) -> None:
    result = _cook(tmp_path, "edit_prims.usda")
    diagnostic = _only(result, node_id)
    assert (diagnostic.severity, diagnostic.code, diagnostic.message) == (
        WARNING,
        DiagnosticCode.REPLACED_EDIT,
        message,
    )
    # The field is a path on the zone's stage, not the tree's layer, so the message names it.
    assert diagnostic.source_path is None


def test_replacing_the_templates_fields_and_items_warns_no_one(tmp_path: Path) -> None:
    # Activate replaces Hidden's active, Assemble Chair's kind, and RemoveBinding Lamp's MaterialBindingAPI, each the
    # Template's.
    result = _cook(tmp_path, "edit_prims.usda")
    assert _codes(result, "Zone") == []
    assert _codes(result, "Activate") == _codes(result, "RemoveBinding") == []


def test_reads_of_the_zones_stage_are_recorded(tmp_path: Path) -> None:
    reads = _cook(tmp_path, "edit_prims.usda").node_reports["Zone"].report_data["recordedReads"]
    # A prim read for each literal path, and a subtree read for the wildcard's fixed prefix; /World and /World/New are
    # Create Prims' Parents, which each checks for an instance. Idle sets nothing, so it reads nothing: /World/Nowhere
    # isn't read.
    assert list(reads["prims"]) == [
        "/World",
        "/World/Appended",
        "/World/Blank",
        "/World/Chair",
        "/World/Explicit",
        "/World/Hidden",
        "/World/Lamp",
        "/World/Made",
        "/World/New",
        "/World/Shape",
    ]
    assert list(reads["subtrees"]) == ["/World/Grid"]


def test_create_prim_taking_an_implicit_over_keeps_its_other_metadata(tmp_path: Path) -> None:
    # New has no Type, so the over TypeNew typed is typeless; TypeNew's kind stays, as an attribute would.
    _stage, layer = _layer(tmp_path, "edit_prims.usda")
    new = _prim(layer, "/World/New")
    assert (new.specifier, new.typeName, new.kind) == (Sdf.SpecifierDef, "", "component")
    assert not new.HasInfo("typeName")


def test_edit_prim_setting_nothing_reports_nothing(tmp_path: Path) -> None:
    # It doesn't match its Prims, so it doesn't warn that /World/Nowhere matches nothing.
    assert _codes(_cook(tmp_path, "edit_prims.usda"), "Idle") == []


def test_muted_edit_prim_passes_its_editable_layer_through_also_with_an_error(tmp_path: Path) -> None:
    # Hushed's empty Type Name would be an error; muted, it doesn't run, and the chain reaches its end.
    result = _cook(tmp_path, "edit_prims.usda")
    assert _codes(result, "Hushed") == []
    assert _codes(result, "ZoneEnd") == []
    stage = result.stage_outputs["Out"]  # it holds its root layer
    assert _prim(stage.GetRootLayer(), "/World/Blank").typeName == "Scope"


# Errors, each stopping its zone's chain


@pytest.mark.parametrize(
    ("node_id", "code", "message", "source"),
    [
        ("MissingSchema", DiagnosticCode.MISSING_API_SCHEMA, "API Schema is set, but empty", "props:apiSchema"),
        (
            "ExtraInstance",
            DiagnosticCode.UNEXPECTED_INSTANCE_NAME,
            'API Schema "GeomModelAPI" is a single-apply schema, which takes no instance name',
            "props:instanceName",
        ),
        (
            "NoInstance",
            DiagnosticCode.MISSING_INSTANCE_NAME,
            'API Schema "CollectionAPI" is a multiple-apply schema, which takes an instance name',
            "props:instanceName",
        ),
        (
            "BadInstance",
            DiagnosticCode.INVALID_INSTANCE_NAME,
            'Instance Name "includes" isn\'t one USD allows for CollectionAPI, such as a name its properties use',
            "props:instanceName",
        ),
        (
            "MissingType",
            DiagnosticCode.MISSING_TYPE_NAME,
            "Type Name is set, but empty, which USD reads as no opinion, so it changes no prim's type",
            "props:typeName",
        ),
        # The shared checks hold an optional property to its closed menu, as any other.
        ("BadSpecifier", DiagnosticCode.INVALID_TOKEN, None, "props:specifier"),
        ("BadEdit", DiagnosticCode.INVALID_TOKEN, None, "props:apiSchemaEdit"),
        (
            "SplitSchema",
            DiagnosticCode.INVALID_API_SCHEMA,
            "API Schema \"CollectionAPI:lights\" isn't a schema's name; "
            "a multiple-apply schema's instance name goes in Instance Name",
            "props:apiSchema",
        ),
        # As USD's RemoveAppliedSchema refuses a list op with add items.
        ("RemoveLegacy", DiagnosticCode.LEGACY_API_SCHEMAS, None, "props:apiSchema"),
    ],
)
def test_edit_prim_errors(tmp_path: Path, node_id: str, code: DiagnosticCode, message: str | None, source: str) -> None:
    result = _cook(tmp_path, "edit_prim_errors.usda")
    diagnostic = _only(result, node_id)
    assert (diagnostic.severity, diagnostic.code, diagnostic.source_path) == (ERROR, code, f"/Tree/{node_id}.{source}")
    if message is not None:
        assert diagnostic.message == message
    # The error stops the chain, so its end gets nothing.
    assert _codes(result, f"{node_id}ZoneEnd") == [(WARNING, DiagnosticCode.NO_UPSTREAM_VALUE)]


def test_a_node_its_chain_stops_before_reports_nothing(tmp_path: Path) -> None:
    # AfterError's empty Type Name is checked before any task runs, and held until its chain reaches it, which it
    # never does.
    assert _codes(_cook(tmp_path, "edit_prim_errors.usda"), "AfterError") == []


# Warnings, each still authored


@pytest.mark.parametrize(
    ("node_id", "code", "source"),
    [
        ("UnknownSchema", DiagnosticCode.UNKNOWN_API_SCHEMA, "props:apiSchema"),
        ("TypedSchema", DiagnosticCode.NOT_AN_APPLIED_SCHEMA, "props:apiSchema"),
        ("UnknownType", DiagnosticCode.UNKNOWN_PRIM_TYPE, "props:typeName"),
        ("AbstractType", DiagnosticCode.NON_CONCRETE_PRIM_TYPE, "props:typeName"),
        ("ApiType", DiagnosticCode.NON_CONCRETE_PRIM_TYPE, "props:typeName"),
        ("UnknownKind", DiagnosticCode.UNKNOWN_KIND, "props:kind"),
        ("StrayInstance", DiagnosticCode.UNUSED_INSTANCE_NAME, "props:instanceName"),
        # For a removal, an instance name that doesn't fit only warns.
        ("RemoveExtra", DiagnosticCode.UNEXPECTED_INSTANCE_NAME, "props:instanceName"),
    ],
)
def test_edit_prim_warnings(tmp_path: Path, node_id: str, code: DiagnosticCode, source: str) -> None:
    diagnostic = _only(_cook(tmp_path, "edit_prim_errors.usda"), node_id)
    assert (diagnostic.severity, diagnostic.code, diagnostic.source_path) == (
        WARNING,
        code,
        f"/Tree/{node_id}.{source}",
    )


def test_warned_values_are_authored_as_given(tmp_path: Path) -> None:
    result = _cook(tmp_path, "edit_prim_errors.usda")
    stage = result.stage_outputs["WarningsOut"]  # it holds its root layer
    layer = stage.GetRootLayer()
    # An unregistered schema keeps its instance name, as given, after the Template's MaterialBindingAPI, and a
    # removal's misfit instance name is removed as given.
    applied = _prim(layer, "/World/Lamp").GetInfo("apiSchemas")
    assert list(applied.prependedItems) == ["MaterialBindingAPI", "BogusAPI:one", "Sphere"]
    assert list(applied.deletedItems) == ["GeomModelAPI:extra"]
    assert _prim(layer, "/World/Shape").typeName == "Bogus"
    chair = _prim(layer, "/World/Chair")
    assert (chair.typeName, chair.kind) == ("Imageable", "hero")
    blank = _prim(layer, "/World/Blank")
    # An empty kind clears a weaker layer's, so it's authored, and warns of nothing.
    assert (blank.typeName, blank.kind) == ("GeomModelAPI", "")
    assert _codes(result, "ClearKind") == []
