"""tools/node_attributes.py, the cook's generated node-type interface (docs/plans/cook-module.md "Node types in C++").

Each socket kind and value-type family becomes its C++ field, in the input struct or the output struct; each role and
hook its function; each diagnostic code its constant, in C++ and Python; the registry lists every type; the headers
compile with the cook's flags, and check catches a stale file. The format hooks, Claude Code's and pre-commit's, leave
each generated file as written, tracked or not.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from pxr import Sdf

import native_build
import node_attributes
from blender_deps import current_platform
from fixtures.scenes import Scene, copy_scene
from wrap_comments.cli import main as wrap_comments

# Each input's field, from the plan's rules: a socket kind's own type, a value's C++ type (USD's, as Sdf names it,
# with a role sharing its stored type), AuthoredField for an optional field, and VtValue for a dynamic type.
EXPECTED_INPUTS = {
    "test_sockets_attributes.h": {
        "layer": "LayerInput",
        "sourceLayers": "std::vector<LayerInput>",
        "template_": "LayerInput",  # a C++ keyword takes a trailing underscore
        "file": "FileInput",
        "prim": "PXR_NS::SdfPath",
        "prims": "PXR_NS::SdfPathExpression",
        "itemFile": "FileInput",  # inputs:item:file: later namespaces join in camel case
    },
    "test_values_attributes.h": {
        "boolValue": "bool",
        "ucharValue": "unsigned char",
        "intValue": "int",
        "uintValue": "unsigned int",
        "int64Value": "std::int64_t",
        "uint64Value": "std::uint64_t",
        "halfValue": "PXR_NS::GfHalf",
        "floatValue": "float",
        "doubleValue": "double",
        "timeCodeValue": "PXR_NS::SdfTimeCode",
        "stringValue": "std::string",
        "mode": "PXR_NS::TfToken",
        "valueType": "PXR_NS::TfToken",
        "assetValue": "PXR_NS::SdfAssetPath",
        "half2Value": "PXR_NS::GfVec2h",
        "float3Value": "PXR_NS::GfVec3f",
        "double4Value": "PXR_NS::GfVec4d",
        "int2Value": "PXR_NS::GfVec2i",
        "point3fValue": "PXR_NS::GfVec3f",
        "quathValue": "PXR_NS::GfQuath",
        "quatfValue": "PXR_NS::GfQuatf",
        "quatdValue": "PXR_NS::GfQuatd",
        "matrix2dValue": "PXR_NS::GfMatrix2d",
        "matrix3dValue": "PXR_NS::GfMatrix3d",
        "matrix4dValue": "PXR_NS::GfMatrix4d",
        "float3Array": "PXR_NS::VtArray<PXR_NS::GfVec3f>",
        "active": "AuthoredField<bool>",
        "kind": "AuthoredField<PXR_NS::TfToken>",
        "value": "PXR_NS::VtValue",
    },
    "test_no_inputs_attributes.h": {},
}

# Each output's field: a kind's own type, with a Layer's handle and a File's identifier held bare, and a value's or a
# dynamic type's as for an input.
EXPECTED_OUTPUTS = {
    "test_sockets_attributes.h": {
        "layer": "PXR_NS::SdfLayerHandle",
        "file": "std::string",
        "prim": "PXR_NS::SdfPath",
        "prims": "PXR_NS::SdfPathExpression",
    },
    "test_values_attributes.h": {"float3Value": "PXR_NS::GfVec3f", "value": "PXR_NS::VtValue"},
    "test_no_inputs_attributes.h": {"layer": "PXR_NS::SdfLayerHandle"},
}


@pytest.fixture
def definitions(tmp_path: Path) -> Path:
    return copy_scene(Scene.COOK_DEFINITIONS, tmp_path / "definitions") / "test_node_definitions.usda"


def _fields(header: str, struct: str) -> dict[str, str]:
    """The members of the struct ending in struct (Inputs or Outputs), by name: their declared types.

    An empty struct is on one line, and any other closes on a line of its own.
    """
    (body,) = re.findall(rf"^struct \w+{struct} \{{(?:\}};|(.*?)^\}};)$", header, flags=re.DOTALL | re.MULTILINE)
    return {name: cpp.strip() for cpp, name in re.findall(r"^\s*(.+?)\s+(\w+)\{\};", body, flags=re.MULTILINE)}


def test_each_kind_and_family_becomes_its_field(definitions: Path, tmp_path: Path) -> None:
    rendered = node_attributes.render(definitions, tmp_path)
    assert {path.name: _fields(text, "Inputs") for path, text in rendered.items()} == EXPECTED_INPUTS
    assert {path.name: _fields(text, "Outputs") for path, text in rendered.items()} == EXPECTED_OUTPUTS
    # The Editable Layer input and output are the context's.
    assert "editableLayer" not in rendered[tmp_path / "test_sockets_attributes.h"]


def test_structs_name_each_attribute(definitions: Path, tmp_path: Path) -> None:
    header = node_attributes.render(definitions, tmp_path)[tmp_path / "test_sockets_attributes.h"]
    assert 'static constexpr const char* kItemFile = "inputs:item:file";' in header
    assert 'static constexpr const char* kPrims = "outputs:prims";' in header
    assert 'static constexpr const char* kTemplate = "inputs:template";' in header


def test_writer_commits_each_output_as_a_linked_input_reads_it(definitions: Path, tmp_path: Path) -> None:
    # node_input_reader.h: a Layer input reads an SdfLayerHandle, and a File, Prim, or Prims input a string. An output
    # that holds nothing commits nothing; a value always commits.
    header = node_attributes.render(definitions, tmp_path)[tmp_path / "test_sockets_attributes.h"]
    assert "if (outputs.layer) {" in header
    assert 'values[PXR_NS::TfToken("outputs:layer")] = PXR_NS::VtValue(outputs.layer);' in header
    assert "if (!outputs.file.empty()) {" in header
    assert 'values[PXR_NS::TfToken("outputs:prim")] = PXR_NS::VtValue(outputs.prim.GetAsString());' in header
    assert 'values[PXR_NS::TfToken("outputs:prims")] = PXR_NS::VtValue(outputs.prims.GetText());' in header
    header = node_attributes.render(definitions, tmp_path)[tmp_path / "test_values_attributes.h"]
    assert "if (!outputs.value.IsEmpty()) {" in header
    line = 'values[PXR_NS::TfToken("outputs:float3Value")] = PXR_NS::VtValue(outputs.float3Value);'
    assert f"  NodeOutputs values;\n  {line}" in header


def test_reader_fills_each_field(definitions: Path, tmp_path: Path) -> None:
    header = node_attributes.render(definitions, tmp_path)[tmp_path / "test_sockets_attributes.h"]
    assert 'inputs.sourceLayers = reader.Layers("inputs:sourceLayers");' in header
    header = node_attributes.render(definitions, tmp_path)[tmp_path / "test_values_attributes.h"]
    assert 'inputs.active = reader.Optional<bool>("props:active");' in header
    assert 'inputs.value = reader.Dynamic("inputs:value");' in header
    assert 'inputs.float3Value = reader.Value<PXR_NS::GfVec3f>("props:float3Value");' in header


def _paths(tmp_path: Path) -> node_attributes.GeneratedPaths:
    headers = tmp_path / "nodes"
    headers.mkdir(exist_ok=True)
    return node_attributes.GeneratedPaths(
        headers, tmp_path / "cook_diagnostic_codes.h", tmp_path / "diagnostic_codes.py"
    )


def test_each_role_and_hook_becomes_its_function(definitions: Path, tmp_path: Path) -> None:
    rendered = node_attributes.render(definitions, tmp_path)
    sockets = rendered[tmp_path / "test_sockets_attributes.h"]  # an authoring node, with value outputs and a check hook
    assert "void AuthorTestSockets(AuthoringContext& context);" in sockets
    assert "NodeOutputs ComputeTestSocketsOutputs(const ValueContext& context);" in sockets
    assert "void CheckTestSockets(const ValueContext& context);" in sockets
    values = rendered[tmp_path / "test_values_attributes.h"]  # a value node
    assert "NodeOutputs ComputeTestValuesOutputs(const ValueContext& context);" in values
    no_inputs = rendered[tmp_path / "test_no_inputs_attributes.h"]  # a task with a file hook
    assert "void RunTestNoInputs(TaskContext& context);" in no_inputs
    assert "NodeFile TestNoInputsFile(const NodeContext& context);" in no_inputs


def test_registry_lists_each_type_by_its_functions(definitions: Path, tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    node_list = node_attributes.render_all(definitions, paths)[paths.headers / node_attributes.NODE_LIST]
    assert '{"TestNoInputs", TaskRole{RunTestNoInputs, TestNoInputsFile}},' in node_list
    assert (
        '{"TestSockets", AuthoringRole{AuthorTestSockets, ComputeTestSocketsOutputs, CheckTestSockets}},' in node_list
    )
    assert '{"TestValues", ValueRole{ComputeTestValuesOutputs}},' in node_list
    assert "TestSocketsDiagnostics::kTestSocketProblem," in node_list


def test_each_code_becomes_its_constant(definitions: Path, tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    rendered = node_attributes.render_all(definitions, paths)
    # A node type's own code is its Diagnostics', and the cook's own DiagnosticCode's.
    sockets = rendered[paths.headers / "test_sockets_attributes.h"]
    assert 'static constexpr DiagnosticCode kTestSocketProblem = Define("test-socket-problem");' in sockets
    assert (
        'inline constexpr DiagnosticCode DiagnosticCode::kTestTreeProblem{"test-tree-problem"};'
        in rendered[paths.cook_codes]
    )
    # Python's enum holds both, each with what it means, and a node type's names the type.
    python = rendered[paths.python_codes]
    assert 'TEST_TREE_PROBLEM = "test-tree-problem"  # a problem with the test tree' in python
    assert 'TEST_SOCKET_PROBLEM = "test-socket-problem"  # TestSockets: a problem with a test socket' in python


def _set_codes(definitions: Path, codes_by_type: dict[str, dict[str, str]]) -> None:
    """Replace the named types' diagnostics in the copied definitions file."""
    layer = Sdf.Layer.FindOrOpen(str(definitions))
    for type_name, codes in codes_by_type.items():
        layer.GetPrimAtPath(f"/{type_name}").customData["diagnostics"] = codes
    layer.Save()


