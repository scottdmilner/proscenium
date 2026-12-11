"""How a zone's begin and end stay paired through renames, copies, and deletions (docs/phase3/node-zones.md "Pairing").

Each begin and end node holds a uid, from a counter on its tree, and a begin stores its end's uid, as Blender's zone
inputs store their output's identifier. A name won't do: a rename or a duplicate changes it. `zone_end`, the field the
begin draws and the tree layer reads, is the end's name, looked up from the uid, so it follows a rename; setting it
pairs the begin with the end node of that name.

- **Copies:** a copy gets a fresh uid and records the uid it was copied from. The tree's next update pairs a copied
  begin with the copy of its end when both were copied together, as by Shift-D or copy and paste over a whole zone, and
  unpairs it otherwise. A copy onto the clipboard has no tree; its uid stays its original's until it's pasted.
- **Deletions:** deleting either half of a zone deletes the other, as in Geometry Nodes. The delete keys select each
  partner first (zone_operators). A deletion made some other way, such as by the Node menu's Delete or from Python, is
  recorded by the node's `free`, and the tree's next update removes the partner; after Blender's own delete, that
  removal lands in the delete's undo step, so one Ctrl+Z restores both. The partner's own free isn't recorded as a
  deletion.

Nothing is recorded between an undo's, a redo's, or a load's pre and post handlers: those free nodes, and update the
trees, without deleting any.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import bpy

if TYPE_CHECKING:
    from collections.abc import Callable

NEXT_UID_PROPERTY = "next_zone_uid"  # on the tree
UID_PROPERTY = "zone_uid"
END_UID_PROPERTY = "zone_end_uid"  # a begin's
END_NAME_PROPERTY = "zone_end"  # a begin's: its end's name, looked up from its uid
COPIED_FROM_PROPERTY = "zone_copied_from"
ADD_ZONE_OPERATOR = "proscenium.add_zone"

# The begin and end nodes just freed, (uid, end uid; 0 for an end), by their tree's session UID.
_freed_by_tree: dict[int, list[tuple[int, int]]] = {}
_is_restoring = [False]  # between an undo's, a redo's, or a load's pre and post handlers
# Called with a tree whose pairs the End field changed: Blender runs no update of the tree for it.
_pair_change_callbacks: list[Callable[[Any], None]] = []


def add_pair_change_callback(callback: Callable[[Any], None]) -> None:
    """Call callback with the tree each time a begin's End field changes, until remove_pair_change_callback."""
    _pair_change_callbacks.append(callback)


def remove_pair_change_callback(callback: Callable[[Any], None]) -> None:
    """Stop calling callback when a begin's End field changes."""
    _pair_change_callbacks.remove(callback)


def zone_role(node: Any) -> str | None:
    """A zone node's role, "begin" or "end"; None for any other node."""
    definition = getattr(node, "cook_definition", None)
    return definition.zone_role if definition is not None else None


def node_properties(role: str, end_label: str) -> dict[str, Any]:
    """The properties a begin or an end node holds, by name."""
    properties = {
        UID_PROPERTY: bpy.props.IntProperty(name="Zone UID", options={"HIDDEN"}),
        COPIED_FROM_PROPERTY: bpy.props.IntProperty(name="Copied From", options={"HIDDEN"}),
    }
    if role == "begin":
        properties[END_UID_PROPERTY] = bpy.props.IntProperty(name="Zone End UID", options={"HIDDEN"})
        properties[END_NAME_PROPERTY] = bpy.props.StringProperty(
            name="Zone End",
            description=f"The {end_label} node that ends this zone",
            get=_end_name,
            set=_set_end_name,
        )
    return properties


def tree_property() -> Any:
    """The tree's counter, which hands each begin and end its uid."""
    return bpy.props.IntProperty(name="Next Zone UID", default=1, options={"HIDDEN"})


def give_uid(node: Any) -> None:
    """Give a new begin or end node the tree's next uid."""
    tree = node.id_data
    uid = getattr(tree, NEXT_UID_PROPERTY)
    setattr(tree, NEXT_UID_PROPERTY, uid + 1)
    setattr(node, UID_PROPERTY, uid)


def pair(begin: Any, end: Any) -> None:
    """Make end the begin's end."""
    setattr(begin, END_UID_PROPERTY, getattr(end, UID_PROPERTY))


def end_node(begin: Any) -> Any:
    """The end node the begin names, or None.

    A copied begin that the tree's update hasn't repaired yet, as in a tree copied a moment ago, still holds its
    original's end, so its end is that end's copy, as the repair will make it; reading the pair doesn't wait for it.
    """
    uid = getattr(begin, END_UID_PROPERTY)
    if not uid:
        return None
    ends = [node for node in begin.id_data.nodes if zone_role(node) == "end"]
    if getattr(begin, COPIED_FROM_PROPERTY):
        return next((node for node in ends if getattr(node, COPIED_FROM_PROPERTY) == uid), None)
    return next((node for node in ends if _uid(node) == uid), None)


