#include "tree_cook.h"

#include <pxr/base/tf/errorMark.h>
#include <pxr/usd/sdf/layer.h>

#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <variant>
#include <vector>

#include "composition_errors.h"
#include "node_graph.h"
#include "node_runner.h"
#include "nodes/node_registry.h"
#include "shared_files.h"
#include "stage_checks.h"
#include "task_graph.h"
#include "tree_reading.h"
#include "zone_chains.h"
#include "zone_cook.h"
#include "zone_state.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// One cook as it runs, the scheduler: the value nodes, then the checks before any task, then each task.
class CookPass {
 public:
  // activeViewer is the index of the one Viewer that runs; nothing for none. orphanedCopies are the Viewer copies kept
  // in the zone state of a begin gone from the tree, by the node each was made at.
  CookPass(const TreeNodes& tree, const NodeGraph& graph, const std::vector<Zone>& zones,
           const std::string& baseDirectory, NodeCaches& caches, CookDiagnostics& diagnostics, CookResult& result,
           std::optional<std::size_t> activeViewer, std::map<std::string, ViewerCopy> orphanedCopies)
      : tree_(tree),
        zones_(zones),
        baseDirectory_(baseDirectory),
        diagnostics_(diagnostics),
        result_(result),
        runner_(tree, graph, baseDirectory, caches, diagnostics),
        activeViewer_(activeViewer),
        onChain_(tree.nodes.size(), false),
        viewed_(tree.nodes.size(), false),
        zoneCook_(runner_, zones, held_, viewed_, result, compositionErrors_) {
    for (const Zone& zone : zones_) {
      for (const std::size_t node : zone.chain) onChain_[node] = true;
    }
    FindViewedNodes();
    DropUnviewed();
    KeepViewedCopies(std::move(orphanedCopies));
  }

  // The value nodes, and the value outputs and checks of each chain node on a chain, each computed once, in the node
  // graph's order, so each value is ready before any task uses it. A chain node's are computed from its inputs alone
  // (node_roles.h), so one zone's Create Prim gives its Prim to a node in another zone, whichever task runs first. What
  // it reports is held until its zone's chain reaches it, with its links, since a Layer link's task hasn't run yet: a
  // node the chain stops before reports nothing, as it doesn't run. A chain node on no chain gives nothing out: it
  // authors nothing for its Prim to name.
  void ComputeValues() {
    for (const std::size_t index : runner_.Graph().Order()) {
      const TreeNode& node = tree_.nodes[index];
      if (!node.runnable || node.muted) continue;
      if (const auto* role = std::get_if<ValueRole>(&node.registration->behavior)) {
        runner_.Run(index, [&](const TreeInputReader& inputs) {
          runner_.OutputsOf(index) =
              role->compute(ValueContext(node, inputs, runner_.CacheOf(index), diagnostics_, baseDirectory_));
        });
      } else if (const auto* authoring = std::get_if<AuthoringRole>(&node.registration->behavior);
                 authoring != nullptr && (authoring->outputs != nullptr || authoring->check != nullptr) &&
                 onChain_[index]) {
        // Its check hook, which checks its inputs against USD API its author function can't call, is held with them.
        const TreeInputReader inputs = runner_.InputsOf(index);
        const ValueContext context(node, inputs, runner_.CacheOf(index), held_, baseDirectory_);
        const TfErrorMark mark;
        if (authoring->outputs != nullptr) runner_.OutputsOf(index) = authoring->outputs(context);
        if (authoring->check != nullptr) authoring->check(context);
        ReportTfErrors(mark, node, held_);
      }
    }
  }

  // Each zone's layer, made before any task runs and kept in its begin's cache.
  void MakeZoneLayers() { zoneCook_.MakeZoneLayers(); }

