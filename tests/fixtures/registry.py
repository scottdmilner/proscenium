"""Registry of the named contract fixtures (docs/testing/strategy.md#named-contract-fixtures).

Each fixture has a stable ID, the milestones whose Tests section names it, an
optional generator, and its cases. A fixture without a generator is a stub: its
owning milestone adds the generator. tests/bpy_free/test_fixture_registry.py keeps
the IDs and milestones in sync with the docs. Other fixtures join the registry
when a milestone assigns them in docs/testing/requirements.yaml.

A case is one run of an operation on the fixture with a declared outcome, citing
the matrix rows its assertions check and the qualification phase it belongs to
(docs/testing/acceptance.md#bespoke-fixtures). Tests select cases by fixture and
name; tests/bpy_free/test_fixture_cases.py checks the cases against the matrix. The entries' types are in
declarations.py, and a milestone with many fixtures may keep its entries beside its generators, as
geometry/registry_entries.py does; FIXTURES lists them all, in the Named Contract Fixtures table's order.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import (
    appearance,
    binding_copy_cases,
    edit_sequence,
    evaluation,
    incremental,
    interaction,
    source_access,
    time_variations,
    transaction,
)
from .declarations import CLEANUP, FAILURE, SUCCESS, SYNC, Case, Fixture, Operation, Outcome
from .geometry.registry_entries import FIXTURES as GEOMETRY_FIXTURES

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from pathlib import Path

__all__ = ["FIXTURES", "Case", "Fixture", "Operation", "Outcome"]


def _schema_versions(dest: Path) -> AbstractContextManager[object]:
    """F-SCHEMA-VERSIONS' generator, imported when used: it imports the records' package, which imports bpy."""
    from . import schema_version_cases

    return schema_version_cases.schema_versions(dest)


COPY_ROUTE_ROWS = ("COPY-01", "COPY-02", "COPY-03", "COPY-04", "COPY-06", "COPY-09", "COPY-13", "COPY-15", "COPY-17")


FIXTURES: dict[str, Fixture] = {
    f.id: f
    for f in (
        Fixture(
            "F-DIRTY-LAYER",
            "Dirty layers: disk changes and unsaved in-process changes coexist",
            ("M3",),
            source_access.dirty_layer,
            (
                # The binding displays the layers as loaded, edits included, and names the dirty ones.
                Case(
                    "as-loaded",
                    SYNC,
                    SUCCESS,
                    ("LAYER-01", "LAYER-02", "BND-02", "DIAG-01", "DIAG-02", "DIAG-09", "DIAG-14"),
                    1,
                ),
                # Synchronizing again with nothing changed reports equal diagnostics.
                Case("unchanged", SYNC, SUCCESS, ("DIAG-07",), 1),
                # After a requested reload, the reused stage shows the disk content, edits discarded.
                Case("reload", SYNC, SUCCESS, ("LAYER-03", "LAYER-04", "LAYER-05", "LAYER-06", "LAYER-07"), 1),
            ),
        ),
        Fixture(
            "F-PRIVATE-STAGE",
            "Evaluation-stage fidelity: attached stage settings differ from defaults",
            ("M3",),
            source_access.private_stage,
            (
                # The private stage matches the caller's composed content and settings,
                # and the caller's stage is unchanged.
                Case("caller-settings", SYNC, SUCCESS, ("SRC-04", "SRC-05", "SRC-06", "SRC-07", "SRC-10"), 1),
                # Load-all and load-none bindings on the caller's stage, side by side.
                Case("payload-policies", SYNC, SUCCESS, ("SRC-08",), 1),
            ),
        ),
        Fixture(
            "F-CACHED-STAGE",
            "Cached-stage isolation: ambient stage reuse does not cross-contaminate bindings",
            ("M3",),
            source_access.cached_stage,
            (
                # A cached source may be attached; the binding's evaluation stage stays private and uncached.
                Case("ambient-cache", SYNC, SUCCESS, ("SRC-06", "SRC-10", "ICON-34"), 1),
                # Explicit attachment composes the cached stage's session opinions under the binding's policy.
                Case("attached-cache", SYNC, SUCCESS, ("SRC-05", "SRC-06", "SRC-10"), 1),
                # A requested reload of a shared layer shows the disk change to the cached stage too;
                # the binding's own session-layer opinions compose over the source, the ambient stage's don't.
                Case("shared-reload", SYNC, SUCCESS, ("LAYER-06", "LAYER-07", "SRC-05"), 1),
            ),
        ),
        Fixture(
            "F-MULTI-BINDING",
            "Independent bindings on one source",
            ("M3", "M5", "M6"),
            source_access.multi_binding,
            (
                # Each root-layer format composes the same values.
                Case("formats", SYNC, SUCCESS, ("BIND-02",), 1),
                # The caller's unsaved edit shows without reopening the file or changing it on disk.
                Case("attached-edit", SYNC, SUCCESS, ("BIND-03",), 1),
                # Anonymous root and session layers need no files to display their unsaved opinions.
                Case("anonymous-stage", SYNC, SUCCESS, ("BIND-03",), 1),
                # Load-all and load-none bindings on one attached stage, each by its own policy.
                Case("payload-policies", SYNC, SUCCESS, ("BIND-04",), 1),
                # Bindings on one source have their own stages, and a settings change stays with its binding.
                Case("independent", SYNC, SUCCESS, ("BIND-07", "BIND-10"), 1),
                # A default binding composes the whole stage, and acquisition changes no source layer.
                Case("whole-stage", SYNC, SUCCESS, ("BIND-08", "BIND-09"), 1),
                # The time code given, the default included, or else the target scene's current frame's.
                Case("time-codes", SYNC, SUCCESS, ("BIND-05", "XFORM-12"), 1),
                # Each binding's own conversion and purpose settings: setting one binding's leaves the others'.
                Case("conversion-and-purposes", SYNC, SUCCESS, ("BIND-06",), 1),
            ),
        ),
        Fixture(
            "F-SOURCE-CHANGE",
            "Source change during evaluation",
            ("M5",),
            transaction.source_change,
            (
                # A contributing layer edited during evaluation discards the attempt before publication.
                Case("during-evaluation", SYNC, FAILURE, ("CONS-03",), 1),
                # After an edit, a reload, or a new attachment, cache caches nothing: synchronize first.
                Case("changed-before-cache", Operation.CACHE, FAILURE, ("CACHE-05",), 1),
                # Synchronize, cache, attach, release, reload, or retry_cleanup during evaluation, or during a
                # cleanup retry, raises; set_settings doesn't.
                Case("reentrant", SYNC, SUCCESS, ("CONS-01", "CONS-04", "API-05"), 1),
            ),
        ),
        Fixture(
            "F-REATTACH",
            "Release and reattachment",
            ("M3",),
            source_access.reattach,
            (
                # Attachment by binding identity, never by root layer; confirmation for another root.
                Case("attachment", SYNC, SUCCESS, ("SID-08", "SID-05", "SID-06", "SRC-09", "API-11"), 1),
                # The attached stage is the live stage, and replacing it leaves the persistent selection.
                Case("replace", SYNC, SUCCESS, ("ICON-07", "SID-07", "SRC-10"), 1),
                # Dropping caller references retains the attachment; explicit release makes it unavailable.
                Case("release", SYNC, FAILURE, ("SRC-02", "API-12"), 1),
                # After reopening, unavailable until attached again; undo and redo leave the attachment.
                Case("reopen-and-undo", SYNC, FAILURE, ("SRC-03", "UNDO-06", "SID-09"), 1),
            ),
        ),
        Fixture(
            "F-SCHEMA-VERSIONS",
            "Older, failed-migration, newer, and unreadable records",
            ("M3", "M5"),
            _schema_versions,
            (
                # Older sample records load at the current version; binding configuration has no older version.
                Case("older", SYNC, SUCCESS, ("SCHEMA-02",), 1),
                # A binding whose configuration is newer or damaged keeps it, refuses to synchronize, and says why.
                Case("unsupported", SYNC, FAILURE, ("SCHEMA-03",), 1),
                # Unreadable sample records are preserved and never overwritten.
                Case("unsupported-cleanup", CLEANUP, FAILURE, ("SCHEMA-04",), 1),
                # An unreadable or newer ledger is preserved, and a retry refuses, disposing of nothing.
                Case("unsupported-ledger", CLEANUP, FAILURE, ("SCHEMA-04", "SCHEMA-06"), 1),
                # A manifest naming an unknown role is refused, so its binding refuses to synchronize.
                Case("unknown-role", SYNC, FAILURE, ("ROLE-01",), 1),
            ),
        ),
        Fixture(
            "F-BINDING-STATE",
            "Binding state through handles",
            ("M3", "M11"),
            source_access.binding_state,
            (
                # Handles by identifier, across undo and reopening; settings change only through set_settings.
                Case("handles", SYNC, SUCCESS, ("API-01", "API-02", "API-03", "API-06", "API-07", "API-10"), 1),
                # The configuration and the index entry creation writes, through save and reopen.
                Case("configuration", SYNC, SUCCESS, ("STATE-01", "STATE-08", "COPY-07"), 1),
                # Reopening synchronizes nothing; attachment availability is covered by F-REATTACH.
                Case("reopen", SYNC, SUCCESS, ("REOPEN-02",), 1),
                # A persistent selection from two bindings through save and reopen.
                Case("selection", SYNC, SUCCESS, ("ICON-24",), 1),
                # Runtime indexes return current datablocks or nothing after undo, redo, load, and deletion.
                Case("indexes", SYNC, SUCCESS, ("UNDO-07",), 1),
                # A removed destination, through save and reopen: the binding goes with it, its content is left
                # unmanaged, and its index entry stays.
                Case("removed-destination", SYNC, FAILURE, ("DEST-05", "DEST-07", "DEST-09"), 1),
                # A removed target scene: the binding goes with it, and a destination that outlives it keeps its
                # records, whose manifest still claims its content.
                Case("removed-target-scene", SYNC, FAILURE, ("DEST-05", "DEST-08"), 1),
                # Undoing the destination's removal restores the binding with its records.
                Case("undone-removal", SYNC, SUCCESS, ("DEST-06",), 1),
                # A removed binding's handles raise for each method needing its records, except release.
                Case("removed-binding", Operation.REMOVE_BINDING, SUCCESS, ("API-08",), 1),
            ),
        ),
        Fixture(
            "F-FAILED-SETTINGS",
            "Failed settings transition",
            ("M5",),
            transaction.failed_settings,
            (
                # Each failure before publication keeps the published generation and records the attempt.
                Case(
                    "failed-attempt",
                    SYNC,
                    FAILURE,
                    (
                        "BND-02",
                        "BND-03",
                        "TXN-02",
                        "STATE-02",
                        "STATE-03",
                        "DIAG-01",
                        "DIAG-04",
                        "UNDO-03",
                        "API-04",
                        "API-13",
                    ),
                    1,
                ),
                # Requested load-none, displayed 10 with load-all, last attempt at 20 failed.
                Case("report", SYNC, FAILURE, ("STATE-07", "UNDO-01"), 1),
                # One undo step per publication, none without global undo or in background mode; undo marks the
                # binding possibly out of date.
                Case("undo-steps", SYNC, SUCCESS, ("UNDO-02", "UNDO-04", "UNDO-05"), 1),
            ),
        ),
        Fixture(
            "F-CACHED-TIME-CODES",
            "Cached time codes",
            ("M5", "M6"),
            transaction.cached_time_codes,
            (
                # Time codes cached in the generation: no new generation, last attempt, or undo step.
                Case("cache", Operation.CACHE, SUCCESS, ("CACHE-02", "CACHE-11", "API-09", "UNDO-09"), 1),
                # A failing call caches none of its time codes and leaves the generation as it was.
                Case("failed-call", Operation.CACHE, FAILURE, ("CACHE-03", "CACHE-11"), 1),
                # A generation at the default time code has nothing to cache.
                Case("default-time-code", Operation.CACHE, SUCCESS, ("CACHE-06",), 1),
                # The default time code passed to cache is misuse: the call raises, caching nothing.
                Case("default-time-code-given", Operation.CACHE, FAILURE, ("API-14",), 1),
                # Synchronizing again holds only the new time code.
                Case("synchronize-again", SYNC, SUCCESS, ("CACHE-07",), 1),
                # After the target scene's unit scale changes, cache needs a synchronization, caching nothing.
                Case("changed-unit-scale", Operation.CACHE, FAILURE, ("CACHE-12",), 1),
            ),
        ),
        Fixture(
            "F-TIME-VARIATIONS",
            "Each way M7's content varies over time",
            ("M7",),
            time_variations.time_variations,
            (
                # Synchronized at 0, then cached by each grouping: every cached frame shows what a clean
                # synchronization there does, the same for every grouping, a frame between two cached time
                # codes the earlier one, at 24 and 30 frames per second.
                Case(
                    "cached",
                    Operation.CACHE,
                    Outcome.COMPLETED_WITH_ISSUES,
                    ("CACHE-01", "CACHE-09", "CACHE-10", "XFORM-11", "XFORM-13"),
                    1,
                ),
                # The keys, actions, and samples it makes are managed, and synchronizing again retires them.
                Case("managed-keys", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("XFORM-09",), 1),
                # Nothing synchronizes or caches on its own, and the scene's frame rate and range are kept.
                Case("display-only", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CACHE-08", "XFORM-10"), 1),
                # Interaction answers for the time code each frame shows.
                Case("interaction-at-frame", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("XFORM-14",), 1),
            ),
        ),
        Fixture("F-SHARED-MATERIAL-FAILURE", "Shared-material failure", ("M9",)),
        Fixture(
            "F-PUBLICATION-FAILURE",
            "Publication failure",
            ("M5",),
            transaction.publication_failure,
            (
                # A first synchronization leaves nothing behind.
                Case("first", SYNC, FAILURE, ("TXN-04", "TXN-06"), 1),
                # A later one leaves the earlier generation whole.
                Case("replace", SYNC, FAILURE, ("TXN-02", "TXN-06"), 1),
            ),
        ),
        Fixture(
            "F-PREPARATION-CLEANUP-FAILURE",
            "Preparation and disposal both fail",
            ("M5",),
            transaction.preparation_cleanup_failure,
            (
                # A first synchronization leaves only tracked, inactive leftovers.
                Case(
                    "first",
                    SYNC,
                    FAILURE,
                    ("TXN-03", "TXN-04", "TXN-08", "TXN-10", "STATE-04", "UNDO-03", "API-13"),
                    1,
                ),
                # A later one leaves the published generation and its reused resources alone.
                Case("replace", SYNC, FAILURE, ("TXN-03", "TXN-05", "TXN-09", "TXN-10", "DIAG-05", "DIAG-06"), 1),
                # Synchronizing again with disposal still failing adds only tracked leftovers, each reported once.
                Case("repeat", SYNC, FAILURE, ("DIAG-03", "DIAG-06"), 1),
                # A later synchronization that succeeds keeps the earlier pending work and still succeeds.
                Case("later-success", SYNC, SUCCESS, ("DIAG-05", "DIAG-15"), 1),
                # Through save and reopen nothing is retried; an explicit retry, without USD, resolves it all.
                Case(
                    "retry-after-reopen",
                    CLEANUP,
                    SUCCESS,
                    ("REOPEN-01", "PEND-01", "PEND-03", "PEND-04", "DIAG-08", "STAB-03", "UNDO-01"),
                    1,
                ),
                # A leftover an unmanaged object has come to use is released intact, not disposed of.
                Case("unmanaged-user", CLEANUP, SUCCESS, ("PEND-02",), 1),
                # Undo and redo restore the ledger with the ownership it tracks.
                Case("undo", SYNC, FAILURE, ("PEND-05",), 1),
                # A ledger write that fails as disposal records the leftovers raises, as a defect.
                Case("ledger-write-fails", SYNC, FAILURE, ("API-05",), 1),
                # Removing the destination leaves the leftovers and their ledger entries as they were.
                Case("removed-destination", SYNC, FAILURE, ("DEST-09",), 1),
            ),
        ),
        Fixture(
            "F-RETIREMENT-FAILURE",
            "Retirement failure",
            ("M5",),
            transaction.retirement_failure,
            (
                # The new display is active; the obsolete resources are tracked, inactive, and reported.
                Case(
                    "retirement",
                    SYNC,
                    Outcome.COMPLETED_WITH_ISSUES,
                    ("TXN-07", "DIAG-01", "DIAG-02", "DIAG-06", "DIAG-10", "DIAG-14", "STAB-02"),
                    1,
                ),
                # Synchronizing again with retirement still failing reports each leftover once.
                Case("repeat", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("DIAG-06",), 1),
                # Each placeholder's resources keep their identities, which a replacement takes over.
                Case("identities", SYNC, SUCCESS, ("ROLE-02", "ROLE-03", "ROLE-05"), 1),
            ),
        ),
        Fixture(
            "F-APPLICATION-FAILURE",
            "Application-time failure",
            ("M7",),
            transaction.application_failure,
            (
                # A resource operation failing, and the destination removed, partway through preparation: each
                # aborts the attempt with its diagnostic, since the plan authorizes no fallback.
                Case("runtime", SYNC, FAILURE, ("APP-05", "APP-06"), 1),
                Case("state-change", SYNC, FAILURE, ("APP-05", "APP-06"), 1),
            ),
        ),
        Fixture(
            "F-OWNERSHIP-AMBIGUITY",
            "Ownership ambiguity",
            ("M3", "M11"),
            binding_copy_cases.ownership_ambiguity,
            (
                # Each copy route leaves the original canonical, and its copies reported and disabled; detection
                # finds every candidate, the same after a rebuild and after save and reopen, and changes nothing.
                *(
                    Case(route, SYNC, SUCCESS, COPY_ROUTE_ROWS, 1)
                    for route in ("collection-copy", "deep-collection-copy", "append")
                ),
                # A linked-copy scene shares the destination, so the binding stays unique.
                Case("linked-copy-scene", SYNC, SUCCESS, ("COPY-14", "COPY-15", "COPY-17"), 1),
                Case("full-copy-scene", SYNC, SUCCESS, (*COPY_ROUTE_ROWS, "OWN-16"), 1),
                Case("record-copy", SYNC, SUCCESS, COPY_ROUTE_ROWS, 1),
                # A collection copied after a lookup is found by the next one.
                Case("found-by-the-next-lookup", SYNC, SUCCESS, ("COPY-18",), 1),
                # The index lost or cleared: nothing decides between two candidates, and one is unique, its next
                # write restoring the entry.
                Case("index-lost", SYNC, FAILURE, ("COPY-02", "COPY-03", "COPY-04", "COPY-11", "COPY-16"), 1),
                Case("index-lost-collection-copy", SYNC, FAILURE, ("COPY-02", "COPY-11", "COPY-16"), 1),
                Case("index-lost-linked-copy", SYNC, SUCCESS, ("COPY-14", "COPY-15", "COPY-19"), 1),
                Case("entry-cleared", SYNC, SUCCESS, ("COPY-14", "COPY-19"), 1),
                # Indexes the rule can't use: every candidate is disabled.
                Case("two-indexes", SYNC, FAILURE, ("COPY-02", "COPY-11", "COPY-14", "COPY-17"), 1),
                Case("index-disagrees", SYNC, FAILURE, ("COPY-02", "COPY-11", "COPY-16"), 1),
                Case("unreadable-index", SYNC, FAILURE, ("COPY-02", "COPY-11", "COPY-14"), 1),
                # A write to a unique binding restores its lost index entry; detection writes none.
                Case("restored-entry", SYNC, SUCCESS, ("COPY-19",), 1),
                # Not copies: a linked binding is library data; an object duplicated has no manifest naming it.
                Case("linked-binding", SYNC, SUCCESS, ("COPY-12", "COPY-14"), 1),
                Case("duplicated-object", SYNC, SUCCESS, ("OWN-16",), 1),
            ),
        ),
        Fixture(
            "F-UNMANAGED-USER",
            "Unmanaged user of managed data",
            ("M7", "M11"),
            incremental.unmanaged_user,
            (
                # Synchronized again, a full rebuild: Used's old bounds mesh is released intact for its unmanaged
                # user and counted apart, and the unmanaged parent and linked object are as they were.
                Case("full-rebuild", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("OWN-07", "OWN-08", "STAB-04"), 1),
                # After the edit: Used's partition is rebuilt and its old mesh released intact, unchanged, and
                # Child's copy moves under its unmanaged parent, which is as it was.
                Case(
                    "used-mesh-changed",
                    SYNC,
                    Outcome.COMPLETED_WITH_ISSUES,
                    ("OWN-07", "OWN-08", "STAB-04", "CHG-06", "CHG-14", "CHG-17"),
                    1,
                ),
                # A full rebuild whose retirement of Used's old mesh fails, the mesh then given to an unmanaged
                # object: a cleanup retry releases it intact and resolves its tracking.
                Case("cleanup-retry", CLEANUP, SUCCESS, ("PEND-02", "STAB-04"), 1),
                # Removing the binding removes its managed content and leaves the unmanaged users as they were.
                Case("binding-removed", Operation.REMOVE_BINDING, SUCCESS, ("OWN-07", "OWN-14", "OWN-15"), 1),
            ),
        ),
        Fixture("F-DETACH-SHARED", "Detach with shared instance content", ("M11",)),
        Fixture("F-DETACH-AS-IS", "Detach surviving content as-is", ("M11",)),
        Fixture("F-LIFECYCLE-FAILURE", "Lifecycle failure and retry", ("M11",)),
        Fixture(
            "F-OFFLINE",
            "Unavailable source and assets",
            ("M3", "M7", "M9", "M12"),
            source_access.offline,
            (
                # Reopened with the source files moved away: synchronization fails until reattachment, and the
                # binding and its saved display are kept.
                Case("moved-file", SYNC, FAILURE, ("REOPEN-04", "REOPEN-05", "REOPEN-07"), 1),
                # Reopened with no caller stage attached, as after every reopening.
                Case(
                    "unattached",
                    SYNC,
                    FAILURE,
                    ("REOPEN-04", "REOPEN-05", "REOPEN-07", "DIAG-01", "DIAG-11", "API-04"),
                    1,
                ),
                # Opened without the extension, the saved display is ordinary Blender content.
                Case("no-extension", SYNC, SUCCESS, ("SCHEMA-05",), 1),
                # Reopened without its source: the display stays, interaction reports the source unavailable, and
                # the persistent selection is kept, until the stage is attached again.
                Case("no-interaction", SYNC, FAILURE, ("INSP-10", "ICON-08", "ICON-09"), 1),
            ),
        ),
        Fixture(
            "F-NESTED-STRESS",
            "Nested instance plus shear plus appearance variation",
            ("M4", "M6", "M10"),
            appearance.nested_stress,
            (
                # Each copy's world transform inside nested instances: shear, negative determinants, nonuniform
                # scale, and a reset transform stack inside an instance.
                Case("transforms", SYNC, SUCCESS, ("XFORM-02", "XFORM-03"), 1),
                # Proxy, render, and guide meshes: each destination's participation from one snapshot.
                Case("purposes", SYNC, SUCCESS, ("VIS-03",), 1),
                # Relation 1: translating World moves every copy but Pinned's, which reset the transform stack.
                Case("root-translation", SYNC, SUCCESS, ("XFORM-02",), 1),
                # Relation 6: with no instance roots instanceable, the same copies at the same places.
                Case("instanceable", SYNC, SUCCESS, ("ARCH-05",), 1),
            ),
        ),
        Fixture(
            "F-APPEARANCE-CASES",
            "The representation feasibility cases for primvars and material connections",
            ("M4", "M8"),
            appearance.appearance_cases,
            (
                # M8's cases: meshes of equal content outside instances share one mesh.
                Case("equal-content", SYNC, SUCCESS, ("PVAR-05",), 1),
                # Each UV set a UV map named as its primvar, with no UV-set names and with st and uv*.
                Case("named-uvs", SYNC, SUCCESS, ("PVAR-06", "GEOM-13", "GEOM-14"), 1),
                # Without a material, a mesh shows its display color and opacity at each interpolation.
                Case("mesh-display-color", SYNC, SUCCESS, ("PVAR-07",), 1),
            ),
        ),
        Fixture("F-TEXTURE-IN-PLACE", "Texture edited in place", ("M9",)),
        Fixture(
            "F-SAME-VALUES",
            "Same evaluated values at a different time",
            ("M7", "M12"),
            incremental.same_values,
            (
                # Synchronized at one time code, then at another where every value is equal: nothing written.
                Case("equal-values", SYNC, SUCCESS, ("DISC-04", "AFF-03", "CHG-21"), 1),
                # Then at one where values differ: only the copies whose content differs change, in place.
                Case("differing-values", SYNC, SUCCESS, ("CHG-14", "CHG-15", "CHG-21"), 1),
            ),
        ),
        Fixture("F-UNDO-AFTER-DAMAGE", "Undo after partial external display damage", ("M11",)),
        Fixture(
            "F-NO-OP-REFRESH",
            "No-op refresh",
            ("M7", "M12"),
            incremental.no_op_refresh,
            (
                # Synchronizing again unchanged writes nothing, and keeps counts and diagnostics.
                Case("unchanged", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("AFF-03", "STAB-01", "CHG-07", "DIAG-07"), 1),
                # Full rebuilds whose retirement fails: leftovers only as tracked, inactive pending cleanup.
                Case("disposal-failure", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("STAB-02",), 1),
                # Once the failures are gone, a cleanup retry restores the clean counts.
                Case("cleanup-retry", CLEANUP, SUCCESS, ("STAB-03",), 1),
                # A resource released intact for an unmanaged user is counted apart, never deleted.
                Case("protected-user", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("STAB-04",), 1),
                # After an undo or redo restores a held generation, an unchanged refresh writes nothing.
                Case("after-undo", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("AFF-03", "CHG-30", "UNDO-10"), 1),
                # After reopening, a refresh may rebuild everything, as a clean full rebuild would.
                Case("after-reopen", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("AFF-04", "CHG-31"), 1),
                # A requested full rebuild builds every partition, equal to a first synchronization.
                Case("full-rebuild", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CHG-04", "CHG-32", "API-15"), 1),
                # Application keeps no buffer the plan lent and queries no USD.
                Case("application-boundary", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("SNAP-13", "APP-08"), 1),
            ),
        ),
        Fixture(
            "F-EDIT-SEQUENCE",
            "Edit sequence",
            ("M7", "M8"),
            edit_sequence.edit_sequence,
            (
                # Each step's refresh, compared with a clean full rebuild of the same state, and its affected
                # resources the step's: changed in place, rebuilt, retired, or built, the rest not written.
                # Local updates: inherited, coalesced, and repeated transforms, visibility, purpose, and shared
                # instance contents; each kept copy keeps its identity and Blender selection.
                Case(
                    "local-updates",
                    SYNC,
                    Outcome.COMPLETED_WITH_ISSUES,
                    ("CHG-01", "CHG-02", "CHG-14", "CHG-15", "CHG-16", "CHG-19", "AFF-01", "PH2-02"),
                    1,
                ),
                # Rebuilds and replacements: a shear introduced and removed, bounds changed, appearing, and
                # vanishing, a type changed with its bounds equal, and a variant switch.
                Case(
                    "partition-rebuilds",
                    SYNC,
                    Outcome.COMPLETED_WITH_ISSUES,
                    ("CHG-03", "CHG-07", "CHG-08", "CHG-12", "CHG-13", "CHG-14", "CHG-17", "AFF-01"),
                    1,
                ),
                # Existence and hierarchy: added, activated, deactivated, removed, renamed, moved, and instanceable
                # toggled, the prototype's mesh still shared by the instance that keeps it.
                Case(
                    "existence",
                    SYNC,
                    Outcome.COMPLETED_WITH_ISSUES,
                    ("CHG-09", "CHG-10", "CHG-11", "CHG-18", "DISC-02", "AFF-01", "PH2-03"),
                    1,
                ),
                # Discovery: each step's source-affected entities found apart from what depends on them, edits
                # coalesced or their notices lost, notices treated as hints, and a lost one found by verification.
                Case(
                    "discovery",
                    SYNC,
                    Outcome.COMPLETED_WITH_ISSUES,
                    ("DISC-06", "DISC-07", "DISC-08", "API-15", "DIAG-17"),
                    1,
                ),
                # Between a step's edit and its refresh, the binding reports it may be out of date.
                Case("out-of-date", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("INSP-09",), 1),
                # Points moved and removed, with authored ids and without.
                Case("point-instancers", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CHG-20", "AFF-01"), 1),
                # Publication failing after a step: its local updates are undone with the rest of the attempt.
                Case("publication-failure", SYNC, FAILURE, ("CHG-05", "TXN-12"), 1),
                # From the scene as it starts: a change of payload policy builds or retires Leaf's copy, and the
                # viewport's purposes without proxy retire Proxy's.
                Case("payload-policy", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CHG-23",), 1),
                Case("purposes", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CHG-24",), 1),
                # Coordinate conversion and unit scale: every world matrix updated in place, or nothing written.
                Case("unit-scale", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CHG-25", "CHG-26"), 1),
                Case("representation-version", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CHG-27",), 1),
                # A reload of the sublayer rewritten on disk, and a stage attached in place of the live one: only
                # Far's copy updated.
                Case("reload", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CHG-28", "DISC-01"), 1),
                Case("attach", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CHG-29",), 1),
                # Synchronized again after a cache call: Mover's keys removed in place, its animation data retired.
                Case("cached-again", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CHG-22",), 1),
                # M8's mesh steps, after M7's: each mesh change updated in place, a mesh nothing else sees written
                # in place and a shared one replaced, constant primvars and display color, and UV-set names changed.
                Case(
                    "mesh-steps",
                    SYNC,
                    Outcome.COMPLETED_WITH_ISSUES,
                    tuple(f"CHG-{n}" for n in range(33, 43)) + ("CHG-19",),
                    1,
                ),
            ),
        ),
        Fixture(
            "F-KIND-HIERARCHY",
            "Kind hierarchy with organizational prims Hydra does not keep",
            ("M2", "M4", "M7"),
            interaction.kind_hierarchy,
            (
                # M4's interaction checks against the real display: picks, the universe, kind targets and their
                # expansion, highlighting, and Blender's selection mirrored, from correspondence alone.
                Case(
                    "interaction",
                    SYNC,
                    SUCCESS,
                    (
                        "ARCH-01",
                        "INSP-01",
                        "INSP-02",
                        "ICON-01",
                        "ICON-10",
                        "ICON-13",
                        "ICON-17",
                        "ICON-18",
                        "ICON-20",
                        "ICON-21",
                        "ICON-22",
                        "ICON-23",
                        "ICON-27",
                        "ICON-28",
                        "ICON-29",
                    ),
                    1,
                ),
                # The managed objects reparented and renamed in Blender, or removed: the same answers.
                Case("blender-edits", SYNC, SUCCESS, ("INSP-03", "ICON-03", "ICON-17"), 1),
                # Kinds and asset metadata from the live stage: a kind changed there changes kind targets without
                # a synchronization, and the inspection layer leaves the stage as it was.
                Case("live-stage", SYNC, SUCCESS, ("ICON-02", "ICON-06", "MODEL-01"), 1),
                # Saved and reopened, the stage attached again: correspondence loaded without synchronizing.
                Case("reopened", SYNC, SUCCESS, ("ICON-35",), 1),
                # The selection tool: a pick and a box at each level and mode, two view layers, and other tools
                # unable to select managed content.
                Case("selection-tool", SYNC, SUCCESS, ("ICON-30", "ICON-39", "ICON-40", "ICON-41"), 1),
                # What bindings/ gives future tools.
                Case("future-tools", SYNC, SUCCESS, ("ICON-31",), 1),
            ),
        ),
        Fixture(
            "F-NESTED-SELECTION",
            "Selection floors in nested native instances",
            ("M2", "M4", "M7", "M10"),
            interaction.nested_selection,
            (
                # M4's interaction checks against the real display, inside nested native instances: picks by
                # object and world matrix, floors, kind targets, and highlighting.
                Case(
                    "interaction",
                    SYNC,
                    SUCCESS,
                    (
                        "INSP-01",
                        "INSP-02",
                        "ICON-11",
                        "ICON-15",
                        "ICON-20",
                        "ICON-21",
                        "ICON-22",
                        "ICON-23",
                        "ICON-36",
                    ),
                    1,
                ),
                Case("selection-tool", SYNC, SUCCESS, ("ICON-30",), 1),
            ),
        ),
        Fixture(
            "F-UNIVERSE-MEMBERSHIP",
            "Browsing-universe membership and exclusions",
            ("M2", "M4", "M6", "M7"),
            interaction.universe_membership,
            (
                # A guide made explicitly visible by an ancestor's guideVisibility displays in the viewport.
                Case("explicit-guide", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("VIS-04",), 1),
                # Membership at each time code the display shows, against the real display: what is in the
                # universe, what isn't and why, derived from correspondence, the same after reopening.
                Case(
                    "membership",
                    SYNC,
                    Outcome.COMPLETED_WITH_ISSUES,
                    ("ICON-06", "ICON-11", "ICON-12", "ICON-13", "ICON-14", "ICON-15", "ICON-16"),
                    1,
                ),
                # A persistent selection resolved against each generation: entries outside its universe kept and
                # reported unresolved, and resolved again when a later generation displays them.
                Case("persistent-selection", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("ICON-25", "ICON-26"), 1),
            ),
        ),
        Fixture(
            "F-TRANSFORMS",
            "Transforms the planner places",
            ("M6",),
            evaluation.transforms,
            (
                # Ordered ops, a pivot through an inverted op, a matrix op, and a translate on a mesh.
                Case("ordered-ops", SYNC, SUCCESS, ("XFORM-01",), 1),
                # A reset transform stack outside and inside a native instance, and on a nested instance's root
                # (OpenUSD #862).
                Case("reset-stack", SYNC, SUCCESS, ("XFORM-01", "XFORM-02"), 1),
                # Negative and nonuniform scale, and shear.
                Case("scale-and-shear", SYNC, SUCCESS, ("XFORM-03",), 1),
                # A projective matrix: placed by its affine part, with an approximation diagnostic.
                Case("projective", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("XFORM-05",), 1),
                # The sampled translate at each sampled time code, synchronized and cached.
                Case("time-codes", SYNC, SUCCESS, ("XFORM-06",), 1),
                Case("cached-time-codes", Operation.CACHE, SUCCESS, ("XFORM-06",), 1),
                # The snapshot holds no Blender data, and neither a stage edit after capture nor the stage's
                # release changes it or what it lends.
                Case("snapshot-independence", SYNC, SUCCESS, ("SNAP-08", "SNAP-10", "SNAP-11"), 1),
                # Equal snapshot, settings, and context give equal plans, which read nothing else.
                Case("determinism", SYNC, SUCCESS, ("PLAN-08", "PLAN-09"), 1),
                # Relation 1: translating World moves every copy but those that reset the transform stack.
                Case("root-translation", SYNC, SUCCESS, ("XFORM-01", "XFORM-02"), 1),
                # Relation 4: the payload policy switched to load-none and back gives the first plan.
                Case("payload-round-trip", SYNC, SUCCESS, ("PLAN-08",), 1),
                # Relation 5: time codes with equal values give plans equal but for their time codes.
                Case("equal-values", SYNC, SUCCESS, ("XFORM-06", "PLAN-08"), 1),
            ),
        ),
        Fixture(
            "F-UNITS-UP-AXIS",
            "Units and up-axis conversion",
            ("M6", "M7"),
            evaluation.units_up_axis,
            (
                # Conversion off: the correction is the identity, whatever the stage's units and up axis.
                Case("conversion-off", SYNC, SUCCESS, ("CONV-01",), 1),
                # Relation 2: conversion on prefixes the spec's correction to every world transform, for
                # geometry, bounds, and instances alike, in target scenes of each unit scale.
                Case("conversion-on", SYNC, SUCCESS, ("CONV-01", "CONV-03", "CONV-08"), 1),
                # In Blender: the target scene's unit settings unchanged by conversion, and a destination also
                # linked into a scene of another unit scale diagnosed before Blender data is mutated.
                Case("scene-settings", SYNC, SUCCESS, ("CONV-02",), 1),
                Case("linked-elsewhere", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CONV-07",), 1),
            ),
        ),
        Fixture(
            "F-VISIBILITY-PURPOSE",
            "Visibility and purpose",
            ("M6",),
            evaluation.visibility_purpose,
            (
                # An invisible ancestor hides its descendants, whatever their purpose.
                Case("inherited-visibility", SYNC, SUCCESS, ("VIS-01",), 1),
                # Each destination's default purposes, both destinations from one snapshot.
                Case("default-purposes", SYNC, SUCCESS, ("VIS-02", "VIS-03"), 1),
                # Relation 3: changing one destination's purposes changes only its participation.
                Case("purpose-settings", SYNC, SUCCESS, ("VIS-02", "VIS-03"), 1),
                # Visibility sampled over time, at each sampled time code and its transitions.
                Case("time-varying", SYNC, SUCCESS, ("VIS-01", "XFORM-06"), 1),
            ),
        ),
        Fixture(
            "F-UNSUPPORTED-CONTENT",
            "Unsupported content and filter conversions",
            ("M6",),
            evaluation.unsupported_content,
            (
                # Untranslated types as bounds boxes: authored extents as given, else USD's computed ones.
                Case("placeholders", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("SNAP-17", "MODEL-04", "DEFER-01"), 1),
                # A volume without bounds: an empty marker and a warning.
                Case("marker", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("SNAP-17", "MODEL-05"), 1),
                # Implicit shapes and a NURBS patch as meshes, the inexact ones diagnosed as approximations.
                Case("approximations", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("SNAP-16", "DEFER-01"), 1),
                # Each behavior decided on its own: a placeholder keeps its transform, visibility, and purpose.
                Case("per-behavior", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("MODEL-03", "MODEL-06"), 1),
                # A supported mesh beneath unsupported curves takes their transform and purpose.
                Case("unsupported-ancestor", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("ARCH-04",), 1),
                # The plan's content diagnostics in the attempt's, each once, and again when nothing changed.
                Case("content-diagnostics", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("DIAG-07", "DIAG-10"), 1),
                # One problem on many prims: its first ten listed, then one counting the rest.
                Case("many-prims", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("DIAG-16",), 1),
            ),
        ),
        Fixture(
            "F-POINT-INSTANCERS",
            "Point instancers",
            ("M6", "M10"),
            evaluation.point_instancers,
            (
                # Each point's copies of its prototype, its transform and visibility, named by index.
                Case("points-by-index", SYNC, SUCCESS, ("INST-08", "ICON-42"), 1),
                # Points named by their authored ids, a negative one included.
                Case("points-by-id", SYNC, SUCCESS, ("INST-08", "ICON-42"), 1),
                # A point instancer inside native instances: its instance-proxy path, under the root as floor.
                Case("inside-native-instances", SYNC, SUCCESS, ("INST-08", "ICON-42", "ICON-19"), 1),
                # Each point's per-point primvars, and its instancer's constant ones, on its copies.
                Case("per-point-primvars", SYNC, SUCCESS, ("INST-09",), 1),
                # Point-instance paths are outside the browsing universe; their instancers are in it.
                Case("universe", SYNC, SUCCESS, ("ICON-15",), 1),
            ),
        ),
        *GEOMETRY_FIXTURES,
    )
}
