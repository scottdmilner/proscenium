// The contexts a node's function gets, one per role (node_roles.h). A node reaches the tree, its stage, and its layer
// only through its context: its inputs with the definitions' defaults for unauthored ones, its diagnostics, and its
// cache (docs/plans/cook-module.md "The package"). Each role's context gains what that role reaches as the plan's
// steps add it.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/dictionary.h>
#include <pxr/base/vt/value.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/layer.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/pathExpression.h>
#include <pxr/usd/sdf/primSpec.h>
#include <pxr/usd/sdf/types.h>
#include <pxr/usd/sdf/valueTypeName.h>
#include <pxr/usd/usd/stage.h>

#include <any>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include "cook_diagnostics.h"
#include "edit_table.h"
#include "layer_copies.h"
#include "node_graph.h"
#include "node_input_reader.h"
#include "node_roles.h"
#include "tree_reading.h"
#include "zone_stage.h"

namespace proscenium {

// What one node keeps between cooks, by key, such as an array converted from Blender's buffer. Nodes keep no state
// of their own; this cache belongs to the cook, keyed by node ID, so reuse and the differential test see it.
class NodeCache {
 public:
  // The entry at key, made empty when it's missing or holds another type.
  template <class T>
  T& Get(const std::string& key) {
    std::any& entry = entries_[key];
    if (entry.type() != typeid(T)) entry = T{};
    return std::any_cast<T&>(entry);
  }

  // Drops the entry at key, if any, and what it holds.
  void Erase(const std::string& key) { entries_.erase(key); }

 private:
  std::unordered_map<std::string, std::any> entries_;
};

// A node's inputs as the tree gives them: a linked input's value from the output its link traces back to, an
// unlinked one's authored value, or its definition's default.
class TreeInputReader final : public NodeInputReader {
 public:
  // Looks up the value another node's output committed earlier in the current cook. It returns an empty VtValue when
  // that node committed nothing to the output, for example because it didn't run.
  using OutputValues = std::function<PXR_NS::VtValue(const OutputRef&)>;

  TreeInputReader(const TreeNodes& tree, const NodeGraph& graph, std::size_t node, OutputValues valueOf)
      : tree_(tree), graph_(graph), node_(node), valueOf_(std::move(valueOf)) {}

 protected:
  [[nodiscard]] PXR_NS::VtValue Read(const PXR_NS::TfToken& attributeName) const override;
  [[nodiscard]] std::vector<PXR_NS::VtValue> ReadAll(const PXR_NS::TfToken& attributeName) const override;
  [[nodiscard]] bool IsAuthored(const PXR_NS::TfToken& attributeName) const override;

 private:
  const TreeNodes& tree_;
  const NodeGraph& graph_;
  std::size_t node_;
  OutputValues valueOf_;
};

// What every context gives its node: its ID, its inputs, its diagnostics, and its cache.
class NodeContext {
 public:
  // baseDirectory is the cook's, for // paths; empty for none.
  NodeContext(const TreeNode& node, const NodeInputReader& inputs, NodeCache& cache, CookDiagnostics& diagnostics,
              const std::string& baseDirectory)
      : node_(node), inputs_(inputs), cache_(cache), diagnostics_(diagnostics), baseDirectory_(baseDirectory) {}

  [[nodiscard]] const std::string& NodeId() const { return node_.id; }
  [[nodiscard]] const NodeInputReader& Inputs() const { return inputs_; }

  // Whether the node's input has a link, though the link may bring nothing.
  [[nodiscard]] bool IsLinked(const PXR_NS::TfToken& attributeName) const {
    return node_.links.find(attributeName) != node_.links.end();
  }

  // The path a Path property names, as USD's resolver takes it (docs/phase3/node-tree.md "The tree as plain data"):
  // a // path joined to the base directory, and any other as written. A // path with no base directory is an error,
  // and nothing; a ./ or ../ path (or .\ or ..\) warns, since it resolves against the process's working directory.
  [[nodiscard]] std::optional<std::string> ExpandPath(const std::string& path,
                                                      const PXR_NS::TfToken& attributeName) const;

  // The path of the node's attribute in the tree's layer, which a diagnostic about it concerns.
  [[nodiscard]] PXR_NS::SdfPath AttributePath(const PXR_NS::TfToken& attributeName) const {
    return node_.spec->GetPath().AppendProperty(attributeName);
  }

  // Reports a problem on the node; sourcePath is the path in the tree's layer it concerns, if it has one.
  void ReportError(DiagnosticCode code, std::string message, PXR_NS::SdfPath sourcePath = {}) const {
    diagnostics_.AddNode(node_.id, Severity::kError, code, std::move(message), std::move(sourcePath));
  }
  void ReportWarning(DiagnosticCode code, std::string message, PXR_NS::SdfPath sourcePath = {}) const {
    diagnostics_.AddNode(node_.id, Severity::kWarning, code, std::move(message), std::move(sourcePath));
  }

  // The node's cached entry at key, kept between cooks while the node keeps its ID and type.
  template <class T>
  [[nodiscard]] T& Cache(const std::string& key) const {
    return cache_.Get<T>(key);
  }

