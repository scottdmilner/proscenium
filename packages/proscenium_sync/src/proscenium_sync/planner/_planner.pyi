# Types of the planner, proscenium_sync.planner._planner (python_bindings.cpp), so ty checks callers without a build.
from collections.abc import Buffer, Iterable

from pxr import Gf, Usd

def usd_version() -> tuple[int, int, int]: ...
def _post_tf_error(message: str, then_throw: bool = False) -> None: ...  # for tests of error translation only

class StageHandle:
    """The planner's own reference to a caller's stage. Raises ValueError for an invalid stage."""

    def __init__(self, stage: Usd.Stage | None) -> None: ...
    def stage(self) -> Usd.Stage | None: ...  # None once the stage has expired
    def release(self) -> None: ...  # drop the handle's reference; idempotent
    @property
    def released(self) -> bool: ...

class SceneIndexChain:
    """The Hydra scene-index chain over an evaluation stage. Raises ValueError for an invalid stage."""

    def __init__(self, stage: Usd.Stage | None) -> None: ...
    def stage(self) -> Usd.Stage | None: ...  # None once the stage has expired
    def capture(self, time_code: Usd.TimeCode | float) -> Snapshot: ...  # RuntimeError once released
    def release(self) -> None: ...  # drop the chain and its stage reference; idempotent
    @property
    def released(self) -> bool: ...
    def _drop_next_capture_notices(self) -> None: ...  # the next capture misses its notices; for tests only

class Snapshot:
    """An immutable capture at one time code, which only planning reads."""

    @property
    def _copied_prim_count(self) -> int: ...  # prims it copied rather than shared, for tests and measurements only

class Diagnostic:
    """A source-side problem the planner reports; Python builds the binding's Diagnostic from it.

    Its code is in proscenium_sync.results.DiagnosticCode, which gives its category and severity. Fields that don't
    apply are empty.
    """

    @property
    def code(self) -> str: ...
    @property
    def source_path(self) -> str: ...  # a composed-stage path
    @property
    def message(self) -> str: ...
    @property
    def property_path(self) -> str: ...
    @property
    def asset_identifier(self) -> str: ...
    @property
    def fallback_description(self) -> str: ...

def diagnostic_codes() -> tuple[str, ...]: ...  # every code the planner reports

class PlanSettings:
    """The binding settings planning reads. Raises ValueError for a name that isn't a USD purpose.

    Each destination's USD purposes, the planner adding guide to the viewport's, so a guide explicitly visible displays
    there; and whether units and up axis are converted, which off makes the correction matrix the identity.
    """

    def __init__(
        self, viewport_purposes: Iterable[str], render_purposes: Iterable[str], coordinate_conversion: bool = False
    ) -> None: ...
    @property
    def viewport_purposes(self) -> tuple[str, ...]: ...  # sorted, each once
    @property
    def render_purposes(self) -> tuple[str, ...]: ...
    @property
    def coordinate_conversion(self) -> bool: ...

class PlanningContext:
    """Plain values captured before planning. Raises ValueError for a unit scale not positive and finite."""

    def __init__(self, unit_scale: float, representation_version: int) -> None: ...
    @property
    def unit_scale(self) -> float: ...
    @property
    def representation_version(self) -> int: ...

# A plan's parts name its resources by their positions in Plan.resources, within that plan only.

class PlannedResource:
    """A planned Blender resource identified by its role, source entity, and index within its copy."""

    @property
    def role(self) -> str: ...
    @property
    def source_entity_path(self) -> str: ...  # its copy's source entity
    @property
    def object_index_in_copy(self) -> int: ...  # among its copy's objects
    @property
    def source_entity_paths(self) -> tuple[str, ...]: ...  # composed-stage paths
    @property
    def dependency_resource_indices(self) -> tuple[int, ...]: ...  # dependencies in Plan.resources

class CorrespondenceEntry:
    @property
    def object_resource_index(self) -> int: ...  # in Plan.resources: the object showing this source entity
    @property
    def source_path(self) -> str: ...  # an instance-proxy path inside native instances
    @property
    def instance_context(self) -> tuple[str, ...]: ...  # provisional: native-instance roots, outermost first

