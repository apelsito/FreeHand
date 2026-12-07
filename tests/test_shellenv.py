"""Native Windows shell discovery, background launches and process-tree cleanup."""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

from freehand.runtime import shellenv


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows Bash integration")


def test_detached_workbench_does_not_create_a_console(tmp_path):
    probe = "import ctypes; check = ctypes.windll.kernel32.GetConsoleWindow; " \
            "check.restype = ctypes.c_void_p; print(bool(check()))"
    launcher = ("import sys; from pathlib import Path; from freehand.workbench import run; "
                f"print(run(Path.cwd(), [sys.executable, '-c', {probe!r}]), end='')")
    result = subprocess.run([sys.executable, "-c", launcher], cwd=tmp_path, capture_output=True, text=True,
                            creationflags=subprocess.DETACHED_PROCESS, timeout=15, check=True)
    assert result.stdout.strip() == "False"


def test_windows_bash_skips_wsl_alias_and_finds_relocatable_git(tmp_path, monkeypatch):
    aliases = tmp_path / "aliases"
    aliases.mkdir()
    (aliases / "bash.exe").touch()
    git = tmp_path / "Portable Git"
    bash = git / "usr" / "bin" / "bash.exe"
    bash.parent.mkdir(parents=True)
    bash.touch()
    (bash.parent / "msys-2.0.dll").touch()
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (aliases, git / "cmd"))))
    assert shellenv.windows_bash() == str(bash)


def test_native_bash_preserves_windows_paths_and_stops_child_after_bash_exits(tmp_path):
    if not shellenv.windows_bash():
        pytest.skip("Git for Windows not installed")
    cwd = tmp_path / "Espacio y música"
    cwd.mkdir()
    (cwd / "transcript.json").write_text("hello", encoding="utf-8")
    env = {**os.environ, "FREEHAND_SESSION": str(cwd)}
    cmd = """cat "$FREEHAND_SESSION/transcript.json" || exit
bash -c 'touch child-started; while test ! -f release; do sleep 0.1; done; touch child-survived' &
"""
    with shellenv.start_process_group(shellenv.bash_argv(cmd), cwd=cwd, env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE) as proc:
        try:
            deadline = time.monotonic() + 10
            while not (cwd / "child-started").exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            assert (cwd / "child-started").is_file()
            assert proc.wait(timeout=10) == 0
        finally:
            shellenv.kill_process_group(proc)
            (cwd / "release").touch()
        output, error = proc.communicate(timeout=10)
    assert output == b"hello", error.decode("utf-8", "replace")
    assert not (cwd / "child-survived").exists()
