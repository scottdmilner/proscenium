// Copies of layers the tree reads: a New Layer Zone's start from its Template, and, from step 19 of the plan, a
// Substitution Zone's copies. A relative asset path in a layer is relative to its file, so a copy anchors each one to
// that file, and its write table records it, so Write can make it relative to the file it writes (docs/phase3/
// node-tree.md "New Layer Zone" and "Provenance").
#pragma once

#include <pxr/pxr.h>
#include <pxr/usd/sdf/layer.h>

#include <cstdint>
#include <map>
#include <string>

namespace proscenium {

// Where a path in a zone's layer came from, which decides how Write writes it (docs/phase3/node-tree.md "Provenance").
enum class PathOrigin : std::uint8_t {
  kTemplate,  // a relative path in the Template, anchored to the Template's file: written relative to the written file
  kTyped,     // a relative path typed into a node, anchored to the zone's file: written exactly as typed
  kZone,      // another zone's anonymous identifier, linked into a node: written as that zone's file, relative
  kFile,      // a file a Layer from File reads, by its identifier, linked into a node: written relative
};

// How Write writes one path, and where it came from.
struct WrittenPath {
  PathOrigin origin = PathOrigin::kTemplate;
  // The path as its source authored it, for kTemplate and kTyped; the begin node ID of the zone it names, for kZone;
  // empty for kFile, whose own identifier is the path.
  std::string source;
};

// A zone layer's write table: each path Write changes, by the string the layer holds, with where it came from. Any
// other path is written as authored. One string that two sources share keeps the first recorded. The table is keyed by
// string, as UsdUtilsModifyAssetPaths maps paths, so an absolute path the source authors as the very string a relative
// one anchors to is written relative too: both name one file, and the written set still resolves it.
using WriteTable = std::map<std::string, WrittenPath>;

// Replaces destination's content with source's, through TransferContent, then makes each relative asset path absolute,
// anchored to source's file, in one UsdUtilsModifyAssetPaths pass. An absolute path, an anonymous layer's identifier,
// and a resolver's identifier stay as authored, and so does a bare path such as prop.usda when no file beside source
// has that name, since a resolver's search paths may find it. An anonymous source has no file, so nothing is anchored.
// Returns the paths anchored, each from the Template (PathOrigin::kTemplate).
WriteTable CopyLayer(const PXR_NS::SdfLayerHandle& source, const PXR_NS::SdfLayerHandle& destination);

}  // namespace proscenium
