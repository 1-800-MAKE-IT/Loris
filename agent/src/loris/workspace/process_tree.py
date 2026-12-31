"""``ProcessTree``: a program and everything it starts, so that all of it can be killed.

Contract
--------
- ``START_OPTIONS``: the keyword arguments a program must be started with.
- ``class ProcessTree(process_identifier: int)``: made right after the program has started.
  - ``kill()``: ends the program and every process it started. Safe when they have ended.
  - ``close()``: releases the tree without killing: what still runs goes on.

How: on Windows a Job Object, which new processes join by themselves. Killing by parent
(``taskkill /T``) misses some, because Git Bash breaks the chain of parents. Elsewhere, the
program leads its own process group.

Limit: on Windows a process that the program starts in the instant before it joins the job
escapes. Bash needs far longer than that to start its first command.

This module does NOT start programs or read their output (``program_runner.py`` does).
"""

import contextlib
import ctypes
import os
import signal
import sys
from typing import Any, Final

START_OPTIONS: Final[dict[str, Any]] = (
    {} if sys.platform == "win32" else {"start_new_session": True}
)

if sys.platform == "win32":
    from ctypes import wintypes

    # The rights to put a process in a job and to end it.
    _PROCESS_SET_QUOTA_AND_TERMINATE = 0x0100 | 0x0001

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    class ProcessTree:
        """A program and what it starts, held in a Windows Job Object."""

        def __init__(self, process_identifier: int) -> None:
            self._job = _kernel32.CreateJobObjectW(None, None)
            process = _kernel32.OpenProcess(
                _PROCESS_SET_QUOTA_AND_TERMINATE, False, process_identifier
            )

            # A program that has already ended cannot be opened, and leaves nothing to kill.
            if process:
                _kernel32.AssignProcessToJobObject(self._job, process)
                _kernel32.CloseHandle(process)

        def kill(self) -> None:
            """End every process of the tree."""
            _kernel32.TerminateJobObject(self._job, 1)

        def close(self) -> None:
            """Release the job; its processes go on."""
            _kernel32.CloseHandle(self._job)

else:

    class ProcessTree:
        """A program and what it starts, held in a process group."""

        def __init__(self, process_identifier: int) -> None:
            self._group = process_identifier

        def kill(self) -> None:
            """End every process of the tree."""
            # Everything may have ended already.
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self._group, signal.SIGKILL)

        def close(self) -> None:
            """Do nothing: a process group holds no resource."""
