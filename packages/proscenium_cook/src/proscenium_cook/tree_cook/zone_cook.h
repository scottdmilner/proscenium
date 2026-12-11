// A zone's task (docs/phase3/node-tree.md "Cooking the layers"): cooking its chain into a scratch layer, from its
// begin's Template, and moving the result into the zone's layer, with its tables kept beside it.
#pragma once

#include <pxr/base/vt/dictionary.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/layer.h>

#include <cstddef>
#include <optional>
#include <string>
#include <vector>

#include "authoring_context.h"
#include "composition_errors.h"
#include "cook_diagnostics.h"
#include "layer_copies.h"
#include "node_runner.h"
#include "tree_cook.h"
#include "tree_reading.h"
#include "zone_chains.h"
#include "zone_state.h"

namespace proscenium {

class ZoneCook {
 public:
  // The zones of one cook, whose nodes run through runner. held is what each chain node's value outputs reported before
  // any task ran, which the node reports once its chain reaches it; viewed marks, by node index, each begin or chain
  // node the active Viewer is linked to; result takes each node's report data; and compositionErrors reports what a
  // zone's stage shows. Each outlives the ZoneCook.
  ZoneCook(NodeRunner& runner, const std::vector<Zone>& zones, const CookDiagnostics& held,
           const std::vector<bool>& viewed, CookResult& result, CompositionErrorReports& compositionErrors);

  // Makes each zone's layer, if its begin's cache has none, and registers each zone's state, before any task runs.
  void MakeZoneLayers();

  // Sets the file a zone's begin saves it to, as USD's resolver identifies it, which the zone's authoring anchors typed
  // asset paths to. A zone has none until this is called.
  void SetZoneFile(std::size_t zoneIndex, std::string file) { zoneFiles_[zoneIndex] = std::move(file); }

  // Runs a zone's task: cooks its chain into its layer, inside the zone's SdfChangeBlock, and gives the result each
  // of its nodes' report data.
  void CookZone(std::size_t zoneIndex);

  // Each layer this cook's zones give out, mapped back to its zone (zone_state.h), filled as MakeZoneLayers and each
  // zone's task run.
  [[nodiscard]] const LayerRegistry& Layers() const { return layers_; }

 private:
  void RunZone(std::size_t zoneIndex, const PXR_NS::SdfLayerHandle& scratch, ZoneWork& work);
  std::optional<WriteTable> Begin(std::size_t beginIndex, const PXR_NS::SdfLayerHandle& scratch);
  bool Author(std::size_t index, ZoneWork& work);
  std::optional<WriteTable> StartZone(std::size_t beginIndex, const PXR_NS::SdfLayerHandle& scratch);
  void CopyForViewers(std::size_t index, ZoneState& zone, const PXR_NS::SdfLayerHandle& scratch, const ZoneWork& work,
                      const PXR_NS::SdfLayerHandle& context);
  PXR_NS::SdfLayerHandle ContextOf(std::size_t beginIndex);

  NodeRunner& runner_;
  const TreeNodes& tree_;
  CookDiagnostics& diagnostics_;
  const std::string& baseDirectory_;
  const std::vector<Zone>& zones_;
  const CookDiagnostics& held_;
  const std::vector<bool>& viewed_;
  CookResult& result_;
  CompositionErrorReports& compositionErrors_;
  std::vector<ZoneState*> zoneStates_;  // by zone index, each in its begin's cache, from MakeZoneLayers
  std::vector<std::string> zoneFiles_;  // by zone index: the file it saves to, or empty
  LayerRegistry layers_;                // each layer a zone gives out, mapped back to its zone (zone_state.h)
};

}  // namespace proscenium
