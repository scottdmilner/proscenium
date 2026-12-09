// Edit Prim edits prim-level fields on each matched prim, each unauthored unless set (docs/phase3/node-tree.md "Edit
// Prim"): an API schema applied or removed, active, kind, instanceable, type name, and specifier. Its check hook checks
// its properties against USD's registries before any task runs, since its author function runs inside its zone's
// SdfChangeBlock, and the context authors each field, recording it.
#include <pxr/base/tf/token.h>
#include <pxr/base/tf/type.h>
#include <pxr/usd/kind/registry.h>
#include <pxr/usd/sdf/path.h>
#include <pxr/usd/usd/schemaRegistry.h>

#include <string>

#include "authoring_context.h"
#include "nodes/edit_prim_attributes.h"
#include "nodes/prim_metadata.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// The item API Schema puts in a prim's apiSchemas: its name, with Instance Name after a colon when there is one, such
// as CollectionAPI:lights.
TfToken ApiSchemaItem(const EditPrimInputs& inputs) {
  const TfToken schema = inputs.apiSchema.Get();
  return inputs.instanceName.empty() ? schema : TfToken(schema.GetString() + ":" + inputs.instanceName);
}

// Reports what's wrong with API Schema and Instance Name. A schema the process hasn't registered, or one that isn't an
// applied API schema, warns and is still authored, as USD allows, since a pipeline can register its own; an instance
// name that doesn't fit a registered schema is an error, since no item USD reads could be authored.
// Reports what's wrong with API Schema and Instance Name. A name that isn't an identifier, such as one with the
// instance name after a colon, is an error, as is an empty one. A schema the process hasn't registered, or one that
// isn't an applied API schema, warns and is still authored, as USD allows, since a pipeline can register its own. An
// instance name that doesn't fit a registered schema is an error for an apply, since USD would read no schema from the
// item; for a remove it warns, and the item is removed as given, since a weaker layer may have applied it.
void CheckApiSchema(const ValueContext& context, const EditPrimInputs& inputs) {
  const TfToken schema = inputs.apiSchema.Get();
  const SdfPath schemaPath = context.AttributePath(TfToken(EditPrimInputs::kApiSchema));
  const SdfPath instancePath = context.AttributePath(TfToken(EditPrimInputs::kInstanceName));
  if (schema.IsEmpty()) {
    context.ReportError(EditPrimDiagnostics::kMissingApiSchema, "API Schema is set, but empty", schemaPath);
    return;
  }
  const std::string quoted = "API Schema \"" + schema.GetString() + "\"";
  if (!SdfPath::IsValidIdentifier(schema)) {
    context.ReportError(
        EditPrimDiagnostics::kInvalidApiSchema,
        quoted + " isn't a schema's name; a multiple-apply schema's instance name goes in Instance Name", schemaPath);
    return;
  }
  const TfType type = UsdSchemaRegistry::GetTypeFromSchemaTypeName(schema);
  if (type.IsUnknown()) {
    context.ReportWarning(EditPrimDiagnostics::kUnknownApiSchema, quoted + " names no registered schema", schemaPath);
    return;
  }
  const bool isRemove = inputs.apiSchemaEdit == "remove";
  const auto reportInstance = [&](DiagnosticCode code, const std::string& message) {
    if (isRemove) {
      context.ReportWarning(code, message + "; it's removed as given", instancePath);
    } else {
      context.ReportError(code, message, instancePath);
    }
  };
  switch (UsdSchemaRegistry::GetSchemaKind(type)) {
    case UsdSchemaKind::SingleApplyAPI:
      if (!inputs.instanceName.empty()) {
        reportInstance(EditPrimDiagnostics::kUnexpectedInstanceName,
                       quoted + " is a single-apply schema, which takes no instance name");
      }
      return;
    case UsdSchemaKind::MultipleApplyAPI:
      if (inputs.instanceName.empty()) {
        reportInstance(EditPrimDiagnostics::kMissingInstanceName,
                       quoted + " is a multiple-apply schema, which takes an instance name");
      } else if (!UsdSchemaRegistry::IsAllowedAPISchemaInstanceName(schema, TfToken(inputs.instanceName))) {
        reportInstance(EditPrimDiagnostics::kInvalidInstanceName,
                       "Instance Name \"" + inputs.instanceName + "\" isn't one USD allows for " + schema.GetString() +
                           ", such as a name its properties use");
      }
      return;
    default:
      context.ReportWarning(EditPrimDiagnostics::kNotAnAppliedSchema,
                            quoted + " isn't an applied API schema, which is all a prim's apiSchemas lists",
                            schemaPath);
      return;
  }
}

