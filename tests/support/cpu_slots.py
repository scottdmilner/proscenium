"""CPU slots that every pytest session on the machine shares, so sessions in several worktrees divide the cores.

The plan is docs/plans/test-cpu-slots.md. A test holds slots from its setup to its teardown, and runs with a
thread limit of the slots it holds, never below two: OpenUSD's Work in the worker, and `PROSCENIUM_TEST_THREADS`
for the subprocesses it starts. `-n auto` starts one worker per slot, so a session alone never waits for one.

A slot is a lock file, held with `flock`, or `LockFileEx` on Windows, whose locks the OS releases when their process
exits, so a crashed worker never leaves a slot taken. Where locking fails, the pool is unavailable, and each test
runs with the threads it asks for, never fewer than two, with no slots shared.
"""

from __future__ import annotations

import os
import platform
import random
import subprocess
import sys
import tempfile
import time
import warnings
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes
else:
    import fcntl

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from types import ModuleType

SLOTS_VARIABLE = "PROSCENIUM_TEST_SLOTS"  # the slot count; 0 turns the pool off
THREADS_VARIABLE = "PROSCENIUM_TEST_THREADS"  # a test's thread limit, which the isolated harness passes on
LIBRARY_THREAD_VARIABLES = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")
MINIMUM_THREADS = 2  # so every test runs its parallel code on more than one thread
POOL_DIRECTORY = Path(tempfile.gettempdir()) / "proscenium-pytest-slots"  # per user on macOS, the same in every shell

HOLD_SECONDS = 0.075  # while another session waits, a worker keeps its slot over fast tests for this long
HANDOFF_SECONDS = 0.01  # after releasing to a waiting session, a worker waits this long before taking a slot again
POLL_FIRST_SECONDS = 0.001  # a waiting worker polls this often at first,
POLL_LAST_SECONDS = 0.005  # backing off to this, which is shorter than the handoff, so a waiter takes the slot
# macOS's base priority for utility QoS. Below it is background QoS, which the probe measured on E cores only, many
# times slower. Utility itself, at which GitHub's macOS runners start jobs, still ran mostly on P cores.
UTILITY_PRIORITY = 20

SLOT_COUNT_KEY = pytest.StashKey[int]()
POOL_KEY = pytest.StashKey["SlotPool | None"]()
POOL_UNAVAILABLE_KEY = pytest.StashKey[bool]()  # locking failed, so tests run unshared


def performance_core_count() -> int:
    """The P cores on a processor with core types (Apple Silicon); otherwise the physical cores."""
    if platform.system() == "Darwin":
        try:
            if int(_sysctl("hw.nperflevels")) > 1:
                return int(_sysctl("hw.perflevel0.physicalcpu"))
        except (OSError, ValueError, subprocess.CalledProcessError):
            pass
    # As xdist's own -n auto counts, so a machine without core types, CI's runners among them, keeps its worker count.
    try:
        import psutil
    except ImportError:
        return os.cpu_count() or 1
    return psutil.cpu_count(logical=False) or os.cpu_count() or 1


def _sysctl(name: str) -> str:
    return subprocess.check_output(["sysctl", "-n", name], text=True)


def configured_slot_count() -> int | None:
    """The pool's slot count, or None when the pool is off."""
    value = os.environ.get(SLOTS_VARIABLE, "").strip()
    if not value:
        return performance_core_count()
    try:
        count = int(value)
    except ValueError:
        raise pytest.UsageError(f"{SLOTS_VARIABLE} must be a whole number, not {value!r}") from None
    if count < 0:
        raise pytest.UsageError(f"{SLOTS_VARIABLE} must be 0 or more, not {count}")
    return count or None


