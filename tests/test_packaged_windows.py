"""Exercise the published CLI with only its bundled shell on PATH."""
import json
import os
from pathlib import Path
import subprocess

import pytest

from fakes import FakeResponses, call, say


@pytest.mark.skipif(
    os.name != "nt" or not os.environ.get("FREEHAND_WINDOWS_BUNDLE"),
    reason="set FREEHAND_WINDOWS_BUNDLE to an unpacked Windows desktop build",
)
def test_frozen_cli_uses_bundled_bash(tmp_path):
    resources = Path(os.environ["FREEHAND_WINDOWS_BUNDLE"]).resolve(strict=True) / "resources"
    git = resources / "git"
    cli = resources / "freehand" / "freehand.exe"
    state = tmp_path / "Freehand state"
    state.mkdir()
    workspace = tmp_path / "Espacio de prueba ñ"
    workspace.mkdir()
    system = Path(os.environ["SystemRoot"])
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in ("PATH", "FREEHAND_BASH", "FREEHAND_GIT")}
    env.update(FREEHAND_HOME=str(state),
               PATH=os.pathsep.join(map(str, (git / "cmd", git / "usr" / "bin",
                                             system / "System32", system))))
    fake = FakeResponses([[call("bash", 1, command="printf '%s' Freehand > result.txt && cat result.txt")],
                          [say("Windows test passed")]])
    try:
        (state / "config.json").write_text(json.dumps({
            "provider": "openai-responses", "api_base": fake.url, "auth": "none", "model": "fake",
        }), encoding="utf-8")
        result = subprocess.run([str(cli), "-p", "Use the bundled Bash to create a test file."],
                                cwd=workspace, env=env, encoding="utf-8", capture_output=True, timeout=30)
        assert result.returncode == 0, result.stderr
        assert "Windows test passed" in result.stdout
        assert (workspace / "result.txt").read_text(encoding="utf-8") == "Freehand"
        assert len(fake.requests) == 2
        assert any(item.get("type") == "function_call_output" and "Freehand" in item["output"]
                   for item in fake.requests[1]["input"])
    finally:
        fake.close()
