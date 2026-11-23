#include "zone_tables.h"

#include <pxr/base/vt/value.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/primSpec.h>

#include <map>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// Each entry's key, as a string, mapped to the node ID of its author.
template <class Key>
VtDictionary Authors(const std::map<Key, EditAuthor>& entries) {
  VtDictionary authors;
  for (const auto& [key, author] : entries) authors[key.GetString()] = VtValue(author.nodeId);
  return authors;
}

}  // namespace

void RecordTemplate(const SdfLayerHandle& layer, const std::string& beginId, EditTable& editTable) {
  const EditAuthor begin{beginId, EditKind::kTemplate};
  layer->Traverse(SdfPath::AbsoluteRootPath(), [&](const SdfPath& path) {
    if (path.IsPrimPath()) editTable.primSpecs[path] = begin;
  });
  for (const TfToken& field : layer->GetPseudoRoot()->ListInfoKeys()) editTable.layerFields[field] = begin;
}

VtDictionary ZoneReportData(const WriteTable& writeTable, const EditTable& editTable) {
  VtDictionary reportData;
  if (!writeTable.empty()) {
    VtDictionary anchored;
    for (const auto& [path, authored] : writeTable) anchored[path] = VtValue(authored);
    reportData["anchoredPaths"] = VtValue(anchored);
  }
  if (!editTable.primSpecs.empty()) reportData["primSpecs"] = VtValue(Authors(editTable.primSpecs));
  if (!editTable.layerFields.empty()) reportData["layerFields"] = VtValue(Authors(editTable.layerFields));
  return reportData;
}

}  // namespace proscenium
