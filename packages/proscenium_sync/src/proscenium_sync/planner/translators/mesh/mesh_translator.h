// The mesh translator (M8 plan, settled 7): what a Hydra mesh draws, its copies sharing one content: its points and
// topology in Blender's layout, which the stub application layer doesn't draw yet, beside M6's provisional local
// extent, which it draws as a bounds box.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/array.h>
#include <pxr/imaging/hd/dataSource.h>
#include <pxr/imaging/hd/dataSourceLocator.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/usd/prim.h>
#include <pxr/usdImaging/usdImaging/dataSourceStageGlobals.h>

#include <cstddef>
#include <string>
#include <string_view>
#include <vector>

#include "../translation.h"

namespace proscenium {

// The source facts the mesh translator adds, in its container inside the source-info filter's: what Hydra drops of a
// mesh's, read from USD. Each but AuthoredPrimvars is a UsdImaging attribute data source, so it reads at the chain's
// time.
struct MeshFactTokens {
  // token, on a GeomSubset with an authored familyName: that name. Hydra keeps none, so every family's subsets appear
  // alike, where only materialBind's assign faces (geometry.md "Face Subsets").
  static const PXR_NS::TfToken& FamilyName();
  // token, on a mesh with subsetFamily:materialBind:familyType authored: that type, which a family is checked against.
  static const PXR_NS::TfToken& MaterialBindFamilyType();
  // bool, on a gprim other than a mesh with doubleSided authored: that value. Hydra's implicit-surface filter gives
  // the meshes it makes false but for a plane, so a cube's authored true is lost; a NURBS patch's is read the same way.
  static const PXR_NS::TfToken& DoubleSided();
  // container, on a gprim that authors a primvar: each one's Hydra name, the property it is read from, and the type
  // name of its strongest spec, as three token arrays in step, Names, Properties, and Types. Hydra's names don't say
  // which property a primvar came from, and a schema attribute's type is its schema's, as Hydra reads it, whatever is
  // authored. Types don't vary with time, so these are plain values.
  static const PXR_NS::TfToken& AuthoredPrimvars();
  static const PXR_NS::TfToken& Names();
  static const PXR_NS::TfToken& Properties();
  static const PXR_NS::TfToken& Types();
};

// A mesh's content, shared by every drawn copy of the mesh, in Blender's layout (geometry.md "Mesh Cases"). Arrays are
// Hydra's own where the layout is the identity (M8 plan, P3).
struct MeshContent {
  PXR_NS::SdfPath representativeSourcePath;  // its first drawn copy's path, in source order
  // Local bounds as (min x, min y, min z, max x, max y, max z); empty when Hydra gives the mesh none.
  PXR_NS::VtFloatArray extent;
  PXR_NS::VtVec3fArray points;      // Hydra's, every point kept, as Blender's vertices
  PXR_NS::VtIntArray faceOffsets;   // per Blender face: its first corner, as Blender's loop_start
  PXR_NS::VtIntArray cornerPoints;  // per Blender corner: its point, as Blender's corner vertex
  // Per Blender face: whether it is a hole, Blender's proscenium_hole; empty for no attribute, when no kept face is a
  // hole.
  PXR_NS::VtBoolArray holeFaces;
  // Its material slots (geometry.md "Face Subsets"): slot 0 is the mesh's own binding, and each after it a materialBind
  // subset, by name; M9 binds their materials.
  PXR_NS::VtTokenArray materialSlotSubsets;  // per slot after slot 0: its subset's name
  PXR_NS::VtIntArray faceMaterialSlots;      // per Blender face: its slot, Blender's material_index; empty for all 0
  // Its Subdivision Surface modifier (geometry.md "Subdivision Surfaces"), as mesh_subdivision.h gives it: the
  // modifier's settings, as Blender's enum identifiers, empty for an unsubdivided mesh; its faces' shading; and its
  // creases and corners, with the edges they lie on when it has creases.
  PXR_NS::TfToken subdivisionType;
  PXR_NS::TfToken boundarySmooth;
  PXR_NS::TfToken uvSmooth;
  bool smoothFaces = true;
  PXR_NS::VtIntArray edgePoints;
  PXR_NS::VtIntArray cornerEdges;
  PXR_NS::VtFloatArray edgeCreases;
  PXR_NS::VtFloatArray pointCreases;
  bool doubleSided = false;  // as authored; Blender shows both sides, and M9's materials may cull
  // Provisional: the source path, one per mesh Hydra draws, so a prototype's mesh is shared by its copies. M8 keys
  // a mesh by its content.
  std::string contentKey;
};

// The mesh translator's content table.
struct MeshContents {
  std::vector<MeshContent> contents;
};

// The mesh translator, as the registry lists it (translators.h says what each member is).
struct MeshTranslator {
  using Contents = MeshContents;
  static constexpr const char* kName = "mesh";
  static constexpr bool kBatches = true;

  // The schemas a capture copies beside the pipeline's: a mesh's topology, subdivision settings, doubleSided, and
  // every primvar, its inherited constant ones included, and a GeomSubset's element type and indices.
  static const std::vector<CapturedSchemas>& Schemas();

  // The facts MeshFactTokens names, on the prims that carry them; null for none.
  static PXR_NS::HdContainerDataSourceHandle SourceFacts(const PXR_NS::UsdPrim& prim,
                                                         const PXR_NS::UsdImagingDataSourceStageGlobals& globals,
                                                         const PXR_NS::HdDataSourceLocator& at);
  // Whether one of its facts for `prim` reads `property`: a subset's familyName, a mesh's materialBind family type, a
  // gprim's doubleSided, or a gprim's primvar, so adding, removing, or retyping one dirties the facts.
  static bool FactReadsProperty(const PXR_NS::UsdPrim& prim, const PXR_NS::TfToken& property);
  // What Hydra never flags as time-varying (M1b plan, "Change tracking and time"), where its attribute might vary: a
  // mesh's orientation, subdivision scheme, doubleSided, and subdivision tags other than holes, and a subset's element
  // type and indices.
  static PXR_NS::HdDataSourceLocatorSet UnflaggedTimeVarying(const PXR_NS::UsdPrim& prim);

  // Each copy's content, made at its prim's first copy, which `copies` gives in source order, so a content's source
  // is deterministic. Each Hydra mesh is read and validated once (mesh_validation.h), in parallel; one that can't be
  // drawn is declined, so a placeholder stands in. A filter's inexact conversion to a mesh, such as a sphere's, is an
  // approximation (SNAP-16).
  static Translation Translate(const std::vector<TranslatorCopy>& copies, const TranslatorInput& input, Contents& to);

  // How many contents the table holds.
  static std::size_t Count(const Contents& table) { return table.contents.size(); }

  // The content's local bounds: its extent, absent for none.
  static LocalBounds Bounds(const Contents& table, int contentIndex);

  // The content's key, which copies share it by, as long as the table holds it.
  static std::string_view Key(const Contents& table, int contentIndex);
};

}  // namespace proscenium
