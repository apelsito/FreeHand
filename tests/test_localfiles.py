"""Session locking across the native CLI and desktop server processes."""
from __future__ import annotations

import subprocess
import sys

import pytest

from freehand import session
from freehand.runtime.localfiles import lock_file, session_lock_path


def test_session_lock_is_visible_across_processes_and_allows_trash_after_release():
    folder = session.create(None, interactive=True)
    lock = session_lock_path(folder)
    lock.parent.mkdir(exist_ok=True)
    probe = "from pathlib import Path; import sys; from freehand.runtime.localfiles import session_locked; " \
            "sys.exit(1 if session_locked(Path(sys.argv[1])) else 0)"

    def probe_session_lock() -> int:
        return subprocess.run([sys.executable, "-c", probe, str(folder)], timeout=15).returncode

    with lock.open("a+b") as stream, lock_file(stream):
        assert probe_session_lock() == 1
        with pytest.raises(RuntimeError, match="the model is working"):
            session.trash(folder)
    assert probe_session_lock() == 0
    assert session.trash(folder).is_dir()
