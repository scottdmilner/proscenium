// The checks a cook makes after every task has run, on the stages it composed (docs/phase3/node-tree.md "Diagnostics",
// "The zone's stage"): each one's composition errors, mapped to the nodes that authored their arcs, and verification of
// each zone's edits against each Stage Output's stage. Both find a layer's zone through the LayerRegistry alone.
#pragma once

#include <pxr/pxr.h>
#include <pxr/usd/usd/stage.h>

#include "composition_errors.h"
#include "cook_diagnostics.h"
#include "node_contexts.h"
#include "zone_state.h"

namespace proscenium {

// Reports the composition errors of each Stage Output's stage and the active Viewer's (viewerStage, null for none)
// through reported, which the zones' own stages reported into during the cook, then verifies each zone the registry
// holds against each Stage Output's stage.
void CheckStages(const StagesByNode& stageOutputs, const PXR_NS::UsdStageRefPtr& viewerStage,
                 const LayerRegistry& layers, CompositionErrorReports& reported, CookDiagnostics& diagnostics);

}  // namespace proscenium
