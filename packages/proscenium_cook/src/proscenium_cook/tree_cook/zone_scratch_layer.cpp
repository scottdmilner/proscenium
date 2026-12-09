#include "zone_scratch_layer.h"

#include <pxr/base/tf/errorMark.h>
#include <pxr/base/tf/pathUtils.h>
#include <pxr/usd/ar/resolvedPath.h>
#include <pxr/usd/ar/resolver.h>
#include <pxr/usd/sdf/schema.h>

#include <utility>

#include "zone_tables.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

void ZoneScratchLayer::RecordTemplate(WriteTable copied, const std::string& beginId) {
  writes_ = std::move(copied);
  proscenium::RecordTemplate(layer_, beginId, edits_);
}

SdfPrimSpecHandle ZoneScratchLayer::FindPrimSpec(const SdfPath& path) const { return layer_->GetPrimAtPath(path); }

const EditAuthor* ZoneScratchLayer::AuthorOf(const EditKey& key) const {
  const auto found = edits_.find(key);
  return found == edits_.end() ? nullptr : &found->second;
}

SdfPrimSpecHandle ZoneScratchLayer::EnsurePrimSpec(const SdfPath& path, const std::string& nodeId) {
  stage_.OpenChangeBlock();  // a read may have closed it
  // Each missing prim, root first, becomes an over, as SdfCreatePrimInLayer makes it.
  SdfPathVector missing;
  for (SdfPath prim = path; prim.IsPrimPath() && !FindPrimSpec(prim); prim = prim.GetParentPath()) {
    missing.push_back(prim);
  }
  const SdfPrimSpecHandle prim = SdfCreatePrimInLayer(layer_, path);
  for (const SdfPath& made : missing) {
    if (!FindPrimSpec(made)) continue;
    edits_[SpecKey(made)] = {nodeId, made == path ? EditKind::kAuthored : EditKind::kMissingAncestor};
    edits_[FieldKey(made, SdfFieldKeys->Specifier)] = {nodeId, EditKind::kMissingAncestor};
  }
  return prim;
}

bool ZoneScratchLayer::AuthorEdit(const EditKey& key, const std::string& what, const std::string& nodeId,
                                  const std::function<void()>& author) {
  stage_.OpenChangeBlock();  // a read may have closed it
  const TfErrorMark mark;
  author();
  if (!mark.IsClean()) return false;
  RecordEdit(key, what, nodeId);
  return true;
}

bool ZoneScratchLayer::AuthorClear(const EditKey& key, const std::string& what, const std::string& nodeId,
                                   const std::function<void()>& clear) {
  if (!AuthorEdit(key, what, nodeId, clear)) return false;
  edits_.erase(key);
  return true;
}

void ZoneScratchLayer::RecordEdit(const EditKey& key, const std::string& what, const std::string& nodeId) {
  EditAuthor& author = edits_[key];
  // The warning has no source path, as what it names is the zone's, not the tree's, so the message names it.
  if (author.kind == EditKind::kAuthored && !author.nodeId.empty() && author.nodeId != nodeId) {
    diagnostics_.AddNode(author.nodeId, Severity::kWarning, DiagnosticCode::kReplacedEdit,
                         what + " is replaced by \"" + nodeId + "\"");
  }
  author = {nodeId};
}

std::string ZoneScratchLayer::AnchoredAssetPath(const std::string& typed) {
  if (file_.empty() || typed.empty() || !TfIsRelativePath(typed)) return typed;
  std::string anchored = ArGetResolver().CreateIdentifier(typed, ArResolvedPath(file_));
  if (anchored != typed) writes_[anchored] = typed;
  return anchored;
}

}  // namespace proscenium
