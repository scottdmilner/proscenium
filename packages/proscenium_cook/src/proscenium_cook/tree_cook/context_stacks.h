// A stage's root layer that stacks a zone's layer over the zone's context (docs/phase3/node-tree.md "The zone's
// stage"): the zone's stage, which its nodes check and search against, and a Viewer's with Context on. The root holds
// nothing of its own, so the context is never authored into the zone's layer, and the zone's layer stays stronger.
#pragma once

#include <pxr/pxr.h>
#include <pxr/usd/sdf/layer.h>

namespace proscenium {

// Makes root's sublayers layer, then context, and gives root layer's timeCodesPerSecond and framesPerSecond, or none
// when layer authors none: Pcp scales a sublayer's time samples when its rate differs from the root's, so the root
// takes the rate the zone's layer has as a stage's root, and reads its samples unscaled. Changes only what differs, so
// a stage on root, kept between calls, recomposes only when the stack or a rate changes.
void StackOverContext(const PXR_NS::SdfLayerHandle& root, const PXR_NS::SdfLayerHandle& layer,
                      const PXR_NS::SdfLayerHandle& context);

}  // namespace proscenium
