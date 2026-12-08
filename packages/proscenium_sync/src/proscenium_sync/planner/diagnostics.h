// The source-side diagnostics the planner reports (pipeline.md "Diagnostics"). Each names its problem by a code from
// Python's DiagnosticCode list, which gives it its category and severity, so the planner decides neither; Python builds
// the Diagnostic, adding the binding. Tf's own errors and warnings, posted while reading the source, become
// diagnostics too, as the bridge's do, never stderr.
#pragma once

#include <pxr/base/tf/diagnosticMgr.h>
#include <pxr/base/tf/errorMark.h>
#include <pxr/pxr.h>
#include <pxr/usd/sdf/path.h>

#include <array>
#include <cstddef>
#include <cstdint>
#include <mutex>
#include <string>
#include <vector>

namespace proscenium {

enum class DiagnosticCode : std::uint8_t {
  kProjectiveTransform,      // a world transform placed by its affine part (XFORM-05)
  kUnsupportedInstancing,    // instancing Hydra gives that the planner doesn't translate
  kInvalidInstancer,         // instancing data that can't be resolved
  kUsdWarning,               // a Tf warning USD or Hydra posted while reading the source: mostly something declined
  kUsdError,                 // a Tf error USD or Hydra posted while reading the source: content it couldn't read
  kUntranslatedType,         // a prim whose type the planner doesn't translate, shown by a placeholder or marker
  kApproximatedGeometry,     // a filter's inexact conversion to a mesh, such as a sphere's (SNAP-16)
  kInvalidMesh,              // a mesh that can't be drawn, which a placeholder stands for
  kInvalidFaces,             // faces of fewer than three corners, left out of a mesh still drawn
  kInvalidMeshTags,          // subdivision tags or tokens USD rejects, dropped by kind or given their fallbacks
  kInvalidTransform,         // a nonfinite world transform, whose copy isn't drawn at that time code
  kInvalidPrimvar,           // a primvar whose sizes or indices don't fit its mesh, which isn't transferred
  kUnsupportedPrimvar,       // a primvar with an element size other than 1, which isn't transferred
  kInvalidSubset,            // a subset with faces outside its mesh, ignored, or a family breaking its type
  kUnsupportedSubset,        // a materialBind subset of elements other than faces, which is ignored
  kOverlappingSubsets,       // faces in several materialBind subsets, which take the first's by name
  kFacesLeftOut,             // faces Blender's Mesh.validate() deletes, left out of a mesh still drawn
  kHoleFaces,                // hole faces, drawn as ordinary faces marked by proscenium_hole
  kApproximatedSubdivision,  // a subdivision surface Blender's modifier draws inexactly, naming each reason
};

// Every code the planner reports, which Python's list must hold.
inline constexpr std::array kDiagnosticCodes{DiagnosticCode::kProjectiveTransform,
                                             DiagnosticCode::kUnsupportedInstancing,
                                             DiagnosticCode::kInvalidInstancer,
                                             DiagnosticCode::kUsdWarning,
                                             DiagnosticCode::kUsdError,
                                             DiagnosticCode::kUntranslatedType,
                                             DiagnosticCode::kApproximatedGeometry,
                                             DiagnosticCode::kInvalidMesh,
                                             DiagnosticCode::kInvalidFaces,
                                             DiagnosticCode::kInvalidMeshTags,
                                             DiagnosticCode::kInvalidTransform,
                                             DiagnosticCode::kInvalidPrimvar,
                                             DiagnosticCode::kUnsupportedPrimvar,
                                             DiagnosticCode::kInvalidSubset,
                                             DiagnosticCode::kUnsupportedSubset,
                                             DiagnosticCode::kOverlappingSubsets,
                                             DiagnosticCode::kFacesLeftOut,
                                             DiagnosticCode::kHoleFaces,
                                             DiagnosticCode::kApproximatedSubdivision};

// The code's name in Python's list.
const char* DiagnosticCodeName(DiagnosticCode code);

// One reported problem. The fields that don't apply to it are empty (DIAG-02).
struct Diagnostic {
  DiagnosticCode code;
  PXR_NS::SdfPath sourcePath;  // the source entity it concerns, as a composed-stage path; a Hydra path in a snapshot
  std::string message;
  // The property it concerns, on its source entity. A translator gives it relative to its copy's prim (.name), and the
  // plan makes it absolute on the source it names.
  PXR_NS::SdfPath propertyPath;
  std::string assetIdentifier;      // the asset it concerns, as authored
  std::string fallbackDescription;  // what is displayed in its place
  // What SummarizeRepeatedDiagnostics words into the message once planning is done:
  PXR_NS::SdfPath hydraPrimPath;   // the Hydra prim one with no source entity concerns; empty for none
  std::size_t drawnCopyCount = 0;  // the total drawn copies of its source covered; zero before source mapping
};

using Diagnostics = std::vector<Diagnostic>;

// Appends `from` to `to`, skipping exact repeats: Hydra may read a value more than once, posting the same warning each
// time (M1b Phase C log).
void AppendUniqueDiagnostics(const Diagnostics& from, Diagnostics& to);

// The most diagnostics one problem gets, each about its own prim, before a last one counts the rest (with the user):
// a problem repeated across thousands of prims, such as curves of one untranslated type, stays a short list.
inline constexpr std::size_t kListedPerProblem = 10;

// Finishes a plan's diagnostics in place. A problem, a diagnostic's code, message, property name, asset, and fallback,
// keeps the kListedPerProblem of its diagnostics first in source order, sorted, then one with no source counting the
// rest. Problems are in the order each first appears. Each kept one's message then names its Hydra prim and counts its
// copies.
void SummarizeRepeatedDiagnostics(Diagnostics& diagnostics);

// Moves the Tf errors posted since `mark` into `out` as usd-error diagnostics about `source`, clearing them.
void HarvestErrors(const PXR_NS::TfErrorMark& mark, const PXR_NS::SdfPath& source, Diagnostics& out);

// Collects Tf warnings, and errors posted outside any TfErrorMark, from every thread while installed. ScopedSource
// attributes them to the prim the posting thread is reading; the rest have no source.
class TfDiagnosticCollector final : public PXR_NS::TfDiagnosticMgr::Delegate {
 public:
  TfDiagnosticCollector();
  ~TfDiagnosticCollector() override;
  TfDiagnosticCollector(const TfDiagnosticCollector&) = delete;
  TfDiagnosticCollector& operator=(const TfDiagnosticCollector&) = delete;
  TfDiagnosticCollector(TfDiagnosticCollector&&) = delete;
  TfDiagnosticCollector& operator=(TfDiagnosticCollector&&) = delete;

  void IssueError(const PXR_NS::TfError& error) override;
  void IssueFatalError(const PXR_NS::TfCallContext& context, const std::string& message) override;
  void IssueStatus(const PXR_NS::TfStatus& status) override;
  void IssueWarning(const PXR_NS::TfWarning& warning) override;

  // What it has collected, in the order posted, which it then forgets.
  Diagnostics TakeDiagnostics();

  // Attributes what the current thread posts, while it lives, to `source`, which must outlive it.
  class ScopedSource {
   public:
    explicit ScopedSource(const PXR_NS::SdfPath& source);
    ~ScopedSource();
    ScopedSource(const ScopedSource&) = delete;
    ScopedSource& operator=(const ScopedSource&) = delete;
    ScopedSource(ScopedSource&&) = delete;
    ScopedSource& operator=(ScopedSource&&) = delete;

   private:
    const PXR_NS::SdfPath* previous_;  // the source the thread read before this scope; null for none
  };

 private:
  void Add(DiagnosticCode code, const std::string& message);

  std::mutex mutex_;
  Diagnostics diagnostics_;  // guarded by mutex_
};

}  // namespace proscenium
