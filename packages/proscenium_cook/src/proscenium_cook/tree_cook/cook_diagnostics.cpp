#include "cook_diagnostics.h"

#include <algorithm>
#include <utility>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

const char* SeverityName(Severity severity) { return severity == Severity::kError ? "error" : "warning"; }

void CookDiagnostics::AddTree(Severity severity, DiagnosticCode code, std::string message, SdfPath sourcePath) {
  tree.push_back({severity, code, std::move(message), std::move(sourcePath)});
}

void CookDiagnostics::AddNode(const std::string& nodeId, Severity severity, DiagnosticCode code, std::string message,
                              SdfPath sourcePath) {
  byNode[nodeId].push_back({severity, code, std::move(message), std::move(sourcePath)});
}

bool CookDiagnostics::HasError(const std::string& nodeId) const {
  const auto found = byNode.find(nodeId);
  return found != byNode.end() && std::any_of(found->second.begin(), found->second.end(),
                                              [](const NodeDiagnostic& d) { return d.severity == Severity::kError; });
}

}  // namespace proscenium
