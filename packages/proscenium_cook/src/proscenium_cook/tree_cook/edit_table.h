// A zone layer's edit table: the node that last wrote each item the layer holds (docs/phase3/node-tree.md
// "Provenance"). Inspection shows which node authored a value from it, verification looks up its entries, and a
// composition error maps to the node that authored the arc through it. It's built while the zone's chain authors, kept
// beside the zone's layer as its write table is, and never stored in the layer. It holds prim specs, prim metadata,
// the items of a prim's apiSchemas, attributes' default opinions, and layer metadata fields so far; other list-op items
// join it with the nodes that author them.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/path.h>

#include <cstdint>
#include <map>
#include <string>
#include <utility>
#include <vector>

namespace proscenium {

// How a node came to write an entry.
enum class EditKind : std::uint8_t {
  kAuthored,         // the node authored it
  kTemplate,         // the begin copied it from its zone's Template
  kMissingAncestor,  // an over the node authored for an ancestor its layer lacked, which a later Create Prim may take
};

// Who last wrote an entry, and how.
struct EditAuthor {
  std::string nodeId;
  EditKind kind = EditKind::kAuthored;
};

// The prim metadata fields the edit table records, which Create Prim and Edit Prim author: a prim's apiSchemas are
// list-op items, recorded item by item.
const std::vector<PXR_NS::TfToken>& PrimMetadataKeys();

struct EditTable {
  // By prim path as authored, so a spec inside a variant is at /A{look=red}Child. Template content is the zone's begin
  // node's, and an implicit over for a missing ancestor is the node's that needed it until a node creates that prim.
  std::map<PXR_NS::SdfPath, EditAuthor> primSpecs;
  // By prim path as authored and field: specifier, typeName, active, kind, or instanceable (PrimMetadataKeys), as
  // Create Prim and Edit Prim author them, or the begin, for a Template's.
  std::map<std::pair<PXR_NS::SdfPath, PXR_NS::TfToken>, EditAuthor> primMetadata;
  // By prim path as authored and item, such as CollectionAPI:lights: the node that last applied or removed each item of
  // the prim's apiSchemas, or the begin, for one in the Template's, in any of its lists.
  std::map<std::pair<PXR_NS::SdfPath, PXR_NS::TfToken>, EditAuthor> apiSchemas;
  // By attribute path as authored, such as /World/Chair.visibility: the node that wrote its default opinion, the value
  // at the default time (not a schema's fallback), a value or a value block, or the begin, for one copied from the
  // Template.
  std::map<PXR_NS::SdfPath, EditAuthor> defaultOpinions;
  // By layer metadata field, such as defaultPrim; a list field's items get entries of their own with the first node
  // that edits one, Sublayer (step 12 of the plan).
  std::map<PXR_NS::TfToken, EditAuthor> layerMetadata;
};

}  // namespace proscenium
