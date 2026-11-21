# Geometry and Primvars

Part of the supported scene state. Cross-cutting guarantees are summarized in [invariants.md](../invariants.md). M4 settles the cases needed for representation feasibility; M8 completes the support matrix in this file before implementation.

## Supported Geometry

Support:

- Validated polygon topology and point positions.
- Authored normals and a documented generation fallback.
- Orientation/winding and documented double-sidedness behavior.
- Supported UV sets with their names and meaningful domains.
- `displayColor` and `displayOpacity`.
- Supported arbitrary primvars converted into native float, color, and vector attributes.
- Indexed and inherited primvars, and supported domain conversions.
- Face-level material assignments.
- Approximate subdivision, edge creases, and corner sharpness.
- Topology-changing snapshots, discarding obsolete topology-dependent data.

A UV set is a `texCoord2f[]` primvar. A binding's UV-set names, a list of globs, also make a UV set of a `float2[]` primvar with vertex, varying, or faceVarying interpolation whose whole name matches one of them, case-insensitively. The default is an empty list, so only `texCoord2f[]` primvars are UV sets. A list such as `st`, `st_*`, `*uv`, `uv*` covers common untyped UVs.

Validate topology and attribute sizes before passing data to Blender. Diagnose unsupported types, domains, lossy conversions, holes, and inexact subdivision mappings.

## Primvar Support Matrix

Settle the primvar support matrix **before implementation**. For each supported primvar category, record USD value types, interpolation modes, indexed handling, inheritance, Blender attribute domain, conversion rules, missing/invalid-value behavior, and name-collision rules.

Before choosing a display backend, M4 defines and freezes concrete cases for geometry sharing, named UVs, face-level material assignments, and primvars driving per-instance appearance. Record the relevant value types, interpolation modes, indexed handling, inheritance, domains, and how varying data reaches the display. M8 completes the full matrix against these cases. Additions or changes affecting backend feasibility, sharing, or partitioning require rerunning the relevant M4 prototypes before implementation and revising the decision record and affected milestones as needed.

### Representation Feasibility Cases

Cases whose display depends on the representation. M4 chooses the representation against them, M8's matrix includes them, and a change to one reruns its prototypes.

