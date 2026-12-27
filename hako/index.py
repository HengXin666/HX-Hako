"""index.json at the data branch root: what each item holds, with sizes and hashes

A partial clone (`--filter=blob:none`) cannot list sizes without fetching every blob, so capture
writes this index in every commit and `hako show` reads one small file instead
"""

import hashlib
import json
from pathlib import Path

from . import secrets

NAME = "index.json"
META_FILES = ("hako.toml", "apps.txt", "meta.json")


def store_of(item_id: str, kind: str) -> str:
    """Tree prefix an item's files live under; links keep one file `<id>.json` there"""
    return {
        "dir": f"files/{item_id}/",
        "file": f"files/{item_id}/",
        "command": f"commands/{item_id}/",
        "links": "links/",
        "blob": "blobs/",
        "packages": "packages/",
        "meta": "",
    }.get(kind, f"files/{item_id}/")


def file_entry(rel: str, data: bytes) -> dict:
    return {
        "path": rel,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "text": secrets.is_text(data),
    }


def _walk(root: Path) -> list[dict]:
    if not root.is_dir():
        return []
    paths = sorted(p for p in root.rglob("*") if p.is_file())
    return [file_entry(p.relative_to(root).as_posix(), p.read_bytes()) for p in paths]


def _tree_files(data: Path, item_id: str, kind: str) -> list[dict]:
    if kind == "links":
        p = data / "links" / f"{item_id}.json"
        return [file_entry(p.name, p.read_bytes())] if p.is_file() else []
    if kind == "meta":
        return [file_entry(n, (data / n).read_bytes()) for n in META_FILES if (data / n).is_file()]
    return _walk(data / store_of(item_id, kind))


def read(data: Path) -> dict | None:
    p = data / NAME
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return None


def _blob(data: Path, rep: dict, members: dict, old: dict) -> tuple[dict | None, list[dict]]:
    from . import blob

    ptr = blob.read_pointer(data, rep["id"])
    if not ptr:
        return None, []
    head = {k: ptr.get(k) for k in ("asset", "sha256", "bytes", "files")}
    # added later: which blob store holds it, and its HX-CF-Drive path
    head["store"] = ptr.get("store") or "release"
    if ptr.get("path"):
        head["path"] = ptr["path"]
    if rep["id"] in members:
        files = [
            {"path": a, "bytes": n, "sha256": None, "text": False} for a, n in members[rep["id"]]
        ]
    else:
        files = (old.get(rep["id"]) or {}).get("files", [])
    return head, files


def _rows(reports: list[dict], manifest_items: list, old: dict) -> list[dict]:
    """This run's reports first; items `--only` left out keep the secret hits of the last index"""
    kinds = {i.id: i.kind for i in manifest_items}
    rows = [
        {**r, "kind": kinds.get(r["id"], "packages" if r["id"] == "packages" else "dir")}
        for r in reports
    ]
    seen = {r["id"] for r in rows}
    for i in manifest_items:
        if i.id not in seen:
            prev = old.get(i.id) or {}
            rows.append(
                {
                    "id": i.id,
                    "module": i.module,
                    "kind": i.kind,
                    "required": i.required,
                    "secrets": prev.get("secret_skipped", []),
                    "skipped": [],
                }
            )
    if "packages" not in seen:
        rows.append({"id": "packages", "module": "packages", "kind": "packages"})
    return [*rows, {"id": "_meta", "module": "meta", "kind": "meta"}]


def build(data: Path, reports: list[dict], manifest_items: list, members: dict, meta: dict) -> dict:
    """reports: capture's item dicts (id, module, required, secrets, skipped)"""
    prev = read(data) or {}
    old = {it["id"]: it for it in prev.get("items", []) if isinstance(it, dict) and "id" in it}
    items = []
    for rep in _rows(reports, manifest_items, old):
        kind = rep["kind"]
        blob_head, files = None, []
        if kind == "blob":
            blob_head, files = _blob(data, rep, members, old)
        else:
            files = _tree_files(data, rep["id"], kind)
        items.append(
            {
                "id": rep["id"],
                "module": rep["module"],
                "kind": kind,
                "required": bool(rep.get("required")),
                "store": store_of(rep["id"], kind),
                "files": files,
                "bytes": blob_head["bytes"] if blob_head else sum(f["bytes"] for f in files),
                "blob": blob_head,
                "secret_skipped": list(rep.get("secrets", [])),
                "redacted": list(rep.get("redacted", [])),
                "skipped": list(rep.get("skipped", [])),
            }
        )
    return {"captured_at": meta.get("captured_at"), "host": meta.get("host"), "items": items}


def write(data: Path, body: dict) -> None:
    text = json.dumps(body, indent=1, ensure_ascii=False, sort_keys=False) + "\n"
    (data / NAME).write_text(text, encoding="utf-8")
