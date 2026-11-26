// The mesh translator (M8 plan, settled 7): what a Hydra mesh draws, its copies sharing one content. Provisional
// until M8's mesh content replaces it: a content is M6's geometry description, its local extent, which the stub
// application layer draws as a bounds box.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/array.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/path.h>

#include <cstddef>
#include <string>
#include <vector>

#include "../translation.h"

namespace proscenium {

// Provisional (M8 replaces it): a mesh's content, shared by every drawn copy of the mesh.
struct MeshContent {
  PXR_NS::SdfPath representativeSourcePath;  // its first drawn copy's path, in source order
  // Local bounds as (min x, min y, min z, max x, max y, max z); empty when Hydra gives the mesh none.
  PXR_NS::VtFloatArray extent;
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

  // The schemas a capture copies for meshes, beside the pipeline's.
  static const PXR_NS::TfTokenVector& Schemas();

  // Each copy's content, made at its prim's first copy, which `copies` gives in source order, so a content's source
  // is deterministic. A filter's inexact conversion to a mesh, such as a sphere's, is an approximation (SNAP-16).
  static Translation Translate(const std::vector<TranslatorCopy>& copies, Contents& to);

  // How many contents the table holds.
  static std::size_t Count(const Contents& table) { return table.contents.size(); }

  // The content's local bounds: its extent, absent for none.
  static LocalBounds Bounds(const Contents& table, int contentIndex);

  // The content's key, which copies share it by.
  static std::string Key(const Contents& table, int contentIndex);
};

}  // namespace proscenium