  // The files zones save to, from their begins, and the files tasks read, such as a Layer from File's, each before any
  // task runs. A file that two zones save to, or that a zone saves to and a task reads, is an error on each of those
  // nodes: a zone's file is its output alone (docs/phase3/node-tree.md "Writing"). So a zone whose Template is its own
  // file is an error, rather than a cycle through the file. The error stops a zone, and a task that reads the file
  // doesn't run.
  void CheckFiles() {
    std::vector<FileUse> uses;

    // The files zones save to, from each runnable, unmuted begin's file hook, kept for the zone's authoring, which
    // anchors typed asset paths to it. A problem the hook reports, such as a // path with no base directory, is the
    // begin's error, which stops its zone.
    for (std::size_t zoneIndex = 0; zoneIndex < zones_.size(); ++zoneIndex) {
      const std::size_t beginIndex = zones_[zoneIndex].begin;
      const TreeNode& begin = tree_.nodes[beginIndex];
      const auto* role = std::get_if<ZoneRole>(&begin.registration->behavior);
      if (!begin.runnable || begin.muted || role == nullptr || role->file == nullptr) continue;
      runner_.Call(beginIndex, [&](const TreeInputReader& inputs) {
        const NodeFile file =
            role->file(NodeContext(begin, inputs, runner_.CacheOf(beginIndex), diagnostics_, baseDirectory_));
        zoneCook_.SetZoneFile(zoneIndex, file.identifier);
        uses.push_back({beginIndex, file, true});
      });
    }

    // The files tasks read, from each runnable, unmuted task's file hook (a Layer from File's). The task's run expands
    // the same path and reports the same problems with it, so what the hook reports here is discarded, Tf errors too,
    // rather than reported twice.
    for (std::size_t index = 0; index < tree_.nodes.size(); ++index) {
      const TreeNode& node = tree_.nodes[index];
      const auto* role = node.registration != nullptr ? std::get_if<TaskRole>(&node.registration->behavior) : nullptr;
      if (!node.runnable || node.muted || role == nullptr || role->file == nullptr) continue;
      const TreeInputReader inputs = runner_.InputsOf(index);
      CookDiagnostics discarded;  // the node's run reports the same problems
      const TfErrorMark mark;
      uses.push_back(
          {index, role->file(NodeContext(node, inputs, runner_.CacheOf(index), discarded, baseDirectory_)), false});
      mark.Clear();
    }

    ReportSharedFiles(tree_, uses, diagnostics_);
  }

  // After every task: the composition errors of each stage the cook composed, each Stage Output's and the active
  // Viewer's, on the nodes that authored their arcs, and verification against each Stage Output's stage
  // (stage_checks.h).
  void CheckStages() {
    proscenium::CheckStages(result_.stageOutputs, result_.viewerStage, zoneCook_.Layers(), compositionErrors_,
                            diagnostics_);
  }

  void RunTask(const Task& task) {
    if (task.zone) {
      zoneCook_.CookZone(*task.zone);
      return;
    }
    const std::size_t index = task.nodes.front();
    const TreeNode& node = tree_.nodes[index];
    if (!node.runnable || node.muted || diagnostics_.HasError(node.id)) return;
    // A Viewer other than the active one doesn't run, so it composes no stage and warns of none of its links.
    if (node.typeName == kViewerType && index != activeViewer_) return;
    runner_.Run(index, [&](const TreeInputReader& inputs) {
      TaskContext context(node, inputs, runner_.CacheOf(index), diagnostics_, baseDirectory_, runner_.OutputsOf(index),
                          result_.stageOutputs, result_.viewerStage, zoneCook_.Layers());
      std::get<TaskRole>(node.registration->behavior).run(context);
    });
  }

