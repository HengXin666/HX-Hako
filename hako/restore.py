"""Restore a snapshot from the data repo: required modules first, then packages, apps, the rest"""

import filecmp
import json
import os
import shutil
import socket
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import (
    blob,
    cache,
    capture,
    config,
    gh,
    gitstore,
    ime,
    manifest,
    secrets,
    sh,
    software,
    state,
)
from .manifest import Item

# packages first so experience files land on a system that has the programs
_ORDER = {"packages": 0, "apps": 1}

Result = tuple[str, str]


@dataclass(frozen=True)
class Ctx:
    home: Path
    tree: Path
    host: str
    displaced: Path
    blob_repo: str | None = None


@dataclass(frozen=True)
class Step:
    id: str
    module: str
    required: bool
    run: Callable[[], Result]
    describe: Callable[[], str]


def displace(path: Path, ctx: Ctx) -> None:
    """Move a file we are about to overwrite into ~/.hako-displaced/<ts>/"""
    dest = ctx.displaced / path.relative_to(ctx.home)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(dest))


def _pending(root: Path, base: Path) -> list[tuple[Path, Path, bool]]:
    """(source, dest, replaces an existing file) for every file that differs"""
    out = []
    for f in sorted(p for p in root.rglob("*") if p.is_file()):
        dest = base / f.relative_to(root)
        if dest.is_file() and not dest.is_symlink() and filecmp.cmp(f, dest, shallow=False):
            continue
        out.append((f, dest, dest.exists() or dest.is_symlink()))
    return out


def _keep_local_secrets(dest: Path, ctx: Ctx) -> None:
    """A restored file with redacted values takes them back from the file it displaced"""
    data = dest.read_bytes()
    if secrets.REDACTED not in data:
        return
    old = ctx.displaced / dest.relative_to(ctx.home)
    if old.is_file():
        dest.write_bytes(secrets.merge_redacted(data, old.read_bytes()))


def place_tree(root: Path, base: Path, ctx: Ctx) -> tuple[int, int]:
    """Copy root over base, displacing changed files; (written, displaced)"""
    wrote = moved = 0
    for f, dest, replaces in _pending(root, base):
        if replaces:
            displace(dest, ctx)
            moved += 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest)
        _keep_local_secrets(dest, ctx)
        wrote += 1
    return wrote, moved


def _files_base(item: Item, ctx: Ctx) -> Path:
    src = ctx.home / manifest.resolve_src(item, ctx.home, for_restore=True)
    return src if item.kind == "dir" else src.parent


def restore_files(item: Item, ctx: Ctx) -> Result:
    root = ctx.tree / "files" / item.id
    if not root.is_dir():
        return "skip", "快照里没有这一项"
    wrote, moved = place_tree(root, _files_base(item, ctx), ctx)
    return "ok", f"写入 {wrote}, 换下 {moved}"


def describe_files(item: Item, ctx: Ctx) -> str:
    root = ctx.tree / "files" / item.id
    if not root.is_dir():
        return "快照里没有这一项"
    todo = _pending(root, _files_base(item, ctx))
    return f"写入 {len(todo)} 个文件, 替换 {sum(r for _, _, r in todo)} 个"


def restore_links(item: Item, ctx: Ctx) -> Result:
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


def _run_restore_cmd(template: str, **values: str) -> Result:
    cmd = capture.expand(template, **values)
    if cmd is None:
        return "warn", f"缺少 VS Code 命令 ({'/'.join(capture.CODE_CLIS)}), 重跑会再试"
    p = sh.shell(cmd)
    if p.returncode:
        return "fail", f"退出码 {p.returncode}: {(p.stderr or '').strip()[:200]}"
    return "ok", "已执行恢复命令"


def restore_command(item: Item, ctx: Ctx) -> Result:
    path = ctx.tree / "commands" / item.id / item.output
    if not path.is_file():
        return "skip", "快照里没有这一项"
    return _run_restore_cmd(item.restore, file=str(path))


