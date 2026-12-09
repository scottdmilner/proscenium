"""Tell the agent when a new file's directory README doesn't name it, as tests/bpy_free/test_source_readmes.py requires.

    python3 readme_names.py --hook   # PostToolUse for Write: the hook's JSON on stdin; prints the hook's reply
    python3 readme_names.py PATH...  # a line for each README that doesn't name its entry (bash_changes.sh)

The rule is the test's: each directory of the extension's and the packages' sources (src/proscenium/ and
packages/*/src/*/, all through), packages/, and each package's directory has a README.md that names each entry in
backticks, a subdirectory with its trailing slash. From each path, it checks the README of every such directory on the
way up to the checkout's top, so a file in a new directory needs that directory's README and its parent's naming it.
The test stays the authority: this only reports earlier, while the agent still has the file in mind.
"""

from __future__ import annotations

import fnmatch
import json
import subprocess
import sys
from pathlib import Path

# The test's SKIPPED: Python's caches, and the compiled modules the build puts beside their sources.
SKIPPED = ("__pycache__", "_planner.*.so", "_planner.*.pyd", "_cook.*.so", "_cook.*.pyd")


def main() -> int:
    """Check the hook's file or the paths given; print what's missing in the form each caller reads."""
    if sys.argv[1:] == ["--hook"]:
        path = json.load(sys.stdin).get("tool_input", {}).get("file_path", "")
        problems = missing_names([Path(path)]) if path else []
        if problems:
            context = " ".join(problems) + " Each source directory's README names every entry (packages/AGENTS.md)."
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": context}}))
        return 0
    print("\n".join(missing_names([Path(p) for p in sys.argv[1:]])))
    return 0


def missing_names(paths: list[Path]) -> list[str]:
    """A sentence for each README on the way up from paths that's missing or doesn't name its entry."""
    problems: dict[str, None] = {}  # ordered, without repeats
    for path in paths:
        path = path.resolve()
        top = _top(path.parent)
        if top is None or not path.is_relative_to(top):
            continue
        entry = path
        while entry.parent != top and entry.parent.is_relative_to(top):
            directory = entry.parent
            if _checked(directory.relative_to(top).parts) and entry.name != "README.md" and not _skipped(entry.name):
                readme = directory / "README.md"
                name = f"`{entry.name}{'/' if entry.is_dir() else ''}`"
                shown = readme.relative_to(top)
                if not readme.is_file():
                    problems[f"{shown.parent} has no README.md."] = None
                elif name not in readme.read_text(encoding="utf-8"):
                    problems[f"{shown} doesn't name {name}."] = None
            entry = directory
    return list(problems)


def _checked(parts: tuple[str, ...]) -> bool:
    """Whether the test checks the directory at these parts of its path from the checkout's top."""
    if parts[:2] == ("src", "proscenium"):
        return True
    if parts[:1] != ("packages",):
        return False
    return len(parts) <= 2 or (len(parts) >= 4 and parts[2] == "src")


def _skipped(name: str) -> bool:
    return any(fnmatch.fnmatch(name, pattern) for pattern in SKIPPED)


def _top(directory: Path) -> Path | None:
    """The checkout's top, from the nearest directory that exists."""
    while not directory.is_dir():
        directory = directory.parent
    result = subprocess.run(
        ["git", "-C", str(directory), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False
    )
    return Path(result.stdout.strip()).resolve() if result.returncode == 0 else None


if __name__ == "__main__":
    sys.exit(main())