class MeshContent:
    """A mesh's content in the mesh translator's table, shared by its drawn copies, in Blender's layout.

    Each buffer is a read-only Vt array, sharing the plan's storage: 1-D, but for `points`, an (N, 3) Vt.Vec3fArray,
    which `memoryview(points).cast("B").cast("f")` views flat for `foreach_set`. Provisional until M8 keys it by
    content.
    """

    @property
    def representative_source_path(self) -> str: ...  # its first drawn copy's, in source order
    @property
    def extent(self) -> Buffer: ...  # local (min x, y, z, max x, y, z), a read-only 'f' Vt.FloatArray; empty for none
    @property
    def points(self) -> Buffer: ...  # 'f', (N, 3): Blender's vertex positions, every point kept
    @property
    def face_offsets(self) -> Buffer: ...  # 'i', per Blender face: its first corner, as Blender's loop_start
    @property
    def corner_points(self) -> Buffer: ...  # 'i', per Blender corner: its point, as Blender's corner vertex
    @property
    def hole_faces(self) -> Buffer: ...  # '?', per Blender face: proscenium_hole; empty for no such attribute
    @property
    def material_slot_subsets(self) -> tuple[str, ...]: ...  # per slot after slot 0, its own binding: its subset's name
    @property
    def face_material_slots(self) -> Buffer: ...  # 'i', per Blender face: its material slot; empty when all are 0
    # Its Subdivision Surface modifier: Blender's enum identifiers, each "" for an unsubdivided mesh, with no modifier.
    @property
    def subdivision_type(self) -> str: ...  # CATMULL_CLARK or SIMPLE
    @property
    def boundary_smooth(self) -> str: ...  # PRESERVE_CORNERS or ALL
    @property
    def uv_smooth(self) -> str: ...  # one per faceVaryingLinearInterpolation
    @property
    def smooth_faces(self) -> bool: ...  # flat only for the Simple type
    # Creases: Blender's edges only for a mesh with a crease on one, which Blender otherwise calculates; each value a
    # USD sharpness clamped at 10 until Phase C settles Blender's crease for it.
    @property
    def edge_points(self) -> Buffer: ...  # 'i', 2 per edge; empty for edges Blender calculates
    @property
    def corner_edges(self) -> Buffer: ...  # 'i', per Blender corner: the edge to the next corner's point
    @property
    def edge_creases(self) -> Buffer: ...  # 'f', per edge in edge_points: crease_edge
    @property
    def point_creases(self) -> Buffer: ...  # 'f', per point: crease_vert; empty for none
    @property
    def double_sided(self) -> bool: ...  # as authored; Blender shows both sides
    @property
    def content_key(self) -> str: ...  # provisional: its source's path; M8 keys a mesh by its content

class BatchGroup:
    """Copies a batch shows as instances of one prototype. Provisional: M9 and M10 add materials, color, primvars."""

    @property
    def translator_index(self) -> int: ...  # in Plan.translator_names
    @property
    def content_index(self) -> int: ...  # in its translator's table
    @property
    def visible_in_viewport(self) -> bool: ...
    @property
    def visible_in_render(self) -> bool: ...
    @property
    def coincident_copy_index(self) -> int: ...  # among groups with the same key, by coincident world transform
    @property
    def copy_indices(self) -> Buffer: ...  # 'i': copy indices, ascending

class Plan:
    """The immutable display plan.

    Each read of a tuple property builds the tuple anew, converting every element, so read one once per use. Drawn
    copies are in source order, one per correspondence entry, and their content is read-only buffers (Vt arrays), one
    element per copy unless noted, which lend the plan's storage without copying.
    """

    @property
    def time_code(self) -> Usd.TimeCode: ...
    @property
    def context(self) -> PlanningContext: ...
    @property
    def resources(self) -> tuple[PlannedResource, ...]: ...
    # The resources at those positions in resources, in that order, converting only them. IndexError: negative or past
    # the end.
    def resources_at(self, resource_indices: Iterable[int]) -> tuple[PlannedResource, ...]: ...
    @property
    def correspondence(self) -> tuple[CorrespondenceEntry, ...]: ...
    @property
    def copy_count(self) -> int: ...
    @property
    def copy_world_matrices(self) -> Buffer: ...  # 'f', 16 each: world matrices in Blender's layout (USD row-major)
    @property
    def copy_object_resource_indices(self) -> Buffer: ...  # 'i': its object, in resources
    @property
    def copy_bounds_mesh_resource_indices(self) -> Buffer: ...  # 'i': its bounds mesh, in resources; -1 for a marker's
    @property
    def copy_shear_parent_resource_indices(self) -> Buffer: ...  # 'i': its shear parent, in resources; -1 for none
    @property
    def translator_names(self) -> tuple[str, ...]: ...  # each schema translator's, by its index
    @property
    def copy_translator_indices(self) -> Buffer: ...  # 'i': its schema translator, in translator_names
    @property
    def copy_content_indices(self) -> Buffer: ...  # 'i': its content, in its translator's table; -1 for none
    # Each copy's local bounds, as its content gives them: (min x, y, z, max x, y, z), or empty for none. IndexError:
    # negative or past the end.
    def local_bounds_at(self, copy_indices: Iterable[int]) -> tuple[tuple[float, ...], ...]: ...
    # Each copy's content key, which copies share content by; empty for content no copy shares. IndexError: negative
    # or past the end.
    def content_keys_at(self, copy_indices: Iterable[int]) -> tuple[str, ...]: ...
    @property
    def copy_visible_in_viewport(self) -> Buffer: ...  # '?': whether it displays in the viewport
    @property
    def copy_visible_in_render(self) -> Buffer: ...  # '?': whether it displays in the final render
    @property
    def copy_shear_split_indices(self) -> Buffer: ...  # 'i': its shear split, in the two buffers below; -1 for none
    @property
    def shear_parent_world_matrices(self) -> Buffer: ...  # 'f', 16 each: the shear parent's world matrix
    @property
    def shear_object_basis_matrices(self) -> Buffer: ...  # 'f', 16 each: its object's basis below the shear parent
    # The mesh translator's table.
    @property
    def mesh_contents(self) -> tuple[MeshContent, ...]: ...
    # The mesh contents at those positions in mesh_contents, in that order. IndexError: negative or past the end.
    def mesh_contents_at(self, content_indices: Iterable[int]) -> tuple[MeshContent, ...]: ...
    # The fallback translator's table: each placeholder's bounds, a marker having none.
    @property
    def placeholder_bounds(self) -> Buffer: ...  # 'f', 6 each: local (min x, y, z, max x, y, z)
    @property
    def diagnostics(self) -> tuple[Diagnostic, ...]: ...
    def batch_groups(
        self, minimum: int
    ) -> tuple[
        tuple[BatchGroup, ...], Buffer
    ]: ...  # groups, and single copies  # in the order found; once per prim for its copies

