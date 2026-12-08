"""Probe: thread limits and P cores for the test harness's CPU slots (docs/plans/test-cpu-slots.md).

    uv run python tools/feasibility/probe_thread_limits.py

macOS only. Each case runs in a process of its own and reports how many threads did work: a thread counts
when it gained over 10 ms of CPU time during the workload. The workloads are the planner's capture, whose
`WorkParallelForN` pass is the parallel code the tests run, and a Subdivision Surface evaluation, which is
Blender's own TBB work.

Cases:
- wheel, in process: `Work.SetConcurrencyLimit` changed between workloads, as the harness would between tests.
- wheel, `PXR_WORK_THREAD_LIMIT` in the environment, as a subprocess the harness starts would inherit it.
- binary: no limit, `--threads 2`, and `PXR_WORK_THREAD_LIMIT=2`.
- QoS requests: each class requested on a thread, with the class and base priority it reads back, in a process
  started normally and under `taskpolicy -b`. No Blender loads.
- P cores: the share of CPU time spent on P cores, and the threads' base priorities, for a process started
  normally, with its main thread's QoS set before Blender loads, and under `taskpolicy -b`.
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parents[1]))  # tools/, for blender_paths
from blender_paths import find_blender  # noqa: E402

BUSY_SECONDS = 0.01  # a thread that gained more CPU time than this during a workload did work in it
QOS_CLASSES = {"user_interactive": 0x21, "user_initiated": 0x19, "default": 0x15, "utility": 0x11, "background": 0x09}

# rusage_info_v6 (sys/resource.h) up to ri_system_ptime, the CPU time spent on P cores.
_RUSAGE_FIELDS = (
    "user_time system_time pkg_idle_wkups interrupt_wkups pageins wired_size resident_size phys_footprint"
    " proc_start_abstime proc_exit_abstime child_user_time child_system_time child_pkg_idle_wkups"
    " child_interrupt_wkups child_pageins child_elapsed_abstime diskio_bytesread diskio_byteswritten"
    " cpu_time_qos_default cpu_time_qos_maintenance cpu_time_qos_background cpu_time_qos_utility"
    " cpu_time_qos_legacy cpu_time_qos_user_initiated cpu_time_qos_user_interactive billed_system_time"
    " serviced_system_time logical_writes lifetime_max_phys_footprint instructions cycles billed_energy"
    " serviced_energy interval_max_phys_footprint runnable_time flags user_ptime system_ptime"
).split()


class _RusageInfo(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16), *((name, ctypes.c_uint64) for name in _RUSAGE_FIELDS)] + [
        ("rest", ctypes.c_uint64 * 32)  # the fields after ri_system_ptime, unread
    ]


class _ThreadInfo(ctypes.Structure):
    # struct proc_threadinfo (sys/proc_info.h)
    _fields_ = [
        ("user_time", ctypes.c_uint64),
        ("system_time", ctypes.c_uint64),
        *((name, ctypes.c_int32) for name in "cpu_usage policy run_state flags sleep_time curpri priority".split()),
        ("maxpriority", ctypes.c_int32),
        ("name", ctypes.c_char * 64),
    ]


_LIBC = ctypes.CDLL(None)
_PROC_PIDLISTTHREADS = 6
_PROC_PIDTHREADINFO = 5
_RUSAGE_INFO_V6 = 6


def _rusage() -> _RusageInfo:
    usage = _RusageInfo()
    if _LIBC.proc_pid_rusage(os.getpid(), _RUSAGE_INFO_V6, ctypes.byref(usage)) != 0:
        raise OSError(ctypes.get_errno(), "proc_pid_rusage failed")
    return usage


def _thread_infos() -> list[_ThreadInfo]:
    """This process's threads, as proc_pidinfo reports them."""
    thread_ids = (ctypes.c_uint64 * 512)()
    count = _LIBC.proc_pidinfo(os.getpid(), _PROC_PIDLISTTHREADS, 0, thread_ids, ctypes.sizeof(thread_ids)) // 8
    infos = []
    for thread_id in thread_ids[:count]:
        info = _ThreadInfo()
        size = _LIBC.proc_pidinfo(
            os.getpid(), _PROC_PIDTHREADINFO, ctypes.c_uint64(thread_id), ctypes.byref(info), ctypes.sizeof(info)
        )
        if size == ctypes.sizeof(info):
            infos.append(info)
    return infos


