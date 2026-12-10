#include "verification.h"

#include <pxr/base/tf/token.h>
#include <pxr/usd/sdf/attributeSpec.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/primSpec.h>
#include <pxr/usd/sdf/propertySpec.h>
#include <pxr/usd/sdf/schema.h>
#include <pxr/usd/usd/attribute.h>
#include <pxr/usd/usd/prim.h>
#include <pxr/usd/usd/primTypeInfo.h>

#include <algorithm>
#include <cstddef>
#include <map>
#include <optional>
#include <string>
#include <vector>

#include "list_op_values.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// A prim's apiSchemas field, made once, on first use.
const TfToken& ApiSchemas() {
  static const TfToken field("apiSchemas");
  return field;
}

// An edit a stronger opinion hides, and the layer that holds the opinion.
struct HiddenEdit {
  std::string what;  // such as "the default opinion of /World/Ball.radius"
  SdfLayerHandle by;
};

// The strongest spec of specs that holds any of fields, or null for none, and whether it's the zone's own at path.
template <class Spec>
Spec StrongestHolding(const std::vector<Spec>& specs, const std::vector<TfToken>& fields) {
  for (const Spec& spec : specs) {
    for (const TfToken& field : fields) {
      if (spec->HasField(field)) return spec;
    }
  }
  return Spec();
}

// Whether specs holds the zone layer's own spec at path: only then does the stage compose the zone's opinion there.
template <class Spec>
bool HoldsZoneSpec(const std::vector<Spec>& specs, const SdfLayerHandle& zoneLayer, const SdfPath& path) {
  return std::any_of(specs.begin(), specs.end(),
                     [&](const Spec& spec) { return spec->GetLayer() == zoneLayer && spec->GetPath() == path; });
}

// The layer whose opinion hides the zone's default opinion of the attribute at path; null when none does.
SdfLayerHandle HidingDefault(const UsdStageRefPtr& stage, const SdfLayerHandle& zoneLayer, const SdfPath& path) {
  const UsdAttribute attribute = stage->GetAttributeAtPath(path);
  if (!attribute) return {};
  const SdfPropertySpecHandleVector specs = attribute.GetPropertyStack();
  if (!HoldsZoneSpec(specs, zoneLayer, path)) return {};
  // A stronger layer's time samples hide a default at every numeric time, as its default does at the default time.
  const SdfPropertySpecHandle strongest = StrongestHolding(specs, {SdfFieldKeys->Default, SdfFieldKeys->TimeSamples});
  if (!strongest || strongest->GetLayer() == zoneLayer) return {};
  return strongest->GetLayer();
}

// The layer whose opinion hides the zone's opinion of a prim metadata field at path; null when none does.
SdfLayerHandle HidingField(const UsdStageRefPtr& stage, const SdfLayerHandle& zoneLayer, const SdfPath& path,
                           const TfToken& field) {
  const UsdPrim prim = stage->GetPrimAtPath(path);
  if (!prim) return {};
  const SdfPrimSpecHandleVector specs = prim.GetPrimStack();
  if (!HoldsZoneSpec(specs, zoneLayer, path)) return {};
  const SdfPrimSpecHandle strongest = StrongestHolding(specs, {field});
  if (!strongest || strongest->GetLayer() == zoneLayer) return {};
  return strongest->GetLayer();
}

// The layer whose apiSchemas hides the zone's edit of item at path, applying or removing it; null when none does.
SdfLayerHandle HidingApiSchema(const UsdStageRefPtr& stage, const SdfLayerHandle& zoneLayer, const SdfPath& path,
                               const std::string& item) {
  const UsdPrim prim = stage->GetPrimAtPath(path);
  if (!prim) return {};
  const SdfPrimSpecHandleVector specs = prim.GetPrimStack();
  if (!HoldsZoneSpec(specs, zoneLayer, path)) return {};
  const SdfTokenListOp* listOp = HeldTokenListOp(zoneLayer->GetField(path, ApiSchemas()));
  if (listOp == nullptr) return {};
  const TfToken token(item);
  const auto lists = [&](const TfTokenVector& items) {
    return std::find(items.begin(), items.end(), token) != items.end();
  };
  const bool removes = lists(listOp->GetDeletedItems());
  const bool composed = lists(prim.GetPrimTypeInfo().GetAppliedAPISchemas());
  if (removes != composed) return {};
  // The strongest layer above the zone's whose apiSchemas name the item, or, for an explicit list, any.
  for (const SdfPrimSpecHandle& spec : specs) {
    if (spec->GetLayer() == zoneLayer) break;
    if (!spec->HasField(ApiSchemas())) continue;
    const SdfTokenListOp* stronger = HeldTokenListOp(spec->GetField(ApiSchemas()));
    if (stronger == nullptr) continue;
    if (stronger->IsExplicit() || lists(stronger->GetDeletedItems()) || lists(stronger->GetPrependedItems()) ||
        lists(stronger->GetAppendedItems())) {
      return spec->GetLayer();
    }
  }
  return {};
}

