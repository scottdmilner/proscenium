#include "composition_errors.h"

#include <pxr/usd/pcp/errors.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/schema.h>

#include <memory>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

std::vector<CompositionError> CompositionErrorsOf(const UsdStageRefPtr& stage) {
  std::vector<CompositionError> errors;
  for (const PcpErrorBasePtr& error : stage->GetCompositionErrors()) {
    // By the error's type, not dynamic_cast: Pcp's error classes export their functions, not their type information,
    // which the module, built with hidden visibility, can't match.
    if (error->errorType == PcpErrorType_InvalidSublayerPath) {
      // errorType names the class, which dynamic_cast can't match across the module's hidden visibility.
      // NOLINTBEGIN(cppcoreguidelines-pro-type-static-cast-downcast)
      const auto& sublayer = static_cast<const PcpErrorInvalidSublayerPath&>(*error);
      // NOLINTEND(cppcoreguidelines-pro-type-static-cast-downcast)
      errors.push_back(
          {CompositionError::Kind::kMissingSublayer, sublayer.layer, sublayer.sublayerPath, sublayer.messages});
    }
  }
  return errors;
}

void CompositionErrorReports::Report(const std::vector<CompositionError>& errors, const EditTableOf& editsOf,
                                     CookDiagnostics& diagnostics) {
  for (const CompositionError& error : errors) {
    const EditTable* edits = error.layer ? editsOf(error.layer) : nullptr;
    if (edits == nullptr) continue;
    const auto entry = edits->find(ListItemKey(SdfPath::AbsoluteRootPath(), SdfFieldKeys->SubLayers, error.assetPath));
    if (entry == edits->end()) continue;
    // The message names no layer, so the zone's stage, whose root sublayers the scratch layer, and a Stage Output's, on
    // the zone's layer, give one message, reported once.
    std::string message = (entry->second.kind == EditKind::kTemplate ? "the Template's sublayer @" : "the sublayer @") +
                          error.assetPath + "@ doesn't load, so the stage composes none of its opinions";
    if (!error.details.empty()) message += ": " + error.details;
    if (!reported_.emplace(entry->second.nodeId, message).second) continue;
    diagnostics.AddNode(entry->second.nodeId, Severity::kWarning, DiagnosticCode::kMissingSublayer, message);
  }
}

}  // namespace proscenium
