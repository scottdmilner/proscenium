#include "snapshot.h"

#include <pxr/imaging/hd/extentSchema.h>
#include <pxr/imaging/hd/instancedBySchema.h>
#include <pxr/imaging/hd/instancerTopologySchema.h>
#include <pxr/imaging/hd/primOriginSchema.h>
#include <pxr/imaging/hd/primvarsSchema.h>
#include <pxr/imaging/hd/purposeSchema.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/imaging/hd/visibilitySchema.h>
#include <pxr/imaging/hd/xformSchema.h>

#include <algorithm>
#include <unordered_map>

#include "source_facts.h"
#include "translators/translators.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

const TfTokenVector& PlannedSchemas(const TfToken& hydraPrimType) {
  static const TfTokenVector pipeline{HdXformSchema::GetSchemaToken(),
                                      HdExtentSchema::GetSchemaToken(),
                                      HdPrimOriginSchema::GetSchemaToken(),
                                      HdInstancedBySchema::GetSchemaToken(),
                                      HdInstancerTopologySchema::GetSchemaToken(),
                                      HdVisibilitySchema::GetSchemaToken(),
                                      HdPurposeSchema::GetSchemaToken(),
                                      SourceInfoTokens::Schema()};
  // The pipeline's, then each of the type's others not already among them.
  static const std::unordered_map<TfToken, TfTokenVector, TfToken::HashFunctor> byType = [] {
    SchemasByPrimType others = TranslatorSchemas();
    others[HdPrimTypeTokens->instancer].insert(others[HdPrimTypeTokens->instancer].begin(),
                                               HdPrimvarsSchema::GetSchemaToken());
    std::unordered_map<TfToken, TfTokenVector, TfToken::HashFunctor> all;
    for (const auto& [type, schemas] : others) {
      TfTokenVector& listed = all.emplace(type, pipeline).first->second;
      for (const TfToken& schema : schemas)
        if (std::find(listed.begin(), listed.end(), schema) == listed.end()) listed.push_back(schema);
    }
    return all;
  }();
  const auto found = byType.find(hydraPrimType);
  return found == byType.end() ? pipeline : found->second;
}

}  // namespace proscenium
