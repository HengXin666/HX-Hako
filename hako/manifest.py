"""Parse hako.toml into Items and match relative paths against globs"""

import os
import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path, PurePosixPath

MODULES = ("vscode", "ime", "rog", "firefox", "agents", "desktop", "shell", "packages", "apps")
KINDS = ("file", "dir", "command", "links", "blob")
# Where a blob goes: the data repo's GitHub Release, or HX-CF-Drive for re-obtainable big stuff
STORES = ("release", "cfdrive")
TEMPLATES = Path(__file__).parent / "templates"
DEFAULT_MANIFEST = TEMPLATES / "hako.toml"

# Credentials, caches, session state and machine state never enter the data repo
GLOBAL_EXCLUDE = (
    "**/*.bak*",
    "**/*.sqlite*",
    "**/auth.json",
    "**/history.jsonl",
    "**/sessions/**",
    "**/logs/**",
    "**/cache/**",
    "**/Cache/**",
    "**/History/**",
    "**/globalStorage/**",
    "**/workspaceStorage/**",
    "**/__pycache__/**",
    "**/.git/**",
    "**/kwinoutputconfig.json",
    # Browser credentials and cookies, whatever an item's include says
    "**/logins.json",
    "**/logins-backup.json",
    "**/key3.db",
    "**/key4.db",
    "**/cookies.sqlite*",
    "**/signedInUser.json",
)

_ID = re.compile(r"[A-Za-z0-9._-]+")
_KEYS = {
    "id",
    "module",
    "kind",
    "src",
    "include",
    "exclude",
    "secret_scan",
    "hosts",
    "capture",
    "output",
    "restore",
    "src_any",
    "required",
    "dest",
    "members",
    "store",
}


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class Item:
    id: str
    module: str
    kind: str
    src: str = ""
    include: tuple[str, ...] = ("**",)
    exclude: tuple[str, ...] = ()
    secret_scan: bool = True
    hosts: tuple[str, ...] = ()
    capture: str = ""
    output: str = ""
    restore: str = ""
    src_any: tuple[str, ...] = ()
    required: bool = False
    dest: str = ""
    members: tuple[tuple[str, str], ...] = ()
    store: str = "release"

    def on_host(self, host: str) -> bool:
        return not self.hosts or host in self.hosts


def check_src(src: str, where: str) -> str:
    # Layer 1 of the anti cyclic death design: nothing outside $HOME is ever backed up
    p = PurePosixPath(src)
    if not src or p.is_absolute() or src.startswith("~") or ".." in p.parts:
        raise ManifestError(f"{where}: src 必须是 $HOME 下的相对路径, 不能是 {src!r}")
    return str(p)


def _strs(raw: dict, key: str, where: str, default: tuple[str, ...]) -> tuple[str, ...]:
    val = raw.get(key, list(default))
    if not isinstance(val, list) or not all(isinstance(v, str) for v in val):
        raise ManifestError(f"{where}: {key} 必须是字符串列表")
    return tuple(val)


def parse_item(raw: dict, where: str) -> Item:
    unknown = set(raw) - _KEYS
    if unknown:
        raise ManifestError(f"{where}: 未知字段 {', '.join(sorted(unknown))}")
    iid = raw.get("id", "")
    if not isinstance(iid, str) or not _ID.fullmatch(iid):
        raise ManifestError(f"{where}: id 只能用字母数字和 ._-")
    where = f"{where} ({iid})"
    module, kind = raw.get("module"), raw.get("kind")
    if module not in MODULES:
        raise ManifestError(f"{where}: module 必须是 {', '.join(MODULES)} 之一")
    if kind not in KINDS:
        raise ManifestError(f"{where}: kind 必须是 {', '.join(KINDS)} 之一")
    secret_scan, required = raw.get("secret_scan", True), raw.get("required", False)
    if not isinstance(secret_scan, bool) or not isinstance(required, bool):
        raise ManifestError(f"{where}: secret_scan 和 required 必须是 true 或 false")
    src_any = tuple(check_src(s, where) for s in _strs(raw, "src_any", where, ()))
    members = _members(raw, kind, where)
    src, dest = "", ""
    if src_any:
        src = src_any[0]
    elif kind != "command" and not members:
        src = check_src(str(raw.get("src", "")), where)
    if "dest" in raw or members:
        dest = check_src(str(raw.get("dest", "")), where)
    capture, output, restore = (str(raw.get(k, "")) for k in ("capture", "output", "restore"))
    if kind == "command":
        if not (capture and output and restore):
            raise ManifestError(f"{where}: command 条目需要 capture, output, restore")
        if not _ID.fullmatch(output):
            raise ManifestError(f"{where}: output 只能是文件名")
    elif kind != "blob" and restore:
        raise ManifestError(f"{where}: restore 只用于 command 和 blob")
    store = raw.get("store", "release")
    if store not in STORES:
        raise ManifestError(f"{where}: store 必须是 {', '.join(STORES)} 之一")
    if "store" in raw and kind != "blob":
        raise ManifestError(f"{where}: store 只用于 blob")
    return Item(
        id=iid,
        module=module,
        kind=kind,
        src=src,
        include=_strs(raw, "include", where, ("**",)),
        exclude=_strs(raw, "exclude", where, ()),
        secret_scan=secret_scan,
        hosts=_strs(raw, "hosts", where, ()),
        capture=capture,
        output=output,
        restore=restore,
        src_any=src_any,
        required=required,
        dest=dest,
        members=members,
        store=store,
    )


