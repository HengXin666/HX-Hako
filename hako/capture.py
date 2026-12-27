"""Mirror manifest items from $HOME into the data repo and commit"""

import json
import os
import platform
import shlex
import socket
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from . import (
    blob,
    config,
    gh,
    gitstore,
    hashcache,
    health,
    index,
    manifest,
    progress,
    secrets,
    sh,
    snapshot,
    state,
    stores,
)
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
    """data is the temp clone; a preview has none and compares against snap (snapshot.json)"""

    home: Path
    data: Path | None
    dry: bool
    blob_repo: str | None = None
    # blob id -> [(archive path, bytes)] of this run, for index.json
    blob_members: dict = field(default_factory=dict)
    snap: dict | None = None
    hashes: hashcache.Cache | None = None

    def stored(self, prefix: str) -> dict[str, str]:
        """{path under prefix: git blob id} in the snapshot"""
        tree = (self.snap or {}).get("tree") or {}
        return {k[len(prefix) :]: v for k, v in tree.items() if k.startswith(prefix)}

    def stored_id(self, rel: str) -> str | None:
        return ((self.snap or {}).get("tree") or {}).get(rel)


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


def _digest_one(item: Item, path: Path, cache: hashcache.Cache | None) -> tuple:
    """(git id of what capture would store or None when dropped, its bytes, hits, redacted)"""
    st = path.stat()
    if cache:
        hit = cache.get_file(path, st, item.secret_scan)
        if hit:
            return hit
    data = path.read_bytes()
    if not item.secret_scan:
        value = (hashcache.git_blob_id(data), len(data), [], [])
    else:
        out, hits = secrets.redact(data)
        if out is None:
            value = (None, 0, hits, [])
        else:
            value = (hashcache.git_blob_id(out), len(out), [], hits)
    if cache:
        cache.put_file(path, st, item.secret_scan, value)
    return value


def _collect_ids(item: Item, rep: Report, pairs: list, cache) -> dict[str, str]:
    """_collect for a preview: git ids instead of bytes, unchanged files answered by the cache"""
    want = {}
    for rel, path in pairs:
        try:
            gid, n, hits, redacted = _digest_one(item, path, cache)
        except OSError as e:
            rep.skipped.append(f"{rel}: 读不了 ({e.strerror})")
            continue
        if gid is None:
            rep.secrets.append(f"{rel}: {', '.join(hits)}")
            continue
        if redacted:
            rep.redacted.append(f"{rel}: {', '.join(redacted)}")
        want[rel] = gid
        rep.files += 1
        rep.bytes += n
    return want


def _take(item: Item, ctx: Ctx, rep: Report, pairs: list, where: str) -> None:
    """Collect pairs and set rep.changed against the clone (mirroring it) or the snapshot"""
    if ctx.data is None:
        rep.changed = _collect_ids(item, rep, pairs, ctx.hashes) != ctx.stored(f"{where}/")
        return
    want = _collect(item, rep, pairs)
    rep.changed = mirror(ctx.data / where, want, ctx.dry)


def capture_dir(item: Item, ctx: Ctx, rep: Report) -> None:
    src = manifest.resolve_src(item, ctx.home)
    root = ctx.home / src
    if not root.is_dir():
        rep.skipped.append(f"~/{src} 不存在")
        return
    rels = manifest.walk(root, item.include, item.exclude)
    _take(item, ctx, rep, [(r, root / r) for r in rels], f"files/{item.id}")


def capture_file(item: Item, ctx: Ctx, rep: Report) -> None:
    src = manifest.resolve_src(item, ctx.home)
    path = ctx.home / src
    if not path.is_file():
        rep.skipped.append(f"~/{src} 不存在")
        return
    if manifest.is_excluded(src, manifest.GLOBAL_EXCLUDE + item.exclude):
        rep.skipped.append(f"~/{src} 在排除表里")
        return
    _take(item, ctx, rep, [(path.name, path)], f"files/{item.id}")


def _write_if_changed(out: Path, body: bytes, dry: bool, ctx: Ctx | None = None) -> bool:
    if ctx is not None and ctx.data is None:  # preview: compare with the snapshot's id
        return ctx.stored_id(out.as_posix()) != hashcache.git_blob_id(body)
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
    rep.changed = _write_if_changed(_rel(ctx, f"links/{item.id}.json"), body, ctx.dry, ctx)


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
    if ctx.data is None:
        ids = {k: hashcache.git_blob_id(v) for k, v in want.items()}
        rep.changed = ids != ctx.stored(f"commands/{item.id}/")
        return
    rep.changed = mirror(ctx.data / "commands" / item.id, want, ctx.dry)


