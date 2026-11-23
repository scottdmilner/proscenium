#include "value_types.h"

#include <pxr/usd/sdf/schema.h>
#include <pxr/usd/sdf/types.h>

#include <algorithm>
#include <array>
#include <string>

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

}  // namespace proscenium
