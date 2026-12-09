// Value outputs a constant of the type its Type names (docs/phase3/node-tree.md "Value and Convert"). The shared checks
// have held Type to its menu and an authored value to Type's type, and an unauthored one reads as that type's default,
// so the value is ready to pass on as the tree holds it: an asset as its path, a string.
#include "node_contexts.h"
#include "nodes/value_attributes.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

NodeOutputs ComputeValueOutputs(const ValueContext& context) {
  ValueOutputs outputs;
  outputs.value = ReadValueInputs(context.Inputs()).value;
  return WriteValueOutputs(outputs);
}

}  // namespace proscenium
