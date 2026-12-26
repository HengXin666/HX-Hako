"""hako show: what a snapshot holds (index.json), and one file's content from it

The listing of a commit never changes, so it is cached in ~/.local/state/hako/index-<sha>.json
(last KEEP); with the history cache a repeat `show` answers without the network
"""

import base64
import json
import sys
from pathlib import Path

from . import cache, config, gitstore, index, manifest, secrets, state

KEEP = 5
TEXT_CAP = 256 * 1024
BLOB_MSG = "这个文件在大文件包里 (Release 资产), 不在 git 中, 不能直接查看"


def cache_path(sha: str) -> Path:
    return state.state_dir() / f"index-{sha}.json"


def _save(result: dict) -> None:
    state.write_json(cache_path(result["sha"]), result)
    old = sorted(state.state_dir().glob("index-*.json"), key=lambda p: p.stat().st_mtime)
    for p in old[:-KEEP]:
        p.unlink(missing_ok=True)


def _good_tags(tags: list[str]) -> bool:
    return any(t.startswith(cache.GOOD) for t in tags)


def _offline(remote: config.Remote, at: str | None) -> dict | None:
    """The cached listing when the history cache can name the commit"""
    hist = cache.load(remote.url, remote.branch)
    if not hist:
        return None
    commits = hist.get("commits", [])
    if at:
        hits = [c for c in commits if (len(at) >= 7 and c["sha"].startswith(at)) or at in c["tags"]]
        sha = hits[0]["sha"] if len(hits) == 1 else None
    else:
        sha = (hist.get("newest_good") or hist.get("head") or {}).get("sha")
    path = cache_path(sha) if sha else None
    if not path or not path.is_file():
        return None
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    row = next((c for c in commits if c["sha"] == sha), None)
    if row:
        result["is_good"] = _good_tags(row["tags"])
    return {**result, "cached": True}


def _resolve(repo: Path, at: str | None) -> tuple[str, str]:
    if at:
        try:
            return gitstore.rev_commit(repo, at), at
        except gitstore.GitError:
            raise gitstore.GitError(f"找不到版本 {at}") from None
    good = gitstore.tags(repo, cache.GOOD)
    if good:
        return gitstore.rev_commit(repo, good[0]), good[0]
    if not gitstore.head(repo):
        raise gitstore.GitError("数据分支还没有任何提交")
    return gitstore.rev_commit(repo, "HEAD"), "HEAD"


def _manifest_at(repo: Path, sha: str) -> dict:
    raw = gitstore.show(repo, sha, "hako.toml")
    try:
        return {i.id: i for i in manifest.parse(raw)} if raw else {}
    except manifest.ManifestError:
        return {}


def fallback_items(repo: Path, sha: str) -> list[dict]:
    """Snapshots from before index.json: paths from ls-tree, bytes unknown"""
    known = _manifest_at(repo, sha)
    rows: dict[str, dict] = {}

    def add(iid: str, kind: str, rel: str | None) -> None:
        it = known.get(iid)
        kind = it.kind if it else kind
        module = it.module if it else {"packages": "packages", "meta": "meta"}.get(kind, "")
        row = rows.setdefault(iid, {"id": iid, "module": module, "kind": kind, "files": []})
        row.update(required=bool(it and it.required), store=index.store_of(iid, kind))
        if rel is not None:
            row["files"].append({"path": rel, "bytes": None, "sha256": None, "text": None})

    for p in gitstore.ls_tree(repo, sha):
        parts = p.split("/", 2)
        if parts[0] in ("files", "commands") and len(parts) == 3:
            add(parts[1], "dir" if parts[0] == "files" else "command", parts[2])
        elif parts[0] == "links" and len(parts) == 2:
            add(parts[1].removesuffix(".json"), "links", parts[1])
        elif parts[0] == "blobs" and len(parts) == 2:
            add(parts[1].removesuffix(".json"), "blob", None)
        elif parts[0] == "packages":
            add("packages", "packages", p.split("/", 1)[1])
        elif len(parts) == 1 and p != index.NAME:
            add("_meta", "meta", p)
    for row in rows.values():
        row.update(bytes=None, blob=None, secret_skipped=[], skipped=[])
    return list(rows.values())


def summary(items: list[dict]) -> dict:
    real = [it for it in items if it.get("kind") != "meta"]
    sizes = [it.get("bytes") for it in real]
    return {
        "items": len(real),
        "files": sum(len(it.get("files") or []) for it in real),
        "bytes": None if None in sizes else sum(sizes),
        "secret_skipped": sum(len(it.get("secret_skipped") or []) for it in real),
    }


