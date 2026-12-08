// The mesh translator's validation (geometry.md "Mesh Classification" and "Rules for Every Primvar"): every count and
// index of a mesh record is checked here before anything indexes by it, so no input can read past an array (GEOM-01,
// GEOM-11, DIAG-13). A mesh that fails is a placeholder; a failed primvar, tag kind, or subset is left out of a mesh
// still drawn.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/pxr.h>

#include <cstddef>
#include <vector>

#include "../../diagnostics.h"
#include "mesh_record.h"

namespace proscenium {

struct MeshValidation {
  // Whether the mesh is drawn as a mesh; otherwise a placeholder stands in (invalid-mesh), and nothing below is set.
  bool drawable = false;
  std::size_t shortFaces = 0;  // faces of fewer than three corners, which are left out (invalid-faces)
  // Which kinds of tag are kept; a kind with an invalid tag is dropped whole (invalid-mesh-tags).
  bool holes = false;
  bool creases = false;
  bool corners = false;
  // The tokens as read, each USD's fallback where unauthored or unknown (invalid-mesh-tags).
  PXR_NS::TfToken orientation;
  PXR_NS::TfToken scheme;
  PXR_NS::TfToken interpolateBoundary;
  PXR_NS::TfToken faceVaryingLinearInterpolation;
  PXR_NS::TfToken triangleSubdivisionRule;
  bool subdivided = false;         // the scheme isn't none
  std::vector<char> primvarsKept;  // per record primvar: whether it passes the rules every primvar meets
  std::vector<char> subsetsKept;   // per record subset: whether its faces are assigned
  // Its problems, one per code, or for a primvar or subset, per code and primvar or subset, in a fixed order.
  Diagnostics diagnostics;
};

// The validation of `record`. A placeholder's diagnostic describes the placeholder as `fallback`.
MeshValidation ValidateMesh(const MeshRecord& record, const char* fallback);

}  // namespace proscenium
