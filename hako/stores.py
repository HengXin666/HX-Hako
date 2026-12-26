"""Blob stores: where a blob tarball lives, named by the pointer's "store"

- release: an asset of the data repo's GitHub Release `hako-blobs` (default; important blobs)
- cfdrive: a file on HX-CF-Drive under <root>/<host>/<item>/<asset> (re-obtainable big stuff)

Pointers without "store" are release pointers from before cold storage existed
"""

import socket
from pathlib import Path

from . import cfdrive, gh, sh

LABELS = {"release": "GitHub Release", "cfdrive": "HX-CF-Drive"}


def of(ptr: dict) -> str:
    return ptr.get("store") or "release"


def unavailable(store: str, repo: str | None) -> str | None:
    """Why this store cannot take an upload right now, or None"""
    if store == "cfdrive":
        conf, warn = cfdrive.load()
        return None if conf else warn
    if not repo or not sh.which("gh"):
        return "没有 GitHub 远端或 gh"
    return None


def put(store: str, item_id: str, tar: Path, repo: str | None) -> tuple[dict, str | None]:
    """Upload tar; (pointer fields naming where it went, error text or None)"""
    if store == "cfdrive":
        conf, warn = cfdrive.load()
        if not conf:
            return {}, warn
        path = cfdrive.join(conf.root, socket.gethostname(), item_id, tar.name)
        sha = cfdrive.sha256_file(tar)
        try:
            cfdrive.upload(conf, tar, path, sha)
        except cfdrive.CfError as e:
            return {}, f"HX-CF-Drive 上传失败: {e}"
        return {"store": "cfdrive", "path": path, "tar_sha256": sha}, None
    err = gh.upload(repo, tar) if repo else "没有 GitHub 远端"
    return ({} if err else {"store": "release", "repo": repo}), err


def fetch(ptr: dict, dest_dir: Path, repo: str | None) -> tuple[Path | None, str | None]:
    """Download the pointer's tarball into dest_dir; (archive path, error text or None)"""
    asset = ptr["asset"]
    out = dest_dir / asset
    if of(ptr) == "cfdrive":
        conf, warn = cfdrive.load()
        if not conf:
            return None, f"{warn}, 下载不了 HX-CF-Drive 上的 {asset}"
        try:
            cfdrive.download(conf, ptr["path"], out, ptr.get("tar_sha256"))
        except cfdrive.CfError as e:
            return None, str(e)
        return out, None
    # Pointers name the repo they were uploaded to; older ones fall back to the data remote
    repo = ptr.get("repo") or repo
    if not repo:
        return None, "数据仓库没有 GitHub 远端, 下载不了大文件"
    err = gh.download(repo, asset, dest_dir)
    if err or not out.is_file():
        return None, err or "没有文件"
    return out, None


def status() -> dict:
    """Cold storage config as status --json shows it; never the token, never the network"""
    conf, warn = cfdrive.load()
    if not conf:
        return {"configured": False, "base": None, "root": None, "detail": warn}
    return {"configured": True, "base": conf.base, "root": conf.root, "detail": ""}
