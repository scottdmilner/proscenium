#include "node_contexts.h"

#include <pxr/base/tf/pathUtils.h>
#include <pxr/base/tf/stringUtils.h>
#include <pxr/usd/sdf/attributeSpec.h>

#include "value_types.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

VtValue TreeInputReader::Read(const TfToken& attributeName) const {
  // A link that brings a value: the first one's, traced back through muted nodes.
  const std::vector<OutputRef> sources = graph_.Sources(node_, attributeName);
  if (!sources.empty()) return valueOf_(sources.front());
  const TreeNode& node = tree_.nodes[node_];
  // A linked input whose links bring no value, because each leads to a node that failed, can't run, or is muted with
  // no pass-through, stays empty: a link overrides the authored value and the default.
  const bool linked = node.links.find(attributeName) != node.links.end();
  if (linked) return {};
  // An unlinked input or a property the node authors: its own value.
  if (const SdfAttributeSpecHandle attribute = node.spec->GetAttributes().get(attributeName);
      attribute && attribute->HasDefaultValue()) {
    return attribute->GetDefaultValue();
  }
  // Unauthored, it reads as its definition's default. An attribute no definition has reads as nothing.
  const AttributeDefinition* attributeDefinition =
      node.definition ? node.definition->FindAttribute(attributeName) : nullptr;
  if (attributeDefinition == nullptr) return {};
  // A fixed type's default is its definition's.
  if (attributeDefinition->typeProperty.IsEmpty()) return attributeDefinition->defaultValue;
  // A dynamic type whose type property names no socket type, an error of its own, reads as nothing.
  const SdfValueTypeName socketType = node.SocketType(*attributeDefinition);
  if (!socketType) return {};
  // A dynamic type takes the default value of the type the tree authors it with, such as (0, 0, 0) for a float3. The
  // loader holds the definition's default to that same value (node_definitions.cpp CheckDynamicTypes).
  return TreeValueType(socketType).GetDefaultValue();
}

std::vector<VtValue> TreeInputReader::ReadAll(const TfToken& attributeName) const {
  std::vector<VtValue> values;
  for (const OutputRef& source : graph_.Sources(node_, attributeName)) values.push_back(valueOf_(source));
  return values;
}

bool TreeInputReader::IsAuthored(const TfToken& attributeName) const {
  const SdfAttributeSpecHandle attribute = tree_.nodes[node_].spec->GetAttributes().get(attributeName);
  return attribute && attribute->HasDefaultValue();
}

std::optional<std::string> NodeContext::ExpandPath(const std::string& path, const TfToken& attributeName) const {
  if (TfStringStartsWith(path, "//")) {
    if (baseDirectory_.empty()) {
      ReportError(DiagnosticCode::kMissingBaseDirectory,
                  "\"" + path + "\" is relative to the .blend: save the .blend to give it a directory",
                  AttributePath(attributeName));
      return std::nullopt;
    }
    return TfStringCatPaths(baseDirectory_, path.substr(2));
  }
  // A bare relative path, such as base.usda, isn't warned of: it may be an identifier a custom resolver reads.
  if (TfStringStartsWith(path, "./") || TfStringStartsWith(path, "../") || TfStringStartsWith(path, ".\\") ||
      TfStringStartsWith(path, "..\\")) {
    ReportWarning(
        DiagnosticCode::kWorkingDirectoryPath,
        "\"" + path + "\" resolves against the working directory, not the .blend's: start it with // for that",
        AttributePath(attributeName));
  }
  return path;
}

}  // namespace proscenium
