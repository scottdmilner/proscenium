"""The editor's value sockets and properties for USD value types, and the dynamic values that follow their node's Type.

A value input or output is one of Blender's own sockets: the closest that holds its stored type, whatever its role
(docs/phase3/node-tree.md "Values and USD types"). An int is an Int socket, an unsigned one an unsigned Int socket, a
half, float, double, or timecode a Float socket, text a String socket, and a vector of floats or ints the vector socket
of its size. An int4 has no Blender socket, so it's the unsupported socket, which takes links but no value.

A dynamically typed value follows the token its node's type property names, such as Value's Type. Its socket is
replaced by one of the new type's when Type changes, at the same place and with its links, which the cook then checks
as any other's. A dynamic property holds a value per Blender socket type, each a hidden `prop_<name>__<socket>` node
property, and the editor draws the one Type names, so a node keeps its value for each type it has been. The tree layer
authors a dynamic value with the type the cook gives for Type's (proscenium_cook.tree_value_type), an asset as a
string, and leaves it out while it's that type's default, as the cook reads an unauthored one; the cook's loader holds
a definition's default to its type's default value. A value Blender holds past its USD type's range, a uchar's or a
half's, is clamped to it before the tree is written (clamped).
"""

from __future__ import annotations

from typing import Any, Protocol

import bpy
from pxr import Gf, Sdf

import proscenium_cook


class CookAttribute(Protocol):
    """What this module reads of a node definition's attribute (cook_node_types.CookAttribute)."""

    @property
    def namespace(self) -> str:
        """inputs, outputs, or props."""
        ...

    @property
    def base_name(self) -> str:
        """The name without its namespace."""
        ...

    @property
    def doc(self) -> str:
        """The definition's doc."""
        ...

    @property
    def label(self) -> str:
        """The name the editor shows."""
        ...

    @property
    def property_name(self) -> str:
        """The node property that holds a props: attribute's value."""
        ...


# Blender's socket for each type a tree authors a value as (proscenium_cook.tree_value_type): an asset's is a string.
_SOCKETS = {
    "bool": "NodeSocketBool",
    "uchar": "NodeSocketIntUnsigned",
    "int": "NodeSocketInt",
    "uint": "NodeSocketIntUnsigned",
    "int64": "NodeSocketInt",
    "uint64": "NodeSocketIntUnsigned",
    "half": "NodeSocketFloat",
    "float": "NodeSocketFloat",
    "double": "NodeSocketFloat",
    "timecode": "NodeSocketFloat",
    "string": "NodeSocketString",
    "token": "NodeSocketString",
    "half2": "NodeSocketVector2D",
    "float2": "NodeSocketVector2D",
    "double2": "NodeSocketVector2D",
    "half3": "NodeSocketVector",
    "float3": "NodeSocketVector",
    "double3": "NodeSocketVector",
    "half4": "NodeSocketVector4D",
    "float4": "NodeSocketVector4D",
    "double4": "NodeSocketVector4D",
    "int2": "NodeSocketIntVector2D",
    "int3": "NodeSocketIntVector3D",
}

# The node property that holds a dynamic property's value while its socket type is each of Blender's, with its size.
_HOLDERS = {
    "NodeSocketBool": ("bool", 0),
    "NodeSocketInt": ("int", 0),
    "NodeSocketIntUnsigned": ("int_unsigned", 0),
    "NodeSocketFloat": ("float", 0),
    "NodeSocketString": ("string", 0),
    "NodeSocketVector2D": ("vector2", 2),
    "NodeSocketVector": ("vector3", 3),
    "NodeSocketVector4D": ("vector4", 4),
    "NodeSocketIntVector2D": ("int_vector2", 2),
    "NodeSocketIntVector3D": ("int_vector3", 3),
}

# The range of each type a Blender socket or property can exceed, by its C++ type, a scalar's or a vector's: Blender
# holds a 32-bit int or float, so only a uchar and a half can be out of their range. A half's is its largest finite
# value, so a value past it doesn't become inf.
_HALF_RANGE = (-65504.0, 65504.0)
_RANGES = {
    "unsigned char": (0, 255),
    "GfHalf": _HALF_RANGE,
    "GfVec2h": _HALF_RANGE,
    "GfVec3h": _HALF_RANGE,
    "GfVec4h": _HALF_RANGE,
}

# Gf's vector types, which the editor holds as tuples.
_VECTORS = tuple(getattr(Gf, f"Vec{size}{scalar}") for size in (2, 3, 4) for scalar in "dfhi")


def tree_type(type_name: str) -> Sdf.ValueTypeName | None:
    """The type the tree authors a value of a USD value type as, any role; None for one no socket carries."""
    authored = proscenium_cook.tree_value_type(type_name)
    if authored is None:
        return None
    return Sdf.ValueTypeNames.Find(authored)  # ty: ignore[too-many-positional-arguments] - the stubs drop its name


def socket_idname(type_name: str) -> str | None:
    """Blender's socket for a value of a USD value type, any role; None for one it has no socket for."""
    authored = proscenium_cook.tree_value_type(type_name)
    return None if authored is None else _SOCKETS.get(authored)


def holder_name(attribute: CookAttribute, idname: str) -> str | None:
    """The node property holding a dynamic property's value while its socket is idname; None for none."""
    holder = _HOLDERS.get(idname)
    return None if holder is None else f"{attribute.property_name}__{holder[0]}"


