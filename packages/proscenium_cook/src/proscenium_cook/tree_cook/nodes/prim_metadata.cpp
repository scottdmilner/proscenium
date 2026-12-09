#include "nodes/prim_metadata.h"

#include <pxr/base/tf/type.h>
#include <pxr/usd/usd/schemaRegistry.h>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

SdfSpecifier SpecifierOf(const TfToken& specifier) {
  if (specifier == "over") return SdfSpecifierOver;
  if (specifier == "class") return SdfSpecifierClass;
  return SdfSpecifierDef;
}

std::optional<PrimTypeProblem> FindPrimTypeProblem(const TfToken& type, const std::string& label) {
  const TfType schema = UsdSchemaRegistry::GetTypeFromSchemaTypeName(type);
  const std::string quoted = label + " \"" + type.GetString() + "\"";
  if (schema.IsUnknown()) return PrimTypeProblem{true, quoted + " names no registered schema"};
  switch (UsdSchemaRegistry::GetSchemaKind(schema)) {
    case UsdSchemaKind::ConcreteTyped:
      return std::nullopt;
    case UsdSchemaKind::AbstractBase:
    case UsdSchemaKind::AbstractTyped:
      return PrimTypeProblem{
          false, quoted + " is an abstract schema, which no prim has as its type; a concrete one derives from it"};
    default:
      return PrimTypeProblem{false,
                             quoted + " is an API schema, which Edit Prim applies; a prim's type is a concrete schema"};
  }
}

}  // namespace proscenium
