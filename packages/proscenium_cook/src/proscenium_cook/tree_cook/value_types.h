// The USD value types a value socket carries (docs/phase3/node-tree.md "Values and USD types"): one socket per stored
// type, such as float3, with a role, such as color3f, chosen only where an attribute is created. A dynamically typed
// value takes the socket of the type its type property names (node_definitions.h).
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/valueTypeName.h>

namespace proscenium {

// The socket type of a USD value type's name, with any role dropped: float3 for color3f, asset for asset. Empty for a
// name that isn't a value type a socket carries: an unknown name, an array, opaque, or a family no node takes yet.
PXR_NS::SdfValueTypeName SocketValueType(const PXR_NS::TfToken& typeName);

// The type a tree authors a socket type's value as: a string for an asset, which keeps the path as typed
// (docs/phase3/node-tree.md "The tree as plain data"), and the socket type itself for any other.
PXR_NS::SdfValueTypeName TreeValueType(const PXR_NS::SdfValueTypeName& socketType);

}  // namespace proscenium
