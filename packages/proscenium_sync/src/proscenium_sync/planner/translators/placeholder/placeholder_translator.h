// The fallback translator (M8 plan, settled 7): a gprim whose schema no other translator translates, drawn as a box
// of its usable bounds (MODEL-04), or with none, as an empty marker (MODEL-05), its untranslated-type diagnostic
// naming which.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/array.h>
#include <pxr/imaging/hd/dataSource.h>
#include <pxr/imaging/hd/dataSourceLocator.h>
#include <pxr/pxr.h>
#include <pxr/usd/usd/prim.h>
#include <pxr/usdImaging/usdImaging/dataSourceStageGlobals.h>

#include <cstddef>
#include <string_view>
#include <vector>

#include "../translation.h"

namespace proscenium {

// The fallback translator's content table: each placeholder's own bounds. A marker has none.
struct PlaceholderContents {
  PXR_NS::VtFloatArray bounds;  // 6 each, local (min x, min y, min z, max x, max y, max z)
};

// The fallback translator, as the registry lists it (translators.h says what each member is).
struct PlaceholderTranslator {
  using Contents = PlaceholderContents;
  static constexpr const char* kName = "placeholder";
  static constexpr bool kBatches = false;

  // None beside the pipeline's: a placeholder reads only its bounds and type.
  static const std::vector<CapturedSchemas>& Schemas();

  // A placeholder adds no source facts and reads nothing Hydra leaves unflagged.
  static PXR_NS::HdContainerDataSourceHandle SourceFacts(const PXR_NS::UsdPrim& /*prim*/,
                                                         const PXR_NS::UsdImagingDataSourceStageGlobals& /*globals*/,
                                                         const PXR_NS::HdDataSourceLocator& /*at*/) {
    return nullptr;
  }
  static bool FactReadsProperty(const PXR_NS::UsdPrim& /*prim*/, const PXR_NS::TfToken& /*property*/) { return false; }
  static PXR_NS::HdDataSourceLocatorSet UnflaggedTimeVarying(const PXR_NS::UsdPrim& /*prim*/) { return {}; }

  // Each copy's placeholder: its bounds, at the next index, or with none, a marker, whose object holds no data. A copy
  // another translator declined gets no diagnostic here, since that translator's says why it is a placeholder.
  static Translation Translate(const std::vector<TranslatorCopy>& copies, const TranslatorInput& input, Contents& to);

  // How many placeholders the table holds.
  static std::size_t Count(const Contents& table) { return table.bounds.size() / kBoundsSize; }

  // The placeholder's local bounds.
  static LocalBounds Bounds(const Contents& table, int contentIndex);

  // Empty: no two placeholders share a content.
  static std::string_view Key(const Contents& /*table*/, int /*contentIndex*/) { return {}; }
};

}  // namespace proscenium
