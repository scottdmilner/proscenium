#include "mesh_translator.h"

#include <pxr/base/gf/range3d.h>
#include <pxr/base/gf/vec3d.h>
#include <pxr/base/work/loops.h>
#include <pxr/imaging/hd/geomSubsetSchema.h>
#include <pxr/imaging/hd/meshSchema.h>
#include <pxr/imaging/hd/meshTopologySchema.h>
#include <pxr/imaging/hd/primvarsSchema.h>
#include <pxr/imaging/hd/retainedDataSource.h>
#include <pxr/imaging/hd/subdivisionTagsSchema.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/usdGeom/gprim.h>
#include <pxr/usd/usdGeom/mesh.h>
#include <pxr/usd/usdGeom/subset.h>
#include <pxr/usd/usdGeom/tokens.h>
#include <pxr/usd/usdShade/tokens.h>
#include <pxr/usdImaging/usdImaging/dataSourceAttribute.h>

#include <cstddef>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

#include "mesh_record.h"
#include "mesh_validation.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// Whether a filter's conversion of a prim of USD type `type` to a mesh is exact: a cube's and a plane's are; a
// sphere's, cylinder's, cone's, capsule's, and NURBS patch's are tessellated (SNAP-16).
bool ImplicitMeshConversionIsExact(const TfToken& type) {
  return type == UsdGeomTokens->Cube || type == UsdGeomTokens->Plane;
}

// (min x, min y, min z, max x, max y, max z) appended to `values`.
void AppendBounds(const GfRange3d& bounds, VtFloatArray& values) {
  for (const GfVec3d& corner : {bounds.GetMin(), bounds.GetMax()})
    for (std::size_t i = 0; i < GfVec3d::dimension; ++i) values.push_back(static_cast<float>(corner[i]));
}

}  // namespace

const TfToken& MeshFactTokens::FamilyName() {
  static const TfToken token("familyName");
  return token;
}

const TfToken& MeshFactTokens::MaterialBindFamilyType() {
  static const TfToken token("materialBindFamilyType");
  return token;
}

const TfToken& MeshFactTokens::DoubleSided() {
  static const TfToken token("doubleSided");
  return token;
}

namespace {

// The attribute UsdGeomSubset reads a family's type from, subsetFamily:materialBind:familyType.
const TfToken& MaterialBindFamilyTypeName() {
  static const TfToken name(SdfPath::JoinIdentifier(
      TfTokenVector{TfToken("subsetFamily"), UsdShadeTokens->materialBind, TfToken("familyType")}));
  return name;
}

}  // namespace

const std::vector<CapturedSchemas>& MeshTranslator::Schemas() {
  static const std::vector<CapturedSchemas> schemas{
      {HdPrimTypeTokens->mesh, {HdMeshSchema::GetSchemaToken(), HdPrimvarsSchema::GetSchemaToken()}},
      {HdPrimTypeTokens->geomSubset, {HdGeomSubsetSchema::GetSchemaToken()}}};
  return schemas;
}

HdContainerDataSourceHandle MeshTranslator::SourceFacts(const UsdPrim& prim,
                                                        const UsdImagingDataSourceStageGlobals& globals,
                                                        const HdDataSourceLocator& at) {
  UsdAttribute attribute;
  const TfToken* name = nullptr;
  if (const UsdGeomSubset subset{prim}) {
    attribute = subset.GetFamilyNameAttr();
    name = &MeshFactTokens::FamilyName();
  } else if (prim.IsA<UsdGeomMesh>()) {
    attribute = prim.GetAttribute(MaterialBindFamilyTypeName());
    name = &MeshFactTokens::MaterialBindFamilyType();
  } else if (const UsdGeomGprim gprim{prim}) {
    attribute = gprim.GetDoubleSidedAttr();
    name = &MeshFactTokens::DoubleSided();
  }
  // Each prim carries at most one of the facts.
  if (name == nullptr || !attribute || !attribute.HasAuthoredValue()) return nullptr;
  return HdRetainedContainerDataSource::New(
      *name, UsdImagingDataSourceAttributeNew(attribute, globals, prim.GetPath(), at.Append(*name)));
}

bool MeshTranslator::FactReadsProperty(const UsdPrim& prim, const TfToken& property) {
  if (prim.IsA<UsdGeomSubset>()) return property == UsdGeomTokens->familyName;
  if (prim.IsA<UsdGeomMesh>()) return property == MaterialBindFamilyTypeName();
  return property == UsdGeomTokens->doubleSided && prim.IsA<UsdGeomGprim>();
}

