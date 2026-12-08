"""tools/build/native_build.py: when a built module counts as current, and that a build compiles what changed."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

import native_build
from native_build import (
    SOURCE_HASHES,
    NativeModule,
    _build_inputs,
    _current_module,
    _touch_changed_sources,
    sync_module,
    tool,
)

DEMO_PROJECT = Path(__file__).parents[1] / "fixtures" / "native_build"

INPUTS = {"platform": "macos-arm64", "blender_tag": "v5.2.2", "sources_sha256": "abc"}


def _built(tmp_path: Path, record: dict[str, object] | None = None) -> tuple[NativeModule, Path]:
    """A module installed in its source directory, with a build record matching INPUTS and it unless given one."""
    module = NativeModule("_planner", tmp_path / "planner", tmp_path / "build")
    module.source_dir.mkdir()
    module.out_dir.mkdir()
    installed = module.source_dir / "_planner.cpython-313-darwin.so"
    installed.write_bytes(b"module")
    sha = hashlib.sha256(b"module").hexdigest()
    (module.out_dir / "build.json").write_text(
        json.dumps(record if record is not None else {**INPUTS, "module_sha256": sha})
    )
    return module, installed


def test_current_when_record_matches(tmp_path: Path) -> None:
    module, installed = _built(tmp_path)
    assert _current_module(module, INPUTS) == installed


@pytest.mark.parametrize("key", sorted(INPUTS))
def test_stale_when_an_input_changed(tmp_path: Path, key: str) -> None:
    module, _ = _built(tmp_path)
    assert _current_module(module, {**INPUTS, key: "changed"}) is None


def test_stale_when_module_changed_or_missing(tmp_path: Path) -> None:
    module, installed = _built(tmp_path)
    installed.write_bytes(b"another build")
    assert _current_module(module, INPUTS) is None
    installed.unlink()
    assert _current_module(module, INPUTS) is None


def test_stale_without_record(tmp_path: Path) -> None:
    module, _ = _built(tmp_path)
    (module.out_dir / "build.json").unlink()
    assert _current_module(module, INPUTS) is None


def test_sources_hash_covers_sources_only(tmp_path: Path) -> None:
    source_dir = tmp_path / "planner"
    source_dir.mkdir()
    (source_dir / "python_bindings.cpp").write_text("int a;")
    before = _build_inputs(source_dir)["sources_sha256"]
    (source_dir / "__init__.py").write_text("x = 1")
    assert _build_inputs(source_dir)["sources_sha256"] == before
    (source_dir / "python_bindings.cpp").write_text("int b;")
    assert _build_inputs(source_dir)["sources_sha256"] != before


# A time before anything a test writes, so a source set to it is older than every build output, as after a restore.
LONG_AGO = time.time() - 3600


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _configured(tmp_path: Path, sources: dict[str, str], built: dict[str, str] | None) -> NativeModule:
    """A module whose cmake_dir has been configured, its sources written LONG_AGO, and built's hashes recorded."""
    module = NativeModule("_demo", tmp_path / "demo", tmp_path / "build" / "demo")
    module.source_dir.mkdir()
    module.cmake_dir.mkdir(parents=True)
    (module.cmake_dir / "build.ninja").write_text("")
    for name, content in sources.items():
        (module.source_dir / name).write_text(content)
        os.utime(module.source_dir / name, (LONG_AGO, LONG_AGO))
    if built is not None:
        (module.cmake_dir / SOURCE_HASHES).write_text(json.dumps(built))
    return module


def _touched(module: NativeModule) -> set[str]:
    return {p.name for p in module.source_dir.iterdir() if p.stat().st_mtime > LONG_AGO + 1}


def _record(module: NativeModule) -> dict[str, str]:
    return json.loads((module.cmake_dir / SOURCE_HASHES).read_text(encoding="utf-8"))


