"""Which nodes each zone's outline takes, and the outline: a rounded convex hull of their rectangles.

Drawing is the front end's, and the cook doesn't depend on it (docs/phase3/node-tree.md "What a zone holds"). A chain
zone's outline takes:
1. its chain: the nodes reached from its begin along Editable Layer links, up to its end, which it always takes;
2. each value node whose consumers are all in the outline, repeated until no more join, so a value used only inside the
   zone is drawn inside it, but one with consumers in two zones isn't;
3. each reroute whose links all start and end in the outline.
Tasks, such as Layer from File, the Viewer, and the Stage Outputs, are never taken. A zone is nested in another when its
begin and end both lie in that zone's outline.

The hull follows the node zones prototype (docs/phase3/node-zones.md "Drawing"): each node's rectangle is padded, the
convex hull of their corners is taken, and it's rounded by growing it with a circle. As in Geometry Nodes, its sides cut
through the middle of the begin and the end. A zone's hull takes each zone nested in it grown by a margin, so a nested
zone lies inside its parent. Coordinates are the node editor's view space. Nothing here imports bpy.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from enum import Enum

Point = tuple[float, float]

ARC_STEPS = 6  # points per quarter circle where a hull is rounded


class OutlineRole(Enum):
    """What a node can be to an outline."""

    BEGIN = "begin"
    END = "end"
    CHAIN = "chain"  # an authoring node, which a chain passes through
    VALUE = "value"  # a value node, taken when all its consumers are
    REROUTE = "reroute"  # taken when all its links are inside
    OUTSIDE = "outside"  # a task, or anything else, never taken


@dataclass(frozen=True, slots=True)
class OutlineNode:
    """One node, by its name, as outlines see it."""

    name: str
    role: OutlineRole
    end_name: str = ""  # a begin's paired end; "" when unpaired


@dataclass(frozen=True, slots=True)
class OutlineLink:
    """One link between two of the cook's nodes, past reroutes, with the reroutes it passes through."""

    from_name: str
    to_name: str
    is_editable_layer: bool  # from an Editable Layer output into an Editable Layer input
    reroute_names: tuple[str, ...] = ()


@dataclass(slots=True)
class OutlinedZone:
    """A paired begin and end, the nodes its outline takes, and where it nests."""

    begin_name: str
    end_name: str
    member_names: frozenset[str]  # every node its outline takes, its begin, its end, and nested zones' included
    parent: OutlinedZone | None = None
    children: list[OutlinedZone] = field(default_factory=list)

    @property
    def depth(self) -> int:
        """How many zones this one is nested in."""
        return 0 if self.parent is None else self.parent.depth + 1


@dataclass(slots=True)
class OutlineLayout:
    """The outlined zones of one tree."""

    zones: list[OutlinedZone]  # outer zones before the zones nested in them
    innermost_zone_by_node_name: dict[str, OutlinedZone]


@dataclass(frozen=True, slots=True)
class Rect:
    """A node's bounds in view space."""

    left: float
    bottom: float
    right: float
    top: float


def outline_layout(nodes: list[OutlineNode], links: list[OutlineLink]) -> OutlineLayout:
    """Each paired zone's outline nodes, and where the zones nest.

    A begin is paired when its end names an end node that no other begin names; the cook reports the others as
    unpaired-zone, and they're drawn without an outline.
    """
    by_name = {node.name: node for node in nodes}
    claims: dict[str, list[str]] = {}
    for node in nodes:
        end = by_name.get(node.end_name) if node.role is OutlineRole.BEGIN else None
        if end is not None and end.role is OutlineRole.END:
            claims.setdefault(end.name, []).append(node.name)
    zones = [
        OutlinedZone(begins[0], end_name, _members(begins[0], end_name, by_name, links))
        for end_name, begins in claims.items()
        if len(begins) == 1
    ]
    _nest(zones)
    ordered = sorted(zones, key=lambda zone: (zone.depth, zone.begin_name))
    innermost: dict[str, OutlinedZone] = {}
    for zone in ordered:  # inner zones overwrite outer ones
        for name in zone.member_names:
            innermost[name] = zone
    return OutlineLayout(ordered, innermost)


def _members(
    begin_name: str, end_name: str, by_name: dict[str, OutlineNode], links: list[OutlineLink]
) -> frozenset[str]:
    inside = _chain(begin_name, end_name, by_name, links)
    _add_values(inside, by_name, links)
    return frozenset(inside | _inside_reroutes(inside, links))


def _chain(begin_name: str, end_name: str, by_name: dict[str, OutlineNode], links: list[OutlineLink]) -> set[str]:
    """Rule 1: the nodes along Editable Layer links from the begin, never past the end, and the end."""
    chain_roles = (OutlineRole.CHAIN, OutlineRole.BEGIN, OutlineRole.END)
    targets: dict[str, list[str]] = {}
    for link in links:
        target = by_name.get(link.to_name)
        if link.is_editable_layer and target is not None and target.role in chain_roles:
            targets.setdefault(link.from_name, []).append(target.name)
    inside = {begin_name, end_name}
    queue = deque([begin_name])
    while queue:
        for name in targets.get(queue.popleft(), []):
            if name not in inside:
                inside.add(name)
                queue.append(name)
    return inside


