#include "zone_cook.h"

#include <pxr/base/tf/token.h>
#include <pxr/base/vt/value.h>

#include <utility>
#include <variant>

#include "edit_table.h"
#include "node_ids.h"
#include "node_roles.h"
#include "nodes/node_registry.h"
#include "zone_scratch_layer.h"
#include "zone_stage.h"
#include "zone_tables.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {

ZoneCook::ZoneCook(NodeRunner& runner, const std::vector<Zone>& zones, const CookDiagnostics& held,
                   const std::vector<bool>& viewed, CookResult& result)
    : runner_(runner),
      tree_(runner.Tree()),
      diagnostics_(runner.Diagnostics()),
      baseDirectory_(runner.BaseDirectory()),
      zones_(zones),
      held_(held),
      viewed_(viewed),
      result_(result),
      zoneFiles_(zones.size()) {}

// Each zone's layer, made before any task runs and kept in its begin's cache, so it lasts while the begin keeps its
// ID and type, and a stage composing it keeps composing it across cooks.
void ZoneCook::MakeZoneLayers() {
  for (std::size_t index = 0; index < zones_.size(); ++index) {
    const std::size_t begin = zones_[index].begin;
    auto& layer = runner_.CacheOf(begin).Get<SdfLayerRefPtr>("layer");
    if (!layer) layer = SdfLayer::CreateAnonymous(PrimNameFromNodeId(tree_.nodes[begin].id));
    zoneLayers_.emplace_back(layer);
    zoneOfLayer_.emplace(layer->GetIdentifier(), index);
  }
}

// The active Viewer's copy of the scratch layer as the chain has left it at the node, which commits it as its
// Editable Layer output's value (docs/phase3/node-tree.md "Viewer"). The copy is kept in the node's cache, so the
// Viewer's stage keeps composing it across cooks; it's at most one TransferContent per cook of the zone.
void ZoneCook::CopyForViewers(std::size_t index, const SdfLayerHandle& scratch) {
  if (!viewed_[index]) return;
  const TreeNode& node = tree_.nodes[index];
  auto& copy = runner_.CacheOf(index).Get<SdfLayerRefPtr>("viewerCopy");
  if (!copy) copy = SdfLayer::CreateAnonymous(PrimNameFromNodeId(node.id) + "_viewed");
  copy->TransferContent(scratch);
  runner_.OutputsOf(index)[node.definition->EditableLayer(AttributeRole::kOutput)->attributeName] =
      VtValue(SdfLayerHandle(copy));
}

// Cooks a zone's chain into a scratch layer, from its begin, and moves the result into the zone's layer with
// TransferContent, so stages composing the layer see one change (docs/phase3/node-tree.md "Cooking the layers"). The
// scratch layer starts as a copy of the begin's Template, or empty. A muted chain node passes its Editable Layer
// through. The chain stops at its first node that can't run, reports an error, or has a link that brings nothing,
// and then the zone gives no layer out: the nodes after it don't run, and its end warns, naming that node.
//
// The zone cooks inside its SdfChangeBlock, held by its stage (zone_stage.h), so Sdf processes each run of its
// changes once: the chain's authoring into the scratch layer, the active Viewer's copy, and the move into the zone's
// layer, which each stage composing a layer then sees as one change. A node's read of the zone's stage closes the
// block, so the stage composes what the chain has authored, and the next write opens it again. While the block is
// open the cook calls only Sdf (and UsdUtils' layer pass, which is Sdf's), never a stage or other API downstream of
// Sdf's notices, as SdfChangeBlock requires: those would see stale layers. A node's value outputs, which may query
// USD's registries, are computed before any zone's block opens, and a Stage Output or Viewer composes its stage in
// its own task, after the block has closed.
void ZoneCook::CookZone(std::size_t zoneIndex) {
  // The report data its chain nodes and end set, which the result gets whichever way the zone's task ends, so a
  // node that ran reports it even when a later node stops the chain.
  std::map<std::string, VtDictionary> nodeReportData;
  RunZone(zoneIndex, nodeReportData);
  for (auto& [nodeId, data] : nodeReportData) result_.nodeReports[nodeId].reportData = std::move(data);
}

