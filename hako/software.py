"""Restore steps for the packages and apps modules"""

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from . import sh

GITHUB_LATEST = "https://api.github.com/repos/{}/releases/latest"
APPIMAGE_SUFFIX = "x86_64.AppImage"


def read_list(path: Path) -> list[str]:
    """Whitespace separated names, # starts a comment"""
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        out += line.split("#", 1)[0].split()
    return out


def read_apps(path: Path) -> list[tuple[str, str]]:
    """Lines of `name owner/repo`; the name may contain spaces"""
    if not path.is_file():
        return []
    apps = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        parts = line.rsplit(None, 1)
        if len(parts) == 2 and parts[1].count("/") == 1:
            apps.append((parts[0], parts[1]))
    return apps


def wanted(tree: Path, host: str) -> list[str]:
    names = read_list(tree / "packages/wanted.txt") + read_list(
        tree / f"packages/wanted.{host}.txt"
    )
    return list(dict.fromkeys(names))


def restore_packages(tree: Path, host: str) -> tuple[str, str]:
    names = wanted(tree, host)
    if not names:
        return "skip", "wanted.txt 为空"
    helper = next((t for t in ("paru", "yay") if sh.which(t)), None)
    if helper:
        p = sh.run([helper, "-S", "--needed", "--noconfirm", *names], capture=False)
        return (
            ("ok", f"{helper} 装了 {len(names)} 个")
            if p.returncode == 0
            else (
                "fail",
                f"{helper} 退出码 {p.returncode}",
            )
        )
    if not sh.which("pacman"):
        return "fail", "找不到 pacman"
    # Plain pacman rejects the whole transaction on an AUR name, so split them out
    repo = set((sh.run(["pacman", "-Slq"]).stdout or "").split())
    ours = [n for n in names if n in repo]
    aur = [n for n in names if n not in repo]
    if ours:
        p = sh.run(["sudo", "pacman", "-S", "--needed", "--noconfirm", *ours], capture=False)
        if p.returncode:
            return "fail", f"pacman 退出码 {p.returncode}"
    msg = f"pacman 装了 {len(ours)} 个"
    if aur:
        msg += f"; 没有 paru/yay, 这些 AUR 包没装: {' '.join(aur)}"
    return "ok", msg


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(
        url, headers={"Accept": "application/vnd.github+json", "User-Agent": "hako"}
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def download(url: str, dest: Path) -> None:
    tmp = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "hako"})
    with urllib.request.urlopen(req, timeout=120) as r, tmp.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.replace(dest)


def restore_app(name: str, repo: str, home: Path) -> tuple[str, str]:
    try:
        rel = fetch_json(GITHUB_LATEST.format(repo))
    except (urllib.error.URLError, OSError, ValueError) as e:
        return "warn", f"网络错误, 跳过 ({e}); 重跑会再试"
    asset = next(
        (a for a in rel.get("assets", []) if a.get("name", "").endswith(APPIMAGE_SUFFIX)), None
    )
    if not asset:
        return "skip", f"{repo} 最新 Release 没有 {APPIMAGE_SUFFIX}"
    dest = home / "Apps" / asset["name"]
    if dest.is_file() and dest.stat().st_size == asset.get("size"):
        return "skip", f"已有 {dest.name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        download(asset["browser_download_url"], dest)
    except (urllib.error.URLError, OSError) as e:
        return "warn", f"下载失败, 跳过 ({e}); 重跑会再试"
    os.chmod(dest, 0o755)
    return "ok", f"{name} -> ~/Apps/{dest.name}"


def gpu_driver_hint(tree: Path) -> str | None:
    found = [n for n in read_list(tree / "packages/explicit.txt") if "nvidia" in n]
    if not found:
        return None
    return f"上次用的显卡驱动: {' '.join(found)} (系统层, 不自动安装, 确认后手动装)"
