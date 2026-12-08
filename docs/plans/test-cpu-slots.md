# CPU slots shared by test sessions: plan

How pytest sessions in different worktrees share the machine's cores without slowing a session that runs alone. It changes only the test harness (`tests/conftest.py` and the helpers that start subprocesses), and adds no requirement.

## Problem

Each session runs `-n auto`, one xdist worker per core. Each worker loads bpy and USD, whose thread pools (TBB, through OpenUSD's Work, which the planner's `WorkParallelForN` reads use) start a thread per core. Two sessions run twice as many tests as there are cores, each test on a pool sized for the whole machine. Both sessions then run slower than they would one after the other.

## Goals

- **A session alone runs as it does without the pool.** No test waits for a slot. The only cost is the contention of the two-thread floor (below), and the check below measures the wall time.
- **Sessions running together share the cores.** Together they run no more tests at once than one session alone, and a session gets back the cores another frees when it ends, without restarting.
- **Tests that use threads are counted by the threads they use.** Each test runs with a thread limit that matches the share of cores it holds.
- **Every test runs with at least two threads,** so the planner's parallel reads always run in parallel, and tests cover their thread safety and the warnings they post on worker threads. With a limit of one, Work runs a parallel loop on the calling thread, and those paths would go untested. The second thread costs some contention, which is accepted.
- **Nothing to set up.** Every worktree's `uv run pytest -n auto` takes part. CI and benchmarks can turn the pool off.

## Design

### The pool

