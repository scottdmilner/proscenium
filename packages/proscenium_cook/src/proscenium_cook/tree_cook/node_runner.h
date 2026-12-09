// Runs the nodes of one cook: each node's inputs, cache, and committed outputs, the call of its function with its Tf
// errors reported as its own, and the warning for each of its links that brings nothing. The cook's scheduler
// (tree_cook.cpp) and its zones' tasks (zone_cook.h) run every node through it.
#pragma once

#include <pxr/base/tf/errorMark.h>
#include <pxr/base/tf/token.h>
#include <pxr/pxr.h>

#include <cstddef>
#include <map>
#include <string>
#include <utility>
#include <vector>

#include "cook_diagnostics.h"
#include "node_contexts.h"
#include "node_graph.h"
#include "node_roles.h"
#include "tree_reading.h"

namespace proscenium {

// The nodes' caches, by node ID and type name.
using NodeCaches = std::map<std::pair<std::string, PXR_NS::TfToken>, NodeCache>;

// Warns on node that its input gets nothing from source, which failed, can't run, or is muted.
void WarnNothingFrom(const TreeNode& node, const PXR_NS::TfToken& input, const TreeNode& source,
                     CookDiagnostics& diagnostics);

// Reports each Tf error posted since mark as a USD error on the node, and clears them, so an error a node raises
// becomes its diagnostic rather than an exception that would discard the whole cook.
void ReportTfErrors(const PXR_NS::TfErrorMark& mark, const TreeNode& node, CookDiagnostics& diagnostics);

class NodeRunner {
 public:
  // baseDirectory is the cook's, for // paths. Each outlives the runner.
  NodeRunner(const TreeNodes& tree, const NodeGraph& graph, const std::string& baseDirectory, NodeCaches& caches,
             CookDiagnostics& diagnostics);
  ~NodeRunner() = default;
  // Its lookup of a committed output holds the runner's own address.
  NodeRunner(const NodeRunner&) = delete;
  NodeRunner& operator=(const NodeRunner&) = delete;
  NodeRunner(NodeRunner&&) = delete;
  NodeRunner& operator=(NodeRunner&&) = delete;

  [[nodiscard]] const TreeNodes& Tree() const { return tree_; }
  [[nodiscard]] const NodeGraph& Graph() const { return graph_; }
  [[nodiscard]] const std::string& BaseDirectory() const { return baseDirectory_; }
  [[nodiscard]] CookDiagnostics& Diagnostics() const { return diagnostics_; }

  // The cache of the node at index, kept between cooks while the node keeps its ID and type.
  [[nodiscard]] NodeCache& CacheOf(std::size_t index);

  // The outputs the node at index has committed this cook.
  [[nodiscard]] NodeOutputs& OutputsOf(std::size_t index) { return outputs_[index]; }

  // The inputs of the node at index, each linked one read from the output its link traces back to.
  [[nodiscard]] TreeInputReader InputsOf(std::size_t index) const { return {tree_, graph_, index, valueOf_}; }

  // Runs a node: warns of its links that bring nothing, then calls it (Call).
  template <class Body>
  void Run(std::size_t index, const Body& run) {
    static_cast<void>(ReportLinksBringingNothing(index));
    Call(index, run);
  }

  // Calls run with the node's inputs, reporting the Tf errors it raises as the node's own.
  template <class Body>
  void Call(std::size_t index, const Body& run) {
    const TreeInputReader inputs = InputsOf(index);
    const PXR_NS::TfErrorMark mark;
    run(inputs);
    ReportTfErrors(mark, tree_.nodes[index], diagnostics_);
  }

  // Warns once for each node whose output one of this node's links traces back to but that brings nothing: it failed,
  // can't run, or is muted with nothing to pass through (docs/plans/cook-module.md "Order and results"). The warning
  // names that node, whose own diagnostic says why, and the first input it fails to reach. A task node still runs,
  // without those values, and a node of a zone's chain stops it, since its edit would be missing. An Editable Layer
  // link is its chain's, which its zone's task follows instead. Returns whether every link brings its value.
  [[nodiscard]] bool ReportLinksBringingNothing(std::size_t index);

 private:
  const TreeNodes& tree_;
  const NodeGraph& graph_;
  const std::string& baseDirectory_;
  NodeCaches& caches_;
  CookDiagnostics& diagnostics_;
  std::vector<NodeOutputs> outputs_;  // each node's committed outputs this cook, by node index
  TreeInputReader::OutputValues valueOf_;
};

}  // namespace proscenium
