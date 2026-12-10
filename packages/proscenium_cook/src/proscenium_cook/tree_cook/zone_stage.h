// A zone's stage, which its chain's nodes check and search against, and the recording reader they read it through
// (docs/phase3/node-tree.md "The zone's stage", "Cooking the layers"): the zone's layer as the chain has left it, over
// the zone's context, if it has one. Each read is recorded, by kind and path, so a zone's output depends only on its
// content, its Template, and its recorded reads, and reuse can tell which changes reach it.
//
// It also holds the zone's SdfChangeBlock, which a read splits: a stage composing the layer can't be read while the
// block is open, so each read closes it first, and the next write opens it again. Each run of authoring between reads
// is then one change for Sdf, and every read sees all the authoring before it.
#pragma once

#include <pxr/pxr.h>
#include <pxr/usd/sdf/changeBlock.h>
#include <pxr/usd/sdf/layer.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/pathExpression.h>
#include <pxr/usd/sdf/pathPattern.h>
#include <pxr/usd/sdf/types.h>
#include <pxr/usd/sdf/valueTypeName.h>
#include <pxr/usd/usd/stage.h>

#include <optional>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include "composition_errors.h"

namespace proscenium {

// A zone's recorded reads, by kind and path. A prim read is whether a prim exists at its path, a subtree read which
// prims exist at or below it, and what they are, and a property read whether a property exists, and its type. The
// other kinds join with the nodes that make them: values with Set Transform, and layer metadata.
struct ReadTable {
  std::set<PXR_NS::SdfPath> prims;
  std::set<PXR_NS::SdfPath> subtrees;
  std::set<PXR_NS::SdfPath> properties;
};

// What the zone's stage holds at a property's path: an authored attribute, or a schema's built-in one.
struct PropertyFacts {
  bool exists = false;
  bool isAttribute = false;  // false for a relationship
  PXR_NS::SdfValueTypeName typeName;
  PXR_NS::SdfVariability variability = PXR_NS::SdfVariabilityVarying;
  bool custom = true;  // false for a schema's attribute, built in or applied
};

// A prim an expression names inside an instance, which the stage composes from the instance's prototype.
struct InstanceProxy {
  PXR_NS::SdfPath path;      // the prim the expression names
  PXR_NS::SdfPath instance;  // the instance it's inside
};

// A wildcard pattern whose fixed prefix is an instance, or inside one, so it can reach only prims the stage composes
// from the instance's prototype, which it doesn't match.
struct PatternInsideInstance {
  std::string pattern;       // the pattern's text, such as /World/Instance/Lamp*
  PXR_NS::SdfPath instance;  // the instance its prefix is, or is inside
};

// What a Prims expression matches on the stage.
struct PrimMatches {
  PXR_NS::SdfPathVector matched;       // the prims it matches
  std::vector<InstanceProxy> skipped;  // the prims it names inside an instance, which it doesn't match
  // When it matches nothing, its wildcard patterns that reach only into an instance.
  std::vector<PatternInsideInstance> patternsInsideInstances;
  // An expression the stage can't evaluate, one that isn't complete or whose predicates don't link, matches nothing.
  // The shared checks report it (invalid-prims-expression), so it isn't also warned of as matching nothing.
  bool unevaluable = false;
};

class ZoneStage {
 public:
  // Composes layer, the zone's scratch layer, once a node first reads it. The change block starts open.
  explicit ZoneStage(PXR_NS::SdfLayerHandle layer);
  // Closes the change block before dropping the stage, so no stage outlives an open block.
  ~ZoneStage();
  ZoneStage(const ZoneStage&) = delete;
  ZoneStage& operator=(const ZoneStage&) = delete;
  ZoneStage(ZoneStage&&) = delete;
  ZoneStage& operator=(ZoneStage&&) = delete;

  // Gives the zone its context, the layer its stage composes under the zone's layer, before any read; null for none.
  void SetContext(PXR_NS::SdfLayerHandle context) { context_ = std::move(context); }

  // Opens the change block, if a read closed it, before a write to the layer.
  void OpenChangeBlock();

  // The prims a complete Prims expression matches, in the stage's order: at a literal prim path, any prim the stage
  // has, and otherwise an active, loaded, non-abstract one, whether or not a def defines it; an incomplete one,
  // relative or with references, matches nothing. Each of its patterns is recorded: a literal prim
  // path, such as /World/Chair, as a prim read, and any other as a subtree read at its fixed prefix, /World/Set for
  // /World/Set//Lamp*, or at / for an expression with a complement. A prim inside an instance, an instance proxy,
  // isn't matched, since the stage composes its instance's prototype in its place; one a literal path names, and the
  // expression matches, is listed, for the caller to report, and so, when nothing matches, is each wildcard pattern
  // whose fixed prefix is an instance or inside one, which can reach only such prims.
  [[nodiscard]] PrimMatches MatchPrims(const PXR_NS::SdfPathExpression& expression);

  // The instance whose prototype the stage composes in place of anything authored under the prim at primPath: the
  // prim itself, if it's an instance, or the instance it's inside; empty for neither, or no prim. Recorded as a prim
  // read.
  [[nodiscard]] PXR_NS::SdfPath InstanceUnder(const PXR_NS::SdfPath& primPath);

  // What the stage holds at a property's path, recorded as a property read.
  [[nodiscard]] PropertyFacts ReadProperty(const PXR_NS::SdfPath& propertyPath);

  // The composition errors the stage reports, as the chain has left the layer, if a node has read it; none otherwise,
  // since composing it only for this would cost each zone a composition no one else needs.
  [[nodiscard]] std::vector<CompositionError> CompositionErrors();

  [[nodiscard]] const ReadTable& Reads() const { return reads_; }

 private:
  // Closes the change block, so Sdf sends the layer's changes and the stage composes them before it's read. Every read
  // calls it first, and only a read reaches Composed.
  void CloseChangeBlock();
  // A complete expression's prim patterns: its literal prim paths, and the rest, its wildcards.
  struct ExpressionPatterns {
    PXR_NS::SdfPathVector literals;
    std::vector<PXR_NS::SdfPathPattern> wildcards;
  };
  // Records the reads that what a complete expression matches depends on, and returns its prim patterns.
  ExpressionPatterns RecordReads(const PXR_NS::SdfPathExpression& expression);
  const PXR_NS::UsdStageRefPtr& Composed();

  PXR_NS::SdfLayerHandle layer_;
  PXR_NS::SdfLayerHandle context_;  // null for none
  PXR_NS::SdfLayerRefPtr root_;     // the stage's root over a context (context_stacks.h); null for none
  std::optional<PXR_NS::SdfChangeBlock> changeBlock_;
  PXR_NS::UsdStageRefPtr stage_;  // null until the first read
  ReadTable reads_;
};

}  // namespace proscenium
