"""The cook tree's zones in the editor: pairs that survive renames, copies, and deletions, and their outlines.

Expected pairs follow the node zones note's pairing rules (docs/phase3/node-zones.md "Pairing"), and expected outline
members its drawing rule (docs/phase3/node-tree.md "What a zone holds"): the chain, value nodes whose consumers are all
inside, and reroutes whose links all are, never a task. Hull expectations follow from how the rectangles are built.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import bpy
from mathutils import Vector
from pxr import Sdf

from proscenium.interface import (
    cook_node_types,
    cook_tree_layer,
    zone_drawing,
    zone_operators,
    zone_outlines,
    zone_pairs,
)
from support.recording_layout import RecordingLayout

if TYPE_CHECKING:
    from types import ModuleType

Rect = zone_outlines.Rect
Role = zone_outlines.OutlineRole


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
    assert [zone.end_name for zone in zone_drawing.outline_layout(copy).zones] == ["End"]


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


# --- Outlines -----------------------------------------------------------------------------------------------------


def _outlined_tree() -> tuple[Any, dict[str, Any]]:
    """Layer from File -> Begin -> Create -> a reroute -> Set -> End -> Stage Output, a Viewer partway down.

    "Inside" is a Prim only Set uses; "Shared" a Prim that Set and a Create Prim outside the zone both use.
    """
    tree = _tree()
    begin, end = _zone(tree)
    tree.links.clear()
    nodes = {"begin": begin, "end": end}
    for key, type_name, name in (
        ("file", "LayerFromFile", "File"),
        ("create", "CreatePrim", "Create"),
        ("set", "SetAttribute", "Set"),
        ("inside", "Prim", "Inside"),
        ("shared", "Prim", "Shared"),
        ("outside", "CreatePrim", "Outside"),
        ("output", "StageOutput", "Stage Output"),
        ("viewer", "Viewer", "Viewer"),
    ):
        nodes[key] = _node(tree, type_name, name)
    reroute = tree.nodes.new("NodeReroute")
    reroute.name = "Reroute"
    nodes["reroute"] = reroute
    _link(tree, nodes["file"], "layer", begin, "template")
    _link(tree, begin, "layer", nodes["create"], "editableLayer")
    tree.links.new(nodes["create"].outputs["Editable Layer"], reroute.inputs[0])
    tree.links.new(reroute.outputs[0], nodes["set"].inputs["Editable Layer"])
    _link(tree, nodes["set"], "editableLayer", end, "layer")
    _link(tree, end, "layer", nodes["output"], "layer")
    _link(tree, nodes["create"], "editableLayer", nodes["viewer"], "layer")
    _link(tree, nodes["inside"], "prim", nodes["set"], "prims")
    _link(tree, nodes["shared"], "prim", nodes["create"], "parent")
    _link(tree, nodes["shared"], "prim", nodes["outside"], "parent")
    return tree, nodes


def test_outline_takes_the_chain_and_values_used_only_inside(extension: ModuleType) -> None:
    del extension
    tree, _ = _outlined_tree()
    (zone,) = zone_drawing.outline_layout(tree).zones
    assert (zone.begin_name, zone.end_name) == ("Begin", "End")
    assert sorted(zone.member_names) == ["Begin", "Create", "End", "Inside", "Reroute", "Set"]


def test_unpaired_begin_has_no_outline(extension: ModuleType) -> None:
    del extension
    tree, nodes = _outlined_tree()
    assert zone_drawing.outline_layout(tree).zones  # cached
    nodes["begin"].zone_end = ""  # which runs no update of the tree
    assert zone_drawing.outline_layout(tree).zones == []
    nodes["begin"].zone_end = "End"
    assert [zone.end_name for zone in zone_drawing.outline_layout(tree).zones] == ["End"]


def test_two_begins_naming_one_end_have_no_outline() -> None:
    nodes = [
        zone_outlines.OutlineNode("A", Role.BEGIN, "End"),
        zone_outlines.OutlineNode("B", Role.BEGIN, "End"),
        zone_outlines.OutlineNode("End", Role.END),
    ]
    assert zone_outlines.outline_layout(nodes, []).zones == []


def test_layout_is_kept_until_the_graph_changes(extension: ModuleType) -> None:
    del extension
    tree, nodes = _outlined_tree()
    layout = zone_drawing.outline_layout(tree)
    nodes["set"].location = (500, 500)
    tree.update()
    assert zone_drawing.outline_layout(tree) is layout
    tree.links.remove(next(link for link in tree.links if link.from_node == nodes["inside"]))
    tree.update()
    assert "Inside" not in zone_drawing.outline_layout(tree).zones[0].member_names


def test_zone_color_is_its_begins_then_its_ends_then_its_kinds(extension: ModuleType) -> None:
    del extension
    tree, nodes = _outlined_tree()
    zone = zone_drawing.outline_layout(tree).zones[0]
    kind = cook_node_types.ZONE_COLORS["NewLayerZoneBegin"]
    assert zone_drawing.zone_color(tree, zone, {}) == kind
    assert zone_drawing.zone_color(tree, zone, {"End": (0.0, 1.0, 0.0)}) == (0.0, 1.0, 0.0)
    assert zone_drawing.zone_color(tree, zone, {"Begin": (1.0, 0.0, 0.0), "End": (0.0, 1.0, 0.0)}) == (1.0, 0.0, 0.0)
    assert nodes["begin"].use_custom_color  # a zone's nodes start with its kind's color
    assert tuple(round(c, 3) for c in nodes["end"].color) == tuple(round(c, 3) for c in kind)


def _layout(*zones: tuple[str, str, set[str]]) -> zone_outlines.OutlineLayout:
    nodes, links = [], []
    for begin, end, inside in zones:
        nodes += [zone_outlines.OutlineNode(begin, Role.BEGIN, end), zone_outlines.OutlineNode(end, Role.END)]
        chain = [begin, *sorted(inside), end]
        links += [
            zone_outlines.OutlineLink(a, b, is_editable_layer=True) for a, b in zip(chain, chain[1:], strict=False)
        ]
    inner_names = {name for begin, end, _ in zones for name in (begin, end)}
    nodes += [
        zone_outlines.OutlineNode(name, Role.CHAIN)
        for _, _, inside in zones
        for name in inside
        if name not in inner_names
    ]
    return zone_outlines.outline_layout(nodes, links)


def test_hull_cuts_through_the_middle_of_its_begin_and_end() -> None:
    layout = _layout(("B", "E", {"N"}))
    rects = {"B": Rect(0, 0, 100, 50), "N": Rect(200, 0, 300, 50), "E": Rect(400, 0, 500, 50)}
    (hull,) = zone_outlines.zone_hulls(layout, rects, pad=18, nest_pad=14, radius=14).values()
    xs, ys = [x for x, _ in hull], [y for _, y in hull]
    assert abs(min(xs) - 50) < 1e-6 and abs(max(xs) - 450) < 1e-6  # the begin's and end's middles
    assert min(ys) < -17 and max(ys) > 67  # padded past the nodes, give or take the rounding


def test_nested_zone_lies_inside_its_parent() -> None:
    # Outer: B1 -> B2 -> E2 -> E1, with the inner zone B2..E2 on the outer chain.
    layout = _layout(("B1", "E1", {"B2", "E2"}), ("B2", "E2", set()))
    outer, inner = layout.zones
    assert inner.parent is outer and outer.children == [inner]
    assert layout.innermost_zone_by_node_name["B2"] is inner
    rects = {
        "B1": Rect(0, 0, 100, 50),
        "B2": Rect(200, 0, 300, 50),
        "E2": Rect(400, 0, 500, 50),
        "E1": Rect(600, 0, 700, 50),
    }
    hulls = zone_outlines.zone_hulls(layout, rects, pad=18, nest_pad=14, radius=14)
    outer_hull, inner_hull = hulls["B1"], hulls["B2"]
    assert min(x for x, _ in outer_hull) < min(x for x, _ in inner_hull)
    assert max(y for _, y in outer_hull) > max(y for _, y in inner_hull) + 14 - 1e-6
    assert min(y for _, y in outer_hull) < min(y for _, y in inner_hull) - 14 + 1e-6