void ZoneCook::RunZone(std::size_t zoneIndex, std::map<std::string, VtDictionary>& nodeReportData) {
  const Zone& zone = zones_[zoneIndex];
  const TreeNode& begin = tree_.nodes[zone.begin];
  const SdfLayerRefPtr scratch = SdfLayer::CreateAnonymous();
  ZoneStage stage(scratch);  // opens the zone's change block
  ZoneScratchLayer scratchLayer(scratch, stage, zoneFiles_[zoneIndex], diagnostics_);
  ZoneWork work{stage, scratchLayer, nodeReportData};

  // 1. The begin starts the scratch layer as a copy of its Template, whose content the edit table gives to the
  // begin.
  std::optional<std::size_t> stoppedAt;
  if (std::optional<WriteTable> started = Begin(zone.begin, scratch)) {
    scratchLayer.RecordTemplate(std::move(*started), begin.id);
    CopyForViewers(zone.begin, scratch);
  } else {
    stoppedAt = zone.begin;
  }

  // 2. Each chain node in order, each reading and authoring through its context, which records its reads and writes,
  // and a Viewer's copy after each node one is linked to. A muted node authors nothing.
  for (const std::size_t index : zone.chain) {
    if (stoppedAt) break;
    if (tree_.nodes[index].muted) continue;
    const bool goesOn = Author(index, work);
    stage.OpenChangeBlock();  // a read may have closed it
    if (!goesOn) {
      stoppedAt = index;
      break;
    }
    CopyForViewers(index, scratch);
  }

  // 3. The end, when the chain reaches it: it warns naming the node that stopped the chain, or finishes the layer,
  // which then moves into the zone's layer, and commits its outputs.
  if (!zone.reachesEnd || !zone.end) return;  // its end has its broken-chain error
  const std::size_t endIndex = *zone.end;
  const TreeNode& end = tree_.nodes[endIndex];
  if (!end.runnable || end.muted) return;
  if (stoppedAt) {
    WarnNothingFrom(end, end.definition->EditableLayer(AttributeRole::kInput)->attributeName, tree_.nodes[*stoppedAt],
                    diagnostics_);
    return;
  }
  const auto& role = std::get<ZoneRole>(end.registration->behavior);
  if (!runner_.ReportLinksBringingNothing(endIndex)) return;
  if (role.finish != nullptr) {
    runner_.Call(endIndex, [&](const TreeInputReader& inputs) {
      AuthoringContext context(end, inputs, runner_.CacheOf(endIndex), diagnostics_, baseDirectory_, work);
      role.finish(context);
    });
    stage.OpenChangeBlock();  // a read may have closed it
    if (diagnostics_.HasError(end.id)) return;
  }
  const SdfLayerHandle& layer = zoneLayers_[zoneIndex];
  runner_.Call(endIndex, [&](const TreeInputReader&) {
    layer->TransferContent(scratch);
    if (role.outputs != nullptr) runner_.OutputsOf(endIndex) = role.outputs(layer);
  });

  // 4. The tables describe the layer as it was last committed, so they're kept beside it, and the begin reports them
  // (zone_tables.h).
  auto& keptWrites = runner_.CacheOf(zone.begin).Get<WriteTable>("writeTable");
  keptWrites = scratchLayer.Writes();
  auto& keptEdits = runner_.CacheOf(zone.begin).Get<EditTable>("editTable");
  keptEdits = scratchLayer.Edits();
  auto& keptReads = runner_.CacheOf(zone.begin).Get<ReadTable>("readTable");
  keptReads = stage.Reads();
  VtDictionary reportData = ZoneReportData(keptWrites, keptEdits, keptReads);
  if (!reportData.empty()) result_.nodeReports[begin.id].reportData = std::move(reportData);
}

