// The schema translators' registry (M8 plan, settled 7), as the copy pipeline sees it: each translator by its index,
// and every operation on one. The planner chooses a prim's translator once, when it classifies the prim, and each
// translator then converts its own copies in one pass, so no call per element is virtual.
//
// This header names no translator. Their list and their content tables are in translator_contents.h, which only the
// registry's own files include (tools/translator_includes.py), so pipeline code reaches a translator only through the
// functions here, and holds the content tables as an opaque TranslatorContents.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/pxr.h>

#include <array>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "../prim_record.h"
#include "translation.h"

namespace proscenium {

// How many translators the registry lists, which translator_contents.h checks against its list.
inline constexpr std::size_t kTranslatorCount = 2;

// A translator, as its index in the registry's list, which the plan's copy table stores.
enum class Translator : std::uint8_t {};

namespace translators_detail {

template <std::size_t... Index>
constexpr std::array<Translator, sizeof...(Index)> Enumerate(std::index_sequence<Index...> /*indices*/) {
  return {static_cast<Translator>(Index)...};
}

}  // namespace translators_detail

// Every translator, in the registry's order.
inline constexpr std::array<Translator, kTranslatorCount> kTranslators =
    translators_detail::Enumerate(std::make_index_sequence<kTranslatorCount>{});

// Every translator's content table, which the plan holds; opaque outside the registry.
struct TranslatorContents;

// Empty content tables, one per translator.
std::shared_ptr<TranslatorContents> NewTranslatorContents();

// The translator's name, as Python's builders are registered under.
const char* TranslatorName(Translator translator);

// The translator of a drawn gprim: the mesh translator's for a Hydra mesh, else the fallback's.
Translator ChooseTranslator(const PrimRecord& prim);

// Every translator's schemas, each once, which the snapshot copies beside the pipeline's.
const PXR_NS::TfTokenVector& TranslatorSchemas();

// The translator's content for `copies`, which are all of the plan's for that translator, in source order, added to
// its table in `to`. Throws std::logic_error for a translation that doesn't match its copies and table: a content
// index per copy, each -1 or in the table, and each diagnostic naming one of the copies.
Translation Translate(Translator translator, const std::vector<TranslatorCopy>& copies, TranslatorContents& to);

// Whether the translator's copies can be batched as instances of one prototype.
bool Batches(Translator translator);

// The content's local bounds, as the stub application layer draws them; absent for none. -1 has none.
LocalBounds ContentBounds(const TranslatorContents& contents, Translator translator, int contentIndex);

// The content's key, which copies share it by: equal keys mean equal content. Empty for a content no copy shares, and
// for none (-1).
std::string ContentKey(const TranslatorContents& contents, Translator translator, int contentIndex);

}  // namespace proscenium