def _rel(ctx: Ctx, rel: str) -> Path:
    """A tree path: in the clone, or bare (relative) for a preview"""
    return ctx.data / rel if ctx.data is not None else Path(rel)


def capture_blob(item: Item, ctx: Ctx, rep: Report) -> None:
    """Upload only when the content hash moved; the tarball itself never enters git"""
    pairs, missing = blob.gather(item, ctx.home)
    if missing:
        rep.skipped.append(f"{' '.join(missing)} 不存在, 保留旧的指针")
        return
    sha, kept, total, rep.secrets = _blob_digest(item, pairs, ctx.hashes)
    rep.files, rep.bytes = len(kept), total
    ctx.blob_members[item.id] = [(arc, path.stat().st_size) for arc, path in kept]
    if ctx.data is None:
        old = ((ctx.snap or {}).get("pointers") or {}).get(item.id)
    else:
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


def _blob_digest(item: Item, pairs: list, cache: hashcache.Cache | None) -> tuple:
    """blob.digest, skipped when no member's (size, mtime, ctime, inode) moved since last time"""
    fp = None
    if cache:
        fp, _ = cache.fingerprint(pairs, item.secret_scan)
        hit = cache.get_blob(item.id, fp)
        if hit:
            keep = set(hit["kept"])
            kept = [(arc, p) for arc, p in pairs if arc in keep]
            return hit["sha256"], kept, hit["bytes"], list(hit["secrets"])
    sha, kept, total, hits = blob.digest(item, pairs)
    if cache:
        value = {"sha256": sha, "kept": [a for a, _ in kept], "bytes": total, "secrets": hits}
        cache.put_blob(item.id, fp, value)
    return sha, kept, total, hits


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
        rep.changed |= _write_if_changed(_rel(ctx, f"packages/{name}"), body, ctx.dry, ctx)
    return rep


WORKERS = 4
# started first: they mostly wait on a child process (code, pacman) or hash big files
_SLOW_KINDS = ("command", "blob")


def _workers() -> int:
    try:
        return max(1, int(os.environ.get("HAKO_WORKERS", "")))
    except ValueError:
        return WORKERS


def scan(items: list[Item], ctx: Ctx, only: set[str] | None) -> list[Report]:
    """Every item's Report in manifest order (packages last); items run on a small thread pool

    Items write to disjoint paths (files/<id>, commands/<id>, links/<id>.json, blobs/<id>.json,
    packages/), so they are independent; a progress event goes out as each one finishes
    """
    jobs: list[Item | None] = [i for i in items if not only or i.module in only]
    if not only or "packages" in only:
        jobs.append(None)  # pacman lists
    tracker = progress.Tracker(len(jobs))
    progress.phase("scan", f"扫描 {len(jobs)} 个条目", done=0, total=len(jobs))
    stop = threading.Event()

    def one(item: Item | None) -> Report:
        if stop.is_set():
            raise KeyboardInterrupt
        if item is None:
            tracker.begin("packages", "packages")
            rep = capture_packages(ctx)
        else:
            tracker.begin(item.id, item.module)
            rep = Report(item.id, item.module, required=item.required)
            CAPTURERS[item.kind](item, ctx, rep)
        tracker.finish(asdict(rep))
        return rep

    slow = sorted(
        range(len(jobs)), key=lambda k: not (jobs[k] is None or jobs[k].kind in _SLOW_KINDS)
    )
    n = min(_workers(), len(jobs)) or 1
    with sh.cancellable():
        if n == 1:
            return [one(j) for j in jobs]
        ex = ThreadPoolExecutor(max_workers=n, thread_name_prefix="hako-scan")
        try:
            futs = {k: ex.submit(one, jobs[k]) for k in slow}
            return [futs[k].result() for k in range(len(jobs))]
        finally:
            stop.set()  # an error or a cancel: queued items don't start
            ex.shutdown(wait=True, cancel_futures=True)


def run(remote: config.Remote, only: set[str] | None = None, dry: bool = False) -> tuple[int, dict]:
    """Exit code and a JSON-able result; works in a temp clone that is pushed and deleted

    A dry run never clones: it compares against the local snapshot of the branch (snapshot.py)
    """
    st = state.load()
    if st.get("paused"):
        reason = st.get("paused_reason") or "原因未知"
        return 3, {"error": f"自动抓取已暂停: {reason}; 确认系统正常后运行 hako ack", "code": 3}
    if not remote.url:
        return 1, {"error": "还没有配置数据仓库, 先运行 hako init <仓库地址>", "code": 1}
    if dry:
        return 0, preview(remote, only)
    progress.phase("clone", "克隆数据分支")
    hashes = hashcache.Cache()
    with gitstore.session(remote.url, remote.branch, write=True) as s:
        ctx = Ctx(Path.home(), s.path, False, gh.slug(remote.url), hashes=hashes)
        result, meta = _capture(s.db, ctx, only)
        if result["commit"]:
            progress.phase("push", "推送提交")
    hashes.save()
    result["warnings"] += s.warnings
    st["last_capture_at"] = meta["captured_at"]
    sha = result["commit"] = s.final(result["commit"])
    if sha:
        st["health"][sha] = {"captured_at": meta["captured_at"], "healthy_boots": []}
    state.save(st)
    progress.phase("done")
    return 0, result