- **One CPU slot per performance core**, shared by every session of every worktree: lock files `$TMPDIR/proscenium-pytest-slots/0 … N-1`. `$TMPDIR` is per user on macOS and the same in every shell, so all worktrees find the same directory.
- **N is the P-core count** on a processor with performance and efficiency cores: `hw.perflevel0.physicalcpu` on Apple Silicon (8 of this M1 Max's 10 cores). Tests are throughput work, and an E core does less of it, so a slot on one would run its test slower than the rest. Where the processor reports no core types, N is the physical-core count, as xdist's own `-n auto` counts it (`psutil.cpu_count(logical=False)`), so such machines, CI's runners among them, keep their worker count. `PROSCENIUM_TEST_SLOTS` overrides N. The E cores are left to the system, the editor, and the lock polling.
- **`-n auto` starts one worker per slot.** A `pytest_xdist_auto_num_workers` hook returns N, so a session alone never has a worker waiting for a slot. An explicit `-n`, or `PYTEST_XDIST_AUTO_NUM_WORKERS`, still wins.
- **A slot is held by locking its file:** `fcntl.flock` on macOS and Linux, and `LockFileEx` through ctypes on Windows. Both have shared and exclusive locks and a way not to wait, and the OS releases a process's locks when it exits. So a crashed or interrupted worker never leaves a slot taken. Windows documents that this release can be delayed.
- **Where locking fails,** such as on a filesystem without locks, the pool is unavailable. The session warns once, and each test runs with the threads it asks for, never fewer than two, sharing no slots.
- **Each worker opens the slot files once** and keeps them open, so taking a slot is one non-blocking `flock` call. It tries the slot it held last first.
- **`PROSCENIUM_TEST_SLOTS=0` turns the pool off.** Tests then run as they do without it, with no thread limits.

### When a test takes a slot

- **Per test.** A hook wrapper on `pytest_runtest_protocol` takes the slot before the test's setup and releases it after teardown. Every fixture's setup and teardown, and every subprocess the test starts, run under the slot. An autouse fixture would miss fixtures that set up before it or tear down after it.
- **Session- and module-scoped fixtures** set up in their first test and tear down in their last, so their cost counts under those tests' slots.
- **A worker keeps its slot for its next test while no one waits.** A worker waiting for a slot holds a shared lock on `waiting` in the pool's directory, so a holder can see that one waits. A holder then releases its slot after a test once it has held the slot for 75 ms. Fast tests, such as most of `bpy_free/`, share one hold, and slow ones, such as the `isolated/` tests, release after each test. With no one waiting, as in a session alone, a worker never releases its slot between tests. It also releases its slot when no test follows.
- **Handing the slot over.** A worker that released its slot to a waiter waits 10 ms before taking a slot again, so the waiter gets it.
- **Waiting.** When every slot is taken, a worker polls, starting at 1 ms and backing off to 5 ms, shorter than the handoff. Sessions get roughly equal shares rather than strict turns.

### Tests that use threads

- **A marker declares the threads a test can use:** `@pytest.mark.cpu_slots(4)`, or `cpu_slots("all")` for the pool size. A test without it takes one slot.
- **Extra slots are taken when free.** A test always takes its one slot, waiting for it if it must, then takes up to its declared count from whatever slots are free at that moment, without waiting. Its thread limit is the number it holds, but never less than two ([below](#thread-limits-that-follow-the-slots)). A test alone gets every thread it declares. Under load it gets fewer, down to two threads on one slot, and the machine stays fully used. Nothing ever holds slots while waiting for more, so taking slots can't deadlock, and a test that declares many slots can't be starved of them.
- **A test that needs a minimum,** such as one that checks behavior under concurrency, declares `cpu_slots(4, minimum=2)`. It waits until it holds the minimum. One lock file, `gather` in the pool's directory, lets only one test at a time hold slots while waiting for more. A test releases its own slot before it waits for that lock. So no test holds slots while it waits for another's, which prevents deadlock. Other tests release their slots as they finish, so the waiting test gets its minimum.
- **The test can read how many slots it holds** from the `cpu_slot_count` fixture, to size its own work or pass to a tool it runs.

### Thread limits that follow the slots

For each test, the hook sets a thread limit of k = max(2, slots held). It restores the environment after the test. Work's limit stays set until the next test sets its own, since nothing runs between tests. The floor of two keeps every test's parallel code running on more than one thread. A test on one slot then runs two threads on one core's share. That costs some contention, and it is accepted so that threading is always tested.

- **In the worker's own process:** `pxr.Work.SetConcurrencyLimit(k)`. Blender and USD share one TBB there, so this limits both the planner's parallel reads and Blender's own work. The limit must be set before the test's setup, since fixtures read stages too.
- **For the subprocesses the test starts,** through the environment, which the worker sets for the test and restores afterwards: `PROSCENIUM_TEST_THREADS=k`, and `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, and `MKL_NUM_THREADS` set to k. The isolated layer's harness applies it:
  - **The binary runtimes:** `Runtime.command` adds `--threads k`, which limits both Blender and Work in the binary.
  - **The wheel runtime:** `runner.py` calls `Work.SetConcurrencyLimit(k)` before it imports the body.
- **`PXR_WORK_THREAD_LIMIT` isn't set.** It limits both in either runtime too, but USD then prints a banner on every subprocess's stderr, which lands in every failure log. Other subprocesses a test starts directly, outside the harness, run with no USD limit. Those that load USD are few and short.
- A worker runs one test at a time, so changing its environment per test doesn't affect another test.
- **When the pool is off,** no limit is set, as now.

A test without the marker runs with a limit of two threads. A session alone with every worker busy then runs up to twice as many threads as there are cores. That costs some contention, but far less than a thread pool per core in every worker. Near the end of a run, when only a few tests are left, an unmarked test that reads in parallel uses only two of the idle cores. The check below measures both costs, and the tests it shows are worth marking get `cpu_slots`.

### Keeping tests on P cores

macOS has no thread affinity: the scheduler picks the core, guided by each thread's QoS class. The harness can't place threads, only avoid being demoted.

The [probe's results](../feasibility/runtime-record.md#thread-limits-and-p-cores-test-harness) are in the runtime record.

- **Threads at the default QoS already run mostly on P cores:** 92% of the CPU time, with 8 threads working.
- **A session started at background QoS is throttled.** This is a session started under `taskpolicy -b`, or by a tool that lowers its children's priority. Its threads run at base priority 4, and a request for any class can't raise them, nor can `taskpolicy -B` on the process itself. In the probe, such a process was still building its stage after 7.5 minutes. The same process started normally finishes in under 20 s. So at session start, the harness reads the main thread's base priority. When it is below 20, utility QoS's, it warns that the run will be many times slower, and asks how it was started. Utility itself doesn't warn: with the main thread at utility QoS, the probe's run still spent 88% of its CPU time on P cores, and GitHub's macOS runners start jobs at it.
- **Raising QoS isn't done.**
  - A request for `USER_INITIATED` or `USER_INTERACTIVE` leaves a thread at base priority 31, at least in a process started from Claude Code.
  - A new thread doesn't inherit its creator's class.
  - TBB's worker threads, which do the tests' parallel work, stay at 31 whatever the main thread requests.
- **On Linux,** where hybrid processors list their P cores (`/sys/devices/cpu_core/cpus` on Intel), each worker could restrict itself to them with `os.sched_setaffinity`, which its threads and subprocesses inherit. This isn't probed, and is left until the tests run on such a machine.
- **On Windows,** none of these is probed. Each is left until the pool has run on Windows CI:
  - **Counting P cores:** `GetLogicalProcessorInformationEx` reports each core's `EfficiencyClass`, so the slot count could be the P-core count.
  - **Affinity:** CPU sets (`SetProcessDefaultCpuSets`) could keep workers on P cores.
  - **Throttling:** a process can opt out of EcoQoS throttling with `SetProcessInformation(ProcessPowerThrottling)`.

## Probed

`tools/feasibility/probe_thread_limits.py` checked these on this M1 Max, and the [runtime record](../feasibility/runtime-record.md#thread-limits-and-p-cores-test-harness) has its results:

- **`Work.SetConcurrencyLimit` takes effect when changed between tests,** in both directions.
- **It also limits Blender's own TBB work** in the same process.
- **A limit of one runs the planner's parallel pass on one thread, and a limit of two on two.**
- **The binary's `--threads k` limits both Blender and Work.**
- **`PXR_WORK_THREAD_LIMIT` limits both too, in either runtime,** but prints a banner on stderr.
- **The QoS results** above.

## Measured

**The cost to a session alone:** wall time of `uv run pytest -n auto`, the full suite, with the pool on and off, three runs each, alternating, on the M1 Max (2026-12-07). The pool was on with 8 workers, and off (`PROSCENIUM_TEST_SLOTS=0`) with 10.

| Pool | Runs | Mean |
|---|---|---|
| On | 107.4 s, 102.0 s, 104.5 s | 104.6 s |
| Off | 110.4 s, 102.4 s, 100.8 s | 104.5 s |

The difference is 0.1 s, well within the 5–10 s spread between runs with the same setting. So the pool's cost, the two-thread floor's included, isn't measurable at three runs each, and no test needs `cpu_slots` for it. A single run would vary that much, so the result holds only at this precision.

**Crash recovery:** `test_a_crashed_worker_frees_its_slot` kills a process that holds a slot, and another pool then takes that slot.

## To measure

- **Two sessions together:** two worktrees' full runs started at once, against the same two runs back to back. The goal is that together they take no longer than back to back.
- **On Windows CI:** that the pool's tests pass with `LockFileEx`, which has run only under ty's Windows check.

## Files

- `tests/support/cpu_slots.py`: the pytest plugin, which `tests/conftest.py` loads.
- `tests/bpy_free/test_cpu_slots.py`: the pool's behavior, on pools of its own, and the limits under the session's.
- `.env.example`: `PROSCENIUM_TEST_SLOTS`.
- `tests/isolated/harness.py` and `tests/isolated/runner.py`: read `PROSCENIUM_TEST_THREADS`, for `--threads` and `Work.SetConcurrencyLimit`.
- `pyproject.toml`: registers the `cpu_slots` marker.
- [tests/README.md](../../tests/README.md): how the pool works, the marker, and `PROSCENIUM_TEST_SLOTS`.
