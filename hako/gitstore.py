"""The data branch through HX-Git-DB: every command works in a temp partial clone"""

import contextlib
import logging
import os
import subprocess
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hx_git_db import DataBase

TAG_NS = "hako/"
# The library's retry log would land on stderr; what matters comes back as warnings or errors
logging.getLogger("hx-git-db").addHandler(logging.NullHandler())


class GitError(RuntimeError):
    pass


def _runtime_dir() -> str | None:
    base = os.environ.get("XDG_RUNTIME_DIR")
    return base if base and os.path.isdir(base) else None


def temp_dir(prefix: str = "hako-") -> Path:
    """Private dir (mkdtemp makes it 700) under $XDG_RUNTIME_DIR when that exists"""
    return Path(tempfile.mkdtemp(prefix=prefix, dir=_runtime_dir()))


def _identity() -> tuple[str, str]:
    # The user's git identity; a fixed one on a fresh machine without git config
    def get(key: str) -> str:
        p = subprocess.run(["git", "config", "--get", key], capture_output=True, text=True)
        return p.stdout.strip()

    email = get("user.email")
    return (get("user.name") or "hako", email) if email else ("hako", "hako@localhost")


def dirty(db: "DataBase", ignore: tuple[str, ...] = ()) -> bool:
    spec = [".", *(f":(exclude){p}" for p in ignore)]
    return bool(db.git("status", "--porcelain", "--", *spec))


def commit_info(db: "DataBase", rev: str) -> dict | None:
    """sha, ISO committer date with offset, subject; None when rev does not exist"""
    found = db.log(1, rev=rev)
    if not found:
        return None
    return {"sha": found[0].sha, "date": found[0].date, "subject": found[0].subject}


@dataclass
class Session:
    """One temp clone; warnings are the library's plus hako's own"""

    db: "DataBase"
    notes: list[str] = field(default_factory=list)

    @property
    def path(self) -> Path:
        return Path(self.db.repo_dir)

    @property
    def warnings(self) -> list[str]:
        return self.db.warnings + self.notes

    def final(self, sha: str | None) -> str | None:
        """The pushed sha of a commit made in this session (a retry rebases it)"""
        return self.db.final_sha(sha)


@contextlib.contextmanager
def session(
    url: str | None, branch: str, write: bool = False, create: bool = False
) -> Iterator[Session]:
    """Clone the branch into a temp dir; on clean exit push (when write) and refresh the cache

    The temp dir is always deleted, also when the body raises; nothing is pushed then.
    Only hako/ tags are fetched and pushed; other apps on the aggregate repo keep theirs
    """
    if not url:
        raise GitError("还没有配置数据仓库, 先运行 hako init <仓库地址>")
    try:
        from hx_git_db import BranchNotFoundError, make_database
    except ImportError:  # the system python before setup-venv, e.g. the first boot
        raise GitError("缺少 hx-git-db, 先运行 python3 -m hako setup-venv") from None
    name, email = _identity()
    db = make_database(
        url,
        branch,
        partial=True,
        tag_prefix=TAG_NS,
        create=create,
        prefer_local=True,  # where both sides changed a hunk, this machine's commit wins
        tmp_root=_runtime_dir(),
        git_user=name,
        git_email=email,
    )
    s = Session(db)
    try:
        db.pull()
        yield s
        if write:
            db.push("hako: update")
        from . import cache, snapshot  # both read the clone through the session

        try:
            cache.refresh(db)
        except (RuntimeError, OSError, ValueError) as e:
            s.notes.append(f"刷新本地历史缓存失败: {e}")
        try:  # what the next `capture --dry-run` compares against, without a clone
            snapshot.refresh(db)
        except (RuntimeError, OSError, ValueError) as e:
            s.notes.append(f"刷新本地快照清单失败: {e}")
    except BranchNotFoundError:
        raise GitError(f"{url} 上没有分支 {branch}, 先运行 hako init {url}") from None
    except GitError:
        raise
    except RuntimeError as e:
        raise GitError(str(e)) from e
    finally:
        db.cleanup()