 private:
  // Marks the begin or chain node whose Editable Layer the active Viewer is linked to, partway down its chain: a link
  // from it into an input that isn't a chain's, traced back through muted nodes, which pass their Editable Layer
  // through. No other Viewer runs, so no other node is copied for one.
  void FindViewedNodes() {
    if (!activeViewer_) return;
    const TreeNode& viewer = tree_.nodes[*activeViewer_];
    // A Viewer that won't run, as RunTask decides, needs no copy.
    if (!viewer.runnable || viewer.muted || diagnostics_.HasError(viewer.id)) return;
    viewerRuns_ = true;
    for (const auto& [input, links] : viewer.links) {
      // Only an input that takes an Editable Layer views a chain; a link on any other has its own error.
      const AttributeDefinition* attribute = viewer.definition->FindAttribute(input);
      if (attribute == nullptr || !attribute->takesEditableLayer) continue;
      for (const NodeLink& link : links) {
        for (const OutputRef& origin : runner_.Graph().LinkOrigins(link)) {
          const TreeNode& source = tree_.nodes[origin.node];
          const AttributeDefinition* output =
              source.definition != nullptr ? source.definition->EditableLayer(AttributeRole::kOutput) : nullptr;
          if (output != nullptr && output->attributeName == origin.attributeName) viewed_[origin.node] = true;
        }
      }
    }
  }

  // Drops what only a Viewer that won't be shown holds, so switching Viewers keeps one Viewer's stage alive, not every
  // Viewer's that was ever active: the cache, with its composed stage, of each Viewer but the active one when it runs,
  // and the copy made at each node the active Viewer isn't linked to (KeepViewedCopies). Switching back composes the
  // stage again.
  void DropUnviewed() {
    for (std::size_t index = 0; index < tree_.nodes.size(); ++index) {
      const TreeNode& node = tree_.nodes[index];
      if (node.typeName == kViewerType && !(viewerRuns_ && index == activeViewer_))
        runner_.CacheOf(index) = NodeCache();
    }
  }

  // Keeps each Viewer copy whose node the active Viewer is still linked to, and that still has the type it was made at,
  // in the state of the zone the node is in now, whether or not that zone's task runs this cook, so the copy's layer
  // keeps its identifier while the node stays viewed, however the tree's zones change; a node in no zone leaves its
  // copy where it was. Every other copy is dropped, with its layer.
  void KeepViewedCopies(std::map<std::string, ViewerCopy> orphaned) {
    std::map<std::string, std::size_t> indexOf;  // by node ID
    for (std::size_t index = 0; index < tree_.nodes.size(); ++index) indexOf[tree_.nodes[index].id] = index;
    std::vector<std::optional<std::size_t>> beginOf(tree_.nodes.size());  // by node index: its zone's begin
    for (const Zone& zone : zones_) {
      beginOf[zone.begin] = zone.begin;
      for (const std::size_t node : zone.chain) beginOf[node] = zone.begin;
    }

    // 1. Take every copy out of the zone states that hold one, each with the begin whose state held it.
    struct HeldCopy {
      std::optional<std::size_t> holder;  // nothing for an orphaned copy
      std::string nodeId;
      ViewerCopy copy;
    };
    std::vector<HeldCopy> held;
    held.reserve(orphaned.size());
    for (auto& [nodeId, copy] : orphaned) held.push_back({std::nullopt, nodeId, std::move(copy)});
    for (std::size_t index = 0; index < tree_.nodes.size(); ++index) {
      auto* state = runner_.CacheOf(index).Find<ZoneState>(kZoneStateKey);
      if (state == nullptr) continue;
      for (auto& [nodeId, copy] : state->viewerCopies) held.push_back({index, nodeId, std::move(copy)});
      state->viewerCopies.clear();
    }

    // 2. Put back each one still viewed, in its node's zone's state.
    for (HeldCopy& entry : held) {
      const auto found = indexOf.find(entry.nodeId);
      if (found == indexOf.end()) continue;
      const std::size_t node = found->second;
      if (!viewed_[node] || tree_.nodes[node].typeName != entry.copy.nodeType) continue;
      const std::optional<std::size_t> holder = beginOf[node] ? beginOf[node] : entry.holder;
      if (!holder) continue;
      runner_.CacheOf(*holder).Get<ZoneState>(kZoneStateKey).viewerCopies[entry.nodeId] = std::move(entry.copy);
    }
  }

