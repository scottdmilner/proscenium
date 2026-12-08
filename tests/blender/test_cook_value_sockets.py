"""The cook tree's dynamically typed values in Blender: Value's and Set Attribute's sockets follow their Type.

Expected values come from the note's value sockets (docs/phase3/node-tree.md "Values and USD types", "Value and
Convert", "Set Attribute"): a value's socket is its Type's stored type, a link the cook would reject is drawn red, and
the tree authors a value with its Type's type, an asset as a string, leaving out what the cook reads for an unauthored
one. After a cook, a Set Attribute's Type in Value mode is the type the cook gives it
(proscenium_cook.set_attribute_type), and its Value carries over where the new type holds it unchanged.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import bpy
import pytest
from pxr import Sdf

import proscenium_cook
from proscenium.interface import cook_bindings, cook_node_types, cook_panel, cook_tree_layer, cook_value_sockets

if TYPE_CHECKING:
    from types import ModuleType


def _tree() -> Any:
    node_groups: Any = bpy.data.node_groups  # the stubs list only Blender's own tree types
    return node_groups.new("Tree", cook_node_types.TREE_IDNAME)


def _node(tree: Any, type_name: str, name: str) -> Any:
    node = tree.nodes.new(f"ProsceniumCook{type_name}")
    node.name = name
    return node


def _socket(sockets: Any, identifier: str) -> Any:
    return next(socket for socket in sockets if socket.identifier == identifier)


def _tree_layer(tree: Any) -> Sdf.Layer:
    layer = Sdf.Layer.CreateAnonymous()
    cook_tree_layer.write_tree_layer(tree, layer)
    return layer


def _spec(layer: Sdf.Layer, node_name: str, attribute_name: str) -> Sdf.AttributeSpec | None:
    """The attribute spec the tree layer authors for a node's attribute; None for none. The caller holds layer."""
    return layer.GetAttributeAtPath(cook_tree_layer.node_prim_path(node_name).AppendProperty(attribute_name))


def _chain(tree: Any, *names: str) -> list[Any]:
    """A New Layer Zone whose chain holds the named authoring nodes, as (type, name) pairs, in order."""
    begin = _node(tree, "NewLayerZoneBegin", "Begin")
    end = _node(tree, "NewLayerZoneEnd", "End")
    begin.zone_end = "End"
    nodes = []
    previous = _socket(begin.outputs, "layer")
    for entry in names:
        type_name, name = entry.split("/")
        node = _node(tree, type_name, name)
        tree.links.new(previous, _socket(node.inputs, "editableLayer"))
        previous = _socket(node.outputs, "editableLayer")
        nodes.append(node)
    tree.links.new(previous, _socket(end.inputs, "layer"))
    output = _node(tree, "StageOutput", "Out")
    tree.links.new(_socket(end.outputs, "layer"), _socket(output.inputs, "layer"))
    return nodes


# Every socket type has a Blender socket

# The socket types no Blender socket holds, which get the unsupported socket: it takes links but no value.
NO_BLENDER_SOCKET = {"int4"}


def test_every_socket_type_has_a_blender_socket_but_the_listed_ones() -> None:
    socket_types = proscenium_cook.socket_value_types()
    missing = {name for name in socket_types if cook_value_sockets.socket_idname(name) is None}
    assert missing == NO_BLENDER_SOCKET


def test_every_blender_socket_row_is_a_type_the_tree_authors() -> None:
    # A row no socket type maps to, such as one left behind by a type the cook dropped, fails here.
    authored = {proscenium_cook.tree_value_type(name) for name in proscenium_cook.socket_value_types()}
    assert set(cook_value_sockets._SOCKETS) <= authored  # noqa: SLF001 - the table itself is what's checked


# A socket follows its node's Type


