"""Boot health probes and the pure judge that turns them into good/suspect tags"""

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from . import config, gitstore, sh, state

if TYPE_CHECKING:
    from hx_git_db import DataBase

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
        tags = [(f"{gitstore.TAG_NS}suspect/{local:%Y%m%d}-{sha[:8]}", sha) for sha in bad]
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
            tags.append((f"{gitstore.TAG_NS}good/{local:%Y%m%d-%H%M}-{sha[:8]}", sha))
            del tracked[sha]
    return st, tags, notes


def commit_boots(db: "DataBase") -> dict[str, str]:
    out = {}
    for sha in [e.sha for e in db.log(200)]:
        raw = db.read_at(sha, "meta.json")
        try:
            bid = json.loads(raw).get("boot_id") if raw else None
        except ValueError:
            bid = None
        if bid:
            out[sha] = _norm(bid)
    return out


def _apply(db: "DataBase", tags: list[tuple[str, str]], notes: list[str]) -> None:
    for name, sha in tags:
        prefix = name.rsplit("/", 1)[0] + "/"
        if any(t.endswith(sha[:8]) for t in db.tags(prefix)):
            continue
        try:
            db.tag(name, sha)
            notes.append(f"打标签 {name}")
        except RuntimeError as e:
            notes.append(f"打标签 {name} 失败: {e}")


def run(
    remote: config.Remote, probes: Probes | None = None, now: datetime | None = None
) -> list[str]:
    """Judge this boot, apply tags and state; returns notes

    The data branch is opened only when the judge needs commit boot ids or has tags to add;
    a write session with no new tags pushes nothing
    """
    now = now or datetime.now(UTC)
    obs = observe(probes or Probes(), now)
    st = state.load()
    if obs.prev_clean is False and remote.url:
        try:
            with gitstore.session(remote.url, remote.branch, write=True) as s:
                new, tags, notes = judge(st, obs, commit_boots(s.db), now)
                _apply(s.db, tags, notes)
            state.save(new)
            return notes + s.warnings
        except gitstore.GitError as e:
            # The pause must stick even when the data branch is out of reach
            new, _, notes = judge(st, obs, {}, now)
            state.save(new)
            return [*notes, f"读不到数据仓库, 没有打 suspect 标签: {e}"]
    new, tags, notes = judge(st, obs, {}, now)
    if tags and remote.url:
        with gitstore.session(remote.url, remote.branch, write=True) as s:
            _apply(s.db, tags, notes)
        notes += s.warnings
    state.save(new)
    return notes
