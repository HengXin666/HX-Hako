"""Cold storage on HX-CF-Drive (Cloudflare Worker + Telegram), for big re-obtainable blobs

Stdlib only. Credentials come from HXD_BASE / HXD_TOKEN, else ~/.config/hako/cfdrive.json
({"base", "token", "root"}, mode 600). The token never appears in any message or exception.
API: docs/INTEGRATION.md of HX-CF-Drive (REST /api/v1)
"""

import hashlib
import json
import os
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path, PurePosixPath

ONE_SHOT_MAX = 19 * 1024 * 1024  # POST /upload takes at most one 19 MiB chunk
FOLD_GROUP = 256  # receipts of 256 aligned chunks fold into one
RETRIES = 6
MAX_WAIT = 60.0
TIMEOUT = 120
UA = "hako/1"  # CF may challenge default UAs (curl, python-urllib)
NOT_CONFIGURED = "冷存储未配置"

_sleep = time.sleep  # tests swap this out


class CfError(RuntimeError):
    pass


@dataclass(frozen=True)
class Conf:
    base: str
    token: str
    root: str = "/"

    def __repr__(self) -> str:  # keep the token out of tracebacks and logs
        return f"Conf(base={self.base!r}, root={self.root!r})"


def conf_path() -> Path:
    return Path.home() / ".config/hako/cfdrive.json"


def load() -> tuple[Conf | None, str]:
    """(conf, warning); conf is None when cold storage is not usable, warning says why"""
    base, token = os.environ.get("HXD_BASE", ""), os.environ.get("HXD_TOKEN", "")
    root = os.environ.get("HXD_ROOT", "")
    p = conf_path()
    if not (base and token) and p.is_file():
        mode = stat.S_IMODE(p.stat().st_mode)
        if mode & 0o077:
            return None, (
                f"~/.config/hako/cfdrive.json 权限是 {mode:03o}, 组或其他用户可读, 拒绝使用; "
                "运行 chmod 600 ~/.config/hako/cfdrive.json"
            )
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            return None, f"~/.config/hako/cfdrive.json 读不了: {type(e).__name__}"
        if not isinstance(raw, dict):
            return None, "~/.config/hako/cfdrive.json 应该是一个 JSON 对象"
        base, token = str(raw.get("base") or ""), str(raw.get("token") or "")
        root = root or str(raw.get("root") or "")
    if not (base and token):
        return None, NOT_CONFIGURED
    if not base.startswith(("https://", "http://")):
        return None, "冷存储的 base 必须以 https:// 开头"
    return Conf(base.rstrip("/"), token, norm(root or "/")), ""


def norm(path: str) -> str:
    """An absolute posix path without a trailing slash ('/' stays '/')"""
    p = PurePosixPath("/" + path.strip("/"))
    if ".." in p.parts:
        raise CfError(f"路径里不能有 ..: {path}")
    return str(p)


def join(*parts: str) -> str:
    return norm("/".join(p.strip("/") for p in parts if p.strip("/")))


def _wait(headers, tries: int) -> float:
    try:
        secs = float(headers.get("Retry-After") or 2**tries)
    except ValueError:
        secs = 2.0**tries
    return max(0.0, min(secs, MAX_WAIT))


def request(conf: Conf, method: str, path: str, body=None, headers=None, raw=False):
    """One API call with bounded retries on 429/503 (honouring Retry-After) and network errors.
    Returns the parsed JSON, or the open response when raw (the caller closes it)"""
    hdrs = {"Authorization": f"Bearer {conf.token}", "User-Agent": UA, **(headers or {})}
    data = body
    if isinstance(body, dict):
        data = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    for tries in range(RETRIES + 1):
        req = urllib.request.Request(conf.base + path, data=data, method=method, headers=hdrs)
        try:
            resp = urllib.request.urlopen(req, timeout=TIMEOUT)
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and tries < RETRIES:
                wait = _wait(e.headers, tries)
                e.close()
                _sleep(wait)
                continue
            raise CfError(f"{method} {path.split('?')[0]}: HTTP {e.code} {_err(e)}") from None
        except (urllib.error.URLError, HTTPException, OSError) as e:
            if tries < RETRIES:
                _sleep(min(2.0**tries, MAX_WAIT))
                continue
            raise CfError(f"{method} {path.split('?')[0]}: {_reason(e)}") from None
        if raw:
            return resp
        with resp:
            text = resp.read()
        try:
            return json.loads(text or b"{}")
        except ValueError:
            raise CfError(f"{method} {path.split('?')[0]}: 返回的不是 JSON") from None
    raise CfError(f"{method} {path.split('?')[0]}: 重试 {RETRIES} 次仍失败")


def _err(e: urllib.error.HTTPError) -> str:
    try:
        return str(json.loads(e.read() or b"{}").get("error", ""))[:200]
    except (ValueError, AttributeError, OSError):
        return ""
    finally:
        e.close()


