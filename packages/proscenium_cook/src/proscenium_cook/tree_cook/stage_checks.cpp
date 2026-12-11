#include "stage_checks.h"

#include "verification.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

void CheckStages(const StagesByNode& stageOutputs, const UsdStageRefPtr& viewerStage, const LayerRegistry& layers,
                 CompositionErrorReports& reported, CookDiagnostics& diagnostics) {
  const EditTableOf editsOf = [&](const SdfLayerHandle& layer) { return layers.EditsOf(layer); };
  for (const auto& [outputId, stage] : stageOutputs) reported.Report(CompositionErrorsOf(stage), editsOf, diagnostics);
  if (viewerStage) reported.Report(CompositionErrorsOf(viewerStage), editsOf, diagnostics);
  // A zone whose layer no Stage Output's stage composes is skipped there, so each zone's tables describe the layer as
  // the stage holds it: the zone's task last committed it, this cook or an earlier one.
  for (const auto& [outputId, stage] : stageOutputs) {
    for (const ZoneState* zone : layers.Zones()) VerifyZone(outputId, stage, *zone, layers, diagnostics);
  }
}

}  // namespace proscenium
