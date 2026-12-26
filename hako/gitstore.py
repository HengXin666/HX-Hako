"""Thin git wrapper for the data repo and the temp clone every command works in"""

import contextlib
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

_IDENT = ["-c", "user.name=hako", "-c", "user.email=hako@localhost"]
TAG_NS = "hako/"
RETRIES = 3


class GitError(RuntimeError):
    pass


def _run(repo: Path, args: list[str], env: dict | None = None) -> subprocess.CompletedProcess:
    e = {**os.environ, **(env or {})}
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=e)


def git(repo: Path, *args: str, env: dict | None = None) -> str:
    p = _run(repo, list(args), env)
    if p.returncode:
        raise GitError(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout.strip()


def _ident(repo: Path) -> list[str]:
    # Fall back to a fixed identity on a fresh machine without git config
    return [] if _run(repo, ["config", "user.email"]).stdout.strip() else _IDENT


def head(repo: Path) -> str | None:
    p = _run(repo, ["rev-parse", "--verify", "-q", "HEAD"])
    return p.stdout.strip() or None


def commit_info(repo: Path, rev: str) -> dict | None:
    """sha, ISO committer date with offset, subject"""
    p = _run(repo, ["log", "-1", "--format=%H%x1f%cI%x1f%s", rev, "--"])
    if p.returncode or not p.stdout.strip():
        return None
    sha, date, subject = p.stdout.strip().split("\x1f", 2)
    return {"sha": sha, "date": date, "subject": subject}


def log_changes(repo: Path, n: int) -> list[dict]:
    """Newest first: sha, date, subject and the paths each commit touched"""
    if not head(repo):
        return []
    out = git(repo, "log", f"-{n}", "--format=%x1e%H%x1f%cI%x1f%s", "--name-only")
    commits = []
    for chunk in out.split("\x1e"):
        lines = [ln for ln in chunk.splitlines() if ln.strip()]
        if not lines:
            continue
        sha, date, subject = lines[0].split("\x1f", 2)
        commits.append({"sha": sha, "date": date, "subject": subject, "paths": lines[1:]})
    return commits


def tags_by_commit(repo: Path) -> dict[str, list[str]]:
    """Commit sha -> tag names, annotated or not"""
    fmt = "--format=%(refname:short)%09%(objectname)%09%(*objectname)"
    out = git(repo, "for-each-ref", "--sort=refname", fmt, f"refs/tags/{TAG_NS}")
    found: dict[str, list[str]] = {}
    for line in out.splitlines():
        name, obj, peeled = (line.split("\t") + ["", ""])[:3]
        found.setdefault(peeled or obj, []).append(name)
    return found


def dirty(repo: Path, ignore: tuple[str, ...] = ()) -> bool:
    spec = [".", *(f":(exclude){p}" for p in ignore)]
    return bool(git(repo, "status", "--porcelain", "--", *spec))


def commit_all(repo: Path, msg: str) -> str | None:
    """Commit everything; None when nothing changed"""
    git(repo, "add", "-A")
    if head(repo) and not dirty(repo):
        return None
    git(repo, *_ident(repo), "commit", "-q", "-m", msg)
    return head(repo)


def tag(repo: Path, name: str, sha: str, date: str | None = None) -> None:
    env = {"GIT_COMMITTER_DATE": date} if date else None
    git(repo, *_ident(repo), "tag", "-a", name, "-m", name, sha, env=env)


def tag_exists(repo: Path, name: str) -> bool:
    return _run(repo, ["rev-parse", "-q", "--verify", f"refs/tags/{name}"]).returncode == 0


def tags(repo: Path, prefix: str) -> list[str]:
    """Tags under prefix, newest tagger date first"""
    out = git(
        repo,
        "for-each-ref",
        "--sort=-refname",
        "--sort=-creatordate",
        "--format=%(refname:short)",
        f"refs/tags/{prefix}",
    )
    return out.splitlines()


def rev_commit(repo: Path, rev: str) -> str:
    return git(repo, "rev-parse", "--verify", "-q", f"{rev}^{{commit}}")


def log_shas(repo: Path, n: int = 200) -> list[str]:
    return git(repo, "log", f"-{n}", "--format=%H").splitlines() if head(repo) else []


def show(repo: Path, sha: str, path: str) -> str | None:
    p = _run(repo, ["show", f"{sha}:{path}"])
    return None if p.returncode else p.stdout


def show_bytes(repo: Path, sha: str, path: str) -> bytes | None:
    """A file's raw bytes at sha; fetches that one blob in a partial clone"""
    p = subprocess.run(["git", "-C", str(repo), "show", f"{sha}:{path}"], capture_output=True)
    return None if p.returncode else p.stdout


def ls_tree(repo: Path, sha: str) -> list[str]:
    """Every file path at sha, names only (sizes would fetch each blob)"""
    return git(repo, "ls-tree", "-r", "--name-only", "--full-tree", sha).splitlines()


def extract(repo: Path, sha: str, dest: Path) -> None:
    p = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", sha], capture_output=True
    )
    if p.returncode:
        raise GitError(f"git archive {sha}: {p.stderr.decode(errors='replace').strip()}")
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tf:
        tf.extractall(dest, filter="data")


