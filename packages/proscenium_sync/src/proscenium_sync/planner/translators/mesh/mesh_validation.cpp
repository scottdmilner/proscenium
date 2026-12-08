#include "mesh_validation.h"

#include <pxr/base/gf/vec3f.h>
#include <pxr/imaging/hd/primvarSchema.h>
#include <pxr/imaging/pxOsd/tokens.h>
#include <pxr/usd/usdGeom/tokens.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <initializer_list>
#include <limits>
#include <optional>
#include <string>
#include <utility>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// Blender indexes points and corners with 32-bit ints.
constexpr std::int64_t kBlenderIndexLimit = std::numeric_limits<int>::max();

Diagnostic Problem(DiagnosticCode code, std::string message, std::string fallback = {}) {
  return {code, {}, std::move(message), {}, {}, std::move(fallback), {}, 0};
}

// Why the mesh can't be drawn, or empty if it can (geometry.md "Mesh Cases").
std::string MeshProblem(const MeshRecord& record) {
  if (!record.points) return "It has no points at this time code, or none of type point3f[]";
  const VtVec3fArray& points = *record.points;
  const VtIntArray& counts = record.faceVertexCounts;
  const VtIntArray& indices = record.faceVertexIndices;
  std::int64_t corners = 0;  // in 64 bits, so counts summing past 32 bits don't wrap
  for (std::size_t face = 0; face < counts.size(); ++face) {
    if (counts[face] < 0) return "Its face " + std::to_string(face) + " has a negative corner count";
    corners += counts[face];
  }
  if (static_cast<std::int64_t>(points.size()) > kBlenderIndexLimit || corners > kBlenderIndexLimit)
    return "It has more points or corners than Blender's 32-bit indices hold";
  if (corners != static_cast<std::int64_t>(indices.size()))
    return "Its corner counts sum to " + std::to_string(corners) + ", but it has " + std::to_string(indices.size()) +
           " face indices";
  const auto pointCount = static_cast<std::int64_t>(points.size());
  for (std::size_t corner = 0; corner < indices.size(); ++corner)
    if (indices[corner] < 0 || indices[corner] >= pointCount)
      return "Its face index " + std::to_string(corner) + ", " + std::to_string(indices[corner]) + ", is outside its " +
             std::to_string(pointCount) + " points";
  for (std::size_t point = 0; point < points.size(); ++point)
    for (std::size_t axis = 0; axis < GfVec3f::dimension; ++axis)
      if (!std::isfinite(points[point][axis])) return "Its point " + std::to_string(point) + " isn't finite";
  return {};
}

// Whether every index is within [0, size).
bool WithinRange(const VtIntArray& indices, std::int64_t size) {
  return std::all_of(indices.begin(), indices.end(), [size](int index) { return index >= 0 && index < size; });
}

// Whether every sharpness is a sharpness: not negative, nor NaN, which USD's validation accepts but which has none.
bool AllSharpnesses(const VtFloatArray& values) {
  return std::all_of(values.begin(), values.end(), [](float value) { return value >= 0.0F; });
}

// `authored` if it is one of `known`, else `fallback`, adding `name` to `unknown`; an unauthored token is its fallback.
TfToken Known(const TfToken& authored, std::initializer_list<TfToken> known, const TfToken& fallback, const char* name,
              std::vector<std::string>& unknown) {
  if (authored.IsEmpty()) return fallback;
  if (std::find(known.begin(), known.end(), authored) != known.end()) return authored;
  unknown.push_back(std::string("its ") + name + ", " + authored.GetString() + ", is unknown, so " +
                    fallback.GetString() + " is used");
  return fallback;
}

