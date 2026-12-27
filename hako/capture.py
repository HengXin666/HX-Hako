"""Mirror manifest items from $HOME into the data repo and commit"""

import json
import platform
import shlex
import socket
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from . import blob, config, gh, gitstore, health, index, manifest, secrets, sh, state, stores
from .manifest import Item

if TYPE_CHECKING:
    from hx_git_db import DataBase

CODE_CLIS = ("code", "code-oss", "codium")


def code_cli() -> str | None:
    """The VS Code CLI of whichever variant is installed"""
    return next((c for c in CODE_CLIS if sh.which(c)), None)


def expand(cmd: str, **values: str) -> str | None:
    """Fill {code} and the given placeholders; None when {code} is needed but missing"""
    if "{code}" in cmd:
        cli = code_cli()
        if not cli:
            return None
        cmd = cmd.replace("{code}", cli)
    for key, val in values.items():
        cmd = cmd.replace("{" + key + "}", shlex.quote(val))
    return cmd


@dataclass
class Report:
    id: str
    module: str
    files: int = 0
    bytes: int = 0
    secrets: list[str] = field(default_factory=list)
    redacted: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    changed: bool = False
    required: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Ctx:
    home: Path
    data: Path
    dry: bool
    blob_repo: str | None = None
    # blob id -> [(archive path, bytes)] of this run, for index.json
    blob_members: dict = field(default_factory=dict)


def _current(dest: Path) -> dict[str, bytes]:
    if not dest.is_dir():
        return {}
    return {p.relative_to(dest).as_posix(): p.read_bytes() for p in dest.rglob("*") if p.is_file()}


def mirror(dest: Path, want: dict[str, bytes], dry: bool = False) -> bool:
    """Make dest hold exactly want, deleting stale files; True when anything differs"""
    changed = _current(dest) != want
    if dry or not changed:
        return changed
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
    return True


def _redact(item: Item, rep: Report, rel: str, data: bytes) -> bytes | None:
    """Secret values become a marker; a file that can't be redacted (a private key) is dropped"""
    if not item.secret_scan:
        return data
    out, hits = secrets.redact(data)
    if out is None:
        rep.secrets.append(f"{rel}: {', '.join(hits)}")
    elif hits:
        rep.redacted.append(f"{rel}: {', '.join(hits)}")
    return out


def _collect(item: Item, rep: Report, pairs: list[tuple[str, Path]]) -> dict[str, bytes]:
    want = {}
    for rel, path in pairs:
        try:
            data = path.read_bytes()
        except OSError as e:
            rep.skipped.append(f"{rel}: 读不了 ({e.strerror})")
            continue
        data = _redact(item, rep, rel, data)
        if data is None:
            continue
        want[rel] = data
        rep.files += 1
        rep.bytes += len(data)
    return want


def capture_dir(item: Item, ctx: Ctx, rep: Report) -> None:
    src = manifest.resolve_src(item, ctx.home)
    root = ctx.home / src
    if not root.is_dir():
        rep.skipped.append(f"~/{src} 不存在")
        return
    rels = manifest.walk(root, item.include, item.exclude)
    want = _collect(item, rep, [(r, root / r) for r in rels])
    rep.changed = mirror(ctx.data / "files" / item.id, want, ctx.dry)


def capture_file(item: Item, ctx: Ctx, rep: Report) -> None:
    src = manifest.resolve_src(item, ctx.home)
    path = ctx.home / src
    if not path.is_file():
        rep.skipped.append(f"~/{src} 不存在")
        return
    if manifest.is_excluded(src, manifest.GLOBAL_EXCLUDE + item.exclude):
        rep.skipped.append(f"~/{src} 在排除表里")
        return
    want = _collect(item, rep, [(path.name, path)])
    rep.changed = mirror(ctx.data / "files" / item.id, want, ctx.dry)


def _write_if_changed(out: Path, body: bytes, dry: bool) -> bool:
    if out.is_file() and out.read_bytes() == body:
        return False
    if not dry:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
    return True


