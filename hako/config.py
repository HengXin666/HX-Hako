"""Where the data lives: a git remote and one branch on it (~/.config/hako/config.json)

The data repo is the owner's private aggregate repo with one branch per app; hako only ever
reads and writes its own branch, in a temp clone that is deleted after every command
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BRANCH = "hako"


@dataclass(frozen=True)
class Remote:
    url: str | None
    branch: str = DEFAULT_BRANCH


def path() -> Path:
    return Path.home() / ".config/hako/config.json"


def load() -> Remote:
    """Config file, then HAKO_REMOTE / HAKO_BRANCH on top"""
    raw: dict = {}
    if path().is_file():
        raw = json.loads(path().read_text(encoding="utf-8"))
    url = os.environ.get("HAKO_REMOTE") or raw.get("remote") or None
    branch = os.environ.get("HAKO_BRANCH") or raw.get("branch") or DEFAULT_BRANCH
    return Remote(url, branch)


def save(url: str, branch: str) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"remote": url, "branch": branch}, indent=2, ensure_ascii=False)
    p.write_text(body + "\n", encoding="utf-8")
