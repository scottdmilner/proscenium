"""The node registry's and the diagnostic codes' part of tools/node_attributes.py's output.

From the node definitions' customData: each node type's role and hooks, which name the functions its .cpp defines;
the registry's list of them, tree_cook/nodes/node_list.cpp; and the diagnostic codes, each node type's own and the
cook's own, as C++ constants and as Python's DiagnosticCode (docs/plans/cook-module.md "Node types in C++").
"""

from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pxr import Sdf

HEADER_SUFFIX = "_attributes.h"
NODE_LIST = "node_list.cpp"  # beside the headers
OUTPUT_NAMESPACE = "outputs:"
ROLES = ("value", "authoring", "zone", "task")
LINE_LENGTH = 120  # ruff's and clang-format's
HOOKS = {"zone": ("file", "startsFrom", "finish", "outputs"), "task": ("file",)}


def header_name(type_name: str) -> str:
    """A node type's header, in snake case beside its .cpp: SetAttribute's is set_attribute_attributes.h."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", type_name).lower() + HEADER_SUFFIX


@dataclass(frozen=True)
class NodeFunction:
    """One of a node type's functions, in its role's signature, which the type's .cpp defines."""

    hook: str  # its place in the role's registration: compute, author, outputs, run, file, startsFrom, or finish
    name: str  # such as AuthorCreatePrim
    declaration: str


def node_role(prim: Sdf.PrimSpec) -> str:
    """The node type's role, from its customData."""
    role = dict(prim.customData).get("role")
    if role not in ROLES:
        raise SystemExit(f"{prim.name}: customData role must be one of {', '.join(ROLES)}, not {role!r}")
    return str(role)


def node_functions(prim: Sdf.PrimSpec) -> list[NodeFunction]:
    """The functions the node type's role and hooks name, in its registration's order."""
    type_name, role = prim.name, node_role(prim)
    hooks = list(dict(prim.customData).get("hooks", []))
    allowed = HOOKS.get(role, ())
    if unknown := [hook for hook in hooks if hook not in allowed]:
        raise SystemExit(f"{type_name}: a {role} node takes no hooks {unknown}; it takes {list(allowed)}")
    outputs = NodeFunction(
        "outputs", f"Compute{type_name}Outputs", f"NodeOutputs Compute{type_name}Outputs(const ValueContext& context);"
    )
    if role == "value":
        return [NodeFunction("compute", outputs.name, outputs.declaration)]
    if role == "authoring":
        author = NodeFunction("author", f"Author{type_name}", f"void Author{type_name}(AuthoringContext& context);")
        # An authoring node computes its value outputs, if it has any, with no stage (node_roles.h).
        return [author, outputs] if _has_value_outputs(prim) else [author]
    file = NodeFunction("file", f"{type_name}File", f"NodeFile {type_name}File(const NodeContext& context);")
    if role == "task":
        run = NodeFunction("run", f"Run{type_name}", f"void Run{type_name}(TaskContext& context);")
        return [run, *([file] if "file" in hooks else [])]
    zone_hooks = {
        "file": file,
        "startsFrom": NodeFunction(
            "startsFrom",
            f"{type_name}StartsFrom",
            f"std::optional<PXR_NS::SdfLayerHandle> {type_name}StartsFrom(const NodeContext& context);",
        ),
        "finish": NodeFunction("finish", f"Finish{type_name}", f"void Finish{type_name}(AuthoringContext& context);"),
        "outputs": NodeFunction(
            "outputs", outputs.name, f"NodeOutputs {outputs.name}(const PXR_NS::SdfLayerHandle& layer);"
        ),
    }
    return [zone_hooks[hook] for hook in HOOKS["zone"] if hook in hooks]


def _has_value_outputs(prim: Sdf.PrimSpec) -> bool:
    return any(
        attribute.name.startswith(OUTPUT_NAMESPACE) and dict(attribute.customData).get("socket") != "EditableLayer"
        for attribute in prim.attributes
    )