def restore_blob(item: Item, ctx: Ctx) -> Result:
    ptr = blob.read_pointer(ctx.tree, item.id)
    if not ptr:
        return "skip", "快照里没有这一项"
    # Pointers name the repo they were uploaded to; older ones fall back to the data remote
    repo = ptr.get("repo") or ctx.blob_repo
    if not repo:
        return "warn", "数据仓库没有 GitHub 远端, 下载不了大文件; 重跑会再试"
    dest = blob.target(item, ctx.home)
    with tempfile.TemporaryDirectory(prefix="hako-blob-") as tmp:
        err = gh.download(repo, ptr["asset"], Path(tmp))
        archive = Path(tmp) / ptr["asset"]
        if err or not archive.is_file():
            return "warn", f"下载 {ptr['asset']} 失败, 重跑会再试: {err or '没有文件'}"
        staging = Path(tmp) / "x"
        blob.extract(archive, staging)
        wrote, moved = place_tree(staging, dest, ctx)
    msg = f"写入 {wrote}, 换下 {moved}"
    if item.restore:
        status, detail = _run_restore_cmd(item.restore, dir=str(dest))
        return status, f"{msg}; {detail}"
    return "ok", msg


def describe_blob(item: Item, ctx: Ctx) -> str:
    ptr = blob.read_pointer(ctx.tree, item.id)
    if not ptr:
        return "快照里没有这一项"
    dest = blob.target(item, ctx.home).relative_to(ctx.home)
    return f"下载 {ptr['asset']} ({ptr.get('files', 0)} 个文件), 解压到 ~/{dest}"


RESTORERS: dict[str, Callable[[Item, Ctx], Result]] = {
    "dir": restore_files,
    "file": restore_files,
    "links": restore_links,
    "command": restore_command,
    "blob": restore_blob,
}


