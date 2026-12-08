#include "mesh_topology.h"

#include <pxr/imaging/pxOsd/tokens.h>

#include <algorithm>
#include <cstddef>
#include <functional>
#include <string>
#include <utility>
#include <vector>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

Diagnostic Problem(DiagnosticCode code, std::string message) {
  return {code, {}, std::move(message), {}, {}, {}, {}, 0};
}

// Whether a face's points, its `count` corners from `begin` in `indices`, hold one point twice. `scratch` is reused.
bool RepeatsAPoint(const VtIntArray& indices, std::size_t begin, std::size_t count, std::vector<int>& scratch) {
  scratch.assign(indices.cbegin() + static_cast<std::ptrdiff_t>(begin),
                 indices.cbegin() + static_cast<std::ptrdiff_t>(begin + count));
  std::sort(scratch.begin(), scratch.end());
  return std::adjacent_find(scratch.cbegin(), scratch.cend()) != scratch.cend();
}

// A face's distinct points as a cycle in one form for either winding and any first corner: from its least point,
// toward the lesser of that point's two neighbors. Written to `cycles` at `begin`, where the face's corners start.
void WriteCanonicalCycle(const VtIntArray& indices, std::size_t begin, std::size_t count, std::vector<int>& cycles) {
  std::size_t least = 0;
  for (std::size_t j = 1; j < count; ++j)
    if (indices[begin + j] < indices[begin + least]) least = j;
  // Distinct points, so the neighbors differ.
  const bool forward = indices[begin + (least + 1) % count] < indices[begin + (least + count - 1) % count];
  for (std::size_t j = 0; j < count; ++j)
    cycles[begin + j] = indices[begin + (forward ? least + j : least + count - j) % count];
}

std::size_t HashCycle(const std::vector<int>& cycles, std::size_t begin, std::size_t count) {
  std::size_t seed = count;
  for (std::size_t j = 0; j < count; ++j)
    seed ^= std::hash<int>()(cycles[begin + j]) + 0x9e3779b9U + (seed << 6U) + (seed >> 2U);
  return seed;
}

// Per source face, whether Blender keeps it: not a face of fewer than three corners, nor one Mesh.validate() deletes,
// which uses a point twice or repeats an earlier kept face's cycle of points, rotated or reversed; it keeps a face on
// the same points in another cycle. Counts the second kind in `leftOut`, and describes the
// first of them in source order in `example`.
std::vector<char> KeptFaces(const MeshRecord& record, const std::vector<std::size_t>& offsets, std::size_t& leftOut,
                            std::string& example) {
  const VtIntArray& counts = record.faceVertexCounts;
  const VtIntArray& indices = record.faceVertexIndices;
  std::vector<char> kept(counts.size(), 0);
  std::vector<int> cycles(indices.size());
  std::vector<std::pair<std::size_t, std::size_t>> hashed;  // (its cycle's hash, face), for each candidate face
  hashed.reserve(counts.size());
  std::vector<int> scratch;
  leftOut = 0;
  std::size_t exampleFace = counts.size();
  const auto leave = [&](std::size_t face, std::string why) {
    ++leftOut;
    if (face >= exampleFace) return;
    exampleFace = face;
    example = "the first is face " + std::to_string(face) + ", which" + why;
  };
  for (std::size_t face = 0; face < counts.size(); ++face) {
    const auto count = static_cast<std::size_t>(counts[face]);
    if (count < 3) continue;  // invalid-faces, which validation reports
    if (RepeatsAPoint(indices, offsets[face], count, scratch)) {
      leave(face, " uses a point twice");
      continue;
    }
    WriteCanonicalCycle(indices, offsets[face], count, cycles);
    hashed.emplace_back(HashCycle(cycles, offsets[face], count), face);
    kept[face] = 1;
  }
  // Equal cycles have equal hashes, so after one sort only a run of equal hashes is compared, its faces in source
  // order, and a face equal to an earlier kept one in its run is left out.
  std::sort(hashed.begin(), hashed.end());
  const auto same = [&](std::size_t a, std::size_t b) {
    return counts[a] == counts[b] &&
           std::equal(cycles.cbegin() + static_cast<std::ptrdiff_t>(offsets[a]),
                      cycles.cbegin() + static_cast<std::ptrdiff_t>(offsets[a] + static_cast<std::size_t>(counts[a])),
                      cycles.cbegin() + static_cast<std::ptrdiff_t>(offsets[b]));
  };
  for (std::size_t run = 0; run < hashed.size();) {
    std::size_t end = run + 1;
    while (end < hashed.size() && hashed[end].first == hashed[run].first) ++end;
    for (std::size_t i = run + 1; i < end; ++i) {
      const std::size_t face = hashed[i].second;
      for (std::size_t j = run; j < i; ++j) {
        const std::size_t earlier = hashed[j].second;
        if (kept[earlier] == 0 || !same(earlier, face)) continue;
        kept[face] = 0;
        leave(face, " repeats face " + std::to_string(earlier) + "'s points");
        break;
      }
    }
    run = end;
  }
  return kept;
}

}  // namespace

