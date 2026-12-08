"""F-SUBDIVISION's generator: how each mesh subdivides, as geometry.md's Subdivision Surfaces gives it.

subdivision opens subdivision.usda as the caller's live stage and yields each mesh's Subdivision Surface modifier,
shading, creases, corners, codes, and the reasons its one approximated-subdivision names.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from fixtures.scenes import Scene, copy_scene
from support.usd import open_stage_without_cache

from .common import WORLD, code_set

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from pxr import Usd


CATMULL_CLARK, SIMPLE = "CATMULL_CLARK", "SIMPLE"  # the modifier's subdivision_type
KEEP_CORNERS, SMOOTH_ALL = "PRESERVE_CORNERS", "ALL"  # its boundary_smooth
# Its uv_smooth for each faceVaryingLinearInterpolation, whose options are OpenSubdiv's.
UV_SMOOTH = {
    "none": "SMOOTH_ALL",
    "cornersOnly": "PRESERVE_CORNERS",
    "cornersPlus1": "PRESERVE_CORNERS_AND_JUNCTIONS",
    "cornersPlus2": "PRESERVE_CORNERS_JUNCTIONS_AND_CONCAVE",
    "boundaries": "PRESERVE_BOUNDARIES",
    "all": "NONE",
}
VIEWPORT_LEVELS, RENDER_LEVELS = 0, 2  # every modifier's, with adaptive subdivision on


class SubdivisionReason(StrEnum):
    """A reason an approximated-subdivision diagnostic names."""

    LOOP = "loop"  # Catmull-Clark approximating Loop's surface
    BOUNDARY_NONE = "boundary none"  # interpolateBoundary none, smoothed all
    FACE_VARYING = "face-varying"  # a face-varying primvar other than a UV set, under a rule other than all
    # triangleSubdivisionRule smooth on a Catmull-Clark surface with a triangle, subdivided by Catmull-Clark's rule
    SMOOTH_TRIANGLES = "smooth triangles"
    VARYING = "varying"  # a varying primvar, interpolated as a vertex one


@dataclass(frozen=True)
class SubdivisionModifier:
    """The Subdivision Surface modifier on every object showing a mesh."""

    subdivision_type: str
    boundary_smooth: str
    uv_smooth: str


@dataclass(frozen=True)
class SubdivisionMesh:
    """How a mesh subdivides in Blender, and its codes."""

    modifier: SubdivisionModifier | None  # None: unsubdivided
    smooth_faces: bool
    # USD's sharpness above 0 of each creased edge, by its points in order, and of each cornered point, clamped at 10,
    # which OpenSubdiv treats as infinitely sharp and Blender's crease 1 is. C's probe settles the crease values of the
    # rest.
    crease_sharpness: dict[tuple[int, int], float]
    corner_sharpness: dict[int, float]
    codes: frozenset[str]
    reasons: frozenset[SubdivisionReason]  # those the one approximated-subdivision names


@dataclass
class SubdivisionScene:
    root_layer_path: Path
    stage: Usd.Stage  # the caller's live stage
    meshes: dict[str, SubdivisionMesh]  # by mesh prim path


@contextmanager
def subdivision(dest: Path) -> Generator[SubdivisionScene]:
    """F-SUBDIVISION: see scenes/geometry/subdivision.usda."""
    root = copy_scene(Scene.GEOMETRY, dest) / "subdivision.usda"
    reason = SubdivisionReason
    plus1 = UV_SMOOTH["cornersPlus1"]

    def subdivided(
        creases: dict[tuple[int, int], float] | None = None,
        corners: dict[int, float] | None = None,
        *,
        kind: str = CATMULL_CLARK,
        boundary: str = KEEP_CORNERS,
        uv: str = plus1,
        reasons: tuple[SubdivisionReason, ...] = (),
        invalid_tags: bool = False,
    ) -> SubdivisionMesh:
        codes = (("approximated-subdivision",) if reasons else ()) + (("invalid-mesh-tags",) if invalid_tags else ())
        return SubdivisionMesh(
            SubdivisionModifier(kind, boundary, uv),
            kind == CATMULL_CLARK,
            creases or {},
            corners or {},
            code_set(*codes),
            frozenset(reasons),
        )

    unsubdivided = SubdivisionMesh(None, True, {}, {}, code_set(), frozenset())
    face_varying = {
        f"FaceVarying{name}": subdivided(uv=UV_SMOOTH[token], reasons=() if token == "all" else (reason.FACE_VARYING,))
        for name, token in (
            ("None", "none"),
            ("CornersOnly", "cornersOnly"),
            ("CornersPlus2", "cornersPlus2"),
            ("Boundaries", "boundaries"),
            ("All", "all"),
        )
    }
    meshes = {
        "Fallbacks": subdivided(),
        "Bilinear": subdivided(kind=SIMPLE),
        "Loop": subdivided(reasons=(reason.LOOP,)),
        "Unsubdivided": unsubdivided,
        "CreasesPerCrease": subdivided({(0, 1): 2.0, (1, 2): 2.0, (0, 3): 10.0, (3, 6): 10.0}, {2: 5.0, 8: 10.0}),
        "CreasesPerEdge": subdivided({(0, 1): 1.0, (1, 2): 3.0}),
        "CreaseNoEdge": subdivided(),
        "ZeroSharpness": subdivided(),
        "NanSharpness": subdivided(invalid_tags=True),
        "NegativeSharpness": subdivided(corners={8: 3.0}, invalid_tags=True),
        "ShortCrease": subdivided(invalid_tags=True),
        "SharpnessCount": subdivided(invalid_tags=True),
        "CornerOutOfRange": subdivided({(0, 1): 2.0}, invalid_tags=True),
        "UnknownTokens": subdivided(invalid_tags=True),
        "EdgeOnly": subdivided(boundary=SMOOTH_ALL),
        "BoundaryNone": subdivided(boundary=SMOOTH_ALL, reasons=(reason.BOUNDARY_NONE,)),
        **face_varying,
        "SmoothTriangles": subdivided(reasons=(reason.SMOOTH_TRIANGLES,)),
        "SmoothQuads": subdivided(),
        "Varying": subdivided(reasons=(reason.VARYING,)),
        "VaryingUnsubdivided": unsubdivided,
        "ManyReasons": subdivided(
            boundary=SMOOTH_ALL, reasons=(reason.LOOP, reason.BOUNDARY_NONE, reason.FACE_VARYING)
        ),
    }
    yield SubdivisionScene(
        root_layer_path=root,
        stage=open_stage_without_cache(root),
        meshes={f"{WORLD}/{name}": mesh for name, mesh in meshes.items()},
    )
