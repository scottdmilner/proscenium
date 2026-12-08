#include "snapshot_prim_reader.h"

#include <pxr/base/gf/vec3d.h>
#include <pxr/base/vt/types.h>
#include <pxr/base/work/loops.h>
#include <pxr/imaging/hd/extentSchema.h>
#include <pxr/imaging/hd/instancedBySchema.h>
#include <pxr/imaging/hd/instancerTopologySchema.h>
#include <pxr/imaging/hd/primOriginSchema.h>
#include <pxr/imaging/hd/primvarsSchema.h>
#include <pxr/imaging/hd/purposeSchema.h>
#include <pxr/imaging/hd/sceneIndexPrimView.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/imaging/hd/visibilitySchema.h>
#include <pxr/imaging/hd/xformSchema.h>

#include <cmath>
#include <cstddef>
#include <type_traits>
#include <utility>
#include <vector>

#include "source_facts.h"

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

void ReadPrimvars(const HdContainerDataSourceHandle& source, PrimRecord& record) {
  const HdPrimvarsSchema primvars = HdPrimvarsSchema::GetFromParent(source);
  if (!primvars) return;
  for (const TfToken& name : primvars.GetPrimvarNames()) {
    const HdPrimvarSchema primvar = primvars.GetPrimvar(name);
    if (!primvar) continue;
    PrimvarRecord out;
    out.name = name;
    // Unflattened values whether or not the primvar is indexed; GetPrimvarValue would flatten.
    if (const HdSampledDataSourceHandle values = primvar.GetIndexedPrimvarValue()) out.values = values->GetValue(kNow);
    if (primvar.IsIndexed()) out.indices = ValueOf(primvar.GetIndices());
    if (!out.values.IsEmpty()) record.primvars.push_back(std::move(out));
  }
}

// Whether bounds can stand for a placeholder or a mesh's extent: finite, and no minimum past its maximum. USD's empty
// range, as a NURBS patch with no points gets, is inverted.
bool Usable(const GfRange3d& bounds) {
  for (const GfVec3d& corner : {bounds.GetMin(), bounds.GetMax()})
    for (std::size_t axis = 0; axis < GfVec3d::dimension; ++axis)
      if (!std::isfinite(corner[axis])) return false;
  for (std::size_t axis = 0; axis < GfVec3d::dimension; ++axis)
    if (bounds.GetMin()[axis] > bounds.GetMax()[axis]) return false;
  return true;
}

InstancerRecord ReadInstancer(const HdInstancerTopologySchema& topology) {
  InstancerRecord out;
  out.prototypes = ValueOf(topology.GetPrototypes());
  const HdIntArrayVectorSchema indices = topology.GetInstanceIndices();
  for (std::size_t i = 0; i < indices.GetNumElements(); ++i)
    out.instanceIndices.push_back(ValueOf(indices.GetElement(i)));
  out.instanceLocations = ValueOf(topology.GetInstanceLocations());
  out.mask = ValueOf(topology.GetMask());
  return out;
}

// What the source-info filter added; see source_info_scene_index.h.
void ReadSourceInfo(const HdContainerDataSourceHandle& source, PrimRecord& record) {
  const auto info = HdContainerDataSource::Cast(source->Get(SourceInfoTokens::Schema()));
  if (!info) return;
  record.isGprim = ValueOf(HdBoolDataSource::Cast(info->Get(SourceInfoTokens::IsGprim())));
  record.resetsXformStack = ValueOf(HdBoolDataSource::Cast(info->Get(SourceInfoTokens::ResetsXformStack())));
  record.instancePrototype = ValueOf(HdTokenDataSource::Cast(info->Get(SourceInfoTokens::InstancePrototype())));
  record.usdType = ValueOf(HdTokenDataSource::Cast(info->Get(SourceInfoTokens::UsdType())));
  if (const auto ids = HdTypedSampledDataSource<VtInt64Array>::Cast(info->Get(SourceInfoTokens::PointIds())))
    record.pointIds = ids->GetTypedValue(kNow);
  for (const TfToken& purpose : {HdRenderTagTokens->guide, HdRenderTagTokens->proxy, HdRenderTagTokens->render})
    if (const auto visibility = HdTokenDataSource::Cast(info->Get(purpose)))
      record.purposeVisibility.emplace_back(purpose, visibility->GetTypedValue(kNow));
  // An authored extent with no value now, a value block, is no extent, whatever Hydra's extent reads.
  if (const auto authored = HdTypedSampledDataSource<VtVec3fArray>::Cast(info->Get(SourceInfoTokens::AuthoredExtent())))
    if (authored->GetTypedValue(kNow).size() != 2) record.extent.reset();
}

