"""Metadata cache of the data branch (~/.local/state/hako/history.json)

Written at the end of every session so status and history answer without the network.
It holds commit metadata only: sha, date, subject, host, tags and changed item ids, never contents
"""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from . import gitstore, state

if TYPE_CHECKING:
    from hx_git_db import DataBase

DEPTH = 200
_CHANGED = re.compile(r"^(?:files|commands)/([^/]+)/|^(?:links|blobs)/([^/]+)\.json$|^(packages)/")
GOOD = gitstore.TAG_NS + "good/"
SUSPECT = gitstore.TAG_NS + "suspect/"


def path() -> Path:
    return state.state_dir() / "history.json"


def changed_ids(paths: list[str]) -> list[str]:
    out = []
    for p in paths:
        m = _CHANGED.match(p)
        if m:
            out.append(next(g for g in m.groups() if g))
    return list(dict.fromkeys(out))


def _host(db: "DataBase", sha: str, subject: str) -> str:
    # The subject is "capture <host> <time>"; meta.json is a blob fetch in a partial clone
    parts = subject.split()
    if len(parts) > 2 and parts[0] == "capture":
        return parts[1]
    raw = db.read_at(sha, "meta.json")
    try:
        return (json.loads(raw).get("host") if raw else None) or ""
    except ValueError:
        return ""


def _newest_good(db: "DataBase") -> dict | None:
    good = db.tags(GOOD)
    if not good:
        return None
    info = gitstore.commit_info(db, good[0]) or {}
    fmt = "--format=%(creatordate:iso-strict)"
    date = db.git("for-each-ref", fmt, f"refs/tags/{good[0]}") or info.get("date")
    return {"tag": good[0], "sha": info.get("sha"), "date": date}


def build(db: "DataBase") -> dict:
    by_commit = db.tags_by_commit(gitstore.TAG_NS)
    commits = [
        {
            "sha": c.sha,
            "date": c.date,
            "subject": c.subject,
            "host": _host(db, c.sha, c.subject),
            "tags": by_commit.get(c.sha, []),
            "changed": changed_ids(c.files),
        }
        for c in db.log(DEPTH)
    ]
    return {
        "head": gitstore.commit_info(db, "HEAD"),
        "newest_good": _newest_good(db),
        "commits": commits,
    }


def refresh(db: "DataBase") -> dict:
    now = datetime.now(UTC).replace(microsecond=0).isoformat()
    body = {"remote": db.repo_url, "branch": db.branch, "refreshed_at": now, **build(db)}
    state.write_json(path(), body)
    return body


def load(url: str | None, branch: str) -> dict | None:
    """The cache when it belongs to this remote and branch"""
    p = path()
    if not p.is_file():
        return None
    try:
        body = json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return None
    return body if (body.get("remote"), body.get("branch")) == (url, branch) else None
