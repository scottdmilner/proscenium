#include "plan.h"

#include <pxr/base/gf/range3d.h>
#include <pxr/base/gf/rotation.h>
#include <pxr/base/gf/vec3d.h>
#include <pxr/base/gf/vec4d.h>
#include <pxr/imaging/hd/tokens.h>
#include <pxr/usd/usdGeom/imageable.h>
#include <pxr/usd/usdGeom/tokens.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

#include "instancing.h"
#include "snapshot_prim_reader.h"

PXR_NAMESPACE_USING_DIRECTIVE

namespace proscenium {
namespace {

// What the planner reads of a drawn copy of a gprim.
struct DrawnGprim {
  SdfPath source;                 // on the composed stage, never a Hydra path
  SdfPathVector instanceContext;  // native-instance roots, outermost first
  GfMatrix4d world{1.0};          // USD's row-vector convention
  const PrimRecord* prim;         // the Hydra prim it is a copy of
  const DrawnCopy* copy;          // the resolver's, which outlives it
  Translator translator;          // its prim's, chosen once per prim
  TfToken purpose;                // USD's name
  bool visible;                   // effectively, for its own purpose
  bool explicitGuide;             // a guide whose nearest guideVisibility opinion is visible
};

// A drawn gprim a destination shows, as the copy pipeline places it before its translator translates it.
struct PlacedCopy {
  std::size_t gprimIndex;  // in the plan's drawn gprims, which are in source order
  const DrawnGprim* gprim;
  GfMatrix4d world;  // corrected and affine
  bool sheared;
  bool inViewport;
  bool inRender;
};

// Whether every element of the matrix is finite, so Blender can place a copy by it.
bool Finite(const GfMatrix4d& matrix) {
  for (int row = 0; row < 4; ++row)
    for (int column = 0; column < 4; ++column)
      if (!std::isfinite(matrix.GetRow(row)[column])) return false;
  return true;
}

// The matrix's 16 elements appended to `values` in USD's row-major layout, which is Blender's column-major one: USD
// multiplies row vectors and Blender column vectors, so each holds the other's transpose.
void AppendWorld(const GfMatrix4d& world, VtFloatArray& values) {
  for (int row = 0; row < 4; ++row) {
    const GfVec4d elements = world.GetRow(row);
    for (std::size_t column = 0; column < GfVec4d::dimension; ++column)
      values.push_back(static_cast<float>(elements[column]));
  }
}

// The prim's purpose in USD's names: Hydra names USD's default geometry, and an unimaged prim can lack one.
TfToken UsdPurpose(const PrimRecord& prim) {
  return prim.purpose.IsEmpty() || prim.purpose == HdRenderTagTokens->geometry ? UsdGeomTokens->default_ : prim.purpose;
}

bool Includes(const TfTokenVector& purposes, const TfToken& purpose) {
  return std::find(purposes.begin(), purposes.end(), purpose) != purposes.end();
}

// The correction matrix C, which every world transform takes last: in USD's row vectors, the scale
// metersPerUnit / unitScale, then +90 degrees about X for a Y-up stage. That is transforms.md's C = R_upaxis @
// Scale(scale) in Blender's column vectors. The identity with conversion off.
GfMatrix4d CoordinateConversionMatrix(const Snapshot& snapshot, const PlanSettings& settings,
                                      const PlanningContext& context) {
  if (!settings.coordinateConversion) return GfMatrix4d(1.0);
  GfMatrix4d correction = GfMatrix4d().SetScale(snapshot.metersPerUnit / context.unitScale);
  if (snapshot.upAxis == UsdGeomTokens->y) correction *= GfMatrix4d().SetRotate(GfRotation(GfVec3d::XAxis(), 90.0));
  return correction;
}

// An affine matrix's last column.
GfVec4d AffineColumn() { return {0.0, 0.0, 0.0, 1.0}; }

// The matrix's affine part: a Blender object can't hold a projective column (XFORM-05).
GfMatrix4d WithoutProjectiveComponent(GfMatrix4d world) {
  world.SetColumn(3, AffineColumn());
  return world;
}

// The bridge's tolerance (object_display.py's SHEAR_TOLERANCE): a float32 matrix's rounding never reaches it.
constexpr double kShearTolerance = 1e-6;

// Whether the affine `world` shears: whether any two of its axes, USD's rows, aren't orthogonal.
bool Sheared(const GfMatrix4d& world) {
  const std::array<GfVec3d, 3> axes{GfVec3d(world.GetRow3(0)), GfVec3d(world.GetRow3(1)), GfVec3d(world.GetRow3(2))};
  for (const auto& [i, j] : {std::pair{0, 1}, std::pair{0, 2}, std::pair{1, 2}}) {
    const GfVec3d& a = axes.at(i);
    const GfVec3d& b = axes.at(j);
    if (std::abs(GfDot(a, b)) > kShearTolerance * a.GetLength() * b.GetLength()) return true;
  }
  return false;
}

// A sheared world transform as the shear parent's world transform and its object's basis, neither sheared, as the
// bridge's object_display.py splits it. GfMatrix4d::Factor gives world = r * s * r^T * u * t in USD's row vectors, r
// and u rotations: the object takes r, and its parent the scale s, then the rotation r^T * u, then the translation t. A
// reflection in either rotation moves into a negative scale.
std::pair<GfMatrix4d, GfMatrix4d> ShearSplit(const GfMatrix4d& world) {
  GfMatrix4d r(1.0);
  GfMatrix4d u(1.0);
  GfMatrix4d projection(1.0);
  GfVec3d scale(0.0);
  GfVec3d translation(0.0);
  // False for a singular matrix, whose zero scales Factor clamps, so the split is still exact to float precision.
  world.Factor(&r, &scale, &u, &translation, &projection);
  const GfMatrix4d negate = GfMatrix4d().SetScale(-1.0);
  if (r.GetDeterminant3() < 0.0) r = negate * r;  // r * s * r^T is unchanged
  if (u.GetDeterminant3() < 0.0) {
    u = negate * u;
    scale = -scale;
  }
  const GfMatrix4d parent =
      GfMatrix4d().SetScale(scale) * r.GetTranspose() * u * GfMatrix4d().SetTranslate(translation);
  return {parent, r};
}

// Whether the prim is a gprim: by its Hydra type, or for a prim Hydra doesn't image, by its USD type.
bool IsGprim(const PrimRecord& prim) { return HdPrimTypeIsGprim(prim.hydraPrimType) || prim.isGprim; }

// The Hydra paths of the point instancers in `table`. Under one, a prim Hydra doesn't image at its own path is drawn
// only through the instancer's copies of its prototypes, as the bridge's planner decides: a prototype's original, or a
// prim no point draws.
SdfPathVector PointInstancers(const PrimTable& table) {
  SdfPathVector paths;
  for (const PrimRecord& prim : table.prims)
    if (prim.instancer && prim.instancer->instanceLocations.empty()) paths.push_back(prim.hydraPath);
  return paths;
}

// The composed-stage source of the prim drawn in `copy`: an instance-proxy path inside instances. Outside instancing,
// the stage scene index names a prim by its USD path, and the filtering scene indices that convert it keep that.
SdfPath DrawnCopySourcePath(const PrimRecord& prim, const DrawnCopy& copy) {
  return copy.instanceContext.empty() && !prim.originPath.IsEmpty() ? prim.originPath
                                                                    : copy.MapHydraPathToSource(prim.hydraPath);
}

// The USD prims a plan's problems are about, shared by captured and planned reports. Each is found only when a problem
// is reported, so planning without problems pays nothing for it.
class DiagnosticSubjects {
 public:
  // `snapshot` and `table` must outlive the subjects.
  DiagnosticSubjects(const Snapshot& snapshot, const PrimTable& table) : snapshot_(snapshot), table_(table) {}

