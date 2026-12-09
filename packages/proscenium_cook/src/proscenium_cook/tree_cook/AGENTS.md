# Cook: agent instructions

These rules cover the cook's C++. [README.md](README.md) lists what each file holds, and [the plan](../../../../../docs/plans/cook-module.md) how it's built, a node or two at a time.

## Source and build

- This directory holds only the cook: its C++, its type stubs, and the `__init__.py` that loads what it links. The package's wheel leaves out C++ sources and CMake files. Only the built module ships, in this package.
- The cook builds as the planner does: through `tools/build/native_build.py` (`COOK`), from this directory only, against the dependency headers of the Blender release `uv.lock` pins, linking only to Blender's bundled `usd_ms`. `proscenium_cook`'s build hook builds the module (`proscenium_cook.tree_cook._cook`, ignored by `.gitignore`) into this directory whenever `uv sync` sees a change to its sources, and the dev environment's editable install imports it from here; so does `tools/build/build_extension.py`, which ships it in a wheel tagged for the platform.
- Its `CMakeLists.txt` sets the planner's flags. A change to one's flags changes the other's.

## Node types

A node type is a registered function in its role's signature (`node_roles.h`), never a class with state ([the plan](../../../../../docs/plans/cook-module.md#node-types-in-c)). Adding one takes, in the same change:
- its definition, a `class` prim in `../node_definitions.usda`, whose `customData` names its `role`, any `hooks` its role takes, and its own `diagnostics` codes, as the file's documentation says;
- one `.cpp` file in `nodes/` defining the functions its role and hooks name, such as `AuthorCreatePrim`, with its helpers in an anonymous namespace. A zone's begin and end share one file, since each is half of one zone;
- its entry in `nodes/README.md`;
- the generated files, from `uv run python tools/node_attributes.py render`, never edited by hand: its header beside its `.cpp`, which declares those functions and its codes, the registry's list (`nodes/node_list.cpp`), and Python's `DiagnosticCode`. CMake builds every `.cpp` in `nodes/`.

A code the cook reports for no node type in particular, such as a shared check's or a zone's, is the cook's own: it's in the definitions file's `customLayerData`, and generated as `DiagnosticCode::k<Code>`.

Behavior stays in C++, never in the definitions file. A node reads its inputs and properties, commits its outputs, and names any of them only through its generated structs, so renaming or retyping one breaks the compile of the node that uses it.

## Values the module shares with USD

The module is built with hidden visibility, so a USD type defined only in headers, such as `SdfValueBlock` or an enum like `SdfSpecifier` or `SdfVariability`, gets the module's own `type_info`, and Sdf doesn't recognize a `VtValue` of it that the module made. **Checked** on macOS, twice: Sdf refused a value block the module made, and a spec's variability set with `SetField` read back as varying.
- Never build a `VtValue` of such a type in the module. Use the typed API, such as `SdfPrimSpec::SetSpecifier`, which makes the value inside `usd_ms`. Where there's none, take the value from `usd_ms`, as `ValueBlock()` (`value_types.h`) takes a block from Sdf's text parser, and change it in place with `VtValue::UncheckedMutate`, as the authoring context edits a prim's `apiSchemas` (`authoring_context.cpp`). **Checked** on macOS: Sdf refused an `SdfTokenListOp` the module made, and took one `usd_ms` made that the module mutated.
- A value of a type `usd_ms` exports, such as `TfToken`, `std::string`, `SdfAssetPath`, or a Gf type, is safe to build here. A class template Sdf instantiates may not be: Sdf refused an `SdfListOp<TfToken>`, as above (one case).
- Reading a value USD made has the same limit: `IsHolding<VtDictionary>` is false for a dictionary in Sdf's `customData`. Compare its `TfType`, which `usd_ms` registers by name, with `TfType::Find<T>()`, as the loader reads `usedWhen` (`node_definitions.cpp`). **Checked** on macOS: the TfTypes matched where `IsHolding` failed, and `IsHolding<VtTokenArray>` held.

## The planner's rules

[The planner's rules](../../../../proscenium_sync/src/proscenium_sync/planner/AGENTS.md) for its boundary, its style, and its tests apply here too, with the cook's names:

- Every entry point turns Tf errors and C++ exceptions into Python exceptions. The cook's error translation starts as a copy of the planner's, not a shared library.
- C++17, Google style with a 120-column limit (`.clang-format`), and the root `.clang-tidy`'s checks, which pre-commit runs here too. No warnings in any platform's build.
- The cook is tested through its Python module, in the test layers of [tests/README.md](../../../../../tests/README.md). Expected values come from the spec, the node tree's design, or USD's own APIs.
