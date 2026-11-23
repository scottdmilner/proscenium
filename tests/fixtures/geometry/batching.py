"""F-BATCHES' generator: the batches each synchronization makes, by DECISIONS.md "Geometry sharing"'s batch key.

batches opens batches.usda as the caller's live stage and yields the copies batched together at the first
synchronization, and a sequence of edits to the live stage, each with the batches a synchronization after it makes.
Every copy in no batch is an object of its own.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pxr import Sdf, Usd, UsdGeom

from fixtures.scenes import Scene, copy_scene
from support.usd import open_stage_without_cache

from .common import WORLD

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path

    from fixtures.edit_sequence import CopyIdentity

BATCH_MINIMUM = 3  # M4 D14's: a batch has fewer objects than its copies from 3 copies up

type Batches = frozenset[frozenset[CopyIdentity]]


@dataclass(frozen=True)
class BatchEdit:
    """An edit to the live stage, and the batches a synchronization after it, and after every edit before it, makes."""

    name: str
    apply: Callable[[Usd.Stage], object]
    batches: Batches


@dataclass
class BatchesScene:
    root_layer_path: Path
    stage: Usd.Stage  # the caller's live stage
    copies: frozenset[CopyIdentity]  # every mesh copy drawn, before and after every edit
    batches: Batches  # the first synchronization's
    edits: tuple[BatchEdit, ...]  # applied in order
    # Flutter's batch, whose mesh's points vary: synchronized at each of resynchronized_time_codes in turn, it keeps
    # its key, carriers, and prototype, and its mesh is replaced.
    varying_batch: frozenset[CopyIdentity]
    resynchronized_time_codes: tuple[float, ...]


def copy(instance: str, mesh: str = "Mesh") -> CopyIdentity:
    """The copy of a prototype's mesh that the instance root under World draws."""
    return (f"{WORLD}/{instance}/{mesh}", (f"{WORLD}/{instance}",))


def _batch(*instances: str, mesh: str = "Mesh") -> frozenset[CopyIdentity]:
    return frozenset(copy(instance, mesh) for instance in instances)


def _set_color(instance: str, color: tuple[float, float, float] | None) -> Callable[[Usd.Stage], object]:
    """An edit setting the instance root's constant displayColor, or removing it."""

    def apply(stage: Usd.Stage) -> object:
        primvars = UsdGeom.PrimvarsAPI(stage.GetPrimAtPath(f"{WORLD}/{instance}"))
        if color is None:
            return primvars.RemovePrimvar("displayColor")
        primvar = primvars.CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.constant)
        return primvar.Set([color])

    return apply


def _set_rough(instance: str, kind: Sdf.ValueTypeName, value: float) -> Callable[[Usd.Stage], object]:
    """An edit giving the instance root's constant rough a value, of a type it may not have had."""

    def apply(stage: Usd.Stage) -> object:
        primvars = UsdGeom.PrimvarsAPI(stage.GetPrimAtPath(f"{WORLD}/{instance}"))
        primvars.RemovePrimvar("rough")
        return primvars.CreatePrimvar("rough", kind, UsdGeom.Tokens.constant).Set(value)

    return apply


def _move(instance: str, translate: tuple[float, float, float]) -> Callable[[Usd.Stage], object]:
    def apply(stage: Usd.Stage) -> object:
        return stage.GetPrimAtPath(f"{WORLD}/{instance}").GetAttribute("xformOp:translate").Set(translate)

    return apply


@contextmanager
def batches(dest: Path) -> Generator[BatchesScene]:
    """F-BATCHES: see scenes/geometry/batches.usda."""
    root = copy_scene(Scene.GEOMETRY, dest) / "batches.usda"
    instances = [f"Trio{i}" for i in (1, 2, 3)] + ["Pair1", "Pair2"] + [f"Gems{i}" for i in (1, 2, 3, 4)]
    instances += [f"Tinted{i}" for i in (1, 2, 3)] + [f"Twigs{i}" for i in (1, 2, 3, 4)]
    instances += [f"Shells{i}" for i in (1, 2, 3, 4)] + [f"Flutter{i}" for i in (1, 2, 3)]
    kits = [f"Kit{i}" for i in (1, 2, 3)]
    copies = frozenset({copy(i) for i in instances} | {copy(k, mesh) for k in kits for mesh in ("Body", "Lid")})
    kit_bodies, kit_lids = _batch(*kits, mesh="Body"), _batch(*kits, mesh="Lid")
    trio, tinted = _batch("Trio1", "Trio2", "Trio3"), _batch("Tinted1", "Tinted2", "Tinted3")
    twigs, gems = _batch("Twigs1", "Twigs2", "Twigs4"), _batch("Gems1", "Gems3", "Gems4")
    shells, flutter = _batch("Shells1", "Shells2", "Shells3"), _batch("Flutter1", "Flutter2", "Flutter3")
    first = frozenset({trio, gems, kit_bodies, kit_lids, tinted, twigs, shells, flutter})
    # The states the edits pass through, each from the one before it.
    without_trio = first - {trio}
    shells_joined = first - {shells} | {shells | _batch("Shells4")}
    twigs_joined = shells_joined - {twigs} | {twigs | _batch("Twigs3")}
    gems_joined = twigs_joined - {gems} | {gems | _batch("Gems2")}
    edits = (
        # Trio3 turns blue, so Trio's group of 2 falls below the minimum: all three become objects.
        BatchEdit("trio-leaves", _set_color("Trio3", (0.0, 0.0, 1.0)), without_trio),
        # Trio3's color removed: the batch returns.
        BatchEdit("trio-returns", _set_color("Trio3", None), first),
        # Shells4 turns red and joins the reds.
        BatchEdit("shell-joins", _set_color("Shells4", (1.0, 0.0, 0.0)), shells_joined),
        # A value within the batch's signature: the batch stays, its points rewritten.
        BatchEdit("tint-value", _set_rough("Tinted2", Sdf.ValueTypeNames.Float, 0.7), shells_joined),
        # Twigs3's rough becomes a float, so its signature matches and it joins.
        BatchEdit("twig-retyped", _set_rough("Twigs3", Sdf.ValueTypeNames.Float, 0.3), twigs_joined),
        # Gems2 moves off Gems1, so it's no longer a repeat, and joins.
        BatchEdit("gem-moves", _move("Gems2", (3.0, 4.0, 0.0)), gems_joined),
    )
    yield BatchesScene(
        root_layer_path=root,
        stage=open_stage_without_cache(root),
        copies=copies,
        batches=first,
        edits=edits,
        varying_batch=flutter,
        resynchronized_time_codes=(0.0, 10.0),
    )
