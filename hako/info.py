"""hako status and hako history: read-only views for people and for the GUI (docs/cli-json.md)

Both read the metadata cache; --refresh opens a read session first to update it
"""

from datetime import datetime

from . import cache, config, gitstore, health, sh, state, stores


def _local(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone().isoformat()


def timer_enabled(name: str = "hako-auto.timer") -> bool:
    if not sh.which("systemctl"):
        return False
    return sh.run(["systemctl", "--user", "is-enabled", "--quiet", name]).returncode == 0


def refresh(remote: config.Remote) -> None:
    with gitstore.session(remote.url, remote.branch):
        pass


def status(remote: config.Remote) -> dict:
    st = state.load()
    c = cache.load(remote.url, remote.branch) or {}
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
        "data_dir": None,
        "is_repo": bool(remote.url),
        "remote": remote.url,
        "branch": remote.branch,
        "cache_at": c.get("refreshed_at"),
        "head": c.get("head"),
        "newest_good": c.get("newest_good"),
        "paused": bool(st.get("paused")),
        "paused_reason": st.get("paused_reason", ""),
        "tracked": tracked,
        "timers": {"auto": timer_enabled()},
        "last_auto": st.get("last_auto") or None,
        "cold_storage": stores.status(),
    }


def format_status(s: dict) -> str:
    head, good, last = s["head"], s["newest_good"], s["last_auto"]
    last_text = f"{last['at']} {last['result']}, {last['detail']}" if last else "无"
    lines = [
        f"数据仓库: {s['remote'] or '还没有, 先运行 hako init <仓库地址>'}",
        f"分支: {s['branch']}",
        f"本地缓存: {s['cache_at'] or '无, 用 --refresh 拉取'}",
        f"HEAD: {head['sha'][:8] + ' ' + head['subject'] if head else '无'}",
        f"最新 good: {good['tag'] if good else '无'}",
        f"自动抓取: {'已暂停, ' + s['paused_reason'] if s['paused'] else '正常'}",
        f"每日定时器 hako-auto.timer: {'已启用' if s['timers']['auto'] else '未启用'}",
        f"上次自动运行: {last_text}",
        f"冷存储 HX-CF-Drive: {_cold(s.get('cold_storage'))}",
    ]
    for t in s["tracked"]:
        lines.append(
            f"  观察中 {t['sha'][:8]} 抓取于 {t['captured_at']}, "
            f"健康启动 {t['healthy_boots']}/{t['needed_boots']}, 最早 {t['good_after']} 可成为 good"
        )
    return "\n".join(lines)


def _cold(c: dict | None) -> str:
    if not c:
        return "未知"
    return f"{c['base']} 下的 {c['root']}" if c["configured"] else c["detail"]


def history(remote: config.Remote, n: int = 30) -> list[dict]:
    tracked = state.load().get("health", {})
    rows = []
    for c in (cache.load(remote.url, remote.branch) or {}).get("commits", [])[:n]:
        tags = c.get("tags", [])
        if any(t.startswith(cache.SUSPECT) for t in tags):
            kind = "suspect"
        elif any(t.startswith(cache.GOOD) for t in tags):
            kind = "good"
        elif c["sha"] in tracked:
            kind = "candidate"
        else:
            kind = "plain"
        rows.append({**c, "state": kind, "tags": tags})
    return rows


def format_history(rows: list[dict]) -> str:
    if not rows:
        return "还没有任何提交"
    lines = []
    for r in rows:
        changed = ", ".join(r["changed"]) or "-"
        lines.append(f"{r['sha'][:8]} {r['date']} {r['state']:<9} {r['host']:<10} {changed}")
    return "\n".join(lines)