def test_code_starting_with_a_digit_is_refused(definitions: Path, tmp_path: Path) -> None:
    # 2d-only's Python member would be 2D_ONLY, which isn't a name.
    _set_codes(definitions, {"TestValues": {"2d-only": "a problem only in two dimensions"}})
    with pytest.raises(SystemExit, match="starting with a letter"):
        node_attributes.render(definitions, tmp_path)


def test_node_code_repeating_a_cook_code_is_refused_by_any_render(definitions: Path, tmp_path: Path) -> None:
    _set_codes(definitions, {"TestValues": {"test-tree-problem": "a problem with a test value"}})
    with pytest.raises(SystemExit, match="TestValues: test-tree-problem are the cook's own codes"):
        node_attributes.render(definitions, tmp_path)


def test_long_code_comment_wraps_to_the_line_length(definitions: Path, tmp_path: Path) -> None:
    # One code two types give long, different meanings: its comment joins both, which no one line holds.
    meaning = "a problem with a test value, described at enough length to fill most of a line by itself"
    _set_codes(
        definitions, {"TestValues": {"shared-problem": meaning}, "TestNoInputs": {"shared-problem": meaning[::-1]}}
    )
    paths = _paths(tmp_path)
    python = node_attributes.render_all(definitions, paths)[paths.python_codes]
    assert max(len(line) for line in python.splitlines()) <= 120
    assert 'SHARED_PROBLEM = "shared-problem"' in python