def _check_remote(remote: config.Remote, out: dict) -> threading.Thread:
    def go() -> None:
        # the timeout kills git, so no orphan outlives the preview (e.g. one waiting on a prompt)
        out["head"], out["error"] = snapshot.remote_head(remote.url, remote.branch, REMOTE_CHECK_S)

    t = threading.Thread(target=go, name="hako-ls-remote", daemon=True)
    t.start()
    return t


def _items(snap: dict) -> list[Item]:
    text = snap.get("manifest")
    if text is None:
        items = manifest.load(manifest.DEFAULT_MANIFEST)
    else:
        items = manifest.parse(text, "hako.toml")
    host = socket.gethostname()
    return [i for i in items if i.on_host(host)]


REMOTE_CHECK_S = 6.0


def preview(remote: config.Remote, only: set[str] | None) -> dict:
    """capture --dry-run: what a capture would change, against the last snapshot it knows

    Warm: snapshot.json is there, so no clone; one `git ls-remote` runs beside the scan and the
    scan is redone against a fresh snapshot only when another machine moved the branch.
    Cold (first preview here): fetch the snapshot first, a few small blobs and no checkout
    """
    progress.phase("snapshot", "读上次快照的清单")
    warnings: list[str] = []
    snap = snapshot.load(remote.url, remote.branch)
    check: dict = {}
    thread = None
    source = "cache"
    if snap is None:
        source = "remote"
        progress.phase("remote", "本机还没有上次快照的清单, 从数据仓库取一份")
        snap = snapshot.fetch(remote.url, remote.branch)
        check = {"head": snap.get("head"), "error": None}
    else:
        thread = _check_remote(remote, check)
    hashes = hashcache.Cache()
    reports = _preview_scan(snap, hashes, remote, only)
    if thread is not None:
        progress.phase("verify", "确认远端没有更新的快照")
        thread.join(REMOTE_CHECK_S + 2)
        if thread.is_alive() or check.get("error"):
            why = "超时" if thread.is_alive() else check["error"].splitlines()[-1]
            warnings.append(
                f"没连上数据仓库 ({why}), 按本机记下的快照 {(snap.get('head') or '')[:8]} 比较"
            )
        elif check.get("head") != snap.get("head"):
            progress.phase("remote", "别的机器推送了新快照, 取最新的清单再比较一次")
            snap = snapshot.fetch(remote.url, remote.branch)
            source = "remote"
            reports = _preview_scan(snap, hashes, remote, only)
    if not only:
        hashes.prune()
    hashes.save()
    if not snap.get("head"):
        warnings.append("数据分支还没有快照, 所有条目都算有变化")
    result = {"dry_run": True, "commit": None}
    result["warnings"] = [w for r in reports for w in r.warnings] + warnings
    result["items"] = [asdict(r) for r in reports]
    result["base"] = {
        "sha": snap.get("head"),
        "source": source,
        "refreshed_at": snap.get("refreshed_at"),
        "verified": thread is None or (not thread.is_alive() and not check.get("error")),
    }
    progress.phase("done")
    return result


def _preview_scan(snap: dict, hashes, remote: config.Remote, only: set[str] | None) -> list:
    ctx = Ctx(Path.home(), None, True, gh.slug(remote.url), snap=snap, hashes=hashes)
    return scan(_items(snap), ctx, only)


def _capture(db: "DataBase", ctx: Ctx, only: set[str] | None) -> tuple[dict, dict]:
    data = ctx.data
    host = socket.gethostname()
    items = [i for i in manifest.load(manifest.manifest_path(data)) if i.on_host(host)]
    reports = scan(items, ctx, only)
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
    progress.phase("commit", "写索引并提交")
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
        base = result.get("base") or {}
        if base.get("sha"):
            where = "本机记下的" if base.get("source") == "cache" else "刚从远端取的"
            lines.append(f"对比的是{where}快照 {base['sha'][:8]}")
        lines.append("(dry-run, 没有写入任何东西)")
    elif result["commit"]:
        lines.append(f"已提交 {result['commit'][:8]}")
    else:
        lines.append("没有变化, 不提交")
    return "\n".join(lines)
