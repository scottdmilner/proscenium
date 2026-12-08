#include "mesh_slots.h"

#include <algorithm>
#include <cstddef>
#include <vector>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

MeshSlots ConvertSlots(const MeshRecord& record, const MeshValidation& validation, const MeshLayout& layout,
                       std::size_t faceCount) {
  MeshSlots out;
  // Per source face, its slot: subsets run in name order, so the first to hold a face keeps it.
  std::vector<int> sourceSlots(record.faceVertexCounts.size(), 0);
  bool assigned = false;
  for (std::size_t i = 0; i < record.subsets.size(); ++i) {
    if (validation.subsetsKept[i] == 0) continue;
    const MeshSubset& subset = record.subsets[i];
    out.subsets.push_back(subset.name);
    const auto slot = static_cast<int>(out.subsets.size());
    for (const int face : subset.indices) {
      int& held = sourceSlots[static_cast<std::size_t>(face)];
      if (held != 0) continue;
      held = slot;
      assigned = true;
    }
  }
  if (!assigned) return out;
  // Each Blender face's slot, by its source face; the identity layout's faces are the source's.
  out.faceSlots.reserve(faceCount);
  const bool identity = layout.sourceFaces.empty();
  for (std::size_t face = 0; face < faceCount; ++face)
    out.faceSlots.push_back(sourceSlots[identity ? face : static_cast<std::size_t>(layout.sourceFaces[face])]);
  // Every assigned face left out: each kept face takes slot 0, as with no array.
  if (std::all_of(out.faceSlots.cbegin(), out.faceSlots.cend(), [](int slot) { return slot == 0; }))
    out.faceSlots.clear();
  return out;
}

}  // namespace proscenium
