// What the cook knows about one zone, kept in its begin's cache (docs/phase3/node-tree.md "Cooking the layers"): its
// layer, and what describes the layer as its task last committed it, which lasts while the begin keeps its ID and type,
// whether or not a cook runs the zone's task; and the layers it gives out, by identifier, which LayerRegistry maps back
// to the zone.
#pragma once

#include <pxr/pxr.h>
#include <pxr/usd/sdf/layer.h>

#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <vector>

#include "edit_table.h"
#include "layer_copies.h"
#include "zone_stage.h"

namespace proscenium {

// A copy of a zone's layer as its chain had left it at a node the active Viewer is linked to, which the node gives out
// for the Viewer (docs/phase3/node-tree.md "Viewer"). The copy itself is kept in that node's cache.
struct ViewerCopy {
  EditTable edits;                 // the edit table as the chain had left it there
  PXR_NS::SdfLayerHandle context;  // the zone's context when the copy was made; null for none
};

// One zone, by its begin. Its layer, made once, keeps its identifier across cooks, so a stage composing it keeps
// composing it. The context and tables describe the layer as last committed: all empty before the zone commits.
struct ZoneState {
  PXR_NS::SdfLayerRefPtr layer;
  std::string beginId;
  PXR_NS::SdfLayerHandle context;  // the zone's context; null for none
  WriteTable writes;
  EditTable edits;
  ReadTable reads;
  std::map<std::string, ViewerCopy> viewerCopies;  // by the copy's identifier, from the zone's last task
};

// Which of a zone's layers a layer is.
enum class ZoneLayerKind : std::uint8_t {
  kZoneLayer,   // the zone's layer, which its end gives out
  kViewerCopy,  // a copy for the active Viewer (ViewerCopy)
};

// A layer a zone gives out, as LayerRegistry finds it, with what describes its content.
struct ZoneLayer {
  const ZoneState& zone;
  ZoneLayerKind kind;
  const EditTable& edits;          // who authored what the layer holds
  PXR_NS::SdfLayerHandle context;  // the context the zone's nodes saw it over; null for none
};

// The layers this cook's zones give out, by identifier, each mapped back to its zone: the one lookup the cook and the
// node contexts use to ask whose a layer is, read-only to the contexts. It holds pointers into the begins' caches,
// which outlive the cook.
class LayerRegistry {
 public:
  // Registers a zone's layer and the Viewer copies its state records.
  void AddZone(const ZoneState& zone);

  // Registers a Viewer copy that zone records, once its task has made it.
  void AddViewerCopy(const ZoneState& zone, const std::string& identifier) { byIdentifier_[identifier] = &zone; }

  // The zone layer is, if a zone of this cook gives it out; nothing for any other layer, such as a Layer from File's.
  [[nodiscard]] std::optional<ZoneLayer> Find(const PXR_NS::SdfLayerHandle& layer) const;

  // The edit table that describes layer, as Find gives it; null for a layer no zone gives out.
  [[nodiscard]] const EditTable* EditsOf(const PXR_NS::SdfLayerHandle& layer) const;

  // Each zone of this cook, in the order registered.
  [[nodiscard]] const std::vector<const ZoneState*>& Zones() const { return zones_; }

 private:
  std::map<std::string, const ZoneState*> byIdentifier_;
  std::vector<const ZoneState*> zones_;
};

}  // namespace proscenium
