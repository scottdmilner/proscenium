"""Checks that the planner's copy pipeline reaches each schema translator only through the registry (a pre-commit hook).

The M8 plan's settled 7. Each translator's planner half lives in a directory of its own under the planner's
`translators/`, beside the registry's files. The registry's public headers (PUBLIC_HEADERS) name no translator, so a
planner file outside `translators/` that includes only those can't name a translator's types. An include, quoted or
angle-bracketed, is matched by its file name, so however its path reaches the file, the check sees which file it
names; each file name under `translators/` must therefore be one of a kind in the planner, which the check also
reports. The rules:

- a file outside `translators/` includes, of what `translators/` holds, only PUBLIC_HEADERS;
- a translator includes, of the registry's files, only PUBLIC_HEADERS, and nothing of another translator's directory.

    uv run python tools/translator_includes.py [PLANNER_DIRECTORY]

prints each include that breaks a rule and exits 1, or exits 0 when none does.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path, PurePosixPath

PLANNER = Path(__file__).resolve().parents[1] / "packages/proscenium_sync/src/proscenium_sync/planner"
TRANSLATORS = "translators"
# The registry's headers that name no translator: the seam's types, the operations by index, and the bindings' entry.
PUBLIC_HEADERS = frozenset({"translation.h", "translators.h", "translator_bindings.h"})
REGISTRY = ""  # the owner of the registry's own files, at the top of translators/
_INCLUDE = re.compile(r'^\s*#\s*include\s*(?:"([^"]+)"|<([^>]+)>)', re.MULTILINE)


def violations(planner: Path) -> list[str]:
    """Each include under planner that breaks a rule, and each file name that makes one ambiguous, sorted."""
    root = planner / TRANSLATORS
    sources = sorted(p for p in planner.rglob("*") if p.suffix in {".h", ".cpp"} and p.is_file())
    owners: dict[str, str] = {}  # each file name under translators/: its translator's directory, or REGISTRY
    found = []
    for source in sources:
        if (owner := _owner(source, root)) is None:
            continue
        if source.name in owners:
            found.append(f"{_name(source, planner)}: another file under translators/ has its name")
        owners[source.name] = owner
    found.extend(
        f"{_name(source, planner)}: a file under translators/ has its name"
        for source in sources
        if _owner(source, root) is None and source.name in owners
    )
    for source in sources:
        found.extend(
            f"{_name(source, planner)}: includes {header}: {rule}" for header, rule in _broken(source, root, owners)
        )
    return sorted(found)


def _broken(source: Path, root: Path, owners: dict[str, str]) -> list[tuple[str, str]]:
    """Each include of source's that breaks a rule, with the rule it breaks."""
    including = _owner(source, root)
    broken = []
    for header in (quoted or angled for quoted, angled in _INCLUDE.findall(source.read_text())):
        name = PurePosixPath(header).name
        included = owners.get(name)
        if included is None or name in PUBLIC_HEADERS:
            continue
        if including is None:
            broken.append((header, "pipeline code includes only the registry's public headers"))
        elif including != REGISTRY and included == REGISTRY:
            broken.append((header, "a translator includes only the registry's public headers"))
        elif REGISTRY not in (including, included) and included != including:
            broken.append((header, "a translator includes no other translator's files"))
    return broken


def _owner(path: Path, root: Path) -> str | None:
    """Who owns path under root: its translator's directory, or REGISTRY at root's top; None outside root."""
    if not path.is_relative_to(root):
        return None
    parts = path.relative_to(root).parts
    return parts[0] if len(parts) > 1 else REGISTRY


def _name(path: Path, planner: Path) -> str:
    """Path, relative to the planner directory."""
    return path.relative_to(planner).as_posix()


def main(argv: list[str]) -> int:
    """Print each violation under the planner directory argv names, or the repository's; 1 if any."""
    found = violations(Path(argv[0]) if argv else PLANNER)
    for violation in found:
        print(violation)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