| Case | Primvars | Interpolation and indexing | Inheritance | Blender domain | Display |
|---|---|---|---|---|---|
| Shared prototype | none beyond points and topology | — | — | — | Every drawn copy of an instance prototype's mesh, whatever its transform, uses one geometry resource. |
| Equal content | `st`, `displayColor` | as authored | — | as authored | Meshes outside instances with equal topology, points, and primvars are equivalent uses and share one geometry resource. |
| Named UVs | `st` and `perfuv` as `texCoord2f[]`; `ST`, `offset`, and a constant `uv_shift` as `float2[]` | faceVarying, indexed and not; vertex; constant | none | corner for faceVarying, point for vertex | Each UV set displays as a UV map with its primvar's name, so a primvar reader selects it by name. With no UV-set names, no `float2[]` primvar is a UV set; with `st` and `uv*`, `ST` is one, and neither `offset` nor the constant `uv_shift` is. |
| Mesh display color | `displayColor` (`color3f[]`) and `displayOpacity` (`float[]`) authored on the mesh | constant, also indexed; uniform; vertex; faceVarying | none | per drawn copy for constant, corner for uniform (each face's value on its corners), point for vertex, corner for faceVarying | Without a material, the mesh shows its display color and opacity, varying as their interpolation does. |
| Inherited display color | constant `displayColor` and `displayOpacity` on instance roots and their ancestors | constant | the nearest opinion: the mesh's own, then the inner instance root's, then the outer's | per drawn copy | Copies of one prototype show their own roots' values, through nested instances, without collapsing into one appearance. |
| Instance primvars for materials | `tint` (`color3f`) and `rough` (`float`) on instance roots | constant | as for display color | per drawn copy | A material that reads them through primvar readers shows each copy's own values (the connection cases in [Connection Grammar](materials.md#connection-grammar)). |
| Face assignments | GeomSubsets of family `materialBind` | `partition`, and `nonOverlapping` with unassigned faces | a subset belongs to its mesh, inside a prototype too | face | Each face shows its subset's bound material, and an unassigned face the mesh's own binding, which may be inherited from an instance root and differ per copy. |

Per drawn copy, the representation chooses where a value is stored, and records any distinct geometry resource that needs under [Geometry Sharing](instancing.md#geometry-sharing).

### Rules for Every Primvar

The primvars are those Hydra gives a mesh, after the source-info filter, so a primvar's name is its name without the `primvars:` namespace.

- **Domains.** Vertex and varying values are on points, uniform values on faces, and faceVarying values on corners. A constant value is per drawn copy: an ID property on the copy's object, or an attribute of its instance when it is batched. Varying values on a subdivision surface are interpolated as vertex values, an inexact subdivision mapping.
- **Indexing.** Blender has no indexed attributes, so an indexed primvar is expanded to its domain. The expansion is exact.
- **Inheritance.** Only constant primvars inherit, as in USD. A prim's own value wins, then that of its nearest ancestor, through instance roots, as Hydra's flattening gives them.
- **Sizes.** A primvar's value count, or its index count when indexed, matches its interpolation's element count, and every index is within its values. A primvar that fails either check isn't transferred, and the rest of its mesh still is (`invalid-primvar`).
- **Element size.** A primvar with an `elementSize` other than 1 isn't transferred (`unsupported-primvar`).
- **Precision.** Double- and half-precision values become 32-bit floats, as Blender holds them, without a diagnostic. Integers outside 32 bits keep their low 32 bits (`narrowed-primvar`).
- **Reserved names.** A name Blender gives a meaning of its own changes shading, creases, or seams, so a primvar with one isn't transferred (`untransferred-primvar`). The reserved names are:
  - `position`, `material_index`, `sharp_face`, `sharp_edge`, `crease_vert`, `crease_edge`, `uv_seam`, `custom_normal`, `bevel_weight_vert`, `bevel_weight_edge`, `freestyle_edge`, and `freestyle_face`;
  - any name starting with `.`;
  - any name starting with `proscenium_`, which is the extension's own.
- **Translated names.** A primvar a category gives a Blender name of its own (`normals` becomes `custom_normal`, and `velocities` becomes `velocity`) yields that name to a primvar already named so. The translated primvar isn't transferred (`name-collision`).
- **Diagnostics.** Each is reported once per USD prim and primvar, counting the prim's drawn copies.

| Code | Category | Severity |
|---|---|---|
| `invalid-primvar` | invalid data | warning |
| `unsupported-primvar` | unsupported | warning |
| `untransferred-primvar` | unsupported | warning |
| `unread-primvar` | unsupported | info |
| `name-collision` | unsupported | warning |
| `narrowed-primvar` | lossy conversion | warning |
| `no-blender-equivalent` | unsupported | info |
| `approximated-subdivision` | approximation | info |

### Primvar Categories

The first category that matches a primvar decides it.

| Category | USD value types | Interpolation and indexing | Blender form | Conversion | Missing, invalid, or not transferred |
|---|---|---|---|---|---|
| Points | `point3f[]` | vertex, not indexed | `position` | as authored | A mesh without valid points isn't drawn as a mesh ([Mesh Classification](#mesh-classification)). Hydra reads points of another type as empty. |
| Normals | `normals`, or `primvars:normals`, which wins, as UsdGeomMesh specifies; `normal3f[]`, and other 3-vectors of floats | vertex, varying, uniform, faceVarying, indexed or not; constant applies its value to every point | `custom_normal` on the interpolation's domain | stored as authored, unnormalized; a left-handed mesh's reversed corners keep their own normals | Without authored normals, the mesh's faces are smooth, so Blender computes vertex normals from them. A subdivision surface's authored normals are ignored, as UsdGeomMesh specifies, without a diagnostic. Normals of another type: `untransferred-primvar`. |
| UV sets | `texCoord2f[]`, and a `float2[]` primvar whose name matches the binding's UV-set names ([Supported Geometry](#supported-geometry)) | vertex, varying, uniform, faceVarying, indexed or not | a UV map named as the primvar, on corners, each point's or face's value on its corners | as authored | A constant `texCoord2f` is a constant primvar (below), not a UV map. `texCoord3f[]` is a generic float-vector attribute (`no-blender-equivalent`). |
| Display color and opacity | `displayColor` (`color3f[]`) and `displayOpacity` (`float[]`) | every interpolation, indexed or not | non-constant values: float color and float attributes named as the primvars, `displayColor` the mesh's active color, a uniform value on corners; constant values: the copy's object color, with opacity as alpha, and a mesh whose copies all share one holds it on its points ([Representation Feasibility Cases](#representation-feasibility-cases)) | colors as float, never 8-bit; `color3f` gets alpha 1 | Values of another type: `untransferred-primvar`. |
| Velocities | `velocities` (`vector3f[]`) | vertex or varying | `velocity` on points | as authored | On another interpolation, decided as a primvar of its type named `velocities`. Transferred whether or not anything reads it. |
| Accelerations | `accelerations` (`vector3f[]`) | any | a generic float-vector attribute named `accelerations` | as authored | `no-blender-equivalent`, since nothing in Blender reads it. |
| Skinning | any primvar in the `skel:` namespace | any | none: UsdSkelImaging has already deformed the points | — | `unread-primvar`. |
| Colors | `color3f[]`, `color4f[]`, and their double and half forms | non-constant, indexed or not | a float color attribute on the domain | `color3f` gets alpha 1 | — |
| Floats | `float[]`, `double[]`, `half[]` | non-constant | float | as authored | — |
| Float vectors | 2-, 3-, and 4-vectors of floats of any role but color and texture coordinate | non-constant | float2, float vector, or float4 | as authored | — |
| Quaternions | `quatf[]`, `quatd[]`, `quath[]` | non-constant | quaternion | reordered from USD's (imaginary, real) to Blender's (w, x, y, z) | — |
| Matrices | `matrix2d[]`, `matrix3d[]`, `matrix4d[]` | non-constant | 4×4 float matrix | a 4×4's 16 values in their order, since USD's rows, for row vectors, are Blender's columns, for column vectors; a 2×2 or 3×3 widened to the 4×4 that holds it in its upper-left corner, with the rest of the identity's elements, the same linear transform, without a diagnostic | — |
| Integers and booleans | `bool[]`, `uchar[]`, `int[]`, `uint[]`, `int64[]`, `uint64[]`, `int2[]` | non-constant | boolean, integer, or 2D integer | `uint`, `int64`, and `uint64` narrowed to 32 bits | `int3[]` and `int4[]`: `untransferred-primvar`. |
| Text | strings, tokens, asset paths, and their arrays | any | none: no Blender shading or Geometry Nodes node reads text | — | `unread-primvar`. A constant one is still planned, so an edit to it updates its copy. |
| Constant primvars | every type above, `constant`, inherited | constant, an indexed one flattened | on a copy's object, an ID property named as the primvar; on a batched copy's instance, an attribute of the type the non-constant form would have | scalars and vectors as themselves, a one-element array as its element, arrays of scalars as lists, arrays of vectors and matrices as lists of rows; integers narrowed to 32 bits | Names over 63 bytes, asset paths, quaternions, and arrays of matrices: `untransferred-primvar`. A copy with a constant primvar no instance attribute holds is drawn as an object. |
| Other | any type not above | any | none | — | `untransferred-primvar`. |

## Mesh Classification

Also classify, for each case, whether the mesh remains supported with an approximation, becomes a placeholder, or fails:

- Geometric primvars such as velocities when unused.
- Opacity interpretation.
- Normal generation and domain conversion.
- Degenerate but structurally valid faces.
- Nonfinite positions and transforms.
- Unsupported topology features on an otherwise supported mesh.
