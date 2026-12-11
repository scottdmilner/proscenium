// Sublayer appends each of its Layers to its zone's layer's sublayers, strongest first, after those the layer has
// (docs/phase3/node-tree.md "Sublayer"), through its context, which records each item in the edit table and names a
// zone's layer in the write table.
#include <pxr/base/tf/token.h>
#include <pxr/usd/sdf/layer.h>

#include <optional>
#include <string>

#include "authoring_context.h"
#include "nodes/sublayer_attributes.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

void AuthorSublayer(AuthoringContext& context) {
  const SublayerInputs inputs = ReadSublayerInputs(context.Inputs());
  // A link that brings nothing has stopped the chain before this, so every layer is here.
  for (const LayerInput& input : inputs.layers) {
    const std::optional<EditAuthor> listed = context.AppendSublayer(input.layer);
    if (!listed) continue;
    // Sdf lists a layer once, so a layer the zone's layer sublayers already keeps its place there.
    std::string by;
    if (listed->nodeId == context.NodeId()) {
      by = "this node's Layers already";
    } else if (listed->kind == EditKind::kTemplate) {
      by = "the Template, copied by \"" + listed->nodeId + "\"";
    } else {
      by = "\"" + listed->nodeId + "\"";
    }
    context.ReportWarning(SublayerDiagnostics::kDuplicateSublayer,
                          "@" + input.layer->GetIdentifier() + "@ is sublayered by " + by +
                              ", so it keeps that place and isn't listed again",
                          context.AttributePath(TfToken(SublayerInputs::kLayers)));
  }
}

}  // namespace proscenium
