"""The cook tree's zones in the editor: pairs that survive renames, copies, and deletions.

Expected pairs follow the node zones note's pairing rules (docs/phase3/node-zones.md "Pairing").
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import bpy
from mathutils import Vector
from pxr import Sdf

from proscenium.interface import (
    cook_node_types,
    cook_tree_layer,
    zone_operators,
    zone_pairs,
)
from support.recording_layout import RecordingLayout

if TYPE_CHECKING:
    from types import ModuleType



def _tree() -> Any:
    node_groups: Any = bpy.data.node_groups  # the stubs list only Blender's own tree types
    return node_groups.new("Tree", cook_node_types.TREE_IDNAME)


def _node(tree: Any, type_name: str, name: str) -> Any:
    node = tree.nodes.new(f"ProsceniumCook{type_name}")
    node.name = name
    return node


def _link(tree: Any, from_node: Any, output: str, to_node: Any, input_identifier: str) -> Any:
    from_socket = next(socket for socket in from_node.outputs if socket.identifier == output)
    to_socket = next(socket for socket in to_node.inputs if socket.identifier == input_identifier)
    return tree.links.new(from_socket, to_socket)


def _zone(tree: Any, suffix: str = "") -> tuple[Any, Any]:
    begin, end = zone_operators.add_zone(tree, "NewLayerZoneBegin", Vector((0, 0)), Vector((300, 0)))
    begin.name, end.name = f"Begin{suffix}", f"End{suffix}"
    return begin, end


def _pairs(tree: Any) -> dict[str, str]:
    return {node.name: node.zone_end for node in tree.nodes if zone_pairs.zone_role(node) == "begin"}


# --- Pairing ------------------------------------------------------------------------------------------------------


def test_added_zone_is_paired_linked_and_selected(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    begin, end = _zone(tree)
    assert begin.zone_end == "End"
    assert [(link.from_node, link.to_node) for link in tree.links] == [(begin, end)]
    assert [link.to_socket.identifier for link in tree.links] == ["layer"]  # the end's Editable Layer
    assert begin.select and end.select and tree.nodes.active == begin
    assert begin.location.x < end.location.x


def test_pair_follows_a_rename_into_the_tree_layer(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    begin, end = _zone(tree)
    end.name = "Renamed End"
    assert begin.zone_end == "Renamed End"
    layer = Sdf.Layer.CreateAnonymous()
    cook_tree_layer.write_tree_layer(tree, layer)
    targets = layer.GetPrimAtPath("/Tree/Begin").relationships["zone:end"].targetPathList.explicitItems
    assert list(targets) == [cook_tree_layer.node_prim_path("Renamed End")]


def test_zone_end_names_only_an_end_of_the_begins_kind(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    begin, _ = _zone(tree)
    _node(tree, "CreatePrim", "Create")
    begin.zone_end = "Create"
    assert begin.zone_end == ""
    begin.zone_end = "End"
    assert begin.zone_end == "End"
    begin.zone_end = ""
    assert begin.zone_end_uid == 0


def test_a_begins_end_is_drawn_only_in_the_sidebar(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    begin, _ = _zone(tree)
    on_node, in_sidebar = RecordingLayout(), RecordingLayout()
    begin.draw_buttons(bpy.context, on_node)
    begin.draw_buttons_ext(bpy.context, in_sidebar)
    assert zone_pairs.END_NAME_PROPERTY not in on_node.props
    assert in_sidebar.props == [zone_pairs.END_NAME_PROPERTY, *on_node.props]
    assert in_sidebar.labels == []


def test_an_unpaired_begin_says_so_in_the_sidebar(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    begin, _ = _zone(tree)
    begin.zone_end = ""
    layout = RecordingLayout()
    begin.draw_buttons_ext(bpy.context, layout)
    assert layout.labels == [("Not paired with an end", "ERROR", True)]


def test_each_begin_and_end_has_its_own_uid(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    _zone(tree, " 1")
    _zone(tree, " 2")
    uids = [node.zone_uid for node in tree.nodes]
    assert len(set(uids)) == 4 and 0 not in uids


def test_a_copied_tree_pairs_its_own_copies_before_its_update(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    _zone(tree)
    copy = tree.copy()  # Blender runs the copy's update only when it next handles events
    assert _pairs(copy) == {"Begin": "End"}
    layer = Sdf.Layer.CreateAnonymous()
    cook_tree_layer.write_tree_layer(copy, layer)
    targets = layer.GetPrimAtPath("/Tree/Begin").relationships["zone:end"].targetPathList.explicitItems
    assert list(targets) == [cook_tree_layer.node_prim_path("End")]


def test_a_copied_trees_update_stores_its_pairs(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    _zone(tree)
    copy = tree.copy()
    copy.update()  # Blender's update after a change, which repairs the pairs
    assert _pairs(copy) == {"Begin": "End"}
    assert copy.nodes["Begin"].zone_end_uid == copy.nodes["End"].zone_uid
    assert all(node.zone_copied_from == 0 for node in copy.nodes)


def test_removing_a_begin_removes_its_end(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    begin, _ = _zone(tree)
    _zone(tree, " kept")
    tree.nodes.remove(begin)
    tree.update()
    assert sorted(node.name for node in tree.nodes) == ["Begin kept", "End kept"]


def test_removing_an_end_removes_its_begin(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    _, end = _zone(tree)
    tree.nodes.remove(end)
    tree.update()
    assert len(tree.nodes) == 0


def test_a_removed_partner_leaves_no_record(extension: ModuleType) -> None:
    # The removed partner's own free isn't a deletion to repair: an undo restoring both halves would delete one again.
    del extension
    tree = _tree()
    begin, _ = _zone(tree)
    tree.nodes.remove(begin)
    tree.update()
    assert len(tree.nodes) == 0
    assert zone_pairs._freed_by_tree == {}  # noqa: SLF001 - what a later update would repair


def test_nodes_freed_while_an_undo_step_restores_delete_no_partner(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    begin, _ = _zone(tree)
    zone_pairs.pause_recording()  # what undo_pre, redo_pre, and load_pre do
    tree.nodes.remove(begin)
    tree.update()
    zone_pairs.forget_freed()  # what their post handlers do
    tree.update()
    assert [node.name for node in tree.nodes] == ["End"]


def test_an_undo_step_deletes_no_partner(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    begin, _ = _zone(tree)
    zone_pairs.record_free(begin)  # as an undo step frees the nodes it rebuilds
    zone_pairs.forget_freed()  # what the undo handler does
    tree.update()
    assert _pairs(tree) == {"Begin": "End"}


def test_delete_selects_each_selected_halfs_partner(extension: ModuleType) -> None:
    del extension
    tree = _tree()
    begin, end = _zone(tree)
    other_begin, other_end = _zone(tree, " other")
    for node in tree.nodes:
        node.select = node in (end, other_begin)
    zone_operators.select_partners(tree)
    assert begin.select and other_end.select


def test_copies_pair_only_with_copies_made_with_them() -> None:
    # (uid, end uid, copied from): begin 1 and end 2, copied together as 3 and 4; begin 1 copied alone as 5.
    together = [(1, 2, 0), (2, 0, 0), (3, 2, 1), (4, 0, 2)]
    assert zone_pairs.repaired_partners(together) == {3: 4}
    assert zone_pairs.repaired_partners([(1, 2, 0), (2, 0, 0), (5, 2, 1)]) == {5: 0}
    assert zone_pairs.repaired_partners([(1, 2, 0)]) == {1: 0}  # its end is gone
