"""Command line entry: argparse and output formatting only

Every command returns (exit code, JSON-able object, text); with --json the object is printed,
and an error object always carries "error" and "code" (docs/cli-json.md)
"""

import argparse
import json
import os
import signal
import sys
import time

_T0 = time.monotonic()

# Command modules are imported where they are used: the GUI waits for the first progress event,
# and importing every module up front costs more than the event budget on a slow disk
from . import config, gitstore, manifest  # noqa: E402
from .config import Remote  # noqa: E402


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


def cmd_init(a, r: Remote) -> Out:
    from . import install

    return _ok(install.init(a.url, a.branch))


def cmd_capture(a, r: Remote) -> Out:
    from . import capture

    code, result = capture.run(r, _modules(a.only), a.dry_run)
    return code, result, capture.format_text(result)


def cmd_restore(a, r: Remote) -> Out:
    from . import restore

    code, result = restore.run(r, a.at, a.latest, _modules(a.only), a.dry_run)
    return code, result, restore.format_text(result)


def cmd_health(a, r: Remote) -> Out:
    from . import health

    return _ok(health.run(r))


def cmd_ack(a, r: Remote) -> Out:
    from . import state

    st = state.load()
    was = st.get("paused")
    st["paused"], st["paused_reason"] = False, ""
    state.save(st)
    return _ok(["已恢复自动抓取" if was else "本来就没有暂停"])


def cmd_status(a, r: Remote) -> Out:
    from . import info

    if a.refresh:
        info.refresh(r)
    s = info.status(r)
    return 0, s, info.format_status(s)


def cmd_history(a, r: Remote) -> Out:
    from . import info

    if not r.url:
        msg = "还没有配置数据仓库, 先运行 hako init <仓库地址>"
        return 1, {"error": msg, "code": 1}, msg
    if a.refresh:
        info.refresh(r)
    rows = info.history(r, a.n)
    return 0, rows, info.format_history(rows)


def cmd_show(a, r: Remote) -> Out:
    from . import show

    code, result = show.run(r, a.at, a.file, a.raw, a.refresh)
    text = None if a.json else show.format_text(result, a.raw)
    result.pop("_raw", None)
    return code, result, text


def cmd_doctor(a, r: Remote) -> Out:
    from . import doctor

    result = doctor.run()
    return (1 if result["level"] == "fail" else 0), result, doctor.format_text(result)


def cmd_auto(a, r: Remote) -> Out:
    from . import auto

    code, result = auto.run(r, force=a.force)
    return code, result, auto.format_text(result)


def _exit(result: tuple[bool, list[str]]) -> Out:
    ok, lines = result
    _, obj, text = _ok(lines, ok)
    return (0 if ok else 1), obj, text


def cmd_install_timer(a, r: Remote) -> Out:
    from . import install

    return _exit(install.install_timer())


