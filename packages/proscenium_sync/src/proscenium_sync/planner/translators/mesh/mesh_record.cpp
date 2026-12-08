#include "mesh_record.h"

#include <pxr/base/vt/array.h>
#include <pxr/imaging/hd/geomSubsetSchema.h>
#include <pxr/imaging/hd/meshSchema.h>
#include <pxr/imaging/hd/meshTopologySchema.h>
#include <pxr/imaging/hd/primvarSchema.h>
#include <pxr/imaging/hd/primvarsSchema.h>
#include <pxr/imaging/hd/subdivisionTagsSchema.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/usd/usdGeom/tokens.h>
#include <pxr/usd/usdShade/tokens.h>

#include <algorithm>
#include <type_traits>
#include <utility>

#include "../../source_facts.h"
#include "mesh_translator.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// The snapshot's data sources are static copies; offset 0 is their only sample.
constexpr HdSampledDataSource::Time kNow = 0.0F;

// The source's value, or its type's default when there is no source.
template <class Handle>
auto ValueOf(const Handle& source) -> std::decay_t<decltype(source->GetTypedValue(kNow))> {
  if (!source) return {};
  return source->GetTypedValue(kNow);
}

// The mesh translator's container of source facts on `source`, or null for none (MeshFactTokens).
HdContainerDataSourceHandle MeshFacts(const HdContainerDataSourceHandle& source) {
  static const TfToken name(MeshTranslator::kName);  // made once, not per prim in the parallel read
  const auto info = HdContainerDataSource::Cast(source->Get(SourceInfoTokens::Schema()));
  return info ? HdContainerDataSource::Cast(info->Get(name)) : nullptr;
}

TfToken FactToken(const HdContainerDataSourceHandle& facts, const TfToken& name) {
  return facts ? ValueOf(HdTokenDataSource::Cast(facts->Get(name))) : TfToken();
}

void ReadTopology(const HdMeshSchema& mesh, MeshRecord& record) {
  const HdMeshTopologySchema topology = mesh.GetTopology();
  record.faceVertexCounts = ValueOf(topology.GetFaceVertexCounts());
  record.faceVertexIndices = ValueOf(topology.GetFaceVertexIndices());
  record.holeIndices = ValueOf(topology.GetHoleIndices());
  record.orientation = ValueOf(topology.GetOrientation());
  record.scheme = ValueOf(mesh.GetSubdivisionScheme());
  const HdSubdivisionTagsSchema tags = mesh.GetSubdivisionTags();
  record.interpolateBoundary = ValueOf(tags.GetInterpolateBoundary());
  record.faceVaryingLinearInterpolation = ValueOf(tags.GetFaceVaryingLinearInterpolation());
  record.triangleSubdivisionRule = ValueOf(tags.GetTriangleSubdivisionRule());
  record.cornerIndices = ValueOf(tags.GetCornerIndices());
  record.cornerSharpnesses = ValueOf(tags.GetCornerSharpnesses());
  record.creaseIndices = ValueOf(tags.GetCreaseIndices());
  record.creaseLengths = ValueOf(tags.GetCreaseLengths());
  record.creaseSharpnesses = ValueOf(tags.GetCreaseSharpnesses());
  record.doubleSided = ValueOf(mesh.GetDoubleSided());
}

// The AuthoredPrimvars fact's names and properties, in step; empty for none.
std::pair<VtTokenArray, VtTokenArray> AuthoredPrimvarProperties(const HdContainerDataSourceHandle& facts) {
  const auto authored = facts ? HdContainerDataSource::Cast(facts->Get(MeshFactTokens::AuthoredPrimvars())) : nullptr;
  if (!authored) return {};
  VtTokenArray names = ValueOf(HdTypedSampledDataSource<VtTokenArray>::Cast(authored->Get(MeshFactTokens::Names())));
  VtTokenArray properties =
      ValueOf(HdTypedSampledDataSource<VtTokenArray>::Cast(authored->Get(MeshFactTokens::Properties())));
  if (names.size() != properties.size()) return {};
  return {std::move(names), std::move(properties)};
}

