#include "source_facts.h"

#include <pxr/base/gf/vec3d.h>
#include <pxr/base/vt/array.h>
#include <pxr/imaging/hd/extentSchema.h>
#include <pxr/imaging/hd/retainedDataSource.h>
#include <pxr/usd/usdGeom/boundable.h>
#include <pxr/usd/usdGeom/gprim.h>
#include <pxr/usd/usdGeom/imageable.h>
#include <pxr/usd/usdGeom/mesh.h>
#include <pxr/usd/usdGeom/nurbsPatch.h>
#include <pxr/usd/usdGeom/pointBased.h>
#include <pxr/usd/usdGeom/pointInstancer.h>
#include <pxr/usd/usdGeom/tokens.h>
#include <pxr/usd/usdGeom/xformable.h>
#include <pxr/usdImaging/usdImaging/dataSourceAttribute.h>

#include <vector>

#include "translators/translators.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

const TfToken& SourceInfoTokens::Schema() {
  static const TfToken token("prosceniumSource");
  return token;
}

const TfToken& SourceInfoTokens::IsGprim() {
  static const TfToken token("isGprim");
  return token;
}

const TfToken& SourceInfoTokens::ResetsXformStack() {
  static const TfToken token("resetsXformStack");
  return token;
}

const TfToken& SourceInfoTokens::InstancePrototype() {
  static const TfToken token("instancePrototype");
  return token;
}

const TfToken& SourceInfoTokens::UsdType() {
  static const TfToken token("usdType");
  return token;
}

const TfToken& SourceInfoTokens::PointIds() {
  static const TfToken token("pointIds");
  return token;
}

const TfToken& SourceInfoTokens::PointPrototypeOrigins() {
  static const TfToken token("pointPrototypeOrigins");
  return token;
}

const TfToken& SourceInfoTokens::AuthoredExtent() {
  static const TfToken token("authoredExtent");
  return token;
}

HdContainerDataSourceHandle SourceInfo(const UsdPrim& prim, bool imaged,
                                       const UsdImagingDataSourceStageGlobals& globals) {
  TfTokenVector names;
  std::vector<HdDataSourceBaseHandle> values;
  const HdDataSourceBaseHandle yes = HdRetainedTypedSampledDataSource<bool>::New(true);
  // A HermiteCurves is a gprim Hydra has no adapter data for, so the planner can still give it a placeholder.
  if (!imaged && prim.IsA<UsdGeomGprim>()) {
    names.push_back(SourceInfoTokens::IsGprim());
    values.push_back(yes);
  }
  // WORKAROUND for OpenUSD #862 (ResetsBelow in instancing.h): Hydra marks every flattened transform as resetting the
  // stack, so only USD can say which prims reset it.
  if (const UsdGeomXformable xformable{prim}; xformable && xformable.GetResetXformStack()) {
    names.push_back(SourceInfoTokens::ResetsXformStack());
    values.push_back(yes);
  }
  if ((prim.IsA<UsdGeomGprim>() && !prim.IsA<UsdGeomMesh>()) || prim.IsA<UsdGeomPointInstancer>()) {
    names.push_back(SourceInfoTokens::UsdType());
    values.push_back(HdRetainedTypedSampledDataSource<TfToken>::New(prim.GetTypeName()));
  }
  if (const UsdGeomPointInstancer instancer{prim}) {
    SdfPathVector prototypes;
    instancer.GetPrototypesRel().GetForwardedTargets(&prototypes);
    VtArray<TfToken> origins;
    origins.reserve(prototypes.size());
    for (const SdfPath& path : prototypes) origins.push_back(path.GetToken());
    names.push_back(SourceInfoTokens::PointPrototypeOrigins());
    values.push_back(HdRetainedTypedSampledDataSource<VtArray<TfToken>>::New(origins));
    if (const UsdAttribute ids = instancer.GetIdsAttr(); ids && ids.HasAuthoredValue()) {
      names.push_back(SourceInfoTokens::PointIds());
      values.push_back(UsdImagingDataSourceAttributeNew(
          ids, globals, prim.GetPath(), HdDataSourceLocator(SourceInfoTokens::Schema(), SourceInfoTokens::PointIds())));
    }
  }
  if (ComputesExtent(prim)) {
    if (const UsdAttribute extent = UsdGeomBoundable(prim).GetExtentAttr(); extent && extent.HasAuthoredValue()) {
      names.push_back(SourceInfoTokens::AuthoredExtent());
      values.push_back(UsdImagingDataSourceAttributeNew(
          extent, globals, prim.GetPath(),
          HdDataSourceLocator(SourceInfoTokens::Schema(), SourceInfoTokens::AuthoredExtent())));
    }
  }
  if (prim.IsInstance()) {
    names.push_back(SourceInfoTokens::InstancePrototype());
    values.push_back(HdRetainedTypedSampledDataSource<TfToken>::New(prim.GetPrototype().GetPath().GetToken()));
  }
  // Authored opinions only: the fallbacks depend on having no opinion anywhere up the hierarchy.
  if (const UsdGeomImageable imageable{prim}) {
    for (const TfToken& purpose : {UsdGeomTokens->guide, UsdGeomTokens->proxy, UsdGeomTokens->render}) {
      const UsdAttribute attribute = imageable.GetPurposeVisibilityAttr(purpose);
      if (!attribute || !attribute.HasAuthoredValue()) continue;
      names.push_back(purpose);
      values.push_back(UsdImagingDataSourceAttributeNew(attribute, globals, prim.GetPath(),
                                                        HdDataSourceLocator(SourceInfoTokens::Schema(), purpose)));
    }
  }
  AppendTranslatorSourceFacts(prim, globals, HdDataSourceLocator(SourceInfoTokens::Schema()), names, values);
  if (names.empty()) return nullptr;
  return HdRetainedContainerDataSource::New(names.size(), names.data(), values.data());
}

// Point instancers aren't gprims, and USD has no extent computation for a volume: theirs would mean evaluating
// prototypes or reading field files merely for a placeholder.
bool ComputesExtent(const UsdPrim& prim) { return prim.IsA<UsdGeomGprim>() && !prim.IsA<UsdGeomMesh>(); }

bool FactReadsProperty(const UsdPrim& prim, const TfToken& property) {
  if (!prim) return false;
  if (property == UsdGeomTokens->guideVisibility || property == UsdGeomTokens->proxyVisibility ||
      property == UsdGeomTokens->renderVisibility || property == UsdGeomTokens->xformOpOrder)
    return true;
  if (property == UsdGeomTokens->ids && prim.IsA<UsdGeomPointInstancer>()) return true;
  return ComputesExtent(prim) || TranslatorFactReadsProperty(prim, property);
}

HdContainerDataSourceHandle ComputedExtent(const UsdPrim& prim, UsdTimeCode time) {
  if (!ComputesExtent(prim)) return nullptr;
  VtVec3fArray extent;
  if (!UsdGeomBoundable::ComputeExtentFromPlugins(UsdGeomBoundable(prim), time, &extent) || extent.size() != 2)
    return nullptr;
  return HdRetainedContainerDataSource::New(
      HdExtentSchema::GetSchemaToken(), HdExtentSchema::Builder()
                                            .SetMin(HdRetainedTypedSampledDataSource<GfVec3d>::New(GfVec3d(extent[0])))
                                            .SetMax(HdRetainedTypedSampledDataSource<GfVec3d>::New(GfVec3d(extent[1])))
                                            .Build());
}

}  // namespace proscenium
