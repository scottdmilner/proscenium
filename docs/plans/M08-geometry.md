# M8 — Validated mesh and primvar translation: plan

How M8 will plan validated meshes and primvars, draw them in Blender, share them by content, batch copies alike but for placement, refresh and cache them, and keep correspondence through batches, and the order of work. Requirements are in the [M8 milestone](../milestones/M08-geometry.md); where this plan and a requirement file disagree, the requirement file wins. Mechanisms named here are suggestions unless marked settled. Each phase gains a short decision log once work starts, in the style of the [M7 plan](M07-application.md).

M8 delivers the matrix rows whose `delivery` is M8: DIAG-13, BIND-11, ROLE-04, ROLE-06, INSP-05, ICON-37, ICON-38, XFORM-07, XFORM-15, XFORM-16, GEOM-01 to GEOM-16, PVAR-01, PVAR-05 to PVAR-07, PVAR-11 to PVAR-49, MCLS-01 to MCLS-59, MCON-01 to MCON-11, CHG-33 to CHG-46, SHARE-01, AINT-01, and ABND-04 to ABND-06. It owns the DECISIONS.md rows "Primvar support matrix" and "UV-set names", M8's sharing criteria in "Geometry sharing", and the change matrix's rows for mesh content ([Owned by Later Milestones](../spec/change-matrix.md#owned-by-later-milestones)).

## Starting point

- **The planner reads no mesh content.** `PlannedSchemas()` in `planner/snapshot.cpp` copies transforms, extents, prim origins, instancing, visibility, purpose, and source info. `PlannedPrimvars()` holds only the point instancer's. Nothing reads `HdMeshSchema`, primvars, or GeomSubsets.
- **A mesh is a provisional `GeometryDescription`** (`plan.h`): a representative source path, a local extent, and a content key that is that path. There is one per Hydra mesh, made in `BuildPlan`, so only a prototype mesh's copies share one. The plan's roles are `object`, `bounds mesh`, and `shear parent`. Per-copy content crosses to Python as structure-of-arrays Vt buffers.
- **The application draws boxes.** `synchronization/application.py` makes each mesh copy an object with `display_type` `BOUNDS` over an eight-corner mesh without faces. Caching keys a bounds mesh's corners through a frames modifier (`time_code_keying.py`).
- **Batches exist only in the plan.** `Plan.batch_groups(minimum)` keys copies by geometry index and destinations, puts coincident copies in repeats, and leaves placeholders and markers single. No product code calls it.
- **The manifest's vocabulary already names M8's roles** (`persistence/manifests.py`, `RepresentationRole`): `carrier`, `points mesh`, `prototype`, and the shared `mesh`. Only the four copy roles are placed. `runtime/copy_partitions.py` holds each copy partition's flags, which M8's roles join.
- **Picks ignore their matrix.** `Correspondence.resolve_pick` takes the hit's world matrix and drops it in the bindings (`python_bindings.cpp`). The Source Select tool (`interface/source_select_tool.py`) casts its own ray against bounds boxes and empty markers.
- **Plan comparison matches copies by source path and instance context** (`plan_diff.cpp`). It reports moved, bounds, and participation changes.
- **No UV-set names setting.** `RequestedSettings` (`source_access/binding_settings.py`) holds the payload policy, coordinate conversion, and purposes. The binding record is version 1.
- **Fixtures.** `F-APPEARANCE-CASES`, `F-NESTED-STRESS`, and `F-POINT-INSTANCERS` have generators and M4's facts. No fixture targets mesh validity, primvar types, subsets, subdivision, or varying topology.
- **The bridge is a reference** (`tools/feasibility/hydra_bridge/`; settled 1): `mesh_validation`, `mesh_builder`, `mesh_sharing`, `id_property_conversion`, `batch_groups`, `plan_diff`, `batched_display*.py`, `object_display*.py`, `mesh_caches.py`, `whole_mesh_samples.py`, `cached_batches.py`, and its cases `primvars.py`, `subsets.py`, `malformed.py`, and `large_arrays.py`.

## Settled with the user

1. **The bridge is a reference, not an architecture to port** (2026-11-20). M8 keeps the bridge's measured lessons, and its correctness rules where the support matrix confirms them. It chooses its own structure on its merits and on measured cost. Each phase log says where M8 follows the bridge or differs from it, and why.
2. **Performance is a requirement of every phase** (2026-11-20). M13 sets the targets. Until then, each phase measures its work on ALab and on generated scenes, against the baselines in [Performance](#performance), and records the results in the runtime record. A phase that regresses a baseline either says why the regression is accepted or fixes it before the phase closes.

3. **The held plans are bounded in bytes, and they share mesh buffers** (2026-11-20; P3). Each held plan is about 4 MB on ALab today, and a binding may hold up to 33. With mesh content, an unshared plan was 904 MB in the bridge. Held plans share unchanged meshes' buffers with each other, and DECISIONS.md "Incremental refresh comparison" bounds the index by the bytes the plans don't share.
4. **UV-set names join binding-record version 1 in place** (2026-11-20; BIND-11), as M7's purposes did, since version 1 hasn't shipped. The field is `uv_set_names`, and its default is an empty list.
5. **The order of work** (2026-11-20):
   - contracts;
   - mesh content in the plan;
   - meshes in Blender;
   - batches;
   - incremental refresh of meshes and batches together;
   - cached time codes of meshes and batches together;
   - costs.

   Batches come before refresh and caching, so each mechanism is built once for both representations. Batches also cut object counts, and object counts drive the cost of removing objects. Until E, refreshes stay correct conservatively: a copy whose mesh content key changes is rebuilt (C), and a batch any of whose copies changes is rebuilt whole (D).
6. **Constant primvars' names and types, and the object color, join the batch key in M8** (2026-11-20). M6 C8 left them to M10. Batched copies have no objects of their own to hold constant primvars as ID properties, so a batch's points mesh holds them as point attributes, and every instance in the batch needs the same names and types. M8 keys on each prim's signature of names and types, interned once per prim, not per copy. A copy's object color is its constant `displayColor`, with its constant `displayOpacity` as alpha. Solid shading shows a batch's object color from its carrier, and M4 D13 rejected per-copy workarounds, so the object color splits batches by value. No other value splits a batch. A mesh's held display color is part of its content, so the content key already holds it. M10 keeps the correctness of per-instance values inside native instances, through the Hydra aggregation workaround.

7. **Schema translators** (2026-11-21). The planner and the application separate the copy pipeline, which is the same for every drawn copy, from translators, each of which translates what one USD schema draws. Mesh is the first schema with a translator, and curves, volumes, lights, cameras, splats, and more follow, each as a translator of its own. "Schema" is USD's term, so "schema translator" names the unit. "Kind" means a USD model kind ([conventions](../conventions.md)), and a persisted record's storage schema is a different thing.
   - **The copy pipeline** covers participation, transforms and shear, instancing and point instancers, correspondence, diagnostics aggregation, partitions and publication, the plan diff's matching, which copies a cache call keys, and batching's grouping. None of it names a schema. This follows MODEL-03: support is decided per behavior, and only what a copy draws depends on its schema.
   - **A translator declares:**
     1. the Hydra schemas the snapshot copies for it, which `PlannedSchemas()` gathers from every translator;
     2. its record, the plain values read from a prim;
     3. its validation and conversion to Blender-ready buffers, with its diagnostic codes;
     4. its content key, a hash with an equality check, which sharing and the plan diff use;
     5. whether its copies batch, and what it adds to the batch key;
     6. the dirtied locators that reach its content, and the fields Hydra never flags as time-varying, which give its change-matrix rows;
     7. the values a cached time code samples;
     8. its Blender builder, in Python, which makes its datablock from the plan's buffers. The pipeline makes the object around it.
   - **Placeholders are a translator too:** the fallback for a gprim whose schema has none, drawn as its bounds or a marker. With two real translators, M8 exercises the seam without speculating about schemas it doesn't translate.
   - **The plan** holds a structure-of-arrays content table per translator. The copy table names each copy's translator and its index in that translator's table (suggested: `copyTranslatorIndices` and `copyContentIndices`), in place of `copyGeometryIndices` and the placeholder indices. Each translator's roles join the role vocabulary.
   - **Performance:** translators are compiled in, as a static list, with no plugin system and no virtual call per element. The planner chooses a prim's translator once, when it classifies the prim, and each translator then converts its own table in one batched, parallel pass. The copy table stays plain integers, with no variant per copy in the hot loops.
   - **Kept apart by a check:** each translator lives in its own directory (suggested: `planner/translators/mesh/` and `synchronization/translators/mesh.py`). Pipeline code reaches a translator only through the registry, which import-linter checks in Python and a header check checks in C++.
   - **The spec:** `geometry.md` is the mesh translator's support file. Each later translator gets a support file of its own under `spec/support/`.

## Performance

### Baselines

These are the costs M8 is measured against (ALab on macOS unless named). Each comes from the runtime record or a plan log:

| Measure | Value | Source |
|---|---|---|
| Capture without mesh content | 0.08 s | M6 |
| The bridge's capture with mesh content | 0.46 s | M6 |
| Plan heap without mesh content | 6 MB | M6 |
| The bridge's plan heap with mesh content | 904 MB | M6 |
| A held plan | about 4 MB, up to 33 per binding | M7 G1 |
| Mesh building, summed over threads | 1.30 s serial, 2.00 s parallel (contention not explained) | M1b; [for production planning](../feasibility/runtime-record.md#for-production-planning-m8) |
| A frame's mesh building with topology reuse | 0.070–0.091 s without, 0.019–0.022 s with | M4 E4 |
| A batched transform update with build reuse | 0.493 s without, 0.250 s with | M4 D9 |
| 8-bit color attributes against float | 0.70 s slower batched, 1.44 s as objects | M4 D10 |
| An unchanged synchronization | 78 ms | M7 G4 |
| The first synchronization's undo step | 300 MB with boxes | M7 G1 |
| Removing objects | about 60 ns per removed object per other object in the file | M7 G7 |
| A single pick | 50 ms budget | M4 |

### Principles

Each is a suggestion that its phase measures before settling:

- **P1, convert each distinct content once.** Key meshes by their source data before converting, so duplicates skip conversion. Arrays Hydra shares by identity compare by pointer. Otherwise they compare by a hash computed in parallel, with an equality check on a match. Whether keying before conversion beats converting and then sharing, as the bridge does, is measured in B5.
- **P2, the plan holds Blender-ready buffers.** The C++ planner validates and lays out corners, faces, and attributes in Blender's order and domain, without the GIL. They cross to Python zero-copy, as M6's buffers do. The application writes each buffer with one `foreach_set`, never looping over elements in Python, and never calls `Mesh.validate()`, since the planner validated.
- **P3, the plan copies nothing it can share.** Where the layout is the identity, as for points and unindexed vertex primvars, the plan holds Hydra's `VtArray`s, which are copy-on-write. A plan reuses the previous plan's built content for a mesh whose inputs are unchanged, so held plans share what didn't change, and a refresh converts only what did.
- **P4, parallel building is profiled before it's tuned.** Distinct contents build in parallel through `WorkParallelForN`. The unexplained contention is profiled first, with Instruments' Time Profiler and System Trace: the allocator, first-touch page faults, per-element source tables, and slower cores. Candidates are reused buffers and skipping source tables when the layout is the identity. For a single large mesh, `PxOsdMeshTopology::Validate` was half the build in one call, so checks of M8's own, in parallel chunks, are measured against it.
- **P5, the cost of a Blender write is known.** C measures a mesh's fixed cost (the datablock, each attribute, a modifier) against its per-element cost, on ALab's distinct meshes, about 3,400. The application avoids writes it doesn't need, such as recomputing normals or tagging the depsgraph more than once.
- **P6, a refresh compares cheaply first.** A content key or array identity decides first, and full content only on a tie. When a copy's object stays, a refresh keeps the object, since objects are costly to remove where meshes aren't (M7 G7), and updates its mesh in place when nothing else sees the mesh, writing only the changed attributes, or else points the object at a replacement (A7).
- **P7, a batch's updates touch only its points.** A selection change writes only the state attribute. A move writes only matrices. Carriers and the node group stay.
- **P8, a content key costs in proportion to what might be shared** (2026-11-21, with the user). Suggested mechanisms, which B5 measures:
  - **Skips.** A mesh whose content varies over time is keyed by its source prim (A6), with no content hash. Copies of one prim are keyed once, and arrays Hydra hands over as one buffer compare by identity (`VtArray::IsIdentical`).
  - **Tiers.** Each tier runs only on meshes that tied at the one before:
    1. a cheap key: point, face, and corner counts, the attribute signature (names, Blender types, and domains), the held color, and the subdivision settings. A mesh alone in its bucket is done, with no array read;
    2. a full hash, computed lazily for buckets of two or more, per array and in parallel across meshes, with a fast non-cryptographic hash (of xxHash's or wyhash's class);
    3. value-by-value equality, on a hash match. It's exact, so a weak earlier tier costs work, never wrong sharing.
  - **Exactness.** Hashing a source array gives the answer converted content would where conversion keeps each value, as for 32-bit floats in Blender's order. An array whose conversion narrows or reorders, such as doubles or a reversed winding's corners, is hashed as converted, so values equal as Blender holds them stay equal content (MCON-07).
  - **Reuse.** Hashes are kept per array, so a points-only edit rehashes only points, and a mesh whose captured containers are unchanged carries its whole key into the next plan (E2), so a refresh keys only the meshes Hydra dirtied.
  - **Unmeasured estimate:** the bridge's ALab plan held 904 MB of mesh data, so hashing all of it at memory bandwidth would take about 0.1 s on one thread, against a 0.46 s capture. Since M1b found 3,369 distinct contents among 3,945 meshes, most meshes are expected to end at the cheap key.

## Phases

Each phase ends with a review by the user before the next starts. Each phase lists its commits in order. Every commit is one feature and passes `pre-commit` and the test suite on its own, with the same landing rules as the [M7 plan](M07-application.md#phases):

- a spec change comes with its matrix rows, its `invariants.md` bullet, and its DECISIONS.md row;
- a fixture comes with its registry entry, its Named Contract Fixtures row, its mention in the milestone's Tests section, and a row that uses it;
- code comes with its tests;
- a decision comes with its line in the phase's decision log.

### Phase A — Contracts in the spec and matrix

1. **The M8 plan:** this file.
2. **The primvar support matrix** (PVAR-01), in [Primvar Support Matrix](../spec/support/geometry.md#primvar-support-matrix). There is a row per category: points, normals, UV sets, display color and opacity, velocities and accelerations, generic float, vector, and color primvars, integers, constant primvars, strings, and UsdSkel's primvars. Each row records:
   - the USD value types;
   - interpolations;
   - indexing;
   - inheritance;
   - the Blender domain and type;
   - conversion rules;
   - missing or invalid values;
   - name collisions.

   Each Hydra filter conversion is classified exact or approximate. The milestone's starting rules (validation, left-out faces, holes, winding, normals, reserved names, constant primvars, float colors, `elementSize`, subsets) are each confirmed or changed, with a reason. The matrix also covers `elementSize > 1`, `texCoord3f`, and constant texCoords, which the bridge left untested. DECISIONS.md "Primvar support matrix" becomes chosen.
3. **The mesh classification** (MCLS-01). `geometry.md`'s introduction says it is the mesh translator's support file (settled 7). The classification: for each case in [Mesh Classification](../spec/support/geometry.md#mesh-classification), whether the mesh is supported, supported with an approximation, becomes a placeholder, or fails, with its diagnostic code. This includes subdivision schemes, creases and corners, nonfinite positions, and degenerate faces.
4. **The M4 cases checked against the matrix.** For each [representation feasibility case](../spec/support/geometry.md#representation-feasibility-cases), say whether the matrix changes it. A change that affects sharing, partitioning, or batching reruns its M4 prototype before B starts, and revises the case's row.
5. **UV-set names** (BIND-11, GEOM-13, GEOM-14; settled 4): the setting and its record field, in version 1.
6. **Sharing and identity.**
   - DECISIONS.md "Geometry sharing" gains M8's criteria: what a mesh's content key covers (topology, points, every transferred attribute, the held display color, subset faces), and what it leaves to objects (constant primvars as ID properties, which never split a mesh).
   - "Representation roles and resource identities" says how a shared mesh's and a batch's identities derive from content (ROLE-04), and that neither persists (ROLE-06).
   - The batch key gains the content key, constant primvars' names and types, and the object color (settled 6).
7. **The change matrix's mesh rows**, in [the change matrix](../spec/change-matrix.md). Each row names its discovery source, its affected resources, and its action:
   - points;
   - topology;
   - normals;
   - each primvar category;
   - subsets;
   - subdivision tags;
   - orientation, scheme, and doubleSided, which Hydra never flags as time-varying, so they are found by comparing plans;
   - UV-set names changed;
   - a copy moving between a batch and an object of its own.

   The rows are removed from Owned by Later Milestones.
8. **Fixtures,** as `.usda` scenes with a comment stating their purpose, each case citing its rows. Suggested:
   - **`F-MESH-VALIDITY`:** out-of-range and negative indices, counts that don't sum, counts beyond Blender's `int`, the `none` scheme, a face using a point twice, faces repeating an earlier face's points in either winding, holes, left-handed orientation, nonfinite points, and primvars of the wrong size. Rows: GEOM-01, GEOM-03, GEOM-11, GEOM-12, DIAG-13, and MCLS rows.
   - **`F-PRIMVAR-MATRIX`:** a case per matrix row, covering each type, interpolation, and indexing, inherited constants, reserved names, the `proscenium_` prefix, long names, narrowed integers, strings, `elementSize > 1`, `texCoord3f`, and constant texCoords. Rows: GEOM-04 to GEOM-07, PVAR rows, MCLS-02.
   - **`F-GEOM-SUBSETS`:** a partition, `nonOverlapping` with unassigned faces, overlapping materialBind subsets, point-element subsets, and a family authored only as time samples. Rows: GEOM-08.
   - **`F-SUBDIVISION`:** Catmull-Clark, Loop, bilinear, and `none`, creases and corners, and authored normals on a subdivision surface. Rows: GEOM-02, GEOM-09, ABND-05.
   - **`F-VARYING-MESH`:** points, topology, normals, and a primvar each sampled over time, and a mesh whose topology changes and then returns. Rows: XFORM-07, GEOM-10.
   - **`F-BATCHES`:** groups at the minimum and one copy below it, coincident repeats, a multi-mesh asset, copies differing only in a constant primvar or a held color, and edits that move a copy out of a batch and back. Rows: ROLE-04, ROLE-06, ICON-37, ICON-38, INSP-05.
   - `F-EDIT-SEQUENCE` gains the change matrix's mesh steps, and `F-APPEARANCE-CASES` gains its M8 cases.
   - Performance-only scenes, not in the registry: `updates-N` and a generated large-array scene of single meshes of 1M to 10M faces.
9. **Oracles** for every row M8 delivers, and M8 joins `started`.

#### Phase A log

- **A2, the primvar support matrix** (with the user, 2026-11-21). [Rules for Every Primvar](../spec/support/geometry.md#rules-for-every-primvar) states what holds for every category: domains, indexing, inheritance, sizes, element size, precision, reserved and translated names, and the diagnostics, each code with one category and severity. [Primvar Categories](../spec/support/geometry.md#primvar-categories) decides each primvar by the first category that matches it. Rows PVAR-11 to PVAR-48 trace them, and DECISIONS.md "Primvar support matrix" is chosen.
  - **Where it follows the bridge:**
    - validation of counts and indices;
    - normals as `custom_normal` on their interpolation's domain, `primvars:normals` winning;
    - velocities as `velocity`;
    - the reserved names;
    - float colors;
    - constant primvars' conversion to ID properties;
    - strings not transferred (M4 D15).
  - **Where it differs from the bridge, and why:**
    - **More types are transferred.** The bridge transferred only float, float2, float3, color3f, and int. Blender 5.2 holds float4, quaternion, 4×4 matrix, boolean, and 2D integer attributes, so those primvars are transferred too, along with color4f and the double and half forms of every float type. `matrix2d` and `matrix3d` are widened to 4×4 matrices holding them in their upper-left corner (with the user), which keeps every value and, for a transform, the same transform.
    - **Precision is converted silently** (with the user). Double and half values become 32-bit floats without a diagnostic.
    - **`elementSize` is read.** A primvar with an element size other than 1 is unsupported, not reported as invalid, which is how the bridge's count check described it.
    - **A subdivision surface's authored normals are ignored without a diagnostic,** since UsdGeomMesh specifies that, so ignoring them is the exact behavior.
    - **`texCoord3f`** is a generic float-vector attribute with an info, since UV maps are 2D.
    - **A constant `texCoord2f`** is a constant primvar, not a UV map.
    - **Constant normals** apply their value to every point.
    - **The bridge's one `untransferred-primvar` code is split by severity.** What nothing in Blender reads (text, `skel:` primvars) is `unread-primvar` at info. What Blender could read but can't hold is `untransferred-primvar` at warning.
    - **`proscenium_` is reserved for attributes as well as ID properties.**
  - **Left to A3:** holes, subdivision, creases, and orientation, which aren't primvars, and the classification of whole meshes.
- **A3, the mesh classification** (2026-11-21; holes, subdivision, and double-sidedness with the user). `geometry.md`'s introduction names it the mesh translator's support file. [Mesh Classification](../spec/support/geometry.md#mesh-classification) gives each case's outcome, with [Mesh Cases](../spec/support/geometry.md#mesh-cases), [Subdivision Surfaces](../spec/support/geometry.md#subdivision-surfaces), and [Face Subsets](../spec/support/geometry.md#face-subsets). Rows MCLS-03 to MCLS-58 trace them, and XFORM-15 and XFORM-16 the nonfinite-transform rule in `transforms.md`. M9's milestone gains notes on hole faces, double-sidedness, and opacity.
  - **With the user:**
    - **Holes** are kept as ordinary faces and marked by the face attribute `proscenium_hole`, with a `hole-faces` warning, so M9 may hide them in materials. Since OpenSubdiv's holes only leave faces undrawn, keeping them leaves their neighbors' subdivided shape unchanged.
    - **Subdivision** is a Subdivision Surface modifier with viewport levels 0 and render levels 2, and adaptive subdivision on, which brings Cycles renders closer to USD's limit surface. Blender 5.2 has it on the modifier (`use_adaptive_subdivision`, off by default, dicing at 1 pixel in screen space; checked in the bpy wheel), and only Cycles reads it.
    - **Both sides are shown,** without a diagnostic, and the plan holds `doubleSided` for M9.
  - **My choices, for review:**
    - **No mesh fails.** Every mesh that can't be drawn becomes a placeholder, as other untranslated content does, so "fails" has no cases.
    - **A face of fewer than three corners is left out** (`invalid-faces`), not the whole mesh. `PxOsdMeshTopology::Validate` rejects the whole topology for one (checked in the bpy wheel's `pxr`), so the planner checks counts itself before calling it.
    - **A bad tag drops only its kind.** Holes, creases, corners, and rule tokens are validated apart from faces and points, so a bad crease never turns a drawable mesh into a placeholder. A crease between unjoined points passes USD's validation (checked), and is skipped silently, since no edge can hold it.
    - **`bilinear` is the modifier's Simple type with flat faces,** and `loop` Catmull-Clark with an approximation, since Blender has no Loop.
    - **Subsets assign the same whatever their family's type.** A family breaking its type is reported, and no assignment depends on `UsdGeomSubset::ValidateFamily`, which rejects a partition authored only as time samples.
    - **A nonfinite world transform hides its copy at that time code** (`invalid-transform`). It's a pipeline rule, so it's in `transforms.md`, not the mesh translator's file.
    - **Codes are warnings, not errors.** The bridge's `invalid-mesh`, `invalid-primvar`, and `invalid-subset` were errors; here invalid data is a warning, as `invalid-instancer` is, since the rest of the scene still synchronizes.
  - **Where it follows the bridge:** validation of counts, indices, and Blender's index range; `faces-left-out`; reversing left-handed faces keeping the first corner; overlapping subsets resolved by name; point-element subsets ignored.
  - **Left to C's probes, unmeasured here:**
    - Blender's conversion from a crease value to sharpness, which sets USD's sharpness mapping. Blender's source suggests sharpness 10c², not checked.
    - Whether Blender interpolates corner attributes other than UV maps linearly on a subdivision surface. If so, `all` is exact for them, as the classification says, and otherwise every rule is approximate.
    - The cost of a level-0 modifier on every object at ALab's scale, against the baselines, measured with and without it.
    - Adaptive subdivision in a Cycles render of ALab: its time and memory at the default dicing, and whether it honors creases, corners, and the boundary and UV rules as the fixed levels do.

- **A4, the M4 cases against the matrix** (2026-11-21). No case changes what sharing, partitioning, or batching does, so no M4 prototype reruns.
  - **Shared prototype, Equal content:** unchanged. A3 adds a Subdivision Surface modifier to each object of a subdivision surface, which could have split sharing: D13 found that a modifier per copy makes Blender evaluate each copy apart from its mesh's other copies, and Solid's frames 24% longer. An ad hoc probe in the bpy wheel (Blender 5.2.2, one run, 5,000 objects sharing one 2,000-face mesh, `evaluated_depsgraph_get`) found that a level-0 modifier keeps one evaluated mesh: 1 distinct evaluated mesh and position buffer among 50 copies sampled, as without modifiers, re-evaluation 0.038 s against 0.036 s, and peak memory 398 MB against 388 MB. Adaptive subdivision on gave the same. Its control at level 1 gave 50 distinct meshes and 1,609 MB. Not measured: viewport frame times, which need the binary and a window, and render, where each object subdivides its own copy at render levels 2. C measures both on ALab against the baselines. The modifier's settings, set from the scheme and tags, are on objects, so A6's batch key gains them.
  - **Named UVs:** the case's Blender domain changes from "point for vertex" to corners, as A2's UV-set row has it. A Blender UV map is a 2D vector on corners, so a point-domain one wouldn't be one. The bridge already stored every UV set on corners (`mesh_builder.cpp`), so the prototypes M4 ran used corners, and the row was wrong, not the prototype.
  - **Mesh display color:** unchanged. Its domains are A2's, and `displayOpacity` is the color's alpha (A3).
  - **Inherited display color, Instance primvars for materials:** unchanged. Only constant primvars inherit (A2), and constant primvars are ID properties or instance attributes as the cases say.
  - **Face assignments:** unchanged. Face Subsets (A3) assigns as the case says, faces left out take their subset indices with them, and no assignment depends on the family's type.

- **A5, UV-set names** (2026-11-21; the record with the user, settled 4). [Supported Geometry](../spec/support/geometry.md#supported-geometry) already said what the setting does. It now also gives the glob grammar, `*` and `?` only, which both the C++ planner and Python can match the same way without a regex library, and the record field `uv_set_names`, normalized as the purposes are. Rows GEOM-15 and GEOM-16 trace them, and DECISIONS.md "UV-set names" records the field joining version 1 in place, replacing the migration it named. Left to A7: the change-matrix row for the names changing, and to B4: the field in `RequestedSettings`, `set_settings`, and the planning settings.

- **A6, sharing and identity** (2026-11-21; the batch key with the user, settled 6). [Mesh Content](../spec/support/geometry.md#mesh-content) says what a mesh's content key covers, traced by MCON-01 to MCON-11. DECISIONS.md "Geometry sharing" gains M8's criteria and the batch key, and "Representation roles and resource identities" says how a shared mesh's and a batch's identities derive from them.
  - **The content key is everything the mesh translator draws,** as Blender holds it, subdivision modifier settings and `doubleSided` included, as M4's baseline keyed scheme and sidedness. So the plan diff compares one key per copy for its mesh (E1), and the batch key gets the modifier's settings, which A4 asked for, through the content key.
  - **My choices, for review:**
    - **A mesh whose content varies over time keys on its source as well,** and shares only among its own prim's copies. A shared mesh caches its varying values once for all its copies (M4 E4), and two meshes equal at the synchronized time code may differ at a cached one, which would need splitting them in a cache call. On ALab this keeps the 355 meshes whose points vary from sharing across prims.
    - **Coincident repeats rank by source entity,** not copy order, so the batch key and identity don't depend on the plan's order (ROLE-02). Today's `batch_groups` ranks them by copy order, which D1 changes.
    - **No identity survives reopening** (ROLE-06), keeping M5's choice: the first synchronization after reopening replaces shared meshes and batches once.
    - **`doubleSided` is in the key though M8 shows both sides,** so M9 can cull without changing what meshes share.
  - **The key's cost** (with the user): P8 keys in tiers, a cheap key, then a lazy hash, then equality, and skips keying where nothing can be shared, so the key costs in proportion to what might be shared. B5 measures it.
  - **Changes from today:** M6's provisional key was the source path, so only a prototype's copies shared. Equal meshes of different prims now share, which `test_planner_instancing.py`'s expectation changes with (B7).

- **A7, the change matrix's mesh rows** (2026-11-21). [The change matrix](../spec/change-matrix.md) gains rows for:
  - points, topology, normals and non-constant primvars, subsets, and subdivision settings, orientation, and `doubleSided`;
  - constant primvars' values and signatures, and constant display color;
  - UV-set names;
  - batched copies moving, changing key, and crossing the minimum, and a batch's mesh replaced at an unchanged key.

  Its Actions gain M8's local updates, and when a mesh is updated in place rather than replaced. Its Discovery gains a suggested note: the source-info filter dirties the mesh fields Hydra never flags as time-varying when they have time samples, as the bridge did for subsets' indices. M8's entry leaves Owned by Later Milestones. Rows CHG-33 to CHG-46 trace the additions, and CHG-03's quote follows its rewording.
  - **My choices, for review:**
    - **A mesh is updated in place when nothing else can see it** (with the user). Sharing comes from deduplication, so a mesh's users are exactly the copies of equal content, and an edit usually moves them all to one new content together. Then only the changed attributes are written, and the mesh takes the new content's identity. It is replaced instead when its users split between contents, when another mesh already holds the new content, when an unmanaged user holds it (CHG-06), and when its topology changes, which would clear and rebuild its geometry anyway. Publication keeps the old values, from the held plan, to restore it if it fails. E4 measures a points edit on ALab and on the large-array scene both ways.
    - **A batch whose static content changes is rebuilt,** since its key, and so its identity, changes. M4's matching instead kept the published batch holding the most of a group's old members and moved its prototype onto the new mesh. Rebuilding costs a batch's few carriers and its points mesh, and keeps identities derived from content (ROLE-04). A batch whose key is unchanged, including a time-varying mesh's batch at another time code, keeps its carriers and prototype (E3).
    - **A constant primvar's value changing in a batch rewrites the batch's points,** and changing its name or type moves the copy to another batch, since only the signature is in the key (settled 6).

- **A8, fixtures** (2026-11-21), one per commit, in `fixtures/geometry/`, a module per fixture, over `scenes/geometry/`. Each generator yields its scene's outcomes, written out from the layer by hand, and a test per fixture in `bpy_free/` re-derives them from what the layer authors, by geometry.md's rules.
  - **`F-MESH-VALIDITY`** (`mesh_validity.usda`): a mesh per Mesh Cases row. It yields each mesh's form (drawn, a box, a marker, or not drawn), its codes, its copies, and where a case checks them, the faces Blender keeps, their points in Blender's order, primvar values on faces and corners, subset faces, holes, and `doubleSided`. Cases: placeholders, once per prim, faces left out, as authored, holes, and a nonfinite transform.
    - **What the scene can't hold:** more points than Blender's 32-bit indices, which would take 2^31 points. WrappingCounts covers MCLS-10's corners instead: counts summing to 2^32, which wraps to its empty indices in 32 bits. More points is left to a planner unit test in B.
    - **Found writing it:** a `double3[] points` opinion on a Mesh reports the schema's `point3f[]` type through `UsdAttribute.GetTypeName()`, and its value is a `Vec3dArray`, so the test tells a points type by its value. An empty slice of a `VtIntArray` is `None` in Python.
    - **Only the isolated layer synchronizes it,** since WrappingCounts could make a planner that sums counts in an `int` read past its arrays.
  - **`F-PRIMVAR-MATRIX`** (`primvar_matrix.usda`): meshes on one two-quad grid, each primvar a case. Every category's types, every interpolation, indexed and not, normals of each domain and on a subdivision surface, UV sets with no UV-set names and with `st` and `uv*`, display color and opacity, the rules' failures, constant primvars of each kind, and constants inherited from an ancestor. It yields each primvar's Blender attribute (name, type, domain) or ID property, its values where a case checks them, and its code. The test's oracle classifies each authored primvar by the rules and then the first matching category, and converts its values as Blender holds them, independently of the stated outcomes. Cases: categories, domains and indexing, rules, constants, UV sets, and display colors.
    - **The spec fixed, from writing it:** the Sizes rule now covers non-constant primvars only, since a constant primvar's array is its one value; the Points row names the `points` attribute, so a `point3f[]` primvar such as `rest` is a float vector; and the Constant row no longer lists asset paths, which Text, matching first, takes at any interpolation.
    - **Found writing it:** `.usda` writes a quaternion real part first, as Blender's (w, x, y, z) is, while `GfQuat` holds its imaginary part first, so the reordering is of Hydra's buffer, not of the text. A schema attribute such as `displayColor` reports its schema's type whatever is authored, as `points` does, so the oracle reads the strongest spec's type. Names starting with `.` can't be authored in USD, so the reserved `.` prefix has no case.
    - **Not covered here:** PVAR-13, varying values on a subdivision surface, is `F-SUBDIVISION`'s; PVAR-22, one diagnostic per prim across its copies, needs instanced copies, which `F-BATCHES` has.
  - **`F-GEOM-SUBSETS`** (`geom_subsets.usda`): a mesh per Face Subsets case on one four-quad grid, its subsets binding materials M9 will translate. It yields each mesh's slots (the mesh's own binding, then its valid subsets by name), each face's slot at time codes 0 and 10, and its codes. The test assigns faces by Face Subsets from what the layer authors, at each time code, and checks the family's type the same way. Cases: assignment, problems, and the time-sampled partition.
    - **Checked in the bpy wheel:** `UsdGeomSubset::ValidateFamily` rejects TimeSampledPartition ("Number of unique indices at time DEFAULT does not match the element count"), though each of its samples is a partition, and a family whose type isn't authored reads as `unrestricted`. The test keeps the first as a check, the reason no assignment depends on it.
  - **`F-SUBDIVISION`** (`subdivision.usda`): a mesh per Subdivision Surfaces case on one four-quad grid with a raised center point: each scheme and USD's fallbacks, creases per crease and per edge, sharpness of 10 and more, corners, a crease no edge holds, tags USD rejects and unknown tokens, each boundary and face-varying rule, smooth triangles, varying and face-varying primvars, and a mesh with three inexact mappings. It yields each mesh's modifier (type, boundary and UV smoothing), shading, creases and corners as USD sharpness, codes, and the reasons its one `approximated-subdivision` names. The test decides which tags USD rejects with `PxOsdMeshTopology::Validate`, one kind of tag at a time, which is the spec's own definition. Cases: schemes, creases, invalid tags, and rules.
    - **Creases are stated as USD sharpness,** clamped at 10, which is Blender's crease 1. The crease values of the rest wait for C's probe of Blender's conversion, so the fixture doesn't guess the function.
    - **Checked in the bpy wheel:** the modifier's `uv_smooth` items are `NONE` (no smoothing, OpenSubdiv's `all`), `PRESERVE_CORNERS`, `PRESERVE_CORNERS_AND_JUNCTIONS`, `PRESERVE_CORNERS_JUNCTIONS_AND_CONCAVE`, `PRESERVE_BOUNDARIES`, and `SMOOTH_ALL` (OpenSubdiv's `none`); `boundary_smooth`'s are `PRESERVE_CORNERS` and `ALL`.
    - **Rows moved:** ABND-05, the bounds check's cage comparison, is a process row, so no case cites it; C3 runs the bounds check on this fixture. GEOM-02, authored normals and their fallback, is `F-PRIMVAR-MATRIX`'s, which has every normals case.
  - **`F-VARYING-MESH`** (`varying_mesh.usda`, 0 to 20, samples at 0, 10, and 20): points, topology, normals, and a primvar each sampled; topology that changes at 10 and returns at 20, with its corner and face values; a point count that grows and shrinks; a mesh invalid from 10 to 20; two equal varying meshes and two equal still ones. It yields what of each mesh varies, its form at each time code, the meshes that share, the synchronized time code, and three groupings of cached time codes, as `F-TIME-VARIATIONS` does. The test checks them at every sampled time code. Cases: varying content, forms over time, and sharing.
    - **Found writing it:** at the default time code an attribute authored only as time samples has no value, so meshes whose points or indices are only sampled are placeholders there, by Mesh Cases: MovingPoints, GrowingPoints, and the twins are markers, InvalidAtTen a box, and ChangingTopology, whose points are static, a mesh with no faces. The fixture states each mesh's form there rather than skipping the default time code, which synchronization accepts. A `.usda` attribute can't carry metadata on its time-samples line, so a sampled primvar declares its interpolation on a line of its own.
  - **`F-BATCHES`** (`batches.usda`, generator `geometry/batching.py`): copies of native instances of seven prototypes, each prototype's mesh content of its own. Trio, 3 copies, is a batch at the minimum, and Pair, 2, isn't. Gems has two coincident copies, so the repeat is an object. Each of Kit's two meshes is a batch of its own. Tinted's copies differ only in a constant's value and batch together; Twigs3's constant is an int, so it is an object; Shells4's color is blue, so it is an object. Six edits to the live stage move copies out and back: Trio3 recolored, which drops Trio below the minimum, and restored; Shells4 recolored to join; a value changed inside a batch; Twigs3's constant retyped to join; and Gems2 moved off its twin. It yields every copy, the first synchronization's batches, and each edit's. The test derives the batches from the stage by the batch key after each edit, ranking coincident copies by source path in 32-bit floats. Pebble's invalid primvar gives PVAR-22 its three copies of one prim. Cases: groups, picks and selection, edits (with CHG-39 to CHG-41 and CHG-43 to CHG-45), reopened, and once per prim.
    - **Found writing it:** a module named `batches.py` was shadowed by the `batches` generator the package re-exports, so the module is `batching.py`. Each `.usda` metadata entry needs a line of its own, even inside one pair of parentheses.
  - **`F-EDIT-SEQUENCE` gains M8's mesh steps** (`mesh_steps`, after M7's `steps`), on what the scene already draws: Group's meshes A and Renamed, whose equal content shares a mesh until A's first points edit splits it, and the Crate's Box, which both instances draw. Twelve steps make CHG-33 to CHG-41 and CHG-19: points edited on a shared mesh and on one only A uses, topology, normals, a float2 primvar, a subset, the scheme, the orientation, a constant primvar added and changed on Group, Renamed's constant display color, and the Box's points. `uv_set_name_copies` names the copies a change of UV-set names to `uv*` affects (CHG-42). `test_mesh_steps` checks each step's copies with their mesh content and inherited constants in their state, and that every change is in place. A case `mesh-steps` cites the rows, and the fixture joins M8.
    - **M7's tests are unaffected:** they apply only `steps`, and the scene gains no prim, so its initial copies, M7's eight Blender tests that walk the steps, and the plan-diff test stand. Adding prims would have changed what those tests expect; the meshes already in the scene sufficed.
  - **`F-APPEARANCE-CASES` gains M8's cases:** equal content (PVAR-05), named UVs with and without UV-set names (PVAR-06, GEOM-13, GEOM-14), and mesh display color (PVAR-07), and joins M8. Their rows already listed the fixture, and its scene, from M4, holds each case.

- **A9, oracles and M8 started** (2026-11-21), in two commits. Adding M8 to `started` asked for 154 oracles and a fixture for 16 behavior rows no fixture covered. The first commit adds the fixtures they lacked:
  - **`F-MESH-SHARING`** (`mesh_sharing.usda`, generator `geometry/sharing.py`), for SHARE-01 and MCON-01 to MCON-10: pairs of meshes outside instances, each a quad of its own width so no two pairs share, equal in content or differing in one aspect Mesh Content covers. Five pairs share: equal, equal once a repeated face is left out, equal once a left-handed face is reversed, equal held colors, and double values equal to float ones as Blender holds them. Six don't: a point, a subset's slot, an attribute, held colors, the scheme, and `doubleSided`. One pair differs only in what each copy holds, its transform, a constant primvar, its material, and its purpose, and shares. The test derives the groups from what the layer authors by Mesh Content's key. Cases: equal content, differing content, and per copy.
  - **`F-BATCHES` gains Flutter,** a prototype whose points are sampled at 0 and 10, drawn by three instances, for CHG-46: its batch keeps its key at both time codes, since a varying mesh keys on its source, while its mesh is replaced.
  - **MCON-08, hashes that collide, has no scene that makes a collision.** `F-MESH-SHARING`'s differing pairs show that unequal content never shares; that a collision doesn't either is left to the content table's own test in B5, which the second commit's oracle says.

  The second commit assigns the five rows left to fixtures that already hold them: BIND-11 and GEOM-16 to `F-PRIMVAR-MATRIX`'s uv-sets case, and MCLS-57 and MCLS-58 to `F-SUBDIVISION`'s schemes case and MCLS-40 to its creases case. Each of the 154 rows gains an oracle: each behavior row's names the fixture's meshes and what the display holds for them, the contract rows PVAR-01 and MCLS-01 name their decision records, and the process rows AINT-01, ABND-05, and ABND-06 name the checks. MCON-08's note says where the collision is checked. M8 joins `started`.

### Phase B — Mesh content in the snapshot and plan

1. **The schema-translator seam** (settled 7), as a refactor with no change in behavior that lands before any mesh content does:
   - `BuildPlan`'s copy loop becomes the copy pipeline;
   - M6's provisional `GeometryDescription` becomes the mesh translator's first content table;
   - placeholders and markers become the fallback translator;
   - the copy table names each copy's translator and content index;
   - the stub application layer draws through each translator's builder;
   - the check that keeps pipeline code out of translators lands.

   M6's and M7's tests pass unchanged apart from the renamed buffers. Measured: planning and an unchanged synchronization on ALab, against M7's.
2. **The snapshot copies mesh content:** `HdMeshSchema` (topology and subdivision tags), primvars, and GeomSubsets, with the source-info filter's flags for what Hydra never marks time-varying. Measured: capture time and the snapshot's heap on ALab, against 0.08 s and the bridge's 0.46 s.
3. **Validation** (GEOM-01, GEOM-11, DIAG-13): every index and count is checked before use, so no input can end the process. Each failure has a diagnostic code that DIAG's categories place, reported once per USD prim (DECISIONS.md "Repeated content diagnostics"). A mesh that fails becomes what MCLS says: a placeholder, or a mesh without the failed primvar or subset. An extent whose minimum exceeds its maximum on some axis counts as no extent rather than a box, for a mesh and for a placeholder, whose usable bounds MODEL-04 and MODEL-05 rest on: today a NURBS patch with no points at a time code gets USD's empty range, about ±3.4×10³⁸ inverted, which the plan passes on as bounds and the stub would draw as an enormous box (found in B1's review; it predates the seam).
4. **Conversion to Blender's layout** (P2): the faces kept and left out, holes, winding, normals, UV sets under the binding's UV-set names (the `uv_set_names` field in `RequestedSettings`, `set_settings`, and the planning settings), display color and opacity as float attributes, generic attributes, velocities, creases and subdivision tags, face material indices with slots from subsets (the slots' materials are M9's), and constant primvars as ID-property values.

   Its first commit, before conversion, adds **a source fact of each gprim's authored primvars**, which B3 found Hydra's data can't give (2026-11-26, with the user):
   - **Why:**
     - Hydra drops a `timecode[]` primvar's values and gives a `color4f[]` `displayColor` as an empty `color3f[]`. So `F-PRIMVAR-MATRIX`'s `untransferred-primvar` for them can't come from Hydra alone. No value, an authored empty array, and a schema primvar of another type all reach the plan as an empty array, so the No value rule (PVAR-48) leaves out all three without a diagnostic.
     - Primvar diagnostics leave the property path empty, since Hydra's names don't say which property a primvar came from (`normals` or `primvars:normals`).
   - **Suggested mechanism:** the mesh translator's `SourceFacts` lists the prim's authored primvars, as (name, property, authored type). `FactReadsProperty` covers `primvars:*` and `normals`, so adding, removing, or retyping a primvar dirties it. An authored type doesn't vary with time, so it needs no time-varying flag. With it:
     - an empty array whose authored type is wrong, or a primvar Hydra dropped, is `untransferred-primvar`;
     - an empty array of the right type stays silent under No value;
     - every primvar diagnostic, B3's `invalid-primvar` and `unsupported-primvar` and B4's, names the property.
   - **Left open:** inherited constant primvars live on an ancestor, and instance roots' constant primvars move to the instancer (B2), so they're absent from a prim's fact and their path stays empty. Walking ancestors to name them would cost more, which the measurement weighs.
   - **Not chosen:**
     - Guessing `primvars:<name>` costs nothing but is wrong for `normals` and for inherited or moved primvars. An empty path is better than a wrong one.
     - Reading the stage when a diagnostic fires would break the snapshot's isolation, since planning reads only the snapshot, on worker threads.
   - **Measured,** on ALab, with and without the fact, alternately, at one load:
     - capture time and the snapshot's heap, against B3's 142 to 211 ms and 430 MB;
     - the source-info filter's time while the chain fills, since the fact adds a walk over each gprim's properties, beside UsdImaging's own walk for its primvars. B2's `UnflaggedTimeVarying`, about 11 `ValueMightBeTimeVarying` queries per mesh, runs on the same path, and its share of B2's capture rise wasn't settled, so the measurement splits the filter's time between the two (B3's review).

     If the cost isn't small against capture, the fact can be narrowed, to the names and types Hydra loses, before conversion depends on it.

   **Its commits, in order** (2026-12-07, with the user), each one feature:
   1. **The authored-primvars fact,** above (done: `d6fa893`).
   2. **Topology:**
      - points, face offsets, and each corner's point, in Blender's order;
      - left-handed faces reversed;
      - faces using a point twice, or on an earlier face's points, left out (`faces-left-out`);
      - hole faces marked by `proscenium_hole` (`hole-faces`);
      - `doubleSided` held;
      - each kept face's and corner's source index, which the later commits map primvars and subsets through.

      Tested on `F-MESH-VALIDITY`'s kept faces, face points, hole faces, and `doubleSided`.
   3. **Material slots from subsets:** each face's slot index and the slot list, tested on `F-GEOM-SUBSETS`' face slots at both time codes.
   4. **Subdivision:**
      - the modifier's settings and smooth faces;
      - creases as `crease_edge` and corners as `crease_vert`;
      - `approximated-subdivision`, naming its reasons.

      `crease_edge` is on Blender's edges, so the planner gives the edge list itself, and the values line up with it. Tested on `F-SUBDIVISION`.
   5. **The `uv_set_names` setting** (BIND-11): the field in `RequestedSettings`, `set_settings`, and the planning settings, with the glob matching done alike in C++ and Python.
   6. **The primvar categories:**
      - each primvar as an attribute, its name, Blender type, domain, and values, with indexed ones expanded onto their domain;
      - normals, UV maps, display color and opacity, velocities, accelerations, colors, floats, vectors, quaternions, matrices, and integers;
      - `untransferred-primvar` (from the fact's types), `unread-primvar`, `name-collision`, `narrowed-primvar`, and `no-blender-equivalent`.

      Tested on `F-PRIMVAR-MATRIX`, with and without UV-set names. If it grows too large, it splits into the attributes' layout and their diagnostics.
   7. **Constant primvars and the object color, per copy:** constant primvars as ID-property values, the object color from constant `displayColor` and `displayOpacity`, and the display color a mesh holds when all its copies share one.
   8. **Tests widened to every code:** `VALIDATION_CODES` gives way to all of geometry.md's codes, and the fixtures' whole oracles are compared.

   The mesh translator's content table holds one array per field with an entry per content (settled 7), Hydra's own arrays where the layout is the identity (P3), each crossing to Python as a read-only buffer of Blender's types, as M6's buffers do: 1-D, but for an array of vectors, which crosses as Hydra's 2-D array and is viewed flat in Python. Each commit measures planning and the plan's heap on ALab, against B3's and the bridge's 904 MB, and the last records B4's totals.
5. **Content keys and sharing** (P1, P3, P8): The mesh translator's content replaces the provisional description, and copies share it by its key, keyed in P8's tiers. The phase measures keying before conversion against converting then sharing, how many of ALab's meshes end at each tier, the keying's total time against the capture baseline, and the hash's throughput on the large-array scene. It also measures holding Hydra's arrays against copying, by the plan's heap on ALab, against the bridge's 904 MB.

   From B3's review:
   - **A mesh's content depends on prims besides its own,** its subsets, which the translator reads from the whole snapshot (`TranslatorInput`). So its content key covers its subsets, and no shortcut that skips an unchanged prim keys on the mesh's container alone.
   - **Validation is reused,** cached by the identity of the mesh's and its subsets' containers, which a capture already keeps for unchanged prims, so a static mesh isn't validated again on each plan (B3 keeps nothing between plans). This matters most for cached time codes and playback.
   - **Arrays held in mapped files:** about 480 MB of ALab's snapshot is USD's zero-copy arrays in the crate files' mapped pages (B3's measurement, inferred from a run without zero-copy). Validation and conversion read them at different times, so the phase checks what USD does with them when a layer is reloaded or closed while a snapshot holds them, and whether a crate file rewritten in place changes them. If USD detaches them then, the measurement also counts that 480 MB moving to the heap.
6. **Parallel building and single large meshes** (P4): profile the contention, tune it, and measure on ALab and the large-array scene.
7. **M6's tests updated** for mesh content: `test_planner_instancing.py`, `test_planner_plan.py`, `test_planner_placeholders.py`, `plan_checks.py`, `plan_serialization.py`, and `test_planner_batch_groups.py`, with each copy's bounds read from its mesh.

#### Phase B log

- **B1, the schema-translator seam** (2026-11-23), a refactor that changes nothing a plan displays.
  - **The copy pipeline.** `BuildPlan` runs in three passes. It places each drawn gprim a destination shows: participation, the corrected world transform, and shear. It then hands each translator all of its copies in one call, in source order. The translator fills its own table in `Plan::contents` and gives each copy a content index, -1 for none, whose object then holds no data, and its diagnostics, which the pipeline reports once per USD prim. Last, it appends each copy's resources, correspondence entry, and copy-table elements. A prim's translator is chosen once, in `DrawnGprims` (`ChooseTranslator`). The registry, `planner/translators/translators.h`, is the static list: each translator is a struct of static members, listed once in a `std::tuple`, and one template turns a copy's translator index into its struct, per call, never per element. A translator's index is its place in that list, so `translator_names` and the copy table can't disagree.
  - **The translators.** `translators/mesh/` holds M6's description as `MeshContent`, keyed as before by its source path, with the `approximated-geometry` diagnostic. `translators/placeholder/` holds each placeholder's bounds, makes a marker for a copy with none, and reports `untranslated-type`. Both declare no schemas yet. `PlannedSchemas()` gathers theirs after the pipeline's, each once.
  - **The plan's surface.** `copy_translator_indices` and `copy_content_indices` replace `copy_geometry_indices` and `copy_placeholder_bounds_indices`. `Plan.translator_names` names each index. The mesh table is `mesh_contents` and `mesh_contents_at`, and the fallback's is `placeholder_bounds`. `BatchGroup.geometry_index` becomes `translator_index` and `content_index`, and a translator says whether its copies batch (`Batches`).
  - **The registry's public headers name no translator** (with the user, 2026-11-25). `translators.h` declares the operations by translator index and an opaque `TranslatorContents`, which the plan holds behind a pointer; the list of translator structs and their tables are in `translator_contents.h`, which only `translators.cpp` and `translator_bindings.cpp` include. Pipeline code including only the public headers can't name a translator's types, which the compiler enforces. `tools/translator_includes.py` checks the includes left: pipeline code includes only the public headers, and a translator none of the registry's others and nothing of another translator's. It matches each include by its file name, so no include path or MSVC's search of includers' directories hides one, and it reports a file name under `translators/` that isn't one of a kind.
  - **Names: a translator is a pair** (with the user, 2026-11-25). Its planner half, in `planner/translators/<name>/`, fills its content table, and its builder, in `synchronization/translators/<name>.py`, builds the datablock its copies draw, so both halves have the same path under `translators/`. Settled 7 suggested `schemas/`, which named what translators declare rather than what the directories hold. Each builder names its translator (`Builder.translator`), and `BUILDERS` is made from the builders, so the pairing is stated once, beside the builder; a test checks that every translator the planner names has one builder.
  - **Python.** `synchronization/translators/` registers a builder per translator name. `Builder.new` makes the datablock and `fill` fills it, so the pipeline tracks the datablock between them (TXN-08). `application.prepare` and `local_updates`' replacement meshes build through it.
  - **The checks.** `tools/translator_includes.py`, a pre-commit hook tested by `test_translator_includes.py`, allows pipeline code to include only the registry's headers, and no translator to include another's. Two import-linter contracts do the same in Python: the builders are protected behind their registry, and are independent of each other. Each check failed on a direct include or import added by hand.
  - **Tests.** M6's and M7's tests pass with the renamed buffers. The two failure-injection tests needed new patch sites, since builders now make meshes: `test_application.py` fails a builder's `fill` where it failed `application.corners`, and `test_application_failures.py` gives each builder a failing meshes collection beside the application layer's failing objects.
  - **My choices, for review:**
    - **Translator bindings live with the registry** (`translators/translator_bindings.cpp`). They add each table's properties to the plan's Python class, so `python_bindings.cpp` names no translator. The registry's header names every translator's table type, so pipeline code sees those types through it. The check covers direct includes only, as import-linter's contracts cover direct imports.
    - **Pipeline code reads bounds and content keys through the registry** (`local_bounds_at`, `content_keys_at`, `ContentBounds`), never a translator's table. This covers the plan diff's bounds, the stub's bounds meshes, keying, and capture verification. Capture verification compares each copy's translator, whether it holds data, its local bounds, and its content key. It previously compared the geometry description or the placeholder's bounds.
    - **Both translators' data resources keep the `bounds mesh` role** until C, which gives the mesh translator the shared `mesh` role. No role joins the vocabulary in B1.
    - **Keying a placeholder's change of form makes its box's mesh through the copy's builder** (`time_code_keying`), as preparation does. F replaces bounds keying with the values each translator declares a cached time code samples.
    - **A copy whose translator changes is rebuilt** (`DiffPlans`), since another translator's builder makes its datablock. Before, a Mesh retyped to BasisCurves with the same extent changed nothing in the diff; the stub hid it, since both draw the same box.
    - **Diagnostics keep source order.** Translators run after placing, so each copy's problems are held, placing's then its translator's, and reported in source order once every translator has run, as before the seam. `test_planner_placeholders.py` checks it, and fails if translators' reports are added as each runs.
    - **The registry checks each translation** before the pipeline indexes by it: a content index per copy, each -1 or in the translator's table (`Count`), and each diagnostic naming a copy it was given. A faulty translator fails planning with a RuntimeError rather than reading past a vector in Blender; a placeholder giving index 7 for a marker did.
    - **Keying decides a copy's form by its content, not its bounds.** A mesh with no extent has empty bounds and still has content, so keying it as moving gave it a marker and hid its mesh. The display looked the same, as both show no vertices, so `F-TIME-VARIATIONS` gains Drifts, such a mesh, and `test_cached_variation.py` checks it keeps its one object. This predates the seam. A review asked about a mesh whose bounds appear or vanish between the generation and a cached time code, which would key no box, or write eight corners onto a bounds mesh with no vertices. None was found: a mesh with no extent authored has none at any time code; a blocked sample, the default time code with only samples authored, and a NURBS patch with no points all give a box; and a cache call refuses a stage edited since its generation. `_forms` states the assumption, and F replaces bounds keying.
  - **Not the bridge's.** The bridge has no seam: one module builds its meshes beside its placeholders. Nothing here follows it.
  - **Measured** ([record](../feasibility/runtime-record.md#the-schema-translator-seam-m8-phase-b)), on ALab against the branch's base, alternately, at a load average of 24 to 40. Planning took 17 to 33 ms in both, `prepare` 752 ms against 775 ms, and an unchanged synchronization 108 ms against 154 ms, within M7's range (103–235 ms). Memory was the same. No baseline regressed. The measure scripts had to be fixed first: they put only `src/` on Blender's path, which hasn't held `proscenium_sync` since the package split.
- **B2, the snapshot copies mesh content** (2026-11-25). Nothing reads it yet, so no plan changes.
  - **Tested with B3** (with the user, 2026-11-25). The snapshot is opaque to Python, and the plan shows no mesh content until B3 reads it. So B2 is its own commit, without tests of its own, and B3's tests cover what it captures, through validation's forms and codes. Those tests include a time change reaching each field Hydra doesn't flag, and an incremental capture equal to a full one. The suite passes unchanged.
  - **What a capture copies depends on the prim's Hydra type** (`PlannedSchemas(type)`). Every prim gets the pipeline's schemas. An instancer also gets its primvars, whole: its instances' transforms, and the constant primvars of instance roots, which Hydra's instance aggregation moves onto it as per-instance primvars (checked: two instance roots' `rough` became the instancer's `rough`, `[0.1, 0.2]`). Settled 6's batch key and B4's constant primvars read them. A mesh gets its mesh schema and all its primvars. A GeomSubset gets its subset schema. Other prims get no primvars: Hydra's flattening gives every prim the constant primvars it inherits (checked on an Xform and on subsets), and a curve's points are a placeholder's that it never reads. Each schema is copied whole with `HdMakeStaticCopy`. An indexed primvar lists only its unflattened values and indices (checked), so it is copied without being flattened.
  - **A translator declares more** (settled 7, items 1 and 6). `Schemas()` lists its schemas per Hydra prim type. `SourceFacts` gives what the source-info filter adds for it, in a container under its name inside `prosceniumSource`, and `FactReadsProperty` names the properties those facts read, which the filter's listener dirties. `UnflaggedTimeVarying` names Hydra's locators that it reads, that may vary at a prim, and that Hydra never flags, which the filter flags so that `SetTime` dirties them. The placeholder translator declares none of these.
  - **The mesh translator's facts,** each a UsdImaging attribute data source, so it reads at the chain's time:
    - a subset's `familyName`, which Hydra drops, so every family's subsets appear alike (checked);
    - a mesh's `subsetFamily:materialBind:familyType`, for B3's `invalid-subset`;
    - an authored `doubleSided` on a gprim other than a mesh. Hydra's implicit-surface filter gave a cube's and a sphere's authored true as false, and kept a plane's (checked), as M1b found.
  - **What Hydra flags on a time change,** checked in the bpy wheel through the bridge, on one scene with each field sampled at 0 and 10. A time change dirtied `holeIndices`, `faceVertexCounts`, `faceVertexIndices`, primvar values, and primvar indices. It didn't dirty orientation, `subdivisionScheme`, `doubleSided`, `cornerIndices`, `cornerSharpnesses`, `creaseIndices`, or `interpolateBoundary`. M1b found no subdivision tag flagged, and UsdImaging doesn't flag subset indices. Edits to orientation, the scheme, `doubleSided`, corners, and the boundary and face-varying rules were dirtied, and so was one to a subset's indices, but not one to a subset's `familyName`. So the mesh translator flags a mesh's orientation, scheme, `doubleSided`, and every subdivision tag but holes, plus a subset's element type and indices, wherever `ValueMightBeTimeVarying` holds.
  - **Checked ad hoc,** by how many prims a capture at 10 copied after one at 0: for a mesh with only that field sampled, one each for orientation, scheme, `doubleSided`, crease indices, `interpolateBoundary`, and a subset's indices, and two for a prototype's mesh sampled in its orientation and drawn by two instances. The same held for edits to a subset's family name and a mesh's family type. The base tree copied none of them, apart from a cube's `doubleSided` edit, which its extent listener already caught.
  - **Found:** Hydra gives a subset whose element type is `edge`, `segment`, or `tetrahedron` an empty type, so B3 reads a subset without `typeFaceSet` as one whose elements aren't faces.
  - **Where it differs from the bridge, and why:** the bridge copied every prim's primvars and the material schemas, and read `doubleSided` for every gprim. M8 copies by Hydra type, so only meshes and instancers hold primvars, and reads `doubleSided` only where it is authored on a gprim Hydra turns into a mesh. The bridge flagged only subset indices; M8 flags every field the check above found unflagged.
  - **Measured** ([record](../feasibility/runtime-record.md#mesh-content-in-the-snapshot-m8-phase-b)), on ALab against the branch's base, alternately, at a load average of 16 to 20.
- **B3, validation** (2026-11-26). The mesh translator reads each Hydra mesh into its record (`mesh_record.h`), with its `materialBind` subsets, and checks every count and index before anything indexes by it (`mesh_validation.h`), once per mesh, in parallel. A mesh that can't be drawn is declined, so a placeholder stands in. A failed primvar, subset, or kind of tag is left out of a mesh still drawn.
  - **Where B3 ends and B4 begins:** B3 reports what validation finds: `invalid-mesh`, `invalid-faces`, `invalid-mesh-tags`, `invalid-transform`, `invalid-primvar`, `unsupported-primvar`, `invalid-subset`, `unsupported-subset`, and `overlapping-subsets`. B4 reports what conversion finds: `faces-left-out`, `hole-faces`, the primvar categories' codes, and `approximated-subdivision`. B3's tests compare only its codes (`tests/support/mesh_forms.py`'s `VALIDATION_CODES`), and B4 widens them to all.
  - **Declining** (settled 7). A translator gives a copy it can't draw `kDeclined`, and the pipeline hands it to the fallback translator, which the registry lists last (checked by a `static_assert`). Its copy is marked `chosenTranslatorDeclined`, so the placeholder adds no `untranslated-type` of its own: the decliner's diagnostic says why, with the placeholder as its fallback description. So an invalid mesh's copies are the placeholder translator's in the copy table, and its builder draws them.
  - **Tests:**
    - `isolated/test_mesh_validation.py` plans `F-MESH-VALIDITY` in a fresh process, as A8 decided, and checks each copy's form, each mesh's codes once at its first copy, and each placeholder's fallback description.
    - `bpy_free/test_planner_mesh_validation.py` checks `F-PRIMVAR-MATRIX`'s, `F-GEOM-SUBSETS`', `F-SUBDIVISION`'s, and `F-VARYING-MESH`'s forms and codes, each named primvar once, at each sampled time code. One chain moves through `F-VARYING-MESH`'s time codes and back, and each of its plans must equal a fresh chain's, which covers B2's flags. With the filter's flags disabled that test failed at 10, and it passes with them.
  - **My choices, for review:**
    - **Hydra gives no value, an authored empty array, and, for a schema primvar, a value of another type all as an empty array.** The plan showed it for a `displayColor` of `color4f[]` and for primvars authored only as time samples, at the default time code, and `F-MESH-VALIDITY` records it for `double3[]` points. So the record treats each of them as no value. Two spec changes follow. [Mesh Cases](../spec/support/geometry.md#mesh-cases) makes points missing, empty, or of another type a placeholder, alike (MCLS-07's quote). Before, empty points without faces were drawn as a mesh, which Hydra can't tell from missing ones. A new rule in [Rules for Every Primvar](../spec/support/geometry.md#rules-for-every-primvar), No value, leaves out a primvar with no value or an empty array without a diagnostic (PVAR-48). Without it, `F-VARYING-MESH`'s primvars authored only as time samples were `invalid-primvar` at the default time code.
    - **A nonfinite world transform leaves its copy out of the plan** (`invalid-transform`), as XFORM-15's oracle says: no object. A cache call adds the copy at a time code where its transform is finite, as it adds any element that first appears there (CACHE-01).
    - **Usable bounds are decided in the prim reader:** an extent that isn't finite, or has a minimum past its maximum, is none, for meshes and placeholders alike. `F-MESH-VALIDITY` gains InvertedExtent, an invalid mesh whose extent is USD's empty range's shape, which is a marker.
    - **One diagnostic per code per prim,** naming the first problem found, apart from primvars and subsets, which get one each. The message names the primvar. Its property path is left empty: Hydra's names don't say which property a primvar came from, such as `normals` against `primvars:normals`.
    - **Checks of M8's own, not `PxOsdMeshTopology::Validate`,** which rejects a whole topology over a face of fewer than three corners, and the `none` scheme. The tag checks follow `Validate`'s rules, and `F-SUBDIVISION`'s oracle, which runs `Validate` one kind of tag at a time, agrees on every mesh. P4's comparison of their cost on one large mesh is B6's.
    - **A mesh with the `none` scheme validates only its holes, scheme, and orientation,** since USD gives its other tags no meaning, which `F-SUBDIVISION`'s oracle also says.
    - **A family's type is checked against the subsets read,** after those not of faces or past the faces are ignored. `overlapping-subsets` is reported in B3, from the same pass, though B4 assigns the slots.
    - **The pipeline's prim reader reads primvars only for instancers,** which instancing reads. The mesh translator reads its own from each prim's frozen container (`PrimRecord::dataSource`). This undoes B2's 2 to 10 ms of reading meshes' primvars twice.
  - **Fixtures:**
    - `F-VARYING-MESH` gains six meshes, each varying one field Hydra never flags: orientation, scheme, a boundary rule, creases, `doubleSided`, and a subset's indices. Each is valid at 0, invalid at 10 where it can be, and valid with another value at 20. It also gains a case, `unflagged-fields`, citing MCLS-20, MCLS-53, and PVAR-48, and `codes(path, time_code)`. B4 checks `doubleSided` and the values at 20.
    - **Fixed in `F-VARYING-MESH`:** ChangingTopology's `cornerValue` declared no interpolation, so it read as constant, though its comment calls it a corner value. It is now `faceVarying`.
  - **Found, for B4:** Hydra hands over a `timecode[]` primvar with no value, and a `color4f[]` `displayColor` as an empty `color3f[]`. So B4 can't report their `untransferred-primvar`, which `F-PRIMVAR-MATRIX` expects, from Hydra's data alone. B4's first commit adds a source fact of each gprim's authored primvars for it, which also names primvar diagnostics' properties (Phase B, item 4).
  - **Not the bridge's:** the bridge validated in `mesh_validation.cpp` with `Validate` plus its own checks, and failed meshes whole with error codes. M8 keeps its index and count checks, adds faces left out and tags dropped by kind, and makes every code a warning (A3).
  - **Measured** ([record](../feasibility/runtime-record.md#mesh-validation-m8-phase-b)), on ALab across loads (23 to 27 against B2's 16 to 20): planning took about 3 to 9 ms more, using 4.2 to 4.9 cores against 2.0 to 2.6, and ALab reports no validation diagnostic. Capture took 142 to 211 ms against 81 to 87 ms, under the bridge's 0.46 s, and the snapshot held 430 MB against 16 MB, under the bridge's 904 MB plan. USD's mesh arrays total about 795 MB, and one run without USD's zero-copy arrays held 893 MB, so about 480 MB of them stay in the crate files' mapped pages. Planning took 2 to 10 ms more. Both baselines rose, as mesh content had to raise them, and both stay under the bridge's.
  - **Review** (2026-12-07):
    - **Fixed: a face one subset lists twice was reported as an overlap.** `ValidateSubsets` counted each index, so one subset listing face 0 twice gave `overlapping-subsets`, though `UsdGeomSubset::ValidateFamily` accepts it in an unrestricted family. Each face now counts once per subset, and a repeated index still breaks a `partition` or `nonOverlapping` family (`invalid-subset`), as `ValidateFamily` says. [Face Subsets](../spec/support/geometry.md#face-subsets)' Overlaps says so (MCLS-59), and `F-GEOM-SUBSETS` gains RepeatedFace and RepeatedNonOverlapping. The fixture's own oracle had the same miscount, fixed too.
    - **Fixed: a primvar of an interpolation USD doesn't define passed unchecked.** Hydra passes such a token on as authored (checked: `bogus` reached the snapshot), and its element count was "any". Only a constant primvar now skips the count, and an unknown interpolation is `invalid-primvar`, so B4 never indexes by one. [Rules for Every Primvar](../spec/support/geometry.md#rules-for-every-primvar)' Sizes says so (PVAR-49), and `F-PRIMVAR-MATRIX`'s Invalid gains unknownInterpolation.
    - With either fix disabled, its test in `test_planner_mesh_validation.py` failed, and passes with it.
    - **A nit fixed:** the mesh translator's fact container's name is a static token, not made per prim in the parallel read. Left: `Finite` builds a row per element, 16 per copy, which clang-tidy's bounds checks rule out reading by pointer.
    - **Left for later phases,** each in its item: content keys covering subsets, reusing validation, and the arrays in mapped files (B5); splitting the filter's time between `UnflaggedTimeVarying` and B4's fact (B4); copying primvars per prim (E2); diagnostics per copy (G).
    - **Noted:** `source_facts.cpp` includes the registry, which includes no pipeline header back, as settled 7's translator facts need: the filter asks the registry what each translator adds.
- **B4, conversion: its first commit, authored primvars as a source fact** (2026-12-07). The mesh translator's `SourceFacts` adds `authoredPrimvars` to each gprim that authors a primvar: three token arrays in step, each primvar's Hydra name, the property with an authored value it is read from, and the type name of its strongest spec. Plain values, since none varies with time. A prim now carries several of the translator's facts. `FactReadsProperty` covers `primvars:*`, `normals`, `velocities`, and `accelerations`, so adding, removing, or retyping one dirties the facts, and so does a value edit, which the listener can't tell apart.
  - **Which property Hydra reads** (checked on a scratch scene by which size each `invalid-primvar` reported): `primvars:normals` over `normals`, as UsdGeomMesh specifies, unless it is only declared or blocked, when Hydra reads `normals` (found in review), but the point-based `velocities` and `accelerations` over primvars of those names, which Hydra never reads, even with the attributes unauthored. The fact follows it.
  - **A schema attribute's type name is its schema's,** whatever is authored (checked: a `color4f[]` `displayColor` reports `color3f[]`, and a `float3[]` `normals` `normal3f[]`), so the fact reads such an attribute's strongest spec. Conversion reads the types, for `untransferred-primvar`; this commit reads only the properties.
  - **A primvar diagnostic names its property** (with the user): an absolute path on the copy its diagnostic names, `/World/Mesh.primvars:displayColor`. A translator gives it relative to its copy's prim, and the pipeline's aggregator makes it absolute as it names the first copy. `SummarizeRepeatedDiagnostics` groups a problem by the property's name, so the same problem on many prims stays one, and the diagnostic counting the rest names no property, as it names no source. A constant primvar the mesh inherits names none (PVAR-50, in [Rules for Every Primvar](../spec/support/geometry.md#rules-for-every-primvar)' Diagnostics).
  - **Tests,** in `bpy_free/test_planner_mesh_validation.py`: each of `F-PRIMVAR-MATRIX`'s `invalid-primvar` and `unsupported-primvar` names its property; a mesh added authoring normals, velocities, and accelerations both namespaced and not names the property whose size each reports, as do two whose `primvars:normals` is only declared or blocked, which name `normals`, and an inherited constant primvar names none; and the same problem on fourteen instanced prototypes lists each copy's own property, the count naming none.
  - **Measured** ([record](../feasibility/runtime-record.md#authored-primvars-as-a-source-fact-m8-phase-b)), on ALab against the branch's base, alternately, at a load average of 13 to 18. Capture took 135 to 142 ms against the base's 131 to 143 ms, and the snapshot held 428 MB against 425 MB. Timers around the filter's parts, in a tree never committed, gave the fact 65 to 112 ms of thread time per capture and `UnflaggedTimeVarying` 22 to 28 ms, over about 8 cores. So the fact isn't narrowed.
  - **Left open,** as the item says: an inherited constant primvar, and one Hydra's instance aggregation moves onto an instancer, name no property.
- **B4's second commit, topology** (2026-12-07). `mesh_topology.h` lays out each drawn mesh in Blender's order, in the parallel pass that reads and validates it. The mesh content gains `points`, `face_offsets` (each face's first corner, as Blender's `loop_start`), `corner_points`, `hole_faces`, and `double_sided`.
  - **Faces left out:** a face of fewer than three corners (B3's `invalid-faces`), and, as `Mesh.validate()` deletes them, a face using a point twice and one on an earlier kept face's cycle of points in either winding (`faces-left-out`, once per prim, naming the first in source order). Each face's cycle is put in one form, from its least point toward the lesser of its neighbors, and hashed, and only faces with equal hashes are compared.
  - **Checked in the bpy wheel** (Blender 5.2.2, with edges built by `from_pydata` and without, by `foreach_set` and `update(calc_edges=True)`): `Mesh.validate()` deletes a face that rotates or reverses an earlier face's points, and keeps one on the same points in another cycle, a quad (0, 2, 1, 3) after (0, 1, 2, 3) and a pentagon permuted the same way. So geometry.md's "either winding" is exact. The bridge, and `F-MESH-VALIDITY`'s oracle, compared sorted point sets, which leaves out a face Blender keeps. The oracle now compares cycles, and the fixture gains PermutedFace, such a pair, both kept (MCLS-13's oracle). With sorted sets in the planner, the test failed on PermutedFace.
  - **Holes:** when validation keeps a mesh's holes, each Blender face is marked by its source face, with `hole-faces`. When no kept face is a hole, as when a mesh has none or every hole face is left out, `hole_faces` is empty, so there is no attribute, and there is no `hole-faces` (found in review). `F-MESH-VALIDITY` gains LeftOutHole, whose only hole face repeats an earlier one, and its oracle reports holes only on kept faces.
  - **The layout** (`MeshLayout`) holds each Blender face's and corner's source index, which commits 3 and 6 map subsets and primvars through. The plan doesn't hold it, since Blender doesn't read it. When no face is left out and the mesh is right-handed, the layout is the identity, held as empty vectors, and the corner points are Hydra's `faceVertexIndices` itself (P3).
  - **Points cross without a copy.** The content holds Hydra's `VtVec3fArray`, which crosses to Python as a 2-D buffer, and Blender's `foreach_set` rejects that ("Array length mismatch", checked in the bpy wheel). So the binding gives Hydra's array as it is, and Python views it flat with `memoryview(points).cast("B").cast("f")`, a 1-D `'f'` buffer over the same storage that `foreach_set` accepts ([Buffer transfer](../feasibility/runtime-record.md#buffer-transfer)). The planner's boundary rule says so (the planner's AGENTS.md): a flat array made in C++ over Hydra's storage would need VtArray's underscore-named foreign data source and an owning raw pointer. A test reads a plan's points after the plan is collected.
  - **Tests,** in `isolated/test_mesh_validation.py`, against the fixture: each drawn mesh's faces, with their points in Blender's order, derived from the faces the fixture says it keeps and the layer's topology, for every drawn mesh; its points as authored, as a read-only (N, 3) `'f'` buffer and through its flat view; its hole faces; and its `doubleSided`. `support/mesh_forms.py`'s `PLANNED_CODES` adds `faces-left-out` and `hole-faces` to the codes the geometry fixtures' plan tests compare.
  - **Where it follows the bridge:** reversing a left-handed face keeping its first corner, and comparing only faces whose hashes match. **Where it differs:** cycles rather than point sets, as checked above; Hydra's indices where the layout is the identity, where the bridge always copied.
  - **Measured** ([record](../feasibility/runtime-record.md#mesh-topology-in-blenders-layout-m8-phase-b)), on ALab against the branch's base, alternately, at a load average of 29 to 52. Planning took 95 to 144 ms against the base's 44 to 70 ms, on about twice the cores, and the plan held 41 MB against 4 MB, inferred to be mostly face offsets, since ALab leaves no face out and its right-handed meshes' corner points are Hydra's. Both regress B3's baselines, and both stay under the bridge's 0.24 s and 904 MB. Which part of the conversion costs the time wasn't timed. B6 profiles conversion (P4).
- **B4's third commit, material slots from subsets** (2026-12-07). `mesh_slots.h` gives each drawn mesh its material slots: slot 0 is its own binding, and each `materialBind` subset validation kept is a slot after it, by name (`material_slot_subsets`). Each Blender face takes the first kept subset by name holding its source face, or slot 0 (`face_material_slots`, Blender's `material_index`), mapped through the topology's layout, so a left-out face takes its subsets' indices with it. The slots' materials are M9's.
  - **No array when every kept face is at slot 0,** as with no subsets, or when every assigned face is left out, since Blender reads a missing `material_index` as 0.
  - **Validation's pass isn't reused.** `ValidateSubsets` finds each face's first subset to report overlaps, and conversion finds it again from the kept subsets. Keeping validation's per-face owners would hold a vector per mesh across the parallel pass for every mesh with subsets, against a second pass over subsets' indices, which only meshes with subsets pay.
  - **Tests:** `bpy_free/test_planner_material_slots.py` checks each `F-GEOM-SUBSETS` mesh's slots and each face's slot at both time codes, TimeSampledPartition's faces differing between them, and the buffer's type. `isolated/test_mesh_validation.py` checks ShortFaces' Kept subset holds Blender face 1, its source face 4, the source face 1 it lists being left out. With the last subset winning instead of the first, the first test failed on Overlapping.
  - **Where it follows the bridge:** overlaps resolved by name, and a face left out taking its subset index with it, as the bridge's `DuplicateFace` case did.
  - **Measured** ([record](../feasibility/runtime-record.md#material-slots-from-subsets-m8-phase-b)), on ALab against the second commit, alternately, at a load average of 16 to 33: planning took 84 to 100 ms against 88 to 102 ms, and the plan held 41 MB in both, so the slots cost nothing these runs tell apart.


### Phase C — Meshes in Blender

1. **Mesh datablocks from the plan** (P2, P5), through the mesh translator's builder: one per distinct content, in the shared `mesh` role with a content identity (ROLE-04), used by every copy's object. Custom normals, UV maps, color attributes, and generic attributes are written from the plan's buffers. Subdivision is a modifier on the control cage, as the classification says. Constant primvars become ID properties on objects. Measured: the first synchronization on ALab, its Blender writes broken out by fixed and per-element cost, and its undo step against 300 MB.
2. **Sharing assertions** (SHARE-01, PVAR-05): equal meshes share a datablock, and meshes that must differ don't.
3. **The bounds check on mesh content** (ABND-04 to ABND-06, AINT-01): each copy's evaluated points under its world transform, a subdivision surface as its cage, and approximations within its extent.
4. **The M5 failure-injection tests,** rerun with geometry writes.
5. **Picks against surfaces:** the Source Select tool casts with `scene.ray_cast` for meshes, keeping its own test for placeholders and markers, the nearer hit winning.
6. **M7's application tests updated:** a mesh's copy drawn as its mesh. `test_time_varying.py` waits for E.

### Phase D — Batches

Batching groups copies in the copy pipeline, by the batch key the pipeline builds and each translator's additions to it (settled 7). A carrier instances whatever its prototype's builder made.

1. **Batch partitions from `Plan.batch_groups`:**
   - a points mesh carrying each instance's matrix, element, selection state, and per-instance primvars;
   - a carrier per selection state its instances hold, over one shared node group;
   - the prototype, the shared mesh.

   Groups are keyed by the batch key in DECISIONS.md "Geometry sharing" (A6), with coincident repeats ranked by source entity rather than copy order, and identities derive from it (ROLE-04). The manifest places the roles, and `copy_partitions` gains their flags. The phase measures a batch's write cost against the objects it replaces, and M4 D14's minimum of 3 is checked against M8's mesh content.
2. **Correspondence through batches** (ICON-37, INSP-05): `resolve_pick` uses the hit's matrix to find the instance. The per-batch lookup is suggested as an index on the instances' float32 matrices, built once per shown display, rather than a nearest search per pick, measured against the 50 ms budget at ALab's largest groups.
3. **Selection through carriers** (ICON-38, P7): writing selection states moves instances between carriers, so no object shows both selected and unselected elements. The interaction checks (`support/interaction_checks.py`) run on a batched display.
4. **Reopening** (ROLE-06): a synchronization after reopening replaces batches and shared meshes whose identities weren't persisted.

### Phase E — Incremental refresh of meshes and batches

1. **The plan diff compares each copy's content by its translator's key** (P6, settled 7), naming copies whose mesh changed apart from those that moved. A copy whose object stays keeps it, and its mesh is updated in place or replaced, as [the change matrix's Actions](../spec/change-matrix.md#actions) say. A shared mesh an unmanaged user holds is replaced, not mutated (OWN-08).
2. **Reuse between plans** (P3): a mesh whose captured containers are unchanged reuses the previous plan's content without converting. A capture copies a dirty mesh's or instancer's primvars schema whole (B2), per prim rather than per locator, so a mesh whose points alone vary reads all its primvars at each time code; the phase measures it on ALab's animated meshes against copying only the dirtied locators. A mesh rebuilt with an equal topology reuses its validation, layout, and equal attributes. The phase measures both against M4's 0.493 s and 0.070–0.091 s.
3. **Batches update as a unit** (P7): matrices and states rewrite the points, and carriers and the prototype stay. A copy moving between a batch and an object of its own repartitions both.
4. **Tests on `F-EDIT-SEQUENCE`'s pattern** for each mesh row of the change matrix. Each result equals a clean rebuild, and each step rewrites only the affected meshes and batches. Measured: an unchanged synchronization against 78 ms, and a points edit, a topology edit, and a batched move on ALab, with a points edit also on the large-array scene, updated in place against replaced (A7).

### Phase F — Cached time codes of meshes and batches

1. **Varying meshes** (XFORM-07, GEOM-10), as the values the mesh translator declares a cached time code samples (settled 7): points that vary are cached as position attributes per cached time code. Topology that varies is cached as a mesh per sample, with obsolete topology-dependent data discarded. Primvars that vary are cached on their domain. Flags Hydra never marks time-varying are found by comparing plans.
2. **Cached batches:** carriers cache their points' matrices, destinations, and primvars, so batched copies may appear, vanish, and move.
3. **Tests:** `test_time_varying.py` checks each sampled time code's points and topology as USD gives them. Measured: a cache call, a cached frame's first visit and revisit, memory, and the `.blend`'s size.

### Phase G — Runtime costs

On ALab, `updates-1000`, `updates-10000`, and the large-array scene, with repeated runs in the Blender binary, recorded in the runtime record:

- the baselines' measures, each against M8's result;
- the held plans' memory under the byte bound (settled 3);
- picks and selection on batched displays;
- diagnostics on a heavily instanced invalid prototype: the mesh translator gives each copy its prim's diagnostics, strings and all, so the aggregator can count copies per report, which costs copies × diagnostics (B3's review). Reporting once per prim with a copy count would remove it.

Regressions get a fix or an accepted reason.

### Phase H — Close

1. **Notes for M9 to M13** in their milestone files: material slots and per-face assignment for M9, per-instance primvars through batches for M10, retirement of shared meshes for M11, and the noted costs for M13.
2. **Close the decision log,** render the matrix, and confirm the exit condition: safe supported geometry at any supplied time code, matching the support matrix, with correspondence intact through batches.

## Working agreements

- Work happens in the git worktree `.claude/worktrees/m08-geometry`, on branch `m08-geometry`. The user stages, commits, and pushes.
- Planning docs state requirements; mechanisms are suggestions for the milestone that settles them.
- Evidence claims only what a check tested; single runs and inferences are labeled.
- The bridge is read before each item for its lessons and measured costs (settled 1). The phase log says where M8 follows it or differs from it, and why.
- No windowed tests unless a phase needs one; screenshots sparingly.
