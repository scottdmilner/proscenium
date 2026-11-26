// The fallback translator (M8 plan, settled 7): a gprim whose schema no other translator translates, drawn as a box
// of its usable bounds (MODEL-04), or with none, as an empty marker (MODEL-05), its untranslated-type diagnostic
// naming which.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/array.h>
#include <pxr/pxr.h>

#include <cstddef>
#include <string>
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

  // The schemas a capture copies for placeholders, beside the pipeline's.
  static const PXR_NS::TfTokenVector& Schemas();

  // Each copy's placeholder: its bounds, at the next index, or with none, a marker, whose object holds no data.
  static Translation Translate(const std::vector<TranslatorCopy>& copies, Contents& to);

  // How many placeholders the table holds.
  static std::size_t Count(const Contents& table) { return table.bounds.size() / kBoundsSize; }

  // The placeholder's local bounds.
  static LocalBounds Bounds(const Contents& table, int contentIndex);

  // Empty: no two placeholders share a content.
  static std::string Key(const Contents& /*table*/, int /*contentIndex*/) { return {}; }
};

}  // namespace proscenium
