"""Write the cook's C++ interface to its node types, and Python's diagnostic codes, from its node definitions.

    uv run python tools/node_attributes.py render   # rewrite every generated file from node_definitions.usda
    uv run python tools/node_attributes.py check    # fail if any of them is out of date (a pre-commit hook)

It writes (docs/plans/cook-module.md "Node types in C++"):
- each node type's header, tree_cook/nodes/<type>_attributes.h, beside its .cpp: its typed inputs and properties, with
  the reader that fills them through tree_cook/node_input_reader.h; its typed outputs, with the writer that commits
  them by name; its role's functions, which its .cpp defines; and its diagnostic codes, as <Type>Diagnostics::k<Code>;
- tree_cook/nodes/node_list.cpp, the node registry's list of every type's functions, and every type's codes;
- tree_cook/cook_diagnostic_codes.h, DiagnosticCode with the cook's own codes, from the layer's customLayerData;
- diagnostic_codes.py, Python's DiagnosticCode, with every code.
- A value socket or property gets the C++ type of its SdfValueTypeName.
- A Layer input is an SdfLayerHandle in a LayerInput, several for a multi-input; a File input a FileInput; a Prim an
  SdfPath; a Prims an SdfPathExpression. An output of each kind has the same type, with a Layer's handle and a File's
  identifier held bare.
- An Editable Layer input or output is its context's, so neither struct holds it.
- An optional property is an AuthoredField, and a dynamically typed input or output a VtValue.
- A member is named for its attribute, in camel case, with a trailing underscore for a C++ keyword: inputs:template's
  is template_, named by the constant kTemplate.
The files are checked in, formatted with the cook's .clang-format or ruff, so a diff shows what changed in an interface
and the build needs no generation step. Before either formatter, the comment wrapper (tools/wrap_comments/) fills every
comment paragraph, as Claude Code's format hook does to an untracked file, whose every row its --changed counts as
changed; so neither that hook nor pre-commit changes a file as written, and check agrees with both.
"""

from __future__ import annotations

import argparse
import functools
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from pxr import Sdf

import native_build
from node_registry_rendering import (
    HEADER_SUFFIX,
    NODE_LIST,
    check_node_codes,
    code_fields,
    diagnostic_codes,
    header_name,
    node_functions,
    render_cook_codes,
    render_node_list,
    render_python_codes,
    render_template,
)
from wrap_comments import cpp_comments, python_comments

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "packages" / "proscenium_cook" / "src" / "proscenium_cook"
DEFINITIONS = PACKAGE / "node_definitions.usda"
HEADERS = PACKAGE / "tree_cook" / "nodes"
COOK_CODES = PACKAGE / "tree_cook" / "cook_diagnostic_codes.h"
PYTHON_CODES = PACKAGE / "diagnostic_codes.py"
CLANG_FORMAT_STYLE = PACKAGE / "tree_cook" / ".clang-format"
INPUT_NAMESPACES = ("inputs:", "props:")
OUTPUT_NAMESPACE = "outputs:"
PXR_TYPE = re.compile(r"\b(Gf|Sdf|Tf|Vt)(\w+)")
# The headers outside pxr that a C++ type needs.
STANDARD_HEADERS = {
    "std::string": "<string>",
    "std::int64_t": "<cstdint>",
    "std::uint64_t": "<cstdint>",
    "std::vector": "<vector>",
    "std::optional": "<optional>",
}
PXR_DIRECTORIES = {"Gf": "base/gf", "Sdf": "usd/sdf", "Tf": "base/tf", "Vt": "base/vt"}
# Types declared in a header of another name.
PXR_HEADERS = {"SdfLayerHandle": "pxr/usd/sdf/layer.h"}
# C++20's keywords and alternative tokens, which a member name can't be.
CPP_KEYWORDS = frozenset(
    """alignas alignof and and_eq asm auto bitand bitor bool break case catch char char16_t char32_t char8_t class
    co_await co_return co_yield compl concept const const_cast consteval constexpr constinit continue decltype
    default delete do double dynamic_cast else enum explicit export extern false float for friend goto if inline
    int long mutable namespace new noexcept not not_eq nullptr operator or or_eq private protected public
    register reinterpret_cast requires return short signed sizeof static static_assert static_cast struct switch
    template this thread_local throw true try typedef typeid typename union unsigned using virtual void volatile
    wchar_t while xor xor_eq""".split()
)