def _reason(e: Exception) -> str:
    return str(getattr(e, "reason", "") or type(e).__name__)[:200]


def _q(**kw) -> str:
    return urllib.parse.urlencode({k: v for k, v in kw.items() if v is not None})


def me(conf: Conf) -> dict:
    """GET /api/v1/me: the token's scopes, no database read; the reachability probe"""
    return request(conf, "GET", "/api/v1/me")


def mkdir(conf: Conf, path: str) -> None:
    """mkdir -p (the server creates every missing level)"""
    if norm(path) != "/":
        request(conf, "POST", "/api/v1/fs/mkdir", {"path": norm(path)})


def stat_node(conf: Conf, path: str) -> dict:
    return request(conf, "GET", f"/api/v1/fs/stat?{_q(path=norm(path))}").get("node") or {}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def upload(conf: Conf, local: Path, remote: str, sha: str | None = None) -> dict:
    """Put local at remote (overwriting); returns {"node", "instant", "mode"}"""
    remote = norm(remote)
    parent, name = str(PurePosixPath(remote).parent), PurePosixPath(remote).name
    size = local.stat().st_size
    sha = sha or sha256_file(local)
    mkdir(conf, parent)
    init = request(
        conf,
        "POST",
        "/api/v1/uploads",
        {"path": parent, "name": name, "size": size, "sha256": sha, "overwrite": True},
    )
    if init.get("done"):
        return {"node": init.get("node") or {}, "instant": True, "mode": "instant"}
    if size <= ONE_SHOT_MAX:
        q = _q(path=parent, name=name, overwrite=1)
        out = request(
            conf,
            "POST",
            f"/api/v1/upload?{q}",
            local.read_bytes(),
            {"Content-Type": "application/octet-stream"},
        )
        return {"node": out.get("node") or out, "instant": False, "mode": "one-shot"}
    return {"node": _chunked(conf, local, init), "instant": False, "mode": "chunked"}


def _chunked(conf: Conf, local: Path, init: dict) -> dict:
    ticket, size = init["ticket"], int(init["chunkSize"])
    count = int(init["chunkCount"])
    tq = urllib.parse.quote(ticket, safe="")
    receipts: list[str] = []
    folds: list[str] = []
    with local.open("rb") as f:
        for i in range(count):
            f.seek(i * size)
            body = f.read(size)
            out = request(
                conf,
                "PUT",
                f"/api/v1/uploads/chunk?i={i}&ticket={tq}",
                body,
                {"Content-Type": "application/octet-stream"},
            )
            receipts.append(out["receipt"])
            # a full aligned group of 256 trades its receipts for one fold (commit stays cheap)
            if count > FOLD_GROUP and len(receipts) == FOLD_GROUP:
                fold = request(
                    conf, "POST", "/api/v1/uploads/fold", {"ticket": ticket, "receipts": receipts}
                )
                folds.append(fold["fold"])
                receipts = []
    body = {"ticket": ticket, "receipts": receipts}
    if folds:
        body["folds"] = folds
    out = request(conf, "POST", "/api/v1/uploads/commit", body)
    return out.get("node") or {}


def download(conf: Conf, remote: str, out: Path, sha: str | None = None) -> int:
    """Fetch remote into out with Range requests, resuming from any bytes already in out
    and after cut connections; checks sha256 when given. Returns the size"""
    node = stat_node(conf, remote)
    if not node.get("id"):
        raise CfError(f"冷存储里没有 {norm(remote)}")
    total = int(node.get("size") or 0)
    pos = out.stat().st_size if out.is_file() else 0
    if pos > total:
        out.unlink()
        pos = 0
    stalls = 0
    path = f"/api/v1/files/{urllib.parse.quote(str(node['id']), safe='')}/content"
    while pos < total:
        before = pos
        try:
            resp = request(conf, "GET", path, headers={"Range": f"bytes={pos}-"}, raw=True)
            with resp, out.open("r+b" if pos else "wb") as f:
                if resp.status == 200:  # Range ignored: the whole file again
                    pos = 0
                f.seek(pos)
                f.truncate()
                while block := resp.read(1 << 20):
                    f.write(block)
                    pos += len(block)
        except (HTTPException, OSError) as e:
            stalls += 1
            if stalls > RETRIES:
                raise CfError(f"下载 {norm(remote)} 中断: {_reason(e)}") from None
            _sleep(min(2.0**stalls, MAX_WAIT))
            continue
        if pos == before:
            stalls += 1
            if stalls > RETRIES:
                raise CfError(f"下载 {norm(remote)} 没有进展, 停在 {pos}/{total}")
    if sha and sha256_file(out) != sha:
        out.unlink()
        raise CfError(f"{norm(remote)} 的 sha256 对不上, 已删掉下载的文件")
    return total
