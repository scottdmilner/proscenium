#include "node_definitions.h"

#include <pxr/base/tf/stringUtils.h>
#include <pxr/base/tf/type.h>
#include <pxr/base/vt/dictionary.h>
#include <pxr/usd/sdf/attributeSpec.h>
#include <pxr/usd/sdf/layer.h>
#include <pxr/usd/sdf/primSpec.h>
#include <pxr/usd/sdf/schema.h>
#include <pxr/usd/sdf/types.h>

#include <algorithm>
#include <array>
#include <cstddef>
#include <map>
#include <optional>
#include <set>
#include <stdexcept>
#include <utility>
#include <variant>

#include "nodes/node_registry.h"
#include "value_types.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

const TfToken& NodeVersionName() {
  static const TfToken name("node:version");
  return name;
}

struct SocketKindSpelling {
  SocketKind kind;
  const char* name;
};

constexpr std::array kSocketKindNames{
    SocketKindSpelling{SocketKind::kValue, "Value"},
    SocketKindSpelling{SocketKind::kLayer, "Layer"},
    SocketKindSpelling{SocketKind::kEditableLayer, "EditableLayer"},
    SocketKindSpelling{SocketKind::kFile, "File"},
    SocketKindSpelling{SocketKind::kPrim, "Prim"},
    SocketKindSpelling{SocketKind::kPrims, "Prims"},
};

// The kind a definition's customData names; the value kind is never named, so it isn't found.
std::optional<SocketKind> FindSocketKind(const std::string& name) {
  for (const auto& spelling : kSocketKindNames) {
    if (spelling.kind != SocketKind::kValue && name == spelling.name) return spelling.kind;
  }
  return std::nullopt;
}

std::optional<AttributeRole> FindAttributeRole(const std::string& attributeName) {
  if (TfStringStartsWith(attributeName, "inputs:")) return AttributeRole::kInput;
  if (TfStringStartsWith(attributeName, "outputs:")) return AttributeRole::kOutput;
  if (TfStringStartsWith(attributeName, "props:")) return AttributeRole::kProperty;
  return std::nullopt;
}

// A customData flag, false when unauthored; a value of another type is a problem.
bool ReadFlag(const VtDictionary& customData, const char* key, const std::string& where,
              std::vector<std::string>& problems) {
  const auto found = customData.find(key);
  if (found == customData.end()) return false;
  if (!found->second.IsHolding<bool>()) {
    problems.push_back(where + ": customData " + key + " must be a bool");
    return false;
  }
  return found->second.UncheckedGet<bool>();
}

std::string ReadString(const VtDictionary& customData, const char* key, const std::string& where,
                       std::vector<std::string>& problems) {
  const auto found = customData.find(key);
  if (found == customData.end()) return {};
  if (!found->second.IsHolding<std::string>()) {
    problems.push_back(where + ": customData " + key + " must be a string");
    return {};
  }
  return found->second.UncheckedGet<std::string>();
}

// A customData dictionary of token arrays, such as usedWhen, by key; empty when unauthored. A value of another type is
// a problem.
std::map<TfToken, VtTokenArray> ReadTokenArrays(const VtDictionary& customData, const char* key,
                                                const std::string& where, std::vector<std::string>& problems) {
  std::map<TfToken, VtTokenArray> arrays;
  const auto found = customData.find(key);
  if (found == customData.end()) return arrays;
  const auto refuse = [&] {
    problems.push_back(where + ": customData " + key + " must be a dictionary of token arrays");
    return std::map<TfToken, VtTokenArray>();
  };
  // VtDictionary's type_info here is the module's own, so IsHolding<VtDictionary> is false for Sdf's; its TfType, which
  // usd_ms registers by name, is the same (AGENTS.md "Values the module shares with USD").
  if (found->second.GetType() != TfType::Find<VtDictionary>()) return refuse();
  for (const auto& [name, tokens] : found->second.UncheckedGet<VtDictionary>()) {
    if (!tokens.IsHolding<VtTokenArray>()) return refuse();
    arrays.emplace(TfToken(name), tokens.UncheckedGet<VtTokenArray>());
  }
  return arrays;
}

// The type a socket kind's attribute must have: opaque for a layer, string for a file or a path.
SdfValueTypeName RequiredType(SocketKind kind) {
  switch (kind) {
    case SocketKind::kLayer:
    case SocketKind::kEditableLayer:
      return SdfValueTypeNames->Opaque;
    case SocketKind::kFile:
    case SocketKind::kPrim:
    case SocketKind::kPrims:
      return SdfValueTypeNames->String;
    case SocketKind::kValue:
      break;
  }
  return {};
}