@dataclass(frozen=True)
class InputField:
    """One field of a node type's input struct, and the reader call that fills it."""

    attribute_name: str  # such as inputs:layer
    cpp_type: str
    reader_call: str  # such as Layer("inputs:layer")

    @property
    def member_name(self) -> str:
        """The attribute's name after its namespace, later namespaces joined in camel case: layer, itemFile, template_.

        A C++ keyword takes a trailing underscore.
        """
        return _member_name(self.attribute_name)

    @property
    def constant_name(self) -> str:
        """The struct's constant naming the field's attribute: kPath for props:path, kTemplate for inputs:template."""
        return _constant_name(self.attribute_name)


@dataclass(frozen=True)
class OutputField:
    """One field of a node type's output struct, and how the writer commits it."""

    attribute_name: str  # such as outputs:layer
    cpp_type: str
    # The value the writer commits, given the member's expression; the type a linked input reads
    # (node_input_reader.h): the value's own, a Layer's SdfLayerHandle, or a File's, Prim's, or Prims' string.
    committed: str  # such as "{member}.GetAsString()", a str.format string the template fills
    # Whether the member holds something to commit, given its expression; "" when it always does, as a value does.
    present: str  # such as "!{member}.IsEmpty()"

    @property
    def member_name(self) -> str:
        """The attribute's name after its namespace, later namespaces joined in camel case: layer, itemFile, template_.

        A C++ keyword takes a trailing underscore.
        """
        return _member_name(self.attribute_name)

    @property
    def constant_name(self) -> str:
        """The struct's constant naming the field's attribute: kPath for props:path, kTemplate for inputs:template."""
        return _constant_name(self.attribute_name)


def _camel_name(attribute_name: str) -> str:
    parts = attribute_name.split(":")[1:]
    return parts[0] + "".join(part[:1].upper() + part[1:] for part in parts[1:])


def _member_name(attribute_name: str) -> str:
    # A C++ keyword, such as inputs:template's, takes a trailing underscore.
    name = _camel_name(attribute_name)
    return name + "_" if name in CPP_KEYWORDS else name


def _constant_name(attribute_name: str) -> str:
    name = _camel_name(attribute_name)
    return "k" + name[:1].upper() + name[1:]


def value_cpp_type(type_name: Sdf.ValueTypeName) -> str:
    """The C++ type that holds a value of this USD type, qualified as the cook's sources spell it."""
    cpp = re.sub(r"\b(u?int64_t)\b", r"std::\1", type_name.cppTypeName)
    return PXR_TYPE.sub(r"PXR_NS::\1\2", cpp)


def input_field(attribute: Sdf.AttributeSpec) -> InputField | None:
    """The struct field an input or property becomes; None for an Editable Layer input, the context's."""
    name = attribute.name
    custom = dict(attribute.customData)
    socket = custom.get("socket")
    quoted = f'"{name}"'
    if socket == "EditableLayer":
        return None
    if socket == "Layer":
        if custom.get("multiInput"):
            return InputField(name, "std::vector<LayerInput>", f"Layers({quoted})")
        return InputField(name, "LayerInput", f"Layer({quoted})")
    if socket == "File":
        return InputField(name, "FileInput", f"File({quoted})")
    if socket == "Prim":
        return InputField(name, "PXR_NS::SdfPath", f"Prim({quoted})")
    if socket == "Prims":
        return InputField(name, "PXR_NS::SdfPathExpression", f"Prims({quoted})")
    if custom.get("dynamicType"):
        return InputField(name, "PXR_NS::VtValue", f"Dynamic({quoted})")
    cpp = value_cpp_type(attribute.typeName)
    if custom.get("optional"):
        return InputField(name, f"AuthoredField<{cpp}>", f"Optional<{cpp}>({quoted})")
    return InputField(name, cpp, f"Value<{cpp}>({quoted})")


