#include "mesh_subdivision.h"

#include <pxr/base/gf/vec2f.h>
#include <pxr/imaging/hd/primvarSchema.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/imaging/pxOsd/tokens.h>
#include <pxr/usd/usdGeom/tokens.h>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// OpenSubdiv treats a sharpness of 10 or more as infinitely sharp, which Blender's crease 1 is.
constexpr float kInfinitelySharp = 10.0F;

// The Subdivision Surface modifier's enum identifiers the plan holds.
struct ModifierTokens {
  TfToken catmullClark{"CATMULL_CLARK"};
  TfToken simple{"SIMPLE"};
  TfToken preserveCorners{"PRESERVE_CORNERS"};  // boundary_smooth's and uv_smooth's
  TfToken all{"ALL"};                           // boundary_smooth's
  TfToken smoothAll{"SMOOTH_ALL"};              // uv_smooth's, as the rest
  TfToken preserveCornersAndJunctions{"PRESERVE_CORNERS_AND_JUNCTIONS"};
  TfToken preserveCornersJunctionsAndConcave{"PRESERVE_CORNERS_JUNCTIONS_AND_CONCAVE"};
  TfToken preserveBoundaries{"PRESERVE_BOUNDARIES"};
  TfToken none{"NONE"};
};

const ModifierTokens& Modifier() {
  static const ModifierTokens tokens;
  return tokens;
}

// The modifier's uv_smooth for a faceVaryingLinearInterpolation, whose options are OpenSubdiv's.
const TfToken& UvSmooth(const TfToken& rule) {
  const auto& osd = PxOsdOpenSubdivTokens;
  if (rule == osd->none) return Modifier().smoothAll;
  if (rule == osd->cornersOnly) return Modifier().preserveCorners;
  if (rule == osd->cornersPlus2) return Modifier().preserveCornersJunctionsAndConcave;
  if (rule == osd->boundaries) return Modifier().preserveBoundaries;
  if (rule == osd->all) return Modifier().none;
  return Modifier().preserveCornersAndJunctions;  // cornersPlus1, the fallback validation gives
}

// Whether the primvar is a UV set, a texCoord2f[], which Hydra gives as a Vec2f array of the textureCoordinate role.
bool IsUvSet(const MeshPrimvar& primvar) {
  return primvar.role == HdPrimvarRoleTokens->textureCoordinate && primvar.values.IsHolding<VtVec2fArray>();
}

// Whether a laid-out face has three corners.
bool HasTriangle(const MeshTopology& topology) {
  const VtIntArray& offsets = topology.faceOffsets;
  for (std::size_t face = 0; face < offsets.size(); ++face) {
    const std::size_t end =
        face + 1 < offsets.size() ? static_cast<std::size_t>(offsets[face + 1]) : topology.cornerPoints.size();
    if (end - static_cast<std::size_t>(offsets[face]) == 3) return true;
  }
  return false;
}

// The reasons the surface is approximated (geometry.md "Subdivision Surfaces"), each as a clause. The clauses name no
// primvar, so the same reasons on many meshes are one problem when diagnostics are summarized.
std::vector<std::string> ApproximationReasons(const MeshRecord& record, const MeshValidation& validation,
                                              const MeshTopology& topology) {
  const auto& osd = PxOsdOpenSubdivTokens;
  std::vector<std::string> reasons;
  if (validation.scheme == osd->loop)
    reasons.emplace_back("its loop scheme is drawn as Catmull-Clark, since Blender has no Loop subdivision");
  if (validation.interpolateBoundary == osd->none)
    reasons.emplace_back("its interpolateBoundary none smooths every boundary, since Blender has no equivalent");
  bool faceVarying = false;
  bool varying = false;
  for (std::size_t i = 0; i < record.primvars.size(); ++i) {
    const MeshPrimvar& primvar = record.primvars[i];
    // A primvar left out isn't drawn, and a subdivision surface's authored normals are ignored.
    if (validation.primvarsKept[i] == 0 || primvar.name == UsdGeomTokens->normals) continue;
    faceVarying = faceVarying || (primvar.interpolation == HdPrimvarSchemaTokens->faceVarying && !IsUvSet(primvar));
    varying = varying || primvar.interpolation == HdPrimvarSchemaTokens->varying;
  }
  if (faceVarying && validation.faceVaryingLinearInterpolation != osd->all)
    reasons.push_back("its face-varying primvars other than UV maps subdivide by the UV maps' rule, " +
                      validation.faceVaryingLinearInterpolation.GetString() +
                      ", where only all interpolates them exactly");
  // The rule applies only to a Catmull-Clark surface's triangles.
  if (validation.triangleSubdivisionRule == osd->smooth && validation.scheme == osd->catmullClark &&
      HasTriangle(topology))
    reasons.emplace_back("its triangleSubdivisionRule smooth subdivides triangles by Catmull-Clark's rule");
  if (varying) reasons.emplace_back("its varying primvars are interpolated as vertex primvars");
  return reasons;
}

// Whether any sharpness is above 0. Validation has rejected negative and NaN ones.
bool AnyAboveZero(const VtFloatArray& sharpnesses) {
  return std::any_of(sharpnesses.cbegin(), sharpnesses.cend(), [](float sharpness) { return sharpness > 0.0F; });
}

