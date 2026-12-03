"""The Windows side of the parser child's limits: a job object that caps its
memory and lets it start no other program."""

import ctypes
from ctypes import wintypes

_PROCESS_MEMORY = 0x100
_ACTIVE_PROCESS = 0x8
_EXTENDED_INFORMATION = 9


class _Basic(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _Extended(ctypes.Structure):
    _fields_ = [
        ("Basic", _Basic), ("IoInfo", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def limit_current_process(memory_bytes: int) -> bool:
    """True when the limits are in place. They cannot be lifted again."""

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]

    job = kernel.CreateJobObjectW(None, None)

    if not job:
        return False

    information = _Extended()
    information.Basic.LimitFlags = _PROCESS_MEMORY | _ACTIVE_PROCESS
    information.Basic.ActiveProcessLimit = 1
    information.ProcessMemoryLimit = memory_bytes

    # The handle is left open on purpose: it lives as long as this process
    return bool(
        kernel.SetInformationJobObject(job, _EXTENDED_INFORMATION, ctypes.byref(information),
                                       ctypes.sizeof(information))
        and kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())
    )
