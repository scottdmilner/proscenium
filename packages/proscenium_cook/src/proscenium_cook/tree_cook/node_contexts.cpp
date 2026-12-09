#include "node_contexts.h"

#include <pxr/base/tf/diagnostic.h>
#include <pxr/base/tf/errorMark.h>
#include <pxr/base/tf/pathUtils.h>
#include <pxr/base/tf/stringUtils.h>
#include <pxr/base/tf/type.h>
#include <pxr/usd/ar/resolvedPath.h>
#include <pxr/usd/ar/resolver.h>
#include <pxr/usd/sdf/assetPath.h>
#include <pxr/usd/sdf/attributeSpec.h>
#include <pxr/usd/sdf/listOp.h>
#include <pxr/usd/sdf/primSpec.h>
#include <pxr/usd/sdf/schema.h>

#include <algorithm>

#include "value_types.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// Why the property facts describe can't take a default opinion: a relationship, or an attribute of a type USD doesn't
// know. Nothing for an attribute that can, or for no property, where a new attribute can be made.
std::optional<OpinionResult> Refusal(const PropertyFacts& facts) {
  if (!facts.exists) return std::nullopt;
  if (!facts.isAttribute) return OpinionResult::kNotAnAttribute;
  if (!facts.typeName) return OpinionResult::kUnknownType;
  return std::nullopt;
}

}  // namespace

VtValue TreeInputReader::Read(const TfToken& attributeName) const {
  // A link that brings a value: the first one's, traced back through muted nodes.
  const std::vector<OutputRef> sources = graph_.Sources(node_, attributeName);
  if (!sources.empty()) return valueOf_(sources.front());
  const TreeNode& node = tree_.nodes[node_];
  // A linked input whose links bring no value, because each leads to a node that failed, can't run, or is muted with
  // no pass-through, stays empty: a link overrides the authored value and the default.
  const bool linked = node.links.find(attributeName) != node.links.end();
  if (linked) return {};
  // An unlinked input or a property the node authors: its own value.
  if (const SdfAttributeSpecHandle attribute = node.spec->GetAttributes().get(attributeName);
      attribute && attribute->HasDefaultValue()) {
    return attribute->GetDefaultValue();
  }
  // Unauthored, it reads as its definition's default. An attribute no definition has reads as nothing.
  const AttributeDefinition* attributeDefinition =
      node.definition ? node.definition->FindAttribute(attributeName) : nullptr;
  if (attributeDefinition == nullptr) return {};
  // A fixed type's default is its definition's.
  if (attributeDefinition->typeProperty.IsEmpty()) return attributeDefinition->defaultValue;
  // A dynamic type whose type property names no socket type, an error of its own, reads as nothing.
  const SdfValueTypeName socketType = node.SocketType(*attributeDefinition);
  if (!socketType) return {};
  // A dynamic type takes the default value of the type the tree authors it with, such as (0, 0, 0) for a float3. The
  // loader holds the definition's default to that same value (node_definitions.cpp CheckDynamicTypes).
  return TreeValueType(socketType).GetDefaultValue();
}

std::vector<VtValue> TreeInputReader::ReadAll(const TfToken& attributeName) const {
  std::vector<VtValue> values;
  for (const OutputRef& source : graph_.Sources(node_, attributeName)) values.push_back(valueOf_(source));
  return values;
}

bool TreeInputReader::IsAuthored(const TfToken& attributeName) const {
  const SdfAttributeSpecHandle attribute = tree_.nodes[node_].spec->GetAttributes().get(attributeName);
  return attribute && attribute->HasDefaultValue();
}

std::optional<std::string> NodeContext::ExpandPath(const std::string& path, const TfToken& attributeName) const {
  if (TfStringStartsWith(path, "//")) {
    if (baseDirectory_.empty()) {
      ReportError(DiagnosticCode::kMissingBaseDirectory,
                  "\"" + path + "\" is relative to the .blend: save the .blend to give it a directory",
                  AttributePath(attributeName));
      return std::nullopt;
    }
    return TfStringCatPaths(baseDirectory_, path.substr(2));
  }
  // A bare relative path, such as base.usda, isn't warned of: it may be an identifier a custom resolver reads.
  if (TfStringStartsWith(path, "./") || TfStringStartsWith(path, "../") || TfStringStartsWith(path, ".\\") ||
      TfStringStartsWith(path, "..\\")) {
    ReportWarning(
        DiagnosticCode::kWorkingDirectoryPath,
        "\"" + path + "\" resolves against the working directory, not the .blend's: start it with // for that",
        AttributePath(attributeName));
  }
  return path;
}

