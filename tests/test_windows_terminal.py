"""Exercise the Windows terminal against its real native pseudoconsole."""
from __future__ import annotations

import os
import re
import time

import pytest

from freehand.terminals import Terminal


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows ConPTY required")


def wait_until(check, what):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    pytest.fail(f"Timed out waiting for {what}")


def test_native_terminal_input_output_resize_and_exit(tmp_path):
    cwd = tmp_path / "with spaces"
    cwd.mkdir()
    term = Terminal(cwd, "session")
    try:
        assert term.read()["exit"] is None
        term.resize(41, 106)
        term.write("Write-Output ('caf' + 'é-' + $Host.UI.RawUI.WindowSize.Height)\r")
        wait_until(lambda: "café-41" in term.read()["output"], "Unicode output and new dimensions")
        term.write("exit 7\r")
        wait_until(lambda: term.read()["exit"] == 7, "PowerShell exit status")
    finally:
        term.close()


def test_native_terminal_interrupt_and_close(tmp_path):
    import _winapi

    term = Terminal(tmp_path, "session")
    handle = None
    try:
        term.write("Write-Output ('shell-' + $PID); Start-Sleep -Seconds 30\r")
        match = wait_until(lambda: re.search(r"shell-(\d+)", term.read()["output"]), "the sleeping shell")
        handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, int(match[1]))
        cursor = term.read()["cursor"]
        term.write("\x03")
        wait_until(lambda: "PS " in term.read(cursor)["output"], "the PowerShell prompt after Ctrl-C")
        term.write("Write-Output ('after-' + 'interrupt')\r")
        wait_until(lambda: "after-interrupt" in term.read()["output"], "output after Ctrl-C")
        term.close()
        assert _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_OBJECT_0
    finally:
        term.close()
        if handle is not None:
            _winapi.CloseHandle(handle)
