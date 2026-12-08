// What the cook reports: each problem's severity, its code from a fixed vocabulary (cook_diagnostic_codes.h and each
// node type's <Type>Diagnostics), which Python's DiagnosticCode lists (proscenium_cook.diagnostic_codes), and, where it
// has one, the path it concerns. Problems in the tree are diagnostics, never exceptions, and the rest of the tree still
// cooks (docs/phase3/node-tree.md "Diagnostics").
#pragma once

#include <pxr/pxr.h>
#include <pxr/usd/sdf/path.h>

#include <cstdint>
#include <map>
#include <string>
#include <vector>

#include "cook_diagnostic_codes.h"

namespace proscenium {

enum class Severity : std::uint8_t { kError, kWarning };

const char* SeverityName(Severity severity);  // "error" or "warning"

struct NodeDiagnostic {
  Severity severity = Severity::kError;
  DiagnosticCode code;
  std::string message;
  PXR_NS::SdfPath sourcePath;  // the path in the tree's layer it concerns; empty for none
};

// A cook's diagnostics: the tree's, and each node's, by node ID.
struct CookDiagnostics {
  std::vector<NodeDiagnostic> tree;
  std::map<std::string, std::vector<NodeDiagnostic>> byNode;

  void AddTree(Severity severity, DiagnosticCode code, std::string message, PXR_NS::SdfPath sourcePath = {});
  void AddNode(const std::string& nodeId, Severity severity, DiagnosticCode code, std::string message,
               PXR_NS::SdfPath sourcePath = {});
  [[nodiscard]] bool HasError(const std::string& nodeId) const;  // whether the node has an error so far
};

}  // namespace proscenium
