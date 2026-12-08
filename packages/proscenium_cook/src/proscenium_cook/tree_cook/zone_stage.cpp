#include "zone_stage.h"

#include <pxr/usd/usd/attribute.h>
#include <pxr/usd/usd/prim.h>
#include <pxr/usd/usd/property.h>

#include <string>
#include <utility>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

ZoneStage::ZoneStage(SdfLayerHandle layer) : layer_(std::move(layer)) { changeBlock_.emplace(); }

ZoneStage::~ZoneStage() {
  changeBlock_.reset();
  stage_ = nullptr;
}

void ZoneStage::OpenChangeBlock() {
  if (!changeBlock_) changeBlock_.emplace();
}

void ZoneStage::CloseChangeBlock() { changeBlock_.reset(); }

const UsdStageRefPtr& ZoneStage::Composed() {
  // The zone's layer is the stage's root, with no session layer, so the stage holds the layer's opinions alone, until
  // zones have a context (docs/plans/cook-module.md step 12). Nodes read the zone's layer metadata from the layer, not
  // from the stage's root layer. Every payload is loaded, as a Stage Output's are.
  if (!stage_) stage_ = UsdStage::Open(layer_, SdfLayerHandle(), UsdStage::LoadAll);
  return stage_;
}

SdfPathVector ZoneStage::MatchPrims(const SdfPathExpression& expression) {
  CloseChangeBlock();
  // Only a single absolute prim path matches until step 10; it's read whether or not the prim exists, since a prim
  // made there later changes what the node edits.
  const std::string& text = expression.GetText();
  if (text.empty() || !SdfPath::IsValidPathString(text)) return {};
  const SdfPath path(text);
  if (!path.IsAbsolutePath() || !path.IsPrimPath()) return {};
  reads_.prims.insert(path);
  if (!Composed()->GetPrimAtPath(path)) return {};
  return {path};
}

PropertyFacts ZoneStage::ReadProperty(const SdfPath& propertyPath) {
  CloseChangeBlock();
  reads_.properties.insert(propertyPath);
  PropertyFacts facts;
  const UsdPrim prim = Composed()->GetPrimAtPath(propertyPath.GetPrimPath());
  const UsdProperty property = prim ? prim.GetProperty(propertyPath.GetNameToken()) : UsdProperty();
  // No property there: a new attribute's.
  if (!property) return facts;
  facts.exists = true;
  // A relationship: no attribute's facts.
  const auto attribute = property.As<UsdAttribute>();
  if (!attribute) return facts;
  facts.isAttribute = true;
  facts.typeName = attribute.GetTypeName();
  facts.variability = attribute.GetVariability();
  facts.custom = attribute.IsCustom();
  return facts;
}

}  // namespace proscenium