  const TreeNodes& tree_;
  const std::vector<Zone>& zones_;
  const std::string& baseDirectory_;
  CookDiagnostics& diagnostics_;
  CookDiagnostics held_;  // what each chain node's value outputs reported, until its chain reaches it (ComputeValues)
  CookResult& result_;
  NodeRunner runner_;
  std::optional<std::size_t> activeViewer_;    // the index of the one Viewer that runs
  bool viewerRuns_ = false;                    // whether the active Viewer runs this cook (FindViewedNodes)
  std::vector<bool> onChain_;                  // by node index: a node on a zone's chain, its end excluded
  std::vector<bool> viewed_;                   // by node index: a begin or chain node the active Viewer is linked to
  CompositionErrorReports compositionErrors_;  // each reported once, from a zone's stage or one CheckStages reads
  ZoneCook zoneCook_;
};

}  // namespace

TreeCook::TreeCook(UsdStageRefPtr treeStage, std::string baseDirectory,
                   std::shared_ptr<const NodeDefinitions> definitions)
    : treeStage_(std::move(treeStage)), baseDirectory_(std::move(baseDirectory)), definitions_(std::move(definitions)) {
  if (!treeStage_) throw std::invalid_argument("TreeCook needs the tree's stage");
  if (!definitions_) throw std::invalid_argument("TreeCook needs the node definitions");
}

CookResult TreeCook::Cook(const std::string& activeViewer) {
  CookDiagnostics diagnostics;
  TreeNodes tree = ReadTree(treeStage_->GetRootLayer(), *definitions_, diagnostics);

  // The active Viewer is one of the tree's Viewers, by node ID. One the tree doesn't hold, such as a Viewer the editor
  // deleted or retyped since, warns, and the cook goes on with none, so the Stage Outputs still get their stages. A
  // tree the cook can't read holds no nodes, so it names no Viewer either.
  std::optional<std::size_t> viewer;
  if (!activeViewer.empty()) {
    for (std::size_t index = 0; index < tree.nodes.size(); ++index) {
      if (tree.nodes[index].id == activeViewer && tree.nodes[index].typeName == kViewerType) viewer = index;
    }
    if (!viewer) {
      diagnostics.AddTree(
          Severity::kWarning, DiagnosticCode::kUnknownViewer,
          "the active Viewer \"" + activeViewer + "\" is no Viewer of the tree, so no Viewer is cooked");
    }
  }
  const NodeGraph graph(tree, diagnostics);
  const std::vector<Zone> zones = FindZones(tree, diagnostics);
  const std::vector<Task> tasks = OrderTasks(tree, graph, zones, diagnostics);

  // Every node of the tree keeps its cache, whether or not it runs this cook; a node gone from the tree drops its, but
  // for the Viewer copies its zone's state kept, which a node still viewed keeps (CookPass::KeepViewedCopies).
  NodeCaches caches;
  for (const TreeNode& node : tree.nodes) {
    const std::pair<std::string, TfToken> key{node.id, node.typeName};
    caches[key] = std::move(caches_[key]);
  }
  std::map<std::string, ViewerCopy> orphanedCopies;
  for (auto& [key, cache] : caches_) {
    if (caches.count(key) != 0) continue;
    if (auto* state = cache.Find<ZoneState>(kZoneStateKey)) orphanedCopies.merge(state->viewerCopies);
  }

  // The scheduler: the value nodes first, then every task, serially, upstream first, so each reads its upstream
  // tasks' committed results. A muted node doesn't run: its consumers read through it (NodeGraph::Sources).
  CookResult result;
  CookPass pass(tree, graph, zones, baseDirectory_, caches, diagnostics, result, viewer, std::move(orphanedCopies));
  pass.ComputeValues();
  pass.MakeZoneLayers();
  pass.CheckFiles();
  for (const Task& task : tasks) pass.RunTask(task);
  pass.CheckStages();
  caches_ = std::move(caches);

  result.treeDiagnostics = std::move(diagnostics.tree);
  for (auto& [nodeId, nodeDiagnostics] : diagnostics.byNode) {
    result.nodeReports[nodeId].diagnostics = std::move(nodeDiagnostics);
  }
  return result;
}

}  // namespace proscenium
