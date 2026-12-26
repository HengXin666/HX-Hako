"""A tiny in-process HX-CF-Drive: the REST subset hako's cold storage uses

Instant upload by sha256, one-shot POST /upload, chunked init/chunk/fold/commit, stat, Range
GET capped per response (like the Free plan's ~456 MB), /me, and one-off 429 with Retry-After
"""

import json
import os
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

TOKEN = "hxd_test_" + "s3cr3t" * 4


class Drive:
    def __init__(self, chunk_size: int = 1000, cap: int = 1 << 30) -> None:
        self.chunk_size, self.cap = chunk_size, cap
        self.files: dict[str, bytes] = {}
        self.blobs: dict[str, bytes] = {}
        self.dirs: set[str] = set()
        self.parts: dict[str, dict[int, bytes]] = {}
        self.log: list[tuple[str, str, dict]] = []  # (method, path, headers)
        self.commits: list[dict] = []
        self.throttle = 0  # answer this many requests with 429 first
        self.unavailable = 0  # same with 503
        self.lock = threading.Lock()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
        srv.daemon_threads = True
        self.srv = srv
        self.base = f"http://127.0.0.1:{srv.server_address[1]}"
        self._env = mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"})

    def __enter__(self) -> "Drive":
        self._env.start()
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self._env.stop()

    def node(self, path: str) -> dict | None:
        if path not in self.files:
            return None
        return {
            "id": "n" + str(sorted(self.files).index(path)),
            "name": path.rsplit("/", 1)[-1],
            "kind": "file",
            "size": len(self.files[path]),
        }

    def by_id(self, nid: str) -> str | None:
        return next((p for p in self.files if (self.node(p) or {}).get("id") == nid), None)

    def requests(self, method: str, prefix: str) -> list[tuple[str, str, dict]]:
        """Requests whose path starts with prefix; a prefix without a trailing / matches exactly"""
        exact = not prefix.endswith("/")
        return [
            r
            for r in self.log
            if r[0] == method and (r[1] == prefix if exact else r[1].startswith(prefix))
        ]


def _handler(drive: Drive):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a) -> None:
            pass

        def send(self, code: int, body=None, headers=None) -> None:
            data = body if isinstance(body, bytes) else json.dumps(body or {}).encode()
            self.send_response(code)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def body(self) -> bytes:
            return self.rfile.read(int(self.headers.get("Content-Length") or 0))

        def gate(self) -> tuple[str, dict] | None:
            url = urllib.parse.urlsplit(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
            with drive.lock:
                drive.log.append((self.command, url.path, dict(self.headers)))
                if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                    self.body()
                    self.send(401, {"error": "bad token"})
                    return None
                for attr, code in (("throttle", 429), ("unavailable", 503)):
                    if getattr(drive, attr):
                        setattr(drive, attr, getattr(drive, attr) - 1)
                        self.body()
                        self.send(code, {"error": "slow down"}, {"Retry-After": "1"})
                        return None
            return url.path, q

        def do_GET(self) -> None:
            got = self.gate()
            if not got:
                return
            path, q = got
            if path == "/api/v1/me":
                return self.send(200, {"scopes": ["read", "write"], "rootId": "r"})
            if path == "/api/v1/fs/stat":
                node = drive.node(q.get("path", ""))
                return self.send(200, {"node": node}) if node else self.send(404, {"error": "nf"})
            if path.startswith("/api/v1/files/") and path.endswith("/content"):
                fpath = drive.by_id(path.split("/")[4])
                if fpath is None:
                    return self.send(404, {"error": "nf"})
                data = drive.files[fpath]
                rng = self.headers.get("Range", "")
                start = int(rng[6:].split("-")[0]) if rng.startswith("bytes=") else 0
                end = min(len(data), start + drive.cap) - 1
                hdr = {"Content-Range": f"bytes {start}-{end}/{len(data)}"}
                return self.send(206, data[start : end + 1], hdr)
            self.send(404, {"error": "no route"})

        def do_PUT(self) -> None:
            got = self.gate()
            if not got:
                return
            path, q = got
            if path != "/api/v1/uploads/chunk":
                return self.send(404, {"error": "no route"})
            i, ticket = int(q["i"]), q["ticket"]
            drive.parts.setdefault(ticket, {})[i] = self.body()
            self.send(200, {"receipt": f"r{i}"})

        def do_POST(self) -> None:
            got = self.gate()
            if not got:
                return
            path, q = got
            raw = self.body()
            if path == "/api/v1/upload":
                full = q["path"].rstrip("/") + "/" + q["name"]
                drive.files[full] = raw
                return self.send(200, {"node": drive.node(full)})
            req = json.loads(raw or b"{}")
            if path == "/api/v1/fs/mkdir":
                drive.dirs.add(req["path"])
                return self.send(200, {"node": {"kind": "dir"}})
            if path == "/api/v1/uploads":
                full = req["path"].rstrip("/") + "/" + req["name"]
                if req.get("sha256") in drive.blobs:
                    drive.files[full] = drive.blobs[req["sha256"]]
                    return self.send(200, {"done": True, "node": drive.node(full)})
                n = max(1, -(-req["size"] // drive.chunk_size))
                ticket = json.dumps({"path": full, "sha": req.get("sha256"), "n": n})
                return self.send(
                    200,
                    {
                        "done": False,
                        "ticket": ticket,
                        "chunkCount": n,
                        "chunkSize": drive.chunk_size,
                    },
                )
            if path == "/api/v1/uploads/fold":
                idx = sorted(int(r[1:]) for r in req["receipts"])
                return self.send(200, {"fold": f"f{idx[0]}-{idx[-1]}"})
            if path == "/api/v1/uploads/commit":
                return self.commit(req)
            self.send(404, {"error": "no route"})

        def commit(self, req: dict) -> None:
            t = json.loads(req["ticket"])
            have = {int(r[1:]) for r in req.get("receipts", [])}
            for f in req.get("folds", []):
                lo, hi = (int(x) for x in f[1:].split("-"))
                have |= set(range(lo, hi + 1))
            missing = sorted(set(range(t["n"])) - have)
            if missing:
                return self.send(400, {"error": f"missing {missing}"})
            parts = drive.parts[req["ticket"]]
            data = b"".join(parts[i] for i in range(t["n"]))
            drive.files[t["path"]] = data
            if t["sha"]:
                drive.blobs[t["sha"]] = data
            drive.commits.append(req)
            self.send(200, {"node": drive.node(t["path"])})

    return H