  // The USD prim behind `prim` in `copy`, named the same for every copy made of it, resolved once per Hydra prim, since
  // planning reports a problem per copy: a point prototype's original definition, from the instancer's prototype
  // targets as tokens, which propagation doesn't reroot; inside instances, its path in its innermost instance root's
  // USD prototype (/__Prototype_N/...); else its own path, which outside instancing is its USD path. Without either
  // fact, the Hydra prim stands for it.
  [[nodiscard]] SdfPath Of(const PrimRecord& prim, const DrawnCopy& copy) {
    if (!prim.instancedBy && copy.hydraInstanceRoot.IsEmpty()) return prim.hydraPath;
    const auto [found, added] = subjects_.try_emplace(prim.hydraPath);
    if (!added) return found->second;
    if (const SdfPath subject = PointSubjectOf(prim); !subject.IsEmpty()) {
      found->second = subject;
      return found->second;
    }
    const PrimRecord* root = copy.hydraInstanceRoot.IsEmpty() ? nullptr : table_.Find(copy.hydraInstanceRoot);
    found->second =
        !root || root->instancePrototype.IsEmpty()
            ? prim.hydraPath
            : SdfPath(root->instancePrototype).AppendPath(prim.hydraPath.MakeRelativePath(copy.hydraNamespaceRoot));
    return found->second;
  }

