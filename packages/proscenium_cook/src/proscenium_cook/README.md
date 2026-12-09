# `proscenium_cook`

The cook: it reads one node tree from a USD stage and evaluates it, node by node, into a stage for each Stage Output node and one for the active Viewer, with diagnostics for its nodes ([plan](../../../../docs/plans/cook-module.md)). All of it is C++, in `tree_cook/`, and bpy-free: it reads and writes USD only.

| Path | Holds |
|---|---|
| `__init__.py` | The package's public API: `TreeCook`, `CookResult`, `NodeReport`, `NodeDiagnostic`, `Severity`, `DiagnosticCode`; `NODE_DEFINITIONS_PATH`, the node definitions file, which a front end builds its node types from; `prim_name_from_node_id`, the tree prim name a node ID maps to; `link_problem`, why the cook rejects a link between two node types' sockets; `socket_value_types`, the types a value socket carries; `tree_value_type`, the type a tree authors a value of a USD value type as; and `usd_version`, the OpenUSD release the compiled module was built against. |
| `cook_api.py` | `link_problem`, `socket_value_types`, `tree_value_type`, `set_attribute_type`, the type a front end fills in Set Attribute's Type with from its report, and `TreeCook`, which holds the tree's stage and cooks it through the compiled module, turning each result into `cook_results`' types. It loads the node definitions once a process, and importing it fails when the compiled module reports other diagnostic codes than `DiagnosticCode`. |
| `cook_results.py` | What a cook returns: `CookResult`, `NodeReport`, `NodeDiagnostic`, and `Severity`. |
| `diagnostic_codes.py` | `DiagnosticCode`, the cook's fixed vocabulary of codes, the cook's own and every node type's, generated from the node definitions by `tools/node_attributes.py`. |
| `node_definitions.usda` | The node definitions: one `class` prim per node type, with its version and its inputs, outputs, and properties, their types, defaults, menus, and in `customData` their socket kinds; each type's role, hooks, and diagnostic codes; and the cook's own codes. The cook loads it through Sdf, and `tools/node_attributes.py` writes the node types' C++ interface and `diagnostic_codes.py` from it. |
| `tree_cook/` | The cook's C++ source and its built module, `_cook`. |

## Import rules

The workspace's [import rules](../../../README.md#import-rules) hold here, as [this package's `pyproject.toml`](../../pyproject.toml)'s contracts state them. Other packages reach it only through its public API, the names its `__init__.py` exports, and import none of its units.