// Why the creases are dropped, or empty if they're kept (PxOsdMeshTopology::Validate's rules for creases, and NaN
// sharpnesses, which it accepts).
std::string CreaseProblem(const MeshRecord& record, std::int64_t pointCount) {
  std::int64_t creased = 0;  // the crease indices the lengths cover
  std::int64_t edges = 0;    // the edges they make, each length less one
  for (const int length : record.creaseLengths) {
    if (length < 2) return "a crease has fewer than two points";
    creased += length;
    edges += length - 1;
  }
  if (creased != static_cast<std::int64_t>(record.creaseIndices.size()))
    return "its crease lengths don't sum to its crease indices";
  if (!WithinRange(record.creaseIndices, pointCount)) return "a crease index is outside its points";
  const auto sharpnesses = static_cast<std::int64_t>(record.creaseSharpnesses.size());
  if (sharpnesses != static_cast<std::int64_t>(record.creaseLengths.size()) && sharpnesses != edges)
    return "its crease sharpnesses match neither its creases nor their edges";
  if (!AllSharpnesses(record.creaseSharpnesses)) return "a crease sharpness is negative or NaN";
  return {};
}

std::string CornerProblem(const MeshRecord& record, std::int64_t pointCount) {
  if (record.cornerSharpnesses.size() != record.cornerIndices.size())
    return "its corner sharpnesses don't match its corners";
  if (!WithinRange(record.cornerIndices, pointCount)) return "a corner index is outside its points";
  if (!AllSharpnesses(record.cornerSharpnesses)) return "a corner sharpness is negative or NaN";
  return {};
}

// The tags' validation (geometry.md "Mesh Cases" and "Subdivision Surfaces"): each kind of tag kept unless one of its
// tags is invalid, and each token its fallback unless known. A mesh with the none scheme reads only its holes.
void ValidateTags(const MeshRecord& record, MeshValidation& out) {
  std::vector<std::string> reasons;
  const auto& osd = PxOsdOpenSubdivTokens;
  out.scheme = Known(record.scheme, {osd->catmullClark, osd->loop, osd->bilinear, osd->none}, osd->catmullClark,
                     "subdivision scheme", reasons);
  out.orientation =
      Known(record.orientation, {osd->rightHanded, osd->leftHanded}, osd->rightHanded, "orientation", reasons);
  out.subdivided = out.scheme != osd->none;
  const auto faceCount = static_cast<std::int64_t>(record.faceVertexCounts.size());
  const auto pointCount = static_cast<std::int64_t>(record.points->size());
  out.holes = WithinRange(record.holeIndices, faceCount);
  if (!out.holes) reasons.emplace_back("its holes are dropped, since a hole index is outside its faces");
  if (out.subdivided) {
    out.interpolateBoundary = Known(record.interpolateBoundary, {osd->none, osd->edgeOnly, osd->edgeAndCorner},
                                    osd->edgeAndCorner, "boundary interpolation", reasons);
    out.faceVaryingLinearInterpolation =
        Known(record.faceVaryingLinearInterpolation,
              {osd->none, osd->cornersOnly, osd->cornersPlus1, osd->cornersPlus2, osd->boundaries, osd->all},
              osd->cornersPlus1, "face-varying interpolation", reasons);
    out.triangleSubdivisionRule = Known(record.triangleSubdivisionRule, {osd->catmullClark, osd->smooth},
                                        osd->catmullClark, "triangle subdivision rule", reasons);
    const std::string creases = CreaseProblem(record, pointCount);
    out.creases = creases.empty();
    if (!out.creases) reasons.push_back("its creases are dropped, since " + creases);
    const std::string corners = CornerProblem(record, pointCount);
    out.corners = corners.empty();
    if (!out.corners) reasons.push_back("its corners are dropped, since " + corners);
  }
  if (reasons.empty()) return;
  std::string message = "Of its subdivision tags, ";
  for (std::size_t i = 0; i < reasons.size(); ++i) message += (i == 0 ? "" : "; ") + reasons[i];
  out.diagnostics.push_back(Problem(DiagnosticCode::kInvalidMeshTags, message));
}

