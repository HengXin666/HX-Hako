"""hako init and hako install-timer"""

import shutil
import socket
import sys
from pathlib import Path

from . import config, gitstore, manifest, sh

# 45 min after boot is past the 15 min health window, so a session that crashes early never
# gets captured; 21:00 catches the day's changes on a machine that stays on; Persistent=true
# runs a missed 21:00 at the next boot, and hako auto itself skips the first 15 minutes
AUTO_TIMER = (
    "[Timer]\nOnBootSec=45min\nOnCalendar=*-*-* 21:00\nPersistent=true\nRandomizedDelaySec=10min\n"
)
UNITS = {"hako-auto": ("每日健康检查, 自检, 自动备份", "auto", AUTO_TIMER)}
OLD_UNITS = ("hako-health", "hako-capture")
_T = manifest.TEMPLATES
SEEDS = (
    (manifest.DEFAULT_MANIFEST, "hako.toml"),
    (_T / "required.txt", "packages/required.txt"),
    (_T / "wanted.txt", "packages/wanted.txt"),
    (_T / "required.host.example.txt", "packages/required.HOST.txt.example"),
    (_T / "wanted.host.example.txt", "packages/wanted.HOST.txt.example"),
    (_T / "apps.txt", "apps.txt"),
)


def _seed(src: Path, root: Path, rel: str, made: list[str]) -> None:
    # User-maintained files are only seeded once and never overwritten
    dest = root / rel
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    made.append(rel)


def init(url: str | None, branch: str | None) -> list[str]:
    """Save the remote and make sure its branch exists with the seed files"""
    cur = config.load()
    url = url or cur.url
    if not url:
        raise gitstore.GitError("需要数据仓库地址: hako init <仓库地址> [--branch hako]")
    branch = branch or cur.branch
    config.save(url, branch)
    lines = [f"数据仓库 {url}, 分支 {branch}; 配置写进 {config.path()}"]
    made: list[str] = []
    with gitstore.session(url, branch, write=True, create=True) as s:
        data = s.path
        if not gitstore.head(data):
            lines.append(f"远端没有分支 {branch}, 新建为孤儿分支 (不动其他分支)")
        for src, rel in SEEDS:
            _seed(src, data, rel, made)
        manifest.load(data / "hako.toml")
        # An empty remote refuses releases, so this commit goes out before any blob upload
        gitstore.commit_all(data, "init hako data")
    lines += [f"写入 {m}" for m in made] + s.warnings
    lines.append(
        f"主机名 {socket.gethostname()}; 主机专属软件写进 packages/required.<主机名>.txt"
        " (必装) 或 packages/wanted.<主机名>.txt"
    )
    return lines


def unit_text(desc: str, sub: str) -> str:
    pkg_root = Path(__file__).resolve().parent.parent
    return (
        f"[Unit]\nDescription=hako: {desc}\n\n[Service]\nType=oneshot\n"
        f'Environment="PYTHONPATH={pkg_root}"\n'
        f"ExecStart={sys.executable} -m hako {sub}\n"
    )


def _remove_old(unit_dir: Path, lines: list[str]) -> None:
    old = [n for n in OLD_UNITS if (unit_dir / f"{n}.timer").exists()]
    if old and sh.which("systemctl"):
        sh.run(["systemctl", "--user", "disable", "--now", *(f"{n}.timer" for n in old)])
    for n in OLD_UNITS:
        for ext in ("service", "timer"):
            path = unit_dir / f"{n}.{ext}"
            if path.exists():
                path.unlink()
                lines.append(f"删除旧单元 {path}")


def install_timer() -> tuple[bool, list[str]]:
    unit_dir = Path.home() / ".config/systemd/user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    _remove_old(unit_dir, lines)
    for name, (desc, sub, timer) in UNITS.items():
        (unit_dir / f"{name}.service").write_text(unit_text(desc, sub), encoding="utf-8")
        timer_body = f"[Unit]\nDescription=hako: {desc} 定时器\n\n{timer}\n[Install]\n"
        (unit_dir / f"{name}.timer").write_text(
            timer_body + "WantedBy=timers.target\n", encoding="utf-8"
        )
        lines.append(f"写入 {unit_dir / name}.service 和 .timer")
    if not sh.which("systemctl"):
        return False, lines + ["警告: 找不到 systemctl, 定时器没启用"]
    cmds = [["systemctl", "--user", "daemon-reload"]]
    cmds.append(["systemctl", "--user", "enable", "--now", *(f"{n}.timer" for n in UNITS)])
    for cmd in cmds:
        p = sh.run(cmd)
        if p.returncode:
            return False, lines + [f"警告: {' '.join(cmd)} 失败: {(p.stderr or '').strip()}"]
    return True, lines + ["已启用 hako-auto.timer (开机 45 分钟后, 以及每天 21:00)"]
