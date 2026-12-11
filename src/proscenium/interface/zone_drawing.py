"""Zone outlines in the node editor: a rounded hull around each zone of a cook tree, drawn under its nodes.

What each outline takes and its shape are zone_outlines'. A `PRE_VIEW` draw handler fills and outlines each zone in the
editor's view space, over the grid and under the nodes, outer zones first; the outline is thicker while the zone's begin
or end is selected. A zone takes its begin's custom color, else its end's, else its kind's, which its nodes start with,
so recoloring a begin in the sidebar recolors its zone (docs/phase3/node-zones.md "Drawing").

A node's rectangle is `location_absolute`, times the UI scale, for its top-left corner, and `dimensions`, already in
view units, for its size. `dimensions` is the size from the node's last draw: 0 before its first and after an undo, so
each node's last size is kept by name, and a frame behind after a node changes size, so a `POST_VIEW` handler redraws,
from a timer, when the sizes the fill used are out of date. A redraw tagged during the draw itself doesn't happen.

Two caches keep a draw cheap, both runtime state, dropped when a file loads or an undo step is restored: each tree's
outline layout, kept until its update finds its nodes, pairs, or links changed, since moving a node also runs it, or
until a begin's End field changes, which runs no update of the tree; and each zone's hull and GPU batches, remade only
when a rectangle it takes changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

import bpy

from . import cook_node_types, zone_outlines, zone_pairs

PAD = 18.0  # view units, before the UI scale, around each node
NEST_PAD = 14.0  # more, per nested zone
RADIUS = 14.0
OUTLINE_WIDTH = 1.5  # pixels, before the UI scale
FILL_ALPHA = 0.3
OUTLINE_LIGHTEN = 0.35  # how far the outline goes from the zone's color toward white
_GRAY = (0.5, 0.5, 0.5)

Color = tuple[float, float, float]
_GraphSignature = tuple[tuple[zone_outlines.OutlineNode, ...], tuple[zone_outlines.OutlineLink, ...]]


@dataclass(frozen=True, slots=True)
class _CachedOutlineLayout:
    """A tree's outline layout, and the graph it was worked out from."""

    graph: _GraphSignature
    layout: zone_outlines.OutlineLayout


@dataclass(slots=True)
class _DrawnZone:
    """One zone's core and batches, and the rectangles they were made from."""

    geometry_cache_key: tuple[Any, ...]  # its core nodes' rectangles, and its nested zones' keys
    core_points: list[zone_outlines.Point]
    gpu_batches: tuple[Any, Any] | None  # fill and outline; None for too few points to draw


@dataclass(slots=True)
class _TreeDrawing:
    """A tree's zones as last drawn."""

    layout: zone_outlines.OutlineLayout
    ui_scale: float
    rects: dict[str, zone_outlines.Rect]
    zones: dict[str, _DrawnZone]  # by begin name


class _ZoneDrawingState:
    """The runtime caches, by tree session UID, and the registered handlers."""

    layouts: ClassVar[dict[int, _CachedOutlineLayout]] = {}
    drawings: ClassVar[dict[int, _TreeDrawing]] = {}
    # Each node's last size by tree then node name: undo rebuilds nodes, whose `dimensions` read 0 until they draw.
    sizes_by_tree: ClassVar[dict[int, dict[str, tuple[float, float]]]] = {}
    redraw_pending: ClassVar[bool] = False
    draw_handlers: ClassVar[list[Any]] = []


def graph(tree: Any) -> _GraphSignature:
    """The tree's nodes and links as outlines see them; links between the cook's nodes only, past reroutes."""
    nodes = []
    for node in tree.nodes:
        role = _outline_role(node)
        end_name = getattr(node, zone_pairs.END_NAME_PROPERTY) if role is zone_outlines.OutlineRole.BEGIN else ""
        nodes.append(zone_outlines.OutlineNode(node.name, role, end_name))
    links = []
    for link in tree.links:
        if link.is_muted or not isinstance(link.to_node, cook_node_types.CookNode):
            continue
        to_kind = getattr(link.to_socket, "socket_kind", None)
        for from_node, output, reroutes in _origins(link.from_node, link.from_socket, ()):
            if isinstance(from_node, cook_node_types.CookNode):
                is_editable = to_kind == "EditableLayer" and getattr(output, "socket_kind", None) == "EditableLayer"
                links.append(zone_outlines.OutlineLink(from_node.name, link.to_node.name, is_editable, reroutes))
    return tuple(nodes), tuple(links)


def outline_layout(tree: Any) -> zone_outlines.OutlineLayout:
    """The tree's outlined zones, worked out again only after its nodes, pairs, or links change."""
    cached = _ZoneDrawingState.layouts.get(tree.session_uid)
    if cached is None:
        current = graph(tree)
        cached = _CachedOutlineLayout(current, zone_outlines.outline_layout(list(current[0]), list(current[1])))
        _ZoneDrawingState.layouts[tree.session_uid] = cached
    return cached.layout


