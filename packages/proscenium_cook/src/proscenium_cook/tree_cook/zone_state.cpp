#include "zone_state.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

void LayerRegistry::AddZone(const ZoneState& zone) {
  zones_.push_back(&zone);
  byIdentifier_[zone.layer->GetIdentifier()] = {&zone, nullptr};
  for (const auto& [nodeId, copy] : zone.viewerCopies) AddViewerCopy(zone, copy);
}

std::optional<ZoneLayer> LayerRegistry::Find(const SdfLayerHandle& layer) const {
  if (!layer) return std::nullopt;
  const auto found = byIdentifier_.find(layer->GetIdentifier());
  if (found == byIdentifier_.end()) return std::nullopt;
  const ZoneState& zone = *found->second.zone;
  if (const ViewerCopy* copy = found->second.copy) {
    return ZoneLayer{zone, ZoneLayerKind::kViewerCopy, copy->edits, copy->context};
  }
  return ZoneLayer{zone, ZoneLayerKind::kZoneLayer, zone.edits, zone.context};
}

const EditTable* LayerRegistry::EditsOf(const SdfLayerHandle& layer) const {
  const std::optional<ZoneLayer> found = Find(layer);
  return found ? &found->edits : nullptr;
}

}  // namespace proscenium
