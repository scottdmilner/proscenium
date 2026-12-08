"""Run a function in a fresh Blender process and return its result, for tests/isolated/.

A body is a plain function in a module under tests/isolated/bodies/. It runs in
the fresh process (no pytest there), takes JSON-compatible keyword arguments,
and returns a JSON-compatible value; the test asserts on that value.

    result = run_isolated(runtime, BODIES / "roundtrip.py", "save_and_reopen_with_handlers", tmp_path, path=str(blend))

Three runtimes, chosen by the fixtures in tests/isolated/conftest.py:
- wheel: a new uv-environment Python process that imports the bpy wheel (~0.85 s).
- binary: the Blender executable in background mode (~1.2 s), what users run.
- windowed binary: the Blender executable with a window, taking only simulated input, for what needs drawing and
  events: its body steps through the window's event loop (runner.py).

Each call gets its own Blender user dir under tmp_path, so parallel workers
never share Blender configuration. The process runs with the test's thread limit
(support/cpu_slots.py): the binary through --threads, the wheel through runner.py.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from support.cpu_slots import THREADS_VARIABLE

RUNNER = Path(__file__).with_name("runner.py")


class RuntimeKind(StrEnum):
    WHEEL = "wheel"  # a fresh uv-environment Python process importing the bpy wheel
    BINARY = "binary"  # the Blender executable in background mode
    WINDOWED_BINARY = "windowed-binary"  # the Blender executable with a window, its input only simulated events


@dataclass(frozen=True)
class Runtime:
    kind: RuntimeKind
    blender_executable: str | None = None  # the executable; set exactly for the binary runtimes

    def __post_init__(self) -> None:
        if (self.kind is RuntimeKind.WHEEL) != (self.blender_executable is None):
            raise ValueError(f"the Blender executable is required for, and only for, the binary runtimes: {self}")

    def command(self, *args: str) -> list[str]:
        """Command line that runs runner.py with `args`."""
        if self.blender_executable is None:
            return [sys.executable, str(RUNNER), *args]
        # A window ignores the real mouse and keyboard, so only the body's simulated events reach it.
        mode = ["-b"] if self.kind is RuntimeKind.BINARY else ["--enable-event-simulate"]
        # Limits both Blender's threads and OpenUSD's Work, which share one TBB.
        threads = os.environ.get(THREADS_VARIABLE)
        return [
            self.blender_executable,
            *mode,
            *(["--threads", threads] if threads else []),
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(RUNNER),
            "--",
            *args,
        ]


WHEEL = Runtime(RuntimeKind.WHEEL)


def run_isolated(
    runtime: Runtime, body: Path, function: str, tmp_path: Path, timeout: float = 300, **kwargs: Any
) -> Any:
    """Call `function(**kwargs)` from `body` in a fresh `runtime` process and return its value.

    Fails the test with the process output if the body raises, or the process
    exits without writing a result or with a nonzero code.
    """
    # Short names: Blender extracts an extension's wheels beneath its user resources, and Windows limits a path to 260
    # characters.
    run_dir = Path(tempfile.mkdtemp(dir=tmp_path))
    out = run_dir / "result.json"
    env = {**os.environ, "BLENDER_USER_RESOURCES": str(run_dir / "user")}
    cmd = runtime.command(str(body), function, str(out), json.dumps(kwargs))
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout, check=False)
    log = (proc.stdout + proc.stderr)[-4000:]
    if not out.exists():
        raise AssertionError(f"{runtime.kind} process exited with {proc.returncode} without a result:\n{log}")
    result = json.loads(out.read_text(encoding="utf-8"))
    if "error" in result:
        raise AssertionError(f"{body.name}:{function} raised in the {runtime.kind} process:\n{result['error']}")
    # The runner exits 0 after writing a result: anything else is a crash on the way out, such as in teardown.
    if proc.returncode != 0:
        raise AssertionError(f"{runtime.kind} process exited with {proc.returncode} after its result:\n{log}")
    return result["value"]
