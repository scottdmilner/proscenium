# The mesh translator's planner half

What a Hydra mesh draws ([M8 plan](../../../../../../../docs/plans/M08-geometry.md), settled 7). Provisional until M8's mesh content replaces it: a mesh's content is M6's geometry description, its local extent, keyed by its source path, so only a prototype mesh's copies share one. Its builder is [`synchronization/translators/mesh.py`](../../../synchronization/translators/README.md).

| File | Holds |
|---|---|
| `mesh_translator.h`, `mesh_translator.cpp` | `MeshTranslator`: the schemas a capture copies for meshes and GeomSubsets; the source facts Hydra drops (`MeshFactTokens`: a subset's family name, a mesh's `materialBind` family type, and a gprim's authored `doubleSided`, which Hydra's implicit-surface filter loses), and the properties they read; what Hydra never flags as time-varying (a mesh's orientation, scheme, `doubleSided`, and subdivision tags but holes, and a subset's element type and indices); the mesh content table, and each copy's content, made at its prim's first copy in source order, with an `approximated-geometry` diagnostic for a filter's inexact conversion to a mesh (SNAP-16); a content's local bounds and key. |
