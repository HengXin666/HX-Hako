"""hako init and hako install-timer"""

import shutil
import socket
import sys
from pathlib import Path

from . import gitstore, manifest, sh

UNITS = {
    "hako-health": ("检查本次启动是否健康", "health", "[Timer]\nOnBootSec=15min\n"),
    "hako-capture": (
        "抓取开发与桌面环境",
        "capture",
        "[Timer]\nOnCalendar=daily\nPersistent=true\n",
    ),
}


def _seed(src: Path, dest: Path, made: list[str]) -> None:
    # User-maintained files are only seeded once and never overwritten
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    made.append(str(dest))


def init(data: Path, url: str | None) -> list[str]:
    lines = []
    if gitstore.is_repo(data):
        lines.append(f"数据仓库已存在: {data}")
    elif url:
        if data.exists() and any(data.iterdir()):
            raise gitstore.GitError(f"{data} 非空且不是 git 仓库, 不能克隆进去")
        if data.exists():
            data.rmdir()
        gitstore.clone(url, data)
        lines.append(f"已克隆 {url} -> {data}")
    else:
        gitstore.init(data)
        lines.append(f"已新建数据仓库 {data}; 之后可用 git -C {data} remote add origin <地址>")
    made: list[str] = []
    t = manifest.TEMPLATES
    _seed(manifest.DEFAULT_MANIFEST, data / "hako.toml", made)
    _seed(t / "wanted.txt", data / "packages/wanted.txt", made)
    _seed(t / "wanted.host.example.txt", data / "packages/wanted.HOST.txt.example", made)
    _seed(t / "apps.txt", data / "apps.txt", made)
    manifest.load(data / "hako.toml")
    lines += [f"写入 {m}" for m in made]
    lines.append(f"主机名 {socket.gethostname()}; 主机专属软件写进 packages/wanted.<主机名>.txt")
    return lines


def unit_text(desc: str, sub: str, data: Path) -> str:
    pkg_root = Path(__file__).resolve().parent.parent
    return (
        f"[Unit]\nDescription=hako: {desc}\n\n[Service]\nType=oneshot\n"
        f'Environment="PYTHONPATH={pkg_root}"\n'
        f'Environment="HAKO_DATA={data}"\n'
        f"ExecStart={sys.executable} -m hako {sub}\n"
    )


def install_timer(data: Path) -> list[str]:
    unit_dir = Path.home() / ".config/systemd/user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    lines = []
    for name, (desc, sub, timer) in UNITS.items():
        (unit_dir / f"{name}.service").write_text(unit_text(desc, sub, data), encoding="utf-8")
        timer_body = f"[Unit]\nDescription=hako: {desc} 定时器\n\n{timer}\n[Install]\n"
        (unit_dir / f"{name}.timer").write_text(
            timer_body + "WantedBy=timers.target\n", encoding="utf-8"
        )
        lines.append(f"写入 {unit_dir / name}.service 和 .timer")
    if not sh.which("systemctl"):
        return lines + ["警告: 找不到 systemctl, 定时器没启用"]
    cmds = [["systemctl", "--user", "daemon-reload"]]
    cmds.append(["systemctl", "--user", "enable", "--now", *(f"{n}.timer" for n in UNITS)])
    for cmd in cmds:
        p = sh.run(cmd)
        if p.returncode:
            return lines + [f"警告: {' '.join(cmd)} 失败: {(p.stderr or '').strip()}"]
    return lines + ["已启用 hako-health.timer 和 hako-capture.timer"]
