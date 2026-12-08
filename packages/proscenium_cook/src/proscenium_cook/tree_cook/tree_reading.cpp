#include "tree_reading.h"

#include <pxr/base/tf/errorMark.h>
#include <pxr/base/tf/stringUtils.h>
#include <pxr/base/vt/value.h>
#include <pxr/usd/sdf/attributeSpec.h>
#include <pxr/usd/sdf/pathExpression.h>
#include <pxr/usd/sdf/pathExpressionEval.h>
#include <pxr/usd/sdf/relationshipSpec.h>
#include <pxr/usd/sdf/schema.h>
#include <pxr/usd/sdf/types.h>
#include <pxr/usd/usd/collectionPredicateLibrary.h>
#include <pxr/usd/usd/object.h>

#include <algorithm>
#include <string_view>
#include <unordered_map>
#include <utility>

#include "node_ids.h"
#include "value_types.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

const SdfPath& TreePath() {
  static const SdfPath path("/Tree");
  return path;
}

// The attributes every node may author beside its definition's: its version and mute flag. The ui: namespace, node
// positions in test files, is ignored.
bool IsNodeOwnAttribute(const std::string& name) {
  return name == "node:version" || name == "node:mute" || TfStringStartsWith(name, "ui:");
}

// A sublayer or composition arc anywhere in the tree's layer: the tree has none, so each is the tree's error.
void CheckNoComposition(const SdfLayerHandle& layer, CookDiagnostics& diagnostics) {
  if (!layer->GetSubLayerPaths().empty()) {
    diagnostics.AddTree(Severity::kError, DiagnosticCode::kCompositionInTree,
                        "The tree's layer has sublayers; a tree composes nothing", SdfPath::AbsoluteRootPath());
  }
  layer->Traverse(SdfPath::AbsoluteRootPath(), [&](const SdfPath& path) {
    if (!path.IsPrimPath()) return;
    const SdfPrimSpecHandle prim = layer->GetPrimAtPath(path);
    if (prim && (prim->HasReferences() || prim->HasPayloads() || prim->HasInheritPaths() || prim->HasSpecializes() ||
                 !prim->GetVariantSetNameList().GetAppliedItems().empty())) {
      diagnostics.AddTree(Severity::kError, DiagnosticCode::kCompositionInTree,
                          "The tree's layer has a composition arc at " + path.GetString() + "; a tree composes nothing",
                          path);
    }
  });
}

// The /Tree prim, when it's a tree this cook reads; otherwise null, with the tree's error added.
SdfPrimSpecHandle FindTree(const SdfLayerHandle& layer, CookDiagnostics& diagnostics) {
  const SdfPrimSpecHandle tree = layer->GetPrimAtPath(TreePath());
  if (!tree) {
    diagnostics.AddTree(Severity::kError, DiagnosticCode::kMissingTree, "The tree's layer has no /Tree prim");
    return {};
  }
  if (tree->GetTypeName() != TfToken("NodeTree")) {
    diagnostics.AddTree(Severity::kError, DiagnosticCode::kNotANodeTree,
                        "/Tree is a " + tree->GetTypeName().GetString() + ", not a NodeTree", TreePath());
    return {};
  }
  const SdfAttributeSpecHandle format = layer->GetAttributeAtPath(TreePath().AppendProperty(TfToken("tree:format")));
  const VtValue value = format ? format->GetDefaultValue() : VtValue();
  if (!value.IsHolding<int>() || value.UncheckedGet<int>() != kTreeFormat) {
    const std::string found =
        value.IsHolding<int>() ? "format " + TfStringify(value.UncheckedGet<int>()) : "no int tree:format";
    diagnostics.AddTree(Severity::kError, DiagnosticCode::kUnknownTreeFormat,
                        "The tree has " + found + "; this cook reads format " + TfStringify(kTreeFormat), TreePath());
    return {};
  }
  return tree;
}

// The tree's nodes, each with its ID, type, definition, and mute flag, in node-ID order.
std::vector<TreeNode> ReadNodes(const SdfPrimSpecHandle& tree, const NodeDefinitions& definitions,
                                CookDiagnostics& diagnostics) {
  std::vector<TreeNode> nodes;
  for (const SdfPrimSpecHandle& prim : tree->GetNameChildren()) {
    const auto id = NodeIdFromPrimName(prim->GetName());
    if (!id) {
      diagnostics.AddTree(Severity::kError, DiagnosticCode::kInvalidNodeName,
                          "The prim name " + prim->GetName() + " doesn't decode to a node ID", prim->GetPath());
      continue;
    }
    TreeNode node;
    node.id = *id;
    node.spec = prim;
    node.typeName = prim->GetTypeName();
    node.definition = definitions.Find(node.typeName);
    node.registration = node.definition ? FindNodeRegistration(node.typeName.GetText()) : nullptr;
    const SdfAttributeSpecHandle mute = prim->GetAttributes().get(TfToken("node:mute"));
    node.muted = mute && mute->GetDefaultValue().IsHolding<bool>() && mute->GetDefaultValue().UncheckedGet<bool>();
    if (!node.definition) {
      diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kUnknownNodeType,
                          "No node type is named " + (node.typeName.IsEmpty() ? "\"\"" : node.typeName.GetString()),
                          prim->GetPath());
    }
    nodes.push_back(std::move(node));
  }
  std::sort(nodes.begin(), nodes.end(), [](const TreeNode& a, const TreeNode& b) { return a.id < b.id; });
  return nodes;
}

