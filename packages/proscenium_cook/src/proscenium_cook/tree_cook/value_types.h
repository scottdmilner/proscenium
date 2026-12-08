// The USD value types a value socket carries (docs/phase3/node-tree.md "Values and USD types"): one socket per stored
// type, such as float3, with a role, such as color3f, chosen only where an attribute is created. A dynamically typed
// value takes the socket of the type its type property names (node_definitions.h).
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/value.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/valueTypeName.h>

#include <string>
#include <vector>

namespace proscenium {

// The socket types, by their role-less names, such as float3: the list the type menus and front ends are checked
// against (tests/bpy_free/test_cook_node_definitions.py, tests/blender/test_cook_value_sockets.py).
std::vector<std::string> SocketTypeNames();

// The socket type of a USD value type's name, with any role dropped: float3 for color3f, asset for asset. Empty for a
// name that isn't a value type a socket carries: an unknown name, an array, opaque, or a family no node takes yet.
PXR_NS::SdfValueTypeName SocketValueType(const PXR_NS::TfToken& typeName);

// The type a tree authors a socket type's value as: a string for an asset, which keeps the path as typed
// (docs/phase3/node-tree.md "The tree as plain data"), and the socket type itself for any other.
PXR_NS::SdfValueTypeName TreeValueType(const PXR_NS::SdfValueTypeName& socketType);

// A socket's value, as a link or the tree gives it, as a value of attributeType, whose stored type it shares or widens
// to: an asset's string as an SdfAssetPath, and a half as a float. Empty when it doesn't convert.
PXR_NS::VtValue AttributeValue(const PXR_NS::VtValue& socketValue, const PXR_NS::SdfValueTypeName& attributeType);

// A value block, which an attribute's default holds to block weaker opinions, as USD's own code makes it.
// SdfValueBlock is a header-only type, and the cook's module is built with hidden visibility, so a block the module
// made would carry the module's own type_info, which USD's code doesn't take for a block: Sdf refuses it as a value of
// the wrong type. Sdf's text parser makes this one, inside usd_ms.
const PXR_NS::VtValue& ValueBlock();

}  // namespace proscenium