def output_field(attribute: Sdf.AttributeSpec) -> OutputField | None:
    """The struct field an output becomes; None for an Editable Layer output, the context's."""
    name = attribute.name
    custom = dict(attribute.customData)
    socket = custom.get("socket")
    if socket == "EditableLayer":
        return None
    if socket == "Layer":
        return OutputField(name, "PXR_NS::SdfLayerHandle", "{member}", "{member}")
    if socket == "File":
        return OutputField(name, "std::string", "{member}", "!{member}.empty()")
    if socket == "Prim":
        return OutputField(name, "PXR_NS::SdfPath", "{member}.GetAsString()", "!{member}.IsEmpty()")
    if socket == "Prims":
        return OutputField(name, "PXR_NS::SdfPathExpression", "{member}.GetText()", "!{member}.IsEmpty()")
    if custom.get("dynamicType"):
        return OutputField(name, "PXR_NS::VtValue", "{member}", "!{member}.IsEmpty()")
    return OutputField(name, value_cpp_type(attribute.typeName), "{member}", "")


def _includes(cpp: list[str]) -> tuple[list[str], list[str]]:
    """The pxr and standard headers the C++ types in cpp need beyond node_input_reader.h and node_roles.h."""
    pxr = {"pxr/pxr.h"}
    standard: set[str] = set()
    for text in cpp:
        pxr |= {
            PXR_HEADERS.get(p + rest, f"pxr/{PXR_DIRECTORIES[p]}/{rest[:1].lower() + rest[1:]}.h")
            for p, rest in PXR_TYPE.findall(text)
        }
        standard |= {header for type_name, header in STANDARD_HEADERS.items() if type_name in text}
    return sorted(pxr), sorted(standard)


def _check_member_names(type_name: str, fields: list[InputField] | list[OutputField]) -> None:
    names = [field.member_name for field in fields]
    if len(set(names)) != len(names):
        raise SystemExit(f"{type_name}: two attributes of one struct share a member name: {names}")


@dataclass(frozen=True)
class GeneratedPaths:
    """Where the generator writes."""

    headers: Path  # each node type's header, and the node list
    cook_codes: Path  # the cook's own codes, as C++
    python_codes: Path  # every code, as Python


SHIPPED = GeneratedPaths(HEADERS, COOK_CODES, PYTHON_CODES)


def render_header(prim: Sdf.PrimSpec, definitions_name: str) -> str:
    """A node type's header, before the comment wrapper and clang-format."""
    type_name = prim.name
    inputs = [
        field
        for attribute in prim.attributes
        if attribute.name.startswith(INPUT_NAMESPACES) and (field := input_field(attribute)) is not None
    ]
    outputs = [
        field
        for attribute in prim.attributes
        if attribute.name.startswith(OUTPUT_NAMESPACE) and (field := output_field(attribute)) is not None
    ]
    _check_member_names(type_name, inputs)
    _check_member_names(type_name, outputs)
    functions = node_functions(prim)
    pxr_includes, standard_includes = _includes(
        [field.cpp_type for field in [*inputs, *outputs]] + [function.declaration for function in functions]
    )
    return render_template(
        "node_attributes.h.j2",
        type_name=type_name,
        definitions_name=definitions_name,
        node_list=NODE_LIST,
        pxr_includes=pxr_includes,
        standard_includes=standard_includes,
        inputs=inputs,
        outputs=outputs,
        functions=functions,
        codes=code_fields(diagnostic_codes(dict(prim.customData))),
    )


def _every_row(text: str) -> set[int]:
    return set(range(1, len(text.splitlines()) + 1))


# The limits are the shipped files', wherever a file is written, as a test's under tmp_path is.
@functools.cache
def _column_limit() -> int:
    return cpp_comments.column_limit(COOK_CODES)


