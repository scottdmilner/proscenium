#include "zone_tables.h"

#include <pxr/base/tf/type.h>
#include <pxr/base/vt/array.h>
#include <pxr/base/vt/types.h>
#include <pxr/base/vt/value.h>
#include <pxr/usd/sdf/attributeSpec.h>
#include <pxr/usd/sdf/listOp.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/primSpec.h>
#include <pxr/usd/sdf/schema.h>

#include <map>
#include <set>
#include <string>
#include <vector>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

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
      editTable[SpecKey(path)] = begin;
      const SdfPrimSpecHandle prim = layer->GetPrimAtPath(path);
      for (const TfToken& field : PrimMetadataKeys()) {
        if (prim->HasInfo(field)) editTable[FieldKey(path, field)] = begin;
      }
      // Each item in any of its apiSchemas' lists, a delete's too, and an add's or reorder's, USD's older forms.
      // Held by its TfType, since a list op Sdf made fails IsHolding in the module (authoring_context.cpp
      // EditApiSchemas).
      static const TfToken kApiSchemas("apiSchemas");
      const VtValue apiSchemas = prim->GetInfo(kApiSchemas);
      if (apiSchemas.GetType() == TfType::Find<SdfTokenListOp>()) {
        const auto& listOp = apiSchemas.UncheckedGet<SdfTokenListOp>();
        for (const TfTokenVector& items :
             {listOp.GetExplicitItems(), listOp.GetPrependedItems(), listOp.GetAppendedItems(),
              listOp.GetDeletedItems(), listOp.GetAddedItems(), listOp.GetOrderedItems()}) {
          for (const TfToken& item : items) editTable[ListItemKey(path, kApiSchemas, item.GetString())] = begin;
        }
      }
    } else if (const SdfAttributeSpecHandle attribute = layer->GetAttributeAtPath(path);
               attribute && attribute->HasDefaultValue()) {
      editTable[FieldKey(path, SdfFieldKeys->Default)] = begin;
    }
  });
  for (const TfToken& field : layer->GetPseudoRoot()->ListInfoKeys())
    editTable[FieldKey(SdfPath::AbsoluteRootPath(), field)] = begin;
}

VtDictionary ZoneReportData(const WriteTable& writeTable, const EditTable& editTable, const ReadTable& readTable) {
  VtDictionary reportData;
  if (!writeTable.empty()) {
    VtDictionary anchored;
    for (const auto& [path, authored] : writeTable) anchored[path] = VtValue(authored);
    reportData["anchoredPaths"] = VtValue(anchored);
  }
  // The edit table, as its keys order it: each spec, then each spec's fields, a list field's items under the field.
  VtDictionary specs;
  std::map<std::string, VtDictionary> fields;
  std::map<std::string, std::map<std::string, VtDictionary>> listItems;
  for (const auto& [key, author] : editTable) {
    const VtValue node(author.nodeId);
    const std::string& path = key.path.GetString();
    if (key.field.IsEmpty()) {
      specs[path] = node;
    } else if (key.item.empty()) {
      fields[path][key.field.GetString()] = node;
    } else {
      listItems[path][key.field.GetString()][key.item] = node;
    }
  }
  for (const auto& [path, byField] : listItems) {
    for (const auto& [field, items] : byField) fields[path][field] = VtValue(items);
  }
  if (!specs.empty()) reportData["editedSpecs"] = VtValue(specs);
  if (!fields.empty()) {
    VtDictionary byPath;
    for (const auto& [path, byField] : fields) byPath[path] = VtValue(byField);
    reportData["editedFields"] = VtValue(byPath);
  }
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
