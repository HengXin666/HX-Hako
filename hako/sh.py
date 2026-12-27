"""Process helpers; tests patch these to fake pacman, code and friends"""

import contextlib
import os
import shutil
import signal
import subprocess
import threading
from pathlib import Path

# Inside `with cancellable():` (capture's scan) captured children run in their own session with
# stdin closed, and kill_children() ends them, so a cancel does not wait for `code` to finish.
# Outside it nothing changes: restore's sudo and installers keep the terminal
_cancellable = False
_live: set[subprocess.Popen] = set()
_lock = threading.Lock()


@contextlib.contextmanager
def cancellable():
    global _cancellable
    old, _cancellable = _cancellable, True
    try:
        yield
    finally:
        _cancellable = old


def kill_children() -> None:
    with _lock:
        procs = list(_live)
    for p in procs:
        with contextlib.suppress(OSError):
            os.killpg(p.pid, signal.SIGKILL)


def which(name: str) -> str | None:
    return shutil.which(name)


def _captured(args, shell: bool, cwd: Path | None, timeout: float | None):
    if not _cancellable:
        return subprocess.run(
            args, shell=shell, capture_output=True, text=True, cwd=cwd, timeout=timeout
        )
    p = subprocess.Popen(
        args,
        shell=shell,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=cwd,
        start_new_session=True,
    )
    with _lock:
        _live.add(p)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        raise
    finally:
        with _lock:
            _live.discard(p)
    return subprocess.CompletedProcess(args, p.returncode, out, err)


def run(
    args: list[str], capture: bool = True, cwd: Path | None = None, timeout: float | None = None
) -> subprocess.CompletedProcess:
    """capture=False lets long installs stream to the terminal; a timeout comes back as rc 124"""
    try:
        if capture:
            return _captured(args, False, cwd, timeout)
        return subprocess.run(args, capture_output=False, text=True, cwd=cwd, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, stdout="", stderr="timeout")
    except OSError as e:
        return subprocess.CompletedProcess(args, 127, stdout="", stderr=str(e))


def shell(cmd: str) -> subprocess.CompletedProcess:
    return _captured(cmd, True, None, None)
