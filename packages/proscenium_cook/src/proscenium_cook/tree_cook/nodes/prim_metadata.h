// What Create Prim and Edit Prim share about a prim's metadata: a specifier token's SdfSpecifier, and the check of a
// type name against the prim types the process has registered (docs/phase3/node-tree.md "Nodes").
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/types.h>

#include <optional>
#include <string>

namespace proscenium {

// The specifier a token of a closed specifier menu names: def, over, or class. The shared checks have refused any other
// token, which reads as def.
PXR_NS::SdfSpecifier SpecifierOf(const PXR_NS::TfToken& specifier);

// Why a type name isn't a concrete prim type, which the node reports as a warning, since USD takes any type name.
struct PrimTypeProblem {
  bool unknown = false;  // it names no registered schema, rather than an abstract or API schema
  std::string message;
};

// What's wrong with type, a non-empty type name, as a prim's type, if anything; label names the property it's from,
// such as Type, in the message. It reads USD's schema registry, so it's called before any task runs, never inside a
// zone's SdfChangeBlock.
std::optional<PrimTypeProblem> FindPrimTypeProblem(const PXR_NS::TfToken& type, const std::string& label);

}  // namespace proscenium