def plan(snapshot: Snapshot, settings: PlanSettings, context: PlanningContext) -> Plan: ...  # ValueError: version

class PlanDiff:
    """What a new plan changes from a previous one: 'i' buffers of copy indices, each in the order of its plan.

    Copies match by identity, their source path and instance context. A kept copy is rebuilt when its translator
    differs, or its partition holds another bounds mesh or shear parent; otherwise it is in each list of what differs,
    which may be more than one.
    """

    @property
    def previous_copy_indices(self) -> Buffer: ...  # per new copy: the previous plan's with its identity, or -1
    @property
    def rebuilt_copy_indices(self) -> Buffer: ...  # new copies whose partition is prepared anew
    @property
    def moved_copy_indices(self) -> Buffer: ...  # new copies whose world matrix or shear split differs
    @property
    def bounds_changed_copy_indices(self) -> Buffer: ...  # new copies whose bounds mesh is replaced
    @property
    def participation_changed_copy_indices(self) -> Buffer: ...  # new copies whose hide flags change
    @property
    def removed_previous_copy_indices(self) -> Buffer: ...  # previous copies with no new counterpart

def diff_plans(previous: Plan, plan: Plan) -> PlanDiff: ...

# EXCEPTION to the rule against test-only API (with the user, 2026-11-06): each drawn copy's world transform, by source,
# as Hydra's own values compose it, ignoring a reset transform stack inside an instance. Only the known-gap check for
# OpenUSD #862 calls it: the bug shows only in Hydra's composition, which nothing else exposes.
def _hydra_composed_worlds(snapshot: Snapshot) -> dict[str, Gf.Matrix4d]: ...

class SourceUnavailableError(RuntimeError):
    """The binding has no live stage (interaction-contract.md "Without a Live Stage")."""

class SourceEntity:
    @property
    def source_path(self) -> str: ...  # an instance-proxy or point-instance path inside instance contents
    @property
    def instance_context(self) -> tuple[str, ...]: ...  # native-instance roots, instancers, and points, outermost first
    @property
    def floor(self) -> str: ...  # the first of its instance context, or the entity outside instance contents

class Correspondence:
    """A shown generation's correspondence, its elements named by their indices among its own (correspondence.h).

    Built from parallel sequences, one item per display element: its copy's source entity path, its instance context
    or None to derive it from the path on the live stage, and whether it shows in the viewport. Holds the stage weakly;
    each method raises SourceUnavailableError once it has expired, as building one without it does. ValueError: the
    sequences differ in length.
    """

    def __init__(
        self,
        stage: Usd.Stage | None,
        source_paths: Iterable[str],
        instance_contexts: Iterable[Iterable[str] | None],
        visible_in_viewport: Iterable[bool],
    ) -> None: ...
    @property
    def element_count(self) -> int: ...
    # The element's entity, or None for an index naming no element. The matrix finds a batch's instance (M8).
    def resolve_pick(self, element_index: int, world_matrix: Gf.Matrix4d) -> SourceEntity | None: ...
    def displayed(self, paths: Iterable[str]) -> Buffer: ...  # '?': whether each is in the browsing universe
    # 'i': the viewport elements at or beneath each target in the universe, ascending, each once.
    def highlight_targets(self, target_paths: Iterable[str]) -> Buffer: ...
    # Each entity's target at the level, None for the prim level or a registered kind's name, which the inspection
    # layer maps on the live stage. ValueError: a kind that isn't registered.
    def select_targets(self, entity_paths: Iterable[str], level: str | None) -> tuple[str, ...]: ...
    # The selected elements' targets at the level, and the active element's. Indices naming no element are ignored.
    def selection_from_blender(
        self, selected_element_indices: Iterable[int], active_element_index: int | None, level: str | None
    ) -> SourceSelection: ...

class SourceSelection:
    @property
    def target_paths(self) -> tuple[str, ...]: ...  # in the order of the selected elements, each once
    @property
    def active_target_path(self) -> str | None: ...  # the active element's target; None when none is active