def cmd_setup_venv(a, r: Remote) -> Out:
    from . import setup_venv

    return _exit(setup_venv.setup())


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="输出 JSON")
    p = argparse.ArgumentParser(prog="hako", description="备份和恢复开发与桌面环境")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", parents=[common], help="设置数据仓库并建好 hako 分支")
    s.add_argument("url", nargs="?", help="数据仓库的 git 地址, 不给就用已保存的")
    s.add_argument("--branch", help=f"数据分支, 默认 {config.DEFAULT_BRANCH}")
    s.set_defaults(fn=cmd_init)

    s = sub.add_parser("capture", parents=[common], help="抓取当前环境并提交")
    s.add_argument("--dry-run", action="store_true", help="只列出会抓取什么")
    s.add_argument("--only", help="只处理这些模块, 逗号分隔")
    s.set_defaults(fn=cmd_capture)

    s = sub.add_parser("restore", parents=[common], help="恢复快照, 默认取最新的 hako/good/*")
    s.add_argument("--at", help="指定版本 (提交, 标签)")
    s.add_argument("--latest", action="store_true", help="取最新提交而不是 good 快照")
    s.add_argument("--only", help="只恢复这些模块, 逗号分隔")
    s.add_argument("--dry-run", action="store_true", help="只打印计划")
    s.set_defaults(fn=cmd_restore)

    s = sub.add_parser("history", parents=[common], help="快照历史, 新到旧")
    s.add_argument("-n", type=int, default=30, help="最多几条, 默认 30")
    s.add_argument("--refresh", action="store_true", help="先从远端刷新本地缓存")
    s.set_defaults(fn=cmd_history)

    s = sub.add_parser("auto", parents=[common], help="每日定时器调用: 健康检查, 自检, 抓取")
    s.add_argument("--force", action="store_true", help="不管 20 小时间隔和开机时长, 照样抓取")
    s.set_defaults(fn=cmd_auto)

    s = sub.add_parser("show", parents=[common], help="看快照里存了什么, 或其中一个文件的内容")
    s.add_argument("--at", help="指定版本, 默认最新的 hako/good/*, 没有就 HEAD")
    s.add_argument("--file", help="打印一个文件: <条目 id>/<条目内路径>")
    s.add_argument("--raw", action="store_true", help="二进制文件也输出")
    s.add_argument("--refresh", action="store_true", help="不用本地缓存, 去远端读")
    s.set_defaults(fn=cmd_show)

    for name, fn, text in (
        ("health", cmd_health, "判断本次启动是否健康并打标签"),
        ("ack", cmd_ack, "确认系统正常, 恢复自动抓取"),
        ("install-timer", cmd_install_timer, "安装用户级 systemd 定时器 hako-auto.timer"),
        ("setup-venv", cmd_setup_venv, "建 hako 自己的 venv 装 hx-git-db, 写 ~/.local/bin/hako"),
        ("doctor", cmd_doctor, "自检内核, 显卡驱动, 启动日志, 磁盘, pacman"),
    ):
        sub.add_parser(name, parents=[common], help=text).set_defaults(fn=fn)
    s = sub.add_parser("status", parents=[common], help="查看状态 (读本地缓存)")
    s.add_argument("--refresh", action="store_true", help="先从远端刷新本地缓存")
    s.set_defaults(fn=cmd_status)
    return p


# commands that stream progress events on stderr with --json (docs/cli-json.md)
PROGRESS_CMDS = ("capture",)


def _on_term(signum, frame):
    # the GUI's cancel: end running children (code, pacman), then unwind like Ctrl-C so the
    # temp clone is deleted on the way out
    from . import sh

    sh.kill_children()
    raise KeyboardInterrupt


def main(argv: list[str] | None = None, t0: float | None = None, announced: bool = False) -> int:
    """announced: __main__ already wrote the start event"""
    a = build_parser().parse_args(argv)
    from . import progress

    if a.json and a.cmd in PROGRESS_CMDS and os.environ.get("HAKO_PROGRESS", "1") != "0":
        progress.enable(sys.stderr, t0 or _T0)
        if not announced:
            progress.phase("start", a.cmd)
    if not sys.stdin or not sys.stdin.isatty():
        # nobody can answer a credential prompt; fail fast instead of waiting for git's timeout
        os.environ.setdefault("GIT_TERMINAL_PROMPT", "0")
    old_term = None
    if argv is None:  # the real process, not a test calling main()
        old_term = signal.signal(signal.SIGTERM, _on_term)
    if os.environ.get("HAKO_DATA"):
        print("警告: HAKO_DATA 已废弃并被忽略; 数据在 hako init 设置的远端分支上", file=sys.stderr)
    try:
        code, obj, text = a.fn(a, config.load())
    except (manifest.ManifestError, gitstore.GitError, OSError, ValueError) as e:
        code, obj, text = 1, {"error": str(e), "code": 1}, f"错误: {e}"
    except KeyboardInterrupt:
        code, obj, text = 130, {"error": "已取消", "code": 130}, "已取消"
    finally:
        if old_term is not None:
            signal.signal(signal.SIGTERM, old_term)
        progress.disable()
    if a.json:
        print(json.dumps(obj, indent=2, ensure_ascii=False))
    elif text is not None:
        is_err = isinstance(obj, dict) and "error" in obj
        print(text, file=sys.stderr if is_err else sys.stdout)
    return code
