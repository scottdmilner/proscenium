#include "stage_checks.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

void CheckStages(const StagesByNode& stageOutputs, const UsdStageRefPtr& viewerStage, const LayerRegistry& layers,
                 CompositionErrorReports& reported, CookDiagnostics& diagnostics) {
  const EditTableOf editsOf = [&](const SdfLayerHandle& layer) { return layers.EditsOf(layer); };
  for (const auto& [outputId, stage] : stageOutputs) reported.Report(CompositionErrorsOf(stage), editsOf, diagnostics);
  if (viewerStage) reported.Report(CompositionErrorsOf(viewerStage), editsOf, diagnostics);
}

}  // namespace proscenium
