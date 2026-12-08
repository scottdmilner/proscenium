"""The cook panel in the node editor's sidebar: a button that cooks the edited tree and prints what it gives.

Each cook writes the tree into a scratch layer and moves it into the root layer of a stage kept for that tree, which
the tree's TreeCook holds, so the cook's state, and the stages it returns, last between cooks (docs/plans/cook-module.md
"Input"). The kept cooks are keyed by the tree's session UID and hold no Blender data; loading a file drops them. The
active Viewer is the one the tree's Viewer dropdown names. The tree's diagnostics, each node's report, and which
nodes have a stage are printed to the console, and the Viewer's stage shows in the cook inspector's panels below,
which the kept cook holds it for. The Cook operator then hands each Stage Output's stage to its binding and synchronizes
it (cook_bindings), then removes the bindings the tree made that no Stage Output names any more, printing each
binding and its result; it declares no UNDO, since each synchronization that publishes, and each removal, pushes its own
undo step. Before that, each Set Attribute in Value mode gets the type its matched attributes agree on as its Type,
as one undo step, and the tree is cooked again until no Type changes (cook_filling_in_types); a fill-in that resets an
unlinked Value holds back the synchronization, so a value the user didn't set isn't published. The panel names each
Stage Output that has no scene, so no binding.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, override

import bpy
from pxr import Sdf, Usd

import proscenium_cook

from . import cook_bindings, cook_inspector, cook_node_types, cook_tree_layer, cook_value_sockets

if TYPE_CHECKING:
    from collections.abc import Iterable

    from bpy.stub_internal.rna_enums import OperatorReturnItems


@dataclass(slots=True)
class KeptCook:
    """A tree's stage and the cook that holds it, with the base directory the cook was made with.

    It holds the last cook's Viewer stage too, while the cook inspector shows it.
    """

    tree_stage: Usd.Stage
    tree_cook: proscenium_cook.TreeCook
    base_directory: str | None
    viewer_stage: Usd.Stage | None = None


_kept_cooks: dict[int, KeptCook] = {}

FILL_IN_UNDO_MESSAGE = "Fill In Set Attribute Types"


def cook_tree(tree: bpy.types.NodeTree) -> proscenium_cook.CookResult:
    """Cook tree with its active Viewer, writing it into its kept stage first, and show the Viewer's stage.

    Values are clamped to their USD types' ranges first, so the tree layer can hold them (cook_tree_layer.clamp_values).
    """
    kept = _kept_cook(tree)
    cook_tree_layer.clamp_values(tree)
    scratch = Sdf.Layer.CreateAnonymous("cook_tree")
    cook_tree_layer.write_tree_layer(tree, scratch)
    kept.tree_stage.GetRootLayer().TransferContent(scratch)
    viewer = active_viewer(tree)
    result = kept.tree_cook.cook(viewer)
    kept.viewer_stage = result.viewer_stage
    cook_inspector.show_viewer_stage(tree, viewer, result.viewer_stage)
    return result


@dataclass(frozen=True, slots=True)
class FilledType:
    """A Set Attribute's Type a cook filled in, and whether its unlinked Value was reset, which the Type can't hold."""

    before: str
    after: str
    value_reset: bool


def fill_in_types(tree: bpy.types.NodeTree, result: proscenium_cook.CookResult) -> dict[str, FilledType]:
    """Set each Set Attribute's Type in Value mode to the type result gives it (proscenium_cook.set_attribute_type).

    Type's update replaces Value's socket for a type of another Blender socket, and an unlinked Value is carried over
    where the new type holds it. Gives each node whose Type changed, by name.
    """
    filled: dict[str, FilledType] = {}
    for node in _set_attribute_nodes(tree):
        definition: cook_node_types.CookNodeDefinition = node.cook_definition
        report = result.node_reports.get(node.name)
        mode, type_attribute = definition.attribute("props:mode"), definition.attribute("props:type")
        value_attribute = definition.attribute("inputs:value")
        assert mode is not None and type_attribute is not None and value_attribute is not None  # Set Attribute's
        if report is None or getattr(node, mode.property_name) != "value":  # a block ignores Type
            continue
        found, current = proscenium_cook.set_attribute_type(report), getattr(node, type_attribute.property_name)
        if found is None or found == current:
            continue
        value = _unlinked_value(node, value_attribute.base_name)
        setattr(node, type_attribute.property_name, found)
        reset = False
        if value is not None:
            socket = next(socket for socket in node.inputs if socket.identifier == value_attribute.base_name)
            reset = not cook_value_sockets.carry_value(socket, current, found, value)
        filled[node.name] = FilledType(current, found, reset)
    return filled


def cook_filling_in_types(tree: bpy.types.NodeTree) -> tuple[proscenium_cook.CookResult, dict[str, FilledType]]:
    """Cook tree, then fill in its Set Attributes' Types and cook it again, until no Type changes; the last cook.

    An error stops a chain, so a Set Attribute after a mistyped one reports its attributes only once that one's Type is
    filled in. Each pass fills in at least one more node, so there are at most as many passes as Set Attributes.
    """
    result = cook_tree(tree)
    filled: dict[str, FilledType] = {}
    for _ in _set_attribute_nodes(tree):
        changed = fill_in_types(tree, result)
        if not changed:
            break
        for name, fill in changed.items():
            first = filled.get(name)
            filled[name] = (
                fill if first is None else FilledType(first.before, fill.after, first.value_reset or fill.value_reset)
            )
        result = cook_tree(tree)
    return result, filled


def filled_type_lines(filled: dict[str, FilledType]) -> list[str]:
    """Each Type filled in, and each Value it reset, which holds back synchronization, as the console shows them."""
    lines = []
    for name, fill in sorted(filled.items()):
        lines.append(f"Filled in the Type of {name!r} from its matched attributes: {fill.before} -> {fill.after}")
        if fill.value_reset:
            lines.append(
                f"  Its Value doesn't fit {fill.after}, so it's now {fill.after}'s default: set it, and cook again;"
                " this cook synchronizes no binding"
            )
    return lines


def active_viewer(tree: bpy.types.NodeTree) -> str | None:
    """The node ID the tree's Viewer dropdown names, else None.

    A name that's no longer a Viewer's, after a delete or a rename, is still given, so the cook warns unknown-viewer.
    """
    return getattr(tree, cook_node_types.VIEWER_PROPERTY) or None


def tree_stage(tree: bpy.types.NodeTree) -> Usd.Stage | None:
    """The stage holding the tree's layer as last cooked, or None before its first cook."""
    kept = _kept_cooks.get(tree.session_uid)
    return kept.tree_stage if kept is not None else None


