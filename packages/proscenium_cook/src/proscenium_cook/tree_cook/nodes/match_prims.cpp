// Match Prims outputs a path expression (docs/phase3/node-tree.md "Match Prims"). The shared checks have refused one
// that doesn't parse, is relative, or refers to another expression, so the node can't run with one; the expression is
// matched against a stage at the node that uses it, which warns when it matches nothing.
#include <pxr/base/tf/token.h>

#include "node_contexts.h"
#include "nodes/match_prims_attributes.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

NodeOutputs ComputeMatchPrimsOutputs(const ValueContext& context) {
  const MatchPrimsInputs inputs = ReadMatchPrimsInputs(context.Inputs());
  if (inputs.expression.IsEmpty()) {
    context.ReportError(MatchPrimsDiagnostics::kMissingExpression, "Expression is empty",
                        context.AttributePath(TfToken(MatchPrimsInputs::kExpression)));
  }
  MatchPrimsOutputs outputs;
  outputs.prims = inputs.expression;
  return WriteMatchPrimsOutputs(outputs);
}

}  // namespace proscenium