def record_copy(copy: Any, original: Any) -> None:
    """Note what a begin or end was copied from, and give it a uid of its own in its tree."""
    setattr(copy, COPIED_FROM_PROPERTY, _uid(original))
    if copy.id_data is not None:  # None for a copy onto the clipboard
        give_uid(copy)


def record_free(node: Any) -> None:
    """Note a begin or end Blender is deleting, so the tree's next update deletes its partner.

    Nothing is noted while an undo step, a redo, or a file loads: those free nodes, and update the trees, before their
    post handlers run, but delete nothing.
    """
    tree = node.id_data
    if tree is not None and not _is_restoring[0]:
        partner = getattr(node, END_UID_PROPERTY) if zone_role(node) == "begin" else 0
        _freed_by_tree.setdefault(tree.session_uid, []).append((_uid(node), partner))


def repair(tree: Any) -> None:
    """Delete each half whose partner was deleted, then pair copied begins with their ends' copies.

    The tree's update calls it, after every change to the tree.
    """
    freed = _freed_by_tree.pop(tree.session_uid, [])
    zone_nodes = [node for node in tree.nodes if zone_role(node) is not None]
    if freed:
        orphans = orphaned_partners(freed, [(_uid(node), _end_uid(node)) for node in zone_nodes])
        for node in [node for node in zone_nodes if _uid(node) in orphans]:
            tree.nodes.remove(node)
        _freed_by_tree.pop(tree.session_uid, None)  # the removed partners' own frees: their partners are gone
        zone_nodes = [node for node in tree.nodes if zone_role(node) is not None]
    rows = [(_uid(node), _end_uid(node), getattr(node, COPIED_FROM_PROPERTY)) for node in zone_nodes]
    changed = repaired_partners(rows)
    for node in zone_nodes:
        if _uid(node) in changed:
            setattr(node, END_UID_PROPERTY, changed[_uid(node)])
        if getattr(node, COPIED_FROM_PROPERTY):
            setattr(node, COPIED_FROM_PROPERTY, 0)


def pause_recording() -> None:
    """Note no frees until forget_freed: an undo step, a redo, or a load is about to replace the trees' nodes."""
    _is_restoring[0] = True
    _freed_by_tree.clear()


def forget_freed() -> None:
    """Drop the record of freed nodes, and note frees again: a load or an undo frees nodes without deleting them."""
    _freed_by_tree.clear()
    _is_restoring[0] = False


def repaired_partners(nodes: list[tuple[int, int, int]]) -> dict[int, int]:
    """The begins whose end must change after a copy or a deletion, and their new end uids (0: unpaired).

    `nodes` holds `(uid, end uid, copied from)` for every begin and end, where the end uid is 0 for an end, and `copied
    from` the uid of the node a copy was just made from (0 for a node that wasn't). A copy holds its original's end, so
    a copied begin pairs with that end's copy when the end was copied with it, and is unpaired otherwise. A begin whose
    end is gone is unpaired.
    """
    uids = {uid for uid, _, _ in nodes}
    copy_of = {copied_from: uid for uid, _, copied_from in nodes if copied_from}
    changed: dict[int, int] = {}
    for uid, end, copied_from in nodes:
        if not end:
            continue
        new = copy_of.get(end, 0) if copied_from else (end if end in uids else 0)
        if new != end:
            changed[uid] = new
    return changed


def orphaned_partners(deleted: list[tuple[int, int]], nodes: list[tuple[int, int]]) -> set[int]:
    """The uids of the begins and ends to delete because their partner was deleted.

    `deleted` holds `(uid, end uid)` for each begin and end just deleted, and `nodes` the same for each one still in the
    tree, with an end uid of 0 for an end. A deleted begin takes its end with it, and a deleted end takes the begin that
    names it.
    """
    deleted_uids = {uid for uid, _ in deleted}
    deleted_ends = {end for _, end in deleted if end}
    return {
        uid for uid, end in nodes if uid not in deleted_uids and (uid in deleted_ends or (end and end in deleted_uids))
    }


def _uid(node: Any) -> int:
    return getattr(node, UID_PROPERTY)


def _end_uid(node: Any) -> int:
    return getattr(node, END_UID_PROPERTY) if zone_role(node) == "begin" else 0


def _end_name(begin: Any) -> str:
    end = end_node(begin)
    return end.name if end is not None else ""


def _set_end_name(begin: Any, name: str) -> None:
    end = begin.id_data.nodes.get(name)
    is_partner = end is not None and getattr(end, "cook_definition", None) is not None
    is_partner = is_partner and end.cook_definition.type_name == begin.cook_definition.zone_partner
    setattr(begin, END_UID_PROPERTY, _uid(end) if is_partner else 0)
    for callback in _pair_change_callbacks:  # setting a property runs no update of the tree
        callback(begin.id_data)
