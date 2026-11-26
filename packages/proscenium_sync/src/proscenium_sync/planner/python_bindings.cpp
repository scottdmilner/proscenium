// The planner's Python module, proscenium_sync.planner._planner. It links only Blender's usd_ms.
//
// Each entry point translates errors as python_error_translation.h describes. Paths reach Python as strings, as the
// records store them.
#include <pxr/base/tf/diagnostic.h>
#include <pxr/base/tf/pyLock.h>
#include <pxr/pxr.h>

#include <algorithm>
#include <memory>
#include <optional>
#include <pxr/external/boost/python.hpp>
#include <pxr/external/boost/python/stl_iterator.hpp>
#include <stdexcept>
#include <string>
#include <vector>

#include "batch_groups.h"
#include "correspondence.h"
#include "plan.h"
#include "plan_diff.h"
#include "plan_view.h"
#include "python_error_translation.h"
#include "scene_index_chain.h"
#include "snapshot.h"
#include "stage_handle.h"
#include "translators/translator_bindings.h"
#include "translators/translators.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace bp = pxr_boost::python;

namespace proscenium {
namespace {

// Python's handle on the immutable snapshot, which it keeps alive; plan_view.h has the plan's.
struct SnapshotView {
  SnapshotPtr data;
};

// The OpenUSD release the module was compiled against, comparable with the host's pxr.Usd.GetVersion().
bp::tuple UsdVersion() { return bp::make_tuple(PXR_MAJOR_VERSION, PXR_MINOR_VERSION, PXR_PATCH_VERSION); }

// For tests of error translation only: posts a Tf runtime error, which the entry point raises, and then, if asked,
// throws a C++ exception, which joins it.
void PostTfError(const std::string& message, bool thenThrow) {
  Guarded([&] {
    TF_RUNTIME_ERROR("%s", message.c_str());
    if (thenThrow) throw std::runtime_error("Thrown after the Tf error");
  });
}

// The stage, or None once it has expired.
bp::object StageOrNone(const UsdStagePtr& stage) { return stage ? bp::object(stage) : bp::object(); }

template <class T>
bp::tuple ToTuple(const std::vector<T>& values) {
  bp::list items;
  for (const T& value : values) items.append(value);
  return bp::tuple(items);
}

bp::tuple PathStrings(const SdfPathVector& paths) {
  bp::list items;
  for (const SdfPath& path : paths) items.append(path.GetString());
  return bp::tuple(items);
}

// Building the chain reads the stage, so it can post Tf errors.
std::shared_ptr<SceneIndexChain> NewSceneIndexChain(const UsdStagePtr& stage) {
  return Guarded([&] { return std::make_shared<SceneIndexChain>(stage); });
}

SnapshotView Capture(SceneIndexChain& chain, const UsdTimeCode& time) {
  return Guarded([&] {
    TF_PY_ALLOW_THREADS_IN_SCOPE();
    return SnapshotView{chain.Capture(time)};
  });
}

// Each purpose name in an iterable of strings.
TfTokenVector Tokens(const bp::object& names) {
  TfTokenVector tokens;
  for (bp::stl_input_iterator<std::string> name(names), end; name != end; ++name) tokens.emplace_back(*name);
  return tokens;
}

bp::tuple TokenStrings(const TfTokenVector& tokens) {
  bp::list items;
  for (const TfToken& token : tokens) items.append(token.GetString());
  return bp::tuple(items);
}

std::shared_ptr<PlanSettings> NewPlanSettings(const bp::object& viewport, const bp::object& render, bool conversion) {
  TfTokenVector viewportPurposes = Tokens(viewport);
  TfTokenVector renderPurposes = Tokens(render);
  return Guarded([&] { return std::make_shared<PlanSettings>(viewportPurposes, renderPurposes, conversion); });
}

// The elements at the given positions, in that order, so a caller converts only those it reads. Throws
// std::out_of_range for a position negative or past the end.
template <class T>
bp::tuple ElementsAt(const std::vector<T>& elements, const bp::object& indices) {
  bp::list items;
  ForEachPosition(indices, elements.size(), [&](std::size_t index) { items.append(elements[index]); });
  return bp::tuple(items);
}

// Each translator's name, by its index in the copy table.
bp::tuple TranslatorNames() {
  bp::list names;
  for (const Translator translator : kTranslators) names.append(TranslatorName(translator));
  return bp::tuple(names);
}

// Each copy's local bounds, as its content gives them, a tuple of six floats or an empty one for none. Throws
// std::out_of_range for a copy negative or past the end.
bp::tuple LocalBoundsAt(const PlanView& plan, const bp::object& indices) {
  const Plan& p = *plan.data;
  bp::list items;
  ForEachPosition(indices, p.copyContentIndices.size(), [&](std::size_t copy) {
    const LocalBounds bounds = ContentBounds(*p.contents, CopyTranslator(p, copy), p.copyContentIndices[copy]);
    bp::list values;
    if (bounds.present)
      for (const float value : bounds.values) values.append(value);
    items.append(bp::tuple(values));
  });
  return bp::tuple(items);
}

// Each copy's content key, which copies share content by; empty for a content no copy shares. Throws
// std::out_of_range for a copy negative or past the end.
bp::tuple ContentKeysAt(const PlanView& plan, const bp::object& indices) {
  const Plan& p = *plan.data;
  bp::list items;
  ForEachPosition(indices, p.copyContentIndices.size(), [&](std::size_t copy) {
    items.append(ContentKey(*p.contents, CopyTranslator(p, copy), p.copyContentIndices[copy]));
  });
  return bp::tuple(items);
}

// The plan's batch groups, which Python reads as plain values and Vt buffers.
bp::tuple PlanBatchGroups(const PlanView& plan, std::size_t minimum) {
  const BatchGroups grouped = Guarded([&] {
    TF_PY_ALLOW_THREADS_IN_SCOPE();
    return GroupForBatches(*plan.data, minimum);
  });
  return bp::make_tuple(ToTuple(grouped.groups), grouped.unbatchedCopyIndices);
}

PlanDiff DiffPlanViews(const PlanView& previous, const PlanView& plan) {
  return Guarded([&] {
    TF_PY_ALLOW_THREADS_IN_SCOPE();
    return DiffPlans(*previous.data, *plan.data);
  });
}

PlanView MakePlan(const SnapshotView& snapshot, const PlanSettings& settings, const PlanningContext& context) {
  return Guarded([&] {
    TF_PY_ALLOW_THREADS_IN_SCOPE();
    return PlanView{BuildPlan(*snapshot.data, settings, context)};
  });
}

// EXCEPTION to the rule against test-only API (with the user, 2026-11-06); see HydraComposedWorlds in plan.h.
bp::dict HydraComposedWorldsDict(const SnapshotView& snapshot) {
  const auto worlds = Guarded([&] { return HydraComposedWorlds(*snapshot.data); });
  bp::dict result;
  for (const auto& [source, world] : worlds) result[source.GetString()] = world;
  return result;
}

void WrapPlan() {
  bp::class_<Diagnostic>("Diagnostic", bp::no_init)
      .add_property(
          "code", +[](const Diagnostic& d) { return DiagnosticCodeName(d.code); })
      .add_property(
          "source_path", +[](const Diagnostic& d) { return d.sourcePath.GetString(); })
      .add_property(
          "message", +[](const Diagnostic& d) { return d.message; })
      .add_property(
          "property_path", +[](const Diagnostic& d) { return d.propertyPath.GetString(); })
      .add_property(
          "asset_identifier", +[](const Diagnostic& d) { return d.assetIdentifier; })
      .add_property("fallback_description", +[](const Diagnostic& d) { return d.fallbackDescription; });
  bp::def(
      "diagnostic_codes", +[] {
        bp::list names;
        for (const DiagnosticCode code : kDiagnosticCodes) names.append(DiagnosticCodeName(code));
        return bp::tuple(names);
      });
  bp::class_<PlanSettings, std::shared_ptr<PlanSettings>>("PlanSettings", bp::no_init)
      .def("__init__", bp::make_constructor(&NewPlanSettings, bp::default_call_policies(),
                                            (bp::arg("viewport_purposes"), bp::arg("render_purposes"),
                                             bp::arg("coordinate_conversion") = false)))
      .add_property(
          "viewport_purposes", +[](const PlanSettings& s) { return TokenStrings(s.viewportPurposes); })
      .add_property(
          "render_purposes", +[](const PlanSettings& s) { return TokenStrings(s.renderPurposes); })
      .add_property("coordinate_conversion", +[](const PlanSettings& s) { return s.coordinateConversion; });
  bp::class_<PlanningContext>("PlanningContext",
                              bp::init<double, int>((bp::arg("unit_scale"), bp::arg("representation_version"))))
      .add_property(
          "unit_scale", +[](const PlanningContext& c) { return c.unitScale; })
      .add_property("representation_version", +[](const PlanningContext& c) { return c.representationVersion; });
  bp::class_<PlannedResource>("PlannedResource", bp::no_init)
      .add_property(
          "role", +[](const PlannedResource& r) { return RoleName(r.role); })
      .add_property(
          "source_entity_path", +[](const PlannedResource& r) { return r.sourceEntityPath.GetString(); })
      .add_property(
          "object_index_in_copy", +[](const PlannedResource& r) { return r.objectIndexInCopy; })
      .add_property(
          "source_entity_paths", +[](const PlannedResource& r) { return PathStrings(r.sourceEntityPaths); })
      .add_property(
          "dependency_resource_indices",
          +[](const PlannedResource& r) { return ToTuple(r.dependencyResourceIndices); });
  bp::class_<CorrespondenceEntry>("CorrespondenceEntry", bp::no_init)
      .add_property(
          "object_resource_index", +[](const CorrespondenceEntry& e) { return e.objectResourceIndex; })
      .add_property(
          "source_path", +[](const CorrespondenceEntry& e) { return e.sourcePath.GetString(); })
      .add_property("instance_context", +[](const CorrespondenceEntry& e) { return PathStrings(e.instanceContext); });
  bp::class_<BatchGroup>("BatchGroup", bp::no_init)
      .add_property(
          "translator_index", +[](const BatchGroup& g) { return g.translatorIndex; })
      .add_property(
          "content_index", +[](const BatchGroup& g) { return g.contentIndex; })
      .add_property(
          "visible_in_viewport", +[](const BatchGroup& g) { return g.visibleInViewport; })
      .add_property(
          "visible_in_render", +[](const BatchGroup& g) { return g.visibleInRender; })
      .add_property(
          "coincident_copy_index", +[](const BatchGroup& g) { return g.coincidentCopyIndex; })
      .add_property("copy_indices", +[](const BatchGroup& g) { return g.copyIndices; });
  bp::class_<PlanView> plan("Plan", bp::no_init);
  WrapTranslatorContents(plan);
  plan.def("batch_groups", &PlanBatchGroups, bp::arg("minimum"))
      .def(
          "resources_at", +[](const PlanView& p, const bp::object& i) { return ElementsAt(p.data->resources, i); },
          bp::arg("resource_indices"))
      .def("local_bounds_at", &LocalBoundsAt, bp::arg("copy_indices"))
      .def("content_keys_at", &ContentKeysAt, bp::arg("copy_indices"))
      .add_property(
          "time_code", +[](const PlanView& p) { return p.data->timeCode; })
      .add_property(
          "context", +[](const PlanView& p) { return p.data->context; })
      .add_property(
          "resources", +[](const PlanView& p) { return ToTuple(p.data->resources); })
      .add_property(
          "correspondence", +[](const PlanView& p) { return ToTuple(p.data->correspondence); })
      .add_property(
          "copy_count", +[](const PlanView& p) { return p.data->copyObjectResourceIndices.size(); })
      .add_property(
          "copy_world_matrices", +[](const PlanView& p) { return p.data->copyWorldMatrices; })
      .add_property(
          "copy_object_resource_indices", +[](const PlanView& p) { return p.data->copyObjectResourceIndices; })
      .add_property(
          "copy_bounds_mesh_resource_indices", +[](const PlanView& p) { return p.data->copyBoundsMeshResourceIndices; })
      .add_property(
          "copy_shear_parent_resource_indices",
          +[](const PlanView& p) { return p.data->copyShearParentResourceIndices; })
      .add_property(
          "translator_names", +[](const PlanView&) { return TranslatorNames(); })
      .add_property(
          "copy_translator_indices", +[](const PlanView& p) { return p.data->copyTranslatorIndices; })
      .add_property(
          "copy_content_indices", +[](const PlanView& p) { return p.data->copyContentIndices; })
      .add_property(
          "copy_visible_in_viewport", +[](const PlanView& p) { return p.data->copyVisibleInViewport; })
      .add_property(
          "copy_visible_in_render", +[](const PlanView& p) { return p.data->copyVisibleInRender; })
      .add_property(
          "copy_shear_split_indices", +[](const PlanView& p) { return p.data->copyShearSplitIndices; })
      .add_property(
          "shear_parent_world_matrices", +[](const PlanView& p) { return p.data->shearParentWorldMatrices; })
      .add_property(
          "shear_object_basis_matrices", +[](const PlanView& p) { return p.data->shearObjectBasisMatrices; })
      .add_property("diagnostics", +[](const PlanView& p) { return ToTuple(p.data->diagnostics); });
  bp::def("plan", &MakePlan, (bp::arg("snapshot"), bp::arg("settings"), bp::arg("context")));
  bp::class_<PlanDiff>("PlanDiff", bp::no_init)
      .add_property(
          "previous_copy_indices", +[](const PlanDiff& d) { return d.previousCopyIndices; })
      .add_property(
          "rebuilt_copy_indices", +[](const PlanDiff& d) { return d.rebuiltCopyIndices; })
      .add_property(
          "moved_copy_indices", +[](const PlanDiff& d) { return d.movedCopyIndices; })
      .add_property(
          "bounds_changed_copy_indices", +[](const PlanDiff& d) { return d.boundsChangedCopyIndices; })
      .add_property(
          "participation_changed_copy_indices", +[](const PlanDiff& d) { return d.participationChangedCopyIndices; })
      .add_property("removed_previous_copy_indices", +[](const PlanDiff& d) { return d.removedPreviousCopyIndices; });
  bp::def("diff_plans", &DiffPlanViews, (bp::arg("previous"), bp::arg("plan")));
  bp::def("_hydra_composed_worlds", &HydraComposedWorldsDict, bp::arg("snapshot"));
}

// Each path in an iterable of strings; a string that isn't a path is the empty path.
SdfPathVector Paths(const bp::object& strings) {
  SdfPathVector paths;
  for (bp::stl_input_iterator<std::string> path(strings), end; path != end; ++path) paths.emplace_back(*path);
  return paths;
}

// Python's display elements, from parallel iterables: source paths, instance contexts (each None or an iterable of
// paths), and viewport participation.
std::shared_ptr<Correspondence> NewCorrespondence(const UsdStagePtr& stage, const bp::object& sourcePaths,
                                                  const bp::object& instanceContexts,
                                                  const bp::object& visibleInViewport) {
  std::vector<DisplayElement> elements;
  for (bp::stl_input_iterator<std::string> path(sourcePaths), end; path != end; ++path)
    elements.push_back({SdfPath(*path), std::nullopt, false});
  std::size_t i = 0;
  for (bp::stl_input_iterator<bp::object> context(instanceContexts), end; context != end; ++context, ++i)
    if (const bp::object paths = *context; i < elements.size() && !paths.is_none())
      elements[i].instanceContext = Paths(paths);
  const std::size_t contextCount = i;
  i = 0;
  for (bp::stl_input_iterator<bool> visible(visibleInViewport), end; visible != end; ++visible, ++i)
    if (i < elements.size()) elements[i].inViewport = *visible;
  if (contextCount != elements.size() || i != elements.size())
    throw std::invalid_argument("Source paths, instance contexts, and viewport participation differ in length");
  return Guarded([&] {
    TF_PY_ALLOW_THREADS_IN_SCOPE();
    return std::make_shared<Correspondence>(stage, std::move(elements));
  });
}

bp::object ResolvePick(const Correspondence& correspondence, std::size_t elementIndex, const bp::object&) {
  const std::optional<SourceEntity> entity = Guarded([&] {
    TF_PY_ALLOW_THREADS_IN_SCOPE();
    return correspondence.ResolvePick(elementIndex);
  });
  return entity ? bp::object(*entity) : bp::object();
}

VtBoolArray Displayed(const Correspondence& correspondence, const bp::object& paths) {
  const SdfPathVector sourcePaths = Paths(paths);
  return Guarded([&] {
    TF_PY_ALLOW_THREADS_IN_SCOPE();
    const std::vector<bool> displayed = correspondence.Displayed(sourcePaths);
    return VtBoolArray(displayed.begin(), displayed.end());
  });
}

VtIntArray HighlightTargets(const Correspondence& correspondence, const bp::object& targetPaths) {
  const SdfPathVector targets = Paths(targetPaths);
  return Guarded([&] {
    TF_PY_ALLOW_THREADS_IN_SCOPE();
    const std::vector<std::size_t> covered = correspondence.HighlightTargets(targets);
    VtIntArray indices(covered.size());
    std::transform(covered.begin(), covered.end(), indices.begin(),
                   [](std::size_t index) { return static_cast<int>(index); });
    return indices;
  });
}

// A selection level from Python: None for the prim level, or a kind's name.
std::optional<TfToken> Level(const bp::object& level) {
  if (level.is_none()) return std::nullopt;
  return TfToken(bp::extract<std::string>(level)());
}

bp::tuple SelectTargets(const Correspondence& correspondence, const bp::object& entityPaths, const bp::object& level) {
  const SdfPathVector paths = Paths(entityPaths);
  const std::optional<TfToken> kind = Level(level);
  return PathStrings(Guarded([&] {
    TF_PY_ALLOW_THREADS_IN_SCOPE();
    return correspondence.SelectTargets(paths, kind);
  }));
}

SourceSelection SelectionFromBlender(const Correspondence& correspondence, const bp::object& selectedElementIndices,
                                     const bp::object& activeElementIndex, const bp::object& level) {
  std::vector<std::size_t> selected;
  for (bp::stl_input_iterator<std::size_t> index(selectedElementIndices), end; index != end; ++index)
    selected.push_back(*index);
  std::optional<std::size_t> active;
  if (!activeElementIndex.is_none()) active = bp::extract<std::size_t>(activeElementIndex)();
  const std::optional<TfToken> kind = Level(level);
  return Guarded([&] {
    TF_PY_ALLOW_THREADS_IN_SCOPE();
    return correspondence.SelectionFromBlender(selected, active, kind);
  });
}

// The Python type SourceUnavailableError raises, a subclass of RuntimeError; set when the module registers.
PyObject* sourceUnavailableErrorType = nullptr;  // NOLINT(cppcoreguidelines-avoid-non-const-global-variables): set once

void WrapCorrespondence() {
  sourceUnavailableErrorType =
      PyErr_NewException("proscenium_sync.planner._planner.SourceUnavailableError", PyExc_RuntimeError, nullptr);
  bp::scope().attr("SourceUnavailableError") = bp::object(bp::handle<>(bp::borrowed(sourceUnavailableErrorType)));
  bp::register_exception_translator<SourceUnavailableError>(
      [](const SourceUnavailableError& error) { PyErr_SetString(sourceUnavailableErrorType, error.what()); });
  bp::class_<SourceEntity>("SourceEntity", bp::no_init)
      .add_property(
          "source_path", +[](const SourceEntity& e) { return e.sourcePath.GetString(); })
      .add_property(
          "instance_context", +[](const SourceEntity& e) { return PathStrings(e.instanceContext); })
      .add_property("floor", +[](const SourceEntity& e) { return Floor(e).GetString(); });
  bp::class_<SourceSelection>("SourceSelection", bp::no_init)
      .add_property(
          "target_paths", +[](const SourceSelection& s) { return PathStrings(s.targetPaths); })
      .add_property(
          "active_target_path", +[](const SourceSelection& s) {
            return s.activeTargetPath.IsEmpty() ? bp::object() : bp::object(s.activeTargetPath.GetString());
          });
  bp::class_<Correspondence, std::shared_ptr<Correspondence>, bp::noncopyable>("Correspondence", bp::no_init)
      .def("__init__", bp::make_constructor(&NewCorrespondence, bp::default_call_policies(),
                                            (bp::arg("stage"), bp::arg("source_paths"), bp::arg("instance_contexts"),
                                             bp::arg("visible_in_viewport"))))
      .def("resolve_pick", &ResolvePick, (bp::arg("element_index"), bp::arg("world_matrix")))
      .def("displayed", &Displayed, bp::arg("paths"))
      .def("highlight_targets", &HighlightTargets, bp::arg("target_paths"))
      .def("select_targets", &SelectTargets, (bp::arg("entity_paths"), bp::arg("level")))
      .def("selection_from_blender", &SelectionFromBlender,
           (bp::arg("selected_element_indices"), bp::arg("active_element_index"), bp::arg("level")))
      .add_property("element_count", &Correspondence::ElementCount);
}

}  // namespace
}  // namespace proscenium