MeshTopology ConvertTopology(const MeshRecord& record, const MeshValidation& validation) {
  const VtIntArray& counts = record.faceVertexCounts;
  const VtIntArray& indices = record.faceVertexIndices;
  MeshTopology out;
  std::vector<std::size_t> offsets(counts.size());  // each source face's first corner
  std::size_t corner = 0;
  for (std::size_t face = 0; face < counts.size(); ++face) {
    offsets[face] = corner;
    corner += static_cast<std::size_t>(counts[face]);
  }
  std::size_t leftOut = 0;
  std::string example;
  const std::vector<char> kept = KeptFaces(record, offsets, leftOut, example);
  if (leftOut != 0)
    out.diagnostics.push_back(Problem(DiagnosticCode::kFacesLeftOut,
                                      std::to_string(leftOut) +
                                          " of its faces use a point twice or repeat an earlier face's points, which "
                                          "Blender's Mesh.validate() deletes, so they're left out; " +
                                          example));
  const bool reversed = validation.orientation == PxOsdOpenSubdivTokens->leftHanded;
  const bool identity = !reversed && std::all_of(kept.cbegin(), kept.cend(), [](char k) { return k != 0; });
  out.faceOffsets.reserve(counts.size());
  if (identity) {
    for (std::size_t face = 0; face < counts.size(); ++face) out.faceOffsets.push_back(static_cast<int>(offsets[face]));
    out.cornerPoints = indices;  // Hydra's own array, shared
  } else {
    MeshLayout& layout = out.layout;
    layout.sourceCorners.reserve(indices.size());
    for (std::size_t face = 0; face < counts.size(); ++face) {
      if (kept[face] == 0) continue;
      const auto count = static_cast<std::size_t>(counts[face]);
      layout.sourceFaces.push_back(static_cast<int>(face));
      out.faceOffsets.push_back(static_cast<int>(layout.sourceCorners.size()));
      // Reversed keeping its first corner: 0, n-1, ..., 1.
      for (std::size_t j = 0; j < count; ++j)
        layout.sourceCorners.push_back(static_cast<int>(offsets[face] + (reversed && j > 0 ? count - j : j)));
    }
    out.cornerPoints.reserve(layout.sourceCorners.size());
    for (const int source : layout.sourceCorners) out.cornerPoints.push_back(indices[static_cast<std::size_t>(source)]);
  }
  // Holes, which validation kept only if every index names a face: each Blender face marked by its source face, and
  // none when no kept face is a hole.
  if (validation.holes && !record.holeIndices.empty()) {
    std::vector<char> sourceHoles(counts.size(), 0);
    for (const int hole : record.holeIndices) sourceHoles[static_cast<std::size_t>(hole)] = 1;
    const std::size_t faceCount = out.faceOffsets.size();
    out.holeFaces.reserve(faceCount);
    for (std::size_t face = 0; face < faceCount; ++face) {
      const std::size_t source = identity ? face : static_cast<std::size_t>(out.layout.sourceFaces[face]);
      out.holeFaces.push_back(sourceHoles[source] != 0);
    }
    const auto holes = std::count(out.holeFaces.cbegin(), out.holeFaces.cend(), true);
    if (holes == 0) {
      out.holeFaces.clear();  // every hole face is left out, so no face is marked
    } else {
      out.diagnostics.push_back(Problem(
          DiagnosticCode::kHoleFaces,
          std::to_string(holes) + " of its faces are holes, drawn as ordinary faces marked by proscenium_hole"));
    }
  }
  return out;
}

}  // namespace proscenium
