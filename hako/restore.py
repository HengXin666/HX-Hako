"""Restore a snapshot from the data repo: packages, apps, then experience items"""

import filecmp
import json
import os
import shlex
import shutil
import socket
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import gitstore, manifest, sh, software, state
from .manifest import Item

# packages first so experience files land on a system that has the programs
_ORDER = {"packages": 0, "apps": 1}


@dataclass(frozen=True)
class Ctx:
    home: Path
    tree: Path
    host: str
    displaced: Path


def displace(path: Path, ctx: Ctx) -> None:
    """Move a file we are about to overwrite into ~/.hako-displaced/<ts>/"""
    dest = ctx.displaced / path.relative_to(ctx.home)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(dest))


def restore_files(item: Item, ctx: Ctx) -> tuple[str, str]:
    root = ctx.tree / "files" / item.id
    if not root.is_dir():
        return "skip", "快照里没有这一项"
    base = ctx.home / item.src if item.kind == "dir" else (ctx.home / item.src).parent
    wrote = moved = 0
    for f in sorted(p for p in root.rglob("*") if p.is_file()):
        dest = base / f.relative_to(root)
        if dest.is_file() and not dest.is_symlink() and filecmp.cmp(f, dest, shallow=False):
            continue
        if dest.exists() or dest.is_symlink():
            displace(dest, ctx)
            moved += 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest)
        wrote += 1
    return "ok", f"写入 {wrote}, 换下 {moved}"


def restore_links(item: Item, ctx: Ctx) -> tuple[str, str]:
    path = ctx.tree / "links" / f"{item.id}.json"
    if not path.is_file():
        return "skip", "快照里没有这一项"
    links = json.loads(path.read_text(encoding="utf-8"))
    made, missing = 0, []
    for name, target in links.items():
        link = ctx.home / item.src / name
        if not (link.parent / target).exists():
            missing.append(name)
            continue
        if link.is_symlink() and os.readlink(link) == target:
            continue
        if link.exists() or link.is_symlink():
            displace(link, ctx)
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
        made += 1
    msg = f"建了 {made} 个链接"
    if missing:
        msg += f"; 目标不存在, 跳过: {' '.join(missing)}"
    return "ok", msg


def restore_command(item: Item, ctx: Ctx) -> tuple[str, str]:
    path = ctx.tree / "commands" / item.id / item.output
    if not path.is_file():
        return "skip", "快照里没有这一项"
    p = sh.shell(item.restore.replace("{file}", shlex.quote(str(path))))
    if p.returncode:
        return "fail", f"退出码 {p.returncode}: {(p.stderr or '').strip()[:200]}"
    return "ok", "已执行恢复命令"


RESTORERS: dict[str, Callable[[Item, Ctx], tuple[str, str]]] = {
    "dir": restore_files,
    "file": restore_files,
    "links": restore_links,
    "command": restore_command,
}


def plan(items: list[Item], ctx: Ctx, only: set[str] | None) -> list[tuple[str, str, Callable]]:
    """Ordered steps of (step id, module, action)"""
    sel = lambda m: not only or m in only  # noqa: E731
    steps = []
    if sel("packages"):
        steps.append(
            ("packages", "packages", lambda: software.restore_packages(ctx.tree, ctx.host))
        )
    if sel("apps"):
        for name, repo in software.read_apps(ctx.tree / "apps.txt"):
            steps.append(
                (f"app:{name}", "apps", lambda n=name, r=repo: software.restore_app(n, r, ctx.home))
            )
    for it in items:
        if sel(it.module) and it.on_host(ctx.host):
            steps.append((f"item:{it.id}", it.module, lambda i=it: RESTORERS[i.kind](i, ctx)))
    return sorted(steps, key=lambda s: _ORDER.get(s[1], 2))


def resolve_rev(data: Path, at: str | None, latest: bool) -> tuple[str | None, str]:
    """(sha, label) or (None, error message)"""
    if at:
        try:
            return gitstore.rev_commit(data, at), at
        except gitstore.GitError:
            return None, f"找不到版本 {at}"
    if latest:
        sha = gitstore.head(data)
        return (sha, "HEAD") if sha else (None, "数据仓库还没有任何提交")
    good = gitstore.tags(data, "good/")
    if not good:
        return None, "还没有 good/* 快照; 用 --latest 取最新提交, 或用 --at <版本> 指定"
    return gitstore.rev_commit(data, good[0]), good[0]


def run(
    data: Path,
    at: str | None = None,
    latest: bool = False,
    only: set[str] | None = None,
    dry: bool = False,
) -> tuple[int, list[str]]:
    """Exit code and report lines"""
    if not gitstore.is_repo(data):
        return 1, [f"{data} 不是数据仓库, 先运行 hako init"]
    sha, label = resolve_rev(data, at, latest)
    if not sha:
        return 2, [label]
    home = Path.home()
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory(prefix="hako-") as tmp:
        tree = Path(tmp)
        gitstore.extract(data, sha, tree)
        own = tree / "hako.toml"
        items = manifest.load(own if own.is_file() else manifest.DEFAULT_MANIFEST)
        ctx = Ctx(home, tree, socket.gethostname(), home / ".hako-displaced" / ts)
        steps = plan(items, ctx, only)
        done = state.load_progress(sha)
        lines = [f"恢复 {label} ({sha[:8]})"]
        if dry:
            for sid, _, _ in steps:
                lines.append(f"  {'[已完成, 跳过]' if sid in done else '[将执行]'} {sid}")
            lines.append("(dry-run, 没有改动任何东西)")
            return 0, lines
        failed = warned = 0
        for sid, _, action in steps:
            if sid in done:
                lines.append(f"[跳过] {sid}: 上次已完成")
                continue
            # warn means skipped this time but retried on the next run, without failing the run
            status, msg = action()
            lines.append(f"[{status}] {sid}: {msg}")
            if status in ("fail", "warn"):
                failed += status == "fail"
                warned += status == "warn"
                continue
            done.add(sid)
            state.save_progress(sha, done)
        hint = software.gpu_driver_hint(tree)
    if hint:
        lines.append(hint)
    if ctx.displaced.exists():
        lines.append(f"被换下的文件在 {ctx.displaced}")
    if failed:
        lines.append(f"{failed} 项没完成; 用同样的参数重跑 hako restore 会从断点继续")
        return 1, lines
    if warned:
        lines.append(f"{warned} 项暂时跳过; 重跑 hako restore 会只补这几项")
        return 0, lines
    state.progress_path(sha).unlink(missing_ok=True)
    lines.append("恢复完成")
    return 0, lines
