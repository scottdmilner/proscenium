#include "zone_tables.h"

#include <pxr/base/tf/type.h>
#include <pxr/base/vt/array.h>
#include <pxr/base/vt/types.h>
#include <pxr/base/vt/value.h>
#include <pxr/usd/sdf/attributeSpec.h>
#include <pxr/usd/sdf/listOp.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/primSpec.h>

#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>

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

// Each entry keyed by a prim path and a token, such as a field, by its path's string, then the token, mapped to the
// node ID of its author.
VtDictionary AuthorsByPrim(const std::map<std::pair<SdfPath, TfToken>, EditAuthor>& entries) {
  std::map<std::string, VtDictionary> byPrim;
  for (const auto& [key, author] : entries)
    byPrim[key.first.GetString()][key.second.GetString()] = VtValue(author.nodeId);
  VtDictionary authors;
  for (const auto& [prim, fields] : byPrim) authors[prim] = VtValue(fields);
  return authors;
}

VtStringArray PathStrings(const std::set<SdfPath>& paths) {
  VtStringArray strings;
  for (const SdfPath& path : paths) strings.push_back(path.GetString());
  return strings;
}

}  // namespace

const std::vector<TfToken>& PrimMetadataKeys() {
  static const std::vector<TfToken> keys{SdfFieldKeys->Specifier, SdfFieldKeys->TypeName, SdfFieldKeys->Active,
                                         SdfFieldKeys->Kind, SdfFieldKeys->Instanceable};
  return keys;
}

void RecordTemplate(const SdfLayerHandle& layer, const std::string& beginId, EditTable& editTable) {
  const EditAuthor begin{beginId, EditKind::kTemplate};
  layer->Traverse(SdfPath::AbsoluteRootPath(), [&](const SdfPath& path) {
    if (path.IsPrimPath()) {
      editTable.primSpecs[path] = begin;
      const SdfPrimSpecHandle prim = layer->GetPrimAtPath(path);
      for (const TfToken& field : PrimMetadataKeys()) {
        if (prim->HasInfo(field)) editTable.primMetadata[{path, field}] = begin;
      }
      // Each item in any of its apiSchemas' lists, a delete's too, and an add's or reorder's, USD's older forms.
      // Held by its TfType, since a list op Sdf made fails IsHolding in the module (node_contexts.cpp EditApiSchemas).
      static const TfToken kApiSchemas("apiSchemas");
      const VtValue apiSchemas = prim->GetInfo(kApiSchemas);
      if (apiSchemas.GetType() == TfType::Find<SdfTokenListOp>()) {
        const auto& listOp = apiSchemas.UncheckedGet<SdfTokenListOp>();
        for (const TfTokenVector& items :
             {listOp.GetExplicitItems(), listOp.GetPrependedItems(), listOp.GetAppendedItems(),
              listOp.GetDeletedItems(), listOp.GetAddedItems(), listOp.GetOrderedItems()}) {
          for (const TfToken& item : items) editTable.apiSchemas[{path, item}] = begin;
        }
      }
    } else if (const SdfAttributeSpecHandle attribute = layer->GetAttributeAtPath(path);
               attribute && attribute->HasDefaultValue()) {
      editTable.defaultOpinions[path] = begin;
    }
  });
  for (const TfToken& field : layer->GetPseudoRoot()->ListInfoKeys()) editTable.layerMetadata[field] = begin;
}

VtDictionary ZoneReportData(const WriteTable& writeTable, const EditTable& editTable, const ReadTable& readTable) {
  VtDictionary reportData;
  if (!writeTable.empty()) {
    VtDictionary anchored;
    for (const auto& [path, authored] : writeTable) anchored[path] = VtValue(authored);
    reportData["anchoredPaths"] = VtValue(anchored);
  }
  if (!editTable.primSpecs.empty()) reportData["primSpecs"] = VtValue(Authors(editTable.primSpecs));
  if (!editTable.primMetadata.empty()) reportData["primMetadata"] = VtValue(AuthorsByPrim(editTable.primMetadata));
  if (!editTable.apiSchemas.empty()) reportData["apiSchemas"] = VtValue(AuthorsByPrim(editTable.apiSchemas));
  if (!editTable.defaultOpinions.empty()) reportData["defaultOpinions"] = VtValue(Authors(editTable.defaultOpinions));
  if (!editTable.layerMetadata.empty()) reportData["layerMetadata"] = VtValue(Authors(editTable.layerMetadata));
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