def _base_priorities() -> dict[int, int]:
    """How many of this process's threads have each base scheduling priority."""
    return dict(sorted(Counter(info.priority for info in _thread_infos()).items()))


def _qos_requests() -> dict[str, Any]:
    """Each QoS class requested on this thread, then the class and base priority it reads back."""
    name = b"proscenium-qos-probe"  # how this thread is found among proc_pidinfo's
    _LIBC.pthread_setname_np(name)

    def own_priority() -> int:
        return next(info.priority for info in _thread_infos() if info.name == name)

    requests = {}
    for qos_name in ("utility", "default", "user_initiated", "user_interactive", "background"):
        status = _LIBC.pthread_set_qos_class_self_np(QOS_CLASSES[qos_name], 0)
        requests[qos_name] = {
            "status": status,
            "qos_read_back": hex(_LIBC.qos_class_self()),
            "base_priority": own_priority(),
        }
    _LIBC.pthread_set_qos_class_self_np(QOS_CLASSES["utility"], 0)
    started: dict[str, str] = {}
    thread = threading.Thread(target=lambda: started.update(qos=hex(_LIBC.qos_class_self())))
    thread.start()
    thread.join()
    unclamp = subprocess.run(["taskpolicy", "-B", "-p", str(os.getpid())], capture_output=True, check=False)
    return {
        "requests": requests,
        "new_thread_qos_after_utility": started["qos"],
        "taskpolicy_unbackground_self": {"returncode": unclamp.returncode, "base_priority_after": own_priority()},
    }


# Child: runs in the measured process.


def _workloads() -> dict[str, Callable[[], None]]:
    import bpy
    from pxr import Usd, UsdGeom

    from proscenium_sync import planner

    bpy.ops.mesh.primitive_grid_add(x_subdivisions=300, y_subdivisions=300)
    grid = bpy.context.active_object
    assert grid is not None
    subdivision = grid.modifiers.new("subdivision", "SUBSURF")
    assert isinstance(subdivision, bpy.types.SubsurfModifier)

    def subdivide() -> None:
        for levels in (2, 3):
            subdivision.levels = levels
            grid.update_tag()
            depsgraph = bpy.context.evaluated_depsgraph_get()
            depsgraph.update()
            mesh = grid.evaluated_get(depsgraph).data
            assert isinstance(mesh, bpy.types.Mesh)
            len(mesh.vertices)  # reads the result, so the evaluation runs

    stage = Usd.Stage.CreateInMemory()
    for index in range(20000):
        UsdGeom.Mesh.Define(stage, f"/World/Mesh{index}").CreatePointsAttr([(0, 0, 0), (1, 0, 0), (1, 1, 0)] * 100)

    def capture() -> None:
        # A fresh chain each time, since a chain's next capture shares the prims that didn't change.
        for _ in range(3):
            chain = planner.SceneIndexChain(stage)
            chain.capture(Usd.TimeCode(0))
            chain.release()

    return {"blender_subdivision": subdivide, "planner_capture": capture}


def _busy_threads(workload: Callable[[], None]) -> dict[str, Any]:
    import psutil

    process = psutil.Process()

    def cpu_seconds() -> dict[int, float]:
        return {thread.id: thread.user_time + thread.system_time for thread in process.threads()}  # ty: ignore[possibly-missing-attribute]  # psutil has it on macOS

    before = cpu_seconds()
    start = time.perf_counter()
    workload()
    wall_seconds = time.perf_counter() - start
    after = cpu_seconds()
    busy = sum(seconds - before.get(thread_id, 0.0) > BUSY_SECONDS for thread_id, seconds in after.items())
    return {"busy_threads": busy, "wall_seconds": round(wall_seconds, 2)}