class SlotPool:
    """One process's handle on the shared slots: which it holds, and the lock files it holds them by."""

    directory: Path
    count: int
    _slot_files: list[int]  # a descriptor per slot, open for the process's life
    _waiting_file: int  # held shared by every worker waiting for a slot, so a holder can tell one waits
    _gather_file: int  # held by the one test at a time that waits for a minimum of slots
    _kept_slot: int | None  # the slot this process holds between tests
    _kept_since: float
    _extra_slots: list[int]
    _handoff_until: float

    def __init__(self, directory: Path, count: int) -> None:
        if count < 1:
            raise ValueError(f"a pool needs at least one slot, not {count}")
        directory.mkdir(parents=True, exist_ok=True)
        self.directory = directory
        self.count = count

        def open_lock(name: str) -> int:
            return os.open(directory / name, os.O_RDWR | os.O_CREAT, 0o600)

        self._slot_files = [open_lock(str(index)) for index in range(count)]
        self._waiting_file = open_lock("waiting")
        self._gather_file = open_lock("gather")
        self._kept_slot = None
        self._kept_since = 0.0
        self._extra_slots = []
        self._handoff_until = 0.0
        try:
            self.someone_waiting()  # raises OSError where the filesystem can't lock
        except OSError:
            self.close()
            raise

    @property
    def held_count(self) -> int:
        """The slots this process holds."""
        return (self._kept_slot is not None) + len(self._extra_slots)

    def acquire(self, wanted: int, minimum: int = 1) -> int:
        """Take slots for a test: one, waiting for it if it must, then up to `wanted` of the free ones.

        With a minimum above one, waits until it holds the minimum. Returns how many it holds.
        """
        wanted = max(1, min(wanted, self.count))
        minimum = max(1, min(minimum, wanted))
        if minimum > 1:
            self._gather(minimum)
        elif self._kept_slot is None:
            self._pause_for_handoff()
            self._kept_slot = self._wait_for(self._try_take)
            self._kept_since = time.monotonic()
        while self.held_count < wanted and (slot := self._try_take()) is not None:
            self._extra_slots.append(slot)
        return self.held_count

    def release_after_test(self, *, more_tests: bool) -> None:
        """Release the extra slots, and the kept one too if another worker waits or no test follows."""
        for slot in self._extra_slots:
            self._release_slot(slot)
        self._extra_slots.clear()
        if self._kept_slot is None:
            return
        held_seconds = time.monotonic() - self._kept_since
        if not more_tests or (held_seconds >= HOLD_SECONDS and self.someone_waiting()):
            self._release_slot(self._kept_slot)
            self._kept_slot = None
            if more_tests:
                self._handoff_until = time.monotonic() + HANDOFF_SECONDS

    def someone_waiting(self) -> bool:
        """Whether a worker of any session waits for a slot."""
        if not _lock(self._waiting_file, exclusive=True, wait=False):
            return True
        _unlock(self._waiting_file)
        return False

    def close(self) -> None:
        """Release every slot, by closing the files that hold them."""
        for descriptor in [*self._slot_files, self._waiting_file, self._gather_file]:
            os.close(descriptor)
        self._slot_files = []
        self._kept_slot = None
        self._extra_slots = []

    def _gather(self, minimum: int) -> None:
        # Holding no slot while waiting for the gather lock, and only one gatherer at a time, means no worker ever
        # holds slots while it waits for others another holds the same way, so taking slots can't deadlock.
        if self._kept_slot is not None:
            self._release_slot(self._kept_slot)
            self._kept_slot = None
        _lock(self._gather_file, exclusive=True, wait=True)
        try:
            self._kept_slot = self._wait_for(self._try_take)
            self._kept_since = time.monotonic()

            def take_toward_minimum() -> bool | None:
                while (slot := self._try_take()) is not None:
                    self._extra_slots.append(slot)
                    if self.held_count >= minimum:
                        return True
                return None

            if self.held_count < minimum:
                self._wait_for(take_toward_minimum)
        finally:
            _unlock(self._gather_file)

    def _try_take(self) -> int | None:
        held = {self._kept_slot, *self._extra_slots}
        # From a random start, so workers waiting at once don't all try the same slot first.
        start = random.randrange(self.count)
        for offset in range(self.count):
            slot = (start + offset) % self.count
            if slot not in held and _lock(self._slot_files[slot], exclusive=True, wait=False):
                return slot
        return None

    def _wait_for[T](self, attempt: Callable[[], T | None]) -> T:
        if (result := attempt()) is not None:
            return result
        _lock(self._waiting_file, exclusive=False, wait=True)
        try:
            delay = POLL_FIRST_SECONDS
            while (result := attempt()) is None:
                time.sleep(delay)
                delay = min(delay * 2, POLL_LAST_SECONDS)
            return result
        finally:
            _unlock(self._waiting_file)

    def _pause_for_handoff(self) -> None:
        if (remaining := self._handoff_until - time.monotonic()) > 0:
            time.sleep(remaining)

    def _release_slot(self, slot: int) -> None:
        _unlock(self._slot_files[slot])


