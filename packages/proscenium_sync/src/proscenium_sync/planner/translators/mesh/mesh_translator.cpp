#include "mesh_translator.h"

#include <pxr/base/gf/range3d.h>
#include <pxr/base/gf/vec3d.h>
#include <pxr/usd/usdGeom/tokens.h>

#include <cstddef>
#include <unordered_map>
#include <utility>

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

const TfTokenVector& MeshTranslator::Schemas() {
  static const TfTokenVector schemas;
  return schemas;
}

Translation MeshTranslator::Translate(const std::vector<TranslatorCopy>& copies, Contents& to) {
  Translation translation;
  translation.contentIndices.reserve(copies.size());
  std::unordered_map<const PrimRecord*, int> contents;  // by Hydra prim
  for (std::size_t i = 0; i < copies.size(); ++i) {
    const PrimRecord& prim = copies[i].prim;
    const SdfPath& source = copies[i].source;
    const auto [found, added] = contents.try_emplace(&prim, static_cast<int>(to.contents.size()));
    if (added) {
      MeshContent content{source, {}, source.GetString()};
      if (prim.extent) AppendBounds(*prim.extent, content.extent);
      to.contents.push_back(std::move(content));
    }
    translation.contentIndices.push_back(found->second);
    if (!prim.usdType.IsEmpty() && !ImplicitMeshConversionIsExact(prim.usdType))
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

std::string MeshTranslator::Key(const Contents& table, int contentIndex) {
  return table.contents.at(static_cast<std::size_t>(contentIndex)).contentKey;
}

}  // namespace proscenium
