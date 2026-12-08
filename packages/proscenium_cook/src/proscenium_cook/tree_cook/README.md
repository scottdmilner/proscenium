# `proscenium_cook.tree_cook`

The cook's C++ source and its compiled module, `_cook`. [AGENTS.md](AGENTS.md) has its build, boundary, style, and test rules. It imports without `bpy`; `tests/bpy_free` imports it with Blender's modules blocked.

## Python

Its only Python module is its `__init__.py`, so no import-linter contract protects modules of its own: the compiled module is invisible to import-linter.

| File | Holds |
|---|---|
| `__init__.py` | The unit's exports: every public name of the compiled module. It imports `pxr.Usd` first, which loads Blender's `usd_ms` and the converters the compiled module's arguments need. |
| `_cook.pyi` | The compiled module's types, so ty checks its callers without a build. |
| `AGENTS.md` | Rules for agents working here. |
| `.clang-format` | The C++ style, the planner's. |
| `.gitignore` | Ignores the built module. |

## C++

| File | Holds |
|---|---|
| `CMakeLists.txt` | The CMake project that builds `_cook`, with the planner's settings, which `tools/build/native_build.py` configures. |
| `python_bindings.cpp` | Registration of `proscenium_cook.tree_cook._cook`: `usd_version`, `diagnostic_codes`, `prim_name_from_node_id`, `tree_value_type`, `NodeDefinitions` with its `link_problem`, which takes a dynamically typed value's socket type, and `TreeCook`, whose `cook` returns its result as plain Python data, with each stage owned by Python. |
| `tree_cook.h`, `tree_cook.cpp` | `TreeCook`, which holds the tree's stage and the nodes' caches between cooks, and `CookResult` and `NodeReport`. Its cook reads and checks the tree, finds its zones, computes its value nodes, makes each zone's layer and checks that no zone saves to a file another zone saves to or a task reads, however it's spelled, then runs its tasks serially, upstream first, each node through its role's context: the scheduler. It computes the value nodes, with the value outputs of the chain nodes on a chain, before any task. A zone's task cooks its chain into a scratch layer, which starts as a copy of its Template, each node reading the zone's stage and authoring through its context, copies the layer for a Viewer linked partway down the chain, has its end finish it, moves it into the zone's layer, and keeps its write table, edit table, and recorded reads beside it, which its begin reports; it stops at a chain node with an error or a link that brings nothing, which then reports only its link's warning. A link that brings nothing warns on the node it enters, naming the node it comes from. |
| `edit_table.h` | `EditTable`, a zone layer's record of the node that last wrote each item, so far each prim spec, attribute's default opinion, and layer metadata field, and how: authored, the begin's copy of the Template, or an `over` for a missing ancestor. |
| `zone_stage.h`, `zone_stage.cpp` | `ZoneStage`, a zone's stage, the scratch layer as the chain has left it, and the recording reader its chain's nodes read it through, keeping each read in its `ReadTable`; and the zone's `SdfChangeBlock`, which each read closes and each write opens again. |
| `zone_tables.h`, `zone_tables.cpp` | The Template's content in the edit table, and a zone's tables as its begin reports them. |
| `value_types.h`, `value_types.cpp` | The value sockets' types, one per stored type with any role dropped, so far the scalar, text, and vector families; the type a tree authors each as, an asset as a string; a socket's value converted to an attribute's type; and a value block as USD's code makes it. |
| `layer_copies.h`, `layer_copies.cpp` | `CopyLayer`, a copy of a layer the tree reads, such as a zone's Template: its content through `TransferContent`, with each relative asset path anchored to the source's file in one `UsdUtilsModifyAssetPaths` pass, and the `WriteTable` of the paths anchored. |
| `zone_chains.h`, `zone_chains.cpp` | The tree's zones: each begin paired with the end its `zone:end` names, and its chain, followed forward along Editable Layer links. Reports the chain's errors: an unpaired begin or end, a branch, a broken chain and the nodes on it, a mismatched pair, an authoring node in no chain. |
| `task_graph.h`, `task_graph.cpp` | The task graph: one task per zone and per task node, ordered upstream first by the Layer and File links between tasks (`TopologicalOrder`), ties broken by node ID. A task on a cycle of tasks is left out, with an error on each of its nodes. |
| `tree_reading.h`, `tree_reading.cpp` | Reading the tree from its stage's root layer through Sdf: the tree's own checks (its `/Tree` prim, `tree:format`, no sublayers or arcs), each node's ID, type, definition, and mute flag, and the socket type it gives each value, a dynamic type's from its Type; the shared checks of a node against its definition, and its links, with their checks: a connection to no output, an incompatible link, too many links. |
| `node_ids.h`, `node_ids.cpp` | Node IDs from prim names and back: `_` doubles, and a character USD's identifiers reject becomes `_<hex codepoint>_`. Only a name's canonical spelling decodes. |
| `node_graph.h`, `node_graph.cpp` | `TopologicalOrder`, the Kahn's algorithm both graphs order by, and the node graph: each node on a cycle gets an error, the rest are in topological order with ties broken by node ID, and each link's sources are traced back through muted nodes by their definitions' pass-throughs. |
| `node_contexts.h`, `node_contexts.cpp` | The contexts a node's function gets: its inputs (`TreeInputReader`: a link's value, the authored value, or the definition's default, or, for a dynamic value, the default value of the type its Type names), its diagnostics, its `NodeCache`, and the expansion of a `//` path from the base directory; a chain node's zone's stage, which it reads only through the recording reader, and its scratch layer, which it authors into only through methods that record each write in the edit table, prim specs, attributes' default opinions, and layer fields, anchoring a typed asset path to the zone's file; and a task's committed outputs and a Stage Output's stage. |
| `cook_diagnostics.h`, `cook_diagnostics.cpp` | The cook's severities, and a cook's diagnostics, the tree's and each node's. |
| `cook_diagnostic_codes.h` | `DiagnosticCode`, a code by its stable name, with the cook's own codes, those of no node type in particular, generated from the definitions file's `customLayerData`. A node type's own are in its generated header. |
| `python_error_translation.h`, `python_error_translation.cpp` | Error translation for every entry point, a copy of the planner's: Tf errors and C++ exceptions become Python exceptions. |
| `node_definitions.h`, `node_definitions.cpp` | The node definitions, loaded through Sdf: each type's version and attributes (its inputs, outputs, and properties), with their socket kinds, types, defaults, menus, pass-throughs, and a dynamic type's type property, and a zone node's end and partner; and `LinkProblem`, which links between two attributes the cook takes, by the socket types their nodes give them. Loading refuses a malformed definition, such as a dynamic type whose property isn't a closed menu of socket types, definitions and a registry that don't name the same node types, a zone node without a zone's implementation and an authoring node without an authoring one, or the reverse, and an authoring node whose implementation computes value outputs its definition lacks, or the reverse. |
| `node_roles.h` | The four roles' function signatures, Value, Authoring (with its value outputs, computed with no stage), Zone (a begin's file and the layer it starts from, an end's finish and outputs), and Task (with the file a task reads), and `NodeBehavior`, the variant of them a registration holds. |
| `node_input_reader.h`, `node_input_reader.cpp` | What the generated readers read a node's inputs and properties through: a value, an optional field (`AuthoredField`), a dynamically typed value, a Prim, Prims, Layer, or File input. |
| `nodes/` | The node types' implementations, each with its generated header (`tools/node_attributes.py`), and the registry, their one list. |