def registration(prim: Sdf.PrimSpec) -> str:
    """The node type's role behavior in the registry, its hooks absent as nullptr."""
    by_hook = {function.hook: function.name for function in node_functions(prim)}
    role = node_role(prim)
    slots = {
        "value": ("ValueRole", ["compute"]),
        "authoring": ("AuthoringRole", ["author", "outputs"]),
        "zone": ("ZoneRole", list(HOOKS["zone"])),
        "task": ("TaskRole", ["run", "file"]),
    }[role]
    return f"{slots[0]}{{{', '.join(by_hook.get(slot, 'nullptr') for slot in slots[1])}}}"


def diagnostic_codes(custom_data: dict[str, object]) -> dict[str, str]:
    """A customData's diagnostics: each code, such as array-attribute, mapped to what it means."""
    codes = dict(custom_data.get("diagnostics", {}))  # ty: ignore[no-matching-overload] - a VtDictionary
    # A code starts with a letter, so its Python member is a name: 2d-only would be 2D_ONLY.
    if bad := [code for code in codes if not re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", code)]:
        raise SystemExit(f"diagnostic codes are lowercase words joined by hyphens, starting with a letter, not {bad}")
    return {str(code): str(meaning) for code, meaning in codes.items()}


def check_node_codes(layer: Sdf.Layer) -> None:
    """Refuse a node type's code that is one of the cook's own, before any file is rendered."""
    own = diagnostic_codes(dict(layer.customLayerData))
    for prim in layer.rootPrims:
        if clash := sorted(own.keys() & diagnostic_codes(dict(prim.customData)).keys()):
            raise SystemExit(f"{prim.name}: {', '.join(clash)} are the cook's own codes")


def code_constant(code: str) -> str:
    """A code's C++ constant: kArrayAttribute for array-attribute."""
    return "k" + "".join(word.capitalize() for word in code.split("-"))


def code_member(code: str) -> str:
    """A code's Python member: ARRAY_ATTRIBUTE for array-attribute."""
    return code.upper().replace("-", "_")


def render_node_list(prims: list[Sdf.PrimSpec], definitions_name: str) -> str:
    """The registry's list of every node type's functions, and every node type's codes, before clang-format."""
    by_name = sorted(prims, key=lambda prim: prim.name)
    seen: set[str] = set()
    codes: list[str] = []
    for prim in by_name:
        for code in diagnostic_codes(dict(prim.customData)):
            if code not in seen:  # a code several types report is listed once
                seen.add(code)
                codes.append(f"{prim.name}Diagnostics::{code_constant(code)}")
    return "\n".join(
        [
            f"// The node registry's list, generated by tools/node_attributes.py from {definitions_name}: each node",
            "// type's functions, in its role's registration, and every node type's diagnostic codes. Don't edit it:",
            "// change the definitions and run `uv run python tools/node_attributes.py render`.",
            "#include <vector>",
            "",
            *(f'#include "nodes/{header_name(prim.name)}"' for prim in by_name),
            '#include "nodes/node_registry.h"',
            "",
            "namespace proscenium {",
            "",
            "const std::vector<NodeRegistration>& NodeRegistry() {",
            "  static const std::vector<NodeRegistration> registry{",
            *(f'      {{"{prim.name}", {registration(prim)}}},' for prim in by_name),
            "  };",
            "  return registry;",
            "}",
            "",
            "const std::vector<DiagnosticCode>& NodeDiagnosticCodes() {",
            "  static const std::vector<DiagnosticCode> codes{",
            *(f"      {code}," for code in codes),
            "  };",
            "  return codes;",
            "}",
            "",
            "}  // namespace proscenium",
            "",
        ]
    )


def render_cook_codes(layer: Sdf.Layer, definitions_name: str) -> str:
    """DiagnosticCode, with the cook's own codes, before clang-format."""
    codes = diagnostic_codes(dict(layer.customLayerData))
    return "\n".join(
        [
            f"// DiagnosticCode, generated by tools/node_attributes.py from {definitions_name}'s customLayerData: the",
            "// cook's own codes, which belong to no node type. Don't edit it: change the definitions and run",
            "// `uv run python tools/node_attributes.py render`.",
            "#pragma once",
            "",
            "#include <array>",
            "",
            "namespace proscenium {",
            "",
            "// A diagnostic's problem, by its stable code, such as \"missing-tree\", which Python's DiagnosticCode",
            "// lists. A node type's own codes are its <Type>Diagnostics' (nodes/<type>_attributes.h), and the",
            "// cook's own these. Only the generated constants construct one, so every code reported is one Python",
            "// knows.",
            "class DiagnosticCode {",
            " public:",
            "  [[nodiscard]] constexpr const char* name() const { return name_; }",
            "",
            *(
                line
                for code, meaning in codes.items()
                for line in (f"  // {meaning}", f"  static const DiagnosticCode {code_constant(code)};")
            ),
            "",
            " private:",
            "  friend class NodeDiagnosticsBase;",
            "  constexpr explicit DiagnosticCode(const char* name) : name_(name) {}",
            "",
            "  const char* name_;",
            "};",
            "",
            "// The base of each node type's generated <Type>Diagnostics, which defines its codes with Define.",
            "class NodeDiagnosticsBase {",
            " protected:",
            "  static constexpr DiagnosticCode Define(const char* name) { return DiagnosticCode(name); }",
            "};",
            "",
            *(f'inline constexpr DiagnosticCode DiagnosticCode::{code_constant(code)}{{"{code}"}};' for code in codes),
            "",
            "// The cook's own codes, which Python's DiagnosticCode lists with every node type's",
            "// (NodeDiagnosticCodes).",
            "inline constexpr std::array kCookDiagnosticCodes{",
            *(f"    DiagnosticCode::{code_constant(code)}," for code in codes),
            "};",
            "",
            "}  // namespace proscenium",
            "",
        ]
    )


def render_python_codes(layer: Sdf.Layer, definitions_name: str) -> str:
    """Python's DiagnosticCode, with every code, before ruff format."""
    own = diagnostic_codes(dict(layer.customLayerData))
    # Each node type's code, by its meaning: one meaning several types give a code is written once, naming them all.
    meanings: dict[str, dict[str, list[str]]] = {}
    for prim in layer.rootPrims:
        for code, meaning in diagnostic_codes(dict(prim.customData)).items():
            meanings.setdefault(code, {}).setdefault(meaning, []).append(prim.name)

    def member(code: str, comment: str) -> list[str]:
        line = f'    {code_member(code)} = "{code}"'
        # A comment too long for its line goes above it, wrapped to the line length, which ruff doesn't wrap.
        if len(line) + len(comment) + 4 <= LINE_LENGTH:
            return [f"{line}  # {comment}"]
        return [*textwrap.wrap(comment, LINE_LENGTH, initial_indent="    # ", subsequent_indent="    # "), line]

    lines = [
        f'"""The cook\'s diagnostic codes, generated by tools/node_attributes.py from {definitions_name}.',
        "",
        "Don't edit it: change the definitions and run `uv run python tools/node_attributes.py render`. The cook's",
        "module reports the same list (tree_cook.diagnostic_codes()), which importing cook_api checks.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "from enum import StrEnum",
        "",
        "",
        "class DiagnosticCode(StrEnum):",
        '    """The stable code naming a diagnostic\'s problem, which callers and tests identify it by."""',
        "",
        "    # The cook's own, which belong to no node type:",
    ]
    for code, meaning in own.items():
        lines += member(code, meaning)
    lines.append("    # The node types' own:")
    for code in sorted(meanings):
        lines += member(code, "; ".join(f"{', '.join(types)}: {meaning}" for meaning, types in meanings[code].items()))
    return "\n".join([*lines, ""])
