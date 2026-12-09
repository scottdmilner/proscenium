#include "authoring_context.h"

#include <pxr/base/tf/diagnostic.h>
#include <pxr/usd/sdf/assetPath.h>
#include <pxr/usd/sdf/attributeSpec.h>
#include <pxr/usd/sdf/layer.h>
#include <pxr/usd/sdf/listOp.h>
#include <pxr/usd/sdf/primSpec.h>
#include <pxr/usd/sdf/schema.h>

#include <algorithm>

#include "list_op_values.h"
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

bool AuthoringContext::HasPrimSpec(const SdfPath& path) const { return zone_.layer.HasPrimSpec(path); }

std::optional<SdfSpecifier> AuthoringContext::PrimSpecifier(const SdfPath& path) const {
  return zone_.layer.PrimSpecifier(path);
}

const EditAuthor* AuthoringContext::PrimSpecAuthor(const SdfPath& path) const {
  return zone_.layer.AuthorOf(SpecKey(path));
}

void AuthoringContext::ForgetProperties(const EditKey& key) {
  // What a prim's properties are may follow from any field of the prim or the layer, as its built-in ones do from its
  // type name and its applied schemas, so only a write to a property's own fields leaves the kept facts standing.
  if (!key.path.IsPropertyPath()) properties_.clear();
}

bool AuthoringContext::AuthorEdit(const EditKey& key, const std::string& what, const SpecEdit& author) {
  ForgetProperties(key);
  return zone_.layer.AuthorEdit(key, what, NodeId(), author);
}

bool AuthoringContext::AuthorClear(const EditKey& key, const std::string& what, const SpecEdit& clear) {
  ForgetProperties(key);
  return zone_.layer.AuthorClear(key, what, NodeId(), clear);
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
  // A new type name may give the prim other built-in properties.
  ForgetProperties(SpecKey(path));
  if (!zone_.layer.AuthorPrimSpec(path, NodeId())) return;  // its Tf error is the node's
  AuthorEdit(FieldKey(path, SdfFieldKeys->Specifier), "the specifier of " + path.GetString(),
             [&](const SdfPrimSpecHandle& prim) { prim->SetSpecifier(specifier); });
  // The spec takes the type name given, so an implicit over it takes that an earlier node gave a type keeps none when
  // the type name is empty, which replaces that node's. The over's other metadata and its properties stay.
  const EditKey typeNameKey = FieldKey(path, SdfFieldKeys->TypeName);
  const std::string what = "the type name of " + path.GetString();
  if (!typeName.IsEmpty()) {
    AuthorEdit(typeNameKey, what, [&](const SdfPrimSpecHandle& prim) { prim->SetTypeName(typeName.GetString()); });
  } else if (!zone_.layer.PrimField(path, SdfFieldKeys->TypeName).IsEmpty()) {
    AuthorClear(typeNameKey, what, [](const SdfPrimSpecHandle& prim) { prim->ClearInfo(SdfFieldKeys->TypeName); });
  }
}