 protected:
  [[nodiscard]] CookDiagnostics& Diagnostics() const { return diagnostics_; }

 private:
  const TreeNode& node_;
  const NodeInputReader& inputs_;
  NodeCache& cache_;
  CookDiagnostics& diagnostics_;
  const std::string& baseDirectory_;
};

// A value node's context, and a chain node's for its value outputs: its inputs, with no stage and no layer.
class ValueContext final : public NodeContext {
 public:
  using NodeContext::NodeContext;
};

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

// What a zone's task authors into and reads, which its chain's nodes and its end reach through their context: its
// scratch layer and its stage, its tables, and the file its begin saves it to.
struct ZoneWork {
  PXR_NS::SdfLayerHandle layer;  // the scratch layer
  ZoneStage& stage;
  EditTable& edits;
  WriteTable& writes;
  std::string file;  // as USD's resolver identifies it; empty for none
  // Each chain node's and the end's own report data, by node ID, which the cook's result gets once the zone's task
  // ends, however it ends, so a node that ran reports it even when a later node stops the chain.
  std::map<std::string, PXR_NS::VtDictionary>& reportData;
};

// One step of a zone's chain, which runs inside its zone's task, or a zone's end finishing it. It reads the zone's
// stage only through the recording reader (zone_stage.h), and authors into the zone's scratch layer only through this
// context, which records each write in the zone's edit table, so recorded reads and provenance are complete because
// of the interface (docs/phase3/node-tree.md "Provenance").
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
  // the zone's change block (zone_stage.h). A prim spec this node creates or retypes forgets them, since its type
  // gives its properties.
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

  // Authors one of the layer's metadata fields, such as defaultPrim, recorded as this node's. A field the layer doesn't
  // take is a Tf error, the node's own.
  void SetLayerMetadata(const PXR_NS::TfToken& field, const PXR_NS::VtValue& value);

 private:
  // The prim spec at path, made as an over when the layer lacks it, with an over for each ancestor it lacks, each
  // recorded as this node's for a missing ancestor; null when Sdf refuses it, with its Tf error the node's own.
  PXR_NS::SdfPrimSpecHandle EnsurePrimSpec(const PXR_NS::SdfPath& path);

  // Authors value, already of the attribute's type, as its default opinion, as SetDefaultOpinion describes.
  void AuthorDefaultOpinion(const PXR_NS::SdfPath& attributePath, const PropertyFacts& fields,
                            const PXR_NS::VtValue& value);

  // The prim spec at path, as EnsurePrimSpec makes it, recorded as this node's when the layer had none.
  PXR_NS::SdfPrimSpecHandle EditedPrimSpec(const PXR_NS::SdfPath& path);

  // Edits the item in the apiSchemas of the prim spec at path, applying or removing it, as ApplyApiSchema and
  // RemoveApiSchema describe; false for a removal it refuses.
  bool EditApiSchemas(const PXR_NS::SdfPath& path, const PXR_NS::TfToken& item, bool apply);

  // Records this node as author's entry's last writer, warning the node it replaces, if an earlier node of the chain
  // wrote it: what replaces names the entry, such as "the kind of /World/Chair". A Template's entry is where the zone
  // starts, replaced without a warning.
  void Replace(EditAuthor& author, const std::string& what);

  // The path as the layer holds it: a relative path anchored to the zone's file, recorded in the write table.
  std::string AnchoredAssetPath(const std::string& typed);

  ZoneWork& zone_;
  mutable std::map<PXR_NS::SdfPath, PropertyFacts> properties_;  // what ReadProperty has read, kept up to date
};

// The Stage Outputs' stages a cook returns, each keyed by node ID.
using StagesByNode = std::map<std::string, PXR_NS::UsdStageRefPtr>;

// A task of its own: it commits its outputs for the tasks downstream of it, and a Stage Output or the active Viewer
// its stage.
class TaskContext final : public NodeContext {
 public:
  TaskContext(const TreeNode& node, const NodeInputReader& inputs, NodeCache& cache, CookDiagnostics& diagnostics,
              const std::string& baseDirectory, NodeOutputs& outputs, StagesByNode& stageOutputs,
              PXR_NS::UsdStageRefPtr& viewerStage)
      : NodeContext(node, inputs, cache, diagnostics, baseDirectory),
        outputs_(outputs),
        stageOutputs_(stageOutputs),
        viewerStage_(viewerStage) {}

  // Commits the node's outputs, as its generated Write<Type>Outputs gives them.
  void SetOutputs(NodeOutputs outputs) const { outputs_ = std::move(outputs); }

  // Returns stage as the cook's stage for this Stage Output.
  void SetStageOutput(PXR_NS::UsdStageRefPtr stage) const { stageOutputs_[NodeId()] = std::move(stage); }

  // Returns stage as the cook's Viewer stage; only the active Viewer runs.
  void SetViewerStage(PXR_NS::UsdStageRefPtr stage) const { viewerStage_ = std::move(stage); }

 private:
  NodeOutputs& outputs_;
  StagesByNode& stageOutputs_;
  PXR_NS::UsdStageRefPtr& viewerStage_;
};

}  // namespace proscenium
