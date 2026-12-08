# Tests

What is tested and what passing means are defined in [docs/testing/strategy.md](../docs/testing/strategy.md) and [docs/testing/acceptance.md](../docs/testing/acceptance.md). Which requirements exist, and which milestone delivers each, is in the [requirement-to-test matrix](../docs/testing/requirements-matrix.md). This file covers how the test tree is organized and how to use it.

## Running

```sh
uv run pytest -n auto                 # everything, in parallel worker processes
uv run pytest -n auto -m bpy_free     # one layer: bpy_free, blender, or isolated
uv run pytest tests/blender/test_smoke.py -k undo   # a single file or test, serially
```

Environment variables:

| Variable | Effect |
|---|---|
| `BLENDER` | Path to the Blender binary for the isolated layer's binary runs. Without it, the platform default install path is tried. |
| `PROSCENIUM_REQUIRE_BLENDER` | Binary runs fail, rather than skip, when no binary is found. Set in CI. |
| `PROSCENIUM_ALAB_ROOT` | [ALab example production scene](https://dpel.aswf.io/alab/) checkout location. Tests marked `alab` are skipped without it. |
| `PROSCENIUM_TEST_TEMP_ROOT` | The directory the tests' temporary files go under: pytest's `tmp_path` directories and the throwaway Blender user dirs. It is created if missing. Unset, they go in the system's temp dir. Point it at a directory excluded from on-access virus scanning: deleting a run's files is several times slower when each deletion is scanned. Each worktree has its own `.env`, so set it in each worktree's `.env`, or in the shell's profile. |
| `PROSCENIUM_TEST_SLOTS` | The number of [CPU slots](#cpu-slots) that every session on the machine shares. The default is the P-core count, or on a processor without core types the physical cores, as xdist's `-n auto` counts them. `0` turns the pool off, so tests run with no thread limits. |

Variables can also be set in a `.env` file at the repository root (gitignored; copy `.env.example`). The root conftest loads it; variables already set in the environment take precedence.

### CPU slots

Sessions in several worktrees share the machine's cores through a pool of CPU slots, one per P core, in `$TMPDIR/proscenium-pytest-slots/` ([support/cpu_slots.py](support/cpu_slots.py); the design is in [the plan](../docs/plans/test-cpu-slots.md)).

- **Slots per test:** a test holds a slot from its setup to its teardown. `-n auto` starts one worker per slot, so a session alone never waits for one. Sessions running together share the slots, and a session takes back the slots another frees when it ends.
- **Thread limits:** a test runs with as many threads as slots it holds, and never fewer than two, so its parallel code always runs on more than one thread. In the worker, the limit is OpenUSD's Work's, which Blender's threads share. The isolated layer's processes get the same limit: the binary through `--threads`, the wheel through `runner.py`. Other processes get it in `PROSCENIUM_TEST_THREADS` and `OMP_NUM_THREADS`.
- **Tests that use more threads:** mark them `@pytest.mark.cpu_slots(4)`, or `cpu_slots("all")`. Such a test takes more slots only if they're free when it starts. `cpu_slots(4, minimum=2)` waits until it holds at least two. The `cpu_slot_count` fixture says how many slots it got.
- **Throttled runs:** the session warns if macOS runs it at background QoS, as `taskpolicy -b` does, since such a run is many times slower.
- **Locks:** a slot is held by locking its file: `flock` on macOS and Linux, and `LockFileEx` on Windows. The OS releases a process's locks when it exits, so a crashed worker frees its slots. Where the directory can't be locked, the session warns, and tests keep their thread limits but share no slots.

## Choosing a layer

Layers are named for what a test runs in, not for how much it covers: unit and integration tests can live in any layer. Each test lives in one layer directory and automatically gets that directory's marker. A test outside the layer directories is a collection error.

| Layer | Runs in | Use it for | Cost per test |
|---|---|---|---|
| `bpy_free/` | Plain Python that reads and writes no Blender data, so it needs no reset. The wheel's bundled packages (e.g. `pxr`, `MaterialX`) are used freely. | Anything that doesn't need Blender: USD evaluation and planning, fixture generators, docs consistency. Prefer this layer. | ms |
| `blender/` | The bpy wheel, in a process each worker reuses, reset before every test | Code that reads or writes Blender data: registration, save/reopen, undo, datablocks | ~30 ms reset |
| `isolated/` | A fresh process per test: the bpy wheel, or also the Blender binary, in the background or with a window | Behavior that needs a fresh process: input that could crash native code, real startup and file loads with handlers, extension install, process-wide state that a reset can't undo; smoke tests that must also pass in the binary users run; and drawing and input events, in a window | ~0.85 s (wheel), ~1.2 s (binary), ~10 s (window) |

Start in the cheapest layer that can express the test. Move a test to `isolated/` only when the blender layer's reset can't give it a clean, honest starting point.

Extra markers, added per test: `alab` for tests that need ALab (`PROSCENIUM_ALAB_ROOT`), and `slow` for long-running tests.

## Contents

```
tests/
├── AGENTS.md                 rules for agents writing tests
├── conftest.py               layer markers, the alab skip, a throwaway Blender user dir, the CPU slots plugin
├── bpy_free/                 tests that run without Blender
│   ├── bpy_blocker.py        imports modules in a fresh interpreter with Blender blocked, for test_no_blender_imports.py
│   ├── plan_checks.py        the planner's plans at a time code, PlannedDrawnCopy values by source, and their corners within the bounds tolerance
│   └── plan_serialization.py       every part of a plan as plain values, and a script printing a scene's plan from a fresh process
├── blender/                  in-process bpy-wheel tests
│   ├── conftest.py           reset + clean-baseline check per test; `extension` fixture
│   ├── published_state.py          the whole published generation and the file's datablocks, compared around a failure
│   ├── blender_state.py              the reset, baseline check, and cleanup
│   ├── removal_failures.py   removals that fail for chosen datablocks
│   └── transaction_failures.py  synchronizations whose steps fail as the transaction fixtures say
├── isolated/                 fresh-process tests
│   ├── conftest.py           `wheel`, `runtime`, and `hydra_bridge` fixtures
│   ├── harness.py            run_isolated: starts the fresh process, returns the body's result
│   ├── runner.py             the script the fresh process executes
│   ├── windowed_runs.py      when a windowed test runs: in CI always, locally once what it covers changes
│   └── bodies/               functions run inside the fresh process
├── support/                  helpers used by more than one layer or by fixtures/
├── tools/                    scripts for inspecting fixtures; not tests
└── fixtures/                 bespoke USD fixtures
    ├── registry.py           the named contract fixtures
    ├── declarations.py       the types a registry entry declares: Fixture, Case, Operation, Outcome
    ├── source_access.py      generators for F-DIRTY-LAYER, F-PRIVATE-STAGE, F-CACHED-STAGE, F-REATTACH, F-MULTI-BINDING
    ├── interaction.py        generators for F-KIND-HIERARCHY, F-NESTED-SELECTION, F-UNIVERSE-MEMBERSHIP
    ├── appearance.py         generators for F-APPEARANCE-CASES, F-NESTED-STRESS, and point instancers
    ├── schema_version_cases.py            the generator for F-SCHEMA-VERSIONS, and its test schema
    ├── transaction.py        generators for F-FAILED-SETTINGS, F-PUBLICATION-FAILURE, F-PREPARATION-CLEANUP-FAILURE,
    │                         F-RETIREMENT-FAILURE, F-APPLICATION-FAILURE, F-SOURCE-CHANGE, F-CACHED-TIME-CODES
    ├── evaluation.py         generators for F-TRANSFORMS, F-UNITS-UP-AXIS, F-VISIBILITY-PURPOSE,
    │                         F-UNSUPPORTED-CONTENT, F-POINT-INSTANCERS, and seeded transform hierarchies
    ├── incremental.py        generators for F-NO-OP-REFRESH, F-SAME-VALUES, F-UNMANAGED-USER
    ├── edit_sequence.py      the generator for F-EDIT-SEQUENCE
    ├── time_variations.py    the generator for F-TIME-VARIATIONS
    ├── geometry/             M8's mesh fixtures, a module per generator, and their registry entries
    │   ├── common.py         the stage's root, a mesh's form, and sets of diagnostic codes
    │   ├── validity.py       F-MESH-VALIDITY
    │   ├── primvars.py       F-PRIMVAR-MATRIX
    │   ├── subsets.py        F-GEOM-SUBSETS
    │   ├── subdivision_surfaces.py  F-SUBDIVISION
    │   ├── varying.py        F-VARYING-MESH
    │   ├── batching.py       F-BATCHES
    │   ├── sharing.py        F-MESH-SHARING
    │   └── registry_entries.py      their entries in the registry
    ├── production_like.py    the smaller generated CI fixture
    ├── wrap_comments/        long_lines.py, a Python source of too-long comments and docstrings for tools/wrap_comments.py
    └── scenes/               static layers the generators copy
        ├── __init__.py       the Scene index and copy_scene
        ├── scene_graph/      prim_kinds.usda and nested_instances.usda, for the scene graph's prim tree; not contract fixtures
        └── property_viewer/  property_kinds.usda, with a weaker sublayer and a value clip, for the property viewer's
                              property list; not a contract fixture
```

### `conftest.py` (root)

- Marks each test with its layer, so `-m bpy_free` selects `tests/bpy_free/` without per-test markers.
- Skips `alab` tests without `PROSCENIUM_ALAB_ROOT`.
- Points `BLENDER_USER_RESOURCES` at a temporary dir per worker, so neither the wheel nor any Blender subprocess touches the developer's real Blender configuration.
- With `PROSCENIUM_TEST_TEMP_ROOT` set, makes that directory pytest's temp root (`PYTEST_DEBUG_TEMPROOT`) and the Blender user dir's parent.
- Loads `support/cpu_slots.py`, which holds each test's [CPU slots](#cpu-slots) and sets its thread limit.

### `bpy_free/`

Tests here read and write no Blender data, so they skip the blender layer's reset. They don't import Blender's modules either, though nothing checks that for the tests themselves.

What is checked is that the bpy-free code works without Blender ([import layers](../packages/README.md#import-rules)). A test and import-linter's contracts prove it, and neither depends on what a worker has already imported:

- `test_no_blender_imports.py`: `proscenium_sync`, `proscenium_sync.results`, `proscenium_ui`, `proscenium_ui.scene_graph_widget`, `proscenium_ui.property_viewer_widget`, and every `proscenium_sync.planner`, `proscenium_sync.source_access`, `proscenium_ui.widget_model`, `proscenium_ui.scene_graph_widget.prim_tree`, and `proscenium_ui.property_viewer_widget.property_list` module import in a fresh interpreter with Blender blocked.
- `test_sync_api.py`: `proscenium_sync`'s `__init__.py`, which imports without Blender, loads its API from the units its `__init__.pyi` gives type checkers, which share no name. `blender/test_sync_api.py` loads them and checks the names.
- `test_import_contracts.py`: every import-linter contract that forbids Blender's modules lists the same modules.

Blender modules are recognized by origin rather than a name list: anything loaded from the bpy wheel's package dir (except its bundled site-packages, with third-party packages such as `pxr` and `MaterialX`), and anything that can't be found without `bpy`, such as `mathutils`, which bpy's C code creates (see `bpy_blocker.py`).

The compiled plan names references explicitly: `BatchGroup.copy_indices` and
`Plan.copy_object_resource_indices` contain indices, while `Plan.copy_world_matrices` contains world matrices.
`plan_checks.PlannedDrawnCopy` uses the same distinctions when the plan tests compare drawn copies with USD.

The native capture records use `sceneIndex`, `timeCode`, `hydraPath`, `hydraPrimType`, and
`flattenedWorldMatrix` to distinguish scene indices, USD time codes, and Hydra coordinates. Instance copies carry
`instanceContext` and `instanceWorldMatrix`; cache invalidation uses revision counters. The prototype's captured
snapshots and plans expose their time code as `time_code`.

The prototype plan diff maps each new resource to its old counterpart through `previous_mesh_indices`,
`previous_material_indices`, and `previous_object_indices` (`-1` means no counterpart).
`changed_object_indices`, `repointable_object_indices`, and `transform_changed_object_indices` address the new
plan; `removed_previous_object_indices` addresses the old plan.
Prepared updates name their `staging_collection`, `next_display`, `created_objects_by_index`,
`retained_object_updates_by_index`, and `retired_resources`; retained batches distinguish replacement points
meshes from previous points meshes and state whether their prototype or element indices need updating.

### `blender/`

All blender-layer tests in a worker share one bpy-wheel process. The autouse `clean_blender` fixture, using `blender/blender_state.py`, does the following:

1. Before the test, it resets to Blender's empty factory state and asserts a clean baseline: neither the extension nor a widget (the scene graph's `proscenium_ui.scene_graph_widget.display`, the property viewer's `proscenium_ui.property_viewer_widget.display`) is registered, handlers match Blender's own, there is no data beyond the factory UI and one empty scene, `UsdUtils.StageCache` is empty, and no file-backed layer with unsaved edits is still loaded.
2. After the test, `clear_test_registrations_and_stage_cache()` unregisters the extension and the widgets, removes handlers the test added, and clears the stage cache.

A test therefore always starts clean, even after a failing test. If the baseline assertion fires, something escaped the reset; fix the reset rather than the test. `test_state_reset.py` shows that each kind of leftover is detected and removed.

The `extension` fixture registers the extension in-process from `src/` (not installed). It's unregistered afterwards even if the test doesn't do it. The `bindings` fixture gives a fresh `Bindings`, the process's bindings, which handles use, with the extension registered: the API's in-memory state (`proscenium_sync.runtime`) needs the synchronizer's load, undo, and redo handlers.

### `isolated/`

A test calls `run_isolated(runtime, body, function, tmp_path, **kwargs)` from `isolated/harness.py`. It starts a fresh process running `isolated/runner.py`, which resets to the empty factory state and calls `function(**kwargs)` from a module in `isolated/bodies/`. The test then asserts on the returned value.

- A **body** module runs inside Blender's Python, with no pytest. It can import `bpy`, `pxr`, `support`, `fixtures`, `proscenium` (from `src/`), and `tools/` modules. Its arguments and return value must be JSON-compatible. If it raises, the test fails with the traceback from the fresh process; if the process exits nonzero, even after returning, it fails with the process output.
- The **`wheel`** fixture is a fresh bpy-wheel process. Use it by default.
- The **`runtime`** fixture is parametrized over the wheel and the Blender binary. Use it for cross-platform smoke tests that should also pass in the runtime users run. The **`binary`** fixture is the binary alone, for a check another layer already makes with the wheel. Binary runs are skipped without a binary, unless `PROSCENIUM_REQUIRE_BLENDER` is set.
- The **`windowed_binary`** fixture is the Blender binary with a window that takes only simulated input (`--enable-event-simulate`), for what needs drawing and input events, such as the widgets' arrow keys (`test_list_keys.py`). Its body is a generator: each step simulates events with `Window.event_simulate`, and the seconds it yields let the window handle them before the next step; its return value is the result. The window starts from `--factory-startup`'s scene, with the splash turned off. On Linux it needs a display, so CI runs the tests under `xvfb-run`; Windows runners get Mesa's software OpenGL (the `window` input of `.github/actions/setup-blender`). Without a display, or a binary, it skips unless `PROSCENIUM_REQUIRE_BLENDER` is set.
  - Its window takes over the screen, so a local run skips a windowed test until what it covers has changed since it last passed (`isolated/windowed_runs.py`, by a hash of those files kept in pytest's cache). Its module names what it covers in its `windowed` marker, `pytestmark = pytest.mark.windowed(covers=(...))`, as paths from the repository root, a directory standing for every file under it; the test's own module and the layer's `conftest.py`, `harness.py`, and `runner.py` count too, and a covered path that's missing fails the test. It runs anyway in CI (where `CI` is set), when `PROSCENIUM_RUN_WINDOWED` is set, or when the command line names its module (`uv run pytest tests/isolated/test_list_keys.py`). With pytest's cache off (`-p no:cacheprovider`), it always runs.
- Each call gets its own Blender user dir under the test's `tmp_path`.
- The **`hydra_bridge`** fixture is the directory of M1b's compiled Hydra bridge (`tools/feasibility/hydra_bridge/`), which M4's prototype tests pass to their bodies. It builds the bridge from its sources once per run, into `build/hydra-bridge/` as `build.py` does; when nothing changed, the build only checks. `PROSCENIUM_HYDRA_BRIDGE` names a prebuilt one instead, as CI does on Linux, where the build must run on Blender's glibc floor.

The bridge's `SourceSelectionResolver` resolves picks and selections using a plan's correspondence and the live stage.
Its Python protocol is in `plan_types.py`; the reusable interaction checks exercise both display representations.
Picked entities name `source_path` and `floor_path`; source selections name `target_paths` and
`active_target_path`, in both the native bridge and the test adapters.

Frame capture returns a `frame_capture.CapturedFrameSequence`, whose `frame_capture.DisplayAspect` values name what varies.
Cached playback uses `keyframes.AnimationKeyWriter` and `mesh_caches.MeshHolderSynchronizationState`;
`CachedDisplay.observed_varying_aspects()` reports variation found during playback, and
`CachedDisplay.install_frame_change_handler()` connects playback to Blender's frame changes.

Cache records distinguish `base_attributes`, `latest_attributes`, and `varying_attributes` from
`whole_mesh_samples` and their `shown_sample_index`. Holder state names its object and mesh indices by holder;
captured sequences name their records by track and frame, and content identifiers by frame. Synchronization
results report `time_code`, `stage_durations_seconds`, and explicit track and mesh counts. `BlenderSelection`
holds `selected_element_indices` and `active_element_index`; carrier changes name carriers and their states.

The bridge's application helpers describe mesh attributes with `object_display.MeshAttributeData`, returned by
`object_display.mesh_attributes`. Updates prepare `object_display_updates.PreparedDisplayUpdate` for the object representation or
`batched_display_updates.PreparedBatchedDisplayUpdate` for the batched representation. Both use
`object_display_updates.DependentObjectUpdatePolicy` to decide whether objects using rebuilt data are repointed or replaced.

Current tests:
- `test_roundtrip.py`: save/reopen with persistent and transient `load_post` handlers, and the extension's own load handler dropping an attachment.
- `test_ci_fixture.py`: the CI fixture's inventory with the binary's `pxr`, under both payload policies.
- `test_extension.py`: installing, enabling, and disabling the zip (the `extension_zip` fixture) built by `tools/build/build_extension.py` in check mode (`sync=False`), which only reads `src/proscenium` and fails if its wheels or manifest are out of date with `uv.lock`, or the planner with its sources (run `tools/build/build_extension.py` to sync them). The workspace's packages load from the wheels Blender extracts from the zip, not from `packages/`, the planner among them, matching the host's USD version; disabling removes the handlers, record namespaces, and classes it registered, and the zip's manifest names this platform, as the synchronizer's wheel's tag does.
- `test_startup_registration.py` (windowed): the zip installed and enabled as `tools/launch_blender.py` installs it, in a user dir of its own, then a window opened on that dir, without `--factory-startup`, so Blender enables the extension at startup, before it loads a file, with `bpy.data` restricted: the extension stays enabled, and the output holds no traceback. It starts Blender itself rather than through `run_isolated`, whose runs start from `--factory-startup`, which ignores the preferences.
- `test_baseline.py`: M4's object baseline, the bridge and its `object_display.py`, and Phase D's batched alternative (`batched_display.py`, read from Blender's evaluated instances), each on `F-APPEARANCE-CASES` and `F-NESTED-STRESS`: one object per drawn copy and destination it displays in (one hidden object for a copy shown in neither), with its source and instance context; each face's material per destination, by its material purpose; meshes shared exactly among copies with equal mesh content, as USD computes it; each copy's world transform, in the plan and as Blender evaluates it (a sheared object through its parent empty, a sheared instance through its own transform), as `UsdGeom` computes it; each feasibility case's appearance values where the baseline stores them (display color and opacity, reader primvars, UV maps), and no string primvar on any object or instance, and each copy's display color as the active color attribute of the mesh Blender evaluates for it, by USD's primvar inheritance: the mesh's own, or a constant one every copy of its mesh has, and none for a copy whose constant color its mesh's other copies don't share, with no modifier (D10, D13), and groups below the batched display's minimum kept as objects; with Hydra's own transforms asserted still wrong under a reset stack inside an instance (OpenUSD #862).
- `test_update.py`: updating the baseline's display with the bridge's `object_display_updates.py`. Rebuilding one unit from the same plan, on `F-APPEARANCE-CASES` and `F-NESTED-STRESS` (one object, a shared mesh or material with its users repointed or replaced, an asset copy, and everything): preparation leaves the display untouched, and afterward it holds the same values, with new data exactly where the unit says, nothing left over, and an old mesh that an object outside the display uses kept intact. Updating by the plan diff after edits, on those fixtures and `F-UNIVERSE-MEMBERSHIP`: the display then holds what a fresh application of the new plan does, keeps exactly the data the diff matches, renumbers its objects, keeps the selection of what it keeps, links exactly the new display from publication on, and writes nothing when nothing changed, with each copy showing the display color a fresh application shows, and the display color modifiers a fresh application gives on the meshes the update builds. The edits run on both representations; on the batched display (`batched_display_updates.py`), they also check which batches keep their carriers, prototypes, and points, with a carrier for each state a batch's points hold, selected and placed as the state and its batch are (D14), and that each group keeps the batch holding the most of its members. Each runs with and without moves (M4 Phase E), which keep a moved object and set its matrix, except one that needs a shear parent or, under replacement, changed its data. Per-time-code snapshots (the bridge's `per_frame_display.py`, M4 Phase E) follow `cases/frames.usda` through frames set by `frame_set`, on both representations and policies, with and without moves, each step held to the same checks, and a step to the same frame writes nothing. A publication that fails at each of its links and unlinks in turn leaves the published display as it was, on both representations, and then succeeds.
- `test_point_instancers.py`: the bridge's point instancers (`build_plan`'s `point_instancers`, on by default, M4 Phase D) on the `point_instancers` scene, in both representations: one object or instance per point and prototype mesh, none for the instancer or an untargeted prototype, with the instancer and its point in the instance context, the world transform as built (in the plan and as Blender evaluates it), the mask's visibility, the per-point and constant primvars, and the bound materials; and with the setting off, one placeholder for the instancer. Picks on each shown copy resolve to its mesh and point, with the instancer as floor, and a selection mirrors exactly and reads back, by element.
- `test_detach.py`: detaching a display with the bridge's `detach.py`, after Blender-side edits, on `F-APPEARANCE-CASES`, `F-NESTED-STRESS`, and `F-UNIVERSE-MEMBERSHIP`, for both representations: it removes every `proscenium_` property, and the `proscenium_element` attribute on the batched display's points meshes, and keeps everything else, edits, placeholders, and Geometry Nodes instancing included, and the saved file reopens the same without the bridge, with as many instances evaluated.
- `test_frames.py`: the bridge's frame capture (`frame_capture.py`, M4 Phase E) over a range on `cases/frames.usda`, a layer over M1b's animation case: what varies along each drawn copy's objects (transform, visibility, mesh content, properties, placeholder bounds) as the scene is built, equal samples varying nothing, and at each frame exactly a fresh bridge's objects, each with the record its track holds there.
- `test_cached.py`: the bridge's cached display (`cached_display.py`, M4 Phase E) on `cases/frames.usda`, of objects or batched (`cached_batches.py`), built at frame 1 or 2, with and without prediction, with meshes whose topology varies cached as a mesh per sample (`whole_mesh_samples.py`), and with subframes visited, followed with and without `subframes`, with and without prediction: at each time visited by `frame_set`, the display as Blender evaluates it (transforms, visibility, properties, object colors, materials, and the viewport's mesh content and topology) holds what a fresh plan there does; each time synchronizes at its first visit only, a subframe showing its own time with `subframes` and its frame without; with `blend`, a time between cached frames shows float mesh attributes mixed linearly between fresh plans at those frames, and the rest, meshes cached whole included, as at the earlier one, with no key left on an input the whole meshes' group lacks; what the frames find varying is what the scene is built to vary, and what the bridge's capture with its time dependencies dirties adds only equal samples, and is what a real time change then dirties; that capture plans what a plain one does, and leaves the next capture's dirtied locators as they were; a mesh splits from others only when unpredicted; and an edit to the stage rebuilds the display at the next frame and synchronizes every frame again. The meshes whose topology varies are the ones that cache whole meshes. Batched, each track is shown by one holder, an object or a batch's point, whose points as the carrier's frames modifier gives them and whose instances hold what the fresh plan does; each batch holds the copies the scene's construction gives it, and its points vary in what those copies do while it holds them; a copy appearing later joins its batch, and one whose mesh or color comes to differ leaves it as an object, sharing the batch's mesh when only its color differs. A mesh's held display color varies and then goes (Flicker). Every check also runs with the meshes cached in a USD file that Mesh Sequence Cache modifiers read (`usd_mesh_sequence_caches.py`, E6), with no mesh cached whole; between cached frames, an attribute whose sizes differ, or a track another mesh shows at the later frame, holds the earlier one's. Saved and reopened in a fresh process with no bridge (`bodies/cache_reopening.py`), either display plays back its cached frames as fresh plans show them; with the USD file removed, the sequence display's varying meshes show the build's content, and the rest is unchanged.
- `test_plan_diff.py`: the bridge's plan diff after edits to the caller's stage, on `F-APPEARANCE-CASES`, `F-UNIVERSE-MEMBERSHIP`, and `F-NESTED-STRESS`: what each edit changes as the fixture is built (a transform, which it lists as moved, a prototype's points, a material, a constant primvar, visibility, removed and added prims, a payload unloaded and reloaded), and nothing when nothing is edited. Also that a plan reusing the previous plan's mesh builds (M4's D9), or their topology work and unchanged attributes (E4), is the plan built from scratch, after each edit, on those fixtures and the point-instancer scene, and that each rebuilt mesh reuses exactly what its edit left unchanged; and that separate processes plan the same content, in whatever order.
- `test_correspondence.py`: the baseline plan's correspondence on the interaction and appearance fixtures, at each time code they publish: its viewport display elements, each object's floor, and the browsing universe, against `support/interaction_oracle.py`.
- `test_interaction.py`: the headless interaction functions (the bridge's C++ correspondence and kind promotion, with a Python display component: the baseline's `object_display_selection.py`, or the batched display's `batched_display_selection.py`), by each check in `support/interaction_checks.py` on each interaction fixture, for both representations. The batched display's adapter reads what each carrier covers, and what a pick on it supplies, from the instances Blender evaluates it to, and checks after each mirroring that each batch has a carrier for each state its points hold, placed and shown alike, keeping those of the states it still held (D14). `test_select_tool_session` runs the source selection tool's session (`select_tool.py`, M4 Phase F) on `F-KIND-HIERARCHY`'s batched display: picks by what a ray cast returns select the fixture's kind targets, set, toggle, extend, and subtract combine picks, a box's element centers are USD's world bounds' centroids, unselectable managed objects hold no selection while the source selection is kept and shown again once selectable, and Blender's own selection, followed, becomes `selection_from_blender`'s.
- `test_stage_handle.py`: the planner's `StageHandle` keeps a stage alive until `release()`, then lets a stage its caller dropped expire, and never destroys one its caller still holds.

### `support/`

Helpers used by more than one layer or by `fixtures/`. A helper used by only one layer lives in that layer's directory instead.

| Module | Use it to |
|---|---|
| `cpu_slots.py` | The pytest plugin for the [CPU slots](#cpu-slots), which the root conftest loads: the `cpu_slots` marker, the `cpu_slot_count` fixture, and `SlotPool`. Tests don't call it otherwise. |
| `usd.py` | `open_stage_without_cache(path, load)`: open a stage that no stage cache can hand back. `binding_on_file(bindings, scene, root, ...)`: open a copied fixture and attach its stage under an independent key through `create_binding`. |
| `ownership.py` | `assert_ownership_matches_manifests()`: compare runtime ownership claims with claims independently read from every manifest. |
| `destinations.py` | `destination(handle)`: the collection holding a binding's records, its destination, found through its canonical record. |
| `blend.py` | `save_and_reopen(path)`: save and reopen the open file. Any bpy reference held across it is invalid afterwards. `collection_content(collection)`: a collection's objects as plain data (world matrices, parents, mesh geometry, and materials), read with bpy alone, to compare across a reopen or a process. `prim_name(datablock)`: the prim a managed object or bounds mesh is named for, after its generation and object index. |
| `binding_copy_operations.py` | `run_binding_copy_route(route, tmp_path)`: run one of `F-OWNERSHIP-AMBIGUITY`'s copy routes on a published binding "Shot". `records_by_name()`: every record in the file, with ID pointers as names, and each collection's objects, to check that detection changed nothing. `managed_object(prim)`: the published object named for a prim. |
| `manifests.py` | `key(name)`: a fixed entry key for an entry a test calls name, so assertions can name entries. `object_entry(datablock, entity, uses)`: an entry for a drawn copy's only object. |
| `offline_display.py` | `publish_by_hand(binding_id, destination, display)`: build `F-OFFLINE`'s saved display and record it as a publication would, since nothing publishes until M5. `expected_content(display)` is what `collection_content` reads from it. |
| `time_codes.py` | `sampled(fixture_id, variation)`: a time-varying fixture's [sampled time codes](../docs/testing/acceptance.md#sampled-time-codes) by kind, from the `TimeVariation` its generator declares, seeded from its fixture ID; `.time_codes` gives them all, the default time code (`None`) first. `production_scale=True` leaves out the authored and seeded samples. |
| `undo.py` | `push`, `undo`, `redo` an undo step, failing if none is available. Undo only from a pushed state: `undo_unpushed` pushes the current state first, for a test checking an operation pushed no step, since an undo over unpushed changes can read freed datablocks. `require_global_undo()` skips when global undo is off, where background-mode undo is unavailable (see the [feasibility record](../docs/feasibility/runtime-record.md#undo)). |
| `bounds_check.py` | The [Bounds Comparison Contract](../docs/testing/acceptance.md#bounds-comparison-contract)'s check, bpy-free: `model_bounds_mismatches(stage, time, planned, displayed, correction)` says where each model's display box in each destination, and each copy's displayed corners, differ from USD's, from the plan's `planned_copies` and USD's transforms and usable bounds under `conversion_correction`. In M7 a mesh copy is compared by its extent's corners, as a placeholder is; M8 compares points. |
| `blender_writes.py` | `observed_writes(monkeypatch)`: what the body writes to Blender data, for tests that a refresh writes nothing (AFF-03): the depsgraph's updated IDs over a view-layer update, and those whose transform or geometry it updated, the record writes through `id_property_records`, which the depsgraph doesn't see, and the IDs made, removed ones included, from the session_uids of two probe Texts. Uses bpy. |
| `clean_rebuild.py` | `clean_rebuild(bindings, stage)`: what a clean binding's first synchronization of stage displays, released after, and `display_state(binding_id)`: what a binding displays, each by value, for comparing a refresh with a clean full rebuild (TINC-01): the displayed copies and the manifest's shape, each entry's role, source entities, place, and the entries it uses. Uses bpy. |
| `refresh_checks.py` | `refresh_acting_on(bindings, handle, stage, monkeypatch, label, ...)`: refreshes a binding and checks it acts on exactly the copies a change-matrix case names, by source entity, updated, rebuilt, retired, or built, the display a clean binding's at the same time code and settings, and every other copy neither replaced nor written (TINC-01, AFF-01, CHG-01 to CHG-03, CHG-07); `entries_by_source(binding_id)` and `copy_object(entries)` read the manifest it checks. Uses bpy. |
| `displayed_copies.py` | `displayed_copies(binding_id, evaluated=False)`: what a binding's display shows of each drawn copy, for `bounds_check.py`: its source entity, hide flags, and vertices in world space, composed through its shear parent, its mesh's modifiers' output when evaluated. `unique_mesh_data_count(binding_id)`: the distinct meshes it draws, which the end-to-end checks record (ASTD-03). Uses bpy. |
| `mesh_forms.py` | `copy_forms(plan)`: each drawn copy's form, a mesh, a placeholder box, or a marker, by source path. `reported_codes(plan)`: how many diagnostics of each of `PLANNED_CODES`, the mesh codes the planner reports so far, it reports about each source. |
| `authored_faces.py` | `authored_faces(mesh)`: a USD mesh's faces as authored. `blender_face_points(points, left_handed)`: a face's points in Blender's order, reversed keeping its first corner for a left-handed mesh. |
| `interaction_oracle.py` | Expected results of the [interaction contract](../docs/spec/interaction-contract.md) on a fixture's live stage, from USD's own APIs: display elements, floors, the browsing universe, and kind-level targets. Its `ExpectedInteractionGeneration` holds those expected values for one time code. Checks of a representation's headless functions compare against it. |
| `recording_layout.py` | `RecordingLayout`: a stand-in for a Blender UI layout that records the labels, properties, operator buttons, and boxes a panel's draw function gives it, so the temporary UI's panels are checked headless. |
| `interaction_answers.py` | `answers(handle, stage)`: what a binding's `resolve_pick`, `displayed`, `highlight_targets`, and `select_targets` answer, each object named by its manifest entry key, which a save and reopen keeps, so answers compare across a reopening; `object_entry_keys(binding_id)` reads those keys. Uses bpy. |
| `interaction_checks.py` | The checks of a representation's seven headless interaction functions against `interaction_oracle.py`, written once and reused by M4, M7, and M10. A representation passes an adapter, an `InteractionTestDisplay`, that publishes generations of an interaction fixture's live stage; `CHECKS` names each check, and each check names its matrix rows. `SourceEntity` identifies a picked source and its instance context; `ResolvedPick` adds its selection floor. Uses bpy, so it runs where the display does. |

### `fixtures/`

Bespoke fixtures are the main correctness evidence ([acceptance.md](../docs/testing/acceptance.md#bespoke-fixtures)): small, generated by code, and deterministic.

Fixture records use `root_layer_path` (or `root_layer_paths`) for files and `world_matrices_by_source` for expected
transforms. Placeholder expectations distinguish `world_matrix`, `local_bounds`, and destination visibility;
copy outcomes distinguish `candidate_count` from `is_canonical`.
Fixture time variation names `authored_sample_time_codes`; sampled ranges distinguish `before_range`,
`after_range`, and `seeded_time_codes`. Production parameters name their depth `levels_per_bay`.

- **`registry.py`** lists every named contract fixture from [strategy.md](../docs/testing/strategy.md#named-contract-fixtures). Each entry has its stable ID, the milestones whose Tests section names it, and, once written, its generator. A fixture without a generator is a stub; its owning milestone adds the generator. Each entry also lists its **cases**: one run of an operation (synchronize, cleanup, detach, or remove binding) with a declared outcome (success, completed with issues, or failure), the matrix rows its assertions check, and its qualification phase, the highest phase among those rows. Tests select a case by fixture and name. `bpy_free/test_fixture_registry.py` fails if the registry drifts from strategy.md or the milestone files, and `bpy_free/test_fixture_cases.py` if a case cites a row that doesn't list its fixture, has the wrong phase, or leaves a started milestone's row unchecked.
- **Generators** are context managers that take a fresh directory:

  ```python
  with source_access.dirty_layer(tmp_path) as scene:
      ...  # scene.caller, scene.dirty, scene.disk_values, ...
  ```

  Entering writes the fixture and builds any in-process state, such as open stages, unsaved edits, or cache entries. Leaving releases that state. The yielded object carries the values the fixture is built to produce. Tests compare against those, not against recorded output.
- **`source_access.py`** has the generators for `F-DIRTY-LAYER`, `F-PRIVATE-STAGE`, `F-CACHED-STAGE`, `F-REATTACH`, `F-MULTI-BINDING`, `F-BINDING-STATE`, and `F-OFFLINE` (owned by M3), all over `scenes/source_access/`. `F-MULTI-BINDING` includes caller-opened file formats and an anonymous flattened stage whose root and session opinions can be evaluated after the files are removed. `F-CACHED-STAGE` covers both a separate ambient stage and an explicitly attached cached stage. Each docstring states what state it sets up, and `bpy_free/test_source_access_fixtures.py` checks that the generator actually produces it.
- **`binding_copy_cases.py`** has the generator for `F-OWNERSHIP-AMBIGUITY`: a source, and for each copy route the outcome the canonical-candidate rule gives it, derived from the rule and the route. `BindingCopyCase` holds each route's `CanonicalCandidateOutcome`. `support/binding_copy_operations.py` runs the routes, which are Blender operations.
- **`interaction.py`** has the generators for `F-KIND-HIERARCHY`, `F-NESTED-SELECTION`, and `F-UNIVERSE-MEMBERSHIP` over `scenes/interaction/`. Each yields the live stage and the results the scene is built to produce, written out by hand; `bpy_free/test_interaction_fixtures.py` checks that `support/interaction_oracle.py` derives the same results. `tools/show_interaction_fixtures.py` prints them (run it from the repository root as `uv run python tests/tools/show_interaction_fixtures.py`).
- **`appearance.py`** has the generators for `F-APPEARANCE-CASES`, the representation feasibility cases, and `F-NESTED-STRESS`, over `scenes/appearance/` (with the texture `grid.png`), and `point_instancers`, a point instancer for M4 Phase D's measurement, which isn't a contract fixture since the spec defers point instancers. Each yields the live stage and what its scene is built to display, written out by hand: sharing sets, display color and opacity, materials per destination and per face, the values primvar readers show, UV sets under UV-set names, for the stress fixture each drawn mesh's world transform, determinant sign, shear, and purposes, and for the point instancer each point's copies' world transforms, the invisible points, the per-point primvars, and the bound materials. `bpy_free/test_appearance_fixtures.py` checks them against USD's own APIs (`UsdGeom.XformCache`, `FindPrimvarWithInheritance`, `ComputeBoundMaterial` by purpose, GeomSubsets, `UsdGeom.PointInstancer`).
- **`schema_version_cases.py`** has the generator for `F-SCHEMA-VERSIONS`: records of a three-version test schema as ID properties store them (older, current, failed-migration, newer, invalid, and unreadable), and the `SchemaMigrationSample` dataclass they load as, with what loading each must give, plus binding configurations a newer extension or damage could leave. They are values rather than files. `blender/test_record_loading.py` loads them directly, and `blender/test_records.py` stores them in a scene to check save/reopen and that writing refuses to replace the newer and unreadable ones; `blender/test_bindings.py` stores the binding configurations and checks the binding refuses.
- **`transaction.py`** has the generators for `F-FAILED-SETTINGS`, `F-PUBLICATION-FAILURE`, `F-PREPARATION-CLEANUP-FAILURE`, `F-RETIREMENT-FAILURE`, `F-SOURCE-CHANGE`, and `F-CACHED-TIME-CODES` (owned by M5), and `F-APPLICATION-FAILURE` (M7's), over `scenes/transaction/`: four tetrahedra with authored extents, one moving over time codes 0 to 20, one from a sublayer, and one through a payload. Each yields a caller's stage, the transaction step where a test injects a failure (`SynchronizationFailureStep`), and the outcome the spec requires there; tests inject the failure by patching that step's module function. `F-SOURCE-CHANGE` also edits the sublayer in memory or on disk. `F-APPLICATION-FAILURE` names the kinds of failure only application detects (`ApplicationFailureKind`), injected partway through preparation. `bpy_free/test_transaction_fixtures.py` checks the drawn meshes, bounds, and world translations against `UsdGeom`, and the edits.
- **`incremental.py`** has the generators for M7's incremental-refresh fixtures over `scenes/incremental/`: `F-NO-OP-REFRESH`, one drawn copy of each kind M7's application makes (a mesh, a sheared mesh, a placeholder box, an empty marker, an invisible and a render-only mesh, a guide-only mesh that isn't drawn, and a prototype's mesh through two native instances). Each yields the live stage and each copy's source entity, instance context, shear, whether it is a placeholder box or marker, and destinations, written out by hand; and `F-SAME-VALUES`, a translate and a visibility sampled with equal values at different time codes, with the pairs of time codes at which nothing differs and which copies differ between any two; and `F-UNMANAGED-USER`, a placeholder box, a mesh, and a mesh nothing edits, which a test gives an unmanaged user of the box's bounds mesh, an unmanaged parent, and an unmanaged object in the destination, with an edit that grows the box and moves the mesh. `bpy_free/test_incremental_fixtures.py` checks them against `UsdGeom`.
- **`edit_sequence.py`** has `F-EDIT-SEQUENCE`'s generator, over `scenes/incremental/edit_sequence.usda` and its sublayer and payload: the drawn copies the scene starts with, by source entity and instance context, and a sequence of edits, one per change-matrix case, each with the source-affected prims and the copies a refresh after it updates in place, rebuilds, retires, and builds, written out by hand. It also gives what the settings and state cases need: the copies a payload policy or the guide purpose adds, the copies a cache call keys, a rewrite of the sublayer on disk for a reload, and a stage to attach in place of the live one. `bpy_free/test_edit_sequence_fixture.py` checks each step against the copies USD draws before and after it.
- **`time_variations.py`** has `F-TIME-VARIATIONS`' generator, over `scenes/time_variations/`: one drawn copy for each way M7's content varies over time (a transform, a shear that changes and one that appears, visibility, a placeholder's bounds that change and ones that appear and vanish, and a point instancer whose points appear, vanish, and change prototype). It yields the copies drawn at any time code, which are sheared and which placeholders are boxes, the ways each copy varies (`VaryingAspect`), and the groupings of time codes a test caches in. `bpy_free/test_time_variations_fixture.py` checks them against `UsdGeom` at every sampled time code.
- **`production_like.py`** is the smaller generated CI fixture: a deep organizational hierarchy, instanceable crate payloads with nested instanceable bolts, multi-material assets, and one non-instanced crate. `ProductionSceneParameters` sets its layout dimensions. `expected_inventory(params, load_all)` derives what each payload policy must compose. `bpy_free/test_production_like.py` checks that against USD, and also checks determinism and a pinned checksum. Change the checksum only deliberately, together with the generator or its assets.
- **`scenes/`** holds static `.usda` layers, one directory per scene. Each layer has a header comment saying what it's for. Write static content as files here, not as Python strings.
  - `scenes/__init__.py` indexes them: the `Scene` enum has one member per directory, and `copy_scene(Scene.SOURCE_ACCESS, tmp_path)` copies a scene's files into `tmp_path` and returns it. Generators copy a scene, then make runtime-specific edits through the Sdf API.
  - To add a scene, create its directory and add a `Scene` member. `bpy_free/test_fixture_registry.py` fails if the index and the directories differ, or if a layer lacks its purpose comment.

To add a named fixture's generator, write it in a module under `fixtures/`, set it as the fixture's `build` in `registry.py`, and add a test in `bpy_free/` showing it produces the state it claims.

## Rules

Tests run in parallel worker processes. USD stages and layers, stage caches, and Blender data are per process, so workers never share them, but files on disk are shared:

- Write only under the test's `tmp_path`, or `tmp_path_factory` for session-scoped fixtures. Never write into the repository, including `src/`, `dist/`, and the manifest.
- Copy scenes with `fixtures.scenes.copy_scene` before opening them; never open `fixtures/scenes/` in place. Pass the test's `tmp_path` as the destination.
- Use fixture generators in a `with` block, so their stages, edited layers, and cache entries are released.
- Within a worker, tests run one at a time, but a stage or layer a test keeps alive is visible to later tests. Don't hold USD objects in module globals or session fixtures unless they're read-only.
- Expected results come from the spec or from how a fixture is built, never from recording the implementation's output.
- Import modules from your own directory relatively (`from .harness import run_isolated`), and modules from other directories absolutely (`from fixtures import production_like`, `from support.usd import open_stage_without_cache`). Isolated bodies use absolute imports only: the runner loads them by file path, outside any package.
