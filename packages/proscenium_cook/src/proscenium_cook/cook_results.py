"""What a cook returns: its stages, each node's report, and the tree's own diagnostics (docs/plans/cook-module.md).

These are the cook's own types, not proscenium_sync.results': the cook's reports are per node, not a binding's.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pxr import Usd

    from .diagnostic_codes import DiagnosticCode


class Severity(StrEnum):
    """How bad a diagnostic's problem is."""

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class NodeDiagnostic:
    """One problem: its severity, its code, what it says, and the path in the authored layer it concerns."""

    severity: Severity
    code: DiagnosticCode
    message: str
    source_path: str | None = None  # the path in the tree's layer it concerns; None for none


@dataclass(frozen=True)
class NodeReport:
    """One node's diagnostics, in the order the cook found them, and its report data."""

    diagnostics: tuple[NodeDiagnostic, ...]
    # A zone begin's tables, or Set Attribute's attributeTypes, each type with an attribute that has it; empty for
    # a node that reports none.
    report_data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CookResult:
    """One cook's stages and reports, each but the Viewer's keyed by node ID."""

    stage_outputs: dict[str, Usd.Stage]  # one per Stage Output that has a stage
    viewer_stage: Usd.Stage | None  # the active Viewer's, None when it has none or no Viewer is active
    node_reports: dict[str, NodeReport]  # one per node with diagnostics or report data
    tree_diagnostics: tuple[NodeDiagnostic, ...]  # problems that belong to no node