# _lock locks a lock file, shared or exclusive. Without waiting, it returns False if another holder has it.
# _unlock releases what _lock took.
if sys.platform == "win32":
    _LOCKFILE_FAIL_IMMEDIATELY = 0x1
    _LOCKFILE_EXCLUSIVE_LOCK = 0x2
    _ERROR_LOCK_VIOLATION = 33

    class _Overlapped(ctypes.Structure):
        # OVERLAPPED, whose offset is the locked range's start: byte 0 of each lock file, which stays empty.
        _fields_ = [
            ("internal", ctypes.c_size_t),
            ("internal_high", ctypes.c_size_t),
            ("offset", wintypes.DWORD),
            ("offset_high", wintypes.DWORD),
            ("event", wintypes.HANDLE),
        ]

    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)

    def _lock(descriptor: int, *, exclusive: bool, wait: bool) -> bool:
        flags = (_LOCKFILE_EXCLUSIVE_LOCK if exclusive else 0) | (0 if wait else _LOCKFILE_FAIL_IMMEDIATELY)
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(descriptor))
        if _KERNEL32.LockFileEx(handle, flags, 0, 1, 0, ctypes.byref(_Overlapped())):
            return True
        if (error := ctypes.get_last_error()) == _ERROR_LOCK_VIOLATION and not wait:
            return False
        raise ctypes.WinError(error)

    def _unlock(descriptor: int) -> None:
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(descriptor))
        if not _KERNEL32.UnlockFileEx(handle, 0, 1, 0, ctypes.byref(_Overlapped())):
            raise ctypes.WinError(ctypes.get_last_error())

