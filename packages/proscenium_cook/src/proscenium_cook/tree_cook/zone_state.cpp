#include "zone_state.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

void LayerRegistry::AddZone(const ZoneState& zone) {
  zones_.push_back(&zone);
  byIdentifier_[zone.layer->GetIdentifier()] = &zone;
  for (const auto& [identifier, copy] : zone.viewerCopies) byIdentifier_[identifier] = &zone;
}

std::optional<ZoneLayer> LayerRegistry::Find(const SdfLayerHandle& layer) const {
  if (!layer) return std::nullopt;
  const std::string& identifier = layer->GetIdentifier();
  const auto found = byIdentifier_.find(identifier);
  if (found == byIdentifier_.end()) return std::nullopt;
  const ZoneState& zone = *found->second;
  if (identifier == zone.layer->GetIdentifier()) {
    return ZoneLayer{zone, ZoneLayerKind::kZoneLayer, zone.edits, zone.context};
  }
  // A copy the zone's latest task didn't make again is gone from its state, and no longer the zone's.
  const auto copy = zone.viewerCopies.find(identifier);
  if (copy == zone.viewerCopies.end()) return std::nullopt;
  return ZoneLayer{zone, ZoneLayerKind::kViewerCopy, copy->second.edits, copy->second.context};
}

const EditTable* LayerRegistry::EditsOf(const SdfLayerHandle& layer) const {
  const std::optional<ZoneLayer> found = Find(layer);
  return found ? &found->edits : nullptr;
}

}  // namespace proscenium
