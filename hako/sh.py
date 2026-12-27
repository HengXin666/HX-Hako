"""Process helpers; tests patch these to fake pacman, code and friends"""

import shutil
import subprocess
from pathlib import Path


def which(name: str) -> str | None:
    return shutil.which(name)


def run(
    args: list[str], capture: bool = True, cwd: Path | None = None, timeout: float | None = None
) -> subprocess.CompletedProcess:
    """capture=False lets long installs stream to the terminal; a timeout comes back as rc 124"""
    try:
        return subprocess.run(args, capture_output=capture, text=True, cwd=cwd, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, stdout="", stderr="timeout")
    except OSError as e:
        return subprocess.CompletedProcess(args, 127, stdout="", stderr=str(e))


def shell(cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)
