"""hako auto: what the daily timer runs. health, doctor, then capture when it is safe"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from . import capture, config, doctor, gitstore, health, manifest, state

MIN_GAP = timedelta(hours=20)
RESULTS = ("captured", "unchanged", "skipped", "failed")


def _health(remote: config.Remote, probes: health.Probes | None) -> str:
    try:
        return "; ".join(health.run(remote, probes)) or "ok"
    except (OSError, ValueError, gitstore.GitError) as e:
        return f"健康检查出错: {e}"


def decide(st: dict, level: str, uptime: float, now: datetime, force: bool) -> str | None:
    """Reason to skip the capture, or None to go ahead"""
    if st.get("paused"):
        return f"自动抓取已暂停: {st.get('paused_reason') or '原因未知'}; 确认正常后运行 hako ack"
    if level == "fail":
        return "自检不通过, 今天不备份"
    if force:
        return None
    if uptime < health.SESSION_MIN_UPTIME:
        # Persistent=true can fire right at boot; a session that may still crash is not captured
        return "开机不足 15 分钟, 等桌面稳定后再抓取"
    last = st.get("last_capture_at")
    if last and now - datetime.fromisoformat(last) < MIN_GAP:
        return "距上次抓取不足 20 小时"
    return None


def run(
    remote: config.Remote,
    force: bool = False,
    probes: health.Probes | None = None,
    doctor_probes: doctor.Sys | None = None,
    now: datetime | None = None,
    capture_fn: Callable[[config.Remote], tuple[int, dict]] = capture.run,
) -> tuple[int, dict]:
    now = now or datetime.now(UTC)
    h = _health(remote, probes)
    doc = doctor.run(doctor_probes)
    try:
        uptime = (probes or health.Probes()).uptime()
    except (OSError, ValueError):
        uptime = float(health.SESSION_MIN_UPTIME)
    out = {"result": "skipped", "doctor_level": doc["level"], "health": h, "commit": None}
    reason = decide(state.load(), doc["level"], uptime, now, force)
    if doc["level"] == "fail":
        bad = [c["id"] for c in doc["checks"] if c["level"] == "fail"]
        reason = f"{reason} ({', '.join(bad)})"
    if reason:
        out["detail"] = reason
    else:
        try:
            code, res = capture_fn(remote)
        except (OSError, manifest.ManifestError, gitstore.GitError) as e:
            code, res = 1, {"error": str(e)}
        if code or "error" in res:
            out["result"], out["detail"] = "failed", res.get("error", f"退出码 {code}")
        else:
            changed = sum(1 for it in res["items"] if it.get("changed"))
            out["commit"] = res["commit"]
            out["result"] = "captured" if res["commit"] else "unchanged"
            out["detail"] = f"{changed} 项有变化" if res["commit"] else "没有变化"
            if res.get("warnings"):
                out["detail"] += "; " + "; ".join(res["warnings"])
    st = state.load()
    at = now.astimezone().replace(microsecond=0).isoformat()
    st["last_auto"] = {"at": at, "result": out["result"], "detail": out["detail"]}
    state.save(st)
    return (1 if out["result"] == "failed" else 0), out


def format_text(result: dict) -> str:
    names = {"captured": "已抓取", "unchanged": "没有变化", "skipped": "跳过", "failed": "失败"}
    lines = [
        f"健康: {result['health']}",
        f"自检: {result['doctor_level']}",
        f"结果: {names.get(result['result'], result['result'])}, {result['detail']}",
    ]
    if result.get("commit"):
        lines.append(f"提交 {result['commit'][:8]}")
    return "\n".join(lines)