def _add_values(inside: set[str], by_name: dict[str, OutlineNode], links: list[OutlineLink]) -> None:
    """Rule 2: a value node joins once every node it feeds is inside; each that joins makes its producers candidates."""
    consumers: dict[str, list[str]] = {}
    producers: dict[str, list[str]] = {}
    for link in links:
        consumers.setdefault(link.from_name, []).append(link.to_name)
        producers.setdefault(link.to_name, []).append(link.from_name)
    queue = deque(inside)
    while queue:
        for name in producers.get(queue.popleft(), []):
            producer = by_name.get(name)
            if producer is None or name in inside or producer.role is not OutlineRole.VALUE:
                continue
            if all(consumer in inside for consumer in consumers[name]):
                inside.add(name)
                queue.append(name)


def _inside_reroutes(inside: set[str], links: list[OutlineLink]) -> set[str]:
    """Rule 3: the reroutes every link through which starts and ends inside."""
    through: dict[str, list[OutlineLink]] = {}
    for link in links:
        for reroute in link.reroute_names:
            through.setdefault(reroute, []).append(link)
    return {
        reroute
        for reroute, reroute_links in through.items()
        if all(link.from_name in inside and link.to_name in inside for link in reroute_links)
    }


def _nest(zones: list[OutlinedZone]) -> None:
    for inner in zones:
        holders = [
            zone
            for zone in zones
            if zone is not inner and {inner.begin_name, inner.end_name} <= zone.member_names - {zone.begin_name}
        ]
        if holders:  # the innermost holder, whose outline is the smallest
            inner.parent = min(holders, key=lambda zone: len(zone.member_names))
            inner.parent.children.append(inner)


def core_node_names(zone: OutlinedZone, layout: OutlineLayout) -> list[str]:
    """The nodes whose rectangles a zone's core takes directly.

    They are its begin and end, the nodes no zone nested in it takes, and the begin and end of each zone nested directly
    in it, whose outer halves lie outside that zone's own hull.
    """
    own = sorted(name for name in zone.member_names if layout.innermost_zone_by_node_name.get(name) is zone)
    return own + [name for child in zone.children for name in (child.begin_name, child.end_name)]


def zone_core(
    zone: OutlinedZone,
    rects: dict[str, Rect],
    core_names: list[str],
    child_cores: list[list[Point]],
    pad: float,
    nest_pad: float,
    radius: float,
) -> list[Point]:
    """A zone's core, or nothing when none of its core nodes has a rectangle.

    The core is the hull of its core nodes' corners, padded by `pad - radius`, and of its nested zones' cores grown by
    `nest_pad`. The zone's hull is its core grown by `radius`, so only hull vertices are rounded. The begin's left side
    and the end's right side are moved to their middles, less `radius`, so the hull's sides cross them there.
    """
    inner_pad = max(pad - radius, 0.0)
    points: list[Point] = []
    for name in core_names:
        rect = rects.get(name)
        if rect is None:
            continue
        middle = (rect.left + rect.right) / 2
        if name == zone.begin_name:
            points += _corners(rect, inner_pad, left=middle + radius)
        elif name == zone.end_name:
            points += _corners(rect, inner_pad, right=middle - radius)
        else:
            points += _corners(rect, inner_pad)
    for core in child_cores:
        points += grown(core, nest_pad)
    return convex_hull(points) if points else []


def zone_hulls(
    layout: OutlineLayout, rects: dict[str, Rect], pad: float, nest_pad: float, radius: float
) -> dict[str, list[Point]]:
    """Each zone's hull, by its begin's name; a zone none of whose nodes has a rectangle has none."""
    cores: dict[str, list[Point]] = {}
    for zone in sorted(layout.zones, key=lambda z: -z.depth):  # nested zones first
        children = [cores[child.begin_name] for child in zone.children if cores.get(child.begin_name)]
        core_names = core_node_names(zone, layout)
        cores[zone.begin_name] = zone_core(zone, rects, core_names, children, pad, nest_pad, radius)
    return {begin: grown(core, radius) for begin, core in cores.items() if core}


def _corners(rect: Rect, pad: float, left: float | None = None, right: float | None = None) -> list[Point]:
    """A rectangle's padded corners; `left` or `right` replaces that side, unpadded."""
    x0 = rect.left - pad if left is None else left
    x1 = rect.right + pad if right is None else right
    return [(x0, rect.bottom - pad), (x1, rect.bottom - pad), (x1, rect.top + pad), (x0, rect.top + pad)]


def grown(polygon: list[Point], radius: float) -> list[Point]:
    """A convex polygon grown by `radius` (its Minkowski sum with a circle), as the hull of arcs at its vertices."""
    if radius <= 0:
        return polygon
    steps = ARC_STEPS * 4
    points = [
        (x + radius * math.cos(2 * math.pi * i / steps), y + radius * math.sin(2 * math.pi * i / steps))
        for x, y in polygon
        for i in range(steps)
    ]
    return convex_hull(points)


def convex_hull(points: list[Point]) -> list[Point]:
    """The convex hull, counter-clockwise, by Andrew's monotone chain."""
    unique = sorted(set(points))
    if len(unique) < 3:
        return unique

    def cross(o: Point, a: Point, b: Point) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[Point] = []
    for p in unique:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[Point] = []
    for p in reversed(unique):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def fan_triangles(hull: list[Point]) -> list[tuple[int, int, int]]:
    """Triangles that fill a convex polygon, as index triples."""
    return [(0, i, i + 1) for i in range(1, len(hull) - 1)]