def test_values_output_follows_its_type_and_keeps_its_links(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    value = _node(tree, "Value", "Value")
    create = _node(tree, "CreatePrim", "Create Prim")
    assert _socket(value.outputs, "value").bl_idname == "NodeSocketFloat"  # the definition's Type, float
    tree.links.new(_socket(value.outputs, "value"), _socket(create.inputs, "name"))
    value.prop_type = "string"
    output = _socket(value.outputs, "value")
    assert output.bl_idname == "NodeSocketString"
    assert [link.to_socket.identifier for link in output.links] == ["name"]


def test_type_change_keeps_a_muted_link_muted(extension: ModuleType) -> None:
    # Both of a link's ends can follow a Type: a Value's output, and Set Attribute's Value input.
    del extension
    tree = _tree()
    value = _node(tree, "Value", "Value")
    create = _node(tree, "CreatePrim", "Create Prim")
    tree.links.new(_socket(value.outputs, "value"), _socket(create.inputs, "name")).is_muted = True
    other = _node(tree, "Value", "Other")
    node = _node(tree, "SetAttribute", "Set Attribute")
    tree.links.new(_socket(other.outputs, "value"), _socket(node.inputs, "value")).is_muted = True
    value.prop_type = "string"
    node.prop_type = "int"
    assert [link.is_muted for link in _socket(value.outputs, "value").links] == [True]
    assert [link.is_muted for link in _socket(node.inputs, "value").links] == [True]
    layer = _tree_layer(tree)
    for node_name, attribute_name in [("Create Prim", "inputs:name"), ("Set Attribute", "inputs:value")]:
        spec = _spec(layer, node_name, attribute_name)
        assert spec is None or not spec.connectionPathList.GetAddedOrExplicitItems(), node_name


def test_set_attributes_value_input_follows_its_type_in_place(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    node = _node(tree, "SetAttribute", "Set Attribute")
    order = [socket.identifier for socket in node.inputs]
    for type_name, idname in [
        ("color3f", "NodeSocketVector"),  # a role's socket is its stored type's, float3
        ("double2", "NodeSocketVector2D"),
        ("int3", "NodeSocketIntVector3D"),
        ("uint", "NodeSocketIntUnsigned"),
        ("asset", "NodeSocketString"),
        ("int4", "ProsceniumUnsupportedSocket"),  # no Blender socket holds four ints
        ("bool", "NodeSocketBool"),
    ]:
        node.prop_type = type_name
        assert _socket(node.inputs, "value").bl_idname == idname, type_name
        assert [socket.identifier for socket in node.inputs] == order, type_name


def test_a_new_socket_starts_at_what_the_cook_reads_for_an_unauthored_value(extension: ModuleType) -> None:
    del extension
    node = _node(_tree(), "SetAttribute", "Set Attribute")
    node.prop_type = "float3"
    assert tuple(_socket(node.inputs, "value").default_value) == (0.0, 0.0, 0.0)
    node.prop_type = "string"
    assert _socket(node.inputs, "value").default_value == ""


def test_values_property_keeps_a_value_per_type(extension: ModuleType) -> None:
    del extension
    value = _node(_tree(), "Value", "Value")
    value.prop_value__float = 2.5
    value.prop_type = "string"
    value.prop_value__string = "Chair"
    value.prop_type = "double"  # a double holds its value in the same property as a float
    assert value.prop_value__float == 2.5
    assert cook_node_types.value_property_name(value, value.cook_definition.attribute("props:value")) == (
        "prop_value__float"
    )


# Links are checked with each end's type


def test_link_is_red_only_while_the_types_dont_link(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    value = _node(tree, "Value", "Value")
    create = _node(tree, "CreatePrim", "Create Prim")
    tree.links.new(_socket(value.outputs, "value"), _socket(create.inputs, "name"))
    # A float into the string Name is rejected; once Value's Type is string, the link is taken.
    assert cook_node_types.mark_incompatible_links(tree) == 1
    value.prop_type = "string"
    assert cook_node_types.mark_incompatible_links(tree) == 0


def test_type_change_keeping_the_socket_marks_links_again(
    extension: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # float to double keeps the Float socket, so no update of the tree marks the links, yet the cook now rejects one.
    del extension
    tree = _tree()
    value = _node(tree, "Value", "Value")
    node = _node(tree, "SetAttribute", "Set Attribute")
    tree.links.new(_socket(value.outputs, "value"), _socket(node.inputs, "value"))
    scheduled: list[Any] = []
    monkeypatch.setattr(cook_node_types, "schedule_link_marking", scheduled.append)
    value.prop_type = "double"
    assert _socket(value.outputs, "value").bl_idname == "NodeSocketFloat"
    assert [scheduled_tree.session_uid for scheduled_tree in scheduled] == [tree.session_uid]
    assert cook_node_types.mark_incompatible_links(tree) == 1


def test_link_into_set_attributes_value_widens_or_is_red(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    value = _node(tree, "Value", "Value")
    node = _node(tree, "SetAttribute", "Set Attribute")
    node.prop_type = "double"
    tree.links.new(_socket(value.outputs, "value"), _socket(node.inputs, "value"))
    assert cook_node_types.mark_incompatible_links(tree) == 0  # a float widens to a double
    value.prop_type = "double"
    node.prop_type = "float"
    assert [problem for _link, problem in cook_node_types.incompatible_links(tree)] == [
        "a double output can't link to a float input without losing precision; use a Convert node"
    ]


# The tree layer authors a value with its Type's type


def test_value_is_authored_with_its_types_type(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    value = _node(tree, "Value", "Value")
    value.prop_type = "asset"
    value.prop_value__string = "./wood.png"
    layer = _tree_layer(tree)
    authored, output = _spec(layer, "Value", "props:value"), _spec(layer, "Value", "outputs:value")
    # An asset is authored as a string, as the tree holds a path.
    assert authored is not None and output is not None
    assert (authored.typeName, authored.default) == (Sdf.ValueTypeNames.String, "./wood.png")
    assert output.typeName == Sdf.ValueTypeNames.String


def test_value_the_cook_reads_unauthored_is_left_out(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    _node(tree, "Value", "Defined")  # float, the definition's type, at its default, 0
    vector = _node(tree, "Value", "Vector")
    vector.prop_type = "float3"  # at its type's default, (0, 0, 0)
    moved = _node(tree, "Value", "Moved")
    moved.prop_type = "int3"
    moved.prop_value__int_vector3 = (1, 2, 3)
    layer = _tree_layer(tree)
    assert _spec(layer, "Defined", "props:value") is None
    assert _spec(layer, "Vector", "props:value") is None
    authored = _spec(layer, "Moved", "props:value")
    assert authored is not None
    assert (authored.typeName, tuple(authored.default)) == (Sdf.ValueTypeNames.Int3, (1, 2, 3))


def test_set_attributes_unlinked_value_is_authored_with_its_type(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    node = _node(tree, "SetAttribute", "Set Attribute")
    node.prop_type = "color3f"
    _socket(node.inputs, "value").default_value = (1.0, 0.5, 0.0)
    layer = _tree_layer(tree)
    authored = _spec(layer, "Set Attribute", "inputs:value")
    assert authored is not None
    # A role's value is authored as its stored type, float3, as the cook's shared checks hold it.
    assert (authored.typeName, tuple(authored.default)) == (Sdf.ValueTypeNames.Float3, (1.0, 0.5, 0.0))


# A value past its USD type's range is clamped to it


def test_value_past_its_types_range_is_clamped_where_the_editor_holds_it(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    small = _node(tree, "Value", "Small")
    small.prop_type = "uint"
    small.prop_value__int_unsigned = 300
    small.prop_type = "uchar"  # a uchar holds its value in the same property as a uint
    half = _node(tree, "Value", "Half")
    half.prop_type = "half"
    half.prop_value__float = 1e9
    color = _node(tree, "SetAttribute", "Color")
    color.prop_type = "color3h"
    _socket(color.inputs, "value").default_value = (1e9, -1e9, 0.5)
    kept = _node(tree, "Value", "Kept")
    kept.prop_type = "uint"
    kept.prop_value__int_unsigned = 300  # in a uint's range
    cook_tree_layer.clamp_values(tree)
    # Sdf refuses a uchar past 255, and makes a half past its largest finite value, 65504, inf.
    assert small.prop_value__int_unsigned == 255
    assert half.prop_value__float == 65504.0
    assert tuple(_socket(color.inputs, "value").default_value) == (65504.0, -65504.0, 0.5)
    assert kept.prop_value__int_unsigned == 300
    layer = _tree_layer(tree)
    authored = _spec(layer, "Small", "props:value")
    assert authored is not None
    assert (authored.typeName, authored.default) == (Sdf.ValueTypeNames.UChar, 255)


def test_cook_clamps_values_before_writing_the_tree(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    value = _node(tree, "Value", "Small")
    value.prop_type = "uchar"
    value.prop_value__int_unsigned = 300
    result = cook_panel.cook_tree(tree)
    assert value.prop_value__int_unsigned == 255
    assert "Small" not in result.node_reports


# The cook takes the tree the editor writes


def test_cook_takes_values_of_each_type(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    name = _node(tree, "Value", "Name")
    name.prop_type = "string"
    name.prop_value__string = "Chair"
    mass = _node(tree, "Value", "Mass")
    mass.prop_value__float = 1.5
    create, set_mass, set_tint = _chain(tree, "CreatePrim/Create Prim", "SetAttribute/Set Mass", "SetAttribute/Tint")
    tree.links.new(_socket(name.outputs, "value"), _socket(create.inputs, "name"))
    for node in (set_mass, set_tint):
        _socket(node.inputs, "prims").default_value = "/Chair"
    set_mass.prop_name = "mass"
    set_mass.prop_type = "double"
    tree.links.new(_socket(mass.outputs, "value"), _socket(set_mass.inputs, "value"))
    set_tint.prop_name = "tint"
    set_tint.prop_type = "color3f"
    _socket(set_tint.inputs, "value").default_value = (1.0, 0.5, 0.0)
    result = cook_panel.cook_tree(tree)
    for node_id in ("Name", "Mass", "Create Prim", "Set Mass", "Tint"):
        assert node_id not in result.node_reports, (node_id, result.node_reports.get(node_id))
    stage = result.stage_outputs["Out"]  # it holds its root layer
    layer = stage.GetRootLayer()
    mass_spec = layer.GetAttributeAtPath(Sdf.Path("/Chair.mass"))
    tint_spec = layer.GetAttributeAtPath(Sdf.Path("/Chair.tint"))
    assert (mass_spec.typeName, mass_spec.default) == (Sdf.ValueTypeNames.Double, 1.5)
    assert (tint_spec.typeName, tuple(tint_spec.default)) == (Sdf.ValueTypeNames.Color3f, (1.0, 0.5, 0.0))
    assert proscenium_cook.DiagnosticCode.INCOMPATIBLE_LINK not in [
        d.code for report in result.node_reports.values() for d in report.diagnostics
    ]


# Set Attribute's Type is filled in from the zone's stage


def _radius_chain(tree: Any, *types: str) -> list[Any]:
    """Create Prim's Sphere Ball, then a Set Attribute of its radius with each Type in types, in one chain."""
    create, *setters = _chain(
        tree, "CreatePrim/Create Prim", *(f"SetAttribute/Set Radius {i}" for i in range(len(types)))
    )
    _socket(create.inputs, "name").default_value = "Ball"
    create.prop_type = "Sphere"
    for node, type_name in zip(setters, types, strict=True):
        _socket(node.inputs, "prims").default_value = "/Ball"
        node.prop_name = "radius"
        node.prop_type = type_name
    return setters


def _radius(result: proscenium_cook.CookResult) -> Any:
    return result.stage_outputs["Out"].GetRootLayer().GetAttributeAtPath(Sdf.Path("/Ball.radius")).default


def test_set_attributes_type_is_filled_in_from_the_attribute_it_matches(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    [node] = _radius_chain(tree, "float")
    _socket(node.inputs, "value").default_value = 2.0
    result = cook_panel.cook_tree(tree)  # the Sphere's radius is a double
    assert [d.code for d in result.node_reports["Set Radius 0"].diagnostics] == [
        proscenium_cook.DiagnosticCode.ATTRIBUTE_TYPE_MISMATCH
    ]
    filled = cook_panel.fill_in_types(tree, result)
    assert filled == {"Set Radius 0": cook_panel.FilledType("float", "double", value_reset=False)}
    assert node.prop_type == "double"
    result = cook_panel.cook_tree(tree)
    assert result.node_reports["Set Radius 0"].diagnostics == ()
    assert _radius(result) == 2.0
    assert cook_panel.fill_in_types(tree, result) == {}  # Type is the radius's already


def test_a_filled_in_type_of_another_socket_keeps_the_value_the_user_set(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    [node] = _radius_chain(tree, "int")
    _socket(node.inputs, "value").default_value = 5
    result, filled = cook_panel.cook_filling_in_types(tree)
    assert filled == {"Set Radius 0": cook_panel.FilledType("int", "double", value_reset=False)}
    assert _socket(node.inputs, "value").bl_idname == "NodeSocketFloat"
    assert _radius(result) == 5.0


def test_a_value_the_filled_in_type_cant_hold_is_reset_and_said_so(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    [node] = _radius_chain(tree, "string")
    _socket(node.inputs, "value").default_value = "big"
    _result, filled = cook_panel.cook_filling_in_types(tree)
    assert filled == {"Set Radius 0": cook_panel.FilledType("string", "double", value_reset=True)}
    assert _socket(node.inputs, "value").default_value == 0.0
    assert cook_panel.filled_type_lines(filled) == [
        "Filled in the Type of 'Set Radius 0' from its matched attributes: string -> double",
        "  Its Value doesn't fit double, so it's now double's default: set it, and cook again; this cook synchronizes"
        " no binding",
    ]


def test_each_mistyped_set_attribute_in_a_chain_is_filled_in_by_one_cook(extension: ModuleType) -> None:
    # The first's error stops the chain, so the second reports its attribute only once the first fits.
    del extension
    tree = _tree()
    first, second = _radius_chain(tree, "float", "int")
    _socket(first.inputs, "value").default_value = 2.0
    _socket(second.inputs, "value").default_value = 3
    result, filled = cook_panel.cook_filling_in_types(tree)
    assert sorted(filled) == ["Set Radius 0", "Set Radius 1"]
    assert (first.prop_type, second.prop_type) == ("double", "double")
    # Neither is refused; the first warns only that the second replaces its radius.
    codes = [[d.code for d in result.node_reports[name].diagnostics] for name in sorted(filled)]
    assert codes == [[proscenium_cook.DiagnosticCode.REPLACED_EDIT], []]
    assert _radius(result) == 3.0


def test_block_modes_type_is_left_as_it_is(extension: ModuleType) -> None:
    # A block ignores Type, so filling it in would change nothing the cook gives.
    del extension
    tree = _tree()
    [node] = _radius_chain(tree, "float")
    node.prop_mode = "block"
    result, filled = cook_panel.cook_filling_in_types(tree)
    assert "attributeTypes" in result.node_reports["Set Radius 0"].report_data
    assert filled == {}
    assert node.prop_type == "float"


@pytest.mark.parametrize(
    ("from_type", "value", "to_type", "carried", "held"),
    [
        ("int", 5, "double", True, 5.0),
        ("float", 2.0, "int", True, 2),
        ("float3", (1.0, 2.0, 3.0), "int3", True, (1, 2, 3)),
        ("int", 0, "string", True, ""),  # its type's default, so nothing the user set
        ("float", 2.5, "int", False, 0),
        ("int", -3, "uint", False, 0),
        ("string", "big", "double", False, 0.0),
        ("float3", (1.0, 2.0, 3.0), "float2", False, (0.0, 0.0)),
    ],
)
def test_a_value_carries_over_to_a_new_type_only_unchanged(
    extension: ModuleType, from_type: str, value: Any, to_type: str, carried: bool, held: Any
) -> None:
    del extension
    node = _node(_tree(), "SetAttribute", "Set Attribute")
    node.prop_type = from_type
    _socket(node.inputs, "value").default_value = value
    node.prop_type = to_type
    socket = _socket(node.inputs, "value")
    assert cook_value_sockets.carry_value(socket, from_type, to_type, value) is carried
    assert cook_value_sockets.socket_value(socket) == held


# The Cook operator fills in Types before it synchronizes


def _press_cook(tree: Any) -> tuple[list[Any], Any, Any]:
    """Run the Cook operator on tree; its reports, and the mocks of the undo push and the synchronization."""
    reports: list[Any] = []
    operator: Any = SimpleNamespace(report=lambda kind, message: reports.append((kind, message)))
    context = SimpleNamespace(space_data=SimpleNamespace(edit_tree=tree))
    with (
        patch.object(bpy.ops, "ed") as ed,
        patch.object(cook_bindings, "synchronize_stage_outputs", return_value=[]) as synchronize,
    ):
        cook_panel.PROSCENIUM_OT_cook_tree.execute(operator, context)
    return reports, ed.undo_push, synchronize


def test_cook_fills_in_types_as_one_undo_step_then_synchronizes_the_last_cook(
    extension: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    del extension
    tree = _tree()
    first, second = _radius_chain(tree, "float", "int")
    _socket(second.inputs, "value").default_value = 3
    reports, undo_push, synchronize = _press_cook(tree)
    undo_push.assert_called_once_with(message=cook_panel.FILL_IN_UNDO_MESSAGE)
    [(_tree_arg, result)] = [call.args for call in synchronize.call_args_list]
    assert _radius(result) == 3.0
    [(kind, message)] = reports
    assert kind == {"INFO"}
    assert "0 error(s)" in message
    assert "2 filled-in Type(s)" in message
    assert "Filled in the Type of 'Set Radius 1' from its matched attributes: int -> double" in capsys.readouterr().out
    assert first.prop_type == "double"


def test_cook_with_nothing_to_fill_in_pushes_no_undo_step(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    _radius_chain(tree, "double")
    reports, undo_push, synchronize = _press_cook(tree)
    undo_push.assert_not_called()
    synchronize.assert_called_once()
    assert "0 filled-in Type(s)" in reports[0][1]


def test_cook_that_reset_a_value_synchronizes_nothing(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    [node] = _radius_chain(tree, "string")
    _socket(node.inputs, "value").default_value = "big"
    reports, undo_push, synchronize = _press_cook(tree)
    undo_push.assert_called_once()
    synchronize.assert_not_called()
    [(kind, message)] = reports
    assert kind == {"WARNING"}
    assert "no synchronization: a Value was reset" in message