bool AuthoringContext::HasPrimSpec(const SdfPath& path) const {
  return static_cast<bool>(zone_.layer->GetPrimAtPath(path));
}

std::optional<SdfSpecifier> AuthoringContext::PrimSpecifier(const SdfPath& path) const {
  const SdfPrimSpecHandle prim = zone_.layer->GetPrimAtPath(path);
  if (!prim) return std::nullopt;
  return prim->GetSpecifier();
}

const EditAuthor* AuthoringContext::PrimSpecAuthor(const SdfPath& path) const {
  const auto found = zone_.edits.find(SpecKey(path));
  return found == zone_.edits.end() ? nullptr : &found->second;
}

SdfPrimSpecHandle AuthoringContext::EnsurePrimSpec(const SdfPath& path) {
  zone_.stage.OpenChangeBlock();  // a read may have closed it
  // Each missing prim, root first, becomes an over, as SdfCreatePrimInLayer makes it, and is this node's.
  SdfPathVector missing;
  for (SdfPath prim = path; prim.IsPrimPath() && !HasPrimSpec(prim); prim = prim.GetParentPath()) {
    missing.push_back(prim);
  }
  const SdfPrimSpecHandle prim = SdfCreatePrimInLayer(zone_.layer, path);
  // Each one it made is recorded, even when it fails partway, so every spec the layer holds has its entry.
  for (const SdfPath& made : missing) {
    if (!HasPrimSpec(made)) continue;
    zone_.edits[SpecKey(made)] = {NodeId(), EditKind::kMissingAncestor};
    zone_.edits[FieldKey(made, SdfFieldKeys->Specifier)] = {NodeId(), EditKind::kMissingAncestor};
  }
  return prim;
}

SdfPathVector AuthoringContext::MatchPrims(const SdfPathExpression& expression, const TfToken& attributeName) const {
  const PrimMatches matches = zone_.stage.MatchPrims(expression);
  for (const InstanceProxy& skipped : matches.skipped) {
    ReportWarning(DiagnosticCode::kInsideInstance,
                  skipped.path.GetString() + " is inside the instance " + skipped.instance.GetString() +
                      ", whose prototype the zone's stage composes in its place, so it isn't edited; edit the "
                      "prototype's source, or make " +
                      skipped.instance.GetString() + " not instanceable",
                  AttributePath(attributeName));
  }
  for (const PatternInsideInstance& inside : matches.patternsInsideInstances) {
    ReportWarning(DiagnosticCode::kInsideInstance,
                  inside.pattern + " reaches only prims inside the instance " + inside.instance.GetString() +
                      ", whose prototype the zone's stage composes in their place, so it edits none; edit the "
                      "prototype's source, or make " +
                      inside.instance.GetString() + " not instanceable",
                  AttributePath(attributeName));
  }
  // A prim it names inside an instance, or a pattern that reaches only into one, has had its warning, which says why
  // nothing is edited.
  if (matches.matched.empty() && matches.skipped.empty() && matches.patternsInsideInstances.empty() &&
      !matches.unevaluable) {
    ReportWarning(DiagnosticCode::kNoMatchedPrims,
                  expression.IsEmpty() ? attributeName.GetString() + " is empty, so it matches no prim"
                                       : attributeName.GetString() + " \"" + expression.GetText() +
                                             "\" matches no prim on the zone's stage",
                  AttributePath(attributeName));
  }
  return matches.matched;
}

PropertyFacts AuthoringContext::ReadProperty(const SdfPath& propertyPath) const {
  const auto kept = properties_.find(propertyPath);
  if (kept != properties_.end()) return kept->second;
  return properties_[propertyPath] = zone_.stage.ReadProperty(propertyPath);
}