// Starts a zone's scratch layer from its begin (StartZone), returning the write table for what it copied, or nothing
// when the begin stops the zone: it can't run, is muted, has an error, or has a link that brings nothing. Its links
// are reported here, not in CheckFiles, which runs before the tasks upstream of it have committed.
std::optional<WriteTable> ZoneCook::Begin(std::size_t beginIndex, const SdfLayerHandle& scratch) {
  const TreeNode& begin = tree_.nodes[beginIndex];
  if (!begin.runnable || begin.muted || diagnostics_.HasError(begin.id)) return std::nullopt;
  if (!runner_.ReportLinksBringingNothing(beginIndex)) return std::nullopt;
  std::optional<WriteTable> started = StartZone(beginIndex, scratch);
  if (diagnostics_.HasError(begin.id)) return std::nullopt;
  return started;
}

// Runs one chain node through its context. Returns whether the chain goes on past it: not when it can't run, has a
// link that brings nothing, or has an error, from computing its value outputs or as it authors. A node whose link
// brings nothing doesn't run, so all that computing its value outputs reported is dropped, even what the missing
// value didn't cause, and its link's warning says why.
bool ZoneCook::Author(std::size_t index, ZoneWork& work) {
  const TreeNode& node = tree_.nodes[index];
  if (!node.runnable) return false;
  if (!runner_.ReportLinksBringingNothing(index)) return false;
  // What computing its value outputs reported (ComputeValues), now that the chain reaches it.
  if (const auto held = held_.byNode.find(node.id); held != held_.byNode.end()) {
    std::vector<NodeDiagnostic>& reported = diagnostics_.byNode[node.id];
    reported.insert(reported.end(), held->second.begin(), held->second.end());
  }
  if (diagnostics_.HasError(node.id)) return false;
  const auto* role = std::get_if<AuthoringRole>(&node.registration->behavior);
  if (role == nullptr) return true;
  runner_.Call(index, [&](const TreeInputReader& inputs) {
    AuthoringContext context(node, inputs, runner_.CacheOf(index), diagnostics_, baseDirectory_, work);
    role->author(context);
  });
  return !diagnostics_.HasError(node.id);
}

// Fills a zone's empty scratch layer, before its chain runs, with a copy of the layer its begin starts from (a New
// Layer Zone's Template), and returns the write table for the paths in that copy. A zone whose begin starts from
// nothing stays empty, with an empty table. Returns nothing when the begin's start brings nothing, such as a
// Template from a Layer from File whose file is missing, which stops the zone: an empty layer standing in for the
// Template's would reach a stage, and Write, as if it were whole. The begin has warned of that link already.
std::optional<WriteTable> ZoneCook::StartZone(std::size_t beginIndex, const SdfLayerHandle& scratch) {
  const TreeNode& begin = tree_.nodes[beginIndex];
  const auto& role = std::get<ZoneRole>(begin.registration->behavior);
  if (role.startsFrom == nullptr) return WriteTable{};

  // 1. Ask the begin which layer it starts from: none for an empty start, or a layer, null when its link brings
  // nothing.
  std::optional<SdfLayerHandle> start;
  runner_.Call(beginIndex, [&](const TreeInputReader& inputs) {
    start = role.startsFrom(NodeContext(begin, inputs, runner_.CacheOf(beginIndex), diagnostics_, baseDirectory_));
  });
  if (!start) return WriteTable{};
  if (!*start) return std::nullopt;
  const SdfLayerHandle& source = *start;

  // 2. Copy it into the scratch layer, anchoring each relative asset path to the source's file (layer_copies.h). The
  // table maps each anchored path to the path as authored, so Write can make it relative again.
  WriteTable table;
  runner_.Call(beginIndex, [&](const TreeInputReader&) { table = CopyLayer(source, scratch); });

  // 3. A source that is another zone's layer is anonymous, so the copy anchors nothing: that zone already anchored
  // its paths when it copied its own Template, and recorded them in its write table, kept in its begin's cache since
  // its task ran first. Those entries carry over, or Write would leave the copied paths absolute.
  const auto zone = zoneOfLayer_.find(source->GetIdentifier());
  if (zone != zoneOfLayer_.end()) {
    const auto& sourceTable = runner_.CacheOf(zones_[zone->second].begin).Get<WriteTable>("writeTable");
    table.insert(sourceTable.begin(), sourceTable.end());
  }
  return table;
}

}  // namespace proscenium
