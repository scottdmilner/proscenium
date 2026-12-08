// Source facts the UsdImaging chain doesn't keep, read from USD for one prim: what the source-info filter adds
// (source_info_scene_index.h). The facts sit under one container, so they survive instance propagation and reach the
// snapshot like any other schema.
#pragma once

#include <pxr/base/tf/token.h>
#include <pxr/imaging/hd/dataSource.h>
#include <pxr/pxr.h>
#include <pxr/usd/usd/prim.h>
#include <pxr/usd/usd/timeCode.h>
#include <pxr/usdImaging/usdImaging/dataSourceStageGlobals.h>

namespace proscenium {

// The container and its fields.
struct SourceInfoTokens {
  static const PXR_NS::TfToken& Schema();   // prosceniumSource
  static const PXR_NS::TfToken& IsGprim();  // bool, on a prim Hydra doesn't image: whether USD's type is a gprim
  // bool, on an xformable prim whose op order resets the transform stack, which Hydra's flattening hides
  // (WORKAROUND for OpenUSD #862, ResetsBelow in instancing.h)
  static const PXR_NS::TfToken& ResetsXformStack();
  // token, on an instance root: its USD prototype's path (/__Prototype_N), which names the USD prim behind each copy
  // Hydra's instance aggregation makes, so a problem with it is reported once per USD prim. A token, since Hydra's
  // prototype propagation reroots path-valued data sources into the copy's namespace.
  static const PXR_NS::TfToken& InstancePrototype();
  // token, on a gprim other than a mesh and on a point instancer: its USD type, which the planner's diagnostics name.
  // Meshes, nearly every gprim, carry none, so their prims need no container for it.
  static const PXR_NS::TfToken& UsdType();
  // int64 array, on a point instancer that authors ids: each point's id, which names its copies (DECISIONS.md "Point
  // instancers"). Hydra keeps none. A UsdImaging attribute data source, so animated ids read at the chain's time.
  static const PXR_NS::TfToken& PointIds();
  // token array: the point instancer's forwarded USD prototype roots, in prototype-index order, before rerooting.
  static const PXR_NS::TfToken& PointPrototypeOrigins();
  // float3 array, on a gprim other than a mesh with an authored extent: that extent, a UsdImaging attribute data
  // source, so it reads at the chain's time. Hydra's extent reads a value block there as zeros, a box with no size;
  // this reads it as no value, so the planner draws the empty marker it calls for (MODEL-05).
  static const PXR_NS::TfToken& AuthoredExtent();
  // The authored guide, proxy, and render visibility, as tokens named by the purpose they control, which Hydra
  // doesn't image (UsdGeomVisibilityAPI): UsdGeomTokens' guide, proxy, and render.
  // And each schema translator's facts, as a container named by the translator (translators.h).
};

// The source facts of `prim` (the prosceniumSource container's contents), `imaged` if Hydra images it; null for none.
// Facts that can be animated (authored purpose visibility) are UsdImaging attribute data sources on `globals`: they
// read at its time and are flagged time-varying, so a time change dirties them.
PXR_NS::HdContainerDataSourceHandle SourceInfo(const PXR_NS::UsdPrim& prim, bool imaged,
                                               const PXR_NS::UsdImagingDataSourceStageGlobals& globals);

// Whether a fact the filter adds for `prim` reads its `property`, which Hydra doesn't dirty an edit to: its authored
// purpose visibility, the op order a transform-stack reset is read from, a point instancer's ids, any property of a
// prim whose extent USD computes for the filter (ComputesExtent), which may read it, or what a translator's fact reads.
// A prim's type, an instance root's prototype, and a point instancer's prototype targets change only with a resync,
// which Hydra reports.
bool FactReadsProperty(const PXR_NS::UsdPrim& prim, const PXR_NS::TfToken& property);

// Whether USD computes the extent of `prim` for the filter when none is authored: gprims other than meshes, so the
// curves and points Hydra doesn't draw as meshes, and the implicit shapes and NURBS patches its filters turn into
// meshes that carry no extent of their own. USD computes none for a volume.
bool ComputesExtent(const PXR_NS::UsdPrim& prim);

// USD's computed extent at `time` for a prim ComputesExtent accepts, as an extent schema container; null otherwise.
PXR_NS::HdContainerDataSourceHandle ComputedExtent(const PXR_NS::UsdPrim& prim, PXR_NS::UsdTimeCode time);

}  // namespace proscenium