def test_touches_sources_whose_content_changed(tmp_path: Path) -> None:
    sources = {"same.cpp": "same", "changed.cpp": "new", "added.h": "added"}
    module = _configured(tmp_path, sources, {"same.cpp": _sha("same"), "changed.cpp": _sha("old"), "gone.h": "x"})
    hashes = _touch_changed_sources(module)
    assert hashes == {name: _sha(content) for name, content in sources.items()}
    assert _touched(module) == {"changed.cpp", "added.h"}
    # Until a build succeeds, the record names only what the last build compiled from the same content.
    assert _record(module) == {"same.cpp": _sha("same")}


@pytest.mark.parametrize("record", [None, "not json"])
def test_touches_every_source_without_a_readable_record(tmp_path: Path, record: str | None) -> None:
    module = _configured(tmp_path, {"a.cpp": "a", "b.h": "b"}, None)
    if record is not None:
        (module.cmake_dir / SOURCE_HASHES).write_text(record)
    _touch_changed_sources(module)
    assert _touched(module) == {"a.cpp", "b.h"}
    assert _record(module) == {}


def test_touches_again_after_a_build_that_recorded_nothing(tmp_path: Path) -> None:
    module = _configured(tmp_path, {"a.cpp": "new", "b.cpp": "b"}, {"a.cpp": _sha("old"), "b.cpp": _sha("b")})
    _touch_changed_sources(module)
    # The build fails, so nothing records a.cpp's new hash; a.cpp goes back to the time it had.
    os.utime(module.source_dir / "a.cpp", (LONG_AGO, LONG_AGO))
    _touch_changed_sources(module)
    assert _touched(module) == {"a.cpp"}


def test_touches_nothing_before_a_first_build(tmp_path: Path) -> None:
    module = _configured(tmp_path, {"a.cpp": "a"}, {"a.cpp": _sha("old")})
    (module.cmake_dir / "build.ninja").unlink()
    _touch_changed_sources(module)
    assert _touched(module) == set()
    assert not (module.cmake_dir / SOURCE_HASHES).exists()


def test_sync_rebuilds_changed_sources_older_than_the_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """sync_module through the real build_module, with real CMake and Ninja, on the demo project in tmp_path.

    Only what build_module needs from Blender is replaced: configure, which would configure against Blender's
    headers, configures the demo, and the release, its dependency checkout, and the linkage audit are stubs.
    """
    module = NativeModule("_demo", tmp_path / "demo", tmp_path / "build" / "demo")
    shutil.copytree(DEMO_PROJECT, module.source_dir)

    def configure(module: NativeModule, usd_library: Path | None = None) -> list[str]:
        command = [tool("cmake"), "-S", str(module.source_dir), "-B", str(module.cmake_dir), "-G", "Ninja"]
        subprocess.run([*command, f"-DCMAKE_MAKE_PROGRAM={tool('ninja')}"], check=True)
        return command

    monkeypatch.setattr(native_build, "configure", configure)
    monkeypatch.setattr(native_build, "release", lambda: {"tag": "v0", "commit": "0"})
    monkeypatch.setattr(native_build, "deps_dir", lambda key: tmp_path)
    monkeypatch.setattr(native_build, "_git", lambda cwd, *args: "0")
    for audit in ("_audit_macos", "_audit_linux", "_audit_windows"):
        monkeypatch.setattr(native_build, audit, lambda built: {})

    def write(part_a: str, part_b: str) -> None:
        for name, content in (("part_a.cpp", part_a), ("part_b.cpp", part_b)):
            (module.source_dir / name).write_text(content)
            os.utime(module.source_dir / name, (LONG_AGO, LONG_AGO))

    write("a1;", "b1;")
    assert sync_module(module).read_text() == "a1;b1;"
    part_b = module.cmake_dir / "part_b.o"
    part_b_built = part_b.stat().st_mtime_ns

    # Both sources stay older than the first build's outputs, and only part_a's content changes.
    write("a2;", "b1;")
    installed = sync_module(module)
    assert installed.read_text() == "a2;b1;"
    assert part_b.stat().st_mtime_ns == part_b_built  # the unchanged source didn't rebuild
    record = json.loads((module.out_dir / "build.json").read_text(encoding="utf-8"))
    assert record["sources_sha256"] == _build_inputs(module.source_dir)["sources_sha256"]
    assert record["module_sha256"] == hashlib.sha256(installed.read_bytes()).hexdigest()