void AuthoringContext::SetPrimMetadata(const SdfPath& path, const PrimMetadataEdits& edits) {
  // Sdf's typed setters, so a specifier's value is made inside usd_ms (AGENTS.md "Values the module shares with USD").
  // A value Sdf refuses posts a Tf error, which stays posted as the node's own, and isn't recorded.
  const auto set = [&](const TfToken& field, const std::string& name, const SpecEdit& setter) {
    AuthorEdit(FieldKey(path, field), "the " + name + " of " + path.GetString(), setter);
  };
  if (edits.specifier) {
    set(SdfFieldKeys->Specifier, "specifier",
        [&](const SdfPrimSpecHandle& prim) { prim->SetSpecifier(*edits.specifier); });
  }
  if (edits.typeName) {
    set(SdfFieldKeys->TypeName, "type name",
        [&](const SdfPrimSpecHandle& prim) { prim->SetTypeName(edits.typeName->GetString()); });
  }
  if (edits.active) {
    set(SdfFieldKeys->Active, "active", [&](const SdfPrimSpecHandle& prim) { prim->SetActive(*edits.active); });
  }
  if (edits.kind) set(SdfFieldKeys->Kind, "kind", [&](const SdfPrimSpecHandle& prim) { prim->SetKind(*edits.kind); });
  if (edits.instanceable) {
    set(SdfFieldKeys->Instanceable, "instanceable",
        [&](const SdfPrimSpecHandle& prim) { prim->SetInstanceable(*edits.instanceable); });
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
  VtValue value = zone_.layer.PrimField(path, kApiSchemas);
  if (const SdfTokenListOp* listOp = HeldTokenListOp(value); listOp != nullptr && !apply) {
    if (!listOp->GetAddedItems().empty() || !listOp->GetOrderedItems().empty()) return false;
  }
  // A list op is a value Sdf refuses when the module makes it, as it does a value block (AGENTS.md "Values the module
  // shares with USD"), so the edit is made in place in one usd_ms made: the spec's own, or, unauthored, the schema's
  // empty fallback, recognized by its TfType (list_op_values.h).
  if (HeldTokenListOp(value) == nullptr) value = SdfSchema::GetInstance().GetFallback(kApiSchemas);
  if (HeldTokenListOp(value) == nullptr) {
    TF_CODING_ERROR("apiSchemas has no token list op to edit on <%s>", path.GetText());
    return true;
  }
  // As UsdPrim::AddAppliedSchema and RemoveAppliedSchema edit the list op: an explicit one's items, else the prepended
  // items, which an applied item joins at their end unless it's prepended or appended already, and the appended and
  // deleted items, which a removed one leaves and joins. An edit that changes nothing authors and records nothing.
  const auto has = [&](const TfTokenVector& items) {
    return std::find(items.begin(), items.end(), item) != items.end();
  };
  const SdfTokenListOp& before = *HeldTokenListOp(value);
  const bool unchanged = [&] {
    if (before.IsExplicit()) return has(before.GetExplicitItems()) == apply;
    const bool listed = has(before.GetPrependedItems()) || has(before.GetAppendedItems());
    return apply ? listed : !listed && has(before.GetDeletedItems());
  }();
  if (unchanged) return true;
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
  AuthorEdit(ListItemKey(path, kApiSchemas, item.GetString()),
             item.GetString() + " in the apiSchemas of " + path.GetString(),
             [&](const SdfPrimSpecHandle& prim) { prim->SetInfo(kApiSchemas, value); });
  return true;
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
    authored =
        VtValue(SdfAssetPath(zone_.layer.AnchoredAssetPath(authored.UncheckedGet<SdfAssetPath>().GetAssetPath())));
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
  // Its prim's spec owns it: one the layer lacks is made as an over.
  const bool authored = AuthorEdit(
      FieldKey(attributePath, SdfFieldKeys->Default), "the default opinion of " + attributePath.GetString(),
      [&](const SdfPrimSpecHandle& prim) {
        // A new spec takes the fields given, the stage's or a new attribute's.
        SdfAttributeSpecHandle attribute =
            prim->GetLayer()->GetAttributeAtPath(prim->GetPath().AppendProperty(attributePath.GetNameToken()));
        if (!attribute) {
          attribute =
              SdfAttributeSpec::New(prim, attributePath.GetName(), fields.typeName, fields.variability, fields.custom);
          if (!attribute) return;  // its Tf error is the node's
        } else if (attribute->GetTypeName() != fields.typeName) {
          // The layer's spec has the stage's type, as the stage's root layer, except for a schema's attribute, whose
          // type is its schema's whatever a spec authors, such as a Template's float radius on a Sphere. That spec
          // takes the stage's type, so value, of the stage's type, isn't narrowed to the spec's. Its variability stays
          // as authored: USD composes the schema's whatever the spec says, and no value depends on it.
          attribute->SetField(SdfFieldKeys->TypeName, VtValue(fields.typeName.GetAsToken()));
        }
        attribute->SetDefaultValue(value);
        // The spec's own time samples are stronger than its default at every numeric time, so a default under them
        // would have no effect there; clearing them makes value hold at every time, as it does over a weaker layer's
        // samples.
        if (attribute->HasInfo(SdfFieldKeys->TimeSamples)) attribute->ClearInfo(SdfFieldKeys->TimeSamples);
      });
  if (!authored) return;
  // Update what ReadProperty keeps for this path to the attribute just authored, so reading it again returns what the
  // stage would, without a read that closes the change block.
  PropertyFacts& kept = properties_[attributePath];
  kept = fields;
  kept.exists = kept.isAttribute = true;
}

std::optional<EditAuthor> AuthoringContext::AppendSublayer(const SdfLayerHandle& sublayer) {
  const std::string& identifier = sublayer->GetIdentifier();
  const EditKey key = ListItemKey(SdfPath::AbsoluteRootPath(), SdfFieldKeys->SubLayers, identifier);
  // Every item the layer lists has its entry, from the begin's copy of the Template or the node that appended it.
  if (zone_.layer.HasSublayer(identifier)) {
    const EditAuthor* author = zone_.layer.AuthorOf(key);
    return author != nullptr ? *author : EditAuthor{};
  }
  // Sdf's own edit, which keeps subLayerOffsets in step. A layer Sdf refuses posts a Tf error, the node's own.
  const bool appended = AuthorEdit(key, "the sublayer @" + identifier + "@", [&](const SdfPrimSpecHandle& root) {
    root->GetLayer()->InsertSubLayerPath(identifier);
  });
  if (!appended) return std::nullopt;
  // A zone's layer is anonymous, so Write saves its file in its place. An anonymous layer no zone holds has no file.
  const std::optional<ZoneLayer> zone = zone_.layers.Find(sublayer);
  if (zone && zone->kind == ZoneLayerKind::kZoneLayer) {
    zone_.layer.RecordWrittenPath(identifier, {PathOrigin::kZone, zone->zone.beginId});
  } else if (!sublayer->IsAnonymous()) {
    zone_.layer.RecordWrittenPath(identifier, {PathOrigin::kFile, {}});
  }
  return std::nullopt;
}

void AuthoringContext::SetLayerMetadata(const TfToken& field, const VtValue& value) {
  // A field Sdf refuses posts a Tf error, which stays posted as the node's own, and isn't recorded.
  AuthorEdit(FieldKey(SdfPath::AbsoluteRootPath(), field), "the layer's " + field.GetString(),
             [&](const SdfPrimSpecHandle& layer) { layer->SetField(field, value); });
}

}  // namespace proscenium
