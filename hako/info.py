"""hako status and hako history: read-only views for people and for the GUI (docs/cli-json.md)"""

import json
import re
from datetime import datetime
from pathlib import Path

from . import gitstore, health, sh, state

_CHANGED = re.compile(r"^(?:files|commands)/([^/]+)/|^(?:links|blobs)/([^/]+)\.json$|^(packages)/")


def _local(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone().isoformat()


def timer_enabled(name: str = "hako-auto.timer") -> bool:
    if not sh.which("systemctl"):
        return False
    return sh.run(["systemctl", "--user", "is-enabled", "--quiet", name]).returncode == 0


def _good(data: Path) -> dict | None:
    good = gitstore.tags(data, "good/")
    if not good:
        return None
    info = gitstore.commit_info(data, good[0]) or {}
    fmt = "--format=%(creatordate:iso-strict)"
    date = gitstore.git(data, "for-each-ref", fmt, f"refs/tags/{good[0]}") or info.get("date")
    return {"tag": good[0], "sha": info.get("sha"), "date": date}


def status(data: Path) -> dict:
    st = state.load()
    repo = gitstore.is_repo(data)
    tracked = []
    for sha, h in st.get("health", {}).items():
        cap = datetime.fromisoformat(h["captured_at"])
        tracked.append(
            {
                "sha": sha,
                "captured_at": _local(h["captured_at"]),
                "healthy_boots": len(h.get("healthy_boots", [])),
                "needed_boots": health.GOOD_BOOTS,
                "good_after": (cap + health.GOOD_AGE).astimezone().isoformat(),
            }
        )
    return {
        "data_dir": str(data),
        "is_repo": repo,
        "remote": gitstore.remote_url(data) if repo else None,
        "head": gitstore.commit_info(data, "HEAD") if repo and gitstore.head(data) else None,
        "newest_good": _good(data) if repo else None,
        "paused": bool(st.get("paused")),
        "paused_reason": st.get("paused_reason", ""),
        "tracked": tracked,
        "timers": {"auto": timer_enabled()},
        "last_auto": st.get("last_auto") or None,
    }


def format_status(s: dict) -> str:
    head, good, last = s["head"], s["newest_good"], s["last_auto"]
    last_text = f"{last['at']} {last['result']}, {last['detail']}" if last else "无"
    lines = [
        f"数据仓库: {s['data_dir']}" + ("" if s["is_repo"] else " (还没有, 先运行 hako init)"),
        f"远端: {s['remote'] or '无'}",
        f"HEAD: {head['sha'][:8] + ' ' + head['subject'] if head else '无'}",
        f"最新 good: {good['tag'] if good else '无'}",
        f"自动抓取: {'已暂停, ' + s['paused_reason'] if s['paused'] else '正常'}",
        f"每日定时器 hako-auto.timer: {'已启用' if s['timers']['auto'] else '未启用'}",
        f"上次自动运行: {last_text}",
    ]
    for t in s["tracked"]:
        lines.append(
            f"  观察中 {t['sha'][:8]} 抓取于 {t['captured_at']}, "
            f"健康启动 {t['healthy_boots']}/{t['needed_boots']}, 最早 {t['good_after']} 可成为 good"
        )
    return "\n".join(lines)


def changed_ids(paths: list[str]) -> list[str]:
    out = []
    for p in paths:
        m = _CHANGED.match(p)
        if m:
            out.append(next(g for g in m.groups() if g))
    return list(dict.fromkeys(out))


def _host(data: Path, sha: str, subject: str) -> str:
    raw = gitstore.show(data, sha, "meta.json")
    try:
        host = json.loads(raw).get("host") if raw else None
    except ValueError:
        host = None
    if host:
        return host
    parts = subject.split()
    return parts[1] if len(parts) > 2 and parts[0] == "capture" else ""


def history(data: Path, n: int = 30) -> list[dict]:
    tracked = state.load().get("health", {})
    by_commit = gitstore.tags_by_commit(data)
    rows = []
    for c in gitstore.log_changes(data, n):
        tags = by_commit.get(c["sha"], [])
        if any(t.startswith("suspect/") for t in tags):
            kind = "suspect"
        elif any(t.startswith("good/") for t in tags):
            kind = "good"
        elif c["sha"] in tracked:
            kind = "candidate"
        else:
            kind = "plain"
        rows.append(
            {
                "sha": c["sha"],
                "date": c["date"],
                "subject": c["subject"],
                "host": _host(data, c["sha"], c["subject"]),
                "state": kind,
                "tags": tags,
                "changed": changed_ids(c["paths"]),
            }
        )
    return rows


def format_history(rows: list[dict]) -> str:
    if not rows:
        return "还没有任何提交"
    lines = []
    for r in rows:
        changed = ", ".join(r["changed"]) or "-"
        lines.append(f"{r['sha'][:8]} {r['date']} {r['state']:<9} {r['host']:<10} {changed}")
    return "\n".join(lines)
