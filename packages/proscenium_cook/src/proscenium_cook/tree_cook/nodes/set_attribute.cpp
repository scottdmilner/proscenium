// Set Attribute sets or blocks one attribute's default opinion on each matched prim (docs/phase3/node-tree.md "Set
// Attribute"). The shared checks have held Mode and Type to their menus and Value to Type's stored type, and the
// context converts Value to the attribute's type, anchors an asset's path, and records each opinion.
#include <pxr/base/tf/token.h>
#include <pxr/base/vt/dictionary.h>
#include <pxr/base/vt/value.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/schema.h>
#include <pxr/usd/sdf/valueTypeName.h>

#include <string>

#include "authoring_context.h"
#include "nodes/set_attribute_attributes.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// Whether the attribute at path, as the zone's stage has it, takes a value of Type, reporting why not. In Value mode,
// an attribute the stage has, authored or a schema's built-in one, keeps its own type, so only one of Type's stored
// type can be set, and not an array, which no value socket carries; a role mismatch only warns. In Block mode any
// type does, since a block keeps the attribute's own, and Type goes unused. What has no type to check, a new
// attribute, a relationship, or a type USD doesn't know, is left to the context, which refuses what it can't author.
bool TypeFits(const AuthoringContext& context, const SdfPath& path, const SdfValueTypeName& type, bool isBlock) {
  // Read in either mode, so the node's reads all come before its writes.
  const PropertyFacts facts = context.ReadProperty(path);
  if (isBlock || !facts.isAttribute || !facts.typeName) return true;
  const SdfPath name = context.AttributePath(TfToken(SetAttributeInputs::kName));
  if (facts.typeName.IsArray()) {
    context.ReportError(SetAttributeDiagnostics::kArrayAttribute,
                        path.GetString() + " holds an array, " + facts.typeName.GetAsToken().GetString() +
                            ", which no value socket carries",
                        name);
    return false;
  }
  const SdfPath typePath = context.AttributePath(TfToken(SetAttributeInputs::kType));
  const std::string typeIs = "Type is " + type.GetAsToken().GetString() + ", but " + path.GetString() + "'s type is " +
                             facts.typeName.GetAsToken().GetString();
  if (facts.typeName.GetType() != type.GetType()) {
    context.ReportError(SetAttributeDiagnostics::kAttributeTypeMismatch, typeIs, typePath);
    return false;
  }
  if (facts.typeName != type) {
    context.ReportWarning(SetAttributeDiagnostics::kAttributeRoleMismatch, typeIs + ", which keeps its role", typePath);
  }
  return true;
}

// Reports why the context authored nothing at path, on Name.
void ReportRefusal(const AuthoringContext& context, OpinionResult result, const SdfPath& path) {
  const SdfPath name = context.AttributePath(TfToken(SetAttributeInputs::kName));
  switch (result) {
    case OpinionResult::kAuthored:
      return;
    case OpinionResult::kNotAnAttribute:
      context.ReportError(SetAttributeDiagnostics::kNotAnAttribute,
                          path.GetString() + " is a relationship, not an attribute", name);
      return;
    case OpinionResult::kUnknownType:
      context.ReportError(SetAttributeDiagnostics::kAttributeTypeMismatch,
                          path.GetString() + "'s type isn't one USD knows", name);
      return;
    case OpinionResult::kNoConversion:
      // TypeFits holds an existing attribute to Type's stored type, and the shared checks and link checks hold Value
      // to it or one that widens to it, so this is a value that doesn't convert all the same.
      context.ReportError(SetAttributeDiagnostics::kAttributeTypeMismatch,
                          "Value doesn't convert to " + path.GetString() + "'s type", name);
      return;
    case OpinionResult::kNothingToBlock:
      context.ReportWarning(SetAttributeDiagnostics::kNothingToBlock, path.GetString() + " has no attribute to block",
                            name);
      return;
  }
}

}  // namespace

void AuthorSetAttribute(AuthoringContext& context) {
  const SetAttributeInputs inputs = ReadSetAttributeInputs(context.Inputs());
  const SdfPath name = context.AttributePath(TfToken(SetAttributeInputs::kName));
  // A namespaced name, such as userProperties:note, is an attribute's; a prim's name or a path isn't.
  if (!SdfPath::IsValidNamespacedIdentifier(inputs.name)) {
    context.ReportError(
        SetAttributeDiagnostics::kInvalidAttributeName,
        inputs.name.empty() ? "Name is empty" : "Name \"" + inputs.name + "\" isn't a valid attribute name", name);
    return;
  }
  const SdfValueTypeName type = SdfSchema::GetInstance().FindType(inputs.type);
  const bool isBlock = inputs.mode == "block";
  // Two passes, so the node's edits are one change, which the stage composes once rather than once per prim. The first
  // reads each matched prim's attribute and checks it against Type, in TypeFits, and only reads. The second authors
  // those that passed; its own reads, in SetDefaultOpinion and BlockDefaultOpinion, get what the context kept from the
  // first, without a read of the stage, which would close the zone's change block (authoring_context.h ReadProperty).
  SdfPathVector editable;
  VtDictionary attributeTypes;
  for (const SdfPath& prim : context.MatchPrims(inputs.prims, TfToken(SetAttributeInputs::kPrims))) {
    const SdfPath path = prim.AppendProperty(TfToken(inputs.name));
    if (TypeFits(context, path, type, isBlock)) editable.push_back(path);
    // Each type the matched prims' attributes have on the zone's stage, from TypeFits's read, with the first attribute
    // in the stage's order that has it, which the front end fills Type in from when there's one, even when it doesn't
    // fit. One entry per type, not per prim, keeps the report small for an expression that matches a whole scene.
    const PropertyFacts facts = context.ReadProperty(path);
    if (facts.isAttribute && facts.typeName) {
      attributeTypes.insert({facts.typeName.GetAsToken().GetString(), VtValue(path.GetString())});  // keeps the first
    }
  }
  if (!attributeTypes.empty()) context.SetReportData("attributeTypes", VtValue(attributeTypes));
  for (const SdfPath& path : editable) {
    const OpinionResult result =
        isBlock ? context.BlockDefaultOpinion(path) : context.SetDefaultOpinion(path, type, inputs.value);
    ReportRefusal(context, result, path);
  }
}

}  // namespace proscenium