HdDataSourceLocatorSet MeshTranslator::UnflaggedTimeVarying(const UsdPrim& prim) {
  HdDataSourceLocatorSet locators;
  auto flag = [&locators](const UsdAttribute& attribute, const HdDataSourceLocator& locator) {
    if (attribute && attribute.ValueMightBeTimeVarying()) locators.insert(locator);
  };
  if (const UsdGeomMesh mesh{prim}) {
    flag(mesh.GetOrientationAttr(), HdMeshSchema::GetTopologyLocator().Append(HdMeshTopologySchemaTokens->orientation));
    flag(mesh.GetSubdivisionSchemeAttr(), HdMeshSchema::GetSubdivisionSchemeLocator());
    flag(mesh.GetDoubleSidedAttr(), HdMeshSchema::GetDoubleSidedLocator());
    const HdDataSourceLocator& tags = HdMeshSchema::GetSubdivisionTagsLocator();
    flag(mesh.GetInterpolateBoundaryAttr(), tags.Append(HdSubdivisionTagsSchemaTokens->interpolateBoundary));
    flag(mesh.GetFaceVaryingLinearInterpolationAttr(),
         tags.Append(HdSubdivisionTagsSchemaTokens->faceVaryingLinearInterpolation));
    flag(mesh.GetTriangleSubdivisionRuleAttr(), tags.Append(HdSubdivisionTagsSchemaTokens->triangleSubdivisionRule));
    flag(mesh.GetCornerIndicesAttr(), tags.Append(HdSubdivisionTagsSchemaTokens->cornerIndices));
    flag(mesh.GetCornerSharpnessesAttr(), tags.Append(HdSubdivisionTagsSchemaTokens->cornerSharpnesses));
    flag(mesh.GetCreaseIndicesAttr(), tags.Append(HdSubdivisionTagsSchemaTokens->creaseIndices));
    flag(mesh.GetCreaseLengthsAttr(), tags.Append(HdSubdivisionTagsSchemaTokens->creaseLengths));
    flag(mesh.GetCreaseSharpnessesAttr(), tags.Append(HdSubdivisionTagsSchemaTokens->creaseSharpnesses));
  } else if (const UsdGeomSubset subset{prim}) {
    const HdDataSourceLocator& geomSubset = HdGeomSubsetSchema::GetDefaultLocator();
    flag(subset.GetElementTypeAttr(), geomSubset.Append(HdGeomSubsetSchemaTokens->type));
    flag(subset.GetIndicesAttr(), geomSubset.Append(HdGeomSubsetSchemaTokens->indices));
  }
  return locators;
}

Translation MeshTranslator::Translate(const std::vector<TranslatorCopy>& copies, const TranslatorInput& input,
                                      Contents& to) {
  // Each Hydra prim once, at its first copy in source order.
  std::vector<std::size_t> firstCopies;
  std::vector<std::size_t> primOfCopy(copies.size());
  std::unordered_map<const PrimRecord*, std::size_t> primIndices;
  for (std::size_t i = 0; i < copies.size(); ++i) {
    const auto [found, added] = primIndices.try_emplace(&copies[i].prim.get(), firstCopies.size());
    if (added) firstCopies.push_back(i);
    primOfCopy[i] = found->second;
  }
  // The snapshot is never changed after capture, so its prims are read in parallel.
  std::vector<MeshValidation> validations(firstCopies.size());
  WorkParallelForN(firstCopies.size(), [&](std::size_t begin, std::size_t end) {
    for (std::size_t p = begin; p < end; ++p) {
      const PrimRecord& prim = copies[firstCopies[p]].prim;
      validations[p] = ValidateMesh(ReadMeshRecord(prim, input.snapshot), PlaceholderDescription(prim));
    }
  });
  std::vector<int> contentIndices(firstCopies.size(), kDeclined);
  for (std::size_t p = 0; p < firstCopies.size(); ++p) {
    if (!validations[p].drawable) continue;
    const TranslatorCopy& first = copies[firstCopies[p]];
    const SdfPath& source = first.source;
    MeshContent content{source, {}, source.GetString()};
    if (first.prim.get().extent) AppendBounds(*first.prim.get().extent, content.extent);
    contentIndices[p] = static_cast<int>(to.contents.size());
    to.contents.push_back(std::move(content));
  }
  Translation translation;
  translation.contentIndices.reserve(copies.size());
  for (std::size_t i = 0; i < copies.size(); ++i) {
    const PrimRecord& prim = copies[i].prim;
    const MeshValidation& validation = validations[primOfCopy[i]];
    translation.contentIndices.push_back(contentIndices[primOfCopy[i]]);
    if (validation.drawable && !prim.usdType.IsEmpty() && !ImplicitMeshConversionIsExact(prim.usdType))
      translation.diagnostics.push_back(
          {i,
           {DiagnosticCode::kApproximatedGeometry,
            {},
            "Its type, " + prim.usdType.GetString() + ", is drawn as a mesh approximating its surface",
            {},
            {},
            {},
            {},
            0}});
    for (const Diagnostic& diagnostic : validation.diagnostics) translation.diagnostics.push_back({i, diagnostic});
  }
  return translation;
}

LocalBounds MeshTranslator::Bounds(const Contents& table, int contentIndex) {
  LocalBounds bounds;
  const VtFloatArray& extent = table.contents.at(static_cast<std::size_t>(contentIndex)).extent;
  if (extent.size() < kBoundsSize) return bounds;
  for (std::size_t i = 0; i < kBoundsSize; ++i) bounds.values.at(i) = extent[i];
  bounds.present = true;
  return bounds;
}

std::string_view MeshTranslator::Key(const Contents& table, int contentIndex) {
  return table.contents.at(static_cast<std::size_t>(contentIndex)).contentKey;
}

}  // namespace proscenium