AttributeDefinition ReadAttributeDefinition(const SdfAttributeSpecHandle& attribute, AttributeRole role,
                                            const std::string& where, std::vector<std::string>& problems) {
  AttributeDefinition attributeDefinition;
  attributeDefinition.attributeName = attribute->GetNameToken();
  attributeDefinition.role = role;
  attributeDefinition.valueType = attribute->GetTypeName();
  attributeDefinition.defaultValue = attribute->GetDefaultValue();
  attributeDefinition.allowedTokens = attribute->GetAllowedTokens();
  const VtDictionary customData = attribute->GetCustomData();
  const std::string socket = ReadString(customData, "socket", where, problems);
  if (!socket.empty()) {
    const auto kind = FindSocketKind(socket);
    if (kind) {
      attributeDefinition.kind = *kind;
    } else {
      problems.push_back(where + ": unknown socket kind \"" + socket + "\"");
    }
  }
  if (const SdfValueTypeName required = RequiredType(attributeDefinition.kind);
      required && attributeDefinition.valueType != required) {
    problems.push_back(where + ": a " + SocketKindName(attributeDefinition.kind) + " socket must be " +
                       required.GetAsToken().GetString());
  }
  if (attributeDefinition.kind == SocketKind::kValue && attributeDefinition.valueType == SdfValueTypeNames->Opaque) {
    problems.push_back(where + ": an opaque attribute must name its socket kind");
  }
  attributeDefinition.multiInput = ReadFlag(customData, "multiInput", where, problems);
  attributeDefinition.optional = ReadFlag(customData, "optional", where, problems);
  attributeDefinition.typeProperty = TfToken(ReadString(customData, "dynamicType", where, problems));
  attributeDefinition.mutePassThrough = TfToken(ReadString(customData, "mutePassThrough", where, problems));
  attributeDefinition.takesEditableLayer = ReadFlag(customData, "takesEditableLayer", where, problems);
  attributeDefinition.closedMenu = ReadFlag(customData, "closedMenu", where, problems);
  attributeDefinition.filePath = ReadFlag(customData, "filePath", where, problems);
  attributeDefinition.usedWhen = ReadTokenArrays(customData, "usedWhen", where, problems);
  if (attributeDefinition.multiInput &&
      (role != AttributeRole::kInput || attributeDefinition.kind != SocketKind::kLayer)) {
    problems.push_back(where + ": only a Layer input takes several links");
  }
  if (attributeDefinition.optional && role != AttributeRole::kProperty) {
    problems.push_back(where + ": only a property is optional, since an input's link would set it");
  }
  if (!attributeDefinition.mutePassThrough.IsEmpty() && role != AttributeRole::kOutput) {
    problems.push_back(where + ": only an output passes an input through");
  }
  if (attributeDefinition.takesEditableLayer &&
      (role != AttributeRole::kInput || attributeDefinition.kind != SocketKind::kLayer)) {
    problems.push_back(where + ": only a Layer input also takes an Editable Layer");
  }
  if (attributeDefinition.filePath &&
      (role != AttributeRole::kProperty || attributeDefinition.valueType != SdfValueTypeNames->String)) {
    problems.push_back(where + ": only a string property names a file");
  }
  if (attributeDefinition.closedMenu && attributeDefinition.allowedTokens.empty()) {
    problems.push_back(where + ": only a menu is closed");
  }
  if (!attributeDefinition.typeProperty.IsEmpty() && attributeDefinition.kind != SocketKind::kValue) {
    problems.push_back(where + ": only a value is dynamically typed");
  }
  // An Editable Layer input is its chain's, which every node of the chain takes.
  if (!attributeDefinition.usedWhen.empty() &&
      (role != AttributeRole::kInput || attributeDefinition.kind == SocketKind::kEditableLayer)) {
    problems.push_back(where + ": only an input other than an Editable Layer is used conditionally");
  }
  return attributeDefinition;
}

