"""Stat cache of $HOME files ($XDG_CACHE_HOME/hako/hashes.json, mode 600)

A preview should not read and hash files that did not change since the last run. Each entry is
keyed by the absolute path and holds (size, mtime_ns, ctime_ns, inode) with what hako computed from
the file: the git blob id of what capture would store and the secret hits. Blob items keep one
digest over all their members. Only hashes, sizes and pattern names are kept, never contents.
A file touched less than RACY_NS ago is not cached (its mtime may not move on the next write)
"""

import hashlib
import json
import os
import threading
import time
from pathlib import Path

VERSION = 1
RACY_NS = 2_000_000_000


def path() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "hako" / "hashes.json"


def git_blob_id(data: bytes) -> str:
    """The sha1 git gives this content (`git hash-object`)"""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def stamp(st: os.stat_result) -> list[int]:
    return [st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino]


def _racy(st: os.stat_result, now_ns: int) -> bool:
    # like git's racy-index check: a write in the same mtime tick could leave the stamp unchanged
    return now_ns - st.st_mtime_ns < RACY_NS


class Cache:
    """Loaded once per run, saved once at its end; safe to use from worker threads"""

    def __init__(self, file: Path | None = None) -> None:
        self.file = file or path()
        self.files: dict[str, list] = {}
        self.blobs: dict[str, dict] = {}
        self.hits = self.misses = 0
        self._now = time.time_ns()
        self._lock = threading.Lock()
        self._dirty = False
        self._seen: set[str] = set()
        try:
            body = json.loads(self.file.read_text(encoding="utf-8"))
            if body.get("version") == VERSION:
                self.files = body.get("files") or {}
                self.blobs = body.get("blobs") or {}
        except (OSError, ValueError, AttributeError):
            pass

    # files: entry = [size, mtime, ctime, ino, scan, git_id | None, out_bytes, hits, redacted]
    def get_file(self, p: Path, st: os.stat_result, scan: bool) -> tuple | None:
        key = str(p)
        self._seen.add(key)
        e = self.files.get(key)
        if e and e[:4] == stamp(st) and e[4] == scan:
            self.hits += 1
            return e[5], e[6], e[7], e[8]
        self.misses += 1
        return None

    def put_file(self, p: Path, st: os.stat_result, scan: bool, value: tuple) -> None:
        if _racy(st, self._now):
            return
        with self._lock:
            self.files[str(p)] = [*stamp(st), scan, *value]
            self._dirty = True

    # blobs: one digest per item over the stamps of every member
    @staticmethod
    def fingerprint(pairs: list[tuple[str, Path]], scan: bool) -> tuple[str | None, list]:
        """sha256 over (archive path, stamp) of every member; None when one is racy or gone"""
        h = hashlib.sha256(b"scan" if scan else b"noscan")
        now, sizes = time.time_ns(), []
        for arc, p in pairs:
            try:
                st = p.stat()
            except OSError:
                return None, []
            if _racy(st, now):
                return None, []
            h.update(json.dumps([arc, *stamp(st)]).encode())
            sizes.append(st.st_size)
        return h.hexdigest(), sizes

    def get_blob(self, item_id: str, fp: str | None) -> dict | None:
        self._seen.add("blob:" + item_id)
        e = self.blobs.get(item_id)
        if fp and e and e.get("fp") == fp:
            self.hits += 1
            return e
        self.misses += 1
        return None

    def put_blob(self, item_id: str, fp: str | None, value: dict) -> None:
        if not fp:
            return
        with self._lock:
            self.blobs[item_id] = {"fp": fp, **value}
            self._dirty = True

    def prune(self) -> None:
        """After a full run: forget files and blobs this run did not look at"""
        with self._lock:
            files = {k: v for k, v in self.files.items() if k in self._seen}
            blobs = {k: v for k, v in self.blobs.items() if "blob:" + k in self._seen}
            if len(files) != len(self.files) or len(blobs) != len(self.blobs):
                self.files, self.blobs, self._dirty = files, blobs, True

    def save(self) -> None:
        if not self._dirty:
            return
        body = {"version": VERSION, "files": self.files, "blobs": self.blobs}
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = self.file.with_suffix(f".{os.getpid()}.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(body, f, separators=(",", ":"))
            tmp.replace(self.file)
        except OSError:
            pass  # a cache that can't be written just means the next run hashes again
