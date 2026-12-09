// A chain node's context, and a zone's end's (node_roles.h): what every context gives a node (node_contexts.h), with
// the zone's stage, which it reads only through the recording reader (zone_stage.h), and the zone's scratch layer,
// which it authors into only through the context's typed methods, each a write through the layer's recording writer
// (zone_scratch_layer.h).
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/dictionary.h>
#include <pxr/base/vt/value.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/layer.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/pathExpression.h>
#include <pxr/usd/sdf/types.h>
#include <pxr/usd/sdf/valueTypeName.h>

#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <string>
#include <utility>

#include "cook_diagnostics.h"
#include "edit_table.h"
#include "node_contexts.h"
#include "node_input_reader.h"
#include "tree_reading.h"
#include "zone_scratch_layer.h"
#include "zone_stage.h"
#include "zone_state.h"

namespace proscenium {

// Whether the context authored a default opinion, or why it didn't, which the node reports.
enum class OpinionResult : std::uint8_t {
  kAuthored,
  kNotAnAttribute,  // a relationship is at the path
  kUnknownType,     // an attribute of a type USD doesn't know is at the path
  kNoConversion,    // the value doesn't convert to the attribute's type
  kNothingToBlock,  // no attribute is at the path to block
};

// The prim metadata one call authors on a prim spec, each left unauthored when it holds nothing
// (docs/phase3/node-tree.md "Nodes"): unauthored differs from the field's fallback, since it lets a weaker layer's
// opinion through.
struct PrimMetadataEdits {
  std::optional<PXR_NS::SdfSpecifier> specifier;
  std::optional<PXR_NS::TfToken> typeName;
  std::optional<bool> active;
  std::optional<PXR_NS::TfToken> kind;
  std::optional<bool> instanceable;
};

// What a zone's task reads and authors into, which its chain's nodes and its end reach through their context: its
// stage, its scratch layer, and their own report data.
struct ZoneWork {
  ZoneStage& stage;
  ZoneScratchLayer& layer;
  // Each chain node's and the end's own report data, by node ID, which the cook's result gets once the zone's task
  // ends, however it ends, so a node that ran reports it even when a later node stops the chain.
  std::map<std::string, PXR_NS::VtDictionary>& reportData;
  // Each layer this cook's zones give out, mapped back to its zone, so a node linked to one can say whose it is.
  const LayerRegistry& layers;
};

// One step of a zone's chain, which runs inside its zone's task, or a zone's end finishing it. It reads the zone's
// stage only through the recording reader (zone_stage.h), and authors into the zone's scratch layer only through this
// context, each write through the layer's recording writer (zone_scratch_layer.h), which records it in the zone's edit
// table, so recorded reads and provenance are complete because of the interface (docs/phase3/node-tree.md
// "Provenance").
class AuthoringContext final : public NodeContext {
 public:
  AuthoringContext(const TreeNode& node, const NodeInputReader& inputs, NodeCache& cache, CookDiagnostics& diagnostics,
                   const std::string& baseDirectory, ZoneWork& zone)
      : NodeContext(node, inputs, cache, diagnostics, baseDirectory), zone_(zone) {}

  // Whether the layer has a prim spec at path, as the chain has left it.
  [[nodiscard]] bool HasPrimSpec(const PXR_NS::SdfPath& path) const;

  // The specifier of the layer's prim spec at path; nothing for none.
  [[nodiscard]] std::optional<PXR_NS::SdfSpecifier> PrimSpecifier(const PXR_NS::SdfPath& path) const;

  // Who last wrote the prim spec at path, from the edit table; null for none.
  [[nodiscard]] const EditAuthor* PrimSpecAuthor(const PXR_NS::SdfPath& path) const;

