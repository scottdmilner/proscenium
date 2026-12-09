#include "node_runner.h"

#include <pxr/base/vt/value.h>

#include "node_definitions.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

void WarnNothingFrom(const TreeNode& node, const TfToken& input, const TreeNode& source, CookDiagnostics& diagnostics) {
  diagnostics.AddNode(
      node.id, Severity::kWarning, DiagnosticCode::kNoUpstreamValue,
      input.GetString() + " gets nothing from \"" + source.id + "\"" + (source.muted ? ", which is muted" : ""),
      node.spec->GetPath().AppendProperty(input));
}

// Reports each Tf error posted since mark as a USD error on the node, and clears them, so an error a node raises
// becomes its diagnostic rather than an exception that would discard the whole cook.
void ReportTfErrors(const TfErrorMark& mark, const TreeNode& node, CookDiagnostics& diagnostics) {
  for (const TfError& error : mark) {
    diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kUsdError, error.GetCommentary());
  }
  mark.Clear();
}

NodeRunner::NodeRunner(const TreeNodes& tree, const NodeGraph& graph, const std::string& baseDirectory,
                       NodeCaches& caches, CookDiagnostics& diagnostics)
    : tree_(tree),
      graph_(graph),
      baseDirectory_(baseDirectory),
      caches_(caches),
      diagnostics_(diagnostics),
      outputs_(tree.nodes.size()),
      valueOf_([this](const OutputRef& ref) {
        const auto found = outputs_[ref.node].find(ref.attributeName);
        return found == outputs_[ref.node].end() ? VtValue() : found->second;
      }) {}

NodeCache& NodeRunner::CacheOf(std::size_t index) {
  const TreeNode& node = tree_.nodes[index];
  return caches_[{node.id, node.typeName}];
}

bool NodeRunner::ReportLinksBringingNothing(std::size_t index) {
  const TreeNode& node = tree_.nodes[index];
  std::map<std::size_t, TfToken> broughtNothing;  // by node index, so in node-ID order
  for (const auto& [input, links] : node.links) {
    const AttributeDefinition* attribute = node.definition->FindAttribute(input);
    if (attribute != nullptr && attribute->kind == SocketKind::kEditableLayer) continue;
    for (const NodeLink& link : links) {
      for (const OutputRef& origin : graph_.LinkOrigins(link)) {
        const TreeNode& source = tree_.nodes[origin.node];
        const bool brings = !source.muted && source.runnable && !valueOf_(origin).IsEmpty();
        if (!brings) broughtNothing.emplace(origin.node, input);
      }
    }
  }
  for (const auto& [sourceIndex, input] : broughtNothing) {
    WarnNothingFrom(node, input, tree_.nodes[sourceIndex], diagnostics_);
  }
  return broughtNothing.empty();
}

}  // namespace proscenium
