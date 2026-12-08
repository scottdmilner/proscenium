"""Configuration shared by every test layer.

- Each test gets the marker of the directory it lives in (bpy_free, blender, or
  isolated), so `pytest -m bpy_free` selects tests/bpy_free/ without per-test markers.
- Tests marked `alab` are skipped unless PROSCENIUM_ALAB_ROOT is set, in the
  environment or in the repository's .env (see .env.example).
- Blender (the bpy wheel and binary subprocesses) uses a throwaway user
  config dir instead of the developer's real one.
- Temporary files go under PROSCENIUM_TEST_TEMP_ROOT when it is set, and in the
  system's temp dir otherwise.
- Each test holds CPU slots shared with every other session on the machine, and runs
  with the thread limit they give (support/cpu_slots.py).
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import pytest
from dotenv import load_dotenv

TESTS = Path(__file__).parent
LAYERS = ("bpy_free", "blender", "isolated")

pytest_plugins = ["support.cpu_slots"]

# Local settings such as PROSCENIUM_ALAB_ROOT; variables already set in the environment win.
load_dotenv(TESTS.parent / ".env")

# Where the tests' temporary files go: PROSCENIUM_TEST_TEMP_ROOT, such as a directory
# excluded from on-access scanning, or else the system's temp dir. pytest reads
# PYTEST_DEBUG_TEMPROOT when it first makes a tmp_path, after this file loads, and
# xdist's workers inherit it. The CPU slots stay in the system's temp dir, which every
# session shares.
_TEMP_ROOT: Path | None = None
if _temp_root_setting := os.environ.get("PROSCENIUM_TEST_TEMP_ROOT", "").strip():
    _TEMP_ROOT = Path(_temp_root_setting).expanduser().resolve()
    _TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    os.environ["PYTEST_DEBUG_TEMPROOT"] = str(_TEMP_ROOT)

# Blender reads BLENDER_USER_RESOURCES when bpy is imported, and subprocesses
# inherit it. Setting it here, while pytest loads this file, happens before any
# test module imports bpy.
_USER_RESOURCES = tempfile.mkdtemp(prefix="proscenium-test-user-", dir=_TEMP_ROOT)
os.environ["BLENDER_USER_RESOURCES"] = _USER_RESOURCES


def pytest_unconfigure(config: pytest.Config) -> None:
    """At the end of the run, delete the throwaway Blender user dir."""
    shutil.rmtree(_USER_RESOURCES, ignore_errors=True)


# tryfirst: the markers must be added before pytest's -m option filters on them.
@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """After collection, mark each test with its layer and skip ALab tests without ALab."""
    for item in items:
        layer = item.path.relative_to(TESTS).parts[0]  # tests/<layer>/...
        if layer not in LAYERS:
            raise pytest.UsageError(f"{item.nodeid}: put tests under tests/bpy_free, tests/blender, or tests/isolated")
        item.add_marker(layer)
        if item.get_closest_marker("alab") and not os.environ.get("PROSCENIUM_ALAB_ROOT"):
            item.add_marker(pytest.mark.skip(reason="set PROSCENIUM_ALAB_ROOT to run ALab tests"))
