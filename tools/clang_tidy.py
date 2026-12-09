"""Run clang-tidy on the repository's C++ with the compile commands of each build (a pre-commit hook).

Three projects, which tools/build/native_build.py names: the planner (proscenium_sync's planner/), the cook
(proscenium_cook's tree_cook/), and M1b's Hydra bridge (tools/feasibility/hydra_bridge/), which M4's prototypes extend.
It configures each one's CMake build directory, so clang-tidy parses each source with the flags and Blender headers that
build uses. The first run fetches those headers (tools/build/blender_deps.py). Configuring prints its output only if it
fails, so a run's output is clang-tidy's findings. clang-tidy finds the checks itself, in the repository's root
.clang-tidy.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import native_build
from blender_deps import Platform, current_platform

if TYPE_CHECKING:
    from collections.abc import Generator

# The sources where the analyzer's undefined-return check reports inside USD's boost.python, on calls to
# bp::extract<T>(...)(): it can't see the registered converter fill the value they return. The report lands in USD's
# header, where no NOLINT reaches, so these sources alone run without the check.
UNDEF_RETURN_FALSE_POSITIVES = frozenset(
    native_build.ROOT / path
    for path in (
        "packages/proscenium_sync/src/proscenium_sync/planner/python_bindings.cpp",
        "tools/feasibility/hydra_bridge/src/python_views.cpp",
    )
)
WITHOUT_UNDEF_RETURN = "--checks=-clang-analyzer-core.uninitialized.UndefReturn"


@contextmanager
def _output_on_failure() -> Generator[None]:
    """Hold back what the block and its subprocesses print, and print it to stderr only if the block raises.

    The subprocesses (CMake, the dependency fetch's git) write to the process's own stdout and stderr, so it's the file
    descriptors that are redirected, not sys.stdout and sys.stderr.
    """
    sys.stdout.flush()
    sys.stderr.flush()
    saved = os.dup(1), os.dup(2)
    failed = False
    with tempfile.TemporaryFile() as held:
        os.dup2(held.fileno(), 1)
        os.dup2(held.fileno(), 2)
        try:
            yield
        except BaseException:
            failed = True
            raise
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            for fd, original in zip((1, 2), saved, strict=True):
                os.dup2(original, fd)
                os.close(original)
            if failed:
                held.seek(0)
                sys.stderr.buffer.write(held.read())
                sys.stderr.flush()


def _sources(module: native_build.NativeModule) -> list[Path]:
    """The sources the project's build compiles, from the compile_commands.json that configuring it writes.

    These are the sources clang-tidy has flags for, at any depth, so a source added in a new subdirectory is checked
    without a change here.
    """
    entries = json.loads((module.cmake_dir / "compile_commands.json").read_text())
    return sorted({(Path(entry["directory"]) / entry["file"]).resolve() for entry in entries})


def main() -> int:
    """Run clang-tidy on each project's sources; the exit status, nonzero if any project's run failed."""
    if missing := sorted(str(path) for path in UNDEF_RETURN_FALSE_POSITIVES if not path.is_file()):
        sys.stderr.write(f"tools/clang_tidy.py names sources that don't exist: {', '.join(missing)}\n")
        return 1
    key = current_platform()
    status = 0
    for module in (native_build.PLANNER, native_build.COOK, native_build.HYDRA_BRIDGE):
        with _output_on_failure():
            native_build.configure(module)
        command = [
            native_build.tool("clang-tidy"),
            "-p",
            str(module.cmake_dir),
            "--quiet",
            # The project's own headers; USD's and the standard library's are never reported.
            f"--header-filter={module.source_dir.as_posix()}/",
        ]
        if key == Platform.MACOS_ARM64:
            # AppleClang's compile commands leave the SDK implicit; clang-tidy's own clang needs it named.
            sdk = subprocess.run(["xcrun", "--show-sdk-path"], check=True, capture_output=True, text=True)
            command.append(f"--extra-arg=-isysroot{sdk.stdout.strip()}")
        env = native_build.build_env(key)

        # One clang-tidy per source, in parallel; each prints its findings once it finishes.
        def tidy(path: Path, command: list[str] = command, env: dict[str, str] = env) -> int:
            extra = [WITHOUT_UNDEF_RETURN] if path in UNDEF_RETURN_FALSE_POSITIVES else []
            result = subprocess.run([*command, *extra, str(path)], check=False, env=env, capture_output=True, text=True)
            sys.stdout.write(result.stdout + result.stderr)
            return result.returncode

        with ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
            codes = list(pool.map(tidy, _sources(module)))
        status = status or max(codes, default=0)
    return status


if __name__ == "__main__":
    sys.exit(main())
