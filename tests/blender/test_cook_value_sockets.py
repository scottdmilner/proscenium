"""The cook tree's dynamically typed values in Blender: Value's and Set Attribute's sockets follow their Type.

Expected values come from the note's value sockets (docs/phase3/node-tree.md "Values and USD types", "Value and
Convert", "Set Attribute"): a value's socket is its Type's stored type, a link the cook would reject is drawn red, and
the tree authors a value with its Type's type, an asset as a string, leaving out what the cook reads for an unauthored
one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import bpy
from pxr import Sdf

import proscenium_cook
from proscenium.interface import cook_node_types, cook_panel, cook_tree_layer, cook_value_sockets

if TYPE_CHECKING:
    from types import ModuleType

    import pytest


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