std::uint64_t EdgeKey(int a, int b) {
  const auto low = static_cast<std::uint32_t>(std::min(a, b));
  const auto high = static_cast<std::uint32_t>(std::max(a, b));
  return (static_cast<std::uint64_t>(low) << 32U) | high;
}

// Blender's edges of the laid-out faces, in the order corners first reach them, and each corner's edge.
void WriteEdges(const MeshTopology& topology, std::unordered_map<std::uint64_t, int>& edgeIndices,
                MeshSubdivision& out) {
  const VtIntArray& offsets = topology.faceOffsets;
  const VtIntArray& points = topology.cornerPoints;
  out.cornerEdges.reserve(points.size());
  for (std::size_t face = 0; face < offsets.size(); ++face) {
    const auto begin = static_cast<std::size_t>(offsets[face]);
    const std::size_t end = face + 1 < offsets.size() ? static_cast<std::size_t>(offsets[face + 1]) : points.size();
    for (std::size_t corner = begin; corner < end; ++corner) {
      const int from = points[corner];
      const int to = points[corner + 1 < end ? corner + 1 : begin];
      const auto [found, added] =
          edgeIndices.try_emplace(EdgeKey(from, to), static_cast<int>(out.edgePoints.size() / 2));
      if (added) {
        out.edgePoints.push_back(from);
        out.edgePoints.push_back(to);
      }
      out.cornerEdges.push_back(found->second);
    }
  }
}

// The creases on Blender's edges, which validation kept: one sharpness per crease, or per edge when the counts say so.
void WriteCreases(const MeshRecord& record, const MeshTopology& topology, MeshSubdivision& out) {
  // A sharpness of 0 is no crease, so a mesh with none above 0 needs no edges.
  if (!AnyAboveZero(record.creaseSharpnesses)) return;
  std::unordered_map<std::uint64_t, int> edgeIndices;
  WriteEdges(topology, edgeIndices, out);
  out.edgeCreases.assign(out.edgePoints.size() / 2, 0.0F);
  const bool perEdge = record.creaseSharpnesses.size() != record.creaseLengths.size();
  bool creased = false;
  std::size_t start = 0;
  std::size_t edge = 0;  // the crease edge, counted over every crease, for per-edge sharpnesses
  for (std::size_t crease = 0; crease < record.creaseLengths.size(); ++crease) {
    const auto length = static_cast<std::size_t>(record.creaseLengths[crease]);
    for (std::size_t j = 0; j + 1 < length; ++j, ++edge) {
      const float sharpness = record.creaseSharpnesses[perEdge ? edge : crease];
      const auto found =
          edgeIndices.find(EdgeKey(record.creaseIndices[start + j], record.creaseIndices[start + j + 1]));
      if (found == edgeIndices.end()) continue;  // points no edge joins: no edge holds the crease
      const float crease = std::min(sharpness, kInfinitelySharp);
      out.edgeCreases[static_cast<std::size_t>(found->second)] = crease;
      creased = creased || crease > 0.0F;  // a sharpness of 0 is no crease
    }
    start += length;
  }
  if (creased) return;
  // No crease above 0 lands on an edge, so Blender calculates the edges itself. Assigning empty arrays releases the
  // buffers, which VtArray::clear keeps.
  out.edgePoints = {};
  out.cornerEdges = {};
  out.edgeCreases = {};
}

}  // namespace

MeshSubdivision ConvertSubdivision(const MeshRecord& record, const MeshValidation& validation,
                                   const MeshTopology& topology) {
  MeshSubdivision out;
  if (!validation.subdivided) return out;
  const auto& osd = PxOsdOpenSubdivTokens;
  const bool bilinear = validation.scheme == osd->bilinear;
  out.subdivisionType = bilinear ? Modifier().simple : Modifier().catmullClark;
  out.smoothFaces = !bilinear;
  // edgeAndCorner keeps corners; edgeOnly, and none, which has no equivalent, smooth all.
  out.boundarySmooth =
      validation.interpolateBoundary == osd->edgeAndCorner ? Modifier().preserveCorners : Modifier().all;
  out.uvSmooth = UvSmooth(validation.faceVaryingLinearInterpolation);
  if (validation.creases) WriteCreases(record, topology, out);
  // A mesh whose corners are all of sharpness 0 has no corner creased.
  if (validation.corners && AnyAboveZero(record.cornerSharpnesses)) {
    out.pointCreases.assign(record.points->size(), 0.0F);
    for (std::size_t i = 0; i < record.cornerIndices.size(); ++i)
      out.pointCreases[static_cast<std::size_t>(record.cornerIndices[i])] =
          std::min(record.cornerSharpnesses[i], kInfinitelySharp);
  }
  const std::vector<std::string> reasons = ApproximationReasons(record, validation, topology);
  if (!reasons.empty()) {
    std::string message = "Its subdivision surface is approximated: ";
    for (std::size_t i = 0; i < reasons.size(); ++i) message += (i == 0 ? "" : "; ") + reasons[i];
    out.diagnostics.push_back({DiagnosticCode::kApproximatedSubdivision, {}, std::move(message), {}, {}, {}, {}, 0});
  }
  return out;
}

}  // namespace proscenium