// Each dynamically typed value's type property is a closed token menu among the definition's properties, each of whose
// tokens names a socket type, and the value is defined with the type the tree authors for its default's
// (value_types.h). Its default, if it has one, is that type's default value, such as 0 for a float. An unauthored value
// then reads as the default value of whichever type Type names, with no case for the definition's type.
void CheckDynamicTypes(const NodeDefinition& definition, std::vector<std::string>& problems) {
  for (const AttributeDefinition& attribute : definition.attributes) {
    if (attribute.typeProperty.IsEmpty() || attribute.kind != SocketKind::kValue) continue;
    const std::string where = definition.typeName.GetString() + "." + attribute.attributeName.GetString();
    const AttributeDefinition* typeProperty = definition.FindAttribute(attribute.typeProperty);
    if (typeProperty == nullptr || typeProperty->role != AttributeRole::kProperty ||
        typeProperty->valueType != SdfValueTypeNames->Token || !typeProperty->closedMenu) {
      problems.push_back(where + ": dynamicType names no closed token menu among its properties, " +
                         attribute.typeProperty.GetString());
      continue;
    }
    for (const TfToken& token : typeProperty->allowedTokens) {
      if (!SocketValueType(token)) {
        problems.push_back(where + ": its type menu's \"" + token.GetString() + "\" names no socket type");
      }
    }
    const SdfValueTypeName socketType = definition.SocketType(attribute);
    if (!socketType || TreeValueType(socketType) != attribute.valueType) {
      problems.push_back(where + ": its type must be the one its type property's default names");
    } else if (!attribute.defaultValue.IsEmpty() && attribute.defaultValue != attribute.valueType.GetDefaultValue()) {
      problems.push_back(where + ": its default must be " + TfStringify(attribute.valueType.GetDefaultValue()) +
                         ", the default value of its type, " + attribute.valueType.GetAsToken().GetString());
    }
  }
}

// Each usedWhen names a token menu among the definition's properties, and only tokens in its menu.
void CheckUsedWhen(const NodeDefinition& definition, std::vector<std::string>& problems) {
  for (const AttributeDefinition& input : definition.attributes) {
    const std::string where = definition.typeName.GetString() + "." + input.attributeName.GetString();
    for (const auto& [name, tokens] : input.usedWhen) {
      const AttributeDefinition* menu = definition.FindAttribute(name);
      if (menu == nullptr || menu->role != AttributeRole::kProperty || menu->valueType != SdfValueTypeNames->Token ||
          menu->allowedTokens.empty()) {
        problems.push_back(where + ": usedWhen names no token menu among its properties, " + name.GetString());
        continue;
      }
      for (const TfToken& token : tokens) {
        if (std::find(menu->allowedTokens.begin(), menu->allowedTokens.end(), token) == menu->allowedTokens.end()) {
          problems.push_back(where + ": usedWhen's \"" + token.GetString() + "\" isn't in " + name.GetString() +
                             "'s menu");
        }
      }
    }
  }
}

// Every mutePassThrough names an input of its output's kind and type.
void CheckPassThroughs(const NodeDefinition& definition, std::vector<std::string>& problems) {
  for (const AttributeDefinition& output : definition.attributes) {
    if (output.mutePassThrough.IsEmpty()) continue;
    const AttributeDefinition* input = definition.FindAttribute(output.mutePassThrough);
    const std::string where = definition.typeName.GetString() + "." + output.attributeName.GetString();
    if (input == nullptr || input->role != AttributeRole::kInput) {
      problems.push_back(where + ": mutePassThrough names no input, " + output.mutePassThrough.GetString());
    } else if (input->kind != output.kind || input->valueType != output.valueType) {
      problems.push_back(where + ": mutePassThrough names an input of another kind or type");
    }
  }
}

// A node has at most one Editable Layer input and one output, so its chain is a single path.
void CheckEditableLayers(const NodeDefinition& definition, std::vector<std::string>& problems) {
  for (const AttributeRole role : {AttributeRole::kInput, AttributeRole::kOutput}) {
    const auto count = std::count_if(definition.attributes.begin(), definition.attributes.end(),
                                     [&](const AttributeDefinition& attribute) {
                                       return attribute.role == role && attribute.kind == SocketKind::kEditableLayer;
                                     });
    if (count > 1) {
      problems.push_back(definition.typeName.GetString() + ": a node has at most one Editable Layer " +
                         (role == AttributeRole::kInput ? "input" : "output"));
    }
  }
}

