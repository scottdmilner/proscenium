// List ops USD made, as the cook reads them. The module is built with hidden visibility, so VtValue::IsHolding fails
// for a list op Sdf made (AGENTS.md "Values the module shares with USD"): each is recognized by its TfType, which
// usd_ms registers by name. So far a token list op, which a prim's apiSchemas holds; the other item types join with
// the nodes that edit them.
#pragma once

#include <pxr/base/vt/value.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/listOp.h>

#include <string>
#include <vector>

namespace proscenium {

// The token list op value holds; null when it holds anything else, or nothing. It points into value.
const PXR_NS::SdfTokenListOp* HeldTokenListOp(const PXR_NS::VtValue& value);

// Each item in any of the lists of the list op value holds, as the edit table names an item (ListItemKey): its
// explicit, prepended, appended, and deleted items, and its added and ordered ones, USD's older forms. An item in two
// lists is given twice. Empty when value holds no list op the cook reads.
std::vector<std::string> ListOpItems(const PXR_NS::VtValue& value);

}  // namespace proscenium
