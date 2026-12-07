"""ConPTY adapter for the person's Windows PowerShell terminal."""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import _winapi
from winpty import PTY, Backend, WinptyError


PROCESS_TERMINATE = 0x0001  # Win32 process access right, not exposed by _winapi.


class WindowsPty:
    def __init__(self, cwd: Path) -> None:
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._exit_code: int | None = None
        shell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        try:
            pty = PTY(100, 30, backend=Backend.ConPTY)
            if not pty.spawn(str(shell), cmdline=" -NoLogo -NoProfile", cwd=str(cwd)):
                raise ValueError("Could not start Windows PowerShell in the integrated terminal.")
        except WinptyError as exc:
            raise ValueError(f"Could not start the Windows terminal: {exc}") from exc
        self._pty: PTY | None = pty

    def poll(self) -> int | None:
        with self._lock:
            if self._pty is None:
                return self._exit_code
            return self._pty.get_exitstatus()

    def chunks(self) -> Iterator[str]:
        tail_deadline = None
        try:
            while not self._closed.is_set():
                with self._lock:
                    if self._pty is None:
                        break
                    text = self._pty.read(blocking=False)
                    exited = not self._pty.isalive()
                if text:
                    yield text
                    tail_deadline = None
                    continue
                if exited:
                    # The ConPTY reader can still have output in flight after the shell exits.
                    now = time.monotonic()
                    if tail_deadline is None:
                        tail_deadline = now + 0.2
                    elif now >= tail_deadline:
                        break
                self._closed.wait(0.03)
        except WinptyError:
            pass  # ConPTY reports EOF as native error.
        finally:
            self.close()

    def write(self, text: str, size: int) -> None:
        with self._lock:
            pty = self._pty
        if pty is None:
            raise ValueError("This terminal has closed.")
        try:
            written = pty.write(text)
        except WinptyError as exc:
            if not pty.isalive():
                raise ValueError("This terminal has closed.") from exc
            raise ValueError("Terminal input is blocked; only part of the paste may have been accepted.") from exc
        if written != size:
            raise ValueError("Terminal input is blocked; only part of the paste may have been accepted.")

    def resize(self, rows: int, cols: int) -> None:
        with self._lock:
            pty = self._pty
        if pty is not None and pty.isalive():
            try:
                pty.set_size(cols, rows)
            except WinptyError as exc:
                if pty.isalive():
                    raise ValueError("Could not resize the Windows terminal.") from exc

    def close(self) -> None:
        process = None
        with self._lock:
            pty = self._pty
            if pty is None:
                return
            code = pty.get_exitstatus()
            if code is None:
                try:
                    access = _winapi.SYNCHRONIZE | PROCESS_TERMINATE
                    process = _winapi.OpenProcess(access, False, pty.pid)
                except OSError:
                    pass  # The shell can exit before the handle is acquired.
            self._exit_code = 1 if code is None else code
            self._pty = None
            self._closed.set()
        # Releasing the last reference closes the pseudoconsole and its attached processes.
        del pty
        if process is not None:
            try:
                # Windows holds the working directory open until the shell actually exits.
                if _winapi.WaitForSingleObject(process, 2000) == _winapi.WAIT_TIMEOUT:
                    try:
                        _winapi.TerminateProcess(process, 1)
                    except PermissionError:
                        if _winapi.WaitForSingleObject(process, 0) != _winapi.WAIT_OBJECT_0:
                            raise
                    _winapi.WaitForSingleObject(process, 2000)
            finally:
                _winapi.CloseHandle(process)
