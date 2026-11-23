"""Generators for M8's geometry fixtures (spec/support/geometry.md), a module per fixture over Scene.GEOMETRY's layers.

Each generator yields its scene's outcomes, written out from the layer by hand, and each fixture's test,
tests/bpy_free/test_<fixture>_fixture.py, checks them against what its layer authors. registry_entries holds their
entries in the fixture registry.
"""

from __future__ import annotations

from .batching import BATCH_MINIMUM, BatchEdit, Batches, BatchesScene, batches
from .common import WORLD, MeshForm, code_set
from .primvars import (
    BOOLEAN,
    COLOR,
    CORNER,
    FACE,
    FLOAT,
    FLOAT2,
    FLOAT3,
    FLOAT4,
    GRID_CORNER_POINTS,
    INT,
    INT2,
    MATRIX,
    POINT,
    QUATERNION,
    UV_SET_NAMES,
    PrimvarMatrixScene,
    PrimvarMesh,
    PrimvarOutcome,
    Value,
    primvar_matrix,
    widened,
)
from .sharing import SHARING_PAIRS, MeshSharingScene, mesh_sharing
from .subdivision_surfaces import (
    CATMULL_CLARK,
    KEEP_CORNERS,
    RENDER_LEVELS,
    SIMPLE,
    SMOOTH_ALL,
    UV_SMOOTH,
    VIEWPORT_LEVELS,
    SubdivisionMesh,
    SubdivisionModifier,
    SubdivisionReason,
    SubdivisionScene,
    subdivision,
)
from .subsets import GeomSubsetsScene, SubsetMesh, geom_subsets
from .validity import MeshOutcome, MeshValidityScene, mesh_validity
from .varying import MeshVariation, VaryingMesh, VaryingMeshScene, varying_mesh

__all__ = [
    "BATCH_MINIMUM",
    "BOOLEAN",
    "CATMULL_CLARK",
    "COLOR",
    "CORNER",
    "FACE",
    "FLOAT",
    "FLOAT2",
    "FLOAT3",
    "FLOAT4",
    "GRID_CORNER_POINTS",
    "INT",
    "INT2",
    "KEEP_CORNERS",
    "MATRIX",
    "POINT",
    "QUATERNION",
    "RENDER_LEVELS",
    "SHARING_PAIRS",
    "SIMPLE",
    "SMOOTH_ALL",
    "UV_SET_NAMES",
    "UV_SMOOTH",
    "VIEWPORT_LEVELS",
    "WORLD",
    "BatchEdit",
    "Batches",
    "BatchesScene",
    "GeomSubsetsScene",
    "MeshForm",
    "MeshOutcome",
    "MeshSharingScene",
    "MeshValidityScene",
    "MeshVariation",
    "PrimvarMatrixScene",
    "PrimvarMesh",
    "PrimvarOutcome",
    "SubdivisionMesh",
    "SubdivisionModifier",
    "SubdivisionReason",
    "SubdivisionScene",
    "SubsetMesh",
    "Value",
    "VaryingMesh",
    "VaryingMeshScene",
    "batches",
    "code_set",
    "geom_subsets",
    "mesh_sharing",
    "mesh_validity",
    "primvar_matrix",
    "subdivision",
    "varying_mesh",
    "widened",
]
