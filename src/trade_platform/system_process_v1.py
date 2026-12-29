"""What the system says about a process, on Linux, macOS and Windows: is it running, its memory, its processor time.

A figure the system does not give is 0, and :data:`MEASURES_V1` says which figures are real here.

On Windows ``os.kill(pid, 0)`` is not a probe: signal 0 is ``CTRL_C_EVENT`` there. Processes are asked through the Windows API.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Final

MEASURES_V1: Final = {
    "memory": sys.platform.startswith("linux") or sys.platform == "win32",
    "processor_time_of_workers": sys.platform != "win32",
}

_SYNCHRONIZE: Final = 0x00100000
_QUERY_LIMITED: Final = 0x1000
_STILL_RUNNING: Final = 0x102  # WAIT_TIMEOUT


def _kernel32() -> Any:
    import ctypes
    from ctypes import wintypes

    library = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined,unused-ignore]
    library.OpenProcess.restype = wintypes.HANDLE
    library.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    library.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    library.CloseHandle.argtypes = (wintypes.HANDLE,)
    return library


def _windows_alive(pid: int) -> bool:
    kernel = _kernel32()
    handle = kernel.OpenProcess(_SYNCHRONIZE | _QUERY_LIMITED, False, pid)
    if not handle:
        return False
    try:
        return bool(kernel.WaitForSingleObject(handle, 0) == _STILL_RUNNING)
    finally:
        kernel.CloseHandle(handle)


def alive_v1(pid: int) -> bool:
    if sys.platform == "win32":
        return _windows_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # a process that ended and was not collected yet still answers to signals
        return Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1][0] != "Z"
    except (OSError, IndexError):
        return True


def _windows_memory_mb(pids: list[int]) -> float:
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ("peak", "working", "a", "b", "c", "d", "pagefile", "peak_pagefile")]

    kernel = _kernel32()
    psapi = ctypes.WinDLL("psapi", use_last_error=True)  # type: ignore[attr-defined,unused-ignore]
    psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
    total = 0
    for pid in pids:
        handle = kernel.OpenProcess(_QUERY_LIMITED, False, pid)
        if handle:
            counters = Counters()
            counters.size = ctypes.sizeof(Counters)
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.size):
                total += counters.working
            kernel.CloseHandle(handle)
    return total / 1_048_576


def memory_mb_v1(children: list[int]) -> float:
    """Resident memory of this process and the named ones."""
    pids = [os.getpid(), *children]
    if sys.platform == "win32":
        return _windows_memory_mb(pids)
    pages = 0
    for pid in pids:
        try:
            pages += int(Path(f"/proc/{pid}/statm").read_text().split()[1])
        except (OSError, IndexError, ValueError):
            continue
    return pages * os.sysconf("SC_PAGE_SIZE") / 1_048_576 if pages else 0.0


def cpu_seconds_v1() -> float:
    """Processor time of this process and of the children that have ended."""
    used = os.times()
    return used.user + used.system + used.children_user + used.children_system


def outlive_parent_v1() -> None:
    """End this process when the one that started it is gone."""
    parent = os.getppid()

    def follow() -> None:
        while alive_v1(parent) if sys.platform == "win32" else os.getppid() == parent:
            time.sleep(1)
        os._exit(1)

    threading.Thread(target=follow, daemon=True).start()