void ReadPrimvars(const HdContainerDataSourceHandle& source, const HdContainerDataSourceHandle& facts,
                  MeshRecord& record) {
  const HdPrimvarsSchema primvars = HdPrimvarsSchema::GetFromParent(source);
  if (!primvars) return;
  // A prim authors few primvars, so each is looked up by a scan.
  const auto [authoredNames, authoredProperties] = AuthoredPrimvarProperties(facts);
  for (const TfToken& name : primvars.GetPrimvarNames()) {
    const HdPrimvarSchema primvar = primvars.GetPrimvar(name);
    if (!primvar) continue;
    // Unflattened values whether or not the primvar is indexed; GetPrimvarValue would flatten.
    const HdSampledDataSourceHandle valuesSource = primvar.GetIndexedPrimvarValue();
    VtValue values = valuesSource ? valuesSource->GetValue(kNow) : VtValue();
    // Hydra gives an empty array for no value at the time code, as an attribute authored only as time samples has at
    // the default time code, for a value of a type its schema doesn't allow, and for an authored empty array alike, so
    // each is no value (geometry.md "Mesh Cases" and "Rules for Every Primvar").
    if (values.IsEmpty() || (values.IsArrayValued() && values.GetArraySize() == 0)) continue;
    if (name == HdTokens->points) {
      if (values.IsHolding<VtVec3fArray>()) record.points = values.UncheckedGet<VtVec3fArray>();
      continue;
    }
    MeshPrimvar out{name, std::move(values), {}, ValueOf(primvar.GetInterpolation()), ValueOf(primvar.GetRole()), 1,
                    {}};
    if (primvar.IsIndexed()) out.indices = ValueOf(primvar.GetIndices());
    if (const HdIntDataSourceHandle elementSize = primvar.GetElementSize()) out.elementSize = ValueOf(elementSize);
    const auto authored = std::find(authoredNames.cbegin(), authoredNames.cend(), name);
    if (authored != authoredNames.cend()) out.sourceProperty = authoredProperties[authored - authoredNames.cbegin()];
    record.primvars.push_back(std::move(out));
  }
}

void ReadSubsets(const PrimRecord& prim, const HdSceneIndexBase& snapshot, MeshRecord& record) {
  for (const SdfPath& child : snapshot.GetChildPrimPaths(prim.hydraPath)) {
    const HdSceneIndexPrim subset = snapshot.GetPrim(child);
    if (subset.primType != HdPrimTypeTokens->geomSubset || !subset.dataSource) continue;
    if (FactToken(MeshFacts(subset.dataSource), MeshFactTokens::FamilyName()) != UsdShadeTokens->materialBind) continue;
    const HdGeomSubsetSchema schema = HdGeomSubsetSchema::GetFromParent(subset.dataSource);
    record.subsets.push_back({child.GetNameToken(), ValueOf(schema.GetType()) == HdGeomSubsetSchemaTokens->typeFaceSet,
                              ValueOf(schema.GetIndices())});
  }
  std::sort(record.subsets.begin(), record.subsets.end(),
            [](const MeshSubset& a, const MeshSubset& b) { return a.name < b.name; });
}

}  // namespace

MeshRecord ReadMeshRecord(const PrimRecord& prim, const HdSceneIndexBase& snapshot) {
  MeshRecord record;
  if (!prim.dataSource) return record;
  if (const HdMeshSchema mesh = HdMeshSchema::GetFromParent(prim.dataSource)) ReadTopology(mesh, record);
  const HdContainerDataSourceHandle facts = MeshFacts(prim.dataSource);
  // A gprim Hydra's implicit-surface filter turned into a mesh keeps its authored doubleSided here.
  if (facts)
    if (const auto doubleSided = HdBoolDataSource::Cast(facts->Get(MeshFactTokens::DoubleSided())))
      record.doubleSided = doubleSided->GetTypedValue(kNow);
  record.familyType = FactToken(facts, MeshFactTokens::MaterialBindFamilyType());
  if (record.familyType.IsEmpty()) record.familyType = UsdGeomTokens->unrestricted;
  ReadPrimvars(prim.dataSource, facts, record);
  ReadSubsets(prim, snapshot, record);
  return record;
}

}  // namespace proscenium
