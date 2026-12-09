#include "value_types.h"

#include <pxr/base/tf/type.h>
#include <pxr/usd/sdf/assetPath.h>
#include <pxr/usd/sdf/layer.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/schema.h>
#include <pxr/usd/sdf/types.h>

#include <algorithm>
#include <array>
#include <string>
#include <vector>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// The socket types, by their role-less names: the scalar, text, and vector families. Quaternions and matrices join
// with Set Transform, the first node that needs them (docs/plans/cook-module.md step 17).
constexpr std::array kSocketTypeNames{
    "bool",     "uchar",   "int",     "uint",    "int64", "uint64", "half",  "float",  "double",
    "timecode", "string",  "token",   "asset",   "half2", "half3",  "half4", "float2", "float3",
    "float4",   "double2", "double3", "double4", "int2",  "int3",   "int4",
};

}  // namespace

std::vector<std::string> SocketTypeNames() { return {kSocketTypeNames.begin(), kSocketTypeNames.end()}; }

SdfValueTypeName SocketValueType(const TfToken& typeName) {
  const SdfValueTypeName type = SdfSchema::GetInstance().FindType(typeName);
  if (!type || type.IsArray()) return {};
  // The role-less name of the same stored type: float3 for color3f, point3f, and the rest of its roles.
  const SdfValueTypeName socket = SdfSchema::GetInstance().FindType(type.GetType());
  const std::string& name = socket.GetAsToken().GetString();
  const bool carried = std::find(kSocketTypeNames.begin(), kSocketTypeNames.end(), name) != kSocketTypeNames.end();
  return carried ? socket : SdfValueTypeName();
}

SdfValueTypeName TreeValueType(const SdfValueTypeName& socketType) {
  return socketType == SdfValueTypeNames->Asset ? SdfValueTypeNames->String : socketType;
}

VtValue AttributeValue(const VtValue& socketValue, const SdfValueTypeName& attributeType) {
  // An asset socket carries the path as the tree authors it, a string.
  if (attributeType.GetType() == TfType::Find<SdfAssetPath>()) {
    if (socketValue.IsHolding<std::string>()) return VtValue(SdfAssetPath(socketValue.UncheckedGet<std::string>()));
    return {};
  }
  // A link only widens, as LinkProblem allows, so Vt's casts convert without loss.
  return VtValue::CastToTypeid(socketValue, attributeType.GetType().GetTypeid());
}

const VtValue& ValueBlock() {
  static const VtValue block = [] {
    const SdfLayerRefPtr layer = SdfLayer::CreateAnonymous(".usda");
    layer->ImportFromString("#usda 1.0\ndef \"Prim\"\n{\n    custom bool blocked = None\n}\n");
    return layer->GetField(SdfPath("/Prim.blocked"), SdfFieldKeys->Default);
  }();
  return block;
}

}  // namespace proscenium