void AuthoringContext::CreatePrimSpec(const SdfPath& path, SdfSpecifier specifier, const TfToken& typeName) {
  const SdfPrimSpecHandle prim = EnsurePrimSpec(path);
  if (!prim) return;  // its Tf error is the node's
  // A new type name may give the prim other built-in properties.
  properties_.clear();
  prim->SetSpecifier(specifier);
  Replace(zone_.edits[FieldKey(path, SdfFieldKeys->Specifier)], "the specifier of " + path.GetString());
  // The spec takes the type name given, so an implicit over it takes that an earlier node gave a type keeps none when
  // the type name is empty, which replaces that node's. The over's other metadata and its properties stay.
  if (!typeName.IsEmpty()) {
    prim->SetTypeName(typeName.GetString());
    Replace(zone_.edits[FieldKey(path, SdfFieldKeys->TypeName)], "the type name of " + path.GetString());
  } else if (prim->HasInfo(SdfFieldKeys->TypeName)) {
    prim->ClearInfo(SdfFieldKeys->TypeName);
    const EditKey key = FieldKey(path, SdfFieldKeys->TypeName);
    Replace(zone_.edits[key], "the type name of " + path.GetString());
    zone_.edits.erase(key);
  }
  zone_.edits[SpecKey(path)] = {NodeId()};
}

SdfPrimSpecHandle AuthoringContext::EditedPrimSpec(const SdfPath& path) {
  // A prim the layer has no spec for gets an over, the node's own, as an existing prim's edit in a stronger layer does.
  const bool hadPrimSpec = HasPrimSpec(path);
  const SdfPrimSpecHandle prim = EnsurePrimSpec(path);
  if (prim && !hadPrimSpec) zone_.edits[SpecKey(path)] = {NodeId()};
  return prim;
}

void AuthoringContext::SetPrimMetadata(const SdfPath& path, const PrimMetadataEdits& edits) {
  const SdfPrimSpecHandle prim = EditedPrimSpec(path);
  if (!prim) return;  // its Tf error is the node's
  // Sdf's typed setters, so a specifier's value is made inside usd_ms (AGENTS.md "Values the module shares with USD").
  // A value Sdf refuses posts a Tf error, which stays posted as the node's own, and isn't recorded.
  const auto set = [&](const TfToken& field, const std::string& name, const auto& setter) {
    const TfErrorMark mark;
    setter();
    if (mark.IsClean()) Replace(zone_.edits[FieldKey(path, field)], "the " + name + " of " + path.GetString());
  };
  if (edits.specifier) {
    set(SdfFieldKeys->Specifier, "specifier", [&] { prim->SetSpecifier(*edits.specifier); });
  }
  if (edits.typeName) {
    // A new type name may give the prim other built-in properties.
    properties_.clear();
    set(SdfFieldKeys->TypeName, "type name", [&] { prim->SetTypeName(edits.typeName->GetString()); });
  }
  if (edits.active) set(SdfFieldKeys->Active, "active", [&] { prim->SetActive(*edits.active); });
  if (edits.kind) set(SdfFieldKeys->Kind, "kind", [&] { prim->SetKind(*edits.kind); });
  if (edits.instanceable) {
    set(SdfFieldKeys->Instanceable, "instanceable", [&] { prim->SetInstanceable(*edits.instanceable); });
  }
}

void AuthoringContext::ApplyApiSchema(const SdfPath& path, const TfToken& item) {
  static_cast<void>(EditApiSchemas(path, item, true));  // an apply is never refused
}

bool AuthoringContext::RemoveApiSchema(const SdfPath& path, const TfToken& item) {
  return EditApiSchemas(path, item, false);
}

