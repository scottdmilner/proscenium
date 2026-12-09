// A zone's tables as its begin reports them, and the Template's content in its edit table (docs/phase3/node-tree.md
// "Provenance").
#pragma once

#include <pxr/base/vt/dictionary.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/layer.h>

#include <string>

#include "edit_table.h"
#include "layer_copies.h"
#include "zone_stage.h"

namespace proscenium {

// Gives the Template's content, copied into layer, to the begin in the edit table: each prim spec, a spec inside a
// variant keyed by its path there, such as /A{look=red}Child, each field of a prim spec or an attribute spec that the
// authoring context authors, a list field item by item, and each layer metadata field, its subLayers item by item.
void RecordTemplate(const PXR_NS::SdfLayerHandle& layer, const std::string& beginId, EditTable& editTable);

// The begin's report data, its zone's tables, each left out when empty:
// - writtenPaths, its write table: each path Write changes, by the string its layer holds, mapped to its origin,
//   "template", "typed", "zone", or "file", and, as its origin has one, the path as authored or the begin node ID of
//   the zone it names (layer_copies.h);
// - editedSpecs, the edit table's specs, each spec's path mapped to the node ID of the node that wrote it;
// - editedFields, the edit table's fields, by spec path, / for the layer's own: each field mapped to the node ID of
//   the node that last wrote it, such as an attribute's default, or, for a list field such as a prim's apiSchemas, to
//   each of its items mapped to the node ID of the node that last edited it;
// - recordedReads, the paths its chain read from the zone's stage, by kind: prims, subtrees, and properties.
PXR_NS::VtDictionary ZoneReportData(const WriteTable& writeTable, const EditTable& editTable,
                                    const ReadTable& readTable);

}  // namespace proscenium
