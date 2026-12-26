"""Process helpers; tests patch these to fake pacman, code and friends"""

import shutil
import subprocess


def which(name: str) -> str | None:
    return shutil.which(name)


def run(args: list[str], capture: bool = True) -> subprocess.CompletedProcess:
    # capture=False lets long installs stream to the terminal
    return subprocess.run(args, capture_output=capture, text=True)


def shell(cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)