// The class prim's zone and zonePartner: a zone's begin or end, which names the other end's type.
void ReadZone(const SdfPrimSpecHandle& prim, NodeDefinition& definition, std::vector<std::string>& problems) {
  const VtDictionary customData = prim->GetCustomData();
  const std::string& type = definition.typeName.GetString();
  const std::string zone = ReadString(customData, "zone", type, problems);
  definition.zonePartner = TfToken(ReadString(customData, "zonePartner", type, problems));
  if (zone == "begin") {
    definition.zone = ZoneEdge::kBegin;
  } else if (zone == "end") {
    definition.zone = ZoneEdge::kEnd;
  } else if (!zone.empty()) {
    problems.push_back(type + R"(: customData zone must be "begin" or "end")");
  }
  if (definition.zone != ZoneEdge::kNone && definition.zonePartner.IsEmpty()) {
    problems.push_back(type + ": a zone's begin or end names its zonePartner");
  }
  if (definition.zone == ZoneEdge::kNone && !definition.zonePartner.IsEmpty()) {
    problems.push_back(type + ": only a zone's begin or end has a zonePartner");
  }
}

// Each zone node's partner is the other end of its zone, and names it back.
void CheckZonePartners(const std::unordered_map<TfToken, NodeDefinition, TfToken::HashFunctor>& definitions,
                       std::vector<std::string>& problems) {
  for (const auto& [typeName, definition] : definitions) {
    if (definition.zone == ZoneEdge::kNone || definition.zonePartner.IsEmpty()) continue;
    const auto partner = definitions.find(definition.zonePartner);
    const std::string where = typeName.GetString() + ": zonePartner " + definition.zonePartner.GetString();
    if (partner == definitions.end()) {
      problems.push_back(where + " names no definition");
    } else if (partner->second.zone == ZoneEdge::kNone || partner->second.zone == definition.zone ||
               partner->second.zonePartner != typeName) {
      problems.push_back(where + " must be the zone's other end, naming this type as its partner");
    }
  }
}

// The class prim's role (node_roles.h), which its shape must fit: a zone's begin or end, and only it, is a zone node,
// an authoring node has an Editable Layer input, and a value node or a task has none.
void ReadRole(const SdfPrimSpecHandle& prim, NodeDefinition& definition, std::vector<std::string>& problems) {
  const std::string& type = definition.typeName.GetString();
  const std::string role = ReadString(prim->GetCustomData(), "role", type, problems);
  static const std::array<std::pair<const char*, NodeRole>, 4> kRoles{{
      {"value", NodeRole::kValue},
      {"authoring", NodeRole::kAuthoring},
      {"zone", NodeRole::kZone},
      {"task", NodeRole::kTask},
  }};
  const auto found = std::find_if(kRoles.begin(), kRoles.end(), [&](const auto& entry) { return role == entry.first; });
  if (found == kRoles.end()) {
    problems.push_back(type + R"(: customData role must be "value", "authoring", "zone", or "task")");
    return;
  }
  const NodeRole read = found->second;
  definition.role = read;
  if ((read == NodeRole::kZone) != (definition.zone != ZoneEdge::kNone)) {
    problems.push_back(type + ": a zone's begin or end, and only one, has the zone role");
  }
  const bool takesEditableLayer = definition.EditableLayer(AttributeRole::kInput) != nullptr;
  if (read == NodeRole::kAuthoring && !takesEditableLayer) {
    problems.push_back(type + ": an authoring node has an Editable Layer input, its chain's");
  }
  if ((read == NodeRole::kValue || read == NodeRole::kTask) && takesEditableLayer) {
    problems.push_back(type + ": a value node or a task has no Editable Layer input; an authoring node does");
  }
}

// The definition and its implementation agree on its role. An authoring node's or a zone's outputs other than its
// Editable Layer are computed by its implementation's outputs hook (an authoring node's gets no stage, so they never
// read it: docs/plans/cook-module.md "Edges between tasks"), so it has the hook exactly when the definition has such
// outputs; and only a zone's end has them, since only an end's hook runs. A definition whose role didn't read has
// that problem already, and none here.
void CheckRole(const NodeDefinition& definition, const NodeBehavior& behavior, std::vector<std::string>& problems) {
  if (!definition.role) return;
  const std::string& type = definition.typeName.GetString();
  // NodeBehavior's alternatives are in NodeRole's order.
  if (behavior.index() != static_cast<std::size_t>(*definition.role)) {
    problems.push_back(type + ": its implementation is another role's than its definition's");
    return;
  }
  const bool hasValueOutputs =
      std::any_of(definition.attributes.begin(), definition.attributes.end(), [](const AttributeDefinition& attribute) {
        return attribute.role == AttributeRole::kOutput && attribute.kind != SocketKind::kEditableLayer;
      });
  if (const auto* authoring = std::get_if<AuthoringRole>(&behavior)) {
    if (hasValueOutputs != (authoring->outputs != nullptr)) {
      problems.push_back(type + ": an authoring node's implementation computes its value outputs, with no stage, " +
                         "exactly when its definition has them");
    }
  } else if (const auto* zone = std::get_if<ZoneRole>(&behavior)) {
    if (hasValueOutputs && definition.zone == ZoneEdge::kBegin) {
      problems.push_back(type + ": a zone's begin has no outputs but its Editable Layer; its end does");
    } else if (hasValueOutputs != (zone->outputs != nullptr)) {
      problems.push_back(type + ": a zone's implementation computes its end's outputs exactly when its definition " +
                         "has them");
    }
  }
}