 private:
  // The original definition of a prim in a point instancer's prototype, or empty for none found.
  [[nodiscard]] SdfPath PointSubjectOf(const PrimRecord& prim) {
    if (!prim.instancedBy || prim.instancedBy->instancers.size() != 1 || prim.instancedBy->prototypeRoots.size() != 1)
      return {};
    const PrimRecord* instancer = table_.Find(prim.instancedBy->instancers.front());
    if (!instancer || !instancer->instancer || !instancer->instancer->instanceLocations.empty()) return {};
    const InstancerRecord& topology = *instancer->instancer;
    const auto [origins, added] = pointPrototypeOrigins_.try_emplace(instancer->hydraPath);
    if (added) origins->second = ReadPointPrototypeOrigins(snapshot_, instancer->hydraPath);
    if (origins->second.size() != topology.prototypes.size()) return {};
    const SdfPath& root = prim.instancedBy->prototypeRoots.front();
    const auto found = std::find(topology.prototypes.begin(), topology.prototypes.end(), root);
    if (found == topology.prototypes.end()) return {};
    const auto index = static_cast<std::size_t>(found - topology.prototypes.begin());
    const TfToken& origin = origins->second[index];
    if (origin.IsEmpty()) return {};
    return SdfPath(origin).AppendPath(prim.hydraPath.MakeRelativePath(root));
  }

  const Snapshot& snapshot_;
  const PrimTable& table_;
  std::unordered_map<SdfPath, SdfPath, SdfPath::Hash> subjects_;
  std::unordered_map<SdfPath, VtArray<TfToken>, SdfPath::Hash> pointPrototypeOrigins_;
};

// Problems repeated across a USD prim's copies, each reported once, a repeated problem aggregated (with the user): at
// its first copy in source order, across every Hydra prim that copies it, its message counting the copies it covers.
class DrawnCopyDiagnosticAggregator {
 public:
  // `subjects` must outlive the reports.
  DrawnCopyDiagnosticAggregator(DiagnosticSubjects& subjects, Diagnostics& to) : subjects_(subjects), to_(to) {}

  // Reports `diagnostic` about `copies` of `prim`, or adds them to an equal problem's report.
  void Add(Diagnostic diagnostic, const PrimRecord& prim, const std::vector<DrawnCopy>& copies) {
    // Every copy of a Hydra prim copies one USD prim.
    Report& report = FindOrCreateReport(std::move(diagnostic), subjects_.Of(prim, copies.front()));
    for (const DrawnCopy& copy : copies) Count(report, DrawnCopySourcePath(prim, copy));
  }

  // Reports `diagnostic` about one copy of `prim`, at `source`, or adds it to an equal problem's report.
  void Add(Diagnostic diagnostic, const PrimRecord& prim, const DrawnCopy& copy, const SdfPath& source) {
    Count(FindOrCreateReport(std::move(diagnostic), subjects_.Of(prim, copy)), source);
  }

