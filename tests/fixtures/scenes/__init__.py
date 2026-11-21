"""Index of the static scenes in this directory, and the only way to use them: copy_scene.

Scenes are never opened in place. Copying one into the test's tmp_path first
means no test can save or reload a repository file, and parallel tests never
touch the same file. tests/bpy_free/test_fixture_registry.py checks that this
index matches the directories here.
"""

from __future__ import annotations

import shutil
from enum import Enum
from pathlib import Path

SCENES = Path(__file__).parent


class Scene(Enum):
    """A static scene directory; each holds .usda layers with a comment on their purpose."""

    SOURCE_ACCESS = "source_access"  # layers for every generator in fixtures/source_access.py
    PRODUCTION_LIKE = "production_like"  # assets/ for the generated CI fixture
    INTERACTION = "interaction"  # one layer each for F-KIND-HIERARCHY, F-NESTED-SELECTION, F-UNIVERSE-MEMBERSHIP
    APPEARANCE = "appearance"  # F-APPEARANCE-CASES (with its texture), F-NESTED-STRESS, and point instancers
    TRANSACTION = "transaction"  # layers for every generator in fixtures/transaction.py
    EVALUATION = "evaluation"  # layers for every generator in fixtures/evaluation.py, generated ones' base included
    INCREMENTAL = "incremental"  # layers for every generator in fixtures/incremental.py and edit_sequence.py
    TIME_VARIATIONS = "time_variations"  # F-TIME-VARIATIONS' layer, for fixtures/time_variations.py
    GEOMETRY = "geometry"  # layers for every generator in fixtures/geometry.py, M8's mesh fixtures
    # prim_kinds.usda and nested_instances.usda, for the scene graph's prim tree (proscenium_ui)
    SCENE_GRAPH = "scene_graph"
    # property_kinds.usda, with its weaker sublayer and value clip, for the property viewer's list (proscenium_ui)
    PROPERTY_VIEWER = "property_viewer"
    # node definitions for the cook's tests: test-only types for tools/node_attributes.py, and malformed ones
    COOK_DEFINITIONS = "cook_definitions"
    COOK_TREES = "cook_trees"  # node trees for the cook's tests, one problem or case each

    @property
    def path(self) -> Path:
        return SCENES / self.value


def copy_scene(src: Scene, dest: Path) -> Path:
    """Copy the files of `src` into `dest` (normally the test's tmp_path) and return `dest`."""
    shutil.copytree(src.path, dest, dirs_exist_ok=True)
    return dest
