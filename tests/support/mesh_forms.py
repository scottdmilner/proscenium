"""What a plan draws for M8's geometry fixtures, bpy-free: each copy's form, and the codes reported about each source.

The fixtures state each mesh's form and codes (fixtures/geometry); these read the same from a plan, so a test compares
them. The planner reports PLANNED_CODES: its validation's (M8 plan, B3) and those of the conversion to Blender's layout
done so far (B4). Until conversion reports the rest of geometry.md's codes, a test compares only these.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from fixtures.geometry import MeshForm

if TYPE_CHECKING:
    from collections.abc import Iterable

    from proscenium_sync import planner

VALIDATION_CODES = frozenset(
    {
        "invalid-mesh",
        "invalid-faces",
        "invalid-mesh-tags",
        "invalid-transform",
        "invalid-primvar",
        "unsupported-primvar",
        "invalid-subset",
        "unsupported-subset",
        "overlapping-subsets",
    }
)
CONVERSION_CODES = frozenset({"faces-left-out", "hole-faces", "approximated-subdivision"})
PLANNED_CODES = VALIDATION_CODES | CONVERSION_CODES


def copy_forms(plan: planner.Plan) -> dict[str, MeshForm]:
    """Each drawn copy's form, by its source path: a mesh, a placeholder's box, or a marker, which holds no data."""
    names = plan.translator_names
    translators = memoryview(plan.copy_translator_indices).tolist()
    contents = memoryview(plan.copy_content_indices).tolist()
    forms = {}
    for entry, translator, content in zip(plan.correspondence, translators, contents, strict=True):
        if names[translator] == "mesh":
            forms[entry.source_path] = MeshForm.MESH
        else:
            forms[entry.source_path] = MeshForm.BOX if content >= 0 else MeshForm.MARKER
    return forms


def form_of(forms: dict[str, MeshForm], source: str) -> MeshForm:
    """A source's form, or not drawn where the plan has no copy of it."""
    return forms.get(source, MeshForm.NOT_DRAWN)


def reported_codes(plan: planner.Plan, codes: Iterable[str] = PLANNED_CODES) -> dict[str, Counter[str]]:
    """How many diagnostics of each of `codes` the plan reports about each source path."""
    wanted = frozenset(codes)
    reported: dict[str, Counter[str]] = {}
    for diagnostic in plan.diagnostics:
        if diagnostic.code in wanted:
            reported.setdefault(diagnostic.source_path, Counter())[diagnostic.code] += 1
    return reported
