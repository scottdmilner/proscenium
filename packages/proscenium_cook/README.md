# `packages/proscenium_cook`

The `proscenium_cook` package: the cook, which evaluates a node tree, given as a USD stage, into a stage for each Stage Output node and one for the active Viewer, with diagnostics for its nodes ([plan](../../docs/plans/cook-module.md), [Node Tree](../../docs/phase3/node-tree.md)). Its wheel holds the cook's compiled module, so it is built for one platform and Blender minor version. It's a runtime dependency, which the extension's zip bundles, for the cook tree of the extension's UI ([`interface/`](../../src/proscenium/interface/README.md)).

| Path | Holds |
|---|---|
| `pyproject.toml` | The package's project. It depends on nothing that ships: `pxr` comes with Blender. Its wheel leaves out the cook's C++ sources. Its `[tool.importlinter]` contracts are the package's import rules ([import rules](../README.md#import-rules)). |
| `hatch_build.py` | The package's build hook: it builds the cook's module into `tree_cook/` unless it's current (`tools/build/native_build.py`'s `sync_module`). For an editable install, as `uv sync` makes, that's all, and the install imports the module from there; `pyproject.toml`'s `cache-keys` make `uv sync` rerun it when the cook's sources change. For a wheel, it adds the module and tags the wheel for this platform. |
| `src/` | The package's source, `proscenium_cook/` ([its README](src/proscenium_cook/README.md)). |
