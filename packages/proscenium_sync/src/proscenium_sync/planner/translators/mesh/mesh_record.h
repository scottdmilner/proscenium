// The mesh translator's record (M8 plan, settled 7): the plain values it reads of one Hydra mesh from the snapshot,
// with its GeomSubsets of the materialBind family, which are child prims of their own. Nothing here is validated yet;
// mesh_validation.h checks it before anything indexes by it.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/array.h>
#include <pxr/base/vt/value.h>
#include <pxr/imaging/hd/sceneIndex.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/path.h>

#include <optional>
#include <vector>

#include "../../prim_record.h"

namespace proscenium {

// One primvar as Hydra gives it, its name without the primvars: namespace. `points` isn't one: MeshRecord holds it.
struct MeshPrimvar {
  PXR_NS::TfToken name;
  PXR_NS::VtValue values;                     // unflattened
  std::optional<PXR_NS::VtIntArray> indices;  // set only for an indexed primvar
  PXR_NS::TfToken interpolation;              // HdPrimvarSchemaTokens' constant, uniform, varying, vertex, ...
  PXR_NS::TfToken role;                       // HdPrimvarRoleTokens', empty for none
  int elementSize = 1;                        // 1 unless authored
  // The property it is read from, as the prim's AuthoredPrimvars fact names it; empty for a constant primvar the prim
  // inherits, or one Hydra's instance aggregation moved, whose property is another prim's.
  PXR_NS::TfToken sourceProperty;
};

// A GeomSubset of the materialBind family, whose faces take a material slot (geometry.md "Face Subsets").
struct MeshSubset {
  PXR_NS::TfToken name;  // its prim's name, which overlapping subsets are ranked by
  bool faces = false;    // whether its elements are faces: Hydra's typeFaceSet
  PXR_NS::VtIntArray indices;
};

struct MeshRecord {
  // Hydra's points primvar, if it holds 32-bit float points; absent when it is missing, empty, which it is with no
  // value at the time code, or holds another type.
  std::optional<PXR_NS::VtVec3fArray> points;
  PXR_NS::VtIntArray faceVertexCounts;
  PXR_NS::VtIntArray faceVertexIndices;
  PXR_NS::VtIntArray holeIndices;
  PXR_NS::TfToken orientation;  // as authored; empty when Hydra gives none
  PXR_NS::TfToken scheme;
  PXR_NS::TfToken interpolateBoundary;
  PXR_NS::TfToken faceVaryingLinearInterpolation;
  PXR_NS::TfToken triangleSubdivisionRule;
  PXR_NS::VtIntArray cornerIndices;
  PXR_NS::VtFloatArray cornerSharpnesses;
  PXR_NS::VtIntArray creaseIndices;
  PXR_NS::VtIntArray creaseLengths;
  PXR_NS::VtFloatArray creaseSharpnesses;
  bool doubleSided = false;           // Hydra's, or the source fact where Hydra's filter dropped the authored value
  std::vector<MeshPrimvar> primvars;  // in Hydra's order of names, each with a value, not an empty array
  // The materialBind family's subsets, sorted by name, and its type, unrestricted when unauthored.
  std::vector<MeshSubset> subsets;
  PXR_NS::TfToken familyType;
};

// What `prim`, a Hydra mesh, holds in `snapshot`, which holds its subsets as its child prims.
MeshRecord ReadMeshRecord(const PrimRecord& prim, const PXR_NS::HdSceneIndexBase& snapshot);

}  // namespace proscenium
