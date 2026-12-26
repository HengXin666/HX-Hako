"""Boot health probes and the pure judge that turns them into good/suspect tags"""

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import gitstore, sh, state

GOOD_BOOTS = 3
GOOD_AGE = timedelta(hours=24)
SESSION_MIN_UPTIME = 900


def _norm(boot_id: str) -> str:
    return boot_id.strip().replace("-", "").lower()


def read_boot_id() -> str:
    return _norm(Path("/proc/sys/kernel/random/boot_id").read_text())


def read_uptime() -> float:
    return float(Path("/proc/uptime").read_text().split()[0])


def read_prev_boot() -> tuple[str | None, bool | None]:
    """Previous boot id and whether it ended with "Journal stopped"; None when unknown"""
    if not sh.which("journalctl"):
        return None, None
    try:
        boots = json.loads(sh.run(["journalctl", "--list-boots", "-o", "json"]).stdout or "[]")
    except ValueError:
        return None, None
    prev = next((b for b in boots if b.get("index") == -1), None)
    if not prev:
        return None, None
    p = sh.run(["journalctl", "-b", "-1", "-n", "30", "-o", "cat"])
    clean = None if p.returncode else "Journal stopped" in (p.stdout or "")
    return _norm(prev.get("boot_id", "")), clean


def read_session_ok(uptime: float) -> bool:
    if uptime < SESSION_MIN_UPTIME or not sh.which("pgrep"):
        return False
    return sh.run(["pgrep", "-x", "plasmashell"]).returncode == 0


@dataclass(frozen=True)
class Probes:
    boot_id: Callable[[], str] = read_boot_id
    uptime: Callable[[], float] = read_uptime
    prev_boot: Callable[[], tuple[str | None, bool | None]] = read_prev_boot
    session_ok: Callable[[float], bool] = read_session_ok


@dataclass(frozen=True)
class Observation:
    boot_id: str
    boot_time: datetime
    prev_boot_id: str | None
    prev_clean: bool | None
    session_ok: bool


def observe(probes: Probes, now: datetime) -> Observation:
    up = probes.uptime()
    prev_id, prev_clean = probes.prev_boot()
    return Observation(
        boot_id=probes.boot_id(),
        boot_time=now - timedelta(seconds=up),
        prev_boot_id=prev_id,
        prev_clean=prev_clean,
        session_ok=probes.session_ok(up),
    )


def judge(
    st: dict, obs: Observation, commit_boots: dict[str, str], now: datetime
) -> tuple[dict, list[tuple[str, str]], list[str]]:
    """New state, tags to create as (name, sha), and notes for the user"""
    st = copy.deepcopy(st)
    tracked = st.setdefault("health", {})
    counted = st.setdefault("counted_boots", [])
    local = now.astimezone()
    if obs.prev_boot_id and obs.prev_clean is False:
        bad = [sha for sha, b in commit_boots.items() if b == obs.prev_boot_id]
        tags = [(f"suspect/{local:%Y%m%d}-{sha[:8]}", sha) for sha in bad]
        for sha in bad:
            tracked.pop(sha, None)
        st["paused"] = True
        st["paused_reason"] = (
            f"上次启动 {obs.prev_boot_id[:8]} 没有正常关机, {len(bad)} 个提交标为 suspect"
        )
        return st, tags, [st["paused_reason"], "自动抓取已暂停, 确认系统正常后运行 hako ack"]
    if obs.prev_boot_id and obs.prev_clean is None:
        return st, [], ["无法读取上次启动的日志, 本次启动不计数"]
    if not obs.session_ok:
        return st, [], ["桌面会话还没稳定 (plasmashell 未运行或开机不足 15 分钟), 本次不计数"]
    if obs.boot_id in counted:
        return st, [], ["本次启动已经计过数"]
    counted.append(obs.boot_id)
    del counted[:-50]
    tags, notes = [], [f"健康启动 {obs.boot_id[:8]} 已计数"]
    for sha, h in list(tracked.items()):
        cap = datetime.fromisoformat(h["captured_at"])
        if cap >= obs.boot_time:
            continue
        boots = h.setdefault("healthy_boots", [])
        if obs.boot_id not in boots:
            boots.append(obs.boot_id)
        if len(boots) >= GOOD_BOOTS and now - cap >= GOOD_AGE:
            tags.append((f"good/{local:%Y%m%d-%H%M}-{sha[:8]}", sha))
            del tracked[sha]
    return st, tags, notes


def commit_boots(data: Path) -> dict[str, str]:
    out = {}
    for sha in gitstore.log_shas(data):
        raw = gitstore.show(data, sha, "meta.json")
        try:
            bid = json.loads(raw).get("boot_id") if raw else None
        except ValueError:
            bid = None
        if bid:
            out[sha] = _norm(bid)
    return out


def run(data: Path, probes: Probes | None = None, now: datetime | None = None) -> list[str]:
    """Judge this boot, apply tags and state; returns notes"""
    now = now or datetime.now(UTC)
    obs = observe(probes or Probes(), now)
    have_repo = gitstore.is_repo(data)
    boots = commit_boots(data) if have_repo and obs.prev_clean is False else {}
    st, tags, notes = judge(state.load(), obs, boots, now)
    made = 0
    for name, sha in tags:
        if not have_repo:
            break
        prefix = name.split("/")[0] + "/"
        if any(t.endswith(sha[:8]) for t in gitstore.tags(data, prefix)):
            continue
        try:
            gitstore.tag(data, name, sha)
            made += 1
            notes.append(f"打标签 {name}")
        except gitstore.GitError as e:
            notes.append(f"打标签 {name} 失败: {e}")
    if made and gitstore.has_remote(data):
        err = gitstore.push(data, tags=True)
        if err:
            notes.append(f"推送标签失败: {err}")
    state.save(st)
    return notes