// The number of elements a non-constant primvar of `interpolation` has on the mesh, or none for an interpolation USD
// doesn't define, which Hydra passes on as authored.
std::optional<std::int64_t> ElementCount(const MeshRecord& record, const TfToken& interpolation) {
  if (interpolation == HdPrimvarSchemaTokens->vertex || interpolation == HdPrimvarSchemaTokens->varying)
    return static_cast<std::int64_t>(record.points->size());
  if (interpolation == HdPrimvarSchemaTokens->uniform) return static_cast<std::int64_t>(record.faceVertexCounts.size());
  if (interpolation == HdPrimvarSchemaTokens->faceVarying)
    return static_cast<std::int64_t>(record.faceVertexIndices.size());
  return std::nullopt;
}

// Why the primvar isn't transferred by the rules every primvar meets, with its code, or an empty message if it is
// (geometry.md "Rules for Every Primvar": element size and sizes).
std::pair<DiagnosticCode, std::string> PrimvarProblem(const MeshRecord& record, const MeshPrimvar& primvar) {
  const std::string named = "Its primvar " + primvar.name.GetString();
  if (primvar.elementSize != 1)
    return {DiagnosticCode::kUnsupportedPrimvar,
            named + " has an element size of " + std::to_string(primvar.elementSize) + ", so it isn't transferred"};
  const auto values = static_cast<std::int64_t>(primvar.values.IsArrayValued() ? primvar.values.GetArraySize() : 1);
  // A constant primvar's array is its one value, of any length, so it has no element count to match.
  const bool constant = primvar.interpolation == HdPrimvarSchemaTokens->constant;
  const std::optional<std::int64_t> count = constant ? std::nullopt : ElementCount(record, primvar.interpolation);
  if (!constant && !count)
    return {DiagnosticCode::kInvalidPrimvar, named + " has the interpolation " + primvar.interpolation.GetString() +
                                                 ", which USD doesn't define, so it isn't transferred"};
  const std::int64_t elements = count.value_or(-1);  // -1 for a constant primvar, whose count isn't checked
  if (primvar.indices) {
    if (!WithinRange(*primvar.indices, values))
      return {DiagnosticCode::kInvalidPrimvar,
              named + " has an index outside its " + std::to_string(values) + " values, so it isn't transferred"};
    if (elements >= 0 && static_cast<std::int64_t>(primvar.indices->size()) != elements)
      return {DiagnosticCode::kInvalidPrimvar, named + " has " + std::to_string(primvar.indices->size()) +
                                                   " indices where its " + primvar.interpolation.GetString() +
                                                   " interpolation needs " + std::to_string(elements) +
                                                   ", so it isn't transferred"};
  } else if (elements >= 0 && values != elements) {
    return {DiagnosticCode::kInvalidPrimvar, named + " has " + std::to_string(values) + " values where its " +
                                                 primvar.interpolation.GetString() + " interpolation needs " +
                                                 std::to_string(elements) + ", so it isn't transferred"};
  }
  return {};
}

void ValidatePrimvars(const MeshRecord& record, MeshValidation& out) {
  out.primvarsKept.assign(record.primvars.size(), 1);
  for (std::size_t i = 0; i < record.primvars.size(); ++i) {
    const MeshPrimvar& primvar = record.primvars[i];
    // A subdivision surface's authored normals are ignored, as UsdGeomMesh specifies, so they aren't checked.
    if (out.subdivided && primvar.name == UsdGeomTokens->normals) continue;
    auto [code, message] = PrimvarProblem(record, primvar);
    if (message.empty()) continue;
    out.primvarsKept[i] = 0;
    Diagnostic diagnostic = Problem(code, std::move(message));
    if (!primvar.sourceProperty.IsEmpty())
      diagnostic.propertyPath = SdfPath::ReflexiveRelativePath().AppendProperty(primvar.sourceProperty);
    out.diagnostics.push_back(std::move(diagnostic));
  }
}