// Everything planning reads of the prim at `path`; false for a path with no prim.
bool ReadPrim(const HdSceneIndexBase& scene, const SdfPath& path, PrimRecord& record) {
  const HdSceneIndexPrim prim = scene.GetPrim(path);
  if (!prim.dataSource) return false;
  const HdContainerDataSourceHandle& source = prim.dataSource;
  record.hydraPath = path;
  record.hydraPrimType = prim.primType;
  record.originPath = HdPrimOriginSchema::GetFromParent(source).GetOriginPath(HdPrimOriginSchemaTokens->scenePath);
  if (const HdMatrixDataSourceHandle matrix = HdXformSchema::GetFromParent(source).GetMatrix())
    record.flattenedWorldMatrix = matrix->GetTypedValue(kNow);
  if (const HdBoolDataSourceHandle visible = HdVisibilitySchema::GetFromParent(source).GetVisibility())
    record.visible = visible->GetTypedValue(kNow);
  record.purpose = ValueOf(HdPurposeSchema::GetFromParent(source).GetPurpose());
  if (const HdExtentSchema extent = HdExtentSchema::GetFromParent(source)) {
    if (const HdVec3dDataSourceHandle min = extent.GetMin(), max = extent.GetMax(); min && max)
      record.extent = GfRange3d(min->GetTypedValue(kNow), max->GetTypedValue(kNow));
  }
  record.dataSource = source;
  if (const HdInstancedBySchema instancedBy = HdInstancedBySchema::GetFromParent(source))
    record.instancedBy = InstancedByRecord{ValueOf(instancedBy.GetPaths()), ValueOf(instancedBy.GetPrototypeRoots())};
  if (const HdInstancerTopologySchema topology = HdInstancerTopologySchema::GetFromParent(source))
    record.instancer = ReadInstancer(topology);
  // Only instancing reads primvars here; a translator reads its own prims' from the container.
  if (record.instancer) ReadPrimvars(source, record);
  ReadSourceInfo(source, record);
  if (record.extent && !Usable(*record.extent)) record.extent.reset();
  return true;
}

}  // namespace

VtArray<TfToken> ReadPointPrototypeOrigins(const Snapshot& snapshot, const SdfPath& path) {
  const HdSceneIndexPrim prim = snapshot.sceneIndex->GetPrim(path);
  if (!prim.dataSource) return {};
  const auto info = HdContainerDataSource::Cast(prim.dataSource->Get(SourceInfoTokens::Schema()));
  return info ? ValueOf(HdTypedSampledDataSource<VtArray<TfToken>>::Cast(
                    info->Get(SourceInfoTokens::PointPrototypeOrigins())))
              : VtArray<TfToken>{};
}

PrimTable ReadPrims(const Snapshot& snapshot) {
  SdfPathVector paths;
  for (const SdfPath& path : HdSceneIndexPrimView(snapshot.sceneIndex, SdfPath::AbsoluteRootPath()))
    paths.push_back(path);
  // One parallel pass, as the bridge's reader: the snapshot is never changed after capture.
  std::vector<PrimRecord> records(paths.size());
  std::vector<char> present(paths.size(), 0);  // not vector<bool>, whose packed bits parallel writes would race on
  WorkParallelForN(paths.size(), [&](std::size_t begin, std::size_t end) {
    for (std::size_t i = begin; i < end; ++i)
      present[i] = static_cast<char>(ReadPrim(*snapshot.sceneIndex, paths[i], records[i]));
  });
  PrimTable table;
  table.prims.reserve(records.size());
  for (std::size_t i = 0; i < records.size(); ++i) {
    if (!present[i]) continue;
    table.primIndexByPath.emplace(records[i].hydraPath, table.prims.size());
    table.prims.push_back(std::move(records[i]));
  }
  return table;
}

}  // namespace proscenium
