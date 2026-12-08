#include "translators.h"

#include <pxr/imaging/hd/tokens.h>

#include <algorithm>
#include <memory>
#include <stdexcept>
#include <string>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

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

const SchemasByPrimType& TranslatorSchemas() {
  static const SchemasByPrimType schemas = [] {
    SchemasByPrimType all;
    for (const Translator translator : kTranslators) {
      Visit(translator, [&](auto listed) {
        for (const CapturedSchemas& captured : decltype(listed)::Schemas()) {
          TfTokenVector& listedSchemas = all[captured.hydraPrimType];
          for (const TfToken& schema : captured.schemas)
            if (std::find(listedSchemas.begin(), listedSchemas.end(), schema) == listedSchemas.end())
              listedSchemas.push_back(schema);
        }
        return 0;
      });
    }
    return all;
  }();
  return schemas;
}

void AppendTranslatorSourceFacts(const UsdPrim& prim, const UsdImagingDataSourceStageGlobals& globals,
                                 const HdDataSourceLocator& facts, TfTokenVector& names,
                                 std::vector<HdDataSourceBaseHandle>& values) {
  for (const Translator translator : kTranslators) {
    Visit(translator, [&](auto listed) {
      using Listed = decltype(listed);
      static const TfToken name(Listed::kName);
      if (HdContainerDataSourceHandle own = Listed::SourceFacts(prim, globals, facts.Append(name))) {
        names.push_back(name);
        values.push_back(std::move(own));
      }
      return 0;
    });
  }
}

bool TranslatorFactReadsProperty(const UsdPrim& prim, const TfToken& property) {
  return std::any_of(kTranslators.begin(), kTranslators.end(), [&](Translator translator) {
    return Visit(translator, [&](auto listed) { return decltype(listed)::FactReadsProperty(prim, property); });
  });
}

HdDataSourceLocatorSet TranslatorUnflaggedTimeVarying(const UsdPrim& prim) {
  HdDataSourceLocatorSet locators;
  for (const Translator translator : kTranslators)
    locators.insert(Visit(translator, [&](auto listed) { return decltype(listed)::UnflaggedTimeVarying(prim); }));
  return locators;
}

Translation Translate(Translator translator, const std::vector<TranslatorCopy>& copies, const TranslatorInput& input,
                      TranslatorContents& to) {
  return Visit(translator, [&](auto listed) {
    using Listed = decltype(listed);
    auto& table = std::get<typename Listed::Contents>(to.tables);
    Translation translation = Listed::Translate(copies, input, table);
    // The pipeline indexes its copies and the table by what a translator gives, so a faulty one fails planning here
    // rather than reading past either.
    const std::string named = std::string("The ") + Listed::kName + " translator gave ";
    if (translation.contentIndices.size() != copies.size())
      throw std::logic_error(named + "a content index count other than its copies'");
    const std::size_t count = Listed::Count(table);
    const int least = translator == kFallbackTranslator ? -1 : kDeclined;
    for (const int index : translation.contentIndices)
      if (index < least || (index >= 0 && static_cast<std::size_t>(index) >= count))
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
    return std::string(Listed::Key(std::get<typename Listed::Contents>(contents.tables), contentIndex));
  });
}

}  // namespace proscenium
