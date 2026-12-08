// The mesh translator's subdivision surfaces (geometry.md "Subdivision Surfaces"): the Subdivision Surface modifier's
// settings, as Blender's enum identifiers, the faces' shading, and creases and corners as Blender's crease attributes.
// It reads a record only after validation passed it, and a topology already in Blender's layout.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/array.h>
#include <pxr/pxr.h>

#include "../../diagnostics.h"
#include "mesh_record.h"
#include "mesh_topology.h"
#include "mesh_validation.h"

namespace proscenium {

struct MeshSubdivision {
  // The modifier's subdivision_type, CATMULL_CLARK or SIMPLE; empty for none, an unsubdivided mesh, which has no
  // modifier and none of the values below but smoothFaces.
  PXR_NS::TfToken subdivisionType;
  PXR_NS::TfToken boundarySmooth;  // its boundary_smooth: PRESERVE_CORNERS or ALL
  PXR_NS::TfToken uvSmooth;        // its uv_smooth, one per faceVaryingLinearInterpolation
  bool smoothFaces = true;         // flat only for bilinear, the Simple type
  // Blender's edges, which crease_edge lies on, given only for a mesh with a crease above 0 on an edge, since Blender
  // orders the edges it calculates itself by a hash. Empty otherwise.
  PXR_NS::VtIntArray edgePoints;   // per edge: its two points
  PXR_NS::VtIntArray cornerEdges;  // per Blender corner: the edge from its point to the next corner's
  // Per edge: its crease, as USD's sharpness clamped at 10, which OpenSubdiv treats as infinitely sharp. Phase C's
  // probe of Blender's conversion from a crease to a sharpness settles Blender's values (M8 plan, B4).
  PXR_NS::VtFloatArray edgeCreases;
  // Per point: its corner sharpness, as edgeCreases holds it; empty for a mesh with no corner above 0.
  PXR_NS::VtFloatArray pointCreases;
  Diagnostics diagnostics;  // approximated-subdivision, naming each of its reasons, once
};

// The subdivision of `record`, which `validation` found drawable, with every sharpness a number no less than 0, and
// `topology` lays out. A crease between points no edge joins isn't creased, nor is one of sharpness 0; an edge creased
// twice takes the later sharpness, in authored order.
MeshSubdivision ConvertSubdivision(const MeshRecord& record, const MeshValidation& validation,
                                   const MeshTopology& topology);

}  // namespace proscenium
