// Verification (docs/phase3/node-tree.md "The zone's stage"): each zone's edits looked up in each Stage Output's stage
// that composes the zone's layer, the full composition a binding displays, which may hold layers stronger than the
// zone. Where a stronger opinion hides an edit, the node that made it warns, naming the Stage Output. It only warns:
// what a zone authors always comes from the zone's own stage, so its result never depends on where it ends up.
#pragma once

#include <pxr/pxr.h>
#include <pxr/usd/usd/stage.h>

#include <string>

#include "cook_diagnostics.h"
#include "zone_state.h"

namespace proscenium {

// Looks up each of the edits a node authored in zone's layer, from its edit table, on stage, the stage of the Stage
// Output outputId, when stage composes the layer: an attribute's default opinion, by the strongest spec in its property
// stack that holds a value, a default or time samples, and a prim's type name, active, kind, and instanceable, by the
// strongest spec in its prim stack that holds the field. An item of a prim's apiSchemas is hidden when the composed
// prim's applied schemas lack an item the layer applies, or hold one it removes. A spec, a specifier, which an over
// never overrides, layer metadata, which only a stage's root layer gives, and a sublayer aren't looked up, nor is the
// Template's content, which the zone starts from, or an over no node chose. Each node whose edits are hidden gets one
// warning per Stage Output, naming the first and counting the rest. layers names a zone's layer by its begin.
void VerifyZone(const std::string& outputId, const PXR_NS::UsdStageRefPtr& stage, const ZoneState& zone,
                const LayerRegistry& layers, CookDiagnostics& diagnostics);

}  // namespace proscenium
