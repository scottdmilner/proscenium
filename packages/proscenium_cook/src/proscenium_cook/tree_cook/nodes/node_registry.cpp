#include "node_registry.h"

#include <cstring>

namespace proscenium {

const NodeRegistration* FindNodeRegistration(const char* typeName) {
  for (const NodeRegistration& registration : NodeRegistry()) {
    if (std::strcmp(registration.typeName, typeName) == 0) return &registration;
  }
  return nullptr;
}

}  // namespace proscenium