def tree_updated(tree: Any) -> None:
    """Drop the tree's outline layout if its graph changed; the tree's update calls it."""
    cached = _ZoneDrawingState.layouts.get(tree.session_uid)
    if cached is not None and cached.graph != graph(tree):
        del _ZoneDrawingState.layouts[tree.session_uid]


def pairs_changed(tree: Any) -> None:
    """Drop the tree's outline layout, and redraw: a begin's End field changed, which runs no update of the tree."""
    _ZoneDrawingState.layouts.pop(tree.session_uid, None)
    _redraw_node_editors()


def forget_drawings(*, sizes: bool = False) -> None:
    """Drop the layouts and batches, as after an undo; with sizes, the nodes' last sizes too, as after a load."""
    _ZoneDrawingState.layouts.clear()
    _ZoneDrawingState.drawings.clear()
    if sizes:
        _ZoneDrawingState.sizes_by_tree.clear()


def node_rects(tree: Any) -> tuple[dict[str, zone_outlines.Rect], set[str], dict[str, Color]]:
    """Each node's bounds in view space, the selected nodes' names, and each custom color, by node name.

    A node whose `dimensions` read 0 takes the last size it had, and a node never drawn has no rectangle.
    """
    scale = _ui_scale()
    sizes = _ZoneDrawingState.sizes_by_tree.setdefault(tree.session_uid, {})
    rects: dict[str, zone_outlines.Rect] = {}
    selected: set[str] = set()
    colors: dict[str, Color] = {}
    for node in tree.nodes:
        if node.bl_idname == "NodeFrame":
            continue
        width, height = node.dimensions
        if width and height:
            sizes[node.name] = (width, height)
        elif node.name in sizes:
            width, height = sizes[node.name]
        else:
            continue
        x, y = node.location_absolute
        if node.bl_idname == "NodeReroute":  # placed by its middle
            left, top = x * scale - width / 2, y * scale + height / 2
        else:
            left, top = x * scale, y * scale
        rects[node.name] = zone_outlines.Rect(left, top - height, left + width, top)
        if node.select:
            selected.add(node.name)
        if node.use_custom_color:
            red, green, blue = node.color
            colors[node.name] = (red, green, blue)
    return rects, selected, colors


def zone_color(tree: Any, zone: zone_outlines.OutlinedZone, colors: dict[str, Color]) -> Color:
    """A zone's color: its begin's custom color, else its end's, else its kind's."""
    begin = tree.nodes.get(zone.begin_name)
    kind_color = cook_node_types.ZONE_COLORS.get(begin.cook_definition.type_name) if begin is not None else None
    return colors.get(zone.begin_name) or colors.get(zone.end_name) or kind_color or _GRAY


def _tree_drawing(tree: Any, rects: dict[str, zone_outlines.Rect]) -> _TreeDrawing:
    """The tree's drawing, remaking only the zones whose rectangles changed, so a drag remakes the zones it moves."""
    layout, scale = outline_layout(tree), _ui_scale()
    drawing = _ZoneDrawingState.drawings.get(tree.session_uid)
    if drawing is not None and drawing.layout is layout and drawing.ui_scale == scale:
        if drawing.rects == rects:
            return drawing
    else:
        drawing = _TreeDrawing(layout, scale, {}, {})
    zones: dict[str, _DrawnZone] = {}
    for zone in sorted(layout.zones, key=lambda z: -z.depth):  # nested zones first
        core_names = zone_outlines.core_node_names(zone, layout)
        children = [zones[child.begin_name] for child in zone.children]
        key = (tuple(rects.get(name) for name in core_names), tuple(child.geometry_cache_key for child in children))
        kept = drawing.zones.get(zone.begin_name)
        if kept is not None and kept.geometry_cache_key == key:
            zones[zone.begin_name] = kept
            continue
        core = zone_outlines.zone_core(
            zone,
            rects,
            core_names,
            [child.core_points for child in children if child.core_points],
            PAD * scale,
            NEST_PAD * scale,
            RADIUS * scale,
        )
        hull = zone_outlines.grown(core, RADIUS * scale) if core else []
        zones[zone.begin_name] = _DrawnZone(key, core, _zone_batches(hull))
    drawing.rects, drawing.zones = rects, zones
    _ZoneDrawingState.drawings[tree.session_uid] = drawing
    return drawing


def _zone_batches(hull: list[zone_outlines.Point]) -> tuple[Any, Any] | None:
    if len(hull) < 3:
        return None
    from gpu_extras.batch import batch_for_shader  # noqa: PLC0415 - only where a window draws

    triangles = zone_outlines.fan_triangles(hull)
    fill = batch_for_shader(_shader("UNIFORM_COLOR"), "TRIS", {"pos": hull}, indices=triangles)
    outline = batch_for_shader(_shader("POLYLINE_UNIFORM_COLOR"), "LINE_STRIP", {"pos": [*hull, hull[0]]})
    return fill, outline


def _shader(name: str) -> Any:
    import gpu  # noqa: PLC0415 - only where a window draws

    return gpu.shader.from_builtin(name)


