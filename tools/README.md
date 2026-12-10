# `tools`

The repository's scripts: the build, the checks that pre-commit runs, and helpers for fixtures and for trying the widgets. Each script's docstring has its usage. `launch_blender.py`, `build/build_extension.py`, `matrix.py`, and `verify.py` are also the `proscenium-blender`, `proscenium-build`, `proscenium-matrix`, and `proscenium-verify` commands (`[project.scripts]` in `pyproject.toml`).

| Path | Holds |
|---|---|
| `build/` | The build: the extension's zip and the compiled modules, whose packages' build hooks import it ([its README](build/README.md)). |
| `blender_paths.py` | Finds the Blender binary, an installed Blender of the locked release, and the extension CLI shipped inside the bpy wheel. |
| `launch_blender.py` | Builds the zip and starts an installed Blender of the locked release with it installed and enabled, with its user dirs in `build/blender-user/` so the user's own Blender setup is untouched (`uv run proscenium-blender [-- BLENDER_ARGS...]`). For development only, never for distributing the zip. |
| `clang_tidy.py` | Runs clang-tidy on the planner, the cook, and the Hydra bridge, each with its build's compile commands (a pre-commit hook). |
| `wrap_comments/` | Rewraps the comments of Python and C++ files by paragraph, so nobody rewraps them by hand (`python -m wrap_comments`): a pre-commit hook for too-long lines, and with `--changed`, Claude Code's PostToolUse hook, `.claude/hooks/format_edited_file.sh` ([its README](wrap_comments/README.md)). |
| `matrix.py` | Checks and renders the requirement-to-test matrix. |
| `verify.py` | Runs pre-commit's hooks on the tracked and untracked files, again until a pass changes nothing, and with `--tests` the whole suite, printing only failures (`uv run proscenium-verify [--tests] [-- PYTEST_ARGS...]`). |
| `node_attributes.py` | Writes the cook's generated interface to its node types from its node definitions, or checks that it's current (a pre-commit hook): a header per node type beside its `.cpp`, with its typed attributes, functions, and codes; the registry's list; and the diagnostic codes, in C++ and Python. It fills their comments with `wrap_comments/` before formatting them, so Claude Code's format hook and pre-commit leave them as written. |
| `node_registry_rendering.py` | `node_attributes.py`'s rendering of the node types' roles and functions, the registry's list, and the diagnostic codes. |
| `node_templates/` | The Jinja templates of `node_attributes.py`'s generated files, one per kind of file: a node type's header, the registry's list, the cook's codes in C++, and every code in Python. Each opens with a comment naming the values it takes. |
| `row_icon_masks.py` | Makes the scene graph widget's masks of Blender's row icons from its icon SVGs, which the widget recolors for instances (`uv run --group icons python tools/row_icon_masks.py`: the `icons` group holds its SVG renderer and PNG decoder, apart from `dev`). |
| `scene_graph_demo.py` | Hosts the scene graph and property viewer widgets in the 3D View's and node editor's sidebars, for trying them by hand in the Blender binary (`Blender --python tools/scene_graph_demo.py`). |
| `alab_checksums.py`, `alab_inventory.py` | Pin and inventory the ALab production-scale fixture ([docs/testing/alab/](../docs/testing/alab/)). |
| `bpy-site-packages/` | Puts the bpy wheel's bundled `pxr` on `sys.path`. |
| `feasibility/` | Evidence, not product code: M1's runtime probes, M1b's Hydra bridge (`hydra_bridge/`), and prototypes and demos for the widgets. Results are in [docs/feasibility/runtime-record.md](../docs/feasibility/runtime-record.md). |