@functools.cache
def _line_length() -> int:
    return python_comments.line_length(PYTHON_CODES)


def _clang_format(text: str, assume_path: Path) -> str:
    """The file as the comment wrapper fills it and the cook's clang-format style lays it out, as the hooks would."""
    text = cpp_comments.rewrapped_source(text, _every_row(text), _column_limit())
    command = [
        native_build.tool("clang-format"),
        f"--style=file:{CLANG_FORMAT_STYLE}",
        f"--assume-filename={assume_path}",
    ]
    return subprocess.run(command, input=text, capture_output=True, text=True, check=True).stdout


def _ruff_format(text: str, assume_path: Path) -> str:
    """The module as the comment wrapper fills it and ruff formats it, as the hooks would."""
    text = python_comments.rewrapped_source(text, _every_row(text), set(), _line_length())
    # The settings are the repository's wherever the module is written, as a test's under tmp_path is.
    config = ROOT / "pyproject.toml"
    command = [
        sys.executable,
        "-m",
        "ruff",
        "format",
        "--config",
        str(config),
        "--stdin-filename",
        str(assume_path),
        "-",
    ]
    return subprocess.run(command, input=text, capture_output=True, text=True, check=True, cwd=ROOT).stdout


def _open(definitions: Path) -> Sdf.Layer:
    layer = Sdf.Layer.OpenAsAnonymous(str(definitions))
    if layer is None:
        raise SystemExit(f"Can't read the node definitions file {definitions}")
    return layer


def render(definitions: Path, headers: Path) -> dict[Path, str]:
    """Each node type's header, formatted, by its path in headers."""
    rendered: dict[Path, str] = {}
    layer = _open(definitions)  # held while its prims are read
    check_node_codes(layer)
    for prim in layer.rootPrims:
        path = headers / header_name(prim.name)
        rendered[path] = _clang_format(render_header(prim, definitions.name), path)
    return rendered


def render_all(definitions: Path, paths: GeneratedPaths) -> dict[Path, str]:
    """Every generated file, formatted, by its path."""
    layer = _open(definitions)
    rendered = render(definitions, paths.headers)
    node_list = paths.headers / NODE_LIST
    rendered[node_list] = _clang_format(render_node_list(list(layer.rootPrims), definitions.name), node_list)
    rendered[paths.cook_codes] = _clang_format(render_cook_codes(layer, definitions.name), paths.cook_codes)
    rendered[paths.python_codes] = _ruff_format(render_python_codes(layer, definitions.name), paths.python_codes)
    return rendered


def _generated_headers(paths: GeneratedPaths) -> set[Path]:
    return set(paths.headers.glob(f"*{HEADER_SUFFIX}"))


def stale_files(definitions: Path, paths: GeneratedPaths) -> list[str]:
    """What differs between the generated files and those the definitions give: one line each."""
    rendered = render_all(definitions, paths)
    problems = [f"{p.name} is missing" for p in rendered if not p.is_file()]
    problems += [f"{p.name} is out of date" for p, text in rendered.items() if p.is_file() and p.read_text() != text]
    problems += [f"{p.name} has no definition" for p in sorted(_generated_headers(paths) - set(rendered))]
    return problems


def write_files(definitions: Path, paths: GeneratedPaths) -> None:
    """Rewrite the generated files from the definitions, removing any header whose definition is gone."""
    rendered = render_all(definitions, paths)
    for stale in _generated_headers(paths) - set(rendered):
        stale.unlink()
    for path, text in rendered.items():
        if not path.is_file() or path.read_text() != text:
            path.write_text(text)
            print(f"wrote {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")


def main() -> int:
    """Run render or check; exit 1 when check finds a stale file."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["check", "render"])
    args = parser.parse_args()
    if args.command == "render":
        write_files(DEFINITIONS, SHIPPED)
        return 0
    problems = stale_files(DEFINITIONS, SHIPPED)
    if problems:
        print("\n".join([*problems, "run `uv run python tools/node_attributes.py render`"]))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