def capture_links(item: Item, ctx: Ctx, rep: Report) -> None:
    src = manifest.resolve_src(item, ctx.home)
    root = ctx.home / src
    if not root.is_dir():
        rep.skipped.append(f"~/{src} 不存在")
        return
    links = {p.name: str(p.readlink()) for p in sorted(root.iterdir()) if p.is_symlink()}
    body = (json.dumps(links, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    rep.files, rep.bytes = len(links), len(body)
    rep.changed = _write_if_changed(ctx.data / "links" / f"{item.id}.json", body, ctx.dry)


def capture_command(item: Item, ctx: Ctx, rep: Report) -> None:
    cmd = expand(item.capture)
    if cmd is None:
        rep.skipped.append(f"缺少 VS Code 命令 ({'/'.join(CODE_CLIS)})")
        return
    tool = shlex.split(cmd)[0]
    if not sh.which(tool):
        rep.skipped.append(f"缺少命令 {tool}")
        return
    p = sh.shell(cmd)
    if p.returncode:
        rep.skipped.append(f"{cmd} 失败: {(p.stderr or '').strip()[:200]}")
        return
    want = _collect_bytes(item, rep, item.output, p.stdout.encode())
    rep.changed = mirror(ctx.data / "commands" / item.id, want, ctx.dry)


def capture_blob(item: Item, ctx: Ctx, rep: Report) -> None:
    """Upload only when the content hash moved; the tarball itself never enters git"""
    pairs, missing = blob.gather(item, ctx.home)
    if missing:
        rep.skipped.append(f"{' '.join(missing)} 不存在, 保留旧的指针")
        return
    sha, kept, total, rep.secrets = blob.digest(item, pairs)
    rep.files, rep.bytes = len(kept), total
    ctx.blob_members[item.id] = [(arc, path.stat().st_size) for arc, path in kept]
    old = blob.read_pointer(ctx.data, item.id)
    # moving an item to another store uploads it again even when the content is the same
    rep.changed = not old or old.get("sha256") != sha or stores.of(old) != item.store
    why = stores.unavailable(item.store, ctx.blob_repo) if rep.changed else None
    if why:
        rep.changed = False
        where = stores.LABELS[item.store]
        rep.warnings.append(f"{item.id}: {why}, 大文件没上传到 {where}, 保留旧的指针")
        return
    if ctx.dry or not rep.changed:
        return
    asset = blob.asset_name(item.id, sha)
    with tempfile.TemporaryDirectory(prefix="hako-blob-") as tmp:
        out = Path(tmp) / asset
        blob.build_tar(kept, out)
        where, err = stores.put(item.store, item.id, out, ctx.blob_repo)
    if err:
        rep.changed = False
        rep.warnings.append(f"{item.id}: 上传失败, 保留旧的指针: {err}")
        return
    now = datetime.now(UTC).replace(microsecond=0).isoformat()
    ptr = {"sha256": sha, "bytes": total, "asset": asset, "files": len(kept), "captured_at": now}
    blob.write_pointer(ctx.data, item.id, {**ptr, **where})


def _collect_bytes(item: Item, rep: Report, name: str, data: bytes) -> dict[str, bytes]:
    data = _redact(item, rep, name, data)
    if data is None:
        return {}
    rep.files, rep.bytes = 1, len(data)
    return {name: data}


CAPTURERS = {
    "dir": capture_dir,
    "file": capture_file,
    "links": capture_links,
    "command": capture_command,
    "blob": capture_blob,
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
        rep.changed |= _write_if_changed(ctx.data / "packages" / name, body, ctx.dry)
    return rep


def run(remote: config.Remote, only: set[str] | None = None, dry: bool = False) -> tuple[int, dict]:
    """Exit code and a JSON-able result; works in a temp clone that is pushed and deleted"""
    st = state.load()
    if st.get("paused"):
        reason = st.get("paused_reason") or "原因未知"
        return 3, {"error": f"自动抓取已暂停: {reason}; 确认系统正常后运行 hako ack", "code": 3}
    if not remote.url:
        return 1, {"error": "还没有配置数据仓库, 先运行 hako init <仓库地址>", "code": 1}
    with gitstore.session(remote.url, remote.branch, write=not dry) as s:
        result, meta = _capture(s.db, Ctx(Path.home(), s.path, dry, gh.slug(remote.url)), only)
    result["warnings"] += s.warnings
    if dry:
        return 0, result
    st["last_capture_at"] = meta["captured_at"]
    sha = result["commit"] = s.final(result["commit"])
    if sha:
        st["health"][sha] = {"captured_at": meta["captured_at"], "healthy_boots": []}
    state.save(st)
    return 0, result


def _capture(db: "DataBase", ctx: Ctx, only: set[str] | None) -> tuple[dict, dict]:
    data = ctx.data
    host = socket.gethostname()
    reports = []
    items = [i for i in manifest.load(manifest.manifest_path(data)) if i.on_host(host)]
    for item in items:
        if only and item.module not in only:
            continue
        rep = Report(item.id, item.module, required=item.required)
        CAPTURERS[item.kind](item, ctx, rep)
        reports.append(rep)
    if not only or "packages" in only:
        reports.append(capture_packages(ctx))
    warnings = [w for r in reports for w in r.warnings]
    result = {"dry_run": ctx.dry, "commit": None, "warnings": warnings}
    result["items"] = [asdict(r) for r in reports]
    meta = {"captured_at": datetime.now(UTC).replace(microsecond=0).isoformat()}
    if ctx.dry or (
        db.head()
        and (data / index.NAME).is_file()
        and not gitstore.dirty(db, ignore=("meta.json", index.NAME))
    ):
        return result, meta
    meta = {"host": host, "kernel": platform.release(), **meta, "boot_id": health.read_boot_id()}
    (data / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    index.write(data, index.build(data, result["items"], items, ctx.blob_members, meta))
    result["commit"] = db.commit(f"capture {host} {meta['captured_at']}")
    return result, meta


def format_text(result: dict) -> str:
    if "error" in result:
        return result["error"]
    lines = []
    for it in result["items"]:
        mark = " 有变化" if it.get("changed") else ""
        lines.append(f"{it['id']:<20} 文件 {it['files']:>4}  {it['bytes']:>9} 字节{mark}")
        lines += [f"  密钥命中, 未写入: {s}" for s in it["secrets"]]
        lines += [f"  密钥值已换成占位符: {s}" for s in it.get("redacted", [])]
        lines += [f"  跳过: {s}" for s in it["skipped"]]
    lines += [f"警告: {w}" for w in result.get("warnings", [])]
    if result["dry_run"]:
        lines.append("(dry-run, 没有写入任何东西)")
    elif result["commit"]:
        lines.append(f"已提交 {result['commit'][:8]}")
    else:
        lines.append("没有变化, 不提交")
    return "\n".join(lines)
