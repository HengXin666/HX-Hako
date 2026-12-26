"""Blob items: large, rarely changing files kept as release assets, with a pointer in git

The pointer `blobs/<id>.json` holds a sha256 over the sorted file paths and contents, so the
hash does not depend on tar bytes or mtimes and an unchanged blob is never uploaded again
"""

import hashlib
import json
import tarfile
from pathlib import Path

from . import manifest, secrets
from .manifest import Item


def pointer_path(root: Path, item_id: str) -> Path:
    return root / "blobs" / f"{item_id}.json"


def read_pointer(root: Path, item_id: str) -> dict | None:
    path = pointer_path(root, item_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def write_pointer(root: Path, item_id: str, ptr: dict) -> None:
    path = pointer_path(root, item_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ptr, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sources(item: Item, home: Path) -> list[tuple[str, Path]]:
    """(archive prefix, source path); the prefix is empty for a plain src"""
    if item.members:
        return [(name, home / src) for name, src in item.members]
    return [("", home / manifest.resolve_src(item, home))]


def target(item: Item, home: Path) -> Path:
    """Directory the archive is extracted into"""
    # A plain src is a directory; single files go through members and dest
    return home / (item.dest or manifest.resolve_src(item, home, for_restore=True))


def gather(item: Item, home: Path) -> tuple[list[tuple[str, Path]], list[str]]:
    """Sorted (archive path, file) pairs and the sources that are missing"""
    pairs, missing = [], []
    for prefix, src in sources(item, home):
        if src.is_dir():
            for rel in manifest.walk(src, item.include, item.exclude):
                pairs.append((f"{prefix}/{rel}" if prefix else rel, src / rel))
        elif src.is_file() and prefix:
            pairs.append((prefix, src))
        else:
            missing.append(f"~/{src.relative_to(home)}")
    return sorted(pairs), missing


def digest(item: Item, pairs: list[tuple[str, Path]]) -> tuple[str, list, int, list[str]]:
    """sha256, kept pairs, total bytes and secret hits; text files with secrets are dropped"""
    h = hashlib.sha256()
    kept, total, hits = [], 0, []
    for arc, path in pairs:
        data = path.read_bytes()
        found = secrets.scan(data) if item.secret_scan else []
        if found:
            hits.append(f"{arc}: {', '.join(found)}")
            continue
        h.update(arc.encode() + b"\0" + str(len(data)).encode() + b"\0")
        h.update(data)
        kept.append((arc, path))
        total += len(data)
    return h.hexdigest(), kept, total, hits


def asset_name(item_id: str, sha: str) -> str:
    return f"{item_id}-{sha[:12]}.tar.gz"


def build_tar(pairs: list[tuple[str, Path]], out: Path) -> None:
    with tarfile.open(out, "w:gz") as tf:
        for arc, path in pairs:
            tf.add(path, arcname=arc, recursive=False)


def extract(archive: Path, dest: Path) -> None:
    with tarfile.open(archive, "r:gz") as tf:
        tf.extractall(dest, filter="data")
