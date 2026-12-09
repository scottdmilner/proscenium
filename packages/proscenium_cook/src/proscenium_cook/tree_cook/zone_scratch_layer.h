// A zone's scratch layer, which its chain's nodes author into, and the recording writer they author it through
// (docs/phase3/node-tree.md "Cooking the layers", "Provenance"): every write to the layer goes through one of its
// functions, which opens the zone's change block, records the write in the zone's edit table, and warns a node whose
// write a later node replaces, so provenance is complete because of the interface. It holds the zone's edit table and
// write table, and the file the zone saves to. It is to the zone's writes what ZoneStage is to its reads.
#pragma once

#include <pxr/pxr.h>
#include <pxr/usd/sdf/layer.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/primSpec.h>

#include <functional>
#include <string>

#include "cook_diagnostics.h"
#include "edit_table.h"
#include "layer_copies.h"
#include "zone_stage.h"

namespace proscenium {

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

  [[nodiscard]] const PXR_NS::SdfLayerHandle& Layer() const { return layer_; }
  [[nodiscard]] const EditTable& Edits() const { return edits_; }
  [[nodiscard]] const WriteTable& Writes() const { return writes_; }

  // The layer's prim spec at path, as the chain has left it; null for none.
  [[nodiscard]] PXR_NS::SdfPrimSpecHandle FindPrimSpec(const PXR_NS::SdfPath& path) const;

  // Who last wrote the entry at key; null for none.
  [[nodiscard]] const EditAuthor* AuthorOf(const EditKey& key) const;

  // The prim spec at path, made as an over when the layer lacks it and recorded as the node's, with an over for each
  // ancestor the layer lacks, each recorded as the node's for a missing ancestor, as is each over's specifier, which no
  // node chose; null when Sdf refuses it, with its Tf error left posted. Each spec it made is recorded even when it
  // fails partway, so every spec the layer holds has its entry.
  PXR_NS::SdfPrimSpecHandle EnsurePrimSpec(const PXR_NS::SdfPath& path, const std::string& nodeId);

  // Makes one write to the layer, the item at key, and records it: runs author, which calls Sdf, inside the zone's
  // change block, and, unless it posts a Tf error, which is left posted, records the node as the item's last writer
  // (RecordEdit). what names the item for a replaced node's warning, such as "the kind of /World/Chair". Returns
  // whether the write was recorded.
  bool AuthorEdit(const EditKey& key, const std::string& what, const std::string& nodeId,
                  const std::function<void()>& author);

  // As AuthorEdit, for a write that clears the item: the node replaces its last writer, and it then has no entry.
  bool AuthorClear(const EditKey& key, const std::string& what, const std::string& nodeId,
                   const std::function<void()>& clear);

  // Records the node as the last writer of the item at key. Only the last writer is kept, and an earlier node of the
  // chain whose entry this replaces warns (replaced-edit), so an edit it shows isn't lost silently. A Template's entry
  // is where the zone starts, and a missing ancestor's over no node chose, so each is replaced without a warning.
  void RecordEdit(const EditKey& key, const std::string& what, const std::string& nodeId);

  // An asset path as the layer holds it: a relative path anchored to the zone's file, so the zone's stage resolves it
  // from there, recorded in the write table, which keeps the path as typed for Write. A zone with no file has nothing
  // to anchor to, and an absolute path or a resolver's identifier stays as typed. A bare path is anchored only when a
  // file beside the zone's has its name, as the resolver anchors a search path.
  std::string AnchoredAssetPath(const std::string& typed);

 private:
  PXR_NS::SdfLayerHandle layer_;
  ZoneStage& stage_;
  std::string file_;
  CookDiagnostics& diagnostics_;
  EditTable edits_;
  WriteTable writes_;
};

}  // namespace proscenium
