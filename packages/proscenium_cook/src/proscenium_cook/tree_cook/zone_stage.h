// A zone's stage, which its chain's nodes check and search against, and the recording reader they read it through
// (docs/phase3/node-tree.md "The zone's stage", "Cooking the layers"): the zone's layer as the chain has left it, over
// the zone's context, which is empty until zones have one. Each read is recorded, by kind and path, so a zone's output
// depends only on its content, its Template, and its recorded reads, and reuse can tell which changes reach it.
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
#include <pxr/usd/sdf/types.h>
#include <pxr/usd/sdf/valueTypeName.h>
#include <pxr/usd/usd/stage.h>

#include <optional>
#include <set>
#include <vector>

namespace proscenium {

// A zone's recorded reads, by kind and path. A prim read is whether a prim exists at its path, and a property read
// whether a property does, and its type. The other kinds join with the nodes that make them: subtrees with Match
// Prims, values with Set Transform, and layer metadata.
struct ReadTable {
  std::set<PXR_NS::SdfPath> prims;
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

// What a Prims expression matches on the stage.
struct PrimMatches {
  PXR_NS::SdfPathVector matched;       // the prims it matches
  std::vector<InstanceProxy> skipped;  // the prims it names inside an instance, which it doesn't match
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

  // Opens the change block, if a read closed it, before a write to the layer.
  void OpenChangeBlock();

  // The prims a Prims expression matches. A single prim path matches the prim there, if the stage has one, recorded as
  // a prim read; any other expression matches nothing until Match Prims brings matching (docs/plans/cook-module.md
  // step 10). A prim inside an instance, an instance proxy, isn't matched, as USD's default predicate leaves it out,
  // but is listed, for the caller to report.
  [[nodiscard]] PrimMatches MatchPrims(const PXR_NS::SdfPathExpression& expression);

  // The instance whose prototype the stage composes in place of anything authored under the prim at primPath: the
  // prim itself, if it's an instance, or the instance it's inside; empty for neither, or no prim. Recorded as a prim
  // read.
  [[nodiscard]] PXR_NS::SdfPath InstanceUnder(const PXR_NS::SdfPath& primPath);

  // What the stage holds at a property's path, recorded as a property read.
  [[nodiscard]] PropertyFacts ReadProperty(const PXR_NS::SdfPath& propertyPath);

  [[nodiscard]] const ReadTable& Reads() const { return reads_; }

 private:
  // Closes the change block, so Sdf sends the layer's changes and the stage composes them before it's read. Every read
  // calls it first, and only a read reaches Composed.
  void CloseChangeBlock();
  const PXR_NS::UsdStageRefPtr& Composed();

  PXR_NS::SdfLayerHandle layer_;
  std::optional<PXR_NS::SdfChangeBlock> changeBlock_;
  PXR_NS::UsdStageRefPtr stage_;  // null until the first read
  ReadTable reads_;
};

}  // namespace proscenium
