"""support/cpu_slots.py: the CPU slots pytest sessions share, and the thread limits a test runs with.

The pool tests each make a pool of their own under tmp_path, so they never take the running session's slots.
Two SlotPool objects in one process hold separate open files, which `flock` and `LockFileEx` treat as separate
holders, as they do two processes.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from pxr import Work

from support import cpu_slots
from support.cpu_slots import MINIMUM_THREADS, THREADS_VARIABLE, SlotPool

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

TESTS = Path(__file__).resolve().parents[1]
WAIT_SECONDS = 10.0  # how long a test lets a waiting acquire take before it fails
STILL_WAITING_SECONDS = 0.1  # long enough that an acquire with a free slot would have returned


@pytest.fixture
def pools(tmp_path: Path) -> Iterator[Callable[[int], SlotPool]]:
    """Pools over one directory, as several workers would share; each is closed after the test."""
    made: list[SlotPool] = []

    def make(count: int) -> SlotPool:
        pool = SlotPool(tmp_path / "slots", count)
        made.append(pool)
        return pool

    yield make
    for pool in made:
        pool.close()


def _in_background(action: Callable[[], object]) -> threading.Thread:
    thread = threading.Thread(target=action, daemon=True)
    thread.start()
    return thread


def _until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while not condition():
        assert time.monotonic() < deadline, "the condition never held"
        time.sleep(0.001)


def test_a_test_takes_extra_slots_only_while_they_are_free(pools: Callable[[int], SlotPool]) -> None:
    first, second = pools(3), pools(3)
    assert first.acquire(2) == 2
    # One slot is left: the second takes it and doesn't wait for the two it would also use.
    assert second.acquire(3) == 1


def test_a_test_waits_for_a_slot_until_one_is_released(pools: Callable[[int], SlotPool]) -> None:
    holder, waiter = pools(2), pools(2)
    holder.acquire(2)
    waiting = _in_background(lambda: waiter.acquire(1))
    waiting.join(STILL_WAITING_SECONDS)
    assert waiting.is_alive()
    holder.release_after_test(more_tests=False)
    waiting.join(WAIT_SECONDS)
    assert not waiting.is_alive()
    assert waiter.held_count == 1


def test_a_worker_keeps_its_slot_between_tests_while_no_one_waits(pools: Callable[[int], SlotPool]) -> None:
    holder = pools(1)
    holder.acquire(1)
    time.sleep(cpu_slots.HOLD_SECONDS)
    holder.release_after_test(more_tests=True)
    assert holder.held_count == 1
    assert not holder.someone_waiting()


def test_a_worker_hands_its_slot_to_one_that_waits(pools: Callable[[int], SlotPool]) -> None:
    holder, waiter = pools(1), pools(1)
    holder.acquire(1)
    waiting = _in_background(lambda: waiter.acquire(1))
    _until(holder.someone_waiting)
    time.sleep(cpu_slots.HOLD_SECONDS)
    holder.release_after_test(more_tests=True)
    assert holder.held_count == 0
    waiting.join(WAIT_SECONDS)
    assert waiter.held_count == 1


def test_a_worker_releases_its_slot_when_no_test_follows(pools: Callable[[int], SlotPool]) -> None:
    holder, other = pools(1), pools(1)
    holder.acquire(1)
    holder.release_after_test(more_tests=False)
    assert holder.held_count == 0
    assert other.acquire(1) == 1


def test_extra_slots_are_released_after_every_test(pools: Callable[[int], SlotPool]) -> None:
    holder, other = pools(3), pools(3)
    assert holder.acquire(3) == 3
    holder.release_after_test(more_tests=True)
    assert holder.held_count == 1
    assert other.acquire(2) == 2


def test_a_minimum_waits_until_enough_slots_are_free(pools: Callable[[int], SlotPool]) -> None:
    holder, gatherer = pools(3), pools(3)
    holder.acquire(2)
    gathering = _in_background(lambda: gatherer.acquire(3, minimum=2))
    gathering.join(STILL_WAITING_SECONDS)
    assert gathering.is_alive()  # it holds the one free slot, and waits for a second
    holder.release_after_test(more_tests=False)
    gathering.join(WAIT_SECONDS)
    assert not gathering.is_alive()
    assert gatherer.held_count >= 2


def test_two_minimums_at_once_both_get_their_slots(pools: Callable[[int], SlotPool]) -> None:
    # Each gatherer needs both slots, so if each held one while waiting for the other's, neither would finish.
    first, second = pools(2), pools(2)
    results: list[int] = []

    def gather_then_release(pool: SlotPool) -> None:
        results.append(pool.acquire(2, minimum=2))
        pool.release_after_test(more_tests=False)

    threads = [_in_background(lambda pool=pool: gather_then_release(pool)) for pool in (first, second)]
    for thread in threads:
        thread.join(WAIT_SECONDS)
    assert results == [2, 2]


def test_a_crashed_worker_frees_its_slot(pools: Callable[[int], SlotPool], tmp_path: Path) -> None:
    holder_script = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from support.cpu_slots import SlotPool\n"
        "SlotPool(Path(sys.argv[1]), 1).acquire(1)\n"
        "print('held', flush=True)\n"
        "time.sleep(60)\n"
    )
    environment = {**os.environ, "PYTHONPATH": str(TESTS)}
    with subprocess.Popen(
        [sys.executable, "-c", holder_script, str(tmp_path / "slots")],
        env=environment,
        stdout=subprocess.PIPE,
        text=True,
    ) as holder:
        assert holder.stdout is not None
        assert holder.stdout.readline().strip() == "held"
        waiter = pools(1)
        waiting = _in_background(lambda: waiter.acquire(1))
        waiting.join(STILL_WAITING_SECONDS)
        assert waiting.is_alive()
        holder.kill()  # SIGKILL, or TerminateProcess on Windows: no cleanup runs, and the OS releases the lock
        holder.wait()
    waiting.join(WAIT_SECONDS)
    assert waiter.held_count == 1


def test_a_filesystem_that_cannot_lock_makes_no_pool(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def fail(descriptor: int, *, exclusive: bool, wait: bool) -> bool:
        raise OSError("locking is unsupported here")

    monkeypatch.setattr(cpu_slots, "_lock", fail)
    with pytest.raises(OSError, match="unsupported"):
        SlotPool(tmp_path / "slots", 2)


@pytest.mark.parametrize(("value", "expected"), [("0", None), ("3", 3), ("", cpu_slots.performance_core_count())])
def test_the_slot_count_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: int | None
) -> None:
    monkeypatch.setenv(cpu_slots.SLOTS_VARIABLE, value)
    assert cpu_slots.configured_slot_count() == expected


@pytest.mark.parametrize("value", ["two", "-1"])
def test_a_slot_count_that_is_not_a_count_is_an_error(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(cpu_slots.SLOTS_VARIABLE, value)
    with pytest.raises(pytest.UsageError):
        cpu_slots.configured_slot_count()


# These run under the session's own pool, and check the limits the hook set for them.

requires_pool = pytest.mark.skipif(
    os.environ.get(cpu_slots.SLOTS_VARIABLE, "").strip() == "0", reason="the pool is off"
)


@requires_pool
def test_an_unmarked_test_holds_one_slot_and_runs_two_threads(cpu_slot_count: int) -> None:
    assert cpu_slot_count == 1
    assert Work.GetConcurrencyLimit() == MINIMUM_THREADS
    assert os.environ[THREADS_VARIABLE] == str(MINIMUM_THREADS)


@requires_pool
@pytest.mark.cpu_slots(3)
def test_a_marked_test_runs_as_many_threads_as_its_slots(cpu_slot_count: int) -> None:
    # Other sessions may hold the rest, so it gets from one slot to the three it asks for.
    assert 1 <= cpu_slot_count <= 3
    assert Work.GetConcurrencyLimit() == max(MINIMUM_THREADS, cpu_slot_count)
    assert os.environ[THREADS_VARIABLE] == str(max(MINIMUM_THREADS, cpu_slot_count))