PXR_BOOST_PYTHON_MODULE(_planner) {
  using namespace proscenium;
  bp::def("usd_version", &UsdVersion);
  bp::def("_post_tf_error", &PostTfError, (bp::arg("message"), bp::arg("then_throw") = false));
  bp::class_<StageHandle, bp::noncopyable>("StageHandle", bp::init<UsdStagePtr>())
      .def(
          "stage", +[](const StageHandle& h) { return StageOrNone(h.Stage()); })
      .def("release", &StageHandle::Release)
      .add_property("released", &StageHandle::Released);
  bp::class_<SceneIndexChain, std::shared_ptr<SceneIndexChain>, bp::noncopyable>("SceneIndexChain", bp::no_init)
      .def("__init__", bp::make_constructor(&NewSceneIndexChain))
      .def(
          "stage", +[](const SceneIndexChain& c) { return StageOrNone(c.Stage()); })
      .def("capture", &Capture, bp::arg("time_code"))
      .def("_drop_next_capture_notices", &SceneIndexChain::DropNextCaptureNotices)  // for tests of missed notices
      .def("release", &SceneIndexChain::Release)
      .add_property("released", &SceneIndexChain::Released);
  // Opaque: only planning reads a snapshot. How many prims a capture copied is for tests and measurements of
  // incremental capture only.
  bp::class_<SnapshotView>("Snapshot", bp::no_init)
      .add_property("_copied_prim_count", +[](const SnapshotView& s) { return s.data->copiedPrimCount; });
  WrapPlan();
  WrapCorrespondence();
}
