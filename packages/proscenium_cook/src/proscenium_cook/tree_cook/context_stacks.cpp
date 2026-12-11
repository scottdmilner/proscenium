#include "context_stacks.h"

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/value.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/schema.h>

#include <string>
#include <vector>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

void StackOverContext(const SdfLayerHandle& root, const SdfLayerHandle& layer, const SdfLayerHandle& context) {
  const std::vector<std::string> sublayers{layer->GetIdentifier(), context->GetIdentifier()};
  if (root->GetSubLayerPaths() != sublayers) root->SetSubLayerPaths(sublayers);
  const SdfPath& pseudoRoot = SdfPath::AbsoluteRootPath();
  for (const TfToken& field : {SdfFieldKeys->TimeCodesPerSecond, SdfFieldKeys->FramesPerSecond}) {
    const VtValue rate = layer->GetField(pseudoRoot, field);
    if (rate.IsEmpty()) {
      if (root->HasField(pseudoRoot, field)) root->EraseField(pseudoRoot, field);
    } else if (root->GetField(pseudoRoot, field) != rate) {
      root->SetField(pseudoRoot, field, rate);
    }
  }
}

}  // namespace proscenium
