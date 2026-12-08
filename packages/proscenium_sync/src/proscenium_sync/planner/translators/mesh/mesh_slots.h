// The mesh translator's material slots (geometry.md "Face Subsets"): slot 0 is the mesh's own binding, and each
// materialBind subset validation kept is a slot after it, by name. It reads a record only after validation passed it,
// so every kept subset's indices name faces.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/array.h>
#include <pxr/base/vt/types.h>
#include <pxr/pxr.h>

#include <cstddef>

#include "mesh_record.h"
#include "mesh_topology.h"
#include "mesh_validation.h"

namespace proscenium {

struct MeshSlots {
  PXR_NS::VtTokenArray subsets;  // per slot after slot 0: its subset's name, in name order
  // Per Blender face: its slot, as Blender's material_index; empty when every kept face takes slot 0.
  PXR_NS::VtIntArray faceSlots;
};

// The slots of `record`, whose `faceCount` kept faces `layout` maps (an empty layout with faces is the identity). A
// face takes the first kept subset by name that holds it, so overlapping subsets resolve as validation reported, and a
// face in none takes slot 0. Faces left out take their subsets' indices with them.
MeshSlots ConvertSlots(const MeshRecord& record, const MeshValidation& validation, const MeshLayout& layout,
                       std::size_t faceCount);

}  // namespace proscenium
