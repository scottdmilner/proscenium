// A zone layer's edit table: the node that last wrote each item the layer holds (docs/phase3/node-tree.md
// "Provenance"). Inspection shows which node authored a value from it, verification looks up its entries, and a
// composition error maps to the node that authored the arc through it. It's built while the zone's chain authors, kept
// beside the zone's layer as its write table is, and never stored in the layer. It's one table, each entry keyed by
// where the layer holds the item: a spec's path, the field, and, for a list field, the item. It holds prim specs, prim
// metadata, the items of a prim's apiSchemas, attributes' default opinions, and layer metadata fields so far; other
// fields and list fields' items join it with the nodes that author them.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/path.h>

#include <cstdint>
#include <map>
#include <string>
#include <tuple>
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

// Where a layer holds an item, which is its entry's key. Keys order by path, then field, then item, so one spec's
// entries, and one list field's items, are together.
struct EditKey {
  // The spec's path as authored, so a spec inside a variant is at /A{look=red}Child; / for the layer's own metadata.
  PXR_NS::SdfPath path;
  PXR_NS::TfToken field;  // empty for the spec itself
  std::string item;       // one item of a list field, such as CollectionAPI:lights in apiSchemas; empty otherwise

  friend bool operator<(const EditKey& left, const EditKey& right) {
    return std::tie(left.path, left.field, left.item) < std::tie(right.path, right.field, right.item);
  }
};

// A spec's own key, such as a prim spec's. Template content is the zone's begin node's, and an implicit over for a
// missing ancestor is the node's that needed it until a node creates that prim.
inline EditKey SpecKey(const PXR_NS::SdfPath& path) { return {path, {}, {}}; }

// The key of one field of the spec at path: a prim's metadata field, such as kind; an attribute's default, its default
// opinion, the value at the default time (not a schema's fallback), a value or a value block, at the attribute's path,
// such as /World/Chair.visibility; or, at /, one of the layer's metadata fields, such as defaultPrim.
inline EditKey FieldKey(const PXR_NS::SdfPath& path, const PXR_NS::TfToken& field) { return {path, field, {}}; }

// The key of one item of a spec's list field, such as CollectionAPI:lights in a prim's apiSchemas: its entry is the
// node that last edited the item, applying or removing it, in any of the field's lists.
inline EditKey ListItemKey(const PXR_NS::SdfPath& path, const PXR_NS::TfToken& field, const std::string& item) {
  return {path, field, item};
}

using EditTable = std::map<EditKey, EditAuthor>;

}  // namespace proscenium