// The materialBind family's subsets (geometry.md "Face Subsets"): a subset not of faces, or with an index outside the
// faces, is ignored; a face in several takes the first's by name; and a family that breaks its type is reported.
void ValidateSubsets(const MeshRecord& record, MeshValidation& out) {
  out.subsetsKept.assign(record.subsets.size(), 0);
  if (record.subsets.empty()) return;
  const auto faceCount = static_cast<std::int64_t>(record.faceVertexCounts.size());
  // Per face, the first subset by name that holds it, which its slot is, or -1 for none: one pass over every index.
  std::vector<int> owner(record.faceVertexCounts.size(), -1);
  std::size_t covered = 0;      // faces some subset holds
  std::optional<int> overlap;   // the least face in several subsets
  std::optional<int> repeated;  // a face its one subset lists twice, which still breaks a restricted family
  for (std::size_t i = 0; i < record.subsets.size(); ++i) {
    const MeshSubset& subset = record.subsets[i];
    if (!subset.faces) {
      out.diagnostics.push_back(
          Problem(DiagnosticCode::kUnsupportedSubset,
                  "Its materialBind subset " + subset.name.GetString() + " isn't of faces, so it is ignored"));
      continue;
    }
    if (!WithinRange(subset.indices, faceCount)) {
      out.diagnostics.push_back(
          Problem(DiagnosticCode::kInvalidSubset, "Its materialBind subset " + subset.name.GetString() +
                                                      " has a face index outside its " + std::to_string(faceCount) +
                                                      " faces, so it is ignored"));
      continue;
    }
    out.subsetsKept[i] = 1;
    const auto self = static_cast<int>(i);
    for (const int face : subset.indices) {
      int& held = owner[static_cast<std::size_t>(face)];
      if (held < 0) {
        held = self;
        ++covered;
      } else if (held == self) {
        // Listed twice in this subset: in it once, so no overlap. With no overlap anywhere, every face's owner is its
        // only subset, so this finds every repeat that matters.
        if (!repeated) repeated = face;
      } else if (!overlap || face < *overlap) {
        overlap = face;
      }
    }
  }
  // The least face in several subsets takes its owner's slot, as every such face does.
  if (overlap)
    out.diagnostics.push_back(Problem(
        DiagnosticCode::kOverlappingSubsets,
        "Its face " + std::to_string(*overlap) +
            " is in more than one of its materialBind subsets, so each such face takes the first's by name, here " +
            record.subsets[static_cast<std::size_t>(owner[static_cast<std::size_t>(*overlap)])].name.GetString()));
  const TfToken& type = record.familyType;
  std::string broken;
  const bool restricted = type == UsdGeomTokens->partition || type == UsdGeomTokens->nonOverlapping;
  if (restricted && overlap) {
    broken = "assigns face " + std::to_string(*overlap) + " more than once";
  } else if (restricted && repeated) {
    broken = "lists face " + std::to_string(*repeated) + " twice in one subset";
  } else if (type == UsdGeomTokens->partition && covered < owner.size()) {
    const auto unassigned = std::find(owner.begin(), owner.end(), -1);
    broken = "leaves face " + std::to_string(unassigned - owner.begin()) + " unassigned";
  }
  if (!broken.empty())
    out.diagnostics.push_back(Problem(DiagnosticCode::kInvalidSubset, "Its materialBind family, of type " +
                                                                          type.GetString() + ", " + broken +
                                                                          ", so its faces are assigned as given"));
}

}  // namespace

MeshValidation ValidateMesh(const MeshRecord& record, const char* fallback) {
  MeshValidation out;
  if (const std::string problem = MeshProblem(record); !problem.empty()) {
    out.diagnostics.push_back(Problem(DiagnosticCode::kInvalidMesh, problem, fallback));
    return out;
  }
  out.drawable = true;
  out.shortFaces = static_cast<std::size_t>(std::count_if(
      record.faceVertexCounts.begin(), record.faceVertexCounts.end(), [](int count) { return count < 3; }));
  if (out.shortFaces != 0)
    out.diagnostics.push_back(
        Problem(DiagnosticCode::kInvalidFaces,
                std::to_string(out.shortFaces) + " of its faces have fewer than three corners, so they're left out"));
  ValidateTags(record, out);
  ValidatePrimvars(record, out);
  ValidateSubsets(record, out);
  return out;
}

}  // namespace proscenium
