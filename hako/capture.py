"""Mirror manifest items from $HOME into the data repo and commit"""

import json
import platform
import shlex
import socket
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from . import gitstore, health, manifest, secrets, sh, state
from .manifest import Item


@dataclass
class Report:
    id: str
    module: str
    files: int = 0
    bytes: int = 0
    secrets: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Ctx:
    home: Path
    data: Path
    dry: bool


def mirror(dest: Path, want: dict[str, bytes]) -> None:
    """Make dest hold exactly want, deleting stale files"""
    if dest.is_dir():
        for p in sorted(dest.rglob("*"), reverse=True):
            rel = p.relative_to(dest).as_posix()
            if p.is_file() and rel not in want:
                p.unlink()
            elif p.is_dir() and not any(p.iterdir()):
                p.rmdir()
    for rel, data in want.items():
        out = dest / rel
        if out.is_file() and out.read_bytes() == data:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)


def _collect(item: Item, rep: Report, pairs: list[tuple[str, Path]]) -> dict[str, bytes]:
    want = {}
    for rel, path in pairs:
        try:
            data = path.read_bytes()
        except OSError as e:
            rep.skipped.append(f"{rel}: 读不了 ({e.strerror})")
            continue
        hits = secrets.scan(data) if item.secret_scan else []
        if hits:
            rep.secrets.append(f"{rel}: {', '.join(hits)}")
            continue
        want[rel] = data
        rep.files += 1
        rep.bytes += len(data)
    return want


def capture_dir(item: Item, ctx: Ctx, rep: Report) -> None:
    root = ctx.home / item.src
    if not root.is_dir():
        rep.skipped.append(f"~/{item.src} 不存在")
        return
    rels = manifest.walk(root, item.include, item.exclude)
    want = _collect(item, rep, [(r, root / r) for r in rels])
    if not ctx.dry:
        mirror(ctx.data / "files" / item.id, want)


def capture_file(item: Item, ctx: Ctx, rep: Report) -> None:
    path = ctx.home / item.src
    if not path.is_file():
        rep.skipped.append(f"~/{item.src} 不存在")
        return
    if manifest.is_excluded(item.src, manifest.GLOBAL_EXCLUDE + item.exclude):
        rep.skipped.append(f"~/{item.src} 在排除表里")
        return
    want = _collect(item, rep, [(path.name, path)])
    if not ctx.dry:
        mirror(ctx.data / "files" / item.id, want)


def capture_links(item: Item, ctx: Ctx, rep: Report) -> None:
    root = ctx.home / item.src
    if not root.is_dir():
        rep.skipped.append(f"~/{item.src} 不存在")
        return
    links = {p.name: str(p.readlink()) for p in sorted(root.iterdir()) if p.is_symlink()}
    body = (json.dumps(links, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    rep.files, rep.bytes = len(links), len(body)
    if not ctx.dry:
        out = ctx.data / "links" / f"{item.id}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)


def capture_command(item: Item, ctx: Ctx, rep: Report) -> None:
    tool = shlex.split(item.capture)[0]
    if not sh.which(tool):
        rep.skipped.append(f"缺少命令 {tool}")
        return
    p = sh.shell(item.capture)
    if p.returncode:
        rep.skipped.append(f"{item.capture} 失败: {(p.stderr or '').strip()[:200]}")
        return
    want = _collect_bytes(item, rep, item.output, p.stdout.encode())
    if not ctx.dry:
        mirror(ctx.data / "commands" / item.id, want)


def _collect_bytes(item: Item, rep: Report, name: str, data: bytes) -> dict[str, bytes]:
    hits = secrets.scan(data) if item.secret_scan else []
    if hits:
        rep.secrets.append(f"{name}: {', '.join(hits)}")
        return {}
    rep.files, rep.bytes = 1, len(data)
    return {name: data}


CAPTURERS = {
    "dir": capture_dir,
    "file": capture_file,
    "links": capture_links,
    "command": capture_command,
}


def capture_packages(ctx: Ctx) -> Report:
    """pacman lists are reference only; wanted*.txt are user files and never touched"""
    rep = Report("packages", "packages")
    if not sh.which("pacman"):
        rep.skipped.append("缺少命令 pacman")
        return rep
    for name, flag in (("explicit.txt", "-Qqe"), ("aur.txt", "-Qqm")):
        p = sh.run(["pacman", flag])
        # pacman -Qqm exits 1 when there are no foreign packages
        body = (p.stdout or "").encode()
        rep.files += 1
        rep.bytes += len(body)
        if not ctx.dry:
            out = ctx.data / "packages" / name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(body)
    return rep


def run(data: Path, only: set[str] | None = None, dry: bool = False) -> tuple[int, dict]:
    """Exit code and a JSON-able result"""
    st = state.load()
    if st.get("paused"):
        reason = st.get("paused_reason") or "原因未知"
        return 3, {"error": f"自动抓取已暂停: {reason}; 确认系统正常后运行 hako ack"}
    if not gitstore.is_repo(data):
        return 1, {"error": f"{data} 不是数据仓库, 先运行 hako init"}
    host = socket.gethostname()
    ctx = Ctx(Path.home(), data, dry)
    reports = []
    for item in manifest.load(manifest.manifest_path(data)):
        if (only and item.module not in only) or not item.on_host(host):
            continue
        rep = Report(item.id, item.module)
        CAPTURERS[item.kind](item, ctx, rep)
        reports.append(rep)
    if not only or "packages" in only:
        reports.append(capture_packages(ctx))
    result = {"dry_run": dry, "commit": None, "warnings": [], "items": [asdict(r) for r in reports]}
    if dry:
        return 0, result
    if gitstore.head(data) and not gitstore.dirty(data, ignore=("meta.json",)):
        return 0, result
    now = datetime.now(UTC).replace(microsecond=0)
    meta = {
        "host": host,
        "kernel": platform.release(),
        "captured_at": now.isoformat(),
        "boot_id": health.read_boot_id(),
    }
    (data / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    sha = gitstore.commit_all(data, f"capture {host} {meta['captured_at']}")
    result["commit"] = sha
    if sha:
        st["health"][sha] = {"captured_at": meta["captured_at"], "healthy_boots": []}
        state.save(st)
        if gitstore.has_remote(data):
            err = gitstore.push(data)
            if err:
                result["warnings"].append(f"推送失败, 已保留本地提交: {err}")
    return 0, result


def format_text(result: dict) -> str:
    if "error" in result:
        return result["error"]
    lines = []
    for it in result["items"]:
        lines.append(f"{it['id']:<20} 文件 {it['files']:>4}  {it['bytes']:>9} 字节")
        lines += [f"  密钥命中, 未写入: {s}" for s in it["secrets"]]
        lines += [f"  跳过: {s}" for s in it["skipped"]]
    lines += [f"警告: {w}" for w in result.get("warnings", [])]
    if result["dry_run"]:
        lines.append("(dry-run, 没有写入任何东西)")
    elif result["commit"]:
        lines.append(f"已提交 {result['commit'][:8]}")
    else:
        lines.append("没有变化, 不提交")
    return "\n".join(lines)
