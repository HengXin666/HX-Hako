"""hako setup-venv: a private venv with hx-git-db and the ~/.local/bin/hako wrapper

Arch marks the system Python externally managed, so pip --user is refused; the timer and the
wrapper run hako from its source tree with this venv's python. Stdlib only, since it runs
before hx-git-db is installed
"""

import os
import shlex
import sys
from pathlib import Path

from . import sh

SPEC = "hx-git-db>=0.2"
PIP_TIMEOUT = 600


def venv_dir() -> Path:
    return Path.home() / ".local/share/hako/venv"


def python() -> Path:
    return venv_dir() / "bin/python"


def wrapper() -> Path:
    return Path.home() / ".local/bin/hako"


def source_root() -> Path:
    return Path(__file__).resolve().parent.parent


def wrapper_text() -> str:
    root, py = shlex.quote(str(source_root())), shlex.quote(str(python()))
    return f'#!/bin/sh\nPYTHONPATH={root} exec {py} -m hako "$@"\n'


def setup() -> tuple[bool, list[str]]:
    """Create the venv, install hx-git-db (from $HAKO_GITDB_SRC when set) and write the wrapper"""
    lines: list[str] = []
    if not python().exists():
        p = sh.run([sys.executable, "-m", "venv", str(venv_dir())])
        if p.returncode:
            return False, [f"创建 venv {venv_dir()} 失败: {(p.stderr or '').strip()}"]
        lines.append(f"创建 venv {venv_dir()}")
    spec = os.environ.get("HAKO_GITDB_SRC") or SPEC
    pip = [str(python()), "-m", "pip", "install", "-q", "--disable-pip-version-check", spec]
    p = sh.run(pip, timeout=PIP_TIMEOUT)
    if p.returncode:
        return False, [*lines, f"pip install {spec} 失败: {(p.stderr or '').strip()}"]
    lines.append(f"venv 里装好 {spec}")
    w = wrapper()
    w.parent.mkdir(parents=True, exist_ok=True)
    w.write_text(wrapper_text(), encoding="utf-8")
    w.chmod(0o755)
    lines.append(f"写入 {w} (源码 {source_root()})")
    return True, lines