  // Names each report's first copy, with its property on that copy, and counts its copies, which
  // SummarizeRepeatedDiagnostics words into its message.
  void FinalizeDiagnosticCoverage() {
    for (auto& [key, report] : reports_) {
      Diagnostic& diagnostic = to_[report.index];
      diagnostic.sourcePath = report.first;
      if (!diagnostic.propertyPath.IsEmpty())
        diagnostic.propertyPath = diagnostic.propertyPath.MakeAbsolutePath(report.first);
      diagnostic.drawnCopyCount = report.count;
    }
  }

 private:
  struct Report {
    std::size_t index = 0;  // in to_
    SdfPath first;
    std::size_t count = 0;
  };

  Report& FindOrCreateReport(Diagnostic diagnostic, SdfPath usdPrim) {
    const auto [found, added] = reports_.try_emplace({diagnostic.code, diagnostic.message, std::move(usdPrim)});
    if (added) {
      found->second.index = to_.size();
      to_.push_back(std::move(diagnostic));
    }
    return found->second;
  }

  static void Count(Report& report, const SdfPath& source) {
    if (report.count++ == 0 || source < report.first) report.first = source;
  }

  DiagnosticSubjects& subjects_;
  Diagnostics& to_;
  std::map<std::tuple<DiagnosticCode, std::string, SdfPath>, Report> reports_;
};

// The snapshot's diagnostics as the plan's, each about a prim reported once per USD prim
// (DrawnCopyDiagnosticAggregator). One about no prim, or a prim with no copies, names no source, and its message names
// the Hydra prim, as the bridge's planner does.
void AddSourceDiagnostics(const Snapshot& snapshot, const PrimTable& table, InstanceResolver& instances,
                          DiagnosticSubjects& subjects, Diagnostics& to) {
  DrawnCopyDiagnosticAggregator reports(subjects, to);
  for (Diagnostic diagnostic : snapshot.diagnostics) {
    const PrimRecord* prim = diagnostic.sourcePath.IsEmpty() ? nullptr : table.Find(diagnostic.sourcePath);
    const std::vector<DrawnCopy>* copies = prim ? &instances.CopiesOf(*prim) : nullptr;
    if (copies && !copies->empty()) {
      reports.Add(std::move(diagnostic), *prim, *copies);
      continue;
    }
    diagnostic.hydraPrimPath = diagnostic.sourcePath;
    diagnostic.sourcePath = SdfPath();
    to.push_back(std::move(diagnostic));
  }
  reports.FinalizeDiagnosticCoverage();
}

// A drawn copy of each gprim in `table`, sorted by source, with its world transform composed by `instances`.
std::vector<DrawnGprim> DrawnGprims(const PrimTable& table, InstanceResolver& instances) {
  std::vector<DrawnGprim> gprims;
  const SdfPathVector pointInstancers = PointInstancers(table);
  for (const PrimRecord& prim : table.prims) {
    if (!IsGprim(prim)) continue;
    if (prim.hydraPrimType.IsEmpty() && !prim.instancedBy &&
        std::any_of(pointInstancers.begin(), pointInstancers.end(),
                    [&](const SdfPath& instancer) { return prim.hydraPath.HasPrefix(instancer); }))
      continue;
    const std::vector<DrawnCopy>& copies = instances.CopiesOf(prim);
    if (copies.empty()) continue;
    // Flattened: in its prototype's namespace inside instances, else the world.
    const GfMatrix4d local = prim.flattenedWorldMatrix.value_or(GfMatrix4d(1.0));
    // A reset inside the prototype drops the instance's transform too (WORKAROUND for OpenUSD #862). Every copy has
    // the same Hydra namespace root, so it is checked once.
    const bool resets = instances.ResetsBelow(prim.hydraPath, copies.front().hydraNamespaceRoot);
    const Translator translator = ChooseTranslator(prim);
    const TfToken purpose = UsdPurpose(prim);
    for (const DrawnCopy& copy : copies) {
      const TfToken* opinion = PurposeVisibilityOpinion(table, prim, copy);
      const bool explicitGuide = purpose == UsdGeomTokens->guide && opinion && *opinion == UsdGeomTokens->visible;
      gprims.push_back({DrawnCopySourcePath(prim, copy), copy.instanceContext,
                        resets ? local : local * copy.instanceWorldMatrix, &prim, &copy, translator, purpose,
                        EffectivelyVisible(table, prim, copy), explicitGuide});
    }
  }
  std::sort(gprims.begin(), gprims.end(), [](const DrawnGprim& a, const DrawnGprim& b) { return a.source < b.source; });
  return gprims;
}

}  // namespace

Translator CopyTranslator(const Plan& plan, std::size_t copy) {
  return static_cast<Translator>(plan.copyTranslatorIndices[copy]);
}

const char* RoleName(Role role) {
  switch (role) {
    case Role::kObject:
      return "object";
    case Role::kBoundsMesh:
      return "bounds mesh";
    case Role::kShearParent:
      return "shear parent";
  }
  throw std::invalid_argument("Not a representation role");
}

PlanSettings::PlanSettings(TfTokenVector viewport, TfTokenVector render, bool conversion)
    : viewportPurposes(std::move(viewport)), renderPurposes(std::move(render)), coordinateConversion(conversion) {
  for (TfTokenVector* purposes : {&viewportPurposes, &renderPurposes}) {
    for (const TfToken& purpose : *purposes)
      if (!Includes(UsdGeomImageable::GetOrderedPurposeTokens(), purpose))
        throw std::invalid_argument("Not a USD purpose: " + purpose.GetString());
    std::sort(purposes->begin(), purposes->end());
    purposes->erase(std::unique(purposes->begin(), purposes->end()), purposes->end());
  }
}

PlanningContext::PlanningContext(double scale, int version) : unitScale(scale), representationVersion(version) {
  if (!std::isfinite(unitScale) || unitScale <= 0.0) throw std::invalid_argument("A unit scale is positive and finite");
}

PlanPtr BuildPlan(const Snapshot& snapshot, const PlanSettings& settings, const PlanningContext& context) {
  if (context.representationVersion != 1)
    throw std::invalid_argument("The planner plans representation version 1 only");
  // An empty plan at the snapshot's time code; the steps below fill every other member.
  auto plan = std::make_shared<Plan>(
      Plan{snapshot.timeCode, context, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}});
  // The viewport's purposes always include guide, so a guide explicitly made visible can display there (VIS-04).
  TfTokenVector viewport = settings.viewportPurposes;
  if (!Includes(viewport, UsdGeomTokens->guide)) viewport.push_back(UsdGeomTokens->guide);

