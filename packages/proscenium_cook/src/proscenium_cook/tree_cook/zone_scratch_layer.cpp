#include "zone_scratch_layer.h"

#include <pxr/base/tf/errorMark.h>
#include <pxr/base/tf/pathUtils.h>
#include <pxr/usd/ar/resolvedPath.h>
#include <pxr/usd/ar/resolver.h>
#include <pxr/usd/sdf/schema.h>

#include <algorithm>
#include <utility>
#include <vector>

#include "zone_tables.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

void ZoneScratchLayer::RecordTemplate(WriteTable copied, const std::string& beginId) {
  writes_ = std::move(copied);
  proscenium::RecordTemplate(layer_, beginId, edits_);
}

bool ZoneScratchLayer::HasPrimSpec(const SdfPath& path) const { return static_cast<bool>(layer_->GetPrimAtPath(path)); }

std::optional<SdfSpecifier> ZoneScratchLayer::PrimSpecifier(const SdfPath& path) const {
  const SdfPrimSpecHandle prim = layer_->GetPrimAtPath(path);
  if (!prim) return std::nullopt;
  return prim->GetSpecifier();
}

VtValue ZoneScratchLayer::PrimField(const SdfPath& path, const TfToken& field) const {
  const SdfPrimSpecHandle prim = layer_->GetPrimAtPath(path);
  return prim ? prim->GetInfo(field) : VtValue();
}

bool ZoneScratchLayer::HasSublayer(const std::string& identifier) const {
  const std::vector<std::string> sublayers = layer_->GetSubLayerPaths();
  return std::find(sublayers.begin(), sublayers.end(), identifier) != sublayers.end();
}

const EditAuthor* ZoneScratchLayer::AuthorOf(const EditKey& key) const {
  const auto found = edits_.find(key);
  return found == edits_.end() ? nullptr : &found->second;
}

SdfPrimSpecHandle ZoneScratchLayer::SpecOwning(const SdfPath& path, const std::string& nodeId) {
  if (path.IsAbsoluteRootPath()) return layer_->GetPseudoRoot();
  const SdfPath primPath = path.GetPrimPath();
  // Each missing prim, root first, becomes an over, as SdfCreatePrimInLayer makes it.
  SdfPathVector missing;
  for (SdfPath prim = primPath; prim.IsPrimPath() && !HasPrimSpec(prim); prim = prim.GetParentPath()) {
    missing.push_back(prim);
  }
  const SdfPrimSpecHandle prim = SdfCreatePrimInLayer(layer_, primPath);
  for (const SdfPath& made : missing) {
    if (!HasPrimSpec(made)) continue;
    edits_[SpecKey(made)] = {nodeId, made == primPath ? EditKind::kAuthored : EditKind::kMissingAncestor};
    edits_[FieldKey(made, SdfFieldKeys->Specifier)] = {nodeId, EditKind::kMissingAncestor};
  }
  return prim;
}

bool ZoneScratchLayer::AuthorPrimSpec(const SdfPath& path, const std::string& nodeId) {
  stage_.OpenChangeBlock();  // a read may have closed it
  if (!SpecOwning(path, nodeId)) return false;
  RecordEdit(SpecKey(path), "the prim spec at " + path.GetString(), nodeId);
  return true;
}

bool ZoneScratchLayer::AuthorEdit(const EditKey& key, const std::string& what, const std::string& nodeId,
                                  const SpecEdit& author) {
  stage_.OpenChangeBlock();  // a read may have closed it
  const SdfPrimSpecHandle owner = SpecOwning(key.path, nodeId);
  if (!owner) return false;
  const TfErrorMark mark;
  author(owner);
  if (!mark.IsClean()) return false;
  RecordEdit(key, what, nodeId);
  return true;
}

bool ZoneScratchLayer::AuthorClear(const EditKey& key, const std::string& what, const std::string& nodeId,
                                   const SpecEdit& clear) {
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
  if (anchored != typed) writes_.emplace(anchored, WrittenPath{PathOrigin::kTyped, typed});
  return anchored;
}

}  // namespace proscenium
