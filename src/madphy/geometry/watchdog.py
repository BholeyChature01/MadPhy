"""Run a kernel subprocess under a memory budget, so a large build cannot freeze the machine.

The child's memory (the larger of working set and private commit) is polled; the child is
killed as soon as it passes the budget, or when ``cancel`` is set.

shortcut: Windows-only memory reading (kernel32 via ctypes); add a /proc reader for Linux CI.
On other platforms the child runs unwatched. Only the direct child is measured, not its own
children; the PicoGK helper is a single process.
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

__all__ = ["WatchedRun", "physical_memory_gb", "run_watched"]

_GB = 2**30


@dataclass(frozen=True)
class WatchedRun:
    returncode: int
    peak_gb: float
    killed_for_memory: bool
    cancelled: bool
    wall_s: float
    stdout: str
    stderr: str


class _Counters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_uint32),
        ("PageFaultCount", ctypes.c_uint32),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


class _MemStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


def _k32() -> ctypes.WinDLL:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.K32GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_Counters),
        ctypes.c_uint32,
    ]
    k32.K32GetProcessMemoryInfo.restype = ctypes.c_int
    k32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(_MemStatus)]
    k32.GlobalMemoryStatusEx.restype = ctypes.c_int
    return k32


def physical_memory_gb() -> float:
    if sys.platform != "win32":
        import os

        return float(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) / _GB
    s = _MemStatus()
    s.dwLength = ctypes.sizeof(s)
    if not _k32().GlobalMemoryStatusEx(ctypes.byref(s)):
        raise OSError(ctypes.get_last_error(), "GlobalMemoryStatusEx failed")
    return float(s.ullTotalPhys) / _GB


def _counters(k32: ctypes.WinDLL, handle: int) -> _Counters | None:
    c = _Counters()
    c.cb = ctypes.sizeof(c)
    return c if k32.K32GetProcessMemoryInfo(handle, ctypes.byref(c), c.cb) else None


def run_watched(
    cmd: Sequence[str],
    *,
    budget_gb: float,
    on_line: Callable[[str], None] | None = None,
    cancel: threading.Event | None = None,
    poll_s: float = 0.5,
    cwd: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> WatchedRun:
    """Run ``cmd``, streaming its stderr lines to ``on_line``, and kill it past ``budget_gb``."""
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        list(cmd), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=cwd, env=env
    )
    err: list[str] = []
    out: list[str] = []

    def pump_err() -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            err.append(line.rstrip("\n"))
            if on_line is not None:
                on_line(err[-1])

    def pump_out() -> None:
        assert proc.stdout is not None
        out.append(proc.stdout.read())

    pumps = [threading.Thread(target=f, daemon=True) for f in (pump_err, pump_out)]
    for t in pumps:
        t.start()

    k32 = _k32() if sys.platform == "win32" else None
    # PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ
    handle = k32.OpenProcess(0x1000 | 0x0010, 0, proc.pid) if k32 else None
    peak = 0.0
    killed = cancelled = False
    try:
        while proc.poll() is None:
            c = _counters(k32, handle) if k32 and handle else None
            if c is not None:
                peak = max(peak, c.WorkingSetSize / _GB, c.PagefileUsage / _GB)
                if peak > budget_gb:
                    killed = True
                    proc.kill()
                    break
            if cancel is not None and cancel.wait(poll_s):
                cancelled = True
                proc.kill()
                break
            if cancel is None:
                time.sleep(poll_s)
        proc.wait()
        c = _counters(k32, handle) if k32 and handle else None
        if c is not None:  # the handle keeps the exited process's counters readable
            peak = max(peak, c.PeakWorkingSetSize / _GB, c.PeakPagefileUsage / _GB)
    finally:
        if k32 and handle:
            k32.CloseHandle(handle)
    for t in pumps:
        t.join(timeout=10)
    return WatchedRun(
        returncode=proc.returncode,
        peak_gb=peak,
        killed_for_memory=killed,
        cancelled=cancelled,
        wall_s=time.perf_counter() - t0,
        stdout="".join(out),
        stderr="\n".join(err),
    )