  // 1. What the snapshot draws: its prims as a table, native instances resolved into each gprim's copies, and a drawn
  //    copy per gprim per copy, in source order, with its world transform, purpose, visibility, and translator.
  const PrimTable table = ReadPrims(snapshot);
  InstanceResolver instances(table, /*honorResets=*/true);
  const std::vector<DrawnGprim> gprims = DrawnGprims(table, instances);

  // 2. Diagnostics from before planning: capture's first, then the resolver's, which mapping capture's can add to.
  DiagnosticSubjects subjects(snapshot, table);
  AddSourceDiagnostics(snapshot, table, instances, subjects, plan->diagnostics);
  plan->diagnostics.insert(plan->diagnostics.end(), instances.Diagnostics().begin(), instances.Diagnostics().end());
  // Planning's own problems with a copy, reported once per USD prim.
  DrawnCopyDiagnosticAggregator planned(subjects, plan->diagnostics);
  // The matrix taking the stage's units and up axis to the target scene's; the identity with conversion off.
  const GfMatrix4d correction = CoordinateConversionMatrix(snapshot, settings, context);

  // 3. The copy pipeline places each drawn gprim a destination shows, in source order.
  std::vector<PlacedCopy> placed;
  placed.reserve(gprims.size());
  // Planning's problems with each drawn gprim, placing's then its translator's, reported in source order after 4.
  std::vector<std::vector<Diagnostic>> found(gprims.size());
  for (std::size_t g = 0; g < gprims.size(); ++g) {
    const DrawnGprim& gprim = gprims[g];
    // 3a. Participation. A copy neither destination's purposes include is left out of the plan; an invisible one
    //     stays, shown in neither. A guide shows only where it is explicitly visible, so one that isn't is never
    //     displayed.
    const bool inViewport = Includes(viewport, gprim.purpose);
    const bool inRender = Includes(settings.renderPurposes, gprim.purpose);
    if ((!inViewport && !inRender) || (gprim.purpose == UsdGeomTokens->guide && !gprim.explicitGuide)) continue;

    // 3b. The world transform, corrected and made affine, and whether it shears, which a Blender object can't hold.
    //     Bounds and instances inherit the correction through the world transform; local geometry is unchanged.
    const GfMatrix4d corrected = gprim.world * correction;
    std::vector<Diagnostic>& placing = found[g];
    //     A nonfinite world transform leaves the copy out at this time code, since Blender can't place it.
    if (!Finite(corrected)) {
      placing.push_back({DiagnosticCode::kInvalidTransform,
                         {},
                         "Its world transform isn't finite, so it isn't drawn",
                         {},
                         {},
                         {},
                         {},
                         0});
      continue;
    }
    if (corrected.GetColumn(3) != AffineColumn())
      placing.push_back({DiagnosticCode::kProjectiveTransform,
                         {},
                         "The world transform's projective part is dropped, so it is placed by its affine part",
                         {},
                         {},
                         {},
                         {},
                         0});
    const GfMatrix4d world = WithoutProjectiveComponent(corrected);
    placed.push_back({g, &gprim, world, Sheared(world), gprim.visible && inViewport, gprim.visible && inRender});
  }

