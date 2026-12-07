"""Local file operations shared by the standalone runtime and Freehand."""
from __future__ import annotations

import contextlib
import errno
import os
import time
from pathlib import Path
from typing import IO, Iterator

if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class _Overlapped(ctypes.Structure):
        _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t),
                    ("Offset", wintypes.DWORD), ("OffsetHigh", wintypes.DWORD), ("hEvent", wintypes.HANDLE)]

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _lock = _kernel.LockFileEx
    _lock.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                      ctypes.POINTER(_Overlapped)]
    _lock.restype = wintypes.BOOL
    _unlock = _kernel.UnlockFileEx
    _unlock.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(_Overlapped)]
    _unlock.restype = wintypes.BOOL
else:
    import fcntl


@contextlib.contextmanager
def lock_file(stream: IO, *, shared: bool = False, blocking: bool = True) -> Iterator[None]:
    """Lock a separate lock file across processes. A failed nonblocking acquire raises BlockingIOError."""
    if os.name == "nt":
        handle = msvcrt.get_osfhandle(stream.fileno())
        offset = _Overlapped()
        flags = (0 if shared else 2) | (0 if blocking else 1)  # LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY
        if not _lock(handle, flags, 0, 1, 0, ctypes.byref(offset)):
            code = ctypes.get_last_error()
            if code == 33:                                  # ERROR_LOCK_VIOLATION
                raise BlockingIOError(errno.EAGAIN, "file lock is held")
            raise ctypes.WinError(code)
        try:
            yield
        finally:
            if not _unlock(handle, 0, 1, 0, ctypes.byref(offset)):
                raise ctypes.WinError(ctypes.get_last_error())
    else:
        flags = (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | (0 if blocking else fcntl.LOCK_NB)
        fcntl.flock(stream, flags)
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def session_lock_path(directory: Path) -> Path:
    # Windows cannot rename the session directory while a process has a lock file open inside it.
    if os.name == "nt":
        return directory.parent / ".session-locks" / f"{directory.name}.lock"
    return directory / ".state" / "session.lock"


def session_locked(directory: Path) -> bool:
    try:
        with session_lock_path(directory).open("rb") as stream:
            with lock_file(stream, shared=True, blocking=False):
                return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def replace_file(source: Path, target: Path) -> None:
    """Atomically replace a file, allowing a concurrent Windows reader to close its handle."""
    for attempt in range(6):
        try:
            os.replace(source, target)
            return
        except PermissionError as exc:
            if os.name != "nt" or getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 5:
                raise
            time.sleep(0.01 * (attempt + 1))
