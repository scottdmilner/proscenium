"""The node registry's and the diagnostic codes' part of tools/node_attributes.py's output.

From the node definitions' customData: each node type's role and hooks, which name the functions its .cpp defines;
the registry's list of them, tree_cook/nodes/node_list.cpp; and the diagnostic codes, each node type's own and the
cook's own, as C++ constants and as Python's DiagnosticCode (docs/plans/cook-module.md "Node types in C++"). Each
generated file's text is its template's in tools/node_templates/, which this module renders.
"""

from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import jinja2

if TYPE_CHECKING:
    from pxr import Sdf

HEADER_SUFFIX = "_attributes.h"
NODE_LIST = "node_list.cpp"  # beside the headers
OUTPUT_NAMESPACE = "outputs:"
ROLES = ("value", "authoring", "zone", "task")
LINE_LENGTH = 120  # ruff's and clang-format's
HOOKS = {
    "authoring": ("check",),
    "zone": ("file", "startsFrom", "contextLayer", "finish", "outputs"),
    "task": ("file",),
}
# The generated files' templates, one per kind of file. A block tag's line leaves no blank line of its own, and an
# undefined name is an error rather than empty text.
TEMPLATES = jinja2.Environment(
    loader=jinja2.FileSystemLoader(Path(__file__).parent / "node_templates"),
    autoescape=False,  # C++ and Python, not HTML
    undefined=jinja2.StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
)


def render_template(name: str, **context: object) -> str:
    """The template in tools/node_templates/, rendered with context."""
    return TEMPLATES.get_template(name).render(**context)


def header_name(type_name: str) -> str:
    """A node type's header, in snake case beside its .cpp: SetAttribute's is set_attribute_attributes.h."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", type_name).lower() + HEADER_SUFFIX


@dataclass(frozen=True)
class NodeFunction:
    """One of a node type's functions, in its role's signature, which the type's .cpp defines."""

    # Its place in the role's registration: compute, author, outputs, check, run, file, startsFrom, contextLayer, or
    # finish.
    hook: str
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
        # An authoring node computes its value outputs, if it has any, with no stage (node_roles.h), and its check hook
        # gets no stage either.
        check = NodeFunction("check", f"Check{type_name}", f"void Check{type_name}(const ValueContext& context);")
        return [author, *([outputs] if _has_value_outputs(prim) else []), *([check] if "check" in hooks else [])]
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
        "contextLayer": NodeFunction(
            "contextLayer",
            f"{type_name}ContextLayer",
            f"PXR_NS::SdfLayerHandle {type_name}ContextLayer(const NodeContext& context);",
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
        "authoring": ("AuthoringRole", ["author", "outputs", "check"]),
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
    """The registry's list of every node type's functions and codes, before the comment wrapper and clang-format."""
    by_name = sorted(prims, key=lambda prim: prim.name)
    codes: dict[str, str] = {}  # a code several types report is listed once, as the first type's
    for prim in by_name:
        for code in diagnostic_codes(dict(prim.customData)):
            codes.setdefault(code, f"{prim.name}Diagnostics::{code_constant(code)}")
    nodes = [
        {"name": prim.name, "header": header_name(prim.name), "registration": registration(prim)} for prim in by_name
    ]
    return render_template(
        "node_list.cpp.j2", definitions_name=definitions_name, nodes=nodes, codes=list(codes.values())
    )


def code_fields(codes: dict[str, str]) -> list[dict[str, str]]:
    """Each code, with its C++ constant and its meaning, as the C++ templates take them."""
    return [{"name": code, "constant": code_constant(code), "meaning": meaning} for code, meaning in codes.items()]


def render_cook_codes(layer: Sdf.Layer, definitions_name: str) -> str:
    """DiagnosticCode, with the cook's own codes, before the comment wrapper and clang-format."""
    codes = code_fields(diagnostic_codes(dict(layer.customLayerData)))
    return render_template("cook_diagnostic_codes.h.j2", definitions_name=definitions_name, codes=codes)


def _python_member(code: str, comment: str) -> dict[str, object]:
    # A comment too long for its line goes above it, wrapped to the line length, which ruff doesn't wrap.
    member = code_member(code)
    inline = len(f'    {member} = "{code}"') + len(comment) + 4 <= LINE_LENGTH
    wrapped = [] if inline else textwrap.wrap(comment, LINE_LENGTH - len("    # "))
    return {"member": member, "name": code, "comment": comment, "inline": inline, "wrapped": wrapped}


def render_python_codes(layer: Sdf.Layer, definitions_name: str) -> str:
    """Python's DiagnosticCode, with every code, before the comment wrapper and ruff format."""
    own = diagnostic_codes(dict(layer.customLayerData))
    # Each node type's code, by its meaning: one meaning several types give a code is written once, naming them all.
    meanings: dict[str, dict[str, list[str]]] = {}
    for prim in layer.rootPrims:
        for code, meaning in diagnostic_codes(dict(prim.customData)).items():
            meanings.setdefault(code, {}).setdefault(meaning, []).append(prim.name)
    nodes = [
        _python_member(code, "; ".join(f"{', '.join(types)}: {meaning}" for meaning, types in meanings[code].items()))
        for code in sorted(meanings)
    ]
    return render_template(
        "diagnostic_codes.py.j2",
        definitions_name=definitions_name,
        own=[_python_member(code, meaning) for code, meaning in own.items()],
        nodes=nodes,
    )