def _ui_scale() -> float:
    preferences: Any = bpy.context.preferences  # never None in a running Blender
    return preferences.system.ui_scale


def _cook_tree_in_context() -> Any:
    space: Any = bpy.context.space_data
    tree = getattr(space, "edit_tree", None)
    return tree if tree is not None and tree.bl_idname == cook_node_types.TREE_IDNAME else None


def _draw_zones() -> None:
    tree = _cook_tree_in_context()
    if tree is None:
        return
    import gpu  # noqa: PLC0415 - only where a window draws

    rects, selected, colors = node_rects(tree)
    drawing = _tree_drawing(tree, rects)
    scale = _ui_scale()
    region: Any = bpy.context.region
    fill, line = _shader("UNIFORM_COLOR"), _shader("POLYLINE_UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    for zone in drawing.layout.zones:  # outer zones first, so nested ones draw over them
        batches = drawing.zones[zone.begin_name].gpu_batches
        if batches is None:
            continue
        fill_batch, outline_batch = batches
        color = zone_color(tree, zone, colors)
        fill.uniform_float("color", (*color, FILL_ALPHA))
        fill_batch.draw(fill)
        highlighted = zone.begin_name in selected or zone.end_name in selected
        line.uniform_float("viewportSize", (region.width, region.height))
        line.uniform_float("lineWidth", OUTLINE_WIDTH * scale * (2.0 if highlighted else 1.0))
        line.uniform_float("color", (*_lighter(color, OUTLINE_LIGHTEN), 0.9 if highlighted else 0.6))
        outline_batch.draw(line)
    gpu.state.blend_set("NONE")


def _lighter(color: Color, amount: float) -> Color:
    red, green, blue = (channel + (1.0 - channel) * amount for channel in color)
    return red, green, blue


def _check_sizes() -> None:
    # After the nodes draw, their sizes are current; if the fill used others, draw once more.
    tree = _cook_tree_in_context()
    if tree is None or _ZoneDrawingState.redraw_pending:
        return
    drawing = _ZoneDrawingState.drawings.get(tree.session_uid)
    if drawing is not None and drawing.rects != node_rects(tree)[0]:
        _ZoneDrawingState.redraw_pending = True
        bpy.app.timers.register(_redraw_node_editors, first_interval=0.0)


def _redraw_node_editors() -> None:
    _ZoneDrawingState.redraw_pending = False
    window_manager = bpy.context.window_manager
    if window_manager is None:
        return
    for window in window_manager.windows:
        for area in window.screen.areas:
            if area.type == "NODE_EDITOR":
                area.tag_redraw()


def _outline_role(node: Any) -> zone_outlines.OutlineRole:
    if node.bl_idname == "NodeReroute":
        return zone_outlines.OutlineRole.REROUTE
    if not isinstance(node, cook_node_types.CookNode):
        return zone_outlines.OutlineRole.OUTSIDE
    definition: cook_node_types.CookNodeDefinition = node.cook_definition
    if definition.zone_role == "begin":
        return zone_outlines.OutlineRole.BEGIN
    if definition.zone_role == "end":
        return zone_outlines.OutlineRole.END
    roles = {"authoring": zone_outlines.OutlineRole.CHAIN, "value": zone_outlines.OutlineRole.VALUE}
    return roles.get(definition.role, zone_outlines.OutlineRole.OUTSIDE)


def _origins(node: Any, socket: Any, reroutes: tuple[str, ...]) -> list[tuple[Any, Any, tuple[str, ...]]]:
    """(node, output, reroutes passed) where a link starts, past reroutes; a muted link before a reroute brings none."""
    if node.bl_idname != "NodeReroute":
        return [(node, socket, reroutes)]
    if node.name in reroutes:  # a cycle of reroutes brings nothing
        return []
    origins = []
    for link in node.inputs[0].links:
        if not link.is_muted:
            origins += _origins(link.from_node, link.from_socket, (*reroutes, node.name))
    return origins


def register() -> None:
    """Add the draw handlers, and follow the trees' updates."""
    space = bpy.types.SpaceNodeEditor
    _ZoneDrawingState.draw_handlers = [
        space.draw_handler_add(_draw_zones, (), "WINDOW", "PRE_VIEW"),
        space.draw_handler_add(_check_sizes, (), "WINDOW", "POST_VIEW"),
    ]
    cook_node_types.add_tree_update_callback(tree_updated)
    zone_pairs.add_pair_change_callback(pairs_changed)


def unregister() -> None:
    """Remove what register() added, and the batches, which Blender would report as unfreed at quit."""
    cook_node_types.remove_tree_update_callback(tree_updated)
    zone_pairs.remove_pair_change_callback(pairs_changed)
    for handler in _ZoneDrawingState.draw_handlers:
        bpy.types.SpaceNodeEditor.draw_handler_remove(handler, "WINDOW")
    _ZoneDrawingState.draw_handlers = []
    if bpy.app.timers.is_registered(_redraw_node_editors):
        bpy.app.timers.unregister(_redraw_node_editors)
    _ZoneDrawingState.redraw_pending = False
    forget_drawings(sizes=True)