// The edit at key, if a node authored it and a stronger opinion on stage hides it.
std::optional<HiddenEdit> Hidden(const UsdStageRefPtr& stage, const SdfLayerHandle& zoneLayer, const EditKey& key) {
  const std::string& path = key.path.GetString();
  if (key.path.IsPropertyPath()) {
    if (key.field != SdfFieldKeys->Default) return std::nullopt;
    if (const SdfLayerHandle by = HidingDefault(stage, zoneLayer, key.path)) {
      return HiddenEdit{"the default opinion of " + path, by};
    }
    return std::nullopt;
  }
  if (!key.path.IsPrimPath()) return std::nullopt;  // the layer's own metadata, and its sublayers
  if (key.field == ApiSchemas() && !key.item.empty()) {
    if (const SdfLayerHandle by = HidingApiSchema(stage, zoneLayer, key.path, key.item)) {
      return HiddenEdit{key.item + " in the apiSchemas of " + path, by};
    }
    return std::nullopt;
  }
  static const std::vector<TfToken> fields{SdfFieldKeys->TypeName, SdfFieldKeys->Active, SdfFieldKeys->Kind,
                                           SdfFieldKeys->Instanceable};
  if (std::find(fields.begin(), fields.end(), key.field) == fields.end()) return std::nullopt;
  if (const SdfLayerHandle by = HidingField(stage, zoneLayer, key.path, key.field)) {
    return HiddenEdit{"the " + key.field.GetString() + " of " + path, by};
  }
  return std::nullopt;
}

// How a warning names the layer that holds a stronger opinion: a zone's by its begin, the session layer as one.
std::string LayerName(const SdfLayerHandle& layer, const UsdStageRefPtr& stage, const LayerRegistry& layers) {
  if (const std::optional<ZoneLayer> zone = layers.Find(layer); zone && zone->kind == ZoneLayerKind::kZoneLayer) {
    return "the zone \"" + zone->zone.beginId + "\"'s layer";
  }
  if (layer == stage->GetSessionLayer()) return "the stage's session layer";
  return "@" + layer->GetIdentifier() + "@";
}

}  // namespace

void VerifyZone(const std::string& outputId, const UsdStageRefPtr& stage, const ZoneState& zone,
                const LayerRegistry& layers, CookDiagnostics& diagnostics) {
  const SdfLayerHandle zoneLayer = zone.layer;
  const SdfLayerHandleVector used = stage->GetUsedLayers();
  if (std::find(used.begin(), used.end(), zoneLayer) == used.end()) return;
  // Each node's hidden edits, in the edit table's order, so its first is the same every cook.
  std::map<std::string, std::vector<HiddenEdit>> hidden;
  for (const auto& [key, author] : zone.edits) {
    if (author.kind != EditKind::kAuthored || key.field.IsEmpty()) continue;
    if (std::optional<HiddenEdit> edit = Hidden(stage, zoneLayer, key)) hidden[author.nodeId].push_back(*edit);
  }
  for (const auto& [nodeId, nodeEdits] : hidden) {
    const HiddenEdit& first = nodeEdits.front();
    const std::string by = LayerName(first.by, stage, layers);
    std::string message;
    if (nodeEdits.size() == 1) {
      message = first.what;
      message += " is hidden in \"" + outputId + "\"'s stage by a stronger opinion in ";
    } else {
      message = std::to_string(nodeEdits.size());
      message += " of the node's edits are hidden in \"" + outputId + "\"'s stage by stronger opinions: the first, ";
      message += first.what;
      message += ", by ";
    }
    message += by;
    diagnostics.AddNode(nodeId, Severity::kWarning, DiagnosticCode::kHiddenEdit, message);
  }
}

}  // namespace proscenium
