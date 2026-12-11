// Composition errors mapped to the node that authored the arc (docs/phase3/node-tree.md "Diagnostics", "Provenance").
// They're read from the stages the cook composes anyway, each Stage Output's, the active Viewer's, and a zone's stage a
// node read, through the C++ error types, whose fields name the layer that authored the arc, and mapped through that
// layer's zone's edit table. So far a missing sublayer; the other kinds join with the nodes that author their arcs.
#pragma once

#include <pxr/pxr.h>
#include <pxr/usd/sdf/layer.h>
#include <pxr/usd/usd/stage.h>

#include <cstdint>
#include <functional>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include "cook_diagnostics.h"
#include "edit_table.h"

namespace proscenium {

// One composition error the cook maps to a node, as plain data, so mapping it calls nothing downstream of Sdf.
struct CompositionError {
  enum class Kind : std::uint8_t {
    kMissingSublayer,  // a sublayer that doesn't load
  };
  Kind kind = Kind::kMissingSublayer;
  PXR_NS::SdfLayerHandle layer;  // the layer that authors the arc
  std::string assetPath;         // what it authors: for a sublayer, the path as the layer lists it
  std::string details;           // what USD adds, such as why the layer didn't load; empty for nothing
};

// The composition errors stage reports that the cook maps to nodes.
std::vector<CompositionError> CompositionErrorsOf(const PXR_NS::UsdStageRefPtr& stage);

// The edit table that says who authored what layer holds: its zone's; null for a layer no zone of the cook holds, such
// as a file a Layer from File reads.
using EditTableOf = std::function<const EditTable*(const PXR_NS::SdfLayerHandle& layer)>;

// Reports each composition error on the node that authored its arc, once however many stages show it.
class CompositionErrorReports {
 public:
  // Reports each of errors in a layer that editsOf gives an edit table for, as a warning on the node its entry names:
  // the zone has given its layer out by then, so the error stops no chain, and the stage composes the rest. An error in
  // any other layer is left out.
  void Report(const std::vector<CompositionError>& errors, const EditTableOf& editsOf, CookDiagnostics& diagnostics);

 private:
  std::set<std::pair<std::string, std::string>> reported_;  // by node ID and message
};

}  // namespace proscenium