  // The prims a Prims expression, the node's attributeName, matches on the zone's stage, as the chain has left it, each
  // read recorded. A prim inside an instance isn't matched, since the stage composes the instance's prototype in its
  // place and ignores an edit there, and one a literal path names warns on attributeName, naming the instance
  // (inside-instance), as does, when nothing matches, a wildcard whose fixed prefix is an instance or inside one. An
  // expression that matches nothing else warns on attributeName (no-matched-prims).
  [[nodiscard]] PXR_NS::SdfPathVector MatchPrims(const PXR_NS::SdfPathExpression& expression,
                                                 const PXR_NS::TfToken& attributeName) const;

  // The instance whose prototype the zone's stage composes in place of anything authored under the prim at primPath:
  // the prim itself, if it's an instance, or the instance it's inside; empty for neither. Recorded as a prim read.
  [[nodiscard]] PXR_NS::SdfPath InstanceUnder(const PXR_NS::SdfPath& primPath) const {
    return zone_.stage.InstanceUnder(primPath);
  }

  // Sets an entry of the node's own report data, which the front end reads after the cook.
  void SetReportData(const std::string& key, PXR_NS::VtValue value) const {
    zone_.reportData[NodeId()][key] = std::move(value);
  }

  // What the zone's stage holds at a property's path, as the chain has left it, recorded as a read. The context keeps
  // what it reads, and gives a path it has read again what it kept, updated by this node's own default opinions, so a
  // node that reads all its paths before it authors any authors them as one change: only a read of the stage closes
  // the zone's change block (zone_stage.h). Any write of this node's but one to a property's own fields forgets them,
  // since a prim's type name and applied schemas give its properties.
  [[nodiscard]] PropertyFacts ReadProperty(const PXR_NS::SdfPath& propertyPath) const;

  // Authors a prim spec at path, with its specifier and type name, recorded as this node's, and an over for each
  // ancestor the layer lacks, recorded as this node's for a missing ancestor. A spec already at path takes the
  // specifier and type name in place, keeping its position among its siblings and its other fields.
  void CreatePrimSpec(const PXR_NS::SdfPath& path, PXR_NS::SdfSpecifier specifier, const PXR_NS::TfToken& typeName);

  // Authors each field edits holds on the prim spec at path, each recorded as this node's, in the order
  // PrimMetadataEdits lists them. A prim the layer has no spec for gets an over, as does each ancestor the layer lacks.
  // An earlier node of the chain whose field this replaces warns that it's replaced.
  void SetPrimMetadata(const PXR_NS::SdfPath& path, const PrimMetadataEdits& edits);

  // Applies an API schema to the prim spec at path, item its name with any instance name, such as CollectionAPI:lights,
  // as USD's UsdPrim::AddAppliedSchema edits apiSchemas (docs/phase3/node-tree.md "List edits"): at the end of the
  // explicit items, when the layer's list op is explicit, else at the end of the prepended items, unless it's prepended
  // or appended already. A delete of it stays, since composition applies deletes first, so the pair moves it among the
  // prepended items. Recorded as this node's, with an over for a prim the layer has no spec for, as SetPrimMetadata
  // makes one; an edit that changes nothing authors and records nothing.
  void ApplyApiSchema(const PXR_NS::SdfPath& path, const PXR_NS::TfToken& item);

  // Removes an API schema from the prim spec at path, as USD's UsdPrim::RemoveAppliedSchema does: from the explicit
  // items, when the layer's list op is explicit, else from the prepended and appended items, adding a delete of it.
  // Recorded as ApplyApiSchema records. Refuses a list op with add or reorder items, USD's older forms, as
  // RemoveAppliedSchema does, since they'd still apply it: returns false, having authored nothing.
  [[nodiscard]] bool RemoveApiSchema(const PXR_NS::SdfPath& path, const PXR_NS::TfToken& item);

