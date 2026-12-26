"""Command line entry: argparse and output formatting only"""

import argparse
import json
import sys
from pathlib import Path

from . import capture, gitstore, health, install, manifest, restore, state


def _modules(raw: str | None) -> set[str] | None:
    if not raw:
        return None
    mods = {m.strip() for m in raw.split(",") if m.strip()}
    bad = mods - set(manifest.MODULES)
    if bad:
        raise manifest.ManifestError(
            f"未知模块 {', '.join(sorted(bad))}; 可选: {', '.join(manifest.MODULES)}"
        )
    return mods


def _print(lines: list[str]) -> None:
    print("\n".join(lines))


def cmd_init(a, data: Path) -> int:
    _print(install.init(data, a.url))
    return 0


def cmd_capture(a, data: Path) -> int:
    code, result = capture.run(data, _modules(a.only), a.dry_run)
    if a.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(capture.format_text(result), file=sys.stderr if "error" in result else sys.stdout)
    return code


def cmd_restore(a, data: Path) -> int:
    code, lines = restore.run(data, a.at, a.latest, _modules(a.only), a.dry_run)
    print("\n".join(lines), file=sys.stderr if code == 2 else sys.stdout)
    return code


def cmd_health(a, data: Path) -> int:
    _print(health.run(data))
    return 0


def cmd_ack(a, data: Path) -> int:
    st = state.load()
    was = st.get("paused")
    st["paused"], st["paused_reason"] = False, ""
    state.save(st)
    print("已恢复自动抓取" if was else "本来就没有暂停")
    return 0


def status(data: Path) -> dict:
    st = state.load()
    repo = gitstore.is_repo(data)
    good = gitstore.tags(data, "good/") if repo else []
    return {
        "data": str(data),
        "is_repo": repo,
        "head": gitstore.head(data) if repo else None,
        "good": good[0] if good else None,
        "paused": bool(st.get("paused")),
        "paused_reason": st.get("paused_reason", ""),
        "tracked": {
            sha: {"captured_at": h["captured_at"], "healthy_boots": len(h.get("healthy_boots", []))}
            for sha, h in st.get("health", {}).items()
        },
    }


def cmd_status(a, data: Path) -> int:
    s = status(data)
    if a.json:
        print(json.dumps(s, indent=2, ensure_ascii=False))
        return 0
    lines = [
        f"数据仓库: {s['data']}" + ("" if s["is_repo"] else " (还没有, 先运行 hako init)"),
        f"HEAD: {(s['head'] or '无')[:8]}",
        f"最新 good: {s['good'] or '无'}",
        f"自动抓取: {'已暂停, ' + s['paused_reason'] if s['paused'] else '正常'}",
    ]
    for sha, t in s["tracked"].items():
        lines.append(
            f"  观察中 {sha[:8]} 抓取于 {t['captured_at']}, 健康启动 {t['healthy_boots']}/3"
        )
    _print(lines)
    return 0


def cmd_install_timer(a, data: Path) -> int:
    _print(install.install_timer(data))
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", default=argparse.SUPPRESS, help="数据仓库目录")
    p = argparse.ArgumentParser(prog="hako", description="备份和恢复开发与桌面环境")
    p.add_argument(
        "--data", default=None, help="数据仓库目录, 默认 $HAKO_DATA 或 ~/.local/share/hako/data"
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", parents=[common], help="克隆或新建数据仓库")
    s.add_argument("url", nargs="?", help="数据仓库的 git 地址")
    s.set_defaults(fn=cmd_init)

    s = sub.add_parser("capture", parents=[common], help="抓取当前环境并提交")
    s.add_argument("--dry-run", action="store_true", help="只列出会抓取什么")
    s.add_argument("--json", action="store_true", help="输出 JSON")
    s.add_argument("--only", help="只处理这些模块, 逗号分隔")
    s.set_defaults(fn=cmd_capture)

    s = sub.add_parser("restore", parents=[common], help="恢复快照, 默认取最新的 good/*")
    s.add_argument("--at", help="指定版本 (提交, 标签)")
    s.add_argument("--latest", action="store_true", help="取最新提交而不是 good 快照")
    s.add_argument("--only", help="只恢复这些模块, 逗号分隔")
    s.add_argument("--dry-run", action="store_true", help="只打印计划")
    s.set_defaults(fn=cmd_restore)

    for name, fn, text in (
        ("health", cmd_health, "判断本次启动是否健康并打标签"),
        ("ack", cmd_ack, "确认系统正常, 恢复自动抓取"),
        ("install-timer", cmd_install_timer, "安装用户级 systemd 定时器"),
    ):
        sub.add_parser(name, parents=[common], help=text).set_defaults(fn=fn)

    s = sub.add_parser("status", parents=[common], help="查看状态")
    s.add_argument("--json", action="store_true", help="输出 JSON")
    s.set_defaults(fn=cmd_status)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    data = Path(a.data).expanduser() if a.data else state.default_data()
    try:
        return a.fn(a, data.resolve())
    except (manifest.ManifestError, gitstore.GitError) as e:
        print(f"错误: {e}", file=sys.stderr)
        return 1
