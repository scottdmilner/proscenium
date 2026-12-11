#include "zone_stage.h"

#include <pxr/usd/sdf/pathPattern.h>
#include <pxr/usd/sdf/predicateLibrary.h>
#include <pxr/usd/usd/attribute.h>
#include <pxr/usd/usd/collectionMembershipQuery.h>
#include <pxr/usd/usd/prim.h>
#include <pxr/usd/usd/primFlags.h>
#include <pxr/usd/usd/primRange.h>
#include <pxr/usd/usd/property.h>

#include <utility>

#include "context_stacks.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

ZoneStage::ZoneStage(SdfLayerHandle layer) : layer_(std::move(layer)) { changeBlock_.emplace(); }

ZoneStage::~ZoneStage() {
  changeBlock_.reset();
  stage_ = nullptr;
}

void ZoneStage::OpenChangeBlock() {
  if (!changeBlock_) changeBlock_.emplace();
}

void ZoneStage::CloseChangeBlock() { changeBlock_.reset(); }

const UsdStageRefPtr& ZoneStage::Composed() {
  // With no context, the zone's layer is the stage's root, so the stage holds the layer's opinions alone. With one, the
  // root is an anonymous layer that sublayers the zone's layer and then the context, so the context is never authored
  // into the zone's layer, and it takes the zone's layer's time rates, which a later node may author, so each read
  // brings them up to date. Nodes read the zone's layer metadata from the layer, never from the stage's root layer.
  // There's no session layer, and every payload is loaded, as a Stage Output's are.
  if (context_) {
    if (!root_) root_ = SdfLayer::CreateAnonymous("zone_stage");
    StackOverContext(root_, layer_, context_);
  }
  if (!stage_) stage_ = UsdStage::Open(context_ ? SdfLayerHandle(root_) : layer_, SdfLayerHandle(), UsdStage::LoadAll);
  return stage_;
}

namespace {

// The instance prim an instance proxy is inside, not its prototype: the proxy's nearest ancestor that's an instance.
SdfPath EnclosingInstance(UsdPrim proxy) {
  while (proxy && !proxy.IsInstance()) proxy = proxy.GetParent();
  return proxy ? proxy.GetPath() : SdfPath();
}

// What an expression the stage can't evaluate matches: nothing, marked so no node warns it matches nothing.
PrimMatches Unevaluable() {
  PrimMatches matches;
  matches.unevaluable = true;
  return matches;
}

}  // namespace

PrimMatches ZoneStage::MatchPrims(const SdfPathExpression& expression) {
  CloseChangeBlock();
  if (expression.IsEmpty()) return {};
  if (!expression.IsComplete()) return Unevaluable();
  // Its reads come first, since they hold whether or not anything matches: a prim made later changes what it matches.
  const ExpressionPatterns patterns = RecordReads(expression);
  const UsdStageRefPtr& stage = Composed();
  const UsdObjectCollectionExpressionEvaluator evaluator(stage, expression);
  if (evaluator.IsEmpty()) return Unevaluable();
  PrimMatches matches;
  // A literal path matches any prim the stage has there, an over, a class, or an inactive prim, since the node names
  // it; any other pattern matches only active, loaded, non-abstract prims. Neither needs a prim a def defines: a zone's
  // layer is mostly overs, such as those Create Prim makes for missing ancestors, and USD counts a prim under an over
  // as undefined. The traversal visits every prim but instance proxies, which no match takes. The searcher takes paths
  // in depth-first order, as the traversal gives them, and a result that's constant over a prim's subtree lets the
  // traversal skip a subtree that can't match.
  const std::set<SdfPath> literalPaths(patterns.literals.begin(), patterns.literals.end());
  auto searcher = evaluator.MakeIncrementalSearcher();
  const UsdPrimRange range = stage->Traverse(UsdPrimAllPrimsPredicate);
  for (auto prim = range.begin(); prim != range.end(); ++prim) {
    const SdfPredicateFunctionResult result = searcher.Next(prim->GetPath());
    if (!result) {
      if (result.IsConstant()) prim.PruneChildren();
      continue;
    }
    const bool takenByWildcard = prim->IsActive() && prim->IsLoaded() && !prim->IsAbstract();
    if (takenByWildcard || literalPaths.count(prim->GetPath()) != 0) matches.matched.push_back(prim->GetPath());
  }
  for (const SdfPath& path : patterns.literals) {
    const UsdPrim prim = stage->GetPrimAtPath(path);
    if (prim && prim.IsInstanceProxy() && evaluator.Match(prim)) {
      matches.skipped.push_back({path, EnclosingInstance(prim)});
    }
  }
  // A wildcard under an instance names that instance as plainly as a literal path would, so when nothing matches, it
  // explains why. One whose prefix is elsewhere, such as //Lamp*, leaves an instance's prims out without a word.
  if (matches.matched.empty()) {
    for (const SdfPathPattern& pattern : patterns.wildcards) {
      const UsdPrim prefix = stage->GetPrimAtPath(pattern.GetPrefix());
      if (!prefix || !(prefix.IsInstance() || prefix.IsInstanceProxy())) continue;
      matches.patternsInsideInstances.push_back(
          {pattern.GetText(), prefix.IsInstance() ? prefix.GetPath() : EnclosingInstance(prefix)});
    }
  }
  return matches;
}

