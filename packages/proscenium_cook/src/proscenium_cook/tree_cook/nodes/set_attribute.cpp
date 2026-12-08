// Set Attribute sets or blocks one attribute's default opinion on each matched prim (docs/phase3/node-tree.md "Set
// Attribute"). The shared checks have held Mode and Type to their menus and Value to Type's stored type, and the
// context converts Value to the attribute's type, anchors an asset's path, and records each opinion.
#include <pxr/base/tf/token.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/sdf/schema.h>
#include <pxr/usd/sdf/valueTypeName.h>

#include <string>

#include "node_contexts.h"
#include "nodes/set_attribute_attributes.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// Whether the attribute at path, as the zone's stage has it, can take the node's edit, reporting why not. A
// relationship can't, nor an attribute of a type USD doesn't know. In Block mode any other can, since a block keeps
// the attribute's own type, and Type goes unused. In Value mode, an attribute the stage has, authored or a schema's
// built-in one, keeps its own type, so only one of Type's stored type can be set, and a role mismatch only warns; a
// new one is created with Type.
bool CanEdit(const AuthoringContext& context, const SdfPath& path, const SdfValueTypeName& type, bool block) {
  const PropertyFacts facts = context.ReadProperty(path);
  if (!facts.exists) return true;
  const SdfPath name = context.AttributePath(TfToken(SetAttributeInputs::kName));
  if (!facts.isAttribute) {
    context.ReportError(SetAttributeDiagnostics::kNotAnAttribute,
                        path.GetString() + " is a relationship, not an attribute", name);
    return false;
  }
  if (!facts.typeName) {
    context.ReportError(SetAttributeDiagnostics::kAttributeTypeMismatch,
                        path.GetString() + "'s type isn't one USD knows", name);
    return false;
  }
  if (block) return true;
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
  const bool block = inputs.mode == "block";
  // Two passes, so the node's edits are one change, which the stage composes once rather than once per prim. The first
  // reads and checks each matched prim's attribute, in CanEdit, and only reads. The second authors those that passed;
  // its own reads, in SetDefaultOpinion and BlockDefaultOpinion, get what the context kept from the first, without a
  // read of the stage, which would close the zone's change block (node_contexts.h ReadProperty).
  SdfPathVector editable;
  for (const SdfPath& prim : context.MatchPrims(inputs.prims)) {
    const SdfPath path = prim.AppendProperty(TfToken(inputs.name));
    if (CanEdit(context, path, type, block)) editable.push_back(path);
  }
  for (const SdfPath& path : editable) {
    if (block) {
      // CanEdit has refused what can't be blocked, so only a missing attribute isn't: a block would only make one.
      if (!context.BlockDefaultOpinion(path)) {
        context.ReportWarning(SetAttributeDiagnostics::kNothingToBlock, path.GetString() + " has no attribute to block",
                              name);
      }
    } else if (!context.SetDefaultOpinion(path, type, inputs.value)) {
      // CanEdit has refused what can't be set, and the shared checks and link checks hold Value to Type's stored type
      // or one that widens to it, so this is a value that doesn't convert all the same.
      context.ReportError(SetAttributeDiagnostics::kAttributeTypeMismatch,
                          "Value doesn't convert to " + path.GetString() + "'s type", name);
    }
  }
}

}  // namespace proscenium
