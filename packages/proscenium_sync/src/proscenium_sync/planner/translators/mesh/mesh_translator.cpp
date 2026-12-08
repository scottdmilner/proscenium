#include "mesh_translator.h"

#include <pxr/base/gf/range3d.h>
#include <pxr/base/gf/vec3d.h>
#include <pxr/base/tf/stringUtils.h>
#include <pxr/base/vt/array.h>
#include <pxr/base/work/loops.h>
#include <pxr/imaging/hd/geomSubsetSchema.h>
#include <pxr/imaging/hd/meshSchema.h>
#include <pxr/imaging/hd/meshTopologySchema.h>
#include <pxr/imaging/hd/primvarsSchema.h>
#include <pxr/imaging/hd/retainedDataSource.h>
#include <pxr/imaging/hd/subdivisionTagsSchema.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/usd/sdf/attributeSpec.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/propertySpec.h>
#include <pxr/usd/usd/primDefinition.h>
#include <pxr/usd/usdGeom/gprim.h>
#include <pxr/usd/usdGeom/mesh.h>
#include <pxr/usd/usdGeom/pointBased.h>
#include <pxr/usd/usdGeom/primvar.h>
#include <pxr/usd/usdGeom/primvarsAPI.h>
#include <pxr/usd/usdGeom/subset.h>
#include <pxr/usd/usdGeom/tokens.h>
#include <pxr/usd/usdShade/tokens.h>
#include <pxr/usdImaging/usdImaging/dataSourceAttribute.h>

#include <algorithm>
#include <cstddef>
#include <iterator>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

#include "mesh_record.h"
#include "mesh_slots.h"
#include "mesh_subdivision.h"
#include "mesh_topology.h"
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

const TfToken& MeshFactTokens::AuthoredPrimvars() {
  static const TfToken token("authoredPrimvars");
  return token;
}

const TfToken& MeshFactTokens::Names() {
  static const TfToken token("names");
  return token;
}

const TfToken& MeshFactTokens::Properties() {
  static const TfToken token("properties");
  return token;
}

const TfToken& MeshFactTokens::Types() {
  static const TfToken token("types");
  return token;
}

