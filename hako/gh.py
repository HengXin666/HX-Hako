"""GitHub via the gh CLI: the signed-in owner, repo slugs and the hako-blobs release"""

import re
from pathlib import Path

from . import sh

BLOB_TAG = "hako-blobs"
_SLUG = re.compile(r"github\.com[:/]+([A-Za-z0-9._-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?$")


def owner() -> str | None:
    """Login of the gh account; repos without an owner in apps.txt belong to it"""
    if not sh.which("gh"):
        return None
    p = sh.run(["gh", "api", "user", "-q", ".login"])
    login = (p.stdout or "").strip()
    return login if p.returncode == 0 and login else None


def full_repo(repo: str) -> str | None:
    """owner/repo as given, or the signed-in owner's repo for a bare name"""
    if "/" in repo:
        return repo
    who = owner()
    return f"{who}/{repo}" if who else None


def slug(url: str | None) -> str | None:
    """owner/repo of a GitHub remote url, None for anything else"""
    m = _SLUG.search((url or "").strip())
    return m.group(1) if m else None


def upload(repo: str, path: Path) -> str | None:
    """Upload path as an asset of the hako-blobs release, creating it; error text or None"""
    if not sh.which("gh"):
        return "缺少 gh"
    if sh.run(["gh", "release", "view", BLOB_TAG, "-R", repo]).returncode:
        p = sh.run(
            ["gh", "release", "create", BLOB_TAG, "-R", repo, "--title", BLOB_TAG]
            + ["--notes", "hako 的大文件 (blob 条目), 由 hako capture 上传"]
        )
        if p.returncode:
            return f"gh release create 失败: {(p.stderr or '').strip()[:200]}"
    p = sh.run(["gh", "release", "upload", BLOB_TAG, str(path), "-R", repo, "--clobber"])
    return f"gh release upload 失败: {(p.stderr or '').strip()[:200]}" if p.returncode else None


def download(repo: str, asset: str, dest_dir: Path) -> str | None:
    """Download one asset of the hako-blobs release into dest_dir; error text or None"""
    if not sh.which("gh"):
        return "缺少 gh"
    p = sh.run(
        ["gh", "release", "download", BLOB_TAG, "-p", asset, "-R", repo]
        + ["-D", str(dest_dir), "--clobber"]
    )
    return f"gh release download 失败: {(p.stderr or '').strip()[:200]}" if p.returncode else None
