"""Restore hooks for the ime module: the owner's wxv-ime installer and the np-imed launcher"""

from collections.abc import Callable
from pathlib import Path

from . import gh, sh

WXV_REPO = "wxv-ime"
NP_DIR = ".local/share/np-imed"
LIVE = f"{NP_DIR}/np-imed-live.sh"

# np-imed.sh honours NP_IMED and NP_BUILDIN, so the launcher points it at the restored copies
LIVE_TEXT = f"""#!/bin/sh
# Written by hako restore: run the restored np-imed kernel with its BuildIn data
export NP_IMED="$HOME/{NP_DIR}/np-imed"
export NP_BUILDIN="$HOME/{NP_DIR}/BuildIn"
exec "$HOME/{NP_DIR}/np-imed.sh" "$@"
"""


def describe_wxv() -> str:
    return f"没有 ~/{WXV_REPO} 就用 gh 克隆, 然后运行 ./install.sh"


def setup_wxv(home: Path) -> tuple[str, str]:
    repo = home / WXV_REPO
    notes = []
    if not repo.exists():
        if not sh.which("gh"):
            return "warn", "缺少 gh, 克隆不了 wxv-ime; 装好 github-cli 并 gh auth login 后重跑"
        full = gh.full_repo(WXV_REPO)
        if not full:
            return "warn", "读不到 gh 登录的用户 (gh auth login); 重跑会再试"
        p = sh.run(["gh", "repo", "clone", full, str(repo)])
        if p.returncode:
            return "warn", f"克隆 {full} 失败, 重跑会再试: {(p.stderr or '').strip()[:200]}"
        notes.append(f"已克隆 https://github.com/{full}.git")
    if not (repo / "install.sh").is_file():
        return "fail", f"~/{WXV_REPO} 里没有 install.sh"
    p = sh.run(["./install.sh"], capture=False, cwd=repo)
    if p.returncode:
        return "fail", f"install.sh 退出码 {p.returncode}"
    return "ok", "; ".join([*notes, "install.sh 已运行"])


def describe_live() -> str:
    return f"重写 ~/{LIVE}, 直接运行恢复出来的 np-imed 内核"


def write_live(home: Path, displace: Callable[[Path], None]) -> tuple[str, str]:
    if not (home / NP_DIR / "np-imed").is_file():
        return "skip", "np-imed 内核还没恢复 (np-imed-kernel), 不改启动脚本"
    live = home / LIVE
    if live.is_file() and live.read_text(encoding="utf-8", errors="replace") == LIVE_TEXT:
        return "ok", "启动脚本已是最新"
    if live.exists() or live.is_symlink():
        displace(live)
    live.parent.mkdir(parents=True, exist_ok=True)
    live.write_text(LIVE_TEXT, encoding="utf-8")
    live.chmod(0o755)
    return "ok", f"已写入 ~/{LIVE}"
