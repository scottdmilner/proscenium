"""The editor's value sockets and properties for USD value types, and the dynamic values that follow their node's Type.

A value input or output is one of Blender's own sockets: the closest that holds its stored type, whatever its role
(docs/phase3/node-tree.md "Values and USD types"). An int is an Int socket, an unsigned one an unsigned Int socket, a
half, float, double, or timecode a Float socket, text a String socket, and a vector of floats or ints the vector socket
of its size. An int4 has no Blender socket, so it's the unsupported socket, which takes links but no value.

A dynamically typed value follows the token its node's type property names, such as Value's Type. Its socket is
replaced by one of the new type's when Type changes, at the same place and with its links, which the cook then checks
as any other's. A dynamic property holds a value per Blender socket type, each a hidden `prop_<name>__<socket>` node
property, and the editor draws the one Type names, so a node keeps its value for each type it has been. The tree layer
authors a dynamic value with the type the tree authors for Type's, an asset as a string, and leaves it out while it's
that type's default: the definition's while Type names the definition's type, as the cook reads an unauthored one.
"""

from __future__ import annotations

from typing import Any, Protocol

import bpy
from pxr import Gf, Sdf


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
    def default(self) -> Any:
        """The definition's default."""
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


# Blender's socket for each socket type, by its role-less name (the cook's value sockets, value_types.h).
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
    "asset": "NodeSocketString",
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

# Gf's vector types, which the editor holds as tuples.
_VECTORS = tuple(getattr(Gf, f"Vec{size}{scalar}") for size in (2, 3, 4) for scalar in "dfhi")

_TYPE_NAMES = [
    value
    for value in (getattr(Sdf.ValueTypeNames, name) for name in dir(Sdf.ValueTypeNames))
    if isinstance(value, Sdf.ValueTypeName)
]


def stored_type(type_name: str) -> Sdf.ValueTypeName | None:
    """The role-less type of a USD value type's name, such as float3 for color3f; None for an array or no type."""
    named = Sdf.ValueTypeNames.Find(type_name)  # ty: ignore[too-many-positional-arguments] - the stubs drop its name
    if not named or named.isArray:
        return None
    return next((value for value in _TYPE_NAMES if value.type == named.type and not value.role), None)


def socket_idname(type_name: str) -> str | None:
    """Blender's socket for a value of a USD value type, any role; None for one it has no socket for."""
    stored = stored_type(type_name)
    return None if stored is None else _SOCKETS.get(str(stored))


def tree_type(type_name: str) -> Sdf.ValueTypeName | None:
    """The type the tree authors a value of a USD value type with: its stored type, an asset as a string."""
    stored = stored_type(type_name)
    if stored is None:
        return None
    return Sdf.ValueTypeNames.String if stored == Sdf.ValueTypeNames.Asset else stored


def holder_name(attribute: CookAttribute, idname: str) -> str | None:
    """The node property holding a dynamic property's value while its socket is idname; None for none."""
    holder = _HOLDERS.get(idname)
    return None if holder is None else f"{attribute.property_name}__{holder[0]}"


def holder_properties(attribute: CookAttribute, definition_type: str) -> dict[str, Any]:
    """A dynamic property's node properties, one per Blender socket type, each starting at its type's default.

    The definition's own type's starts at the definition's default.
    """
    definition_socket = socket_idname(definition_type)
    properties: dict[str, Any] = {}
    for idname, (suffix, size) in _HOLDERS.items():
        common: dict[str, Any] = {"name": attribute.label, "description": attribute.doc, "options": {"HIDDEN"}}
        if idname == definition_socket and attribute.default is not None:
            common["default"] = plain(attribute.default)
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


def type_default(attribute: CookAttribute, type_name: str, definition_type: str) -> Any:
    """What the cook reads for an unauthored dynamic value of type_name, as the editor holds it.

    The definition's default while type_name is the definition's type, and that type's own default otherwise.
    """
    if stored_type(type_name) == stored_type(definition_type):
        return plain(attribute.default)
    authored = tree_type(type_name)
    return None if authored is None else plain(authored.defaultValue)


def replace_socket(node: Any, attribute: CookAttribute, idname: str, default: Any) -> None:
    """Replace a dynamic input's or output's socket with one of idname, at its place, keeping its links."""
    sockets = node.inputs if attribute.namespace == "inputs" else node.outputs
    index, old = next(
        ((i, socket) for i, socket in enumerate(sockets) if socket.identifier == attribute.base_name), (-1, None)
    )
    if old is None or old.bl_idname == idname:
        return
    tree = node.id_data
    if attribute.namespace == "inputs":
        ends = [link.from_socket for link in old.links]
    else:
        ends = [link.to_socket for link in old.links]
    sockets.remove(old)
    socket = sockets.new(idname, attribute.label, identifier=attribute.base_name)
    sockets.move(len(sockets) - 1, index)
    if default is not None and hasattr(socket, "default_value"):
        socket.default_value = default
    for end in ends:
        if attribute.namespace == "inputs":
            tree.links.new(end, socket)
        else:
            tree.links.new(socket, end)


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
