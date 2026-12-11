"""The zone operators of the cook's node tree: adding a zone whole, and deleting both halves together.

Add puts a begin and its end at the cursor, paired and linked from the begin's Editable Layer to the end's, and moves
them with the mouse, as Blender's own Add Zone does. Blender's delete keys (X and Delete, and Ctrl+X and Ctrl+Delete,
which reconnect) are bound in the node editor to a delete that first selects each selected begin's or end's partner, so
Blender's delete removes both in one undo step (docs/phase3/node-zones.md "Pairing"). The bindings' poll passes only in
a cook tree, so the keys fall through to Blender's own delete in every other tree.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, override

import bpy
from mathutils import Vector

from . import cook_node_types, zone_pairs

if TYPE_CHECKING:
    from bpy.stub_internal.rna_enums import OperatorReturnItems  # stub-only alias

# Blender's delete keys, taken over in cook trees: (key, ctrl, reconnect).
_DELETE_KEYS = (("X", False, False), ("DEL", False, False), ("X", True, True), ("DEL", True, True))


def _in_cook_tree(context: Any) -> bool:
    space = context.space_data
    tree = getattr(space, "edit_tree", None)
    return tree is not None and tree.bl_idname == cook_node_types.TREE_IDNAME and tree.is_editable


class PROSCENIUM_OT_add_zone(bpy.types.Operator):  # noqa: N801 - Blender's class naming
    """Add a zone: its begin and end nodes, paired and linked."""

    bl_idname = zone_pairs.ADD_ZONE_OPERATOR
    bl_label = "Add Zone"
    bl_options = {"REGISTER", "UNDO"}

    begin_type: bpy.props.StringProperty(name="Begin", description="The begin's definition, such as NewLayerZoneBegin")  # ty: ignore[invalid-type-form]
    offset: bpy.props.FloatVectorProperty(  # ty: ignore[invalid-type-form]
        name="Offset", description="How far the begin and end are from the cursor", size=2, default=(150.0, 0.0)
    )

    @override
    @classmethod
    def poll(cls, context: Any) -> bool:
        return _in_cook_tree(context)

    @override
    def invoke(self, context: Any, event: Any) -> set[OperatorReturnItems]:
        # As Blender's node add operators do: the cursor's place in the view, kept off the editor's edges.
        space, area = context.space_data, context.area
        if context.region.type == "WINDOW":
            pad_x, pad_y = int(area.width / 10), int(area.height / 10)
            x = min(max(pad_x, event.mouse_region_x), area.width - pad_x)
            y = min(max(pad_y, event.mouse_region_y), area.height - pad_y)
            space.cursor_location_from_region(x, y)
        else:
            space.cursor_location = space.edit_tree.view_center
        result = self.execute(context)
        if "FINISHED" in result:
            bpy.ops.node.translate_attach_remove_on_cancel("INVOKE_DEFAULT")
        return result

    @override
    def execute(self, context: Any) -> set[OperatorReturnItems]:
        tree = context.space_data.edit_tree
        try:
            add_zone(tree, self.begin_type, Vector(context.space_data.cursor_location), Vector(self.offset))
        except (KeyError, RuntimeError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


def add_zone(tree: Any, begin_type: str, at: Vector, offset: Vector) -> tuple[Any, Any]:
    """Add a zone's begin and end to tree, `offset` either side of `at`, paired, linked, and selected alone.

    The begin is the active node. Raises KeyError for a type that isn't a zone's begin.
    """
    definition = next(
        (t.cook_definition for t in cook_node_types.node_types() if t.cook_definition.type_name == begin_type), None
    )
    if definition is None or definition.zone_role != "begin" or definition.zone_partner is None:
        raise KeyError(f"{begin_type} isn't a zone's begin")
    for node in tree.nodes:
        node.select = False
    begin = tree.nodes.new(f"ProsceniumCook{begin_type}")
    end = tree.nodes.new(f"ProsceniumCook{definition.zone_partner}")
    begin.location, end.location = at - offset, at + offset
    zone_pairs.pair(begin, end)
    output = next(s for s in begin.outputs if getattr(s, "socket_kind", None) == "EditableLayer")
    end_input = next(s for s in end.inputs if getattr(s, "socket_kind", None) == "EditableLayer")
    tree.links.new(output, end_input)
    begin.select = end.select = True
    tree.nodes.active = begin
    return begin, end


class PROSCENIUM_OT_delete_nodes(bpy.types.Operator):  # noqa: N801 - Blender's class naming
    """Delete the selected nodes, and the other half of each zone among them."""

    bl_idname = "proscenium.delete_nodes"
    bl_label = "Delete"
    # Blender's delete, called from here, pushes no step of its own, so this one holds the selection and the delete.
    bl_options = {"REGISTER", "UNDO"}

    reconnect: bpy.props.BoolProperty(  # ty: ignore[invalid-type-form]
        name="Reconnect", description="Keep links through the deleted nodes"
    )

    @override
    @classmethod
    def poll(cls, context: Any) -> bool:
        return _in_cook_tree(context)  # elsewhere, the key falls through to Blender's own delete

    @override
    def execute(self, context: Any) -> set[OperatorReturnItems]:
        select_partners(context.space_data.edit_tree)
        if self.reconnect:
            return bpy.ops.node.delete_reconnect()
        return bpy.ops.node.delete()


def select_partners(tree: Any) -> None:
    """Select the other half of each selected zone node."""
    zone_nodes = [node for node in tree.nodes if zone_pairs.zone_role(node) is not None]

    def row(node: Any) -> tuple[int, int]:
        end_uid = getattr(node, zone_pairs.END_UID_PROPERTY) if zone_pairs.zone_role(node) == "begin" else 0
        return getattr(node, zone_pairs.UID_PROPERTY), end_uid

    selected = [row(node) for node in zone_nodes if node.select]
    partners = zone_pairs.orphaned_partners(selected, [row(node) for node in zone_nodes if not node.select])
    for node in zone_nodes:
        if getattr(node, zone_pairs.UID_PROPERTY) in partners:
            node.select = True


CLASSES = (PROSCENIUM_OT_add_zone, PROSCENIUM_OT_delete_nodes)
_keymap_items: list[tuple[Any, Any]] = []


def register() -> None:
    """Register the operators, and bind the delete keys in the node editor."""
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    window_manager = bpy.context.window_manager
    keyconfig = window_manager.keyconfigs.addon if window_manager is not None else None
    if keyconfig is None:  # in background mode
        return
    keymap = keyconfig.keymaps.new(name="Node Editor", space_type="NODE_EDITOR")
    for key, ctrl, reconnect in _DELETE_KEYS:
        item: Any = keymap.keymap_items.new(PROSCENIUM_OT_delete_nodes.bl_idname, key, "PRESS", ctrl=ctrl)
        item.properties.reconnect = reconnect
        _keymap_items.append((keymap, item))


def unregister() -> None:
    """Remove what register() added."""
    for keymap, item in _keymap_items:
        keymap.keymap_items.remove(item)
    _keymap_items.clear()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