def holder_properties(attribute: CookAttribute) -> dict[str, Any]:
    """A dynamic property's node properties, one per Blender socket type, each starting at its type's default."""
    properties: dict[str, Any] = {}
    for idname, (suffix, size) in _HOLDERS.items():
        common: dict[str, Any] = {"name": attribute.label, "description": attribute.doc, "options": {"HIDDEN"}}
        if idname == "NodeSocketIntUnsigned":
            common["min"] = 0
        properties[f"{attribute.property_name}__{suffix}"] = _holder(idname, size, common)
    return properties


def plain(value: Any) -> Any:
    """A USD value as the editor holds it: a vector as a tuple, a timecode as a float, an asset as its path."""
    if isinstance(value, Sdf.TimeCode):
        return float(value.GetValue())
    if isinstance(value, Sdf.AssetPath):
        return value.path
    if isinstance(value, _VECTORS):
        return tuple(value)
    return value


def clamped(type_name: str, value: Any) -> Any:
    """value, as the editor holds it, clamped to the range of the type the tree authors type_name as.

    A vector is clamped in each component, and returned as a tuple. Sdf refuses a uchar out of its range, and makes a
    half past its range inf, so the editor clamps them as Blender clamps a property to its hard range.
    """
    authored = tree_type(type_name)
    limits = None if authored is None else _RANGES.get(authored.cppTypeName)
    if limits is None:
        return value
    low, high = limits
    if isinstance(value, int | float):
        return min(max(value, low), high)
    return tuple(min(max(component, low), high) for component in value)


def type_default(type_name: str) -> Any:
    """What the cook reads for an unauthored dynamic value of type_name, as the editor holds it: its type's default."""
    authored = tree_type(type_name)
    return None if authored is None else plain(authored.defaultValue)


def carry_value(socket: Any, from_type: str, to_type: str, value: Any) -> bool:
    """Give socket, a dynamic input's socket for to_type, value, which it held for from_type, where to_type holds it.

    A value carries over unchanged or not at all: a number to a number socket, or a vector to one of its size, that
    reads back as value and within to_type's range, such as 5 into a double, or 2.0 into an int; not 2.5 into an int,
    a negative into a uint, or a string into a number. A value at from_type's default carries as to_type's default.
    False when value doesn't carry, and socket is left at to_type's default, which differs from what the user set.
    """
    if value == type_default(from_type):
        return True
    default = type_default(to_type)
    converted = _converted(value, socket_value(socket))
    if converted is not None:
        try:
            socket.default_value = converted
        except (TypeError, ValueError, OverflowError):
            pass
        else:
            held = socket_value(socket)
            if held == value and clamped(to_type, held) == held:
                return True
    if default is not None:
        socket.default_value = default
    return False


def socket_value(socket: Any) -> Any:
    """A Blender socket's value, a vector's as a tuple."""
    value = socket.default_value
    return value if isinstance(value, str) or not hasattr(value, "__len__") else tuple(value)


def _converted(value: Any, like: Any) -> Any:
    """The value as the kind of like, a socket's value, where that changes no number; None where it doesn't convert."""
    if isinstance(value, tuple) and isinstance(like, tuple):
        if len(value) != len(like):
            return None
        components = tuple(_converted(component, part) for component, part in zip(value, like, strict=True))
        return None if None in components else components
    if isinstance(value, bool) or isinstance(like, bool) or not isinstance(value, int | float):
        return value if type(value) is type(like) else None
    if isinstance(like, int):
        return int(value) if float(value).is_integer() else None
    return float(value) if isinstance(like, float) else None


def replace_socket(node: Any, attribute: CookAttribute, idname: str, default: Any) -> None:
    """Replace a dynamic input's or output's socket with one of idname, in place, keeping its links, muted or not."""
    sockets = node.inputs if attribute.namespace == "inputs" else node.outputs
    index, old = next(
        ((i, socket) for i, socket in enumerate(sockets) if socket.identifier == attribute.base_name), (-1, None)
    )
    if old is None or old.bl_idname == idname:
        return
    tree = node.id_data
    if attribute.namespace == "inputs":
        ends = [(link.from_socket, link.is_muted) for link in old.links]
    else:
        ends = [(link.to_socket, link.is_muted) for link in old.links]
    sockets.remove(old)
    socket = sockets.new(idname, attribute.label, identifier=attribute.base_name)
    sockets.move(len(sockets) - 1, index)
    if default is not None and hasattr(socket, "default_value"):
        socket.default_value = default
    for end, muted in ends:
        link = tree.links.new(end, socket) if attribute.namespace == "inputs" else tree.links.new(socket, end)
        link.is_muted = muted  # a new link is live, and a muted one is left out of the cook


def _holder(idname: str, size: int, common: dict[str, Any]) -> Any:
    if idname == "NodeSocketBool":
        return bpy.props.BoolProperty(**common)
    if idname in ("NodeSocketInt", "NodeSocketIntUnsigned"):
        return bpy.props.IntProperty(**common)
    if idname == "NodeSocketFloat":
        return bpy.props.FloatProperty(**common)
    if idname == "NodeSocketString":
        return bpy.props.StringProperty(**common)
    if idname.startswith("NodeSocketIntVector"):
        return bpy.props.IntVectorProperty(size=size, **common)
    return bpy.props.FloatVectorProperty(size=size, **common)