def describe_item(item: Item, ctx: Ctx) -> str:
    if item.kind in ("dir", "file"):
        return describe_files(item, ctx)
    if item.kind == "blob":
        return describe_blob(item, ctx)
    if item.kind == "links":
        path = ctx.tree / "links" / f"{item.id}.json"
        n = len(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else 0
        return f"建 {n} 个链接"
    return "执行恢复命令"


def _item_steps(items: list[Item], ctx: Ctx, sel: Callable[[str], bool]) -> list[Step]:
    steps = []
    for it in items:
        if sel(it.module) and it.on_host(ctx.host):
            steps.append(
                Step(
                    f"item:{it.id}",
                    it.module,
                    it.required,
                    lambda i=it: RESTORERS[i.kind](i, ctx),
                    lambda i=it: describe_item(i, ctx),
                )
            )
    ime_idx = [i for i, s in enumerate(steps) if s.module == "ime"]
    if ime_idx:
        # wxv-ime's installer goes before the IME files, the np-imed launcher after them
        last = Step(
            "ime:np-imed-live",
            "ime",
            True,
            lambda: ime.write_live(ctx.home, displace_fn(ctx)),
            ime.describe_live,
        )
        steps.insert(ime_idx[-1] + 1, last)
        first = Step("ime:wxv-ime", "ime", True, lambda: ime.setup_wxv(ctx.home), ime.describe_wxv)
        steps.insert(ime_idx[0], first)
    return steps


def displace_fn(ctx: Ctx) -> Callable[[Path], None]:
    return lambda p: displace(p, ctx)


def plan(items: list[Item], ctx: Ctx, only: set[str] | None) -> list[Step]:
    """Required steps first, then packages, apps and the remaining items"""

    def sel(m: str) -> bool:
        return not only or m in only

    steps = []
    if sel("packages"):
        req = software.required(ctx.tree, ctx.host)
        steps.append(
            Step(
                "packages:required",
                "packages",
                True,
                lambda: software.install_packages(req, "required.txt"),
                lambda: f"安装 {len(req)} 个必装包",
            )
        )
        want = [n for n in software.wanted(ctx.tree, ctx.host) if n not in req]
        steps.append(
            Step(
                "packages",
                "packages",
                False,
                lambda: software.install_packages(want, "wanted.txt"),
                lambda: f"安装 {len(want)} 个包",
            )
        )
    if sel("apps"):
        for name, repo in software.read_apps(ctx.tree / "apps.txt"):
            steps.append(
                Step(
                    f"app:{name}",
                    "apps",
                    False,
                    lambda n=name, r=repo: software.restore_app(n, r, ctx.home),
                    lambda n=name, r=repo: f"下载 {r} 最新的 AppImage 到 ~/Apps",
                )
            )
    steps += _item_steps(items, ctx, sel)
    return sorted(steps, key=lambda s: (not s.required, _ORDER.get(s.module, 2)))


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
    good = gitstore.tags(data, cache.GOOD)
    if not good:
        return None, f"还没有 {cache.GOOD}* 快照; 用 --latest 取最新提交, 或用 --at <版本> 指定"
    return gitstore.rev_commit(data, good[0]), good[0]


def _step_json(s: Step, done: set[str]) -> dict:
    out = {"id": s.id, "module": s.module, "action": s.describe(), "required": s.required}
    if s.id in done:
        out["done"] = True
    return out


def _checkout(remote: config.Remote, at: str | None, latest: bool, tree: Path) -> tuple:
    """Extract the chosen snapshot into tree in a read session; (sha, label)"""
    with gitstore.session(remote.url, remote.branch) as s:
        sha, label = resolve_rev(s.path, at, latest)
        if sha:
            gitstore.extract(s.path, sha, tree)
    return sha, label


def run(
    remote: config.Remote,
    at: str | None = None,
    latest: bool = False,
    only: set[str] | None = None,
    dry: bool = False,
) -> tuple[int, dict]:
    """Exit code and a JSON-able result"""
    if not remote.url:
        return 1, {"error": "还没有配置数据仓库, 先运行 hako init <仓库地址>", "code": 1}
    home = Path.home()
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    tmp = gitstore.temp_dir()
    try:
        tree = tmp / "tree"
        tree.mkdir()
        sha, label = _checkout(remote, at, latest, tree)
        if not sha:
            return 2, {"error": label, "code": 2}
        result: dict = {"rev": label, "sha": sha, "dry_run": dry, "steps": [], "notes": []}
        own = tree / "hako.toml"
        items = manifest.load(own if own.is_file() else manifest.DEFAULT_MANIFEST)
        displaced = home / ".hako-displaced" / ts
        ctx = Ctx(home, tree, socket.gethostname(), displaced, gh.slug(remote.url))
        steps = plan(items, ctx, only)
        done = state.load_progress(sha)
        if dry:
            result["steps"] = [_step_json(s, done) for s in steps]
            return 0, result
        failed = warned = 0
        for s in steps:
            row = {"id": s.id, "module": s.module, "required": s.required}
            if s.id in done:
                result["steps"].append({**row, "status": "done", "detail": "上次已完成"})
                continue
            # warn means skipped this time but retried on the next run, without failing the run
            status, msg = s.run()
            result["steps"].append({**row, "status": status, "detail": msg})
            if status in ("fail", "warn"):
                failed += status == "fail"
                warned += status == "warn"
                continue
            done.add(s.id)
            state.save_progress(sha, done)
        hint = software.gpu_driver_hint(tree)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    notes = result["notes"]
    if hint:
        notes.append(hint)
    if ctx.displaced.exists():
        notes.append(f"被换下的文件在 {ctx.displaced}")
    if failed:
        notes.append(f"{failed} 项没完成; 用同样的参数重跑 hako restore 会从断点继续")
        return 1, result
    if warned:
        notes.append(f"{warned} 项暂时跳过; 重跑 hako restore 会只补这几项")
        return 0, result
    state.progress_path(sha).unlink(missing_ok=True)
    notes.append("恢复完成")
    return 0, result


def format_text(result: dict) -> str:
    if "error" in result:
        return result["error"]
    lines = [f"恢复 {result['rev']} ({result['sha'][:8]})"]
    for required, title in ((True, "必装:"), (False, "其他:")):
        rows = [s for s in result["steps"] if s["required"] == required]
        if rows:
            lines.append(title)
        for s in rows:
            if result["dry_run"]:
                mark = "[已完成, 跳过]" if s.get("done") else "[将执行]"
                lines.append(f"  {mark} {s['id']}: {s['action']}")
            elif s["status"] == "done":
                lines.append(f"  [跳过] {s['id']}: {s['detail']}")
            else:
                lines.append(f"  [{s['status']}] {s['id']}: {s['detail']}")
    lines += result["notes"]
    if result["dry_run"]:
        lines.append("(dry-run, 没有改动任何东西)")
    return "\n".join(lines)
