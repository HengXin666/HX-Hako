"""Command line entry: argparse and output formatting only

Every command returns (exit code, JSON-able object, text); with --json the object is printed,
and an error object always carries "error" and "code" (docs/cli-json.md)
"""

import argparse
import json
import sys
from pathlib import Path

from . import auto, capture, doctor, gitstore, health, info, install, manifest, restore, state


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


Out = tuple[int, object, str]


def _ok(detail: list[str], ok: bool = True) -> Out:
    return 0, {"ok": ok, "detail": "\n".join(detail)}, "\n".join(detail)


def cmd_init(a, data: Path) -> Out:
    return _ok(install.init(data, a.url))


def cmd_capture(a, data: Path) -> Out:
    code, result = capture.run(data, _modules(a.only), a.dry_run)
    return code, result, capture.format_text(result)


def cmd_restore(a, data: Path) -> Out:
    code, result = restore.run(data, a.at, a.latest, _modules(a.only), a.dry_run)
    return code, result, restore.format_text(result)


def cmd_health(a, data: Path) -> Out:
    return _ok(health.run(data))


def cmd_ack(a, data: Path) -> Out:
    st = state.load()
    was = st.get("paused")
    st["paused"], st["paused_reason"] = False, ""
    state.save(st)
    return _ok(["已恢复自动抓取" if was else "本来就没有暂停"])


def cmd_status(a, data: Path) -> Out:
    s = info.status(data)
    return 0, s, info.format_status(s)


def cmd_history(a, data: Path) -> Out:
    if not gitstore.is_repo(data):
        msg = f"{data} 不是数据仓库, 先运行 hako init"
        return 1, {"error": msg, "code": 1}, msg
    rows = info.history(data, a.n)
    return 0, rows, info.format_history(rows)


def cmd_doctor(a, data: Path) -> Out:
    result = doctor.run()
    return (1 if result["level"] == "fail" else 0), result, doctor.format_text(result)


def cmd_auto(a, data: Path) -> Out:
    code, result = auto.run(data, force=a.force)
    return code, result, auto.format_text(result)


def cmd_install_timer(a, data: Path) -> Out:
    ok, lines = install.install_timer(data)
    code, obj, text = _ok(lines, ok)
    return (0 if ok else 1), obj, text


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", default=argparse.SUPPRESS, help="数据仓库目录")
    common.add_argument("--json", action="store_true", help="输出 JSON")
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
    s.add_argument("--only", help="只处理这些模块, 逗号分隔")
    s.set_defaults(fn=cmd_capture)

    s = sub.add_parser("restore", parents=[common], help="恢复快照, 默认取最新的 good/*")
    s.add_argument("--at", help="指定版本 (提交, 标签)")
    s.add_argument("--latest", action="store_true", help="取最新提交而不是 good 快照")
    s.add_argument("--only", help="只恢复这些模块, 逗号分隔")
    s.add_argument("--dry-run", action="store_true", help="只打印计划")
    s.set_defaults(fn=cmd_restore)

    s = sub.add_parser("history", parents=[common], help="快照历史, 新到旧")
    s.add_argument("-n", type=int, default=30, help="最多几条, 默认 30")
    s.set_defaults(fn=cmd_history)

    s = sub.add_parser("auto", parents=[common], help="每日定时器调用: 健康检查, 自检, 抓取")
    s.add_argument("--force", action="store_true", help="不管 20 小时间隔和开机时长, 照样抓取")
    s.set_defaults(fn=cmd_auto)

    for name, fn, text in (
        ("health", cmd_health, "判断本次启动是否健康并打标签"),
        ("ack", cmd_ack, "确认系统正常, 恢复自动抓取"),
        ("install-timer", cmd_install_timer, "安装用户级 systemd 定时器 hako-auto.timer"),
        ("status", cmd_status, "查看状态"),
        ("doctor", cmd_doctor, "自检内核, 显卡驱动, 启动日志, 磁盘, pacman"),
    ):
        sub.add_parser(name, parents=[common], help=text).set_defaults(fn=fn)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    data = Path(a.data).expanduser() if a.data else state.default_data()
    try:
        code, obj, text = a.fn(a, data.resolve())
    except (manifest.ManifestError, gitstore.GitError, OSError) as e:
        code, obj, text = 1, {"error": str(e), "code": 1}, f"错误: {e}"
    if a.json:
        print(json.dumps(obj, indent=2, ensure_ascii=False))
    else:
        is_err = isinstance(obj, dict) and "error" in obj
        print(text, file=sys.stderr if is_err else sys.stdout)
    return code
