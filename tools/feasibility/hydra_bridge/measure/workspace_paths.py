"""The workspace's source directories, standard library only so the Blender binary's Python can import them too."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def workspace_sources() -> list[str]:
    """The extension's source directory, then each workspace package's, for the front of sys.path."""
    packages = sorted(ROOT.glob("packages/*/src"))
    return [str(ROOT / "src"), *map(str, packages)]