def _child(case: str, argument: str) -> dict[str, Any]:
    if case == "qos":
        return _qos_requests()  # with no Blender loaded
    if case == "pcores" and argument in QOS_CLASSES:
        # Before Blender loads, so threads created from the main thread could inherit it.
        if _LIBC.pthread_set_qos_class_self_np(QOS_CLASSES[argument], 0) != 0:
            raise OSError("pthread_set_qos_class_self_np failed")
    import bpy
    from pxr import Work

    workloads = _workloads()
    if case == "limits":
        # Changed between workloads, as the harness changes it between tests.
        runs = []
        for limit in (1, 2, 8, 2, 1):
            Work.SetConcurrencyLimit(limit)
            runs.append({"work_limit": limit, **{name: _busy_threads(w) for name, w in workloads.items()}})
        return {"runs": runs}
    if case == "report":
        scene = bpy.context.scene
        assert scene is not None
        return {
            "work_limit": Work.GetConcurrencyLimit(),
            "render_threads": scene.render.threads,
            **{name: _busy_threads(w) for name, w in workloads.items()},
        }
    if case == "pcores":
        Work.SetConcurrencyLimit(int(argument) if argument.isdigit() else _performance_core_count())
        before = _rusage()
        result = _busy_threads(workloads["planner_capture"])
        after = _rusage()

        def delta(name: str) -> int:
            return getattr(after, name) - getattr(before, name)

        cpu = delta("user_time") + delta("system_time")
        return {
            **result,
            "main_thread_qos": hex(_LIBC.qos_class_self()),
            "p_core_share": round((delta("user_ptime") + delta("system_ptime")) / cpu, 2),
            "base_priorities": _base_priorities(),
        }
    raise ValueError(case)


# Parent: starts each case.


def _performance_core_count() -> int:
    return int(subprocess.check_output(["sysctl", "-n", "hw.perflevel0.physicalcpu"], text=True))


def _run(
    prefix: list[str], case: str, argument: str = "", env: dict[str, str] | None = None, timeout_seconds: float = 300
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="proscenium-user-") as user_dir:
        environment = {**os.environ, "BLENDER_USER_RESOURCES": user_dir, **(env or {})}
        try:
            proc = subprocess.run(
                [*prefix, "child", case, argument or "-"],
                cwd=ROOT,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            return {"error": f"timed out after {timeout_seconds:.0f} s"}
    lines = [line for line in proc.stdout.splitlines() if line.startswith("RESULT ")]
    if proc.returncode != 0 or not lines:
        return {"error": (proc.stdout + proc.stderr)[-2000:]}
    return {
        **json.loads(lines[-1].removeprefix("RESULT ")),
        "stderr_mentions_limit": "PXR_WORK_THREAD_LIMIT" in proc.stderr,
    }


def main() -> None:
    """Run every case and print the results as JSON."""
    if platform.system() != "Darwin":
        sys.exit("macOS only: the P-core and thread measurements use Darwin's APIs")
    wheel = [sys.executable, str(HERE)]
    results: dict[str, Any] = {
        "cores": {
            "logical": os.cpu_count(),
            "performance": _performance_core_count(),
            "efficiency": int(subprocess.check_output(["sysctl", "-n", "hw.perflevel1.physicalcpu"], text=True)),
        },
        "wheel_limits_in_process": _run(wheel, "limits"),
        "wheel_env_limit_2": _run(wheel, "report", env={"PXR_WORK_THREAD_LIMIT": "2"}),
    }
    blender = find_blender()
    if blender:
        # Blender's Python gets the uv environment's packages after its own, for the planner and psutil.
        script = [blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(HERE), "--"]
        site = sysconfig.get_paths()["purelib"]
        binary = {
            "default": _run([*script, site], "report"),
            "threads_2": _run([*script[:3], "--threads", "2", *script[3:], site], "report"),
            "env_limit_2": _run([*script, site], "report", env={"PXR_WORK_THREAD_LIMIT": "2"}),
        }
        results["binary"] = binary
    results["pcores"] = {
        "default": _run(wheel, "pcores"),
        **{f"main_qos_{name}": _run(wheel, "pcores", name) for name in ("user_initiated", "utility")},
        # Throttled: it finishes in under a minute on an idle machine, and can take far longer otherwise.
        "taskpolicy_background": _run(["taskpolicy", "-b", *wheel], "pcores", timeout_seconds=120),
        "logical_cores": _run(wheel, "pcores", str(os.cpu_count())),
    }
    results["qos_requests"] = {
        "started_normally": _run(wheel, "qos"),
        "taskpolicy_background": _run(["taskpolicy", "-b", *wheel], "qos"),
    }
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    arguments = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    if arguments[:1] == ["child"]:
        print("RESULT " + json.dumps(_child(arguments[1], arguments[2])), flush=True)
    elif len(arguments) == 4 and arguments[1] == "child":
        import site

        site.addsitedir(arguments[0])  # the uv environment's packages, in the Blender binary
        print("RESULT " + json.dumps(_child(arguments[2], arguments[3])), flush=True)
    else:
        main()