def test_definition_without_a_role_is_refused(tmp_path: Path) -> None:
    malformed = copy_scene(Scene.COOK_DEFINITIONS, tmp_path / "definitions") / "malformed_node_definitions.usda"
    with pytest.raises(SystemExit, match="customData role must be one of"):
        node_attributes.render(malformed, tmp_path)


def test_check_finds_missing_stale_and_orphaned_files(definitions: Path, tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    headers = paths.headers
    assert sorted(node_attributes.stale_files(definitions, paths)) == [
        "cook_diagnostic_codes.h is missing",
        "diagnostic_codes.py is missing",
        "node_list.cpp is missing",
        "test_no_inputs_attributes.h is missing",
        "test_sockets_attributes.h is missing",
        "test_values_attributes.h is missing",
    ]
    node_attributes.write_files(definitions, paths)
    assert node_attributes.stale_files(definitions, paths) == []
    (headers / "test_sockets_attributes.h").write_text("// edited by hand\n")
    paths.python_codes.write_text("# edited by hand\n")
    (headers / "removed_type_attributes.h").write_text("// its definition is gone\n")
    (headers / "test_sockets.cpp").write_text("// a node's own source, which check and render leave alone\n")
    assert sorted(node_attributes.stale_files(definitions, paths)) == [
        "diagnostic_codes.py is out of date",
        "removed_type_attributes.h has no definition",
        "test_sockets_attributes.h is out of date",
    ]
    node_attributes.write_files(definitions, paths)
    expected = [*EXPECTED_INPUTS, node_attributes.NODE_LIST, "test_sockets.cpp"]
    assert sorted(p.name for p in headers.iterdir()) == sorted(expected)


def _run_git(directory: Path, *arguments: str) -> None:
    """Run a Git command in directory, as a committer with no global config."""
    subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *arguments],
        cwd=directory,
        check=True,
        capture_output=True,
    )