namespace {

// The attribute UsdGeomSubset reads a family's type from, subsetFamily:materialBind:familyType.
const TfToken& MaterialBindFamilyTypeName() {
  static const TfToken name(SdfPath::JoinIdentifier(
      TfTokenVector{TfToken("subsetFamily"), UsdShadeTokens->materialBind, TfToken("familyType")}));
  return name;
}

// The type name of the attribute's strongest spec. A schema attribute's own type name is its schema's whatever is
// authored, as a color4f[] displayColor's is color3f[], so only its specs say what was authored.
TfToken AuthoredTypeName(const UsdPrim& prim, const UsdAttribute& attribute) {
  if (!prim.GetPrimDefinition().GetAttributeDefinition(attribute.GetName()))
    return attribute.GetTypeName().GetAsToken();
  const SdfPropertySpecHandleVector specs = attribute.GetPropertyStack();
  for (const SdfPropertySpecHandle& spec : specs)
    if (const SdfAttributeSpecHandle authored = TfDynamic_cast<SdfAttributeSpecHandle>(spec))
      return authored->GetTypeName().GetAsToken();
  return attribute.GetTypeName().GetAsToken();
}

// The AuthoredPrimvars fact of a gprim: the properties with authored values Hydra reads its primvars from, as
// UsdImaging chooses them (checked): primvars:normals over normals, as UsdGeomMesh specifies, unless it is only
// declared or blocked, when Hydra reads normals; but the point-based velocities and accelerations over primvars of
// those names, whose values Hydra never reads, even with the attributes unauthored. A property with no authored value
// gives Hydra none, so it isn't listed. Null if the gprim authors none.
HdContainerDataSourceHandle AuthoredPrimvarFacts(const UsdPrim& prim) {
  VtTokenArray names;
  VtTokenArray properties;
  VtTokenArray types;
  const auto add = [&](const TfToken& name, const UsdAttribute& attribute) {
    names.push_back(name);
    properties.push_back(attribute.GetName());
    types.push_back(AuthoredTypeName(prim, attribute));
  };
  for (const UsdGeomPrimvar& primvar : UsdGeomPrimvarsAPI(prim).GetPrimvarsWithAuthoredValues()) {
    const TfToken name = primvar.GetPrimvarName();
    if (name != UsdGeomTokens->velocities && name != UsdGeomTokens->accelerations) add(name, primvar.GetAttr());
  }
  if (const UsdGeomPointBased pointBased{prim}) {
    for (const UsdAttribute& attribute :
         {pointBased.GetNormalsAttr(), pointBased.GetVelocitiesAttr(), pointBased.GetAccelerationsAttr()}) {
      if (!attribute.HasAuthoredValue() || std::find(names.cbegin(), names.cend(), attribute.GetName()) != names.cend())
        continue;
      add(attribute.GetName(), attribute);
    }
  }
  if (names.empty()) return nullptr;
  return HdRetainedContainerDataSource::New(
      MeshFactTokens::Names(), HdRetainedTypedSampledDataSource<VtTokenArray>::New(names), MeshFactTokens::Properties(),
      HdRetainedTypedSampledDataSource<VtTokenArray>::New(properties), MeshFactTokens::Types(),
      HdRetainedTypedSampledDataSource<VtTokenArray>::New(types));
}

// Whether a gprim's primvar may be read from `property`: a primvars:* property, or a point-based attribute Hydra reads
// as one.
bool IsPrimvarProperty(const TfToken& property) {
  static const std::string kNamespace = "primvars:";
  return TfStringStartsWith(property.GetString(), kNamespace) || property == UsdGeomTokens->normals ||
         property == UsdGeomTokens->velocities || property == UsdGeomTokens->accelerations;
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
  TfTokenVector names;
  std::vector<HdDataSourceBaseHandle> values;
  const auto read = [&](const TfToken& name, const UsdAttribute& attribute) {
    if (!attribute || !attribute.HasAuthoredValue()) return;
    names.push_back(name);
    values.push_back(UsdImagingDataSourceAttributeNew(attribute, globals, prim.GetPath(), at.Append(name)));
  };
  if (const UsdGeomSubset subset{prim}) {
    read(MeshFactTokens::FamilyName(), subset.GetFamilyNameAttr());
  } else if (const UsdGeomGprim gprim{prim}) {
    if (prim.IsA<UsdGeomMesh>())
      read(MeshFactTokens::MaterialBindFamilyType(), prim.GetAttribute(MaterialBindFamilyTypeName()));
    else
      read(MeshFactTokens::DoubleSided(), gprim.GetDoubleSidedAttr());
    if (HdContainerDataSourceHandle primvars = AuthoredPrimvarFacts(prim)) {
      names.push_back(MeshFactTokens::AuthoredPrimvars());
      values.push_back(std::move(primvars));
    }
  }
  if (names.empty()) return nullptr;
  return HdRetainedContainerDataSource::New(names.size(), names.data(), values.data());
}

// A value edit to a primvar dirties the facts too, though it changes none of them: the listener sees only the property.
bool MeshTranslator::FactReadsProperty(const UsdPrim& prim, const TfToken& property) {
  if (prim.IsA<UsdGeomSubset>()) return property == UsdGeomTokens->familyName;
  if (!prim.IsA<UsdGeomGprim>()) return false;
  if (IsPrimvarProperty(property)) return true;
  return prim.IsA<UsdGeomMesh>() ? property == MaterialBindFamilyTypeName() : property == UsdGeomTokens->doubleSided;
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
  // The snapshot is never changed after capture, so its prims are read, validated, and converted in parallel.
  std::vector<MeshValidation> validations(firstCopies.size());
  std::vector<MeshContent> converted(firstCopies.size());
  WorkParallelForN(firstCopies.size(), [&](std::size_t begin, std::size_t end) {
    for (std::size_t p = begin; p < end; ++p) {
      const PrimRecord& prim = copies[firstCopies[p]].prim;
      const MeshRecord record = ReadMeshRecord(prim, input.snapshot);
      MeshValidation& validation = validations[p];
      validation = ValidateMesh(record, PlaceholderDescription(prim));
      if (!validation.drawable) continue;
      MeshTopology topology = ConvertTopology(record, validation);
      // Before the topology's arrays move into the content: its edges are the laid-out faces'.
      MeshSubdivision subdivision = ConvertSubdivision(record, validation, topology);
      validation.diagnostics.insert(validation.diagnostics.end(), std::make_move_iterator(topology.diagnostics.begin()),
                                    std::make_move_iterator(topology.diagnostics.end()));
      MeshContent& content = converted[p];
      content.points = *record.points;
      content.faceOffsets = std::move(topology.faceOffsets);
      content.cornerPoints = std::move(topology.cornerPoints);
      content.holeFaces = std::move(topology.holeFaces);
      MeshSlots slots = ConvertSlots(record, validation, topology.layout, content.faceOffsets.size());
      content.materialSlotSubsets = std::move(slots.subsets);
      content.faceMaterialSlots = std::move(slots.faceSlots);
      content.subdivisionType = subdivision.subdivisionType;
      content.boundarySmooth = subdivision.boundarySmooth;
      content.uvSmooth = subdivision.uvSmooth;
      content.smoothFaces = subdivision.smoothFaces;
      content.edgePoints = std::move(subdivision.edgePoints);
      content.cornerEdges = std::move(subdivision.cornerEdges);
      content.edgeCreases = std::move(subdivision.edgeCreases);
      content.pointCreases = std::move(subdivision.pointCreases);
      validation.diagnostics.insert(validation.diagnostics.end(),
                                    std::make_move_iterator(subdivision.diagnostics.begin()),
                                    std::make_move_iterator(subdivision.diagnostics.end()));
      content.doubleSided = record.doubleSided;
    }
  });
  std::vector<int> contentIndices(firstCopies.size(), kDeclined);
  for (std::size_t p = 0; p < firstCopies.size(); ++p) {
    if (!validations[p].drawable) continue;
    const TranslatorCopy& first = copies[firstCopies[p]];
    MeshContent& content = converted[p];
    content.representativeSourcePath = first.source;
    content.contentKey = first.source.get().GetString();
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