ZoneStage::ExpressionPatterns ZoneStage::RecordReads(const SdfPathExpression& expression) {
  ExpressionPatterns patterns;
  bool complement = false;
  const auto onOp = [&](SdfPathExpression::Op op, int /*argIndex*/) {
    complement |= op == SdfPathExpression::Complement;
  };
  const auto onReference = [](const SdfPathExpression::ExpressionReference& /*reference*/) {};
  const auto onPattern = [&](const SdfPathPattern& pattern) {
    // A property pattern matches no prim, so what it reads changes no match.
    if (pattern.IsProperty()) return;
    if (pattern.GetComponents().empty() && !pattern.HasTrailingStretch()) {
      patterns.literals.push_back(pattern.GetPrefix());
    } else {
      patterns.wildcards.push_back(pattern);
      reads_.subtrees.insert(pattern.GetPrefix());
    }
  };
  expression.Walk(onOp, onReference, onPattern);
  // A complement matches what its operand doesn't, anywhere on the stage.
  if (complement) reads_.subtrees.insert(SdfPath::AbsoluteRootPath());
  reads_.prims.insert(patterns.literals.begin(), patterns.literals.end());
  return patterns;
}

std::vector<CompositionError> ZoneStage::CompositionErrors() {
  CloseChangeBlock();
  if (!stage_) return {};
  return CompositionErrorsOf(stage_);
}

SdfPath ZoneStage::InstanceUnder(const SdfPath& primPath) {
  CloseChangeBlock();
  reads_.prims.insert(primPath);
  const UsdPrim prim = Composed()->GetPrimAtPath(primPath);
  if (!prim) return {};
  if (prim.IsInstance()) return primPath;
  return prim.IsInstanceProxy() ? EnclosingInstance(prim) : SdfPath();
}

PropertyFacts ZoneStage::ReadProperty(const SdfPath& propertyPath) {
  CloseChangeBlock();
  reads_.properties.insert(propertyPath);
  PropertyFacts facts;
  const UsdPrim prim = Composed()->GetPrimAtPath(propertyPath.GetPrimPath());
  const UsdProperty property = prim ? prim.GetProperty(propertyPath.GetNameToken()) : UsdProperty();
  // No property there: a new attribute's.
  if (!property) return facts;
  facts.exists = true;
  // A relationship: no attribute's facts.
  const auto attribute = property.As<UsdAttribute>();
  if (!attribute) return facts;
  facts.isAttribute = true;
  facts.typeName = attribute.GetTypeName();
  facts.variability = attribute.GetVariability();
  facts.custom = attribute.IsCustom();
  return facts;
}

}  // namespace proscenium
