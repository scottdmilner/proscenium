// Viewer names the stage the editor's UI shows (docs/phase3/node-tree.md "Viewer"). On a Layer, its stage is composed
// on that layer, as a Stage Output's is, and isn't converted, since it feeds no binding. Partway down a chain, its
// Layer is the copy its zone's task makes there, of the layer as the chain has left it (zone_cook.cpp). With Context
// on, a New Layer Zone's layer or copy is composed over the zone's context, as the zone's nodes see it; any other layer
// has no context, and is composed alone. Unlinked, it has no stage, and reports nothing, since the editor shows that
// there's nothing to view.
#include <pxr/usd/sdf/layer.h>

#include <optional>

#include "context_stacks.h"
#include "node_contexts.h"
#include "nodes/composed_stage.h"
#include "nodes/viewer_attributes.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

// A task's context is mutable, as its role's run function pointer takes it (node_roles.h).
void RunViewer(TaskContext& context) {  // NOLINT(misc-const-correctness)
  const ViewerInputs inputs = ReadViewerInputs(context.Inputs());
  SdfLayerHandle root = inputs.layer.layer;
  // Over a context, the stage's root is the Viewer's own anonymous layer, kept in its cache, so its stage lasts across
  // cooks while the layer and the context stay the same.
  auto& stacked = context.Cache<SdfLayerRefPtr>("contextRoot");
  SdfLayerHandle zoneContext;
  if (inputs.context && root) {
    if (const std::optional<ZoneLayer> zone = context.ZoneLayerOf(root)) zoneContext = zone->context;
  }
  if (zoneContext) {
    if (!stacked) stacked = SdfLayer::CreateAnonymous("viewer_context");
    StackOverContext(stacked, root, zoneContext);
    root = stacked;
  } else {
    stacked = nullptr;
  }
  if (const UsdStageRefPtr stage = ComposedStage(context, root)) context.SetViewerStage(stage);
}

}  // namespace proscenium
