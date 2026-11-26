#include "snapshot.h"

#include <pxr/imaging/hd/extentSchema.h>
#include <pxr/imaging/hd/instancedBySchema.h>
#include <pxr/imaging/hd/instancerTopologySchema.h>
#include <pxr/imaging/hd/primOriginSchema.h>
#include <pxr/imaging/hd/purposeSchema.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/imaging/hd/visibilitySchema.h>
#include <pxr/imaging/hd/xformSchema.h>

#include <algorithm>

#include "source_facts.h"
#include "translators/translators.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

const TfTokenVector& PlannedSchemas() {
  static const TfTokenVector schemas = [] {
    // The pipeline's, then each translator's not already among them.
    TfTokenVector all{HdXformSchema::GetSchemaToken(),
                      HdExtentSchema::GetSchemaToken(),
                      HdPrimOriginSchema::GetSchemaToken(),
                      HdInstancedBySchema::GetSchemaToken(),
                      HdInstancerTopologySchema::GetSchemaToken(),
                      HdVisibilitySchema::GetSchemaToken(),
                      HdPurposeSchema::GetSchemaToken(),
                      SourceInfoTokens::Schema()};
    for (const TfToken& schema : TranslatorSchemas())
      if (std::find(all.begin(), all.end(), schema) == all.end()) all.push_back(schema);
    return all;
  }();
  return schemas;
}

const TfTokenVector& PlannedPrimvars() {
  static const TfTokenVector primvars{HdInstancerTokens->instanceTransforms, HdInstancerTokens->instanceTranslations,
                                      HdInstancerTokens->instanceRotations, HdInstancerTokens->instanceScales};
  return primvars;
}

}  // namespace proscenium
