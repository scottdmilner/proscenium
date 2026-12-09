#include "list_op_values.h"

#include <pxr/base/tf/token.h>
#include <pxr/base/tf/type.h>

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

const SdfTokenListOp* HeldTokenListOp(const VtValue& value) {
  if (value.GetType() != TfType::Find<SdfTokenListOp>()) return nullptr;
  return &value.UncheckedGet<SdfTokenListOp>();
}

std::vector<std::string> ListOpItems(const VtValue& value) {
  std::vector<std::string> items;
  if (const SdfTokenListOp* listOp = HeldTokenListOp(value)) {
    for (const TfTokenVector& list :
         {listOp->GetExplicitItems(), listOp->GetPrependedItems(), listOp->GetAppendedItems(),
          listOp->GetDeletedItems(), listOp->GetAddedItems(), listOp->GetOrderedItems()}) {
      for (const TfToken& item : list) items.push_back(item.GetString());
    }
  }
  return items;
}

}  // namespace proscenium
