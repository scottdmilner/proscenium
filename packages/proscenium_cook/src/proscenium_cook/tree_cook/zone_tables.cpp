#include "zone_tables.h"

#include <pxr/base/vt/array.h>
#include <pxr/base/vt/types.h>
#include <pxr/base/vt/value.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/primSpec.h>
#include <pxr/usd/sdf/schema.h>
#include <pxr/usd/sdf/types.h>

#include <map>
#include <set>
#include <string>
#include <vector>

#include "list_op_values.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

VtStringArray PathStrings(const std::set<SdfPath>& paths) {
  VtStringArray strings;
  for (const SdfPath& path : paths) strings.push_back(path.GetString());
  return strings;
}

// One field of a spec that the edit table records.
struct RecordedField {
  TfToken name;
  bool isList = false;  // a list op, recorded item by item
};

// The fields the edit table records of a spec of specType, those the authoring context authors: of a prim spec, the
// metadata Create Prim and Edit Prim author, and of an attribute spec, its default opinion. None for any other spec.
const std::vector<RecordedField>& RecordedFields(SdfSpecType specType) {
  static const std::vector<RecordedField> prim{{SdfFieldKeys->Specifier},    {SdfFieldKeys->TypeName},
                                               {SdfFieldKeys->Active},       {SdfFieldKeys->Kind},
                                               {SdfFieldKeys->Instanceable}, {TfToken("apiSchemas"), true}};
  static const std::vector<RecordedField> attribute{{SdfFieldKeys->Default}};
  static const std::vector<RecordedField> none;
  if (specType == SdfSpecTypePrim) return prim;
  if (specType == SdfSpecTypeAttribute) return attribute;
  return none;
}

// One write table entry as the begin reports it: its origin, and the path as authored, or the zone it names.
VtDictionary WrittenPathReport(const WrittenPath& entry) {
  switch (entry.origin) {
    case PathOrigin::kTemplate:
      return {{"origin", VtValue(std::string("template"))}, {"authored", VtValue(entry.source)}};
    case PathOrigin::kTyped:
      return {{"origin", VtValue(std::string("typed"))}, {"authored", VtValue(entry.source)}};
    case PathOrigin::kZone:
      return {{"origin", VtValue(std::string("zone"))}, {"node", VtValue(entry.source)}};
    case PathOrigin::kFile:
      return {{"origin", VtValue(std::string("file"))}};
  }
  return {};
}

}  // namespace

void RecordTemplate(const SdfLayerHandle& layer, const std::string& beginId, EditTable& editTable) {
  const EditAuthor begin{beginId, EditKind::kTemplate};
  layer->Traverse(SdfPath::AbsoluteRootPath(), [&](const SdfPath& path) {
    const SdfSpecType specType = layer->GetSpecType(path);
    if (specType == SdfSpecTypePrim) editTable[SpecKey(path)] = begin;
    for (const RecordedField& field : RecordedFields(specType)) {
      if (!layer->HasField(path, field.name)) continue;
      if (!field.isList) {
        editTable[FieldKey(path, field.name)] = begin;
        continue;
      }
      // Each item in any of the field's lists, a delete's too.
      for (const std::string& item : ListOpItems(layer->GetField(path, field.name))) {
        editTable[ListItemKey(path, field.name, item)] = begin;
      }
    }
  });
  // Every metadata field the layer itself holds, its subLayers item by item, as a Sublayer node appends them.
  const SdfPath& root = SdfPath::AbsoluteRootPath();
  for (const TfToken& field : layer->GetPseudoRoot()->ListInfoKeys()) {
    if (field != SdfFieldKeys->SubLayers) {
      editTable[FieldKey(root, field)] = begin;
      continue;
    }
    const std::vector<std::string> sublayers = layer->GetSubLayerPaths();
    for (const std::string& sublayer : sublayers) editTable[ListItemKey(root, field, sublayer)] = begin;
  }
}

VtDictionary ZoneReportData(const WriteTable& writeTable, const EditTable& editTable, const ReadTable& readTable) {
  VtDictionary reportData;
  if (!writeTable.empty()) {
    VtDictionary written;
    for (const auto& [path, entry] : writeTable) written[path] = VtValue(WrittenPathReport(entry));
    reportData["writtenPaths"] = VtValue(written);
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
