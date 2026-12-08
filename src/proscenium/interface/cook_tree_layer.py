"""The cook's tree as a USD layer, written from a Blender node tree (docs/phase3/node-tree.md "The tree as plain data").

`/Tree` is a `NodeTree` with `int tree:format`, and each of the cook's nodes is a child prim named for its node ID,
the Blender node's name, as the cook encodes it. Every node authors its `node:version`, `node:mute` only when muted,
a connection per link, each input or property whose value isn't its definition's default, and its outputs. A
dynamically typed value is authored with the type its node's Type names, as the tree authors it, and left out while it's
what the cook reads for an unauthored one (cook_value_sockets). A begin
names its end with `rel zone:end`. Reroutes are stripped, so a link through them names the node they start from, and
frames and muted links are left out. Which Viewer is active isn't in the tree: it's the cook's argument.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pxr import Sdf

import proscenium_cook

from . import cook_node_types, cook_value_sockets

if TYPE_CHECKING:
    from collections.abc import Iterator

    import bpy

TREE_FORMAT = 1
TREE_PATH = Sdf.Path("/Tree")


def write_tree_layer(tree: bpy.types.NodeTree, layer: Sdf.Layer) -> None:
    """Author tree into layer, which should be empty."""
    root = Sdf.PrimSpec(layer, TREE_PATH.name, Sdf.SpecifierDef, "NodeTree")
    tree_format = Sdf.AttributeSpec(root, "tree:format", Sdf.ValueTypeNames.Int)
    tree_format.default = TREE_FORMAT
    for node in tree.nodes:
        if isinstance(node, cook_node_types.CookNode):
            _write_node(tree, node, root)


def clamp_values(tree: bpy.types.NodeTree) -> None:
    """Clamp each value the editor holds on tree's cook nodes to its USD type's range, so it shows what's authored.

    Blender holds a 32-bit int or float, which can be past a uchar's or a half's range, such as a uint of 300 whose
    Type becomes uchar (cook_value_sockets.clamped). Only a value that changes is set.
    """
    for node in tree.nodes:
        if not isinstance(node, cook_node_types.CookNode):
            continue
        definition: cook_node_types.CookNodeDefinition = node.cook_definition
        for attribute in definition.attributes:
            if not cook_node_types.is_editable_value(attribute):
                continue
            if attribute.namespace == "props":
                owner, name = node, cook_node_types.value_property_name(node, attribute)
            else:
                owner, name = _socket(node.inputs, attribute.base_name), "default_value"
            if owner is None or name is None or not hasattr(owner, name):
                continue
            value = getattr(owner, name)
            if isinstance(value, str | bool):
                continue
            held = value if isinstance(value, int | float) else tuple(value)
            fixed = cook_value_sockets.clamped(cook_node_types.value_type(node, attribute), held)
            if fixed != held:
                setattr(owner, name, fixed)


def node_prim_path(node_name: str) -> Sdf.Path:
    """The path of the prim that stands for the node named node_name."""
    return TREE_PATH.AppendChild(proscenium_cook.prim_name_from_node_id(node_name))


def _write_node(tree: bpy.types.NodeTree, node: Any, root: Sdf.PrimSpec) -> None:
    definition: cook_node_types.CookNodeDefinition = node.cook_definition
    prim = Sdf.PrimSpec(root, node_prim_path(node.name).name, Sdf.SpecifierDef, definition.type_name)
    Sdf.AttributeSpec(prim, "node:version", Sdf.ValueTypeNames.Int).default = definition.node_version
    if node.mute:
        Sdf.AttributeSpec(prim, "node:mute", Sdf.ValueTypeNames.Bool).default = True
    sockets_by_namespace = {"inputs": node.inputs, "outputs": node.outputs}
    for attribute in definition.attributes:
        if attribute.namespace == "props":
            property_name = cook_node_types.value_property_name(node, attribute)
            if cook_node_types.is_editable_value(attribute) and property_name is not None:
                _write_value(prim, node, attribute, getattr(node, property_name))
            continue
        socket = _socket(sockets_by_namespace[attribute.namespace], attribute.base_name)
        if attribute.namespace == "outputs":
            Sdf.AttributeSpec(prim, attribute.attribute_name, _authored_type(node, attribute))
            continue
        upstream = list(_upstream_outputs(socket)) if socket is not None else []
        if upstream:
            spec = Sdf.AttributeSpec(prim, attribute.attribute_name, _authored_type(node, attribute))
            spec.connectionPathList.explicitItems = [
                node_prim_path(name).AppendProperty(f"outputs:{identifier}") for name, identifier in upstream
            ]
        elif socket is not None and cook_node_types.is_editable_value(attribute) and hasattr(socket, "default_value"):
            _write_value(prim, node, attribute, socket.default_value)
    if definition.zone_role == "begin":
        end_name = getattr(node, cook_node_types.ZONE_END_PROPERTY)
        if end_name and end_name in tree.nodes:
            relationship = Sdf.RelationshipSpec(prim, "zone:end", custom=False)
            relationship.targetPathList.explicitItems = [node_prim_path(end_name)]


def _write_value(prim: Sdf.PrimSpec, node: Any, attribute: cook_node_types.CookAttribute, value: Any) -> None:
    """Author value, unless it's what the cook reads for an unauthored one.

    That's the definition's default, or a dynamic value's type's default, for the type its Type names.
    """
    if not isinstance(value, str | bool | int | float):
        value = tuple(value)  # a vector, as Blender holds it
    if attribute.type_property is None:
        default = cook_value_sockets.plain(attribute.default)
    else:
        default = cook_value_sockets.type_default(cook_node_types.value_type(node, attribute))
    if value == default:
        return
    authored = _authored_type(node, attribute)
    if isinstance(value, tuple):
        value = type(authored.defaultValue)(*value)  # Sdf converts no tuple of ints to a Gf vector
    Sdf.AttributeSpec(prim, attribute.attribute_name, authored).default = value


def _authored_type(node: Any, attribute: cook_node_types.CookAttribute) -> Sdf.ValueTypeName:
    """The type the tree authors an attribute with: a dynamic one's, the one its Type names."""
    if attribute.type_property is None:
        return attribute.value_type
    return cook_value_sockets.tree_type(cook_node_types.value_type(node, attribute)) or attribute.value_type


def _socket(sockets: Any, identifier: str) -> Any:
    return next((socket for socket in sockets if socket.identifier == identifier), None)


def _upstream_outputs(socket: Any) -> Iterator[tuple[str, str]]:
    """(node name, output identifier) for each link into socket, in Blender's multi-input order, past reroutes."""
    links = [link for link in socket.links if not link.is_muted]
    if socket.is_multi_input:
        links.sort(key=lambda link: link.multi_input_sort_id)
    for link in links:
        for node, output in cook_node_types.link_origins(link):
            yield node.name, output.identifier