def _members(raw: dict, kind: str, where: str) -> tuple[tuple[str, str], ...]:
    """Blob only: archive name -> $HOME relative source, for blobs gathered from several places"""
    val = raw.get("members", {})
    if not val:
        return ()
    if kind != "blob" or not isinstance(val, dict):
        raise ManifestError(f"{where}: members 只用于 blob, 写成 名字 = 路径 的表")
    out = []
    for name, src in sorted(val.items()):
        if not _ID.fullmatch(name) or not isinstance(src, str):
            raise ManifestError(f"{where}: members 的名字只能用字母数字和 ._-")
        out.append((name, check_src(src, where)))
    return tuple(out)


def resolve_src(item: Item, home: Path, for_restore: bool = False) -> str:
    """First src_any candidate that exists; on restore also the first whose parent exists"""
    for cand in item.src_any:
        if (home / cand).exists():
            return cand
    if for_restore:
        for cand in item.src_any:
            if (home / cand).parent.exists():
                return cand
    return item.src


def parse(text: str, name: str = "hako.toml") -> list[Item]:
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"{name}: {e}") from e
    items = [
        parse_item(raw, f"{name} 第 {i + 1} 个 item") for i, raw in enumerate(doc.get("item", []))
    ]
    seen: set[str] = set()
    for it in items:
        if it.id in seen:
            raise ManifestError(f"{name}: id {it.id} 重复")
        seen.add(it.id)
    return items


def manifest_path(data: Path) -> Path:
    """The data repo's copy wins over the shipped default"""
    own = data / "hako.toml"
    return own if own.is_file() else DEFAULT_MANIFEST


def load(path: Path) -> list[Item]:
    return parse(path.read_text(encoding="utf-8"), str(path))


@cache
def _rx(pat: str) -> re.Pattern[str]:
    out, i = [], 0
    while i < len(pat):
        if pat.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pat.startswith("**", i):
            out.append(".*")
            i += 2
        elif pat[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pat[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pat[i]))
            i += 1
    return re.compile("".join(out))


def match(pat: str, rel: str) -> bool:
    return _rx(pat).fullmatch(rel) is not None


def _norm_exclude(pat: str) -> str:
    # A pattern without a slash matches a name at any depth, like gitignore
    return pat if "/" in pat else "**/" + pat


def is_excluded(rel: str, excludes: tuple[str, ...], is_dir: bool = False) -> bool:
    """True when rel or any of its parent dirs matches an exclude pattern"""
    pats = [_norm_exclude(p) for p in excludes]
    parts = rel.split("/")
    for n in range(1, len(parts) + 1):
        p = "/".join(parts[:n])
        cands = (p, p + "/") if n < len(parts) or is_dir else (p,)
        if any(match(pat, c) for pat in pats for c in cands):
            return True
    return False


def _walk_roots(include: tuple[str, ...]) -> set[str]:
    # Only descend into the literal prefix of each include, so .config is not walked whole
    roots = set()
    for pat in include:
        lit = []
        for part in pat.split("/"):
            if any(c in part for c in "*?["):
                break
            lit.append(part)
        roots.add("/".join(lit))
    return roots


def walk(root: Path, include: tuple[str, ...], exclude: tuple[str, ...]) -> list[str]:
    """Relative posix paths of files under root that pass include and exclude"""
    excl = GLOBAL_EXCLUDE + tuple(exclude)
    found: set[str] = set()

    def take(rel: str, path: Path) -> None:
        if path.is_file() and any(match(p, rel) for p in include) and not is_excluded(rel, excl):
            found.add(rel)

    for start in _walk_roots(include):
        base = root / start if start else root
        if base.is_file():
            take(start, base)
            continue
        if not base.is_dir() or (start and is_excluded(start, excl, is_dir=True)):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            drel = Path(dirpath).relative_to(root).as_posix()
            drel = "" if drel == "." else drel
            dirnames[:] = [
                d for d in dirnames if not is_excluded(f"{drel}/{d}".lstrip("/"), excl, True)
            ]
            for f in filenames:
                take(f"{drel}/{f}".lstrip("/"), Path(dirpath) / f)
    return sorted(found)
