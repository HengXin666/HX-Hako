"""What the data branch's HEAD holds, kept locally so `capture --dry-run` needs no clone

~/.local/state/hako/snapshot.json, written at the end of every session (like history.json):
the HEAD sha, the git blob id of every path capture compares against, the manifest text and the
blob pointers' sha256 and store. Ids, paths and the manifest only, never file contents.

A preview compares what it would store against these ids. When the file is missing (first run on
this machine) it is fetched with a no-checkout depth-1 partial clone that downloads only hako.toml
and blobs/*.json; whether it is stale is answered by one `git ls-remote` in the background
"""

import json
import os
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from . import gitstore, state

VERSION = 1
NAME = "snapshot.json"
# Paths a preview compares; everything else in the tree (index.json, meta.json, apps.txt, ...)
# is written by commit time or by hand and never decides "changed"
_PREFIXES = ("files/", "commands/", "links/", "packages/")
GIT_TIMEOUT = 60


def path() -> Path:
    return state.state_dir() / NAME


def git_env() -> dict:
    """Never wait on a prompt: a GUI child has nobody to answer it"""
    env = dict(os.environ)
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    env.setdefault("GCM_INTERACTIVE", "never")
    return env


def _auth(url: str) -> str:
    # same token injection as HX-Git-DB, so a GITHUB_TOKEN setup works for the preview too
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not (token and url.startswith("http")):
        return url
    try:
        from hx_git_db.gitcmd import _build_auth_url
    except ImportError:
        return url
    return _build_auth_url(url, token)


def _git(args: list[str], cwd: Path | None = None, timeout: float = GIT_TIMEOUT, inp=None):
    try:
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            input=inp,
            capture_output=True,
            timeout=timeout,
            env=git_env(),
            stdin=None if inp is not None else subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            args, 124, b"", f"git {args[0]} 超时 ({timeout:g}s)".encode()
        )
    except OSError as e:
        return subprocess.CompletedProcess(args, 127, b"", str(e).encode())


def _err(p) -> str:
    return (p.stderr or b"").decode(errors="replace").strip()[-300:]


def _cat(repo: Path, oids: list[str]) -> dict[str, bytes]:
    """Contents of blobs by id with one `git cat-file --batch`"""
    if not oids:
        return {}
    p = _git(["cat-file", "--batch"], cwd=repo, inp=("\n".join(oids) + "\n").encode())
    out, buf, i = {}, p.stdout or b"", 0
    while i < len(buf):
        nl = buf.index(b"\n", i)
        head = buf[i:nl].split()
        i = nl + 1
        if len(head) < 3 or head[1] != b"blob":
            continue
        n = int(head[2])
        out[head[0].decode()] = buf[i : i + n]
        i += n + 1
    return out


def build(repo: Path) -> dict:
    """The snapshot of HEAD in a clone; trees are local even in a blob:none clone"""
    head = _git(["rev-parse", "--verify", "-q", "HEAD^{commit}"], cwd=repo)
    sha = (head.stdout or b"").decode().strip() if head.returncode == 0 else None
    body = {"version": VERSION, "head": sha, "tree": {}, "manifest": None, "pointers": {}}
    if not sha:
        return body
    p = _git(["ls-tree", "-r", "-z", "--full-tree", "HEAD"], cwd=repo)
    if p.returncode:
        raise RuntimeError(f"git ls-tree 失败: {_err(p)}")
    tree, want = {}, {}
    for rec in (p.stdout or b"").split(b"\0"):
        if not rec:
            continue
        meta, _, name = rec.partition(b"\t")
        parts = meta.split()
        if len(parts) < 3 or parts[1] != b"blob":
            continue
        rel, oid = name.decode("utf-8", "surrogateescape"), parts[2].decode()
        if rel.startswith(_PREFIXES):
            tree[rel] = oid
        if rel == "hako.toml" or (rel.startswith("blobs/") and rel.endswith(".json")):
            want[rel] = oid
    blobs = _cat(repo, list(set(want.values())))
    body["tree"] = tree
    if "hako.toml" in want and want["hako.toml"] in blobs:
        body["manifest"] = blobs[want["hako.toml"]].decode("utf-8", "replace")
    for rel, oid in want.items():
        if rel.startswith("blobs/") and oid in blobs:
            try:
                ptr = json.loads(blobs[oid])
            except ValueError:
                continue
            body["pointers"][rel[len("blobs/") : -len(".json")]] = {
                "sha256": ptr.get("sha256"),
                "store": ptr.get("store") or "release",
            }
    return body


def save(url: str, branch: str, body: dict, source: str) -> dict:
    now = datetime.now(UTC).replace(microsecond=0).isoformat()
    body = {**body, "remote": url, "branch": branch, "refreshed_at": now, "source": source}
    state.write_json(path(), body)
    return body


def refresh(db) -> dict:
    """Called by every session on its way out, so the next preview starts from fresh ids"""
    return save(db.repo_url, db.branch, build(Path(db.repo_dir)), "session")


def load(url: str | None, branch: str) -> dict | None:
    p = path()
    if not url or not p.is_file():
        return None
    try:
        body = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if body.get("version") != VERSION or (body.get("remote"), body.get("branch")) != (url, branch):
        return None
    return body


def remote_head(url: str, branch: str, timeout: float = 8.0) -> tuple[str | None, str | None]:
    """(sha of the remote branch, error text); one round trip, nothing is downloaded"""
    p = _git(["ls-remote", "--heads", _auth(url), f"refs/heads/{branch}"], timeout=timeout)
    if p.returncode:
        return None, _err(p) or f"git ls-remote 退出码 {p.returncode}"
    for line in (p.stdout or b"").decode().splitlines():
        sha, _, ref = line.partition("\t")
        if ref == f"refs/heads/{branch}":
            return sha, None
    return None, f"{url} 上没有分支 {branch}, 先运行 hako init {url}"


def fetch(url: str, branch: str) -> dict:
    """Snapshot straight from the remote: commits and trees of HEAD, plus hako.toml and blobs/*.json

    One clone and one batched blob fetch; the temp dir is always deleted. Raises GitError
    """
    tmp = Path(tempfile.mkdtemp(prefix="hako-peek-", dir=gitstore._runtime_dir()))
    try:
        repo = tmp / "repo"
        args = ["clone", "-q", "--no-checkout", "--filter=blob:none", "--depth", "1"]
        args += ["--single-branch", "--branch", branch, "--no-tags", _auth(url), str(repo)]
        p = _git(args, cwd=tmp)
        if p.returncode:
            err = _err(p)
            if "not found in upstream" in err or "Remote branch" in err:
                raise gitstore.GitError(f"{url} 上没有分支 {branch}, 先运行 hako init {url}")
            raise gitstore.GitError(f"连不上数据仓库 {url}: {err}")
        # one lazy fetch for the few small blobs the comparison needs
        _git(["sparse-checkout", "set", "--no-cone", "/hako.toml", "/blobs/"], cwd=repo)
        _git(["checkout", "-q", branch], cwd=repo)
        return save(url, branch, build(repo), "remote")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
