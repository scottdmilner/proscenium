// The registry's list of translators and their content tables (M8 plan, settled 7). Only the registry's own files,
// translators.cpp and translator_bindings.cpp, include this header (tools/translator_includes.py); pipeline code sees
// the tables as the opaque TranslatorContents translators.h declares.
//
// A translator is a struct of static members, listed once, in Translators:
//   Contents      its content table's type, which TranslatorContents holds
//   kName         its name, which its builder in Python names too
//   kBatches      whether its copies can be batched as instances of one prototype
//   Schemas()     the schemas a capture copies for it, beside the pipeline's, per Hydra prim type
//   SourceFacts(prim, globals, at)     what the source-info filter adds for it, read from USD; null for none
//   FactReadsProperty(prim, property)  whether one of its facts for the prim reads the property
//   UnflaggedTimeVarying(prim)         Hydra's locators it reads that may vary at the prim but Hydra never flags
//   Translate(copies, contents)  each copy's content index, -1 for none, and its diagnostics
//   Count(contents)              how many contents its table holds
//   Bounds(contents, index)      a content's local bounds, as the stub application layer draws them
//   Key(contents, index)         a content's key, which copies share it by; empty for one no copy shares
// Adding a translator is its directory, its struct, its place in Translators, kTranslatorCount, and a case in
// ChooseTranslator.
#pragma once

#include <cstddef>
#include <tuple>

#include "mesh/mesh_translator.h"
#include "placeholder/placeholder_translator.h"
#include "translators.h"

namespace proscenium {

// Every translator, each at its index in the plan's copy table.
using Translators = std::tuple<MeshTranslator, PlaceholderTranslator>;

static_assert(std::tuple_size_v<Translators> == kTranslatorCount, "kTranslatorCount counts Translators");

namespace translators_detail {

template <class List>
struct ContentsOf;
template <class... Listed>
struct ContentsOf<std::tuple<Listed...>> {
  using type = std::tuple<typename Listed::Contents...>;
};

}  // namespace translators_detail

struct TranslatorContents {
  translators_detail::ContentsOf<Translators>::type tables;  // in the order of Translators
};

}  // namespace proscenium