NodeDefinition ReadDefinition(const SdfPrimSpecHandle& prim, std::vector<std::string>& problems) {
  NodeDefinition definition;
  definition.typeName = prim->GetNameToken();
  definition.doc = prim->GetDocumentation();
  const std::string& type = definition.typeName.GetString();
  ReadZone(prim, definition, problems);
  if (prim->GetSpecifier() != SdfSpecifierClass) problems.push_back(type + ": a definition must be a class prim");
  if (!prim->GetNameChildren().empty()) problems.push_back(type + ": a definition holds no prims");
  for (const SdfPropertySpecHandle& property : prim->GetProperties()) {
    const std::string where = type + "." + property->GetName();
    const SdfAttributeSpecHandle attribute = TfDynamic_cast<SdfAttributeSpecHandle>(property);
    if (!attribute) {
      problems.push_back(where + ": a definition holds only attributes");
      continue;
    }
    if (attribute->GetNameToken() == NodeVersionName()) {
      const VtValue version = attribute->GetDefaultValue();
      if (version.IsHolding<int>() && version.UncheckedGet<int>() >= 1) {
        definition.version = version.UncheckedGet<int>();
      }
      continue;
    }
    const auto role = FindAttributeRole(attribute->GetName());
    if (!role) {
      problems.push_back(where + ": not an inputs:, outputs:, or props: attribute");
      continue;
    }
    definition.attributes.push_back(ReadAttributeDefinition(attribute, *role, where, problems));
  }
  if (definition.version == 0) problems.push_back(type + ": node:version must be an int of at least 1");
  CheckPassThroughs(definition, problems);
  CheckEditableLayers(definition, problems);
  CheckDynamicTypes(definition, problems);
  CheckUsedWhen(definition, problems);
  ReadRole(prim, definition, problems);
  return definition;
}

// Whether a value of type `from` converts to `to` across a link without loss: the same type, or half to float to
// double, in each vector width, and int to int64 (docs/phase3/node-tree.md "Values and USD types").
bool ValueConverts(const SdfValueTypeName& from, const SdfValueTypeName& to) {
  if (from.GetType() == to.GetType()) return true;
  static const std::vector<std::pair<std::string, std::string>> widenings{
      {"GfHalf", "float"},    {"GfHalf", "double"},   {"float", "double"},    {"GfVec2h", "GfVec2f"},
      {"GfVec2h", "GfVec2d"}, {"GfVec2f", "GfVec2d"}, {"GfVec3h", "GfVec3f"}, {"GfVec3h", "GfVec3d"},
      {"GfVec3f", "GfVec3d"}, {"GfVec4h", "GfVec4f"}, {"GfVec4h", "GfVec4d"}, {"GfVec4f", "GfVec4d"},
      {"int", "int64_t"},
  };
  const std::pair<std::string, std::string> pair{from.GetCPPTypeName(), to.GetCPPTypeName()};
  return std::find(widenings.begin(), widenings.end(), pair) != widenings.end();
}

// A name with its article, such as "an EditableLayer" or "an int3"; a u sounds as in uint: "a uint".
std::string WithArticle(const std::string& name) {
  return (std::string("AEIOaeio").find(name.front()) == std::string::npos ? "a " : "an ") + name;
}

std::string WithArticle(SocketKind kind) { return WithArticle(std::string(SocketKindName(kind))); }

// Whether a socket type holds text: a string, a token, or an asset's path.
bool IsText(const SdfValueTypeName& type) {
  return type == SdfValueTypeNames->String || type == SdfValueTypeNames->Token || type == SdfValueTypeNames->Asset;
}

}  // namespace

const char* SocketKindName(SocketKind kind) {
  for (const auto& spelling : kSocketKindNames) {
    if (spelling.kind == kind) return spelling.name;
  }
  return "";
}