// node:mute, read for every node, must be a bool; another type reads as unmuted.
void CheckMute(const TreeNode& node, CookDiagnostics& diagnostics) {
  const SdfAttributeSpecHandle mute = node.spec->GetAttributes().get(TfToken("node:mute"));
  if (mute && mute->GetTypeName() != SdfValueTypeNames->Bool) {
    diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kWrongAttributeType,
                        "node:mute is a " + mute->GetTypeName().GetAsToken().GetString() + ", not a bool",
                        mute->GetPath());
  }
}

void CheckVersion(const TreeNode& node, CookDiagnostics& diagnostics) {
  const SdfAttributeSpecHandle version = node.spec->GetAttributes().get(TfToken("node:version"));
  const VtValue value = version ? version->GetDefaultValue() : VtValue();
  if (!version || value.IsEmpty()) {
    diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kMissingNodeVersion,
                        "The node authors no node:version", node.spec->GetPath());
  } else if (!value.IsHolding<int>()) {
    diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kWrongAttributeType,
                        "node:version is a " + version->GetTypeName().GetAsToken().GetString() + ", not an int",
                        version->GetPath());
  } else if (value.UncheckedGet<int>() > node.definition->version) {
    diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kNewerNodeVersion,
                        node.typeName.GetString() + " version " + TfStringify(value.UncheckedGet<int>()) +
                            " is newer than this cook's, " + TfStringify(node.definition->version),
                        version->GetPath());
  }
}

// Why text isn't a Prim's path: not absolute, or naming a property or a variant; empty when it's an absolute prim path,
// or the absolute root, which a Create Prim's Parent names for a root prim (docs/phase3/node-tree.md "Prim").
std::string_view PrimPathProblem(const std::string& text) {
  if (!SdfPath::IsValidPathString(text)) return "which isn't a path";
  const SdfPath path(text);
  if (!path.IsAbsolutePath()) return "which isn't absolute";
  if (path.ContainsPrimVariantSelection()) return "which names a variant";
  if (!path.IsAbsoluteRootOrPrimPath()) return "which isn't a prim's path";
  return {};
}

// The shared checks on an authored value, against its attribute's definition.
void CheckValue(const TreeNode& node, const SdfAttributeSpecHandle& attribute,
                const AttributeDefinition& attributeDefinition, CookDiagnostics& diagnostics) {
  const VtValue value = attribute->GetDefaultValue();
  if (!attributeDefinition.allowedTokens.empty() && value.IsHolding<TfToken>()) {
    const auto& token = value.UncheckedGet<TfToken>();
    // A menu is a suggestion where USD takes other values, and a closed menu, such as a specifier, the only values.
    if (std::find(attributeDefinition.allowedTokens.begin(), attributeDefinition.allowedTokens.end(), token) ==
        attributeDefinition.allowedTokens.end()) {
      diagnostics.AddNode(
          node.id, attributeDefinition.closedMenu ? Severity::kError : Severity::kWarning,
          DiagnosticCode::kInvalidToken,
          attribute->GetName() + " is \"" + token.GetString() + "\", which isn't one of its menu's items",
          attribute->GetPath());
    }
  }
  if (attributeDefinition.kind == SocketKind::kPrims && value.IsHolding<std::string>()) {
    const TfErrorMark mark;
    const auto& text = value.UncheckedGet<std::string>();
    const SdfPathExpression expression(text);
    std::string problem;
    if (!mark.IsClean()) {
      problem = "doesn't parse as a path expression: " + mark.begin()->GetCommentary();
      mark.Clear();
    } else if (expression.ContainsExpressionReferences()) {
      // A reference names another expression, such as a collection's (%/World:lights) or the weaker one (%_), and a
      // zone has none to resolve it against.
      problem = "is \"" + text + "\", which refers to another expression; a Prims holds only path patterns";
    } else if (!expression.IsAbsolute()) {
      // A zone has no prim to anchor a relative pattern at.
      problem = "is \"" + text + "\", which isn't absolute: each of its patterns starts with / or //";
    } else {
      // Its predicates link to the functions a stage matches them with, as UsdObjectCollectionExpressionEvaluator
      // links them; one USD doesn't know, such as {bogus}, fails only there.
      (void)SdfMakePathExpressionEval(expression, UsdGetCollectionPredicateLibrary());
      if (!mark.IsClean()) {
        problem = "is \"" + text + "\", whose predicates don't link: " + mark.begin()->GetCommentary();
        mark.Clear();
      }
    }
    if (!problem.empty()) {
      diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kInvalidPrimsExpression,
                          attribute->GetName() + " " + problem, attribute->GetPath());
    }
  }
  if (attributeDefinition.kind == SocketKind::kPrim && value.IsHolding<std::string>() &&
      !value.UncheckedGet<std::string>().empty()) {
    const auto& text = value.UncheckedGet<std::string>();
    if (const std::string_view problem = PrimPathProblem(text); !problem.empty()) {
      diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kInvalidPrimPath,
                          attribute->GetName() + " is \"" + text + "\", " + std::string(problem), attribute->GetPath());
    }
  }
}