def listing(repo: Path, at: str | None) -> dict:
    sha, label = _resolve(repo, at)
    info = gitstore.commit_info(repo, sha) or {}
    raw = gitstore.show(repo, sha, index.NAME)
    try:
        idx = json.loads(raw) if raw else None
    except ValueError:
        idx = None
    items = idx.get("items", []) if idx else fallback_items(repo, sha)
    return {
        "rev": label,
        "sha": sha,
        "is_good": _good_tags(gitstore.tags_by_commit(repo).get(sha, [])),
        "date": info.get("date"),
        "subject": info.get("subject"),
        "captured_at": idx.get("captured_at") if idx else None,
        "host": idx.get("host") if idx else None,
        "has_index": idx is not None,
        "cached": False,
        "summary": summary(items),
        "items": items,
    }


def _locate(repo: Path, sha: str, spec: str) -> tuple[str, str]:
    """(item id, git path) for ITEM_ID/PATH"""
    iid, _, rel = spec.partition("/")
    if not iid or not rel:
        raise ValueError("--file 要写成 <条目 id>/<条目内路径>, 例如 vscode-user/settings.json")
    raw = gitstore.show(repo, sha, index.NAME)
    items = json.loads(raw).get("items", []) if raw else fallback_items(repo, sha)
    it = next((i for i in items if i.get("id") == iid), None)
    if not it:
        raise ValueError(f"这个快照里没有条目 {iid}")
    if it.get("kind") == "blob":
        raise ValueError(BLOB_MSG)
    return iid, it.get("store", index.store_of(iid, it.get("kind", "dir"))) + rel


def read_file(repo: Path, at: str | None, spec: str, raw: bool) -> dict:
    sha, label = _resolve(repo, at)
    iid, path = _locate(repo, sha, spec)
    data = gitstore.show_bytes(repo, sha, path)
    if data is None:
        raise ValueError(f"快照 {sha[:8]} 里没有 {spec}")
    is_text = secrets.is_text(data)
    if not is_text and not raw:
        raise ValueError(f"{spec} 是二进制文件 ({len(data)} 字节); 要原始内容加 --raw")
    body = data[:TEXT_CAP]
    out = {"rev": label, "sha": sha, "item": iid, "path": spec, "bytes": len(data)}
    out["truncated"] = len(data) > TEXT_CAP
    out["binary"] = not is_text
    if is_text:
        out["text"] = body.decode("utf-8", errors="ignore")
    else:
        out["text"], out["encoding"] = base64.b64encode(body).decode(), "base64"
        out["_raw"] = data
    return out


def run(remote: config.Remote, at=None, file=None, raw=False, refresh=False) -> tuple[int, dict]:
    if not remote.url:
        return 1, {"error": "还没有配置数据仓库, 先运行 hako init <仓库地址>", "code": 1}
    if not file and not refresh:
        hit = _offline(remote, at)
        if hit:
            return 0, hit
    with gitstore.session(remote.url, remote.branch) as s:
        if file:
            return 0, read_file(s.path, at, file, raw)
        result = listing(s.path, at)
    _save(result)
    return 0, result


def _size(n: int | None) -> str:
    return "?" if n is None else f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{n} 字节"


def format_text(result: dict, raw: bool = False) -> str | None:
    if "error" in result:
        return result["error"]
    if "item" in result:
        if result["binary"]:
            sys.stdout.buffer.write(result["_raw"])
            return None
        return result["text"] + ("\n(超过 256 KB, 已截断)" if result["truncated"] else "")
    good = "可靠" if result["is_good"] else "未验证"
    lines = [f"快照 {result['sha'][:8]} ({result['rev']}, {good}) {result.get('date') or ''}"]
    if not result["has_index"]:
        lines.append("(这份快照早于 index.json, 只有文件名, 没有大小)")
    for it in result["items"]:
        lines.append(
            f"{it['id']:<22} {it['module']:<9} {len(it['files']):>4} 个文件  {_size(it['bytes'])}"
        )
        lines += [f"  疑似密钥, 未备份: {x}" for x in it.get("secret_skipped", [])]
    s = result["summary"]
    lines.append(
        f"共 {s['items']} 项 / {s['files']} 个文件 / {_size(s['bytes'])}, "
        f"其中 {s['secret_skipped']} 个文件因疑似密钥未备份"
    )
    return "\n".join(lines)