bool AuthoringContext::EditApiSchemas(const SdfPath& path, const TfToken& item, bool apply) {
  static const TfToken kApiSchemas("apiSchemas");
  // A removal from a list op with add or reorder items, USD's older forms, is refused, as RemoveAppliedSchema refuses
  // it, before any spec is made: those items would still apply what it deletes.
  if (const SdfPrimSpecHandle existing = zone_.layer->GetPrimAtPath(path); existing && !apply) {
    const VtValue authored = existing->GetInfo(kApiSchemas);
    if (authored.GetType() == TfType::Find<SdfTokenListOp>()) {
      const auto& listOp = authored.UncheckedGet<SdfTokenListOp>();
      if (!listOp.GetAddedItems().empty() || !listOp.GetOrderedItems().empty()) return false;
    }
  }
  const SdfPrimSpecHandle prim = EditedPrimSpec(path);
  if (!prim) return true;  // its Tf error is the node's
  // A list op is a value Sdf refuses when the module makes it, as it does a value block (AGENTS.md "Values the module
  // shares with USD"), so the edit is made in place in one usd_ms made: the spec's own, or, unauthored, the schema's
  // empty fallback. It's held by its TfType, since IsHolding compares the module's type information.
  VtValue value = prim->GetInfo(kApiSchemas);
  if (value.GetType() != TfType::Find<SdfTokenListOp>()) value = SdfSchema::GetInstance().GetFallback(kApiSchemas);
  if (value.GetType() != TfType::Find<SdfTokenListOp>()) {
    TF_CODING_ERROR("apiSchemas has no token list op to edit on <%s>", path.GetText());
    return true;
  }
  // As UsdPrim::AddAppliedSchema and RemoveAppliedSchema edit the list op: an explicit one's items, else the prepended
  // items, which an applied item joins at their end unless it's prepended or appended already, and the appended and
  // deleted items, which a removed one leaves and joins. An edit that changes nothing authors and records nothing.
  const auto has = [&](const TfTokenVector& items) {
    return std::find(items.begin(), items.end(), item) != items.end();
  };
  const auto& before = value.UncheckedGet<SdfTokenListOp>();
  const bool unchanged = [&] {
    if (before.IsExplicit()) return has(before.GetExplicitItems()) == apply;
    const bool listed = has(before.GetPrependedItems()) || has(before.GetAppendedItems());
    return apply ? listed : !listed && has(before.GetDeletedItems());
  }();
  if (unchanged) return true;
  // An applied schema gives the prim its built-in properties, as a type name does.
  properties_.clear();
  const auto added = [&](TfTokenVector items) {
    if (!has(items)) items.push_back(item);
    return items;
  };
  const auto without = [&](TfTokenVector items) {
    items.erase(std::remove(items.begin(), items.end(), item), items.end());
    return items;
  };
  value.UncheckedMutate<SdfTokenListOp>([&](SdfTokenListOp& listOp) {
    if (listOp.IsExplicit()) {
      listOp.SetExplicitItems(apply ? added(listOp.GetExplicitItems()) : without(listOp.GetExplicitItems()));
    } else if (apply) {
      listOp.SetPrependedItems(added(listOp.GetPrependedItems()));
    } else {
      listOp.SetPrependedItems(without(listOp.GetPrependedItems()));
      listOp.SetAppendedItems(without(listOp.GetAppendedItems()));
      listOp.SetDeletedItems(added(listOp.GetDeletedItems()));
    }
  });
  const TfErrorMark mark;
  prim->SetInfo(kApiSchemas, value);
  if (mark.IsClean()) {
    Replace(zone_.edits[ListItemKey(path, kApiSchemas, item.GetString())],
            item.GetString() + " in the apiSchemas of " + path.GetString());
  }
  return true;
}

void AuthoringContext::Replace(EditAuthor& author, const std::string& what) {
  // Only the last writer is kept, and an earlier node of the chain whose entry this replaces warns, so an edit it shows
  // isn't lost silently. The warning has no source path, as what it names is the zone's, not the tree's, so the
  // message names it.
  if (author.kind == EditKind::kAuthored && !author.nodeId.empty() && author.nodeId != NodeId()) {
    Diagnostics().AddNode(author.nodeId, Severity::kWarning, DiagnosticCode::kReplacedEdit,
                          what + " is replaced by \"" + NodeId() + "\"");
  }
  author = {NodeId()};
}