// The type the node authors an attribute as: its definition's, or for a dynamic type, the tree's type for the socket
// type its type property names; empty for one that names none, which has its own error.
SdfValueTypeName AuthoredType(const TreeNode& node, const AttributeDefinition& attributeDefinition) {
  if (attributeDefinition.typeProperty.IsEmpty()) return attributeDefinition.valueType;
  const SdfValueTypeName socketType = node.SocketType(attributeDefinition);
  return socketType ? TreeValueType(socketType) : SdfValueTypeName();
}

// The shared checks on a node of a known type: its version, and each property against its definition.
void CheckAgainstDefinition(const TreeNode& node, CookDiagnostics& diagnostics) {
  CheckVersion(node, diagnostics);
  CheckMute(node, diagnostics);
  for (const SdfPropertySpecHandle& property : node.spec->GetProperties()) {
    const std::string& name = property->GetName();
    if (IsNodeOwnAttribute(name)) continue;
    const SdfAttributeSpecHandle attribute = TfDynamic_cast<SdfAttributeSpecHandle>(property);
    if (!attribute) {
      // A zone's begin names its end; FindZones checks the pairs.
      if (name != "zone:end" || node.definition->zone != ZoneEdge::kBegin) {
        diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kUnknownAttribute,
                            node.typeName.GetString() + " has no relationship " + name, property->GetPath());
      }
      continue;
    }
    const AttributeDefinition* attributeDefinition = node.definition->FindAttribute(attribute->GetNameToken());
    if (attributeDefinition == nullptr) {
      diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kUnknownAttribute,
                          node.typeName.GetString() + " has no attribute " + name, attribute->GetPath());
    } else if (const SdfValueTypeName expected = AuthoredType(node, *attributeDefinition);
               expected && attribute->GetTypeName() != expected) {
      diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kWrongAttributeType,
                          name + " is a " + attribute->GetTypeName().GetAsToken().GetString() + ", not a " +
                              expected.GetAsToken().GetString(),
                          attribute->GetPath());
    } else {
      CheckValue(node, attribute, *attributeDefinition, diagnostics);
    }
  }
}

// When an input is used, as its usedWhen says: each menu property and its tokens, such as "props:mode is value", or
// "props:mode is value or paint, and props:space is local".
std::string UsedWhenText(const AttributeDefinition& input) {
  std::vector<std::string> conditions;
  for (const auto& [name, tokens] : input.usedWhen) {
    const std::vector<std::string> spelled(tokens.begin(), tokens.end());
    conditions.push_back(name.GetString() + " is " + TfStringJoin(spelled, " or "));
  }
  return TfStringJoin(conditions, ", and ");
}