def _hooked_paths(tmp_path: Path) -> node_attributes.GeneratedPaths:
    """Generated paths in a Git repository of their own, which the format hooks treat as they do the shipped files.

    It holds copies of the cook's .clang-format and the repository's pyproject.toml, which hold their settings.
    """
    shutil.copyfile(node_attributes.CLANG_FORMAT_STYLE, tmp_path / ".clang-format")
    shutil.copyfile(node_attributes.ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    _run_git(tmp_path, "init", "--quiet")
    return _paths(tmp_path)


def _generated(paths: node_attributes.GeneratedPaths) -> dict[Path, bytes]:
    files = [*paths.headers.iterdir(), paths.cook_codes, paths.python_codes]
    return {path: path.read_bytes() for path in sorted(files)}


def _run_format_hooks(paths: node_attributes.GeneratedPaths) -> None:
    """The commands .claude/hooks/format_edited_file.sh runs on each generated file, then pre-commit's."""
    files = [str(path) for path in _generated(paths)]
    cpp = [file for file in files if not file.endswith(".py")]
    for flags in (["--changed"], []):  # the hook's wrapper, then pre-commit's
        wrap_comments([*flags, *files])
        subprocess.run([native_build.tool("clang-format"), "-i", *cpp], check=True)
        subprocess.run([sys.executable, "-m", "ruff", "format", "--quiet", str(paths.python_codes)], check=True)


def test_untracked_files_survive_the_format_hooks(definitions: Path, tmp_path: Path) -> None:
    # Untracked, a file has no HEAD, so the hook's --changed refills its every comment paragraph.
    paths = _hooked_paths(tmp_path)
    node_attributes.write_files(definitions, paths)
    written = _generated(paths)
    _run_format_hooks(paths)
    assert _generated(paths) == written
    assert node_attributes.stale_files(definitions, paths) == []


def test_tracked_files_survive_the_format_hooks_after_a_change(definitions: Path, tmp_path: Path) -> None:
    # Tracked, the hook refills only the paragraphs a render changed: here each file's opening comment, which names the
    # definitions file, and a code's meaning, long enough to wrap.
    paths = _hooked_paths(tmp_path)
    node_attributes.write_files(definitions, paths)
    _run_git(tmp_path, "add", "--all")
    _run_git(tmp_path, "commit", "--quiet", "-m", "generated")
    renamed = definitions.rename(definitions.with_name("renamed_node_definitions.usda"))
    meaning = " ".join(["a problem with a test socket, described at length enough to wrap onto a second line"] * 2)
    _set_codes(renamed, {"TestSockets": {"test-socket-problem": meaning}})
    node_attributes.write_files(renamed, paths)
    written = _generated(paths)
    header = written[paths.headers / "test_sockets_attributes.h"].decode()
    assert "renamed_node_definitions.usda" in header
    assert "described at length" in header
    _run_format_hooks(paths)
    assert _generated(paths) == written
    assert node_attributes.stale_files(renamed, paths) == []


def test_shipped_files_are_current() -> None:
    assert node_attributes.stale_files(node_attributes.DEFINITIONS, node_attributes.SHIPPED) == []


def _cook_compile_command() -> tuple[list[str], Path]:
    """The cook's build's command for python_bindings.cpp, as arguments, and the directory it runs in."""
    commands_path = native_build.COOK.cmake_dir / "compile_commands.json"
    if not commands_path.is_file():
        pytest.skip("the cook's build isn't configured here (uv sync or tools/build/build_extension.py configures it)")
    for command in json.loads(commands_path.read_text(encoding="utf-8")):
        if Path(command["file"]).name == "python_bindings.cpp":
            arguments = command.get("arguments") or shlex.split(command["command"], posix=os.name != "nt")
            return arguments, Path(command["directory"])
    raise AssertionError(f"{commands_path} has no command for python_bindings.cpp")


def test_headers_compile_with_the_cooks_flags(definitions: Path, tmp_path: Path) -> None:
    arguments, directory = _cook_compile_command()
    if shutil.which(arguments[0]) is None:
        pytest.skip(f"{arguments[0]}, the cook's build's compiler, isn't on this machine (CI builds Linux's apart)")
    headers = tmp_path / "nodes"
    headers.mkdir()
    for path, text in node_attributes.render(definitions, headers).items():
        path.write_text(text)
    source = tmp_path / "includes_every_header.cpp"
    source.write_text("".join(f'#include "{p.as_posix()}"\n' for p in sorted(headers.iterdir())))
    msvc = Path(arguments[0]).stem.lower() == "cl"
    kept: list[str] = []
    skip_next = False
    for argument in arguments[1:]:
        if skip_next:
            skip_next = False
        elif argument == "-o":
            skip_next = True
        elif (
            argument in {"-c", "/c"} or argument.startswith(("/Fo", "-Fo")) or argument.endswith("python_bindings.cpp")
        ):
            continue
        else:
            kept.append(argument)
    command = [arguments[0], *kept, "/Zs" if msvc else "-fsyntax-only", str(source)]
    result = subprocess.run(
        command, cwd=directory, env=native_build.build_env(current_platform()), capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr
