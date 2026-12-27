"""Progress events for --json callers (the GUI): one JSON object per line on stderr

stdout keeps exactly one JSON document, the result, so readers of the old contract are unaffected.
Every event line starts with {"event": and carries elapsed seconds since the command started:

  {"event": "progress", "phase": "scan", "done": 3, "total": 24, "files": 120, "bytes": 51234,
   "module": "vscode", "item": "vscode-user", "eta": 0.8, "elapsed": 0.31, "detail": "..."}
  {"event": "item", "item": {<the item as in the result>}, "done": 4, "total": 24, "elapsed": 0.4}

Off unless enable() was called; emit() is then thread-safe and never raises
"""

import json
import sys
import threading
import time
from typing import TextIO

_lock = threading.Lock()
_out: TextIO | None = None
_t0 = time.monotonic()


def enable(stream: TextIO | None = None, t0: float | None = None) -> None:
    global _out, _t0
    _out = stream or sys.stderr
    if t0 is not None:
        _t0 = t0


def disable() -> None:
    global _out
    _out = None


def enabled() -> bool:
    return _out is not None


def elapsed() -> float:
    return time.monotonic() - _t0


def emit(event: str, **fields) -> None:
    if _out is None:
        return
    body = {"event": event, **{k: v for k, v in fields.items() if v is not None}}
    body["elapsed"] = round(elapsed(), 3)
    line = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    with _lock:
        try:
            _out.write(line + "\n")
            _out.flush()
        except (OSError, ValueError):  # the reader went away; the result still matters
            pass


def phase(name: str, detail: str = "", **fields) -> None:
    emit("progress", phase=name, detail=detail or None, **fields)


class Tracker:
    """Counts finished items, files and bytes across worker threads and estimates the rest"""

    def __init__(self, total: int, phase: str = "scan") -> None:
        self.total, self.phase = total, phase
        self.done = self.files = self.bytes = 0
        self.started = time.monotonic()
        self._lock = threading.Lock()

    def eta(self) -> float | None:
        if not self.done or self.done >= self.total:
            return 0.0 if self.done >= self.total else None
        spent = time.monotonic() - self.started
        return round(spent / self.done * (self.total - self.done), 2)

    def begin(self, item_id: str, module: str) -> None:
        with self._lock:
            fields = self._fields()
            emit("progress", phase=self.phase, item=item_id, module=module, **fields)

    def finish(self, row: dict) -> None:
        with self._lock:  # held while emitting, so done counts reach the reader in order
            self.done += 1
            self.files += int(row.get("files") or 0)
            self.bytes += int(row.get("bytes") or 0)
            fields = self._fields()
            emit("item", item=row, done=self.done, total=self.total)
            emit(
                "progress", phase=self.phase, item=row.get("id"), module=row.get("module"), **fields
            )

    def _fields(self) -> dict:
        return {
            "done": self.done,
            "total": self.total,
            "files": self.files,
            "bytes": self.bytes,
            "eta": self.eta(),
        }