// Each node's links, from its inputs' connections, and the problems with them.
void ReadLinks(std::vector<TreeNode>& nodes, CookDiagnostics& diagnostics) {
  std::unordered_map<SdfPath, std::size_t, SdfPath::Hash> indexByPrim;
  for (std::size_t i = 0; i < nodes.size(); ++i) indexByPrim.emplace(nodes[i].spec->GetPath(), i);
  for (TreeNode& node : nodes) {
    for (const SdfAttributeSpecHandle& attribute : node.spec->GetAttributes()) {
      SdfPathVector targets;
      attribute->GetConnectionPathList().ApplyEditsToList(&targets);
      if (targets.empty()) continue;
      const SdfPath& inputPath = attribute->GetPath();
      if (!TfStringStartsWith(attribute->GetName(), "inputs:")) {
        diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kUnresolvedConnection,
                            attribute->GetName() + " has a connection; only an input takes links", inputPath);
        continue;
      }
      const AttributeDefinition* input =
          node.definition ? node.definition->FindAttribute(attribute->GetNameToken()) : nullptr;
      // A link into an input the node doesn't use does nothing, so it's left out, as Blender takes a link into an
      // unavailable socket as invalid: nothing it brings, or fails to bring, reaches the node.
      if (input != nullptr && !node.Uses(*input)) {
        diagnostics.AddNode(
            node.id, Severity::kWarning, DiagnosticCode::kUnusedInput,
            attribute->GetName() + " is used only when " + UsedWhenText(*input) + ", so its link does nothing",
            inputPath);
        continue;
      }
      std::vector<NodeLink> links;
      for (const SdfPath& target : targets) {
        const auto found = target.IsPropertyPath() ? indexByPrim.find(target.GetPrimPath()) : indexByPrim.end();
        const TreeNode* source = found == indexByPrim.end() ? nullptr : &nodes[found->second];
        const TfToken outputName = target.GetNameToken();
        const bool isOutput = TfStringStartsWith(outputName.GetString(), "outputs:");
        const AttributeDefinition* output =
            source && source->definition ? source->definition->FindAttribute(outputName) : nullptr;
        const bool exists = source && isOutput &&
                            (source->definition ? output != nullptr && output->role == AttributeRole::kOutput
                                                : static_cast<bool>(source->spec->GetAttributes().get(outputName)));
        if (!exists) {
          diagnostics.AddNode(
              node.id, Severity::kError, DiagnosticCode::kUnresolvedConnection,
              attribute->GetName() + " connects to " + target.GetString() + ", which is no node's output", inputPath);
          continue;
        }
        if (input != nullptr && output != nullptr) {
          const std::string problem =
              LinkProblem(*output, source->SocketType(*output), *input, node.SocketType(*input));
          if (!problem.empty()) {
            diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kIncompatibleLink,
                                attribute->GetName() + ": " + problem, inputPath);
            continue;
          }
        }
        links.push_back({found->second, outputName});
      }
      if (input != nullptr && !input->multiInput && links.size() > 1) {
        diagnostics.AddNode(node.id, Severity::kError, DiagnosticCode::kTooManyLinks,
                            attribute->GetName() + " takes one link, and has " + TfStringify(links.size()), inputPath);
        links.resize(1);
      }
      if (!links.empty()) node.links.emplace(attribute->GetNameToken(), std::move(links));
    }
  }
}

}  // namespace

SdfValueTypeName TreeNode::SocketType(const AttributeDefinition& attribute) const {
  TfToken typeToken;
  if (!attribute.typeProperty.IsEmpty()) {
    // An authored token; another type has its own error, so it names no socket type.
    const SdfAttributeSpecHandle authored = spec->GetAttributes().get(attribute.typeProperty);
    if (authored && authored->HasDefaultValue()) {
      const VtValue token = authored->GetDefaultValue();
      if (!token.IsHolding<TfToken>()) return {};
      typeToken = token.UncheckedGet<TfToken>();
    }
  }
  return definition->SocketType(attribute, typeToken);
}

bool TreeNode::Uses(const AttributeDefinition& input) const {
  for (const auto& [name, tokens] : input.usedWhen) {
    const AttributeDefinition* menu = definition->FindAttribute(name);
    if (menu == nullptr) continue;  // the loader refuses it
    VtValue held = menu->defaultValue;
    if (const SdfAttributeSpecHandle authored = spec->GetAttributes().get(name);
        authored && authored->HasDefaultValue()) {
      held = authored->GetDefaultValue();
    }
    if (!held.IsHolding<TfToken>()) continue;  // another type has its own error
    const auto& token = held.UncheckedGet<TfToken>();
    const auto inMenu = [&](const VtTokenArray& list) {
      return std::find(list.begin(), list.end(), token) != list.end();
    };
    if (inMenu(menu->allowedTokens) && !inMenu(tokens)) return false;
  }
  return true;
}

TreeNodes ReadTree(const SdfLayerHandle& layer, const NodeDefinitions& definitions, CookDiagnostics& diagnostics) {
  TreeNodes tree;
  const SdfPrimSpecHandle treePrim = FindTree(layer, diagnostics);
  if (!treePrim) return tree;
  CheckNoComposition(layer, diagnostics);
  tree.readable = true;
  tree.nodes = ReadNodes(treePrim, definitions, diagnostics);
  for (const TreeNode& node : tree.nodes) {
    if (node.definition) CheckAgainstDefinition(node, diagnostics);
  }
  ReadLinks(tree.nodes, diagnostics);
  return tree;
}

}  // namespace proscenium
