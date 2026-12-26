"""Thin git wrapper for the data repo"""

import io
import os
import subprocess
import tarfile
from pathlib import Path

_IDENT = ["-c", "user.name=hako", "-c", "user.email=hako@localhost"]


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


def is_repo(repo: Path) -> bool:
    return (repo / ".git").exists()


def init(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")


def clone(url: str, repo: Path) -> None:
    repo.parent.mkdir(parents=True, exist_ok=True)
    p = subprocess.run(["git", "clone", "-q", url, str(repo)], capture_output=True, text=True)
    if p.returncode:
        raise GitError(f"git clone {url}: {p.stderr.strip()}")


def head(repo: Path) -> str | None:
    p = _run(repo, ["rev-parse", "--verify", "-q", "HEAD"])
    return p.stdout.strip() or None


def has_remote(repo: Path) -> bool:
    return bool(_run(repo, ["remote"]).stdout.strip())


def remote_url(repo: Path) -> str | None:
    p = _run(repo, ["remote", "get-url", "origin"])
    if p.returncode:
        return None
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
    out = git(repo, "for-each-ref", "--sort=refname", fmt, "refs/tags")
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


def push(repo: Path, tags: bool = False) -> str | None:
    """Error text, or None on success"""
    p = _run(repo, ["push", "-q", "--tags"] if tags else ["push", "-q", "-u", "origin", "HEAD"])
    return (p.stderr.strip() or "push 失败") if p.returncode else None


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


def extract(repo: Path, sha: str, dest: Path) -> None:
    p = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", sha], capture_output=True
    )
    if p.returncode:
        raise GitError(f"git archive {sha}: {p.stderr.decode(errors='replace').strip()}")
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tf:
        tf.extractall(dest, filter="data")