// The fields the node sets, as the context authors them; nothing for a field left unauthored.
PrimMetadataEdits MetadataEdits(const EditPrimInputs& inputs) {
  PrimMetadataEdits edits;
  if (inputs.specifier.IsAuthored()) edits.specifier = SpecifierOf(inputs.specifier.Get());
  if (inputs.typeName.IsAuthored()) edits.typeName = inputs.typeName.Get();
  if (inputs.active.IsAuthored()) edits.active = inputs.active.Get();
  if (inputs.kind.IsAuthored()) edits.kind = inputs.kind.Get();
  if (inputs.instanceable.IsAuthored()) edits.instanceable = inputs.instanceable.Get();
  return edits;
}

bool SetsMetadata(const PrimMetadataEdits& edits) {
  return edits.specifier || edits.typeName || edits.active || edits.kind || edits.instanceable;
}

}  // namespace

void CheckEditPrim(const ValueContext& context) {
  const EditPrimInputs inputs = ReadEditPrimInputs(context.Inputs());
  if (inputs.apiSchema.IsAuthored()) {
    CheckApiSchema(context, inputs);
  } else if (!inputs.instanceName.empty()) {
    // An Instance Name goes with API Schema, so without one it does nothing.
    context.ReportWarning(EditPrimDiagnostics::kUnusedInstanceName,
                          "Instance Name \"" + inputs.instanceName + "\" does nothing without an API Schema",
                          context.AttributePath(TfToken(EditPrimInputs::kInstanceName)));
  }
  // An empty type name is no opinion to USD, which composes a weaker layer's type through it, so it can't make a prim
  // typeless. Another one is a suggestion from the registered concrete types, which warns and is still authored.
  if (inputs.typeName.IsAuthored()) {
    const SdfPath typePath = context.AttributePath(TfToken(EditPrimInputs::kTypeName));
    if (inputs.typeName.Get().IsEmpty()) {
      context.ReportError(EditPrimDiagnostics::kMissingTypeName,
                          "Type Name is set, but empty, which USD reads as no opinion, so it changes no prim's type",
                          typePath);
    } else if (const auto problem = FindPrimTypeProblem(inputs.typeName.Get(), "Type Name")) {
      context.ReportWarning(
          problem->unknown ? EditPrimDiagnostics::kUnknownPrimType : EditPrimDiagnostics::kNonConcretePrimType,
          problem->message, typePath);
    }
  }
  // An empty kind clears a weaker layer's; another one outside the registered kinds warns, since a pipeline can
  // register its own.
  if (inputs.kind.IsAuthored() && !inputs.kind.Get().IsEmpty() && !KindRegistry::HasKind(inputs.kind.Get())) {
    context.ReportWarning(EditPrimDiagnostics::kUnknownKind,
                          "Kind \"" + inputs.kind.Get().GetString() + "\" isn't a registered kind",
                          context.AttributePath(TfToken(EditPrimInputs::kKind)));
  }
}

void AuthorEditPrim(AuthoringContext& context) {
  const EditPrimInputs inputs = ReadEditPrimInputs(context.Inputs());
  const PrimMetadataEdits edits = MetadataEdits(inputs);
  const bool setsMetadata = SetsMetadata(edits);
  // A node that sets nothing authors nothing, and reads nothing, so no edit to the stage recooks its zone for it.
  if (!setsMetadata && !inputs.apiSchema.IsAuthored()) return;
  // Every match is read before any prim is edited, so the node's edits are one change, which the stage composes once.
  const SdfPathVector prims = context.MatchPrims(inputs.prims, TfToken(EditPrimInputs::kPrims));
  const TfToken item = inputs.apiSchema.IsAuthored() ? ApiSchemaItem(inputs) : TfToken();
  const bool apply = inputs.apiSchemaEdit == "apply";
  for (const SdfPath& prim : prims) {
    if (setsMetadata) context.SetPrimMetadata(prim, edits);
    if (item.IsEmpty()) continue;
    if (apply) {
      context.ApplyApiSchema(prim, item);
    } else if (!context.RemoveApiSchema(prim, item)) {
      context.ReportError(EditPrimDiagnostics::kLegacyApiSchemas,
                          "the zone's layer lists " + prim.GetString() +
                              "'s apiSchemas with add or reorder, USD's older forms, which would still apply " +
                              item.GetString() + ", so it isn't removed; rewrite them as prepend or append",
                          context.AttributePath(TfToken(EditPrimInputs::kApiSchema)));
    }
  }
}

}  // namespace proscenium