const AttributeDefinition* NodeDefinition::FindAttribute(const TfToken& attributeName) const {
  const auto found =
      std::find_if(attributes.begin(), attributes.end(), [&](const AttributeDefinition& attributeDefinition) {
        return attributeDefinition.attributeName == attributeName;
      });
  return found == attributes.end() ? nullptr : &*found;
}

const AttributeDefinition* NodeDefinition::EditableLayer(AttributeRole attributeRole) const {
  const auto found =
      std::find_if(attributes.begin(), attributes.end(), [&](const AttributeDefinition& attributeDefinition) {
        return attributeDefinition.role == attributeRole && attributeDefinition.kind == SocketKind::kEditableLayer;
      });
  return found == attributes.end() ? nullptr : &*found;
}

SdfValueTypeName NodeDefinition::SocketType(const AttributeDefinition& attribute, const TfToken& typeToken) const {
  if (attribute.typeProperty.IsEmpty()) return attribute.valueType;
  if (!typeToken.IsEmpty()) return SocketValueType(typeToken);
  // Unauthored on a node, the type property reads as its definition's default.
  const AttributeDefinition* typeProperty = FindAttribute(attribute.typeProperty);
  const VtValue fallback = typeProperty != nullptr ? typeProperty->defaultValue : VtValue();
  return fallback.IsHolding<TfToken>() ? SocketValueType(fallback.UncheckedGet<TfToken>()) : SdfValueTypeName();
}

NodeDefinitions::NodeDefinitions(const std::string& path) {
  const SdfLayerRefPtr layer = SdfLayer::FindOrOpen(path);
  if (!layer) throw std::invalid_argument("Can't read the node definitions file " + path);
  std::vector<std::string> problems;
  for (const SdfPrimSpecHandle& prim : layer->GetRootPrims()) {
    NodeDefinition definition = ReadDefinition(prim, problems);
    definitions_.emplace(definition.typeName, std::move(definition));
  }
  CheckZonePartners(definitions_, problems);
  std::set<std::string> registered;
  for (const NodeRegistration& registration : NodeRegistry()) registered.insert(registration.typeName);
  for (const auto& [typeName, definition] : definitions_) {
    const NodeRegistration* registration = FindNodeRegistration(typeName.GetText());
    if (registration == nullptr) {
      problems.push_back(typeName.GetString() + ": no implementation");
    } else {
      CheckRole(definition, registration->behavior, problems);
    }
  }
  for (const std::string& typeName : registered) {
    if (definitions_.count(TfToken(typeName)) == 0) problems.push_back(typeName + ": no definition");
  }
  if (!problems.empty()) {
    std::sort(problems.begin(), problems.end());
    throw std::invalid_argument("The node definitions in " + path + " are malformed:\n" +
                                TfStringJoin(problems.begin(), problems.end(), "\n"));
  }
}

const NodeDefinition* NodeDefinitions::Find(const TfToken& typeName) const {
  const auto found = definitions_.find(typeName);
  return found == definitions_.end() ? nullptr : &found->second;
}

std::vector<TfToken> NodeDefinitions::TypeNames() const {
  std::vector<TfToken> names;
  names.reserve(definitions_.size());
  for (const auto& [typeName, definition] : definitions_) names.push_back(typeName);
  std::sort(names.begin(), names.end(),
            [](const TfToken& a, const TfToken& b) { return a.GetString() < b.GetString(); });
  return names;
}

std::string LinkProblem(const AttributeDefinition& output, const SdfValueTypeName& outputType,
                        const AttributeDefinition& input, const SdfValueTypeName& inputType) {
  if (output.kind != input.kind) {
    if (output.kind == SocketKind::kPrim && input.kind == SocketKind::kPrims) return {};  // a single-path expression
    // The Viewer, partway down a chain: it gets a copy of the zone's layer there (docs/phase3/node-tree.md "Viewer").
    if (output.kind == SocketKind::kEditableLayer && input.takesEditableLayer) return {};
    return WithArticle(output.kind) + " output can't link to " + WithArticle(input.kind) + " input";
  }
  if (input.kind != SocketKind::kValue || !outputType || !inputType || ValueConverts(outputType, inputType)) return {};
  const std::string problem = WithArticle(outputType.GetAsToken().GetString()) + " output can't link to " +
                              WithArticle(inputType.GetAsToken().GetString()) + " input";
  // Convert converts between numbers of one width, as USD's casts do; text converts to nothing.
  const bool numbers =
      !IsText(outputType) && !IsText(inputType) && outputType.GetDimensions() == inputType.GetDimensions();
  return problem + (numbers ? " without losing precision; use a Convert node" : "");
}

}  // namespace proscenium