def forget_cooks() -> None:
    """Drop every kept cook, as loading a file does, and with them the stage the cook inspector shows."""
    _kept_cooks.clear()
    cook_inspector.forget_shown()


def cook_report(
    tree: bpy.types.NodeTree,
    result: proscenium_cook.CookResult,
    synchronizations: list[cook_bindings.StageOutputSync],
    removals: list[cook_bindings.BindingRemoval],
    *,
    with_tree_layer: bool,
) -> str:
    """What a cook gave, and what its Stage Outputs' bindings did with it, as the console shows it."""
    viewer = active_viewer(tree)
    lines = [f"=== Proscenium cook of {tree.name!r}, Viewer {viewer!r} ==="]
    if with_tree_layer and (stage := tree_stage(tree)) is not None:
        lines += ["--- Tree layer ---", stage.GetRootLayer().ExportToString()]
    lines.append("--- Tree diagnostics ---")
    lines += _diagnostic_lines(result.tree_diagnostics) or ["  (none)"]
    lines.append("--- Node reports ---")
    for node_id, report in sorted(result.node_reports.items()):
        lines.append(f"  {node_id!r}:")
        lines += [f"  {line}" for line in _diagnostic_lines(report.diagnostics)]
        for key, value in sorted(report.report_data.items()):
            lines.append(f"      {key}: {value!r}")
    if not result.node_reports:
        lines.append("  (none)")
    # Which nodes have a stage, not what it holds: the cook inspector shows the Viewer's.
    lines.append("--- Stages ---")
    lines += [f"  Stage Output {node_id!r}" for node_id in sorted(result.stage_outputs)]
    if result.viewer_stage is not None:
        lines.append(f"  Viewer {viewer!r}")
    if not result.stage_outputs and result.viewer_stage is None:
        lines.append("  (none)")
    lines.append("--- Bindings ---")
    lines += cook_bindings.sync_report_lines(synchronizations)
    lines.append("--- Removed bindings ---")
    lines += cook_bindings.removal_report_lines(removals)
    return "\n".join(lines)


def diagnostic_counts(result: proscenium_cook.CookResult) -> tuple[int, int]:
    """The cook's errors and warnings, the tree's and every node's."""
    diagnostics = [*result.tree_diagnostics]
    for report in result.node_reports.values():
        diagnostics += report.diagnostics
    errors = sum(diagnostic.severity == proscenium_cook.Severity.ERROR for diagnostic in diagnostics)
    return errors, len(diagnostics) - errors