def temp_dir(prefix: str = "hako-") -> Path:
    """Private dir (mkdtemp makes it 700) under $XDG_RUNTIME_DIR when that exists"""
    base = os.environ.get("XDG_RUNTIME_DIR")
    return Path(tempfile.mkdtemp(prefix=prefix, dir=base if base and os.path.isdir(base) else None))


def _top(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def remote_has_branch(url: str, branch: str) -> bool:
    p = _top(["ls-remote", "--exit-code", "--heads", url, f"refs/heads/{branch}"])
    if p.returncode == 2:
        return False
    if p.returncode:
        raise GitError(f"连不上数据仓库 {url}: {p.stderr.strip()}")
    return True


@dataclass
class Session:
    """A temp clone of one branch; renamed maps commits made here to their pushed sha"""

    path: Path
    url: str
    branch: str
    warnings: list[str] = field(default_factory=list)
    renamed: dict[str, str] = field(default_factory=dict)

    def final(self, sha: str | None) -> str | None:
        return self.renamed.get(sha, sha) if sha else sha


def _clone(s: Session) -> None:
    args = ["clone", "-q", "--filter=blob:none", "--single-branch", "--no-tags"]
    p = _top([*args, "--branch", s.branch, s.url, str(s.path)])
    if p.returncode:
        raise GitError(f"git clone {s.url} ({s.branch}): {p.stderr.strip()}")
    # Only hako's own tags; other apps on the aggregate repo keep theirs
    git(s.path, "fetch", "-q", "origin", f"+refs/tags/{TAG_NS}*:refs/tags/{TAG_NS}*")


def _orphan(s: Session) -> None:
    s.path.mkdir(parents=True)
    git(s.path, "init", "-q", "-b", s.branch)
    git(s.path, "remote", "add", "origin", s.url)


def _ahead(repo: Path, branch: str) -> list[str]:
    """Local commits the remote branch lacks, oldest first"""
    base = f"refs/remotes/origin/{branch}"
    if not head(repo):
        return []
    if _run(repo, ["rev-parse", "-q", "--verify", base]).returncode:
        return git(repo, "rev-list", "--reverse", "HEAD").splitlines()
    return git(repo, "rev-list", "--reverse", f"{base}..HEAD").splitlines()


def _push_branch(repo: Path, branch: str) -> str | None:
    """Error text, or None on success"""
    p = _run(repo, ["push", "-q", "origin", f"HEAD:refs/heads/{branch}"])
    return (p.stderr.strip() or "push 失败") if p.returncode else None


def _rebase(s: Session) -> None:
    old = _ahead(s.path, s.branch)
    # -X theirs: where both sides changed a hunk, this machine's commit being replayed wins
    pull = ["pull", "-q", "--rebase", "-X", "theirs", "--no-tags", "origin", s.branch]
    p = _run(s.path, [*_ident(s.path), *pull])
    if p.returncode:
        _run(s.path, ["rebase", "--abort"])
        raise GitError(f"git pull --rebase {s.branch}: {p.stderr.strip()}")
    for o, n in zip(old, _ahead(s.path, s.branch), strict=False):
        for k in [k for k, v in s.renamed.items() if v == o] or [o]:
            s.renamed[k] = n


def _publish(s: Session, before: set[str]) -> None:
    commit_all(s.path, "hako: update")
    if _ahead(s.path, s.branch):
        for attempt in range(RETRIES + 1):
            err = _push_branch(s.path, s.branch)
            if not err:
                break
            if attempt == RETRIES:
                raise GitError(f"推送 {s.branch} 失败 (已重试 {RETRIES} 次): {err}")
            _rebase(s)
    new = [t for t in tags(s.path, TAG_NS) if t not in before]
    if new:
        p = _run(s.path, ["push", "-q", "origin", *(f"refs/tags/{t}:refs/tags/{t}" for t in new)])
        if p.returncode:
            s.warnings.append(f"推送标签失败: {p.stderr.strip() or 'push 失败'}")


# HX-Git-DB temp-session pattern, reimplemented (not a dep): needs tags/history/archive, stdlib
@contextlib.contextmanager
def session(
    url: str | None, branch: str, write: bool = False, create: bool = False
) -> Iterator[Session]:
    """Clone the branch into a temp dir; on clean exit push (when write) and refresh the cache

    The temp dir is always deleted, also when the body raises; nothing is pushed then
    """
    if not url:
        raise GitError("还没有配置数据仓库, 先运行 hako init <仓库地址>")
    tmp = temp_dir()
    try:
        s = Session(tmp / "repo", url, branch)
        if remote_has_branch(url, branch):
            _clone(s)
        elif create:
            _orphan(s)
        else:
            raise GitError(f"{url} 上没有分支 {branch}, 先运行 hako init {url}")
        before = set(tags(s.path, TAG_NS))
        yield s
        if write:
            _publish(s, before)
        from . import cache  # cache reads the clone through this module

        try:
            cache.refresh(s)
        except (GitError, OSError, ValueError) as e:
            s.warnings.append(f"刷新本地历史缓存失败: {e}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