OpinionResult AuthoringContext::SetDefaultOpinion(const SdfPath& attributePath, const SdfValueTypeName& type,
                                                  const VtValue& value) {
  PropertyFacts fields = ReadProperty(attributePath);
  if (const std::optional<OpinionResult> refused = Refusal(fields)) return *refused;
  // A new attribute takes type, and PropertyFacts' defaults: varying and custom.
  if (!fields.exists) fields.typeName = type;
  VtValue authored = AttributeValue(value, fields.typeName);
  if (authored.IsEmpty()) return OpinionResult::kNoConversion;
  // An asset path typed relative is anchored, so the zone's stage resolves it from the zone's file.
  if (authored.IsHolding<SdfAssetPath>()) {
    authored = VtValue(SdfAssetPath(AnchoredAssetPath(authored.UncheckedGet<SdfAssetPath>().GetAssetPath())));
  }
  AuthorDefaultOpinion(attributePath, fields, authored);
  return OpinionResult::kAuthored;
}

OpinionResult AuthoringContext::BlockDefaultOpinion(const SdfPath& attributePath) {
  const PropertyFacts fields = ReadProperty(attributePath);
  // An attribute the stage doesn't have has nothing to block: its block would only make one.
  if (!fields.exists) return OpinionResult::kNothingToBlock;
  if (const std::optional<OpinionResult> refused = Refusal(fields)) return *refused;
  AuthorDefaultOpinion(attributePath, fields, ValueBlock());
  return OpinionResult::kAuthored;
}

void AuthoringContext::AuthorDefaultOpinion(const SdfPath& attributePath, const PropertyFacts& fields,
                                            const VtValue& value) {
  const SdfPrimSpecHandle prim = EditedPrimSpec(attributePath.GetPrimPath());
  if (!prim) return;  // its Tf error is the node's
  // A new spec takes the fields given, the stage's or a new attribute's.
  SdfAttributeSpecHandle attribute = zone_.layer->GetAttributeAtPath(attributePath);
  if (!attribute) {
    attribute =
        SdfAttributeSpec::New(prim, attributePath.GetName(), fields.typeName, fields.variability, fields.custom);
    if (!attribute) return;  // its Tf error is the node's
  } else if (attribute->GetTypeName() != fields.typeName) {
    // The layer's spec has the stage's type, as the stage's root layer, except for a schema's attribute, whose type is
    // its schema's whatever a spec authors, such as a Template's float radius on a Sphere. That spec takes the stage's
    // type, so value, of the stage's type, isn't narrowed to the spec's. Its variability stays as authored: USD
    // composes the schema's whatever the spec says, and no value depends on it.
    attribute->SetField(SdfFieldKeys->TypeName, VtValue(fields.typeName.GetAsToken()));
  }
  attribute->SetDefaultValue(value);
  // The spec's own time samples are stronger than its default at every numeric time, so a default under them would
  // have no effect there; clearing them makes value hold at every time, as it does over a weaker layer's samples.
  if (attribute->HasInfo(SdfFieldKeys->TimeSamples)) attribute->ClearInfo(SdfFieldKeys->TimeSamples);
  // Update what ReadProperty keeps for this path to the attribute just authored, so reading it again returns what the
  // stage would, without a read that closes the change block.
  PropertyFacts& kept = properties_[attributePath];
  kept = fields;
  kept.exists = kept.isAttribute = true;
  Replace(zone_.edits[FieldKey(attributePath, SdfFieldKeys->Default)],
          "the default opinion of " + attributePath.GetString());
}

std::string AuthoringContext::AnchoredAssetPath(const std::string& typed) {
  // A zone with no file has nothing to anchor to, and an absolute path or a resolver's identifier stays as typed. A
  // bare path is anchored only when a file beside the zone's has its name, as the resolver anchors a search path.
  if (zone_.file.empty() || typed.empty() || !TfIsRelativePath(typed)) return typed;
  std::string anchored = ArGetResolver().CreateIdentifier(typed, ArResolvedPath(zone_.file));
  if (anchored != typed) zone_.writes[anchored] = typed;
  return anchored;
}

void AuthoringContext::SetLayerMetadata(const TfToken& field, const VtValue& value) {
  zone_.stage.OpenChangeBlock();  // a read may have closed it
  // A field Sdf refuses posts a Tf error, which stays posted as the node's own, and isn't recorded.
  const TfErrorMark mark;
  zone_.layer->SetField(SdfPath::AbsoluteRootPath(), field, value);
  if (mark.IsClean()) zone_.edits[FieldKey(SdfPath::AbsoluteRootPath(), field)] = {NodeId()};
}

}  // namespace proscenium