  // 4. What each copy draws is its translator's: each translator is given its copies, in source order, in one pass,
  //    and fills its own content table. Each behavior is decided on its own (MODEL-03): content a translator doesn't
  //    translate keeps the pipeline's transform, participation, and correspondence. A copy its translator declines,
  //    such as a mesh that can't be drawn, goes to the fallback translator, which runs last.
  const std::shared_ptr<TranslatorContents> contents = NewTranslatorContents();
  plan->contents = contents;
  std::vector<int> contentIndices(placed.size(), -1);            // per placed copy
  std::vector<Translator> translators(placed.size());            // per placed copy
  std::vector<char> chosenTranslatorDeclined(placed.size(), 0);  // per placed copy
  for (std::size_t i = 0; i < placed.size(); ++i) translators[i] = placed[i].gprim->translator;
  const TranslatorInput input{*snapshot.sceneIndex};
  for (const Translator translator : kTranslators) {
    std::vector<std::size_t> positions;  // in placed
    std::vector<TranslatorCopy> copies;
    for (std::size_t i = 0; i < placed.size(); ++i) {
      if (translators[i] != translator) continue;
      positions.push_back(i);
      copies.push_back({*placed[i].gprim->prim, placed[i].gprim->source, chosenTranslatorDeclined[i] != 0});
    }
    if (copies.empty()) continue;
    Translation translation = Translate(translator, copies, input, *contents);
    for (std::size_t i = 0; i < positions.size(); ++i) {
      const std::size_t at = positions[i];
      contentIndices[at] = translation.contentIndices[i];
      if (contentIndices[at] == kDeclined) {
        translators[at] = kFallbackTranslator;
        chosenTranslatorDeclined[at] = 1;
      }
    }
    for (TranslatorDiagnostic& diagnostic : translation.diagnostics)
      found[placed[positions[diagnostic.copy]].gprimIndex].push_back(std::move(diagnostic.diagnostic));
  }
  for (std::size_t g = 0; g < gprims.size(); ++g)
    for (Diagnostic& diagnostic : found[g])
      planned.Add(std::move(diagnostic), *gprims[g].prim, *gprims[g].copy, gprims[g].source);

