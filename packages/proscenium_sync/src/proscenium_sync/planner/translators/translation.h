// What the copy pipeline and the schema translators exchange (M8 plan, settled 7). The pipeline hands each translator
// the drawn copies of the prims it chose that translator for, in source order, and the translator fills its own
// content table, giving each copy its content index and diagnostics. Nothing here names a schema.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/path.h>

#include <array>
#include <cstddef>
#include <functional>
#include <vector>

#include "../diagnostics.h"
#include "../prim_record.h"

namespace proscenium {

// A drawn copy the pipeline hands a translator: the Hydra prim it copies, and its source on the composed stage.
struct TranslatorCopy {
  std::reference_wrapper<const PrimRecord> prim;
  std::reference_wrapper<const PXR_NS::SdfPath> source;
};

// A problem a translator found with one copy, which the pipeline reports once per USD prim.
struct TranslatorDiagnostic {
  std::size_t copy = 0;  // in the copies the translator was given
  Diagnostic diagnostic;
};

// A translator's result for the copies it was given.
struct Translation {
  // Per copy, in their order: its content's index in the translator's content table, or -1 for none, which means its
  // object holds no data, as an empty marker's doesn't, so its partition has no data resource.
  std::vector<int> contentIndices;
  std::vector<TranslatorDiagnostic> diagnostics;
};

// The schemas a capture copies for each prim of one Hydra type, beside the pipeline's.
struct CapturedSchemas {
  PXR_NS::TfToken hydraPrimType;
  PXR_NS::TfTokenVector schemas;
};

constexpr std::size_t kBoundsSize = 6;  // (min x, min y, min z, max x, max y, max z)

// A copy's local bounds, as its content gives them; absent for none.
struct LocalBounds {
  std::array<float, kBoundsSize> values{};
  bool present = false;
};

}  // namespace proscenium
