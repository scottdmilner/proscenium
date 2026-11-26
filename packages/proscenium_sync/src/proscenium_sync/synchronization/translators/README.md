# `proscenium_sync.synchronization.translators`

The schema translators' builders ([M8 plan](../../../../../../docs/plans/M08-geometry.md), settled 7), each translator's half that runs in Blender. A translator is a pair: its planner half, in [`planner/translators/`](../../planner/translators/README.md), fills its content table in the plan, and its builder, here, names its translator and builds the datablock its translator's copies draw, which the application layer's copy pipeline makes the object around. The pipeline reaches a builder only through the registry, `__init__.py`, and no builder imports another, which import-linter checks (`proscenium_sync`'s `pyproject.toml`). Provisional until M8's content: every builder draws its copy's local bounds as a bounds mesh.

| File | Holds |
|---|---|
| `__init__.py` | The registry: `Builder`, which names its translator and makes a datablock and then fills it, so the pipeline holds it before anything can fail (TXN-08); `BUILDERS`, by the translator each builder names; and `builders_for`, the builders in a plan's order of translators. Also `corners`, which keying the bounds meshes reads. |
| `bounds_mesh.py` | A bounds mesh, the eight corners of a local bounding box without faces, which the builders share. |
| `mesh.py` | The mesh translator's builder (its planner half is `planner/translators/mesh/`): a mesh's copy draws its content's extent. |
| `placeholder.py` | The fallback translator's builder (its planner half is `planner/translators/placeholder/`): a placeholder's copy draws its bounds. |
