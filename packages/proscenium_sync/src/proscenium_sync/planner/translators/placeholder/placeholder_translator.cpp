#include "placeholder_translator.h"

#include <pxr/base/gf/range3d.h>
#include <pxr/base/gf/vec3d.h>

#include <cstddef>
#include <string>
#include <vector>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

const std::vector<CapturedSchemas>& PlaceholderTranslator::Schemas() {
  static const std::vector<CapturedSchemas> schemas;
  return schemas;
}

Translation PlaceholderTranslator::Translate(const std::vector<TranslatorCopy>& copies,
                                             const TranslatorInput& /*input*/, Contents& to) {
  Translation translation;
  translation.contentIndices.reserve(copies.size());
  for (std::size_t i = 0; i < copies.size(); ++i) {
    const PrimRecord& prim = copies[i].prim;
    const bool marker = !prim.extent;
    if (marker) {
      translation.contentIndices.push_back(-1);
    } else {
      translation.contentIndices.push_back(static_cast<int>(to.bounds.size() / kBoundsSize));
      for (const GfVec3d& corner : {prim.extent->GetMin(), prim.extent->GetMax()})
        for (std::size_t axis = 0; axis < GfVec3d::dimension; ++axis)
          to.bounds.push_back(static_cast<float>(corner[axis]));
    }
    if (copies[i].chosenTranslatorDeclined) continue;
    const TfToken& type = prim.usdType.IsEmpty() ? prim.hydraPrimType : prim.usdType;
    translation.diagnostics.push_back(
        {i,
         {DiagnosticCode::kUntranslatedType,
          {},
          "Its type, " + type.GetString() + ", isn't translated, so " +
              (marker ? "an empty marker stands in, since it has no usable bounds" : "a box of its bounds stands in"),
          {},
          {},
          PlaceholderDescription(prim),
          {},
          0}});
  }
  return translation;
}

LocalBounds PlaceholderTranslator::Bounds(const Contents& table, int contentIndex) {
  LocalBounds bounds;
  const std::size_t start = kBoundsSize * static_cast<std::size_t>(contentIndex);
  if (table.bounds.size() < start + kBoundsSize) return bounds;
  for (std::size_t i = 0; i < kBoundsSize; ++i) bounds.values.at(i) = table.bounds[start + i];
  bounds.present = true;
  return bounds;
}

}  // namespace proscenium