  // 5. Each placed copy becomes a drawn copy: one element appended to every copy-table buffer, its resources, and its
  //    correspondence entry, all in the same order.
  plan->copyWorldMatrices.reserve(16 * placed.size());
  for (std::size_t i = 0; i < placed.size(); ++i) {
    const PlacedCopy& copy = placed[i];
    const DrawnGprim& gprim = *copy.gprim;
    plan->copyVisibleInViewport.push_back(copy.inViewport);
    plan->copyVisibleInRender.push_back(copy.inRender);

    // 5a. The copy's resources, appended to Plan::resources in copy order: its object first, then what the object
    //     uses, a bounds mesh if it has content, which a marker hasn't, and a shear parent if it shears. Each
    //     resource's source entity is the copy's source path, an instance-proxy path inside instances, which with its
    //     role gives its identity.
    const std::size_t object = plan->resources.size();
    std::vector<std::size_t> uses;  // the object's dependencies: the owned resources, which follow it
    std::vector<PlannedResource> owned;
    if (contentIndices[i] >= 0) owned.push_back({Role::kBoundsMesh, gprim.source, 0, {gprim.source}, {}});
    if (copy.sheared) owned.push_back({Role::kShearParent, gprim.source, 0, {gprim.source}, {}});
    uses.reserve(owned.size());
    for (std::size_t j = 0; j < owned.size(); ++j) uses.push_back(object + 1 + j);
    plan->resources.push_back({Role::kObject, gprim.source, 0, {gprim.source}, std::move(uses)});
    plan->resources.insert(plan->resources.end(), owned.begin(), owned.end());
    // The display element and the source entity it shows, which interaction maps picks through.
    plan->correspondence.push_back({object, gprim.source, gprim.instanceContext});

    // 5b. The copy table's transforms: the whole world matrix, and for a sheared copy its split, the parent's world
    //     matrix and the object's basis below it, at the next index of the two split buffers.
    AppendWorld(copy.world, plan->copyWorldMatrices);
    int shear = -1;
    if (copy.sheared) {
      shear = static_cast<int>(plan->shearParentWorldMatrices.size() / 16);
      const auto [parentWorld, objectBasis] = ShearSplit(copy.world);
      AppendWorld(parentWorld, plan->shearParentWorldMatrices);
      AppendWorld(objectBasis, plan->shearObjectBasisMatrices);
    }
    plan->copyShearSplitIndices.push_back(shear);

    // 5c. The copy table's resource indices, so application finds the copy's partition without reading resources:
    //     its object, and from the owned resources 5a appended after it, its bounds mesh and shear parent, -1 for none.
    plan->copyObjectResourceIndices.push_back(static_cast<int>(object));
    int boundsMesh = -1;
    int shearParent = -1;
    for (std::size_t j = 0; j < owned.size(); ++j)
      (owned[j].role == Role::kBoundsMesh ? boundsMesh : shearParent) = static_cast<int>(object + 1 + j);
    plan->copyBoundsMeshResourceIndices.push_back(boundsMesh);
    plan->copyShearParentResourceIndices.push_back(shearParent);

    // 5d. What it draws: its translator, and its content in that translator's table.
    plan->copyTranslatorIndices.push_back(static_cast<int>(translators[i]));
    plan->copyContentIndices.push_back(contentIndices[i]);
  }

  // 6. Finishing the diagnostics: each of planning's reports names its first copy and counts its copies, then a problem
  //    repeated past kListedPerProblem diagnostics keeps its first ones and a count of the rest.
  planned.FinalizeDiagnosticCoverage();
  SummarizeRepeatedDiagnostics(plan->diagnostics);
  return plan;
}

std::vector<std::pair<SdfPath, GfMatrix4d>> HydraComposedWorlds(const Snapshot& snapshot) {
  const PrimTable table = ReadPrims(snapshot);
  InstanceResolver instances(table, /*honorResets=*/false);
  std::vector<std::pair<SdfPath, GfMatrix4d>> worlds;
  for (const DrawnGprim& gprim : DrawnGprims(table, instances)) worlds.emplace_back(gprim.source, gprim.world);
  return worlds;
}

}  // namespace proscenium