  // Authors value as the default opinion (the value at the default time) of the attribute at attributePath, recorded
  // as this node's. Authors nothing, returning why, for a relationship there, an attribute of a type USD doesn't know,
  // or a value that doesn't convert.
  // - Its type: an attribute the zone's stage already has, authored or a schema's built-in one, keeps its type,
  //   variability, and custom flag, so the layer never disagrees with what's beneath it, and the layer's spec takes
  //   the stage's type if it differs, as a schema's attribute's can; a new one is created with type, varying and
  //   custom. Reading the stage for this is recorded as a property read.
  // - Its value: value, a socket's value, converted to that type (value_types.h). An asset's relative path is anchored
  //   to the zone's file, so the stage finds what it names before Write, and the write table keeps the path as typed
  //   (docs/phase3/node-tree.md "Provenance").
  // - Its prim: one the layer has no spec for gets an over, as does each ancestor the layer lacks.
  // - Its time samples: any the layer's spec has are cleared, since they'd hide the default at every numeric time.
  // - An earlier node of the chain whose default opinion this replaces warns that it's replaced.
  [[nodiscard]] OpinionResult SetDefaultOpinion(const PXR_NS::SdfPath& attributePath,
                                                const PXR_NS::SdfValueTypeName& type, const PXR_NS::VtValue& value);

  // Authors a value block as the default opinion of the attribute at attributePath, as SetDefaultOpinion authors a
  // value, so the attribute ignores weaker layers' values and time samples, and the spec's own are cleared. Authors
  // nothing, returning why, when the zone's stage has no attribute there to block, or one SetDefaultOpinion refuses.
  [[nodiscard]] OpinionResult BlockDefaultOpinion(const PXR_NS::SdfPath& attributePath);

  // Appends sublayer's identifier to the layer's subLayers, weakest so far, recorded as this node's, item by item. A
  // zone's layer is appended by its anonymous identifier, which the write table records as that zone's, for Write to
  // save as its file, and a file's layer by its identifier, which Write makes relative. A layer the subLayers lists
  // already isn't appended again, since Sdf refuses a duplicate: returns who listed it, which may be this node.
  [[nodiscard]] std::optional<EditAuthor> AppendSublayer(const PXR_NS::SdfLayerHandle& sublayer);

  // Authors one of the layer's metadata fields, such as defaultPrim, recorded as this node's. A field the layer doesn't
  // take is a Tf error, the node's own. An earlier node of the chain whose field this replaces warns that it's
  // replaced.
  void SetLayerMetadata(const PXR_NS::TfToken& field, const PXR_NS::VtValue& value);

 private:
  // Makes one of this node's writes to the layer, the item at key, through the layer's recording writer
  // (ZoneScratchLayer::AuthorEdit), which gives author the spec to write on and records the write; what names the item
  // for a replaced node's warning. Every write the context makes goes through this, AuthorClear, or CreatePrimSpec.
  // Returns whether it was recorded.
  bool AuthorEdit(const EditKey& key, const std::string& what, const SpecEdit& author);

  // As AuthorEdit, for a write that clears the item (ZoneScratchLayer::AuthorClear).
  bool AuthorClear(const EditKey& key, const std::string& what, const SpecEdit& clear);

  // Forgets the property facts ReadProperty keeps, before a write to the item at key, unless the item is one of a
  // property's own fields.
  void ForgetProperties(const EditKey& key);

  // Authors value, already of the attribute's type, as its default opinion, as SetDefaultOpinion describes.
  void AuthorDefaultOpinion(const PXR_NS::SdfPath& attributePath, const PropertyFacts& fields,
                            const PXR_NS::VtValue& value);

  // Edits the item in the apiSchemas of the prim spec at path, applying or removing it, as ApplyApiSchema and
  // RemoveApiSchema describe; false for a removal it refuses.
  bool EditApiSchemas(const PXR_NS::SdfPath& path, const PXR_NS::TfToken& item, bool apply);

  ZoneWork& zone_;
  mutable std::map<PXR_NS::SdfPath, PropertyFacts> properties_;  // what ReadProperty has read, kept up to date
};

}  // namespace proscenium
