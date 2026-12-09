"""TreeCook, the cook of one node tree given as a USD stage (docs/plans/cook-module.md "The interface")."""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from pxr import Sdf

from . import tree_cook
from .cook_results import CookResult, NodeDiagnostic, NodeReport, Severity
from .diagnostic_codes import DiagnosticCode

if TYPE_CHECKING:
    from pxr import Usd

# The node definitions file, which the front end also builds its node types from.
NODE_DEFINITIONS_PATH = Path(__file__).with_name("node_definitions.usda")

# Compared as strings, so a code DiagnosticCode lacks fails the import too, rather than raising ValueError.
if frozenset(tree_cook.diagnostic_codes()) != frozenset(code.value for code in DiagnosticCode):
    raise ImportError("The cook's module reports other diagnostic codes than proscenium_cook.DiagnosticCode")


@cache
def _definitions() -> tree_cook.NodeDefinitions:
    """The shipped node definitions, loaded once a process; loading checks them against the node registry."""
    return tree_cook.NodeDefinitions(str(NODE_DEFINITIONS_PATH))


def link_problem(
    output_type: str,
    output_attribute: str,
    input_type: str,
    input_attribute: str,
    *,
    output_value_type: str = "",
    input_value_type: str = "",
) -> str | None:
    """Why the cook rejects a link from one node type's output to another's input, or None when it takes it.

    Attributes are named in full, such as outputs:layer. A dynamically typed value takes the socket type its node's
    Type names, such as float3, as output_value_type or input_value_type; "" means its definition's. This is the check
    the cook gives incompatible-link for, so a front end can mark the link invalid as it's made. Raises ValueError for
    a type or attribute the definitions don't have, or a value type no socket carries.
    """
    problem = _definitions().link_problem(
        output_type, output_attribute, input_type, input_attribute, output_value_type, input_value_type
    )
    return problem or None


def socket_value_types() -> tuple[str, ...]:
    """The cook's value socket types, by their role-less names, such as float3: every type a value socket carries."""
    return tuple(tree_cook.socket_value_types())


def tree_value_type(type_name: str) -> str | None:
    """The value type a tree stores a value of type_name with; None when no value socket carries type_name.

    Two rules turn type_name into the stored type:
    - A role is dropped, since a socket carries only the stored type: color3f is stored as float3.
    - An asset is stored as a string, so the tree keeps its path as the user typed it.

    For example, a Value node whose Type is color3f stores its value as a float3, and an unauthored one reads as the
    float3 default, (0, 0, 0).
    """
    return tree_cook.tree_value_type(type_name) or None


def set_attribute_type(report: NodeReport) -> str | None:
    """The type to fill in a Set Attribute's Type with after a cook, from the node's report; None to leave Type be.

    It's the one type, with its role, that every attribute the node matched has on the zone's stage, by its
    attributeTypes report data, when Type's menu offers it, so not an array's. Matched attributes of two types, or
    only new ones, which have none yet, give None (docs/phase3/node-tree.md "Set Attribute"). Type is ignored in Block
    mode, so a front end fills it in only in Value mode.
    """
    types = report.report_data.get("attributeTypes", {})
    if len(types) != 1:
        return None
    (found,) = types
    return found if found in _type_menu() else None


@cache
def _type_menu() -> frozenset[str]:
    """The tokens Set Attribute's Type offers."""
    layer = Sdf.Layer.FindOrOpen(str(NODE_DEFINITIONS_PATH))
    return frozenset(layer.GetAttributeAtPath("/SetAttribute.props:type").allowedTokens)


class TreeCook:
    """The cook of one tree: it holds the tree's stage until it's dropped, and never edits it.

    It reads only the stage's root layer. Problems in the tree are diagnostics in each cook's result; it raises only
    for misuse, such as no stage. Its state, the zones' layers and each node's cache, stays between cooks, so
    returned stages keep composing the same layers.
    """

    _cook: tree_cook.TreeCook

    def __init__(self, tree_stage: Usd.Stage, base_directory: str | Path | None = None) -> None:
        """Hold tree_stage; base_directory is where // paths start, and None means they're errors."""
        if tree_stage is None:
            raise ValueError("TreeCook needs the tree's stage")
        self._cook = tree_cook.TreeCook(
            tree_stage, "" if base_directory is None else str(base_directory), _definitions()
        )

    def cook(self, viewer: str | None = None) -> CookResult:
        """Cook the whole tree, and return its stages and reports.

        viewer is the node ID of the one Viewer to cook, the one the editor shows, or None for none; the tree's other
        Viewers don't run. One that names no Viewer of the tree, such as a deleted Viewer's, is a tree warning,
        unknown-viewer, and the cook goes on with no Viewer.
        """
        raw = self._cook.cook("" if viewer is None else viewer)
        return CookResult(
            stage_outputs=dict(raw["stage_outputs"]),
            viewer_stage=raw["viewer_stage"],
            node_reports={
                node_id: NodeReport(_diagnostics(diagnostics), dict(report_data))
                for node_id, (diagnostics, report_data) in raw["node_reports"].items()
            },
            tree_diagnostics=_diagnostics(raw["tree_diagnostics"]),
        )


def _diagnostics(raw: list[tuple[str, str, str, str]]) -> tuple[NodeDiagnostic, ...]:
    return tuple(
        NodeDiagnostic(Severity(severity), DiagnosticCode(code), message, source_path or None)
        for severity, code, message, source_path in raw
    )
