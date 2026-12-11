// A zone's scratch layer, which its chain's nodes author into, and the recording writer they author it through
// (docs/phase3/node-tree.md "Cooking the layers", "Provenance"): it gives out no handle to the layer or its specs, so
// every write to the layer goes through one of its functions, which opens the zone's change block, records the write
// in the zone's edit table, and warns a node whose write a later node replaces, and provenance is complete because of
// the interface. It holds the zone's edit table and
// write table, and the file the zone saves to. It is to the zone's writes what ZoneStage is to its reads.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/value.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/layer.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/primSpec.h>
#include <pxr/usd/sdf/types.h>

#include <functional>
#include <optional>
#include <string>

#include "cook_diagnostics.h"
#include "edit_table.h"
#include "layer_copies.h"
#include "zone_stage.h"

namespace proscenium {

// One write to a zone's scratch layer: Sdf calls on owner, the spec that owns the item written.
using SpecEdit = std::function<void(const PXR_NS::SdfPrimSpecHandle& owner)>;

class ZoneScratchLayer {
 public:
  // layer is the zone's scratch layer, which stage composes and whose change block stage holds. file is the file the
  // zone's begin saves it to, as USD's resolver identifies it; empty for none. A replaced node's warning goes to
  // diagnostics.
  ZoneScratchLayer(PXR_NS::SdfLayerHandle layer, ZoneStage& stage, std::string file, CookDiagnostics& diagnostics)
      : layer_(std::move(layer)), stage_(stage), file_(std::move(file)), diagnostics_(diagnostics) {}

  // Takes the layer's content as the copy of the zone's Template its begin has just made: copied is the write table for
  // the paths the copy anchored, and the edit table gives the content to the begin (zone_tables.h).
  void RecordTemplate(WriteTable copied, const std::string& beginId);

  [[nodiscard]] const EditTable& Edits() const { return edits_; }
  [[nodiscard]] const WriteTable& Writes() const { return writes_; }

  // Whether the layer has a prim spec at path, as the chain has left it.
  [[nodiscard]] bool HasPrimSpec(const PXR_NS::SdfPath& path) const;

  // The specifier of the layer's prim spec at path; nothing for none.
  [[nodiscard]] std::optional<PXR_NS::SdfSpecifier> PrimSpecifier(const PXR_NS::SdfPath& path) const;

  // What the layer's prim spec at path holds for field, a value USD made; empty when it's unauthored, or for no spec.
  [[nodiscard]] PXR_NS::VtValue PrimField(const PXR_NS::SdfPath& path, const PXR_NS::TfToken& field) const;

  // Whether the layer's subLayers lists identifier.
  [[nodiscard]] bool HasSublayer(const std::string& identifier) const;

  // Who last wrote the entry at key; null for none.
  [[nodiscard]] const EditAuthor* AuthorOf(const EditKey& key) const;

  // Authors a prim spec at path, recorded as the node's: an over, when the layer lacks it, and the spec already there
  // otherwise, such as an over an earlier node made for a missing ancestor, which becomes this node's. Each ancestor
  // the layer lacks gets an over (SpecOwning). False when Sdf refuses it, with its Tf error left posted.
  bool AuthorPrimSpec(const PXR_NS::SdfPath& path, const std::string& nodeId);

  // Makes one write to the layer, the item at key, and records it. The layer is written only inside author, which
  // gets the spec that owns the item (SpecOwning), made if the layer lacks it, and calls Sdf on it, inside the zone's
  // change block. Unless author posts a Tf error, which is left posted, the node is recorded as the item's last
  // writer: only the last writer is kept, and an earlier node of the chain whose entry this replaces warns
  // (replaced-edit), so an edit it shows isn't lost silently. what names the item for that warning, such as "the kind
  // of /World/Chair". A Template's entry is where the zone starts, and a missing ancestor's over no node chose, so each
  // is replaced without a warning. Returns whether the write was recorded.
  bool AuthorEdit(const EditKey& key, const std::string& what, const std::string& nodeId, const SpecEdit& author);

  // As AuthorEdit, for a write that clears the item: the node replaces its last writer, and it then has no entry.
  bool AuthorClear(const EditKey& key, const std::string& what, const std::string& nodeId, const SpecEdit& clear);

  // An asset path as the layer holds it: a relative path anchored to the zone's file, so the zone's stage resolves it
  // from there, recorded in the write table, which keeps the path as typed for Write. A zone with no file has nothing
  // to anchor to, and an absolute path or a resolver's identifier stays as typed. A bare path is anchored only when a
  // file beside the zone's has its name, as the resolver anchors a search path.
  std::string AnchoredAssetPath(const std::string& typed);

  // Records how Write writes path, a string the layer holds that names a layer the zone links to, such as a zone's
  // anonymous identifier; one the table has already keeps its first entry.
  void RecordWrittenPath(const std::string& path, WrittenPath written) { writes_.emplace(path, std::move(written)); }

 private:
  // The spec that owns the item at path, which a write to the item is made on: the pseudo-root for /, the layer's own
  // metadata, and otherwise the prim spec at path, or at a property's prim's path. A prim spec the layer lacks is made
  // as an over, recorded as the node's, with an over for each ancestor the layer lacks, each recorded as the node's for
  // a missing ancestor, as is each over's specifier, which no node chose. Null when Sdf refuses it, with its Tf error
  // left posted; each spec it made is recorded even then, so every spec the layer holds has its entry.
  PXR_NS::SdfPrimSpecHandle SpecOwning(const PXR_NS::SdfPath& path, const std::string& nodeId);

  // Records the node as the last writer of the item at key, warning the node it replaces (AuthorEdit).
  void RecordEdit(const EditKey& key, const std::string& what, const std::string& nodeId);

  PXR_NS::SdfLayerHandle layer_;
  ZoneStage& stage_;
  std::string file_;
  CookDiagnostics& diagnostics_;
  EditTable edits_;
  WriteTable writes_;
};

}  // namespace proscenium
