# Change Matrix

What each change to a binding's source, settings, or state affects, and what a refresh does about it, under [Change Discovery](incremental.md#change-discovery) and [Affected Content](incremental.md#affected-content). M7 lists the cases its content covers: drawn copies shown as objects, with their bounds meshes, shear parents, and animation data. M8 adds meshes and batches. Each later milestone adds the cases its content brings. Cross-cutting guarantees are summarized in [invariants.md](invariants.md).

## Actions

A refresh compares the new plan with the plan of the generation the destination shows ([DECISIONS.md](../DECISIONS.md) "Incremental refresh comparison"), and each difference takes one of these actions:

- **Local update:** a kept resource is changed in place: a drawn copy's world matrix, its shear parent's matrices, its hide flags, its cached keys removed, its object pointed at a replacement bounds mesh or mesh, its subdivision modifier's settings, its constant primvars' ID properties, or its object color; or a batch's points rewritten, its prototype pointed at a replacement mesh, or its carriers fitted to the selection states its points hold. The resource keeps its identity and its Blender selection.
- **Partition rebuild:** the drawn copy's or batch's partition is prepared anew beside the published generation, and publication replaces the old one, which is retired.
- **Full rebuild:** every partition is prepared anew, as for a first synchronization.
- Local updates are made at publication, and publication undoes them if it fails.
- A resource that unmanaged content uses is never updated in place: its partition is rebuilt, and it is released intact.
- A refresh writes only what its actions name. A resource the comparison finds equal is not written. The generation record and the last attempt are written when what they record changes (the applied settings, the unit scale, the time code, or the source revision), even when no resource is.
- A bounds mesh whose content changed is replaced, and its kept object is pointed at the replacement.
- A mesh whose content changes keeps its topology and is updated in place when every copy using it changes to the same new content, no other mesh holds that content, and nothing unmanaged uses it: only its changed attributes are written, and it takes the new content's identity, an exception to a local update keeping its identity. Otherwise, the mesh of the new content is built unless another copy's already is, kept objects and batch prototypes are pointed at it, and the old mesh is retired once nothing uses it ([Mesh Content](support/geometry.md#mesh-content)). Publication that fails restores a mesh updated in place.

## Cases

| Change | Source-affected | Dependency-affected | Action |
|---|---|---|---|
| A prim added, activated, or loaded through a payload | The prim and its subtree | None | A partition built for each new drawn copy |
| A prim removed, deactivated, or unloaded through a payload | The prim and its subtree | Their drawn copies' resources | Those partitions retired |
| A prim renamed or moved under another parent | The prim and its subtree, at both paths | The drawn copies at the old paths | The old partitions retired and new ones built, since a copy's identity includes its source path |
| A variant selection switched | The prims the switch recomposes | Their drawn copies | Each copy compared with the published one at its identity, and acted on by the cases below; an equal copy is not written |
| A gprim's type changed | The prim | Its drawn copy | A placeholder box becoming a marker, or a marker a box, rebuilds its partition; a box whose bounds changed has its bounds mesh replaced |
| A transform changed, on a prim or an ancestor | The prim | Every drawn copy beneath it whose world transform changed, inside native instances included | A local update of their world matrices; a copy whose shear appears or vanishes rebuilds its partition |
| Visibility changed, on a prim or an ancestor | The prim | Every drawn copy beneath it whose visibility changed | A local update of their hide flags |
| Purpose changed, on a prim or an ancestor | The prim | Every drawn copy beneath it whose participation changed | A local update of their hide flags; a copy that leaves both destinations is retired, and one that enters a destination is built |
| An untranslated gprim's bounds changed, appeared, or vanished | The prim | Its drawn copy | Changed bounds replace its bounds mesh; bounds that appear or vanish rebuild its partition |
| A prim made instanceable, or no longer instanceable | The instance root | The drawn copies beneath it, whose instance contexts change | Their partitions retired and new ones built, since a copy's identity includes its instance context |
| A prim inside a native instance's shared contents changed | The prim in its source | Its drawn copies in every instance | Each copy acted on by the cases above |
| A point instancer's points, ids, or prototypes changed | The instancer | The drawn copies of the points that changed | Each copy acted on by the cases above; with authored ids, the other points' copies are kept; without them, a point's index is its identity, so a point added or removed renumbers every later point, and each index's copy is compared with the one published at that index; one whose point now draws another prototype has another source path, so it is retired and another built |
| A mesh's points changed | The mesh prim | Its drawn copies | Its mesh updated in place, or each copy's object pointed at the mesh of its new content, a local update; a batched copy as a batch key changing |
| A mesh's topology changed: its face counts, indices, or holes | The mesh prim | Its drawn copies | Each copy's object pointed at the mesh of its new content, never updated in place, with topology-dependent data, such as its creases, corner values, and face slots, taken from the new topology only; a batched copy as a batch key changing |
| A mesh's normals, or a non-constant primvar of any category, changed, added, or removed | The mesh prim | Its drawn copies | As its points changing |
| A mesh's `materialBind` subsets changed: their faces, or a subset added or removed | The subset, and its mesh | The mesh's drawn copies | As its points changing, its objects' material slots fitted to the new slot count |
| A mesh's subdivision scheme or tags, orientation, or `doubleSided` changed | The mesh prim | Its drawn copies | As its points changing, each object's subdivision modifier set, added, or removed in place |
| A constant primvar's value changed, on a gprim or an ancestor | The prim it is authored on | Every drawn copy beneath it that inherits it | A local update of each object's ID property; for a batched copy, a rewrite of its batch's points |
| A constant primvar added or removed, or its type changed | The prim it is authored on | Every drawn copy beneath it that inherits it | A local update of each object's ID properties; a batched copy as a batch key changing |
| A constant `displayColor` or `displayOpacity` changed | The prim it is authored on | Every drawn copy beneath it that inherits it, and the meshes they show | A local update of each object's color; a batched copy as a batch key changing; a mesh whose held color changes as its points changing |
| A binding's UV-set names changed | None | Every drawn copy of a mesh with a `float2[]` primvar whose UV-set membership changes | As its mesh's points changing |
| A batched copy's transform, or its constant primvars' values, changed, or a copy joining or leaving a batch whose key is unchanged | The prim | The copy's batch | A local update rewriting the batch's points; its carriers and prototype kept |
| A batched copy's batch key changed: its content, destinations, constant-primvar signature, object color, or rank among coincident copies | The prim | The copy's old and new batch | The copy leaves its batch and joins the batch of its new key, or becomes an object of its own; a batch left with no copies is retired, and one of a new key built |
| A group's size crossed the batch minimum | The prims whose copies joined or left it | The group's copies | Reaching the minimum, the group's objects are retired and a batch built; falling below it, the batch is retired and an object built for each copy |
| A batch's shared mesh replaced at an unchanged key, as when a time-varying mesh's content changes at another time code | The mesh prim | Its batch | A local update pointing the prototype at the replacement; carriers and points kept |
| The time code synchronized changed | The prims whose values differ at it | The drawn copies whose planned content differs | Each copy acted on by the cases above; when no values differ, no resource is written |
| A generation with cached time codes synchronized again | None | Every kept drawn copy with cached keys | A local update removing its keys, and its animation data retired; a copy given a shear parent or a second object, box or marker, for a cached time code alone, or whose bounds were sampled, rebuilds its partition; a copy a cache call built for its time codes alone is retired |
| The payload policy changed | The payloads loaded or unloaded | Their contents' drawn copies | As a prim loaded or unloaded through a payload |
| A destination's purposes changed | None | Every drawn copy whose participation changed | As a change of purpose |
| Coordinate conversion turned on or off, or the target scene's unit scale changed while it is on | None | Every drawn copy | A local update of every world matrix |
| The target scene's unit scale changed while coordinate conversion is off | None | None | No resource written |
| The representation version changed | None | Every managed resource | A full rebuild |
| A reload reread layers | The prims whose composed state the reread opinions changed | Their drawn copies | Each copy acted on by the cases above |
| A stage attached in place of another | The prims whose composed state differs | Their drawn copies | Each copy acted on by the cases above |
| An undo or redo restored another generation | None | The drawn copies that differ from the restored generation's plan | Each copy acted on by the cases above; without that generation's plan held, a full rebuild |
| A `.blend` reopened | None | Every managed resource | A full rebuild |
| A full rebuild requested | None | Every managed resource | A full rebuild |

## Discovery

Design note (settled by M7; see [DECISIONS.md](../DECISIONS.md) "Change discovery"): a binding's kept scene-index chain records Hydra's notices between captures, and its source-info filter's stage listener adds what Hydra doesn't dirty, so a capture re-copies only the prims they name. That covers edits to the attached stage, reloads, a stage attached over the same layers, and another payload policy, mask, muting, or interpolation matched on the evaluation stage. A capture is full when its chain is new: once the evaluation stage is dropped, as when another stage's layers are attached, after a capture that fails or is discarded, and on a requested full rebuild. Settings, unit scale, and the representation version are planning's inputs, not the capture's; they, and an undo or redo, are found by comparing with the generation record the destination holds. Whatever discovery proposes, comparing plans decides what is written.

Design note (suggested, settled by M8): Hydra dirties a mesh's points, topology, and primvars by their locators, but never flags its orientation, scheme, `doubleSided`, subdivision tags, or subsets' indices as time-varying, so a change of time code never dirties them. The source-info filter dirties those that have time samples itself, as M1b's bridge did for subsets' indices. Comparing plans then decides what changed.

## Owned by Later Milestones

- Materials, networks, bindings, and their dependencies, including external assets changed without a USD edit: M9.
- Changes to shared instance contents' representation, and point instancers nested in point instancers: M10.
- Managed Blender content requiring repair: M11.