class PROSCENIUM_OT_cook_tree(bpy.types.Operator):  # noqa: N801 - Blender's operator naming
    """Cook the edited tree, synchronize its Stage Outputs' bindings, remove those none names, and print it all."""

    bl_idname = "proscenium.cook_tree"
    bl_label = "Cook"
    bl_options = {"REGISTER"}  # noqa: RUF012 - Blender's field; no UNDO: the bindings push their own steps

    @classmethod
    @override
    def poll(cls, context: Any) -> bool:
        """Only in a node editor showing a cook tree."""
        return _edited_tree(context) is not None

    @override
    def execute(self, context: Any) -> set[OperatorReturnItems]:
        """Cook, fill in Set Attribute's Types and cook again, synchronize, remove, print, and report the counts."""
        tree = _edited_tree(context)
        assert tree is not None  # poll
        result, filled = cook_filling_in_types(tree)
        if filled:
            bpy.ops.ed.undo_push(message=FILL_IN_UNDO_MESSAGE)
        # A reset Value isn't one the user set, so it isn't published.
        held = any(fill.value_reset for fill in filled.values())
        synchronizations = [] if held else cook_bindings.synchronize_stage_outputs(tree, result)
        removals = cook_bindings.remove_unnamed_bindings(tree)
        with_tree_layer = getattr(tree, cook_node_types.PRINT_TREE_LAYER_PROPERTY)
        if filled:
            print("\n".join(filled_type_lines(filled)))
        print(cook_report(tree, result, synchronizations, removals, with_tree_layer=with_tree_layer))
        errors, warnings = diagnostic_counts(result)
        stages = len(result.stage_outputs) + (result.viewer_stage is not None)
        failed = sum(sync.failed for sync in synchronizations)
        failed_removals = sum(removal.failed for removal in removals)
        self.report(
            {"WARNING"} if held else {"INFO"},
            f"Cooked {stages} stage(s): {errors} error(s), {warnings} warning(s), {failed} failed synchronization(s),"
            f" {failed_removals} failed removal(s), {len(filled)} filled-in Type(s)"
            f"{', no synchronization: a Value was reset' if held else ''}; see the console",
        )
        return {"FINISHED"}


class PROSCENIUM_PT_cook_tree(bpy.types.Panel):  # noqa: N801 - Blender's panel naming
    """The cook button, whether it prints the tree's layer, which Viewer it cooks, and Stage Outputs with no scene."""

    bl_idname = "PROSCENIUM_PT_cook_tree"
    bl_label = "Cook"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "UI"
    bl_category = "Proscenium"

    @classmethod
    @override
    def poll(cls, context: Any) -> bool:
        """Only in a node editor showing a cook tree."""
        return _edited_tree(context) is not None

    @override
    def draw(self, context: Any) -> None:
        """The cook button, the checkbox for printing the tree's layer, the Viewer dropdown, and scenes missing."""
        tree = _edited_tree(context)
        assert tree is not None  # poll
        layout: Any = self.layout
        layout.operator(PROSCENIUM_OT_cook_tree.bl_idname, icon="PLAY")
        layout.prop(tree, cook_node_types.PRINT_TREE_LAYER_PROPERTY)
        layout.prop(tree, cook_node_types.VIEWER_PROPERTY, icon="HIDE_OFF")
        viewer = active_viewer(tree)
        if viewer is not None and viewer not in cook_node_types.viewer_names(tree):
            layout.label(text=f"No Viewer is named {viewer!r}", icon="ERROR")
        for node in cook_bindings.stage_output_nodes(tree):
            if getattr(node, cook_node_types.SCENE_PROPERTY) is None:
                layout.label(text=f"{node.name}: {cook_bindings.NO_SCENE}", icon="ERROR")


CLASSES = (PROSCENIUM_OT_cook_tree, PROSCENIUM_PT_cook_tree)


def _edited_tree(context: Any) -> bpy.types.NodeTree | None:
    space: Any = context.space_data
    tree = getattr(space, "edit_tree", None)
    return tree if tree is not None and tree.bl_idname == cook_node_types.TREE_IDNAME else None


def _kept_cook(tree: bpy.types.NodeTree) -> KeptCook:
    """The tree's kept cook, made again when the base directory for // paths has changed."""
    base_directory = bpy.path.abspath("//") if bpy.data.filepath else None
    kept = _kept_cooks.get(tree.session_uid)
    if kept is None:
        stage = Usd.Stage.CreateInMemory()
        kept = KeptCook(stage, proscenium_cook.TreeCook(stage, base_directory), base_directory)
    elif kept.base_directory != base_directory:
        tree_cook = proscenium_cook.TreeCook(kept.tree_stage, base_directory)
        kept = KeptCook(kept.tree_stage, tree_cook, base_directory, kept.viewer_stage)
    _kept_cooks[tree.session_uid] = kept
    return kept


def _set_attribute_nodes(tree: bpy.types.NodeTree) -> list[Any]:
    return [
        node
        for node in tree.nodes
        if getattr(getattr(node, "cook_definition", None), "type_name", "") == "SetAttribute"
    ]


def _unlinked_value(node: Any, identifier: str) -> Any:
    """The value an input of node holds while no live link feeds it, which the cook then reads; None while one does."""
    socket = next(socket for socket in node.inputs if socket.identifier == identifier)
    if any(not link.is_muted for link in socket.links) or not hasattr(socket, "default_value"):
        return None
    return cook_value_sockets.socket_value(socket)


def _diagnostic_lines(diagnostics: Iterable[proscenium_cook.NodeDiagnostic]) -> list[str]:
    lines = []
    for diagnostic in diagnostics:
        where = f" (at {diagnostic.source_path})" if diagnostic.source_path else ""
        lines.append(f"    {diagnostic.severity.value} {diagnostic.code.value}: {diagnostic.message}{where}")
    return lines
