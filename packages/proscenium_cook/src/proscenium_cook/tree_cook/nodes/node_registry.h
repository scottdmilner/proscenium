// The one list of node types the cook implements, which tools/node_attributes.py generates from the definitions
// (node_list.cpp). Node types don't register themselves through static objects: a static library's linker drops
// translation units nothing references, and their registration with them, so a node would disappear with no error.
// Loading the node definitions checks this list against them (node_definitions.h).
#pragma once

#include <vector>

#include "cook_diagnostics.h"
#include "node_roles.h"

namespace proscenium {

struct NodeRegistration {
  const char* typeName;   // the node type's name, as its definition's class prim names it
  NodeBehavior behavior;  // its role's function
};

// Every node type, by type name (node_list.cpp).
const std::vector<NodeRegistration>& NodeRegistry();

// Every node type's own diagnostic codes, each once (node_list.cpp); the cook's own are kCookDiagnosticCodes.
const std::vector<DiagnosticCode>& NodeDiagnosticCodes();

// The type's registration, or null for a type the registry doesn't hold.
const NodeRegistration* FindNodeRegistration(const char* typeName);

// The Viewer's type name: the cook runs only the one Viewer it's told is active (tree_cook.h).
inline constexpr const char* kViewerType = "Viewer";

}  // namespace proscenium
