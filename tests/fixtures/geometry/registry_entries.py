"""M8's geometry fixtures' entries in the fixture registry (tests/fixtures/registry.py), in its order."""

from __future__ import annotations

from fixtures.declarations import SUCCESS, SYNC, Case, Fixture, Operation, Outcome

from .batching import batches
from .primvars import primvar_matrix
from .sharing import mesh_sharing
from .subdivision_surfaces import subdivision
from .subsets import geom_subsets
from .validity import mesh_validity
from .varying import varying_mesh

FIXTURES: tuple[Fixture, ...] = (
    Fixture(
        "F-MESH-VALIDITY",
        "Mesh validity: each case of the mesh classification",
        ("M8",),
        mesh_validity,
        (
            # Meshes that can't be drawn: placeholder boxes of a finite extent, else markers, and the rest drawn.
            Case(
                "placeholders",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                (
                    "GEOM-01",
                    "GEOM-11",
                    "DIAG-13",
                    "MCLS-03",
                    "MCLS-04",
                    "MCLS-07",
                    "MCLS-08",
                    "MCLS-09",
                    "MCLS-10",
                    "MCLS-24",
                ),
                1,
            ),
            # An invalid prototype mesh drawn through two instances reports its diagnostic once.
            Case("once-per-prim", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("MCLS-06",), 1),
            # Short, repeated-point, and duplicate faces left out, with face values, corners, and subsets following.
            Case(
                "faces-left-out",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("MCLS-11", "MCLS-12", "MCLS-13", "MCLS-14", "MCLS-25", "MCLS-26", "MCLS-50"),
                1,
            ),
            # Degenerate faces, a left-handed mesh, and both sidednesses, drawn with no diagnostic.
            Case(
                "as-authored",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("GEOM-03", "MCLS-15", "MCLS-16", "MCLS-17", "MCLS-18"),
                1,
            ),
            # Holes kept and marked, unsubdivided and subdivided; an out-of-range hole drops every hole.
            Case(
                "holes",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("GEOM-12", "MCLS-19", "MCLS-20", "MCLS-21", "MCLS-27", "MCLS-28"),
                1,
            ),
            # A mesh beneath a NaN translate isn't drawn.
            Case("nonfinite-transform", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("XFORM-15", "XFORM-16"), 1),
        ),
    ),
    Fixture(
        "F-PRIMVAR-MATRIX",
        "Primvar matrix: each rule and category of the primvar support matrix",
        ("M8",),
        primvar_matrix,
        (
            # Each category's Blender form and type, first match deciding: points through text and other types.
            Case(
                "categories",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("GEOM-02", "GEOM-06", "MCLS-02", *(f"PVAR-{n}" for n in range(31, 46)), "PVAR-47"),
                1,
            ),
            # Each interpolation's domain, and indexed primvars expanded.
            Case("domains-and-indexing", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("GEOM-07", "PVAR-11", "PVAR-14"), 1),
            # Wrong sizes and indices, element sizes, precision, narrowed integers, reserved and translated names, and
            # the property each diagnostic names.
            Case(
                "rules",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("PVAR-16", "PVAR-17", "PVAR-18", "PVAR-19", "PVAR-20", "PVAR-21", "PVAR-49", "PVAR-50")
                + tuple(f"PVAR-{n}" for n in range(23, 30)),
                1,
            ),
            # Constant primvars as ID properties, and inherited from an ancestor, only when constant.
            Case(
                "constants",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("GEOM-07", "PVAR-12", "PVAR-15", "PVAR-46"),
                1,
            ),
            # UV sets with no UV-set names, and with "st" and "uv*".
            Case(
                "uv-sets",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("BIND-11", "GEOM-04", "GEOM-13", "GEOM-14", "GEOM-15", "GEOM-16", "PVAR-34"),
                1,
            ),
            # Display color and opacity, per face and point, constant, and of another type.
            Case("display-colors", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("GEOM-05", "PVAR-35", "MCLS-23"), 1),
        ),
    ),
    Fixture(
        "F-GEOM-SUBSETS",
        "Face subsets: materialBind families and their material slots",
        ("M8",),
        geom_subsets,
        (
            # Each face takes its subset's slot, or the mesh's own; slots follow the subsets by name.
            Case(
                "assignment",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("GEOM-08", "MCLS-49", "MCLS-54", "MCLS-56"),
                1,
            ),
            # Overlaps, a face one subset lists twice, point subsets, out-of-range indices, and a partition leaving a
            # face unassigned.
            Case(
                "problems",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("MCLS-29", "MCLS-30", "MCLS-31", "MCLS-51", "MCLS-52", "MCLS-53", "MCLS-55", "MCLS-59"),
                1,
            ),
            # A partition authored only as time samples, assigned at each time code without a diagnostic.
            Case("time-sampled", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("MCLS-05", "MCLS-55"), 1),
        ),
    ),
    Fixture(
        "F-SUBDIVISION",
        "Subdivision: schemes, creases and corners, rules, and their inexact mappings",
        ("M8",),
        subdivision,
        (
            # Each scheme's modifier and shading, at viewport level 0 and render level 2 with adaptive subdivision.
            Case(
                "schemes",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("GEOM-09", "MCLS-32", "MCLS-33", "MCLS-34", "MCLS-35", "MCLS-36", "MCLS-37", "MCLS-38")
                + ("MCLS-57", "MCLS-58"),
                1,
            ),
            # Creases per crease and per edge, sharpness of 10 and more, corners, and a pair no edge joins.
            Case("creases", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("MCLS-22", "MCLS-39", "MCLS-40", "MCLS-41"), 1),
            # Tags USD rejects drop their kind; unknown tokens take their fallbacks.
            Case("invalid-tags", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("MCLS-20", "MCLS-21", "MCLS-28"), 1),
            # Boundary and face-varying rules, and the inexact mappings, named in one diagnostic per prim.
            Case(
                "rules",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("GEOM-12", "MCLS-42", "MCLS-43", "MCLS-44", "MCLS-45", "MCLS-46", "MCLS-47", "MCLS-48")
                + ("PVAR-13", "PVAR-30"),
                1,
            ),
        ),
    ),
    Fixture(
        "F-VARYING-MESH",
        "Varying meshes: points, topology, normals, and primvars over time",
        ("M8",),
        varying_mesh,
        (
            # Synchronized at 0 and cached at the others: points, normals, and primvars at each time code, and
            # topology that changes at 10 and returns at 20, its corner and face values replaced with it.
            Case("varying-content", Operation.CACHE, Outcome.COMPLETED_WITH_ISSUES, ("XFORM-07", "GEOM-10"), 1),
            # A mesh invalid from 10 to 20 is a box there and a mesh elsewhere, and at the default time code meshes
            # whose points or indices are only sampled are placeholders.
            Case("forms-over-time", Operation.CACHE, Outcome.COMPLETED_WITH_ISSUES, ("MCLS-05", "MCLS-07"), 1),
            # A time change reaches what Hydra never flags as time-varying: an orientation, scheme, boundary rule, or
            # crease invalid from 10 reports invalid-mesh-tags there, and a subset's indices invalid-subset; and a
            # primvar authored only as time samples reports nothing at the default time code, having no value there.
            Case(
                "unflagged-fields",
                Operation.CACHE,
                Outcome.COMPLETED_WITH_ISSUES,
                ("MCLS-20", "MCLS-53", "PVAR-48"),
                1,
            ),
            # Equal still meshes share; equal varying ones don't.
            Case("sharing", SYNC, SUCCESS, ("MCON-01", "MCON-11"), 1),
        ),
    ),
    Fixture(
        "F-BATCHES",
        "Batches: copies grouped by the batch key, and edits moving copies between batches and objects",
        ("M8",),
        batches,
        (
            # Groups at the minimum and below it, coincident repeats, a two-mesh asset, constant primvars, and object
            # colors, each batch's resources identified by the content its copies share.
            Case("groups", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("ROLE-04", "INSP-05"), 1),
            # A pick on a batch's prototype resolves to the instance at the hit's matrix, and no carrier covers both
            # selected and unselected instances.
            Case("picks-and-selection", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("ICON-37", "ICON-38", "INSP-05"), 1),
            # Each edit's refresh moves copies between batches and objects, or rewrites a batch's points.
            Case(
                "edits",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("CHG-39", "CHG-40", "CHG-41", "CHG-43", "CHG-44", "CHG-45", "ROLE-04"),
                1,
            ),
            # After saving and reopening, a synchronization replaces the batches and shared meshes.
            Case("reopened", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("ROLE-06",), 1),
            # Pebble's invalid primvar is one diagnostic for its prim, counting its three copies.
            Case("once-per-prim", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("PVAR-22",), 1),
            # Flutter's batch, synchronized at 0 and then 10: its key, carriers, and prototype kept, its mesh replaced.
            Case("varying-prototype", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("CHG-46",), 1),
        ),
    ),
    Fixture(
        "F-MESH-SHARING",
        "Mesh sharing: pairs equal in content or differing in one aspect of it",
        ("M8",),
        mesh_sharing,
        (
            # Equal meshes share one mesh, compared as Blender holds them: after faces left out and reversed, and
            # double values as floats.
            Case(
                "equal-content",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("SHARE-01", "MCON-01", "MCON-02", "MCON-07"),
                1,
            ),
            # Points, slots, attributes, held colors, the modifier's settings, and doubleSided each split a mesh.
            Case(
                "differing-content",
                SYNC,
                Outcome.COMPLETED_WITH_ISSUES,
                ("MCON-02", "MCON-03", "MCON-04", "MCON-05", "MCON-06", "MCON-08"),
                1,
            ),
            # What each copy holds, its transform, constant primvars, material, and purpose, never splits a mesh.
            Case("per-copy", SYNC, Outcome.COMPLETED_WITH_ISSUES, ("MCON-09", "MCON-10"), 1),
        ),
    ),
)