else:

    def _lock(descriptor: int, *, exclusive: bool, wait: bool) -> bool:
        try:
            fcntl.flock(descriptor, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            return False
        return True

    def _unlock(descriptor: int) -> None:
        fcntl.flock(descriptor, fcntl.LOCK_UN)


def _work_module() -> ModuleType | None:
    try:
        from pxr import Work
    except ImportError:
        return None
    return Work


@contextmanager
def thread_limits(threads: int) -> Generator[None]:
    """Run with `threads` as the limit of OpenUSD's Work here, and in the environment for subprocesses.

    Work's limit stays set after the block, until the next test sets its own, since nothing runs between tests.
    """
    names = (THREADS_VARIABLE, *LIBRARY_THREAD_VARIABLES)
    saved = {name: os.environ.get(name) for name in names}
    os.environ.update(dict.fromkeys(names, str(threads)))
    # Blender and USD share one TBB in the process, so Work's limit is Blender's too.
    work = _work_module()
    if work is not None and work.GetConcurrencyLimit() != threads:
        work.SetConcurrencyLimit(threads)
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _wanted_slots(item: pytest.Item, count: int) -> tuple[int, int]:
    """The slots a test's `cpu_slots` marker asks for, and its minimum."""
    marker = item.get_closest_marker("cpu_slots")
    if marker is None:
        return 1, 1
    wanted: Any = marker.args[0] if marker.args else 1
    minimum: Any = marker.kwargs.get("minimum", 1)
    if wanted == "all":
        wanted = count
    if not isinstance(wanted, int) or wanted < 1 or not isinstance(minimum, int) or not 1 <= minimum <= wanted:
        raise pytest.UsageError(
            f"{item.nodeid}: cpu_slots takes a count of at least 1 or 'all', and a minimum from 1 to the count"
        )
    return min(wanted, count), min(minimum, count)


def _warn_if_throttled(config: pytest.Config) -> None:
    if platform.system() != "Darwin":
        return
    try:
        priority = int(subprocess.check_output(["ps", "-o", "pri=", "-p", str(os.getpid())], text=True))
    except (OSError, ValueError, subprocess.CalledProcessError):
        return
    if priority < UTILITY_PRIORITY:
        config.issue_config_time_warning(
            pytest.PytestWarning(
                f"pytest runs at scheduling priority {priority}, at background QoS: macOS throttles it and keeps it"
                " on E cores, so the run will be many times slower. Was it started under `taskpolicy -b`, or by a"
                " tool that lowers its children's priority?"
            ),
            stacklevel=2,
        )


# Hooks, which the root conftest loads.


def pytest_configure(config: pytest.Config) -> None:
    """Find the slot count, and in the process that runs no tests, warn if macOS throttles the run."""
    count = configured_slot_count()
    config.stash[SLOT_COUNT_KEY] = count or 0
    config.stash[POOL_KEY] = None
    config.stash[POOL_UNAVAILABLE_KEY] = False
    if not hasattr(config, "workerinput"):  # the controller, or a run without xdist
        _warn_if_throttled(config)


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_auto_num_workers(config: pytest.Config) -> int | None:
    """`-n auto` starts one worker per slot, unless PYTEST_XDIST_AUTO_NUM_WORKERS says otherwise."""
    if os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS"):
        return None
    # xdist asks in pytest_cmdline_main, before pytest_configure stashes the count.
    return configured_slot_count()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None) -> Generator[None, object, object]:
    """Hold slots from the test's setup to its teardown, and run it with the thread limit they give."""
    count = item.config.stash.get(SLOT_COUNT_KEY, 0)
    if not count:
        return (yield)
    wanted, minimum = _wanted_slots(item, count)
    pool = _pool(item.config, count)
    # Without a pool, nothing is shared, so a test gets every slot it asks for.
    held = wanted if pool is None else pool.acquire(wanted, minimum)
    item.stash[SLOT_COUNT_KEY] = held
    try:
        with thread_limits(max(MINIMUM_THREADS, held)):
            return (yield)
    finally:
        if pool is not None:
            pool.release_after_test(more_tests=nextitem is not None)


def _pool(config: pytest.Config, count: int) -> SlotPool | None:
    """This process's pool, made on its first test; None if the slots' files can't be locked."""
    if (pool := config.stash[POOL_KEY]) is not None or config.stash[POOL_UNAVAILABLE_KEY]:
        return pool
    try:
        pool = config.stash[POOL_KEY] = SlotPool(POOL_DIRECTORY, count)
    except OSError as error:
        config.stash[POOL_UNAVAILABLE_KEY] = True
        warnings.warn(
            pytest.PytestWarning(
                f"CPU slots are unavailable, since {POOL_DIRECTORY} can't be locked ({error}). Tests still run with"
                f" their thread limits, but share no slots with other sessions."
            ),
            stacklevel=1,
        )
    return pool


def pytest_unconfigure(config: pytest.Config) -> None:
    """Release this process's slots."""
    pool = config.stash.get(POOL_KEY, None)
    if pool is not None:
        pool.close()
        config.stash[POOL_KEY] = None


@pytest.fixture
def cpu_slot_count(request: pytest.FixtureRequest) -> int:
    """The slots the test holds, to size its own work by; with the pool off, the slot count it would have."""
    return request.node.stash.get(SLOT_COUNT_KEY, None) or performance_core_count()
