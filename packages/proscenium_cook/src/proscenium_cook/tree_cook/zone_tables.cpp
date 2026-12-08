#include "zone_tables.h"

#include <pxr/base/vt/array.h>
#include <pxr/base/vt/types.h>
#include <pxr/base/vt/value.h>
#include <pxr/usd/sdf/attributeSpec.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/primSpec.h>

#include <map>
#include <set>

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

VtStringArray PathStrings(const std::set<SdfPath>& paths) {
  VtStringArray strings;
  for (const SdfPath& path : paths) strings.push_back(path.GetString());
  return strings;
}

}  // namespace

void RecordTemplate(const SdfLayerHandle& layer, const std::string& beginId, EditTable& editTable) {
  const EditAuthor begin{beginId, EditKind::kTemplate};
  layer->Traverse(SdfPath::AbsoluteRootPath(), [&](const SdfPath& path) {
    if (path.IsPrimPath()) {
      editTable.primSpecs[path] = begin;
    } else if (const SdfAttributeSpecHandle attribute = layer->GetAttributeAtPath(path);
               attribute && attribute->HasDefaultValue()) {
      editTable.defaultOpinions[path] = begin;
    }
  });
  for (const TfToken& field : layer->GetPseudoRoot()->ListInfoKeys()) editTable.layerFields[field] = begin;
}

VtDictionary ZoneReportData(const WriteTable& writeTable, const EditTable& editTable, const ReadTable& readTable) {
  VtDictionary reportData;
  if (!writeTable.empty()) {
    VtDictionary anchored;
    for (const auto& [path, authored] : writeTable) anchored[path] = VtValue(authored);
    reportData["anchoredPaths"] = VtValue(anchored);
  }
  if (!editTable.primSpecs.empty()) reportData["primSpecs"] = VtValue(Authors(editTable.primSpecs));
  if (!editTable.defaultOpinions.empty()) reportData["defaultOpinions"] = VtValue(Authors(editTable.defaultOpinions));
  if (!editTable.layerFields.empty()) reportData["layerFields"] = VtValue(Authors(editTable.layerFields));
  if (!readTable.prims.empty() || !readTable.subtrees.empty() || !readTable.properties.empty()) {
    VtDictionary reads;
    if (!readTable.prims.empty()) reads["prims"] = VtValue(PathStrings(readTable.prims));
    if (!readTable.subtrees.empty()) reads["subtrees"] = VtValue(PathStrings(readTable.subtrees));
    if (!readTable.properties.empty()) reads["properties"] = VtValue(PathStrings(readTable.properties));
    reportData["recordedReads"] = VtValue(reads);
  }
  return reportData;
}

}  // namespace proscenium
