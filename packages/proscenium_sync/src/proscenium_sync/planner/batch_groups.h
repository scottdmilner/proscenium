// The drawn copies a batch shows as instances of one prototype (DECISIONS.md "Display representation", M4 D8), grouped
// in the planner, as the bridge's batch_groups groups plan objects, so application needn't regroup every copy in
// Python.
//
// Copies share a group when they have the same translator, content, and destinations, and only a translator that
// batches groups its copies (Batches in translators/translators.h). Provisional: material slots (M9) and object color
// and constant primvars' attribute types (M10) join the key as the plan gains them, string primvars aside, which
// batches leave out. A placeholder or marker is in no group. Copies whose world transforms are equal in float32, as
// Blender stores them, go to separate groups, each a repeat: a pick names an instance by its prototype and world
// matrix.
#pragma once

#include <pxr/base/vt/array.h>
#include <pxr/pxr.h>

#include <cstddef>
#include <vector>

#include "plan.h"

namespace proscenium {

struct BatchGroup {
  // What the group's instances share.
  int translatorIndex = -1;  // a Translator
  int contentIndex = -1;     // in its translator's table in Plan::contents
  bool visibleInViewport = false;
  bool visibleInRender = false;
  int coincidentCopyIndex = 0;     // among groups with the same key, by coincident world transform
  PXR_NS::VtIntArray copyIndices;  // copy indices, ascending
};

struct BatchGroups {
  std::vector<BatchGroup> groups;           // of at least the minimum members, in order of their first member
  PXR_NS::VtIntArray unbatchedCopyIndices;  // every other copy, ascending
};

// Groups `plan`'s copies, keeping a group of fewer than `minimum` copies as individual copies. Runs without
// the GIL.
BatchGroups GroupForBatches(const Plan& plan, std::size_t minimum);

}  // namespace proscenium
