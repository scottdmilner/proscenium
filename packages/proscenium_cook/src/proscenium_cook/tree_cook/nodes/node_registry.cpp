#include "node_registry.h"

#include <cstring>

#include "nodes/layer_from_file_attributes.h"
#include "nodes/prim_attributes.h"

namespace proscenium {

// A code two node types share is a constant of each, which compare equal by name.
static_assert(LayerFromFileDiagnostics::kMissingPath == PrimDiagnostics::kMissingPath);
static_assert(PrimDiagnostics::kMissingPath != DiagnosticCode::kInvalidPrimPath);

const NodeRegistration* FindNodeRegistration(const char* typeName) {
  for (const NodeRegistration& registration : NodeRegistry()) {
    if (std::strcmp(registration.typeName, typeName) == 0) return &registration;
  }
  return nullptr;
}

}  // namespace proscenium
