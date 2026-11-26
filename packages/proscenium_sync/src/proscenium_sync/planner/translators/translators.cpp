#include "translators.h"

#include <pxr/imaging/hd/tokens.h>

#include <algorithm>
#include <memory>
#include <stdexcept>
#include <string>
#include <tuple>
#include <type_traits>

#include "translator_contents.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// The translator struct `Listed`'s index in Translators; a struct not listed doesn't compile.
template <class Listed, std::size_t Index = 0>
constexpr Translator TranslatorOf() {
  if constexpr (std::is_same_v<Listed, std::tuple_element_t<Index, Translators>>)
    return static_cast<Translator>(Index);
  else
    return TranslatorOf<Listed, Index + 1>();
}

template <class Call>
using VisitResult = std::invoke_result_t<Call&, std::tuple_element_t<0, Translators>>;

// `call` with the translator's struct, the one place a translator's index becomes its type, so each operation below is
// one call, never a switch of its own. Every struct's call gives the same type.
template <std::size_t Index = 0, class Call>
VisitResult<Call> Visit(Translator translator, Call&& call) {
  if constexpr (Index < kTranslatorCount) {
    if (static_cast<std::size_t>(translator) == Index) return call(std::tuple_element_t<Index, Translators>{});
    return Visit<Index + 1>(translator, std::forward<Call>(call));
  } else {
    throw std::invalid_argument("Not a translator");
  }
}

}  // namespace

std::shared_ptr<TranslatorContents> NewTranslatorContents() { return std::make_shared<TranslatorContents>(); }

const char* TranslatorName(Translator translator) {
  return Visit(translator, [](auto listed) { return decltype(listed)::kName; });
}

Translator ChooseTranslator(const PrimRecord& prim) {
  return prim.hydraPrimType == HdPrimTypeTokens->mesh ? TranslatorOf<MeshTranslator>()
                                                      : TranslatorOf<PlaceholderTranslator>();
}

const TfTokenVector& TranslatorSchemas() {
  static const TfTokenVector schemas = [] {
    TfTokenVector all;
    for (const Translator translator : kTranslators)
      for (const TfToken& schema :
           Visit(translator, [](auto listed) -> const TfTokenVector& { return decltype(listed)::Schemas(); }))
        if (std::find(all.begin(), all.end(), schema) == all.end()) all.push_back(schema);
    return all;
  }();
  return schemas;
}

Translation Translate(Translator translator, const std::vector<TranslatorCopy>& copies, TranslatorContents& to) {
  return Visit(translator, [&](auto listed) {
    using Listed = decltype(listed);
    auto& table = std::get<typename Listed::Contents>(to.tables);
    Translation translation = Listed::Translate(copies, table);
    // The pipeline indexes its copies and the table by what a translator gives, so a faulty one fails planning here
    // rather than reading past either.
    const std::string named = std::string("The ") + Listed::kName + " translator gave ";
    if (translation.contentIndices.size() != copies.size())
      throw std::logic_error(named + "a content index count other than its copies'");
    const std::size_t count = Listed::Count(table);
    for (const int index : translation.contentIndices)
      if (index < -1 || (index >= 0 && static_cast<std::size_t>(index) >= count))
        throw std::logic_error(named + "a content index outside its table");
    for (const TranslatorDiagnostic& found : translation.diagnostics)
      if (found.copy >= copies.size()) throw std::logic_error(named + "a diagnostic for a copy it wasn't given");
    return translation;
  });
}

bool Batches(Translator translator) {
  return Visit(translator, [](auto listed) { return decltype(listed)::kBatches; });
}

LocalBounds ContentBounds(const TranslatorContents& contents, Translator translator, int contentIndex) {
  if (contentIndex < 0) return {};
  return Visit(translator, [&](auto listed) {
    using Listed = decltype(listed);
    return Listed::Bounds(std::get<typename Listed::Contents>(contents.tables), contentIndex);
  });
}

std::string ContentKey(const TranslatorContents& contents, Translator translator, int contentIndex) {
  if (contentIndex < 0) return {};
  return Visit(translator, [&](auto listed) {
    using Listed = decltype(listed);
    return Listed::Key(std::get<typename Listed::Contents>(contents.tables), contentIndex);
  });
}

}  // namespace proscenium
