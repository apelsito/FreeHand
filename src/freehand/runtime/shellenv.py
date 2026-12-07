"""The environment bash commands get (`shell_environment_policy`). Standard library only.

Freehand does not sandbox commands, so this is not a security boundary; it keeps API keys and tokens out of commands
for people who ask for that, so the model does not see them in a command's output by accident.
"""
from __future__ import annotations

import fnmatch
import os
import shutil
import signal
import subprocess
import weakref
from pathlib import Path
from typing import Any

CORE_ENV = {"HOME", "LANG", "LC_ALL", "LC_CTYPE", "LOGNAME", "PATH", "SHELL", "TERM", "TMPDIR", "USER", "TZ",
            "FREEHAND_HOME", "FREEHAND_SESSION"}
WINDOWS_CORE_ENV = {"COMSPEC", "HOMEDRIVE", "HOMEPATH", "PATHEXT", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE",
                    "USERNAME", "WINDIR"}
DEFAULT_ENV_EXCLUDES = ("*KEY*", "*SECRET*", "*TOKEN*")
# A redirected console executable still opens its own window when its Windows parent has no console.
BACKGROUND_SUBPROCESS = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def filter_env(env: dict[str, str], env_policy: dict[str, Any] | None = None) -> dict[str, str]:
    """Subprocess environment filtering according to `shell_environment_policy`.

    Defaults to inherit="all" with ignore_default_excludes=True so user workflows keep working out of the box;
    setting ignore_default_excludes=False drops variables matching *KEY*, *SECRET*, *TOKEN* (case-insensitive).
    """
    if not isinstance(env_policy, dict) or not env_policy:
        return dict(env)
    inherit = str(env_policy.get("inherit") or "all").lower()
    if inherit == "none":
        out: dict[str, str] = {}
    elif inherit == "core":
        core = CORE_ENV | WINDOWS_CORE_ENV if os.name == "nt" else CORE_ENV
        out = {k: v for k, v in env.items() if k in core}
    else:
        out = dict(env)
    ignore_defaults = env_policy.get("ignore_default_excludes", True)
    excludes = list(DEFAULT_ENV_EXCLUDES) if ignore_defaults is False else []
    excludes += [str(p) for p in (env_policy.get("exclude") or []) if isinstance(p, str)]
    if excludes:
        pats = [p.upper() for p in excludes]
        out = {k: v for k, v in out.items() if not any(fnmatch.fnmatchcase(k.upper(), p) for p in pats)}
    only = [str(p).upper() for p in (env_policy.get("include_only") or []) if isinstance(p, str)]
    if only:
        out = {k: v for k, v in out.items() if any(fnmatch.fnmatchcase(k.upper(), p) for p in only)}
    for k, v in (env_policy.get("set") or {}).items():
        if isinstance(k, str) and v is not None:
            out[k] = str(v)
    return out


def windows_bash() -> str | None:
    """Find Git Bash without mistaking the WindowsApps/System32 WSL aliases for a native shell."""
    dirs = [Path(p.strip('"')) for p in os.get_exec_path() if p.strip('"')]
    roots = [Path(os.environ[k]) / "Git" for k in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")
             if os.environ.get(k)]
    if os.environ.get("LocalAppData"):
        roots.append(Path(os.environ["LocalAppData"]) / "Programs" / "Git")
    dirs += [p.parent / "usr" / "bin" for p in dirs if p.name.lower() in {"bin", "cmd"}]
    dirs += [root / "usr" / "bin" for root in roots]
    for folder in dict.fromkeys(dirs):
        bash = folder / "bash.exe"
        if folder.is_absolute() and bash.is_file() and (folder / "msys-2.0.dll").is_file():
            return str(bash)
    return None


def bash_argv(command: str) -> list[str]:
    if os.name == "nt":
        shell = windows_bash()
        if shell is None:
            raise FileNotFoundError("Git Bash is required on Windows. Install Git for Windows or use Freehand Desktop.")
    else:
        shell = shutil.which("bash") or shutil.which("sh") or "bash"
    return [shell, "-lc", command]


def _assign_windows_job(proc: subprocess.Popen) -> None:
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    api.CreateJobObjectW.restype = wintypes.HANDLE
    api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    api.AssignProcessToJobObject.restype = wintypes.BOOL
    api.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    api.TerminateJobObject.restype = wintypes.BOOL
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    api.CloseHandle.restype = wintypes.BOOL
    job = api.CreateJobObjectW(None, None)
    if job is None:
        return
    # Popen retains the original Windows handle, avoiding PID reuse between launch and assignment.
    if not api.AssignProcessToJobObject(job, int(proc._handle)):
        api.CloseHandle(job)
        return
    proc._freehand_job = api, job
    weakref.finalize(proc, api.CloseHandle, job)


def start_process_group(argv: list[str], **kwargs: Any) -> subprocess.Popen:
    if os.name != "nt":
        return subprocess.Popen(argv, start_new_session=True, **kwargs)
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    proc = subprocess.Popen(argv, creationflags=flags, **kwargs)
    _assign_windows_job(proc)
    return proc


def kill_process_group(proc: subprocess.Popen) -> None:
    if os.name != "nt":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        return
    job = getattr(proc, "_freehand_job", None)
    if job is not None:
        api, handle = job
        if api.TerminateJobObject(handle, 1):
            return
    if proc.poll() is not None:
        return
    # An enclosing job may refuse assignment. Use the process tree while its root is still present.
    taskkill = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
    try:
        subprocess.run([str(taskkill), "/PID", str(proc.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if proc.poll() is None:
        proc.kill()
