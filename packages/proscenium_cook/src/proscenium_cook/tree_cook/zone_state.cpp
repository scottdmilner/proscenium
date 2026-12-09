#include "zone_state.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

std::optional<ZoneLayer> LayerRegistry::Find(const SdfLayerHandle& layer) const {
  if (!layer) return std::nullopt;
  const auto found = byIdentifier_.find(layer->GetIdentifier());
  if (found == byIdentifier_.end()) return std::nullopt;
  const ZoneState& zone = *found->second;
  return ZoneLayer{zone, ZoneLayerKind::kZoneLayer, zone.edits};
}

}  // namespace proscenium
