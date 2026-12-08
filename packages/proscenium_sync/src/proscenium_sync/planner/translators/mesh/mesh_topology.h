// The mesh translator's topology in Blender's layout (geometry.md "Mesh Cases"): the faces Blender keeps, each face's
// corners in Blender's winding, and the faces marked as holes. It reads a record only after validation passed it, so
// every count and index is in range.
#pragma once

#include <pxr/base/vt/array.h>
#include <pxr/pxr.h>

#include <vector>

#include "../../diagnostics.h"
#include "mesh_record.h"
#include "mesh_validation.h"

namespace proscenium {

// Where each Blender face and corner comes from in the source, which per-face and per-corner values and subsets are
// mapped through. Empty vectors mean the identity: no face left out, and right-handed, so Blender's faces and corners
// are the source's, in order.
struct MeshLayout {
  std::vector<int> sourceFaces;    // per Blender face: its source face
  std::vector<int> sourceCorners;  // per Blender corner: its source corner, an index into faceVertexIndices
};

struct MeshTopology {
  MeshLayout layout;
  PXR_NS::VtIntArray faceOffsets;   // per Blender face: its first corner, as Blender's loop_start
  PXR_NS::VtIntArray cornerPoints;  // per Blender corner: its point; Hydra's faceVertexIndices for the identity
  // Per Blender face: whether it is a hole (proscenium_hole); empty when no kept face is one, as when the mesh has no
  // holes, they're dropped, or every hole face is left out.
  PXR_NS::VtBoolArray holeFaces;
  Diagnostics diagnostics;  // faces-left-out and hole-faces, each once
};

// The topology of `record`, which `validation` found drawable. Faces of fewer than three corners are left out, as
// validation reported (invalid-faces); so is a face using a point twice, or repeating an earlier kept face's points in
// either winding, which Blender's Mesh.validate() deletes (faces-left-out). A left-handed face is reversed, keeping its
// first corner.
MeshTopology ConvertTopology(const MeshRecord& record, const MeshValidation& validation);

}  // namespace proscenium
