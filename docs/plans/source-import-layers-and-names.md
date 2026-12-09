# Source import layers and names: plan

How `src/proscenium/` is arranged so its structure shows in the tree, and how its classes and functions are named. It changes no behavior apart from what the [Semantics](#semantics) section names, and adds no requirement. Where it and a spec file disagree, the spec file wins, apart from the API names this plan changes in the spec itself ([Spec changes](#spec-changes)).

## Import layers

`src/proscenium/` holds three packages: `bindings/`, what callers use; `binding/`, the bindings' code; and `core/`, the compiled core. The bindings' code and the core are separate packages, so the Blender-facing code and the core and its Hydra code change independently.

The code is in units, each a package or a single module, in import layers. A unit imports only from itself and from units in lower import layers, and the lowest import layer's units import only themselves:

| Import layer | Unit | Holds |
|---|---|---|
| 11 | `addon.py` | The extension's registration and its handlers, which drive `binding.runtime` and `api` |
| 10 | `interface/` | The extension's UI, which M12 replaces: the Source Select tool and minimal panels, importing only `bindings/` and `ui/`'s widgets |
| 2, 7–9 | `ui/`'s units | Widgets an add-on places in Blender's editors, their bpy-free models in import layer 2 and the lowest import layer ([`src/proscenium/README.md`](../../src/proscenium/README.md#import-rules) lists them) |
| 6 | `bindings/` | What callers use: the binding handle and the process's bindings ([Synchronization API](../spec/source-access.md#synchronization-api)) |
| 5 | `synchronization/` | The synchronization transaction and the application layer it applies plans with ([Synchronization Transaction](../spec/pipeline.md#synchronization-transaction)) |
| 5 | `interaction/` | The display component of the interaction contract: correspondence from Blender data, and Blender's selection ([Interaction Contract](../spec/interaction-contract.md)) |
| 4 | `binding/runtime/` | Disposable in-memory state built from the records ([Undo and Runtime State](../spec/lifecycle.md#undo-and-runtime-state)) |
| 3 | `binding/persistence/` | Versioned records in ID properties ([Persistence](../spec/lifecycle.md#persistence)) |
| 1 | `core/` | The compiled core: its C++ source and built module |
| 1 | `binding/source_access/` | The stages a binding reads its source from ([Source Access](../spec/source-access.md)), binding identifiers, the canonical-candidate rule, requested settings, and source-entity identifiers |
| 1 | `binding/results.py` | Results and diagnostics ([Diagnostics](../spec/pipeline.md#diagnostics)) |

Units reach each other through public modules and exported names. A package unit's `__init__.py` exports its public modules and names, its own or its modules', and nothing else, so a module it doesn't export is the unit's own; a module unit is public itself. Code in another unit imports a public module from its package and names each use through it, so calls read as `stage_tracking.BindingStageTracker` and `binding_records.read_configs()`. Where those uses would nest, as results' do in building a result from a diagnostic and its code, it imports the names from the module instead (`from ..binding.results import Diagnostic, DiagnosticCode, Result`), which reaches no further into the unit. A package whose callers need only a few functions exports those names, and one whose name needs no module of its own defines it, and callers name each use through the package (`synchronization.synchronize`) or import the names from it. Module names are unique across `src/proscenium/` and name what the module holds, so a use names its unit without repeating itself. `binding/__init__.py` imports none of its units, so importing a lowest-import layer unit never imports `bpy`. The lowest import layer holds what the `bpy_free` tests import, so runtime state that needs no `bpy`, such as the stage registry, stays in `binding/source_access/`. Each Python module is in the package whose code it uses: `core/` holds only the compiled core, its type stubs, and the import that loads what it links. The import layers are called import layers, and the packages packages, never layers, since the spec's layers are snapshot, plan, and application ([Synchronization Layer Boundaries](../spec/pipeline.md#synchronization-layer-boundaries)), and USD has layers of its own.

A `bpy_free` test reads every module's imports with `ast`, without importing it, and fails on an import against this table.

### Layout

```
src/proscenium/
  __init__.py
  addon.py
  bindings/
    __init__.py
    binding_service.py           Bindings, BINDINGS, BindingHandle, RequestedSettings
  binding/
    __init__.py
    runtime/
      __init__.py                exports the runtime's public modules
      binding_operations.py      binding lookup, creation, configuration writes, index-entry restoration
      copy_detection.py          copied-binding detection from the records
      ownership.py               ownership classification, manifest lookups and writes
      pending_cleanup.py         cleanup ledger access and diagnostics
      stage_tracking.py          binding stages reconciled with existing binding identities
    persistence/
      __init__.py                exports the persistence modules
      id_property_records.py     the versioned ID-property record framework
      binding_records.py         BindingConfig, BindingIndex, binding creation and record access
      cleanup_ledgers.py         Ledger, LedgerEntry, and pending-cleanup records
      manifests.py               ManifestEntry, Manifest, and their records
      binding_state.py           GenerationMetadata, LastSynchronizationAttempt
      source_selection.py        PersistentSelection
    results.py                   results and diagnostics
    source_access/
      __init__.py                exports the source-access modules; BindingId
      stages.py                  BindingStages, SourceUnavailableError
      stage_registry.py          StageRegistry
      canonical_candidate.py     the canonical-candidate rule
      binding_settings.py        RequestedSettings, PayloadPolicy
      source_entity_ids.py       source-entity identifier encoding and validation
  synchronization/
    __init__.py                  transaction, time_code_caching, cleanup_retry
    transaction.py              synchronization orchestration
    time_code_caching.py        cache further time codes in the published generation
    cleanup_retry.py            retry pending cleanup
    evaluation.py               snapshot capture and display planning
    application.py              prepare display resources and key cached time codes
    preparation_resources.py   track prepared resources and rollback actions
    publication.py             publish a complete prepared generation
    retirement.py              retire obsolete resources after publication
    datablock_removal.py        user-aware Blender datablock removal
  core/                          the compiled core: _core and its C++ source
```

Module names identify their responsibility and are unique across the import layers. Record storage uses `binding_records`, runtime binding operations use `binding_operations`, and the shared serialization framework uses `id_property_records`. `BindingId` and `source_entity_ids` distinguish the two identifier domains; `cleanup_ledgers`, `source_selection`, `time_code_caching`, and `datablock_removal` identify the state or resources they operate on. A package initializer that exports a module's names is the one place callers and test patches reach them, so a test patches the package's name.

## Conventions

These go in AGENTS.md's Style section:

- **One concept per word, the Glossary's where it has one.** A bare `index`, `source`, or `binding` is never used where it could mean more than one thing: `binding_index` and `ownership_index`, `candidate` for one record or copy of a binding identity.
- **Spec terms keep their meaning.** *Generation* is a published generation, *layer* a USD layer or a pipeline layer, *synchronization* one attempt, and *claim* and *candidate* what the spec defines. None names anything else.
- **Exceptions end in `Error`**, so they aren't mistaken for values (ruff's N818, without `noqa`).
- **A type names its domain:** `DiagnosticCategory`, `CanonicalCandidateReason`, not `Category` or `Reason`.
- **A function is named for its effect.** One that decodes or encodes a stored record is `read_*` or `write_*`; one that changes held state and writes it through to the record is `set_*`; any other is named for what it returns (`config(binding_id)`, `index_texts()`); and an operation the spec defines takes the spec's verb (`synchronize`, `reload`).

## Renames

| Now | After | Why |
|---|---|---|
| `Synchronization`, `SYNCHRONIZATION`, `proscenium.synchronization` | `Bindings`, `BINDINGS`, `proscenium.api.bindings` | It is the file's bindings and their runtime stages; a synchronization is one attempt |
| `Synchronization.bindings(scene)`, `.copied_bindings()` | `Bindings.in_scene(scene)`, `.copied()` | |
| `Synchronization.file_loaded()`, `.prune()` | `.drop_all_stages()`, `.prune_stages()` | |
| `BindingSource` | `BindingStages` | It holds a binding's source stage and evaluation stage; its `source` is the source |
| `SourceRegistry`, `Synchronization.sources` | `StageRegistry`, `Bindings.stages` | |
| `SourceRegistry.prune(existing, unreadable)` | `StageRegistry.prune(existing)` | The set of existing binding identities, including unreadable and disabled bindings |
| `indexes._Binding` | `state.Binding`, then `Candidate` | It is one candidate of a binding identity |
| `core.copies.Candidate` | `CandidateEvidence` | What the rule reads about a candidate |
| `Decision`, `Reason`, `UNREADABLE` | `CanonicalDecision`, `CanonicalCandidateReason`, `UNREADABLE_INDEX_ENTRY` | |
| `candidates`, `candidates.Identity`, `Found`, `find()` | `copy_detection`, `IdentityCandidates`, `CopyDetection`, `detect()` | |
| `Identity.copies` | `IdentityCandidates.tagged_copies` | |
| `_Share`, `_Ownership`, `_State`, `_Stale` | `DestinationClaims`, `OwnershipIndex`, `State`, `StaleError` | |
| `indexes.find_copies()` | `refresh_if_tags_changed()` | It drops the state when tags changed, and returns nothing |
| `indexes.rebuilds()` | `rebuild_count()` | |
| `indexes.update_manifest()` | `set_manifest_entries()` | A write-through, like `set_manifest` |
| `_ask`, `_current`, `_alive`, `_valid`, `_canonical`, `_existing`, `_restore_entry` | `query`, `current_state`, `alive`, `valid`, `canonical`, `existing`, `restore_missing_binding_index_entry` | Shared by the modules of `runtime/` |
| `_give_manifest`, `_named` | `_cache_manifest`, `_datablock_of` | |
| `Category` | `DiagnosticCategory` | |
| `Refusal`, `Refused`, `RecordRefused` | `RefusalReason`, `RefusedRecord`, `RefusedRecordError` | A reason, a value, and an exception |
| `Schema.kind`, `Schema.record` | `Schema.name`, `Schema.record_type` | `record` is a type |
| `bindings.update()`, `all_bindings()`, `tagged_collections()` | `binding_records.write_config()`, `read_configs()`, `read_tags()` | They write and read records |
| `BindingNotFound`, `Disabled`, `NotTracking`, `SourceUnavailable`, `_Stale` | `BindingNotFoundError`, `BindingDisabledError`, `NotRegisteredError`, `SourceUnavailableError`, `StaleError` | |

### Stored field names

A record's field names are its stored keys. Binding configuration version 1 stores `root_layer_identifier`, `destination`, and `settings`.

## Semantics

- **A disabled binding is reported one way.** Runtime lookups return a binding with copies and no canonical candidate in band, as `configs()` already does, and only the writers (`set_config`, `set_manifest`, `set_manifest_entries`) raise `BindingDisabledError`. The API turns the in-band value into its result, as it does for an unreadable configuration.
- **The API's rule for refusals is stated once,** in its module docstring: an operation returns a result with the refusal, and a query (`requested_settings`) raises.

## Spec changes

The Synchronization API's design note in [source-access.md](../spec/source-access.md#synchronization-api) names the API's module, class, and instance, and its sentence "operations that span bindings belong to the process's synchronization" names the concept. Both change with the rename, with the matrix row that quotes the note (`tools/matrix.py render` after) and the DECISIONS.md row "Synchronization API". The DECISIONS.md rows that name `proscenium/indexes.py` and `indexes.set_manifest`, M5's milestone file, and `tests/README.md` follow the modules they name. The closed M3 plan keeps the names it was written with; the [Renames](#renames) table maps them.

## Commits

Each commit is one change, passes `pre-commit` and the test suite on its own, and updates the docstrings, docs, and tests that name what it moves or renames. Files move with `git mv`, before their content changes.

1. This plan.
2. **Moves into the import layers**, keeping each module's name: `results.py` to `core/`; `records.py`, `bindings.py`, `ownership.py`, `binding_state.py`, and `selection.py` to `persistence/`; `indexes.py` and `candidates.py` to `runtime/`; `synchronization.py` to `bindings/`. AGENTS.md's Layout section describes the import layers.
3. **The import-direction test.**
4. **`runtime/indexes.py` split** into `blender_state.py`, `binding_configs.py`, and `ownership_index.py`, with `Claim` moving from `persistence/ownership.py` to `ownership_index.py`, and `persistence/ownership.py` renamed `manifests.py`. The names the modules now share, and the types that move, take their names from the [Renames](#renames) table here; `_Binding` becomes `Binding` until commit 7 frees `Candidate`.
5. **Exceptions end in `Error`.**
6. **Binding stages:** `binding_source.py` and `stage_registry.py` renamed, and their classes, attributes, and `prune`'s parameter.
7. **Copied bindings:** `runtime/candidates.py` renamed `copy_detection.py` and `core/copies.py` `canonical_candidate.py`, with their types and functions, and `state.Binding` renamed `Candidate`.
8. **Records:** the refusal names, `Schema`'s fields, and the binding records' module and functions.
9. **Runtime names:** the state's public functions (`find_copies`, `rebuilds`, `update_manifest`).
10. **`DiagnosticCategory`.**
11. **A disabled binding reported in band** by runtime lookups.
12. **The API:** `bindings/synchronization.py` to `bindings/binding_service.py`, its class, instance, and methods, with the spec, matrix, and DECISIONS.md changes above.
13. **The binding record**, at version 1, with its last attached root-layer identifier, destination, and requested settings.
14. **AGENTS.md's Style section** gains the conventions.

## Decision log

- **Plan (with the user, 2026-10-21).** The import layers, conventions, renames, and semantics above, with the spec changes they need.
- **Runtime binding operations.** `binding_operations.py` holds lookup, creation, configuration writes, and index-entry restoration. `copy_detection.py` reads candidate evidence and applies the canonical-candidate rule; `ownership.py` reads ownership evidence and writes manifests.
- **Copied bindings.** `copy_detection.py` names detection from the records. Its functions share the pure rule in `source_access/canonical_candidate.py`.
- **The API (commit 12).** The blender tests' `sync` fixture is `bindings`, for the `Bindings` it gives, so *synchronization* names only an attempt in the tests too. The spec section keeps its name, Synchronization API.
- **Units in import layers, reached through public modules and exported names.** A package unit exports public modules and names, its own or its modules'. Callers qualify uses through a module or a package that exports names, or import names from either where qualification would nest. `synchronization/` exports `synchronize`, `cache`, and `retry_cleanup`, the only functions `bindings/` calls, so its modules are all its own; `source_access/` defines and exports `BindingId`, a `NewType` that needs no module of its own. `bindings/` also exports `RequestedSettings` and `Result`, so callers import the caller-facing types from the package. Module names identify their domain and responsibility, including when multiple modules hold records or identifiers.
- **Reads in persistence (after commit 14).** The binding records' functions that decode records are `read_configs()` and `read_tags()`. `scene_bindings()`, `index_texts()`, and `tagged_uids()` find where records are without decoding them, so they keep names for what they return.
