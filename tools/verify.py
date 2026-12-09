"""Run pre-commit's hooks on every tracked and untracked file, and optionally the tests, printing only what fails.

    uv run proscenium-verify                         # the hooks, on tracked and untracked files
    uv run proscenium-verify --tests                 # then the whole suite, in parallel
    uv run proscenium-verify --tests -- -m bpy_free  # with pytest's arguments after --

pre-commit's --all-files checks only the files Git tracks, so this names the untracked ones too. When a pass changes a
file (a hook fixed it), the hooks run again, up to MAX_PASSES times, until a pass changes nothing: pre-commit notices
the changes only to tracked files, by Git's diff, so this compares the working tree's content (tree_id) instead. Each
pass prints only its failing hooks and their output. The tests run through `uv run`, which first builds the compiled
modules if their sources changed, and print without pytest's progress lines. The last line says whether it passed, for a
reader that sees only the output's tail (`| tail` keeps tail's exit status, not this one's).
"""

from __future__ import annotations

import argparse
import io
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_PASSES = 3
# pre-commit's line for a hook that passed or had nothing to check, as `ruff format.....Passed`, and ruff's for each
# batch of files it passed.
QUIET_LINE = re.compile(r"(Passed|Skipped)$|^All checks passed!$")
# pytest's progress line, a character a test (`.`, `s`, `F`...) and the percentage done, as `..s.F  [ 42%]`. -rfE lists
# the failures and errors again at the end.
PROGRESS_LINE = re.compile(r"^[.sxXFE]+\s*\[\s*\d+%\]\s*$")


def main() -> int:
    """Run the hooks, then the tests if asked for; exit 1 if either fails."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tests", action="store_true", help="then run the whole test suite")
    parser.add_argument("pytest_args", nargs="*", help="pytest's arguments, after --")
    args = parser.parse_args()
    # Each line as it's printed, even into a file or pipe, so a reader of a long run's output sees how far it got.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(line_buffering=True)
    failed = "hooks" if not run_hooks() else "tests" if args.tests and not run_tests(args.pytest_args) else None
    print(f"verify: failed ({failed})" if failed else "verify: passed")
    return 1 if failed else 0


def run_hooks() -> bool:
    """Run every pre-commit hook on the checkout's files until a pass fixes nothing; whether the last one passed."""
    before = tree_id()
    for number in range(1, MAX_PASSES + 1):
        print(f"hooks: pass {number} running")
        result = subprocess.run(
            [sys.executable, "-m", "pre_commit", "run", "--color", "never", "--files", *checked_files()],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        after = tree_id()
        if after != before:
            # Its report is of files that have since changed (a hook's fixes, or another edit made meanwhile), so the
            # next pass's report replaces it.
            changed = git("diff-tree", "-r", "--name-only", before, after).split()
            print(f"hooks: pass {number} changed {', '.join(changed)}; running them again")
            before = after
            continue
        output = result.stdout + result.stderr
        report = [line for line in output.splitlines() if line.strip() and not QUIET_LINE.search(line)]
        if result.returncode == 0:
            print(f"hooks: pass {number} passed")
            return True
        print(f"hooks: pass {number} failed", *report, sep="\n")
        return False
    print(f"hooks: still fixing files after {MAX_PASSES} passes")
    return False


def run_tests(pytest_args: list[str]) -> bool:
    """Run the suite through uv run, which syncs the compiled modules first; whether it passed."""
    command = ["uv", "run", "pytest", "-n", "auto", "-q", "--no-header", "-rfE", *pytest_args]
    print("tests:", " ".join(command[2:]))
    with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as tests:
        assert tests.stdout is not None
        for line in tests.stdout:
            if not PROGRESS_LINE.match(line):
                print(line, end="")
    return tests.returncode == 0


def checked_files() -> list[str]:
    """The tracked files and the untracked ones Git doesn't ignore, as pre-commit takes them (a deleted file isn't)."""
    listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    return sorted({name for name in listed if name and (ROOT / name).is_file()})


def tree_id() -> str:
    """The Git tree of the working tree's content, untracked files included, apart from the index and HEAD.

    It's built in a copy of the index, so the checkout's own index is never changed. Equal content gives an equal tree,
    whatever is staged or committed.
    """
    with tempfile.TemporaryDirectory() as scratch:
        index = Path(scratch) / "index"
        real_index = git_path("index")
        if real_index.is_file():
            index.write_bytes(real_index.read_bytes())  # its cached stats spare git add rehashing unchanged files
        env = {**os.environ, "GIT_INDEX_FILE": str(index)}
        git("add", "--all", env=env)
        return git("write-tree", env=env).strip()


def git_path(name: str) -> Path:
    """A path in the checkout's Git dir, which is the worktree's own in a worktree."""
    return ROOT / git("rev-parse", "--git-path", name).strip()


def git(*args: str, env: dict[str, str] | None = None) -> str:
    """Git's output for a command in the checkout."""
    return subprocess.run(["git", *args], cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout


if __name__ == "__main__":
    sys.exit(main())