## Change blocks

Each zone's task cooks inside an `SdfChangeBlock` (`tree_cook.cpp`'s `CookZone`, the block held by its `ZoneStage`), so Sdf processes each run of the zone's changes once, when it closes, and each stage composing the zone's layer, or a Viewer's copy, recomposes once. [SdfChangeBlock](https://openusd.org/release/api/class_sdf_change_block.html) warns: **it is not safe to use Usd or other API downstream of Sdf while a change block is open**, since those representations haven't updated and may hold expired handles to Sdf objects. So everything a zone's task reaches calls only Sdf, Tf, Vt, Ar, and `UsdUtilsModifyAssetPaths`, which works on an Sdf layer: the begin's Template hook, each chain node's author function, the end's finish, the `AuthoringContext`'s methods, and `CopyLayer`.
- A node's value outputs, such as Create Prim's Prim and its check of the schema registry, are computed before any task runs, outside every block.
- A Stage Output or Viewer composes its stage in its own task, ordered after the zones it reads, so after their blocks have closed.
- A chain node reads the zone's stage through its context, whose reads (`ZoneStage`'s `MatchPrims` and `ReadProperty`) each close the block first, so the stage composes what the chain has authored, and each write through the context opens it again. A zone's block covers each run of authoring between reads, and the move into the zone's layer is in the last.
- `tests/bpy_free/test_cook_change_blocks.py` follows every call from those entry points through these sources, but not into a read that starts by closing the block, and fails on any Usd, Pcp, or Hd identifier.
